"""Entries of one feed that share a link, polled through the real poll_feeds path over a
mocked network. No real requests are made."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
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

    def route(self, request: httpx.Request) -> httpx.Response:
        rows = "".join(
            f'<item><guid isPermaLink="false">{guid}</guid><link>{link}</link><title>{title}</title>'
            f"<pubDate>{format_datetime(NOW - timedelta(hours=1))}</pubDate></item>"
            for guid, link, title in self.entries.get(request.url.host.split(".")[0], [])
        )
        xml = f'<rss version="2.0"><channel><title>Feed</title>{rows}</channel></rss>'
        return httpx.Response(200, content=xml.encode())

    def poll(self, log: list[Entry], other: list[Entry] | None = None) -> list[Item]:
        self.entries = {"log": log, "other": other or []}
        poll_feeds()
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


def test_entries_sharing_a_link_are_all_stored(feeds: Feeds):
    assert _guids(feeds.poll([V1, V2, V3])) == ["tag:v1", "tag:v2", "tag:v3"]


def test_entries_with_the_very_same_link_are_all_stored(feeds: Feeds):
    same = [(guid, PAGE, title) for guid, _, title in (V1, V2)]
    assert _guids(feeds.poll(same)) == ["tag:v1", "tag:v2"]


def test_polling_shared_links_again_adds_nothing(feeds: Feeds):
    first = {it.id for it in feeds.poll([V1, V2])}
    assert len(first) == 2
    assert {it.id for it in feeds.poll([V2, V1])} == first


def test_stored_item_keeps_its_id_and_mark_when_its_link_becomes_shared(feeds: Feeds):
    (old,) = feeds.poll([V1])
    mark_processed([old.id], consumer="c")
    assert _guids(feeds.poll([V1, V2])) == ["tag:v1", "tag:v2"]
    assert old.id in {it.id for it in fetch_recent_items(since="7d")}
    assert _guids(fetch_recent_items(since="7d", exclude_processed_by="c")) == ["tag:v2"]


def test_shared_link_entry_polled_alone_later_is_not_stored_again(feeds: Feeds):
    both = {it.id for it in feeds.poll([V1, V2])}
    assert len(both) == 2
    assert {it.id for it in feeds.poll([V2])} == both


def test_new_guid_on_a_known_link_is_not_a_new_item(feeds: Feeds):
    """Some feeds change the guid each time they revise a story."""
    feeds.poll([("story#1", "https://log.example.com/story", "Will shops open?")])
    items = feeds.poll([("story#2", "https://log.example.com/story", "Which shops are open today")])
    assert _guids(items) == ["story#1"]


def test_same_link_in_two_feeds_is_one_item(feeds: Feeds):
    link = "https://example.com/story"
    assert len(feeds.poll([("a", link, "One headline")], [("b", link, "Another title")])) == 1


def test_dropping_a_new_guid_on_a_known_link_is_logged(
    feeds: Feeds, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    feeds.poll([V1])
    monkeypatch.setattr(logging.getLogger("aib_reader"), "propagate", True)
    with caplog.at_level("INFO", logger="aib_reader.api"):
        feeds.poll([V2])
    assert any("tag:v1" in m and "tag:v2" in m for m in caplog.messages)


def test_revised_guid_on_a_shared_link_is_not_a_new_item(feeds: Feeds):
    """The page was shared in the first fetch, and its entries have ids made with the guid."""
    feeds.poll([V1, V2])
    items = feeds.poll([("tag:v2-revised", V2[1], "Release two, corrected")])
    assert _guids(items) == ["tag:v1", "tag:v2"]


def test_entry_stored_alone_is_not_stored_again_from_a_second_feed(feeds: Feeds):
    feeds.poll([V1])
    assert _guids(feeds.poll([V1, V2], [V1, V2])) == ["tag:v1", "tag:v2"]


def test_shared_entry_is_not_stored_again_when_a_second_feed_has_it_alone(feeds: Feeds):
    feeds.poll([V1, V2], [V1, V2])
    assert _guids(feeds.poll([V1, V2], [V1])) == ["tag:v1", "tag:v2"]


def test_a_poll_that_stores_the_entry_first_is_noticed(feeds: Feeds, monkeypatch: pytest.MonkeyPatch):
    """Another poll stores the entry after this one has checked for it and before it inserts."""
    feeds.poll([("old", "https://log.example.com/old", "Something else")])
    real, pending = api_mod._is_repeat, [True]

    def other_poll_first(item: Item, earlier: Item) -> bool:
        if pending:
            pending.clear()
            feeds.poll([V1, V2])
        return real(item, earlier)

    monkeypatch.setattr(api_mod, "_is_repeat", other_poll_first)
    assert _guids(feeds.poll([V1])) == ["old", "tag:v1", "tag:v2"]
    assert not pending


def test_skip_log_does_not_name_a_link_that_is_not_stored(
    feeds: Feeds, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
):
    """An entry with no link gets its id from the guid, and a guid can look like a link."""
    feeds.poll([(PAGE, "", "No link here")])
    monkeypatch.setattr(logging.getLogger("aib_reader"), "propagate", True)
    with caplog.at_level("INFO", logger="aib_reader.api"):
        feeds.poll([("x", PAGE, "A link this time")])
    assert not any("stored with guid" in m for m in caplog.messages)


def test_shared_link_entries_with_the_same_title_are_both_stored_and_one_is_shown(feeds: Feeds, tmp_path: Path):
    """Ids and titles are separate checks: the same-feed title rule still hides a repeat."""
    assert len(feeds.poll([("a", PAGE, "Service update"), ("b", PAGE, "Service update")])) == 1
    with sqlite3.connect(tmp_path / "store.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 2
