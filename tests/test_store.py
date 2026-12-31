"""Tests for the SQLite store: feeds, items, dedup survivors, consumer cursors."""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone

import pytest

from aib_reader.dedup import content_hash, item_surrogate_id
from aib_reader.models import Feed, Item
from aib_reader.store.sqlite import SqliteStore

NOW = datetime(2026, 6, 2, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def store(tmp_path):
    s = SqliteStore(tmp_path / "store.db")
    s.init_schema()
    yield s
    s.close()


def _item(store_id, feed_id, title, *, canonical_url=None, published=NOW, summary="body"):
    return Item(
        id=store_id,
        feed_id=feed_id,
        title=title,
        summary=summary,
        canonical_url=canonical_url,
        published_at=published,
        fetched_at=NOW,
    )


# --- feeds -----------------------------------------------------------------


def test_upsert_feeds_is_idempotent_and_joins_categories(store):
    feed = Feed(id="f1", url="https://e.com/rss", title="E", categories=["AI World", "tech"])
    store.upsert_feeds([feed])
    store.upsert_feeds([feed])  # twice — must not duplicate
    feeds = store.list_feeds()
    assert len(feeds) == 1
    assert set(feeds[0].categories) == {"AI World", "tech"}


def test_upsert_preserves_runtime_state(store):
    feed = Feed(id="f1", url="https://e.com/rss", title="E", categories=["AI World"])
    store.upsert_feeds([feed])
    store.record_fetch_success(
        "f1", status=200, etag='"abc"', modified="Mon, 02 Jun 2026 00:00:00 GMT", fetched_at=NOW
    )
    # Re-upsert (e.g. a later poll reloading feeds.yaml) must keep etag/last_fetched.
    store.upsert_feeds([feed])
    reloaded = store.list_feeds()[0]
    assert reloaded.etag == '"abc"'
    assert reloaded.last_fetched_at is not None


def test_record_failure_increments_then_success_resets(store):
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss")])
    store.record_fetch_failure("f1", status=404, error="HTTP 404")
    store.record_fetch_failure("f1", status=404, error="HTTP 404")
    assert store.feed_health()[0]["consecutive_failures"] == 2
    store.record_fetch_success("f1", status=200, etag=None, modified=None, fetched_at=NOW)
    assert store.feed_health()[0]["consecutive_failures"] == 0


def test_deactivate_feed(store):
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss")])
    store.deactivate_feed("f1")
    assert store.list_feeds()[0].active is False


def test_delete_feed_removes_feed_and_items(store):
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss", categories=["AI World"])])
    store.add_item(_item("i1", "f1", "x"))
    store.mark_processed(["i1"], consumer="c1")
    store.delete_feed("f1")
    assert store.list_feeds() == []
    assert store.recent_items(since=NOW - timedelta(days=1), limit=50) == []
    # processed_items cascades away with the deleted item (item_id FK ON DELETE CASCADE).
    remaining = store.connect().execute("SELECT COUNT(*) AS n FROM processed_items").fetchone()["n"]
    assert remaining == 0


def test_delete_feed_repoints_cross_feed_duplicate_survivor(store):
    # Regression: a fuzzy duplicate in ANOTHER feed points at a survivor that lives
    # in the feed being deleted. Without the pre-delete repoint, the cascade drops
    # the survivor and the duplicate silently vanishes from every query.
    store.upsert_feeds([
        Feed(id="f1", url="https://a.com/rss", categories=["AI World"]),
        Feed(id="f2", url="https://b.com/rss", categories=["AI World"]),
    ])
    store.add_item(_item("surv", "f1", "Anthropic ships Claude 5", canonical_url="https://a.com/x"))
    store.add_item(_item("dup", "f2", "Anthropic ships Claude 5 today", canonical_url="https://b.com/y"))
    store.assign_survivor("dup", "surv")  # dup (in f2) -> survivor in f1
    store.delete_feed("f1")
    recent = store.recent_items(since=NOW - timedelta(days=1), limit=50)
    assert [it.id for it in recent] == ["dup"]  # promoted to its own survivor, still visible


def test_delete_feed_collapses_multi_duplicate_cluster_to_one_survivor(store):
    # Regression: TWO duplicates in different other feeds point at a survivor in
    # the deleted feed. The cluster must collapse to ONE elected survivor (the
    # story stays a single entry), not split into two independent survivors.
    store.upsert_feeds([
        Feed(id="f1", url="https://a.com/rss", categories=["AI World"]),
        Feed(id="f2", url="https://b.com/rss", categories=["AI World"]),
        Feed(id="f3", url="https://c.com/rss", categories=["AI World"]),
    ])
    store.add_item(_item("surv", "f1", "Anthropic ships Claude 5", canonical_url="https://a.com/x"))
    store.add_item(_item("dup_b", "f2", "Anthropic ships Claude 5 today", canonical_url="https://b.com/y"))
    store.add_item(_item("dup_c", "f3", "Anthropic ships Claude 5 now", canonical_url="https://c.com/z"))
    store.assign_survivor("dup_b", "surv")
    store.assign_survivor("dup_c", "surv")
    store.delete_feed("f1")
    recent = store.recent_items(since=NOW - timedelta(days=1), limit=50)
    # Exactly one survivor for the cluster: min("dup_b", "dup_c") == "dup_b".
    assert [it.id for it in recent] == ["dup_b"]


# --- items + queries -------------------------------------------------------


def test_add_item_and_recent_items_time_filter(store):
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss", categories=["AI World"])])
    store.add_item(_item("i_new", "f1", "Fresh", published=NOW))
    store.add_item(_item("i_old", "f1", "Stale", published=NOW - timedelta(days=10)))
    recent = store.recent_items(since=NOW - timedelta(days=1), limit=50)
    titles = {it.title for it in recent}
    assert "Fresh" in titles and "Stale" not in titles


def test_recent_items_category_filter(store):
    store.upsert_feeds([
        Feed(id="f1", url="https://a.com/rss", categories=["AI World"]),
        Feed(id="f2", url="https://b.com/rss", categories=["Politics"]),
    ])
    store.add_item(_item("a1", "f1", "AI thing"))
    store.add_item(_item("b1", "f2", "Politics thing"))
    ai = store.recent_items(since=NOW - timedelta(days=1), limit=50, category="AI World")
    assert [it.title for it in ai] == ["AI thing"]


def test_exact_duplicate_collapses_via_id(store):
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss")])
    canon = "https://e.com/post"
    sid = item_surrogate_id(canon, None, content_hash("t", "b"))
    store.add_item(_item(sid, "f1", "t", canonical_url=canon))
    store.add_item(_item(sid, "f1", "t", canonical_url=canon))  # same id -> ignored
    assert len(store.recent_items(since=NOW - timedelta(days=1), limit=50)) == 1


def test_fuzzy_duplicate_assigned_to_survivor(store):
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss", categories=["AI World"])])
    survivor = _item("surv", "f1", "Anthropic ships Claude 5", canonical_url="https://e.com/a")
    dup = _item("dup", "f1", "Anthropic ships Claude 5 today", canonical_url="https://e.com/b")
    store.add_item(survivor)
    store.add_item(dup)
    store.assign_survivor("dup", "surv")
    recent = store.recent_items(since=NOW - timedelta(days=1), limit=50)
    assert [it.id for it in recent] == ["surv"]  # dup excluded from queries


def test_search_items(store):
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss")])
    store.add_item(_item("i1", "f1", "Anthropic news", summary="about Claude"))
    store.add_item(_item("i2", "f1", "Weather report", summary="sunny"))
    assert [it.title for it in store.search_items("anthropic", 10)] == ["Anthropic news"]
    assert [it.title for it in store.search_items("claude", 10)] == ["Anthropic news"]


# --- consumer-scoped cursors ----------------------------------------------


def test_mark_processed_is_consumer_scoped(store):
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss")])
    store.add_item(_item("i1", "f1", "x"))
    assert store.mark_processed(["i1"], consumer="aib-pipeline") == 1
    assert store.mark_processed(["i1"], consumer="aib-pipeline") == 0  # idempotent
    # A different consumer is unaffected — its own cursor write still counts.
    assert store.mark_processed(["i1"], consumer="updatekit") == 1


# --- leaving out processed items ------------------------------------------

SINCE = NOW - timedelta(days=1)


@pytest.fixture
def two_items(store):
    """A newer and an older item, both in AI World."""
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss", categories=["AI World"])])
    store.add_item(_item("newer", "f1", "Newer story", published=NOW))
    store.add_item(_item("older", "f1", "Older story", published=NOW - timedelta(hours=2)))
    return store


def _ids(items):
    return [it.id for it in items]


def test_exclude_processed_hides_only_that_consumers_items(two_items):
    two_items.mark_processed(["newer"], consumer="aib-pipeline")
    mine = two_items.recent_items(since=SINCE, limit=50, exclude_processed_by="aib-pipeline")
    other = two_items.recent_items(since=SINCE, limit=50, exclude_processed_by="updatekit")
    assert _ids(mine) == ["older"]
    assert _ids(other) == ["newer", "older"]


def test_exclude_processed_with_category(two_items):
    # An unprocessed item elsewhere: the category filter must still leave it out.
    two_items.upsert_feeds([Feed(id="f2", url="https://p.com/rss", categories=["Politics"])])
    two_items.add_item(_item("politics", "f2", "Politics story", published=NOW))
    two_items.mark_processed(["newer"], consumer="aib-pipeline")
    for consumer, expected in (("aib-pipeline", ["older"]), ("updatekit", ["newer", "older"])):
        items = two_items.recent_items(
            since=SINCE, limit=50, category="AI World", exclude_processed_by=consumer
        )
        assert _ids(items) == expected


def test_exclude_processed_applies_before_limit(two_items):
    two_items.mark_processed(["newer"], consumer="aib-pipeline")
    for category in (None, "AI World"):
        items = two_items.recent_items(
            since=SINCE, limit=1, category=category, exclude_processed_by="aib-pipeline"
        )
        assert _ids(items) == ["older"]


def test_exclude_processed_covers_duplicate_group(two_items):
    two_items.mark_processed(["newer"], consumer="aib-pipeline")
    # A duplicate that arrives after the mark must not bring the story back.
    two_items.add_item(_item("dup", "f1", "Newer story, again", published=NOW))
    two_items.assign_survivor("dup", "newer")
    items = two_items.recent_items(since=SINCE, limit=50, exclude_processed_by="aib-pipeline")
    assert _ids(items) == ["older"]


def test_exclude_processed_refuses_an_empty_name(two_items):
    with pytest.raises(ValueError, match="exclude_processed_by"):
        two_items.recent_items(since=SINCE, limit=50, exclude_processed_by="")


def test_processed_items_are_returned_by_default(two_items):
    two_items.mark_processed(["newer"], consumer="aib-pipeline")
    assert _ids(two_items.recent_items(since=SINCE, limit=50)) == ["newer", "older"]


# --- stories dated in the future --------------------------------------------

LATER = NOW + timedelta(days=30)


@pytest.fixture
def future_dated(store):
    """One story whose feed dates it a month ahead, fetched a day before a current one."""
    store.upsert_feeds([Feed(id="f1", url="u1", title="AI", categories=["AI World"])])
    ahead = _item("ahead", "f1", "Story dated ahead", published=LATER)
    store.add_item(ahead.model_copy(update={"fetched_at": NOW - timedelta(days=1)}))
    store.add_item(_item("current", "f1", "Story of the day", published=NOW))
    return store


@pytest.mark.parametrize("category", [None, "AI World"])
def test_a_future_dated_story_does_not_crowd_out_a_current_one(future_dated, category):
    items = future_dated.recent_items(since=SINCE, limit=1, category=category)
    assert _ids(items) == ["current"]


@pytest.mark.parametrize("category", [None, "AI World"])
def test_a_future_dated_story_leaves_the_window_like_any_other(future_dated, category):
    since = NOW - timedelta(hours=12)
    items = future_dated.recent_items(since=since, limit=50, category=category)
    assert _ids(items) == ["current"]


def test_search_ranks_a_future_dated_story_by_when_it_was_fetched(future_dated):
    assert _ids(future_dated.search_items("story", 50)) == ["current", "ahead"]


def test_duplicate_candidates_rank_a_future_dated_story_by_when_it_was_fetched(future_dated):
    items = future_dated.recent_items_for_feed_categories(["AI World"], since=SINCE, limit=1)
    assert _ids(items) == ["current"]


def test_duplicate_candidates_drop_a_future_dated_story_fetched_before_the_window(future_dated):
    since = NOW - timedelta(hours=12)
    items = future_dated.recent_items_for_feed_categories(["AI World"], since=since)
    assert _ids(items) == ["current"]


def test_an_old_story_fetched_today_stays_outside_the_window(future_dated):
    # The rule is the earlier date, not the fetch date alone.
    future_dated.add_item(_item("old", "f1", "Old story", published=NOW - timedelta(days=10)))
    both = ["current", "ahead"]
    assert _ids(future_dated.recent_items(since=SINCE, limit=50)) == both
    assert _ids(future_dated.recent_items(since=SINCE, limit=50, category="AI World")) == both
    pool = future_dated.recent_items_for_feed_categories(["AI World"], since=SINCE)
    assert _ids(pool) == both


def test_a_story_fetched_exactly_at_the_cutoff_is_inside_the_window(future_dated):
    both = ["current", "ahead"]
    assert _ids(future_dated.recent_items(since=SINCE, limit=50)) == both
    assert _ids(future_dated.recent_items(since=SINCE, limit=50, category="AI World")) == both
    pool = future_dated.recent_items_for_feed_categories(["AI World"], since=SINCE)
    assert _ids(pool) == both


def test_a_future_dated_story_ranks_by_its_fetch_date_everywhere(future_dated):
    # Fetched a day ago, so it belongs after today's story and before one from two days ago.
    future_dated.add_item(_item("old", "f1", "Old story", published=NOW - timedelta(days=2)))
    since = NOW - timedelta(days=3)
    expected = ["current", "ahead", "old"]
    items = future_dated.recent_items(since=since, limit=50)
    assert _ids(items) == expected
    # The cap applies to ordering and time windows. The item keeps both of its dates.
    assert (items[1].published_at, items[1].fetched_at) == (LATER, NOW - timedelta(days=1))
    assert _ids(future_dated.recent_items(since=since, limit=50, category="AI World")) == expected
    assert _ids(future_dated.search_items("story", 50)) == expected
    pool = future_dated.recent_items_for_feed_categories(["AI World"], since=since)
    assert _ids(pool) == expected


def test_a_story_without_a_publish_date_still_sorts_by_when_it_was_fetched(store):
    store.upsert_feeds([Feed(id="f1", url="u1", title="AI", categories=["AI World"])])
    store.add_item(_item("dated", "f1", "Older", published=NOW - timedelta(hours=1)))
    store.add_item(_item("undated", "f1", "No date", published=None))
    early = _item("undated early", "f1", "No date, fetched earlier", published=None)
    store.add_item(early.model_copy(update={"fetched_at": NOW - timedelta(hours=2)}))
    expected = ["undated", "dated", "undated early"]
    assert _ids(store.recent_items(since=SINCE, limit=50)) == expected


# --- write transactions ---------------------------------------------------------


def test_item_batch_undoes_everything_on_an_exception(store: SqliteStore) -> None:
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss", categories=["AI World"])])
    with pytest.raises(RuntimeError), store.item_batch():
        store.add_item(_item("i1", "f1", "Half done"))
        store.mark_processed(["i1"], consumer="c")
        store.record_fetch_failure("f1", status=500, error="x")
        raise RuntimeError("stop")
    assert not store.item_exists("i1")
    assert store.connect().execute("SELECT COUNT(*) FROM processed_items").fetchone()[0] == 0
    assert store.feed_health()[0]["consecutive_failures"] == 0
    store.add_item(_item("i2", "f1", "After"))  # commits by itself again
    assert not store.connect().in_transaction


def test_a_writer_waits_sixty_seconds_for_the_lock(store: SqliteStore) -> None:
    """SQLite's Python default is 5 s, which a feed with thousands of new entries can exceed."""
    assert store.connect().execute("PRAGMA busy_timeout").fetchone()[0] == 60_000


def test_item_hidden_behind_a_feed_while_it_is_deleted_stays_visible(store: SqliteStore) -> None:
    """Another connection hides an item behind the feed's item after the deletion has looked
    for such items and before it deletes."""
    store.upsert_feeds([Feed(id=f, url=f"https://{f}.com/rss", categories=["AI World"]) for f in ("f1", "f2")])
    store.add_item(_item("first", "f1", "Same story"))

    def hide_behind_first() -> None:
        other = SqliteStore(store.db_path)
        with other.item_batch():
            other.add_item(_item("repeat", "f2", "Same story"))
            if other.item_exists("first"):
                other.assign_survivor("repeat", "first")
        other.close()

    pool = ThreadPoolExecutor(max_workers=1)
    hiding: list[Future[None]] = []
    locked_at_read: list[bool] = []

    def before_statement(sql: str) -> None:
        if sql.lstrip().startswith("SELECT id, canonical_item_id"):
            locked_at_read.append(store.connect().in_transaction)
        if sql.startswith("DELETE FROM feeds") and not hiding:
            hiding.append(pool.submit(hide_behind_first))
            wait(hiding, timeout=0.3)

    store.connect().set_trace_callback(before_statement)
    store.delete_feed("f1")
    pool.shutdown()
    hiding[0].result()
    assert locked_at_read == [True]
    assert [it.id for it in store.recent_items(since=SINCE, limit=10)] == ["repeat"]


def test_delete_feed_inside_a_batch_is_undone_with_it(store: SqliteStore) -> None:
    store.upsert_feeds([Feed(id="f1", url="https://e.com/rss", categories=["AI World"])])
    with pytest.raises(RuntimeError), store.item_batch():
        store.delete_feed("f1")
        raise RuntimeError("stop")
    assert [f.id for f in store.list_feeds()] == ["f1"]
