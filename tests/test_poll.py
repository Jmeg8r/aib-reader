"""End-to-end poll_feeds tests over a mocked network (httpx.MockTransport).

Exercises the real api.poll_feeds path: upsert -> fetch -> flood-cap -> dedup ->
store -> record health. No real requests are made."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

import aib_reader._time as time_mod
import aib_reader.api as api_mod
import aib_reader.fetcher as fetcher_mod
import aib_reader.store.sqlite as sqlite_mod
from aib_reader.api import _flood_cap, _store_with_dedup, poll_feeds
from aib_reader.fetcher import HttpxFetcher
from aib_reader.models import Feed, Item
from aib_reader.store.sqlite import SqliteStore

FIXTURES = Path(__file__).parent / "fixtures" / "feeds"
NOW = datetime(2026, 6, 3, 12, 0, tzinfo=timezone.utc)

# WHAT: modules that bind ``now_utc`` by value via ``from ._time import now_utc``.
# WHY: patching the source (``_time.now_utc``) alone would NOT reach these copies.
_NOW_UTC_BINDINGS = (time_mod, api_mod, fetcher_mod, sqlite_mod)


@pytest.fixture(autouse=True)
def frozen_clock(monkeypatch):
    """Freeze ``now_utc()`` to ``NOW`` for every test in this module.

    WHY: these tests build "fresh" items relative to ``NOW`` (2026-06-03), but
    ``poll_feeds``'s first-fetch flood cap and ``parse_since`` both measure
    against the *real* clock. Once wall-clock time drifts past the 14-day
    horizon, the fresh fixtures get flood-capped away and the assertions rot.
    Pinning the clock makes these tests deterministic regardless of the run
    date. Test-only: the real ``poll_feeds`` (robustness sampler, 4am cron)
    runs the unpatched functions and is unaffected."""

    def _frozen() -> datetime:
        return NOW

    for module in _NOW_UTC_BINDINGS:
        monkeypatch.setattr(module, "now_utc", _frozen)


def _route(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    if host == "clean.example.com":
        return httpx.Response(200, content=(FIXTURES / "clean.xml").read_bytes())
    if host == "hype.example.com":
        return httpx.Response(200, content=(FIXTURES / "dup_story.xml").read_bytes())
    if host == "dead.example.com":
        return httpx.Response(404)
    return httpx.Response(500)


@pytest.fixture
def patched(tmp_path, monkeypatch):
    """Isolate config + force the fetcher to use a MockTransport."""
    monkeypatch.setenv("AIB_READER_DB_PATH", str(tmp_path / "store.db"))
    feeds_yaml = tmp_path / "feeds.yaml"
    feeds_yaml.write_text(
        "feeds:\n"
        "  - url: https://clean.example.com/rss\n"
        "    title: Clean\n"
        "    categories: [AI World]\n"
        "  - url: https://dead.example.com/rss\n"
        "    title: Dead\n"
        "    categories: [AI World]\n"
        "  - url: https://hype.example.com/rss\n"
        "    title: Hype\n"
        "    categories: [AI World]\n"
    )
    monkeypatch.setenv("AIB_READER_FEEDS_CONFIG", str(feeds_yaml))

    class _MockFetcher(HttpxFetcher):
        def __init__(self, **kw):
            kw.pop("transport", None)
            super().__init__(transport=httpx.MockTransport(_route), **kw)

    monkeypatch.setattr(api_mod, "HttpxFetcher", _MockFetcher)
    return tmp_path


def test_poll_feeds_end_to_end(patched):
    summary = poll_feeds(categories=["AI World"])
    # clean (2 items) + hype (1 fuzzy-dup of clean) ; dead 404s.
    assert summary.feeds_polled == 2
    assert summary.feeds_failed == 1
    # The hype item is a same-story duplicate, so it is NOT a new survivor.
    assert summary.new_items == 2


def test_poll_feeds_dedups_cross_feed_story(patched):
    poll_feeds(categories=["AI World"])
    from aib_reader import fetch_recent_items

    items = fetch_recent_items(since="7d", category="AI World")
    claude_stories = [it for it in items if "Claude 5" in (it.title or "")]
    # Both feeds carried the Claude 5 story; only the survivor remains.
    assert len(claude_stories) == 1


def test_poll_feeds_records_dead_feed_health(patched):
    poll_feeds(categories=["AI World"])
    from aib_reader.api import _store

    health = {h["title"]: h for h in _store().feed_health()}
    assert health["Dead"]["consecutive_failures"] == 1
    assert health["Dead"]["last_status"] == 404
    assert health["Clean"]["consecutive_failures"] == 0


def test_mark_processed_covers_survivor(patched):
    poll_feeds(categories=["AI World"])
    from aib_reader import fetch_recent_items, mark_processed

    items = fetch_recent_items(since="7d", category="AI World")
    n = mark_processed([it.id for it in items], consumer="aib-pipeline")
    assert n == len(items)


def test_poll_keeps_etag_across_304(tmp_path, monkeypatch):
    monkeypatch.setenv("AIB_READER_DB_PATH", str(tmp_path / "store.db"))
    feeds_yaml = tmp_path / "feeds.yaml"
    feeds_yaml.write_text(
        "feeds:\n"
        "  - url: https://etag.example.com/rss\n"
        "    title: Etag\n"
        "    categories: [AI World]\n"
    )
    monkeypatch.setenv("AIB_READER_FEEDS_CONFIG", str(feeds_yaml))

    sent: list[str | None] = []

    def route(request: httpx.Request) -> httpx.Response:
        sent.append(request.headers.get("If-None-Match"))
        if request.headers.get("If-None-Match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(
            200, headers={"ETag": '"v1"'}, content=(FIXTURES / "clean.xml").read_bytes()
        )

    class _EtagFetcher(HttpxFetcher):
        def __init__(self, **kw):
            kw.pop("transport", None)
            super().__init__(transport=httpx.MockTransport(route), **kw)

    monkeypatch.setattr(api_mod, "HttpxFetcher", _EtagFetcher)

    stored: list[str | None] = []
    for _ in range(3):
        poll_feeds()
        stored.append(api_mod.list_feeds()[0].etag)

    # Poll 1 is unconditional; polls 2 and 3 must both send the validator.
    assert sent == [None, '"v1"', '"v1"']
    assert stored == ['"v1"', '"v1"', '"v1"']


@pytest.mark.parametrize(
    "bad_url",
    ["http://[::1/feed", "https://example.com:port/feed", "ht!tp://x"],
)
def test_poll_isolates_malformed_feed_url(bad_url, tmp_path, monkeypatch):
    """A malformed URL in feeds.yaml is one failed feed, through the real
    load -> upsert -> fetch -> store path; the healthy feed is still ingested."""
    monkeypatch.setenv("AIB_READER_DB_PATH", str(tmp_path / "store.db"))
    feeds_yaml = tmp_path / "feeds.yaml"
    feeds_yaml.write_text(
        "feeds:\n"
        f'  - url: "{bad_url}"\n'
        "    title: Bad\n"
        "    categories: [AI World]\n"
        "  - url: https://clean.example.com/rss\n"
        "    title: Clean\n"
        "    categories: [AI World]\n"
    )
    monkeypatch.setenv("AIB_READER_FEEDS_CONFIG", str(feeds_yaml))

    class _MockFetcher(HttpxFetcher):
        def __init__(self, **kw):
            kw.pop("transport", None)
            super().__init__(transport=httpx.MockTransport(_route), **kw)

    monkeypatch.setattr(api_mod, "HttpxFetcher", _MockFetcher)

    summary = poll_feeds()
    assert summary.feeds_failed == 1
    assert summary.feeds_polled == 1
    assert summary.new_items == 2

    health = {h["title"]: h for h in api_mod._store().feed_health()}
    assert health["Bad"]["consecutive_failures"] == 1
    assert health["Bad"]["last_error"]
    assert health["Clean"]["consecutive_failures"] == 0


# --- flood cap (pure unit) -------------------------------------------------


def _it(title, published):
    return Item(id=title, feed_id="f1", title=title, published_at=published, fetched_at=NOW)


def test_flood_cap_drops_old_on_first_fetch():
    items = [
        _it("fresh", NOW - timedelta(days=2)),
        _it("ancient", NOW - timedelta(days=400)),
        _it("undated", None),  # kept: coalesces to fetched_at
    ]
    capped = _flood_cap(items, is_first_fetch=True, horizon_days=14)
    titles = {it.title for it in capped}
    assert titles == {"fresh", "undated"}


def test_flood_cap_noop_after_first_fetch():
    items = [_it("ancient", NOW - timedelta(days=400))]
    assert _flood_cap(items, is_first_fetch=False, horizon_days=14) == items


# --- which items count as repeats --------------------------------------------


def _visible(tmp_path: Path, *entries: tuple[str, str, timedelta | None]) -> list[str]:
    """Store (feed id, title, age) entries one batch at a time and return the ids of
    the visible ones, named i0, i1, ... in the order given. No age: no date from the feed."""
    store = SqliteStore(tmp_path / "dedup.db")
    store.init_schema()
    feeds = {
        fid: Feed(id=fid, url=f"https://{fid}.example.com/rss", categories=["News"])
        for fid in {e[0] for e in entries}
    }
    store.upsert_feeds(list(feeds.values()))
    for n, (fid, title, age) in enumerate(entries):
        published = None if age is None else NOW - age
        item = Item(id=f"i{n}", feed_id=fid, title=title, published_at=published, fetched_at=NOW)
        _store_with_dedup(store, feeds[fid], [item])
    return sorted(it.id for it in store.recent_items(since=NOW - timedelta(days=3), limit=50))


def test_same_feed_similar_titles_all_stay_visible(tmp_path: Path):
    ending = "Products Could Allow for Arbitrary Code Execution"
    hour = timedelta(hours=1)
    assert _visible(
        tmp_path,
        ("f1", f"Multiple Vulnerabilities in Fortinet {ending}", hour),
        ("f1", f"Multiple Vulnerabilities in SAP {ending}", hour),
        ("f1", f"Multiple Vulnerabilities in Mozilla {ending}", hour),
    ) == ["i0", "i1", "i2"]


def test_same_feed_repeat_hidden_at_12_hours(tmp_path: Path):
    assert _visible(
        tmp_path, ("f1", "Further reading", timedelta(hours=12)), ("f1", "Further reading", timedelta(0))
    ) == ["i0"]


def test_same_feed_repeat_visible_past_12_hours(tmp_path: Path):
    assert _visible(
        tmp_path,
        ("f1", "Further reading", timedelta(hours=12, minutes=1)),
        ("f1", "Further reading", timedelta(0)),
    ) == ["i0", "i1"]


def _survivors_of_one_batch(tmp_path: Path, categories: list[str], ages: list[int]) -> list[str]:
    """Store same-titled items of one feed, aged in hours, in a single call. Return the id
    of the item each one points at: its own id when it is visible."""
    store = SqliteStore(tmp_path / "dedup.db")
    store.init_schema()
    feed = Feed(id="f1", url="https://f1.example.com/rss", categories=categories)
    store.upsert_feeds([feed])
    batch = [
        Item(id=f"i{n}", feed_id="f1", title="Further reading", published_at=NOW - timedelta(hours=h), fetched_at=NOW)
        for n, h in enumerate(ages)
    ]
    _store_with_dedup(store, feed, batch)
    rows = store.connect().execute("SELECT canonical_item_id FROM items ORDER BY id")
    return [r[0] for r in rows]


def test_hidden_item_in_a_batch_does_not_hide_the_next_one(tmp_path: Path):
    """i2 is 12 hours from i1 but 24 from i0. i1 is hidden, so it cannot hide i2."""
    assert _survivors_of_one_batch(tmp_path, ["News"], [0, 12, 24]) == ["i0", "i0", "i2"]


@pytest.mark.parametrize("categories,ages", [([], [1, 2]), (["News"], [144, 145])])
def test_batch_repeat_is_hidden_without_a_category_or_when_old(
    tmp_path: Path, categories: list[str], ages: list[int]
):
    assert _survivors_of_one_batch(tmp_path, categories, ages) == ["i0", "i0"]


def test_cross_feed_repeat_still_hidden(tmp_path: Path):
    title = "Burnham and Macron to meet as Bayeux Tapestry unveiled"
    assert _visible(
        tmp_path,
        ("f1", title.replace("Burnham", "Andy Burnham"), timedelta(hours=30)),
        ("f2", title, timedelta(0)),
    ) == ["i0"]


@pytest.mark.parametrize("ages", [(None, None), (timedelta(0), None), (None, timedelta(0))])
def test_same_feed_repeat_needs_both_feed_dates(tmp_path: Path, ages: tuple[timedelta | None, timedelta | None]):
    # Every entry in one response shares a fetch time, so it says nothing about closeness.
    entries = [("f1", "Further reading", age) for age in ages]
    assert _visible(tmp_path, *entries) == ["i0", "i1"]


def test_same_feed_sharp_s_and_double_s_stay_distinct(tmp_path: Path):
    hour = timedelta(hours=1)
    assert _visible(tmp_path, ("f1", "Neue Maße", hour), ("f1", "Neue Masse", hour)) == ["i0", "i1"]


def test_same_feed_repeat_accepts_naive_and_aware_dates():
    aware = Item(id="a", feed_id="f1", title="Further reading", published_at=NOW)
    naive = aware.model_copy(update={"id": "b", "published_at": NOW.replace(tzinfo=None)})
    assert api_mod._is_repeat(naive, aware)


def test_same_feed_blank_titles_never_match():
    blank = Item(id="a", feed_id="f1", title="  ", published_at=NOW)
    assert not api_mod._is_repeat(blank.model_copy(update={"id": "b", "title": "\t"}), blank)


def test_hiding_an_item_is_logged_with_both_titles(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    # The package logger does not propagate, so pytest sees its records only if it does here.
    monkeypatch.setattr(logging.getLogger("aib_reader"), "propagate", True)
    with caplog.at_level("INFO", logger="aib_reader.api"):
        _visible(tmp_path, ("f1", "Rust 1.100", timedelta(0)), ("f2", "RUST 1.100", timedelta(0)))
    assert any("Rust 1.100" in m and "RUST 1.100" in m for m in caplog.messages)


@pytest.mark.parametrize("second,visible", [
    ("New ports run at 5GB/s", ["i0", "i1"]),
    ("New Ports Run at 5Gb/s", ["i0"]),
    ("New  ports run at 5Gb/s ", ["i0"]),
])
def test_same_feed_capitals_count_only_in_number_words(
    tmp_path: Path, second: str, visible: list[str]
):
    hour = timedelta(hours=1)
    assert _visible(tmp_path, ("f1", "New ports run at 5Gb/s", hour), ("f1", second, hour)) == visible


@pytest.mark.parametrize("feeds", [("f1", "f1"), ("f1", "f2")])
def test_a_fraction_character_makes_a_number_word(tmp_path: Path, feeds: tuple[str, str]):
    """A digit-only check would hide the second item: "½" is numeric but not a digit."""
    hour = timedelta(hours=1)
    items = [(feeds[0], "New ports run at ½Gb/s", hour), (feeds[1], "New ports run at ½GB/s", hour)]
    assert _visible(tmp_path, *items) == ["i0", "i1"]


@pytest.mark.parametrize("feeds", [("f1", "f1"), ("f1", "f2")])
def test_apostrophe_style_counts_only_in_number_words(tmp_path: Path, feeds: tuple[str, str]):
    hour = timedelta(hours=1)
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    number = [(feeds[0], "Parsing 1'000 in C++", hour), (feeds[1], "Parsing 1’000 in C++", hour)]
    assert _visible(tmp_path / "a", *number) == ["i0", "i1"]
    word = [(feeds[0], "Nvidia's board meets", hour), (feeds[1], "Nvidia’s board meets", hour)]
    assert _visible(tmp_path / "b", *word) == ["i0"]
