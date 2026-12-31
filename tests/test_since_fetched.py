"""Tests for ``since_fetched``: the time window that goes by the fetch that stored an item."""

from __future__ import annotations

import asyncio
import itertools
from datetime import datetime, timedelta, timezone

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError

from aib_reader import RecentItemsQuery, _time, fetch_recent_items, mark_processed, mcp_server
from aib_reader.models import Feed, Item
from aib_reader.store.sqlite import SqliteStore

NOW = datetime(2026, 6, 2, 12, 0, tzinfo=timezone.utc)

# id: (hours since it was published, hours since it was fetched)
STORIES = {
    "fresh": (1, 0),
    "late": (30, 0),
    "very-late": (240, 0),
    "seen-before": (50, 48),
}


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    """Four stories in one AI World feed, with the clock fixed at NOW."""
    db = tmp_path / "store.db"
    monkeypatch.setenv("AIB_READER_DB_PATH", str(db))
    monkeypatch.setenv("AIB_READER_FEEDS_CONFIG", str(tmp_path / "feeds.yaml"))
    monkeypatch.setattr(_time, "now_utc", lambda: NOW)
    store = SqliteStore(db)
    store.init_schema()
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss", categories=["AI World"])])
    store.close()
    for item_id, (published, fetched) in STORIES.items():
        _add(db, item_id, NOW - timedelta(hours=published), NOW - timedelta(hours=fetched))
    return db


def _add(db, item_id, published, fetched):
    store = SqliteStore(db)
    store.add_item(Item(
        id=item_id, feed_id="f1", title=item_id, published_at=published, fetched_at=fetched
    ))
    store.close()


def _ids(items):
    return [it.id for it in items]


@pytest.mark.parametrize("category", [None, "AI World"])
def test_since_fetched_returns_a_story_published_before_the_window(seeded, category):
    items = fetch_recent_items(since_fetched="24h", category=category)
    assert _ids(items) == ["fresh", "late", "very-late"]


@pytest.mark.parametrize("category", [None, "AI World"])
def test_since_and_since_fetched_together_both_apply(seeded, category):
    items = fetch_recent_items(since="7d", since_fetched="24h", category=category)
    assert _ids(items) == ["fresh", "late"]


def test_since_fetched_includes_an_item_fetched_exactly_at_the_cutoff(seeded):
    at_cutoff = (NOW - timedelta(hours=48)).isoformat()
    just_after = (NOW - timedelta(hours=48) + timedelta(microseconds=1)).isoformat()
    assert "seen-before" in _ids(fetch_recent_items(since_fetched=at_cutoff))
    assert "seen-before" not in _ids(fetch_recent_items(since_fetched=just_after))


@pytest.mark.parametrize("category", [None, "AI World"])
def test_since_fetched_leaves_out_processed_items_before_the_limit(seeded, category):
    mark_processed(["fresh"], consumer="aib-pipeline")
    items = fetch_recent_items(
        since_fetched="24h", limit=1, category=category, exclude_processed_by="aib-pipeline"
    )
    assert _ids(items) == ["late"]


# The last three are well formed but too large, or too early once converted to UTC.
BAD_WINDOWS = [
    "",
    "banana",
    "999999d",
    pytest.param("9" * 5000 + "d", id="5000-digits"),
    "0001-01-01T00:00:00+01:00",
]


@pytest.mark.parametrize("bad", BAD_WINDOWS)
def test_invalid_since_fetched_is_refused_by_name(seeded, bad):
    with pytest.raises(ValueError, match="`since_fetched`"):
        fetch_recent_items(since_fetched=bad)


@pytest.mark.parametrize("bad", BAD_WINDOWS)
def test_invalid_since_is_refused_by_name(seeded, bad):
    with pytest.raises(ValueError, match="`since`"):
        fetch_recent_items(since=bad)


# ``since`` accepts most of these, and reads some of them as another time.
REFUSED = [
    "20260601120000",
    "2026101 120000",
    "20260601T120000",
    "2026-06-01x12:00",
    "2026-06-01+05:00",
    "2026-06-01T+05:00",
    "2026-06-01T12",
    "2026-06-01T130",
    "2026-06-01T12:00+05:3",
    "2026-06-01T12:00+05",
    "2026-06-01T24:00",
    "2026-06-01T12:00Z\n",
    "2026-02-30",
    "2026-06",
    "2026",
    "2026-W23",
    "2026-152",
    pytest.param(3600, id="int"),
    pytest.param(b"3600", id="bytes"),
]


