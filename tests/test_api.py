"""Tests for the public library functions against a throwaway store."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import ValidationError

from aib_reader import RecentItemsQuery, fetch_recent_items, mark_processed
from aib_reader._time import now_utc
from aib_reader.models import Feed, Item
from aib_reader.store.sqlite import SqliteStore


@pytest.fixture
def seeded(tmp_path, monkeypatch):
    db = tmp_path / "store.db"
    monkeypatch.setenv("AIB_READER_DB_PATH", str(db))
    monkeypatch.setenv("AIB_READER_FEEDS_CONFIG", str(tmp_path / "feeds.yaml"))
    now = now_utc()
    store = SqliteStore(db)
    store.init_schema()
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss", categories=["AI World"])])
    for item_id, age in (("newer", 0), ("older", 2)):
        store.add_item(Item(
            id=item_id, feed_id="f1", title=item_id, fetched_at=now,
            published_at=now - timedelta(hours=age),
        ))
    store.close()


def test_fetch_leaves_out_processed_items(seeded):
    mark_processed(["newer"], consumer="aib-pipeline")
    items = fetch_recent_items(since="24h", exclude_processed_by="aib-pipeline")
    assert [it.id for it in items] == ["older"]


def test_empty_consumer_is_refused(seeded):
    with pytest.raises(ValueError, match="exclude_processed_by"):
        fetch_recent_items(since="24h", exclude_processed_by="")


def test_query_model_carries_exclude_processed_by(seeded):
    mark_processed(["newer"], consumer="aib-pipeline")
    query = RecentItemsQuery(exclude_processed_by="aib-pipeline")
    assert [it.id for it in fetch_recent_items(**query.model_dump())] == ["older"]
    assert RecentItemsQuery().exclude_processed_by is None
    with pytest.raises(ValidationError):
        RecentItemsQuery(exclude_processed_by="")
