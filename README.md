# aib-reader

**Self-owned RSS aggregation substrate for the ASTGL ecosystem.**

A small Python library (plus a thin local-stdio MCP server) that ingests RSS/Atom
feeds, deduplicates across them, and answers "what's new on these sources?" queries
by category, time window, and keyword. Built because Feedly gates its developer API
behind an enterprise tier — so we own the aggregation layer instead.

> Status: **v0.0 — scaffold.** Public API and CLI surface are stubbed; the storage,
> fetch, and dedup logic land in v0.0b. See [`tasks/todo.md`](tasks/todo.md) for the
> build sequence and the design doc referenced there for the full rationale.

Not just for one project. The same store is queried by `aib-pipeline` (the daily
AI-news briefing), and is meant to be reused by UpdateKit, ASTGL article research,
and any Claude Code agent that needs "what changed on these feeds?"

```mermaid
flowchart TD
    Feeds["config/feeds.yaml (canonical)<br/>+ OPML import"] --> Fetcher["fetcher.py<br/>feedparser ingest"]
    Fetcher --> Dedup["dedup.py<br/>rapidfuzz → canonical survivor"]
    Dedup --> Store[("Store<br/>local DB cache")]
    Store --> API["api.py<br/>recent_items · search · mark_processed (consumer-scoped)"]
    API --> CLI["cli.py (typer)<br/>fetch · list · search · doctor"]
    API --> MCP["mcp_server.py<br/>5-tool local-stdio MCP"]
    API --> Consumers["Consumers: aib-pipeline,<br/>UpdateKit, research agents"]
```

---

## The contract (the part other projects depend on)

`aib-reader` is a **library first**. Consumers import it directly — no MCP transport,
no running server:

```python
from aib_reader import fetch_recent_items, mark_processed, Item

# Newest-first, dedupped, filtered to a category and time window.
items: list[Item] = fetch_recent_items(since="24h", limit=100, category="AI World")

# ... a consumer does its work ...

# Consumer-scoped cursor: marking these processed does NOT hide them from a
# different consumer (e.g. UpdateKit or a research agent).
mark_processed([i.id for i in items], consumer="aib-pipeline")

# Next time, leave out what this consumer has already processed.
fresh = fetch_recent_items(since="24h", category="AI World", exclude_processed_by="aib-pipeline")
```

Processed items are returned unless `exclude_processed_by` names the consumer whose marks
to apply. The filter runs before `limit`.

`since` goes by publish date (by fetch date when an item has no publish date, or a later one),
so it misses a story published before the window and fetched inside it. `since_fetched` goes by
the time of the fetch that stored the item:

```python
# For a daily run: stored in the last two days and not yet processed by this consumer.
# The window is wider than a day because two runs are rarely exactly 24 hours apart.
fresh = fetch_recent_items(
    since_fetched="48h", category="AI World", exclude_processed_by="aib-pipeline"
)
```

Given both, an item must pass both, so `since` caps how old a late story can be. Given
neither, `since` is `"24h"`. Results are newest-published first either way, so late stories
come last: raise `limit` or name a category if they could fall past it.

The fetch that stored an item is not always the first to see it. A new feed's first fetch
leaves out entries older than 14 days (`AIB_READER_FIRST_FETCH_HORIZON_DAYS` changes that), and
a later fetch can store the ones the feed still lists.

Both accept a suffix duration (`"24h"`, `"7d"`, `"2w"`) or a timestamp. Times are kept to the
microsecond, and finer digits are dropped. `since_fetched` takes a date (`"2026-06-01"`) or a date
and time (`"2026-06-01T12:00:00Z"`; the seconds, a fraction and the offset are optional, and no
offset means UTC), and refuses any other form. `since` uses a looser ISO-8601
parser, which can read some other forms as a different time, so prefer these forms there too.

## CLI

```bash
uv run aib-reader fetch            # poll all active feeds, store + dedup new items
uv run aib-reader list             # list configured feeds (URL, category, last fetch)
uv run aib-reader search "Anthropic"   # keyword search across stored items
uv run aib-reader doctor           # per-feed health; deactivate permanently-dead feeds
```

## MCP (for interactive Claude Code / agents)

A local-stdio MCP server exposes the same functions as seven tools. Each tool maps
1:1 to a library function (`mcp_server.py` imports `api.py`, never the reverse — the
MCP SDK stays out of the library import path so the cron stays zero-overhead):

| MCP tool | Library function |
|---|---|
| `list_feeds()` | `list_feeds()` |
| `recent_items(limit, since, category, exclude_processed_by, since_fetched)` | `fetch_recent_items(since, limit, category, exclude_processed_by, since_fetched)` |
| `search_items(query, limit)` | `search_items(query, limit)` |
| `mark_processed(item_ids, consumer)` | `mark_processed(item_ids, consumer)` |
| `add_feed(url, category)` | `add_feed(url, category)` |
| `remove_feed(url)` | `remove_feed(url)` |
| `poll_feeds(categories)` | `poll_feeds(categories)` |

Register it user-scope in `~/.claude.json`:

```json
{
  "mcpServers": {
    "aib-reader": { "type": "stdio", "command": "aib-reader-mcp", "args": [], "env": {} }
  }
}
```

## Install (local dev)

```bash
uv sync --extra dev          # create venv + install deps
uv run aib-reader --help
uv run pytest
```

The feed list is `config/feeds.yaml` (generated from a Feedly OPML export; see
`config/feeds.yaml.example`). The SQLite store lives at `~/.aib-reader/store.db`.

## Design

Decisions (library-first, aggregation-query-only v1, all feeds ingested, from-scratch
SQLite behind a swappable `Store` interface, reference-not-adopt Horizon, consumer-scoped
cursors) are recorded in the approved design doc and mirrored in
[`tasks/todo.md`](tasks/todo.md).

## License

MIT
