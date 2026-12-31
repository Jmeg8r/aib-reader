"""Entries of one feed that share a link, polled through the real poll_feeds path over a
mocked network. No real requests are made."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

import aib_reader._time as time_mod
import aib_reader.api as api_mod
import aib_reader.fetcher as fetcher_mod
import aib_reader.store.sqlite as sqlite_mod
from aib_reader import fetch_recent_items, mark_processed
from aib_reader.api import poll_feeds
from aib_reader.fetcher import HttpxFetcher
from aib_reader.models import Item

NOW = datetime(2026, 6, 3, 12, 0, tzinfo=timezone.utc)
PAGE = "https://log.example.com/changelog"

# (guid, link, title)
Entry = tuple[str, str, str]
V1: Entry = ("tag:v1", f"{PAGE}#v1-0", "Release one")
V2: Entry = ("tag:v2", f"{PAGE}#v2-0", "Second release")
V3: Entry = ("tag:v3", f"{PAGE}#v3-0", "Third time lucky")


class Feeds:
    """Two feeds, "log" and "other". ``poll`` serves the given entries and polls both."""

    def __init__(self) -> None:
        self.entries: dict[str, list[Entry]] = {}
        self.month_old: set[str] = set()  # guids dated 30 days ago; the others, an hour ago

    def route(self, request: httpx.Request) -> httpx.Response:
        rows = "".join(
            f'<item><guid isPermaLink="false">{guid}</guid><link>{link}</link><title>{title}</title>'
            f"<pubDate>{format_datetime(NOW - (timedelta(days=30) if guid in self.month_old else timedelta(hours=1)))}</pubDate></item>"
            for guid, link, title in self.entries.get(request.url.host.split(".")[0], [])
        )
        xml = f'<rss version="2.0"><channel><title>Feed</title>{rows}</channel></rss>'
        return httpx.Response(200, content=xml.encode())

    def poll(self, log: list[Entry], other: list[Entry] | None = None) -> list[Item]:
        self.entries = {"log": log, "other": other or []}
        summary = poll_feeds()
        assert (summary.feeds_polled, summary.feeds_failed) == (2, 0)
        return fetch_recent_items(since="7d")


@pytest.fixture
def feeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Feeds]:
    """After each test, checks that no link and guid is stored twice. A second row can be
    hidden by the title rules, so the items a query returns would not show it."""
    for module in (time_mod, api_mod, fetcher_mod, sqlite_mod):
        monkeypatch.setattr(module, "now_utc", lambda: NOW)
    config = tmp_path / "feeds.yaml"
    config.write_text(
        "feeds:\n"
        "  - url: https://log.example.com/rss\n    title: Log\n    categories: [News]\n"
        "  - url: https://other.example.com/rss\n    title: Other\n    categories: [Else]\n"
    )
    monkeypatch.setenv("AIB_READER_DB_PATH", str(tmp_path / "store.db"))
    monkeypatch.setenv("AIB_READER_FEEDS_CONFIG", str(config))
    served = Feeds()

    class _MockFetcher(HttpxFetcher):
        def __init__(self, **kw: Any) -> None:
            super().__init__(transport=httpx.MockTransport(served.route), **kw)

    monkeypatch.setattr(api_mod, "HttpxFetcher", _MockFetcher)
    yield served
    with sqlite3.connect(tmp_path / "store.db") as conn:
        twice = conn.execute(
            "SELECT canonical_url, guid FROM items GROUP BY canonical_url, guid HAVING COUNT(*) > 1"
        ).fetchall()
    assert twice == []


def _guids(items: list[Item]) -> list[str]:
    return sorted(it.guid or "" for it in items)


def test_entries_sharing_a_link_are_all_stored(feeds: Feeds) -> None:
    assert _guids(feeds.poll([V1, V2, V3])) == ["tag:v1", "tag:v2", "tag:v3"]


def test_entries_with_the_very_same_link_are_all_stored(feeds: Feeds) -> None:
    same = [(guid, PAGE, title) for guid, _, title in (V1, V2)]
    assert _guids(feeds.poll(same)) == ["tag:v1", "tag:v2"]


def test_polling_shared_links_again_adds_nothing(feeds: Feeds) -> None:
    first = {it.id for it in feeds.poll([V1, V2])}
    assert len(first) == 2
    assert {it.id for it in feeds.poll([V2, V1])} == first


def test_stored_item_keeps_its_id_and_mark_when_its_link_becomes_shared(feeds: Feeds) -> None:
    (old,) = feeds.poll([V1])
    mark_processed([old.id], consumer="c")
    assert _guids(feeds.poll([V1, V2])) == ["tag:v1", "tag:v2"]
    assert old.id in {it.id for it in fetch_recent_items(since="7d")}
    assert _guids(fetch_recent_items(since="7d", exclude_processed_by="c")) == ["tag:v2"]


def test_shared_link_entry_polled_alone_later_is_not_stored_again(feeds: Feeds) -> None:
    both = {it.id for it in feeds.poll([V1, V2])}
    assert len(both) == 2
    assert {it.id for it in feeds.poll([V2])} == both


def test_new_guid_on_a_known_link_is_not_a_new_item(feeds: Feeds) -> None:
    """Some feeds change the guid each time they revise a story."""
    feeds.poll([("story#1", "https://log.example.com/story", "Will shops open?")])
    items = feeds.poll([("story#2", "https://log.example.com/story", "Which shops are open today")])
    assert _guids(items) == ["story#1"]


def test_same_link_in_two_feeds_is_one_item(feeds: Feeds) -> None:
    link = "https://example.com/story"
    assert len(feeds.poll([("a", link, "One headline")], [("b", link, "Another title")])) == 1


def test_dropping_a_new_guid_on_a_known_link_is_logged(
    feeds: Feeds, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    feeds.poll([V1])
    monkeypatch.setattr(logging.getLogger("aib_reader"), "propagate", True)
    with caplog.at_level("INFO", logger="aib_reader.api"):
        feeds.poll([V2])
    assert any("tag:v1" in m and "tag:v2" in m for m in caplog.messages)


def test_revised_guid_on_a_shared_link_is_not_a_new_item(feeds: Feeds) -> None:
    """The page was shared in the first fetch, and its entries have ids made with the guid."""
    feeds.poll([V1, V2])
    items = feeds.poll([("tag:v2-revised", V2[1], "Release two, corrected")])
    assert _guids(items) == ["tag:v1", "tag:v2"]


def test_entry_stored_alone_is_not_stored_again_from_a_second_feed(feeds: Feeds) -> None:
    feeds.poll([V1])
    assert _guids(feeds.poll([V1, V2], [V1, V2])) == ["tag:v1", "tag:v2"]


def test_shared_entry_is_not_stored_again_when_a_second_feed_has_it_alone(feeds: Feeds) -> None:
    feeds.poll([V1, V2], [V1, V2])
    assert _guids(feeds.poll([V1, V2], [V1])) == ["tag:v1", "tag:v2"]


def _second_poll_after(
    read: str, feeds: Feeds, monkeypatch: pytest.MonkeyPatch, log: list[Entry]
) -> Callable[[], None]:
    """Arrange a second poll, of ``log``, on its own connection. It starts once the next poll
    has called the store method ``read``, and gets a moment to finish before that poll goes
    on with what it read. When the store makes it wait instead, it runs afterwards. Call the
    returned function to wait for it; that raises whatever the second poll raised."""
    real = getattr(sqlite_mod.SqliteStore, read)
    pool = ThreadPoolExecutor(max_workers=1)
    second: list[Future[list[Item]]] = []

    def read_then_poll(self: sqlite_mod.SqliteStore, *args: Any, **kw: Any) -> Any:
        result = real(self, *args, **kw)
        assert self.connect().in_transaction, "the poll must hold the write lock while it relies on what it read"
        if not second:
            second.append(pool.submit(feeds.poll, log))
            wait(second, timeout=0.3)
        return result

    def finish() -> None:
        pool.shutdown()
        second[0].result()

    monkeypatch.setattr(sqlite_mod.SqliteStore, read, read_then_poll)
    return finish


def test_two_polls_at_once_store_an_entry_once(feeds: Feeds, monkeypatch: pytest.MonkeyPatch) -> None:
    finish_second = _second_poll_after("entries_with_link", feeds, monkeypatch, [V1, V2])
    feeds.poll([V1])
    finish_second()
    assert _guids(fetch_recent_items(since="7d")) == ["tag:v1", "tag:v2"]


def test_two_polls_at_once_still_hide_a_repeated_title(feeds: Feeds, monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = ("a", PAGE, "Service update"), ("b", PAGE, "Service update")
    finish_second = _second_poll_after("recent_items_for_feed_categories", feeds, monkeypatch, [a])
    feeds.poll([a, b])
    finish_second()
    assert _guids(fetch_recent_items(since="7d")) == ["a"]


def test_skip_log_names_a_guid_when_an_entry_without_one_was_stored_first(
    feeds: Feeds, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    feeds.poll([("", PAGE, "No guid here"), V1, V2])
    monkeypatch.setattr(logging.getLogger("aib_reader"), "propagate", True)
    with caplog.at_level("INFO", logger="aib_reader.api"):
        feeds.poll([V3])
    assert any("tag:v3" in m and ("tag:v1" in m or "tag:v2" in m) for m in caplog.messages)


def test_skip_log_says_when_the_stored_entry_has_no_guid(
    feeds: Feeds, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    feeds.poll([("", PAGE, "No guid here")])
    monkeypatch.setattr(logging.getLogger("aib_reader"), "propagate", True)
    with caplog.at_level("INFO", logger="aib_reader.api"):
        feeds.poll([V1])
    assert any("tag:v1" in m and "stored without a guid" in m for m in caplog.messages)


def test_skip_log_says_when_the_skipped_entry_has_no_guid(
    feeds: Feeds, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    feeds.poll([V1])
    monkeypatch.setattr(logging.getLogger("aib_reader"), "propagate", True)
    with caplog.at_level("INFO", logger="aib_reader.api"):
        feeds.poll([("", PAGE, "No guid here")])
    (message,) = [m for m in caplog.messages if "No guid here" in m]
    assert "tag:v1" in message and "None" not in message


def test_first_fetch_of_a_feed_still_leaves_out_old_entries(feeds: Feeds) -> None:
    """Sharing a link does not exempt an entry from the first-fetch horizon (14 days)."""
    feeds.month_old = {"tag:v2"}
    feeds.poll([V1, V2])
    assert _guids(fetch_recent_items(since="60d")) == ["tag:v1"]
    feeds.poll([V1, V2])
    assert _guids(fetch_recent_items(since="60d")) == ["tag:v1", "tag:v2"]


def test_skip_log_does_not_name_a_link_that_is_not_stored(
    feeds: Feeds, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An entry with no link gets its id from the guid, and a guid can look like a link."""
    feeds.poll([(PAGE, "", "No link here")])
    monkeypatch.setattr(logging.getLogger("aib_reader"), "propagate", True)
    with caplog.at_level("DEBUG", logger="aib_reader.api"):
        feeds.poll([("x", PAGE, "A link this time")])
    about_it = [m for m in caplog.messages if "A link this time" in m]
    assert about_it and not any("stored already" in m or "stored with guid" in m for m in about_it)


def test_shared_link_entries_with_the_same_title_are_both_stored_and_one_is_shown(feeds: Feeds, tmp_path: Path) -> None:
    """Ids and titles are separate checks: the same-feed title rule still hides a repeat."""
    assert len(feeds.poll([("a", PAGE, "Service update"), ("b", PAGE, "Service update")])) == 1
    with sqlite3.connect(tmp_path / "store.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 2