@pytest.mark.parametrize("bad", REFUSED)
def test_since_fetched_refuses_any_other_form(seeded, bad):
    with pytest.raises(ValueError, match="`since_fetched`"):
        fetch_recent_items(since_fetched=bad)


@pytest.mark.parametrize("bad", ["2026101 120000", "2026-06-01T12:00+05:3"])
def test_mcp_tool_refuses_a_malformed_since_fetched(seeded, bad):
    with pytest.raises(ToolError, match="`since_fetched`"):
        asyncio.run(mcp_server.mcp.call_tool("recent_items", {"since_fetched": bad}))


@pytest.mark.parametrize("bad", [3600, b"3600", bytearray(b"3600")])
def test_query_model_refuses_a_since_fetched_that_is_not_text(bad):
    with pytest.raises(ValidationError, match="since_fetched"):
        RecentItemsQuery(since_fetched=bad)


@pytest.mark.parametrize("good, moment", [
    ("2026-06-01", datetime(2026, 6, 1, tzinfo=timezone.utc)),
    ("2026-06-01T12:30", datetime(2026, 6, 1, 12, 30, tzinfo=timezone.utc)),
    ("2026-06-01T12:30:15Z", datetime(2026, 6, 1, 12, 30, 15, tzinfo=timezone.utc)),
    ("2026-06-01 12:30:15+00:00", datetime(2026, 6, 1, 12, 30, 15, tzinfo=timezone.utc)),
    ("2026-06-01T12:30:15.5-04:00", datetime(2026, 6, 1, 16, 30, 15, 500000, timezone.utc)),
    ("2026-06-01T12:30:15.1234569Z", datetime(2026, 6, 1, 12, 30, 15, 123456, timezone.utc)),
])
def test_since_fetched_reads_a_date_with_or_without_a_time(seeded, good, moment):
    _add(seeded, "at", published=moment, fetched=moment)
    _add(seeded, "before", published=moment, fetched=moment - timedelta(microseconds=1))
    ids = _ids(fetch_recent_items(since_fetched=good))
    assert "at" in ids and "before" not in ids


def test_both_windows_are_measured_from_one_moment(seeded, monkeypatch):
    # The clock moves on between reads. An item on the edge of both windows must pass both.
    _add(seeded, "edge", published=NOW - timedelta(hours=24), fetched=NOW - timedelta(hours=24))
    ticks = (NOW + timedelta(microseconds=n) for n in itertools.count())
    monkeypatch.setattr(_time, "now_utc", lambda: next(ticks))
    assert "edge" in _ids(fetch_recent_items(since="24h", since_fetched="24h"))


def test_query_model_carries_since_fetched(seeded):
    query = RecentItemsQuery(since_fetched="24h")
    assert _ids(fetch_recent_items(**query.model_dump())) == ["fresh", "late", "very-late"]


def test_mcp_tool_passes_since_fetched(monkeypatch):
    # Through the SDK, as a client calls it. It parses text sent to an optional argument as
    # JSON, which would turn the text "null" into None and drop the window without a word.
    received = []

    def fake(**kwargs):
        received.append((kwargs["since"], kwargs["since_fetched"]))
        return []

    monkeypatch.setattr(mcp_server.api, "fetch_recent_items", fake)
    for arguments in (
        {"since_fetched": "24h"},
        {"since": "7d", "since_fetched": "24h"},
        {"since": "null", "since_fetched": "null"},
        {"since": None, "since_fetched": None},
    ):
        asyncio.run(mcp_server.mcp.call_tool("recent_items", arguments))
    assert received == [(None, "24h"), ("7d", "24h"), ("null", "null"), (None, None)]


# --- controls: these pass before the change and must keep passing -------------


@pytest.mark.parametrize("category", [None, "AI World"])
def test_since_alone_still_goes_by_publish_date(seeded, category):
    assert _ids(fetch_recent_items(since="24h", category=category)) == ["fresh"]


def test_no_window_still_means_the_last_24_hours_by_publish_date(seeded):
    day_ago = NOW - timedelta(hours=24)
    _add(seeded, "at-24h", published=day_ago, fetched=NOW)
    _add(seeded, "past-24h", published=day_ago - timedelta(microseconds=1), fetched=NOW)
    assert _ids(fetch_recent_items()) == ["fresh", "at-24h"]
    assert _ids(fetch_recent_items(**RecentItemsQuery().model_dump())) == ["fresh", "at-24h"]
