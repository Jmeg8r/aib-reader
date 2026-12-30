# Adversarial review of aib-reader

- Reviewed: `main` at `c232d7b`, whole codebase (not a diff).
- When: 2026-12-30T04:30Z.
- Method: every source file under `aib_reader/` read in full. Evidence is one of three
  kinds, and each finding says which: **reproduced** by
  `docs/reviews/2026-12-30-adversarial-review-repro.py` against a temporary database and
  YAML (findings 1 to 11, marked with a repro section, and finding 14 in part: the script shows the wildcard and empty-string searches, while the `LIMIT -1` behaviour is SQLite's documented rule, not something its one-row fixture can show); **measured** read-only on
  the live store `~/.aib-reader/store.db` (the counts in findings 1, 6 and 13 and the
  status table); or **read from the source only**, with no executable confirmation
  (findings 12, 15, 16 and the maintenance findings 17 to 20). Nothing in the live store
  or config was changed.
- Run the reproductions: `uv run python docs/reviews/2026-12-30-adversarial-review-repro.py`
  (sections A to K; finding ids below name their section).

## Update, 2026-12-30, after this review

This document describes `main` at `c232d7b`. Since then:

- **Findings 4 and 6 are fixed** (forge PR 10, merged as `0d722cae`; Linear ASTGL-212).
  Rerun on the merged code, sections C, D and D2 of the reproduction script now show the
  fixed behaviour: the stored ETag survives a 304 on every poll, and a malformed feed URL
  becomes one failed feed while the healthy feed is still stored. The review also found
  a third path for finding 4, `canonical_url` raising on an unparseable port, fixed in
  the same PR.
- **The merge path changed.** The repo now tracks the secret-scan gate kit (PR 11) and
  the forge AI review gate (PR 12), so the "Main checkout" row of the status table below
  is out of date: the kit files are tracked and the checkout is clean apart from
  `.mcp.json`, `AGENTS.md` and one file under `learnings/`. PR 6 is closed as superseded,
  and `main` is no longer identical to `c232d7b`.
- **Finding 20 is partly closed.** PR 10 added tests for validator retention across a
  304 and for a malformed URL in a batch, at the fetcher and `poll_feeds` levels. Still
  untested: entries that share a link, and unrelated titles that a subset match wrongly
  joins (the existing dedup test covers only a true-duplicate and an unrelated pair).
- **Everything else stands.** Findings 1 to 3, 5 and 7 to 19 are not fixed, and
  `aib-reader doctor` still exits 1 with dead feeds.

## Status at review time

| Check | Result |
|---|---|
| `uv run pytest` | 85 passed |
| `uv run aib-reader doctor` | exit 1: 90 feeds over the failure threshold, the worst at 205 consecutive failures |
| Live store | 296 feeds (all active), 171,006 items, 7,138 marked as fuzzy duplicates, last poll 2026-12-28T13:00Z |
| Processed cursors | 121 rows, consumers `aib-pipeline` and `astgl-topics` |
| `main` vs `origin/main` | identical |
| Open PRs (GitHub mirror) | #5 `docs/claude5-context-audit` (last updated 2026-07-26), #6 `chore/track-gate-kit` (2026-08-12) |
| Unmerged branches | `chore/gate-kit-sync-20261107`, `chore/track-gate-kit`, `docs/auto-refresh-20261106`, `docs/claude5-context-audit` |
| Main checkout | uncommitted: `.gitignore` edit plus 11 untracked gate-kit paths (`.github/`, `lefthook.yml`, `scripts/gitleaks-*`, `.mcp.json`, `AGENTS.md`, `learnings/`, ...) |
| `tasks/todo.md` | Step 0 still says "in progress"; Step 2 (OPML) unchecked though `opml.py` exists and is tested; the robustness gate in Step 3 is unchecked |
| MCP registration | project `.mcp.json` (untracked) only; no `aib-reader` entry under `mcpServers` in `~/.claude.json`, although `tasks/todo.md` records a user-scope registration |

The project's own "verify before done" rule asks for a clean `doctor`. It is not clean,
and has not been for about 200 polls.

## Findings that lose or hide data, or leave a consumer without what it assumes

### 1. Fuzzy dedup hides unrelated stories (repro A)

`dedup.py:100` scores titles with `fuzz.token_set_ratio`, which returns 100 whenever one
title's words are a subset of the other's. `api.py:79` treats a score of 92 or more as
"same story" and hides the newer item behind the older one.

- `'D-Day'` vs `'My Parents and D-Day'` scores 100.
- `'ALAS-2025-1983 (important): kernel'` vs `'ALAS-2025-1977 (important): kernel'` scores
  94.1. These are different security advisories.

On the live store, 3,761 of the 7,138 hidden rows have a title that differs from their
survivor's, and 3,337 hidden rows come from the same feed as their survivor. Examples
found there: five unrelated D-Day stories hidden behind a post titled "D-Day"; sixteen
distinct Amazon Linux advisories hidden behind one. Hidden rows never appear in
`recent_items` or `search_items`.

Not every one of the 3,761 is wrong (a retitled repost differs too), so that number is a
ceiling, not a count of false matches.

Fix direction: use a symmetric score (`fuzz.ratio` or `token_sort_ratio`), require a
minimum title length, and never fuzzy-match two entries from the same feed.

### 2. Entries that share a link collapse into one item (repro B)

`item_surrogate_id` (`dedup.py:137`) prefers the canonical URL over the guid, and
`canonical_url` drops the fragment (`dedup.py:87`). A feed whose entries link to
`/changelog#v1-0`, `/changelog#v1-0-1` and `/changelog#v2-0` with three distinct guids
stores one item. The other two are dropped as "exact duplicates" on every poll, with no
log line.

The same rule drops any feed whose entries all link to one page (release notes, status
pages, some podcasts).

Fix direction: when a feed supplies a guid, key on feed id plus guid; keep the canonical
URL for cross-feed matching only.

### 3. Processed cursors are written and never read (repro G)

`mark_processed` inserts into `processed_items`. No query reads that table:
`recent_items` and `search_items` (`store/sqlite.py:405-445`) take no consumer and do no
join. After `mark_processed(ids, consumer="aib-pipeline")`, the same consumer gets the
same ids back.

What holds and what does not:

- The guarantee `README.md:44-46` states, that marking "does NOT hide them from a
  different consumer", holds. Cursor rows are scoped by consumer, and
  `tests/test_store.py::test_mark_processed_is_consumer_scoped` checks it.
- What is missing is the other half: a read that leaves out what one consumer has
  already processed. No API takes a consumer on the read side, so repro G cannot ask
  "what is new for aib-pipeline"; it shows that the only read there is ignores cursors.
- `aib_pipeline/source.py:40` says the mark is made "so tomorrow's run skips these
  items". The library gives it no way to do that, so the pipeline has to filter for
  itself or re-read what it already handled.

So this is a missing capability that the consumer already assumes, not a broken README
promise.

Fix direction: add an optional `consumer` to `fetch_recent_items` (and the MCP tool)
that excludes that consumer's processed survivors. This widens the public contract, so
it needs a deliberate decision.

### 4. One malformed feed URL aborts the whole poll (repro D, D2)

`_fetch_one` catches only `httpx.HTTPError` (`fetcher.py:228`). `httpx.InvalidURL` is not
a subclass of it, and `fetch_many` calls `asyncio.gather` without `return_exceptions`
(`fetcher.py:275`). `add_feed` validates nothing beyond non-empty (`api.py:195`).

`add_feed("http://[::1/feed")` succeeds. The next `poll_feeds` raises `InvalidURL`, and
no item from any other feed is stored. With a daily cron, one bad URL added through the
MCP tool stops all ingest until someone removes it by hand. This contradicts the
"per-feed errors are isolated" rule in `CLAUDE.md` and the `Fetcher` docstring.

Fix direction: catch `httpx.InvalidURL` and `ValueError` in `_fetch_one`, wrap
`_guarded` so nothing escapes, and reject unparseable URLs in `add_feed`.

### 5. An item published before the window but first seen now is invisible (repro J)

Time filters use `COALESCE(published_at, fetched_at)` (`store/sqlite.py:414`, `424`). An
entry dated 30 hours ago that first appears in today's poll is stored and never returned
by `since="24h"`. Together with finding 3 there is no query that means "everything new
since my last run", which is what a daily consumer needs.

Fix direction: filter on `fetched_at` for the cron's query, or add a
`since_fetched` option. Decide together with finding 3.

## Findings that give wrong behaviour without losing data

### 6. A 304 response clears the stored ETag and Last-Modified (repro C)

The 304 branch returns a `FetchResult` with no validators (`fetcher.py:233`), and
`record_fetch_success` writes them unconditionally (`store/sqlite.py:289-290`). Polls
alternate: conditional, full, conditional, full. On the live store, 70 healthy feeds
hold no validator and 29 have `last_status = 304`; the 70 is an upper bound, since some
servers send no validators at all.

Fix: on 304, keep the existing validators.

### 7. Removing a feed from `feeds.yaml` by hand does not stop it being polled (repro E)

`poll_feeds` upserts the YAML into the store and then polls `store.list_feeds()`
(`api.py:106-108`). `upsert_feeds` never deletes or deactivates. A feed deleted from the
YAML stays active and is fetched forever. `CLAUDE.md` says the YAML is canonical and the
DB is a cache of it.

### 8. The same article in two feeds keeps only the first feed's categories (repro I)

An article carried by an `ai` feed and a `security` feed is stored once, under the feed
polled first. `fetch_recent_items(category="security")` never returns it.

### 9. Hand-edited YAML is parsed loosely or crashes (repro F)

`opml.py:145-158`. Two different behaviours:

- **Silent misrouting.** `categories: ai` becomes `['a', 'i']`. Nothing fails: polling,
  adding and removing feeds all carry on, the feed is filed under two one-letter
  categories, and the next `add_feed` or `remove_feed` writes that back to the YAML.
- **Fatal errors.** `feeds:` with no entries raises `TypeError`, a bare-string entry
  raises `AttributeError`, and a numeric title raises a pydantic `ValidationError`. Each
  of these three stops `poll_feeds`, `add_feed` and `remove_feed`, although the docstring
  says malformed entries are "skipped with a warning, never fatal".

### 10. The default feeds config path depends on the working directory (repro K)

`DEFAULT_FEEDS_CONFIG = Path("config/feeds.yaml")` (`config.py:15`). Neither the project
`.mcp.json` nor the launchd plist sets `AIB_READER_FEEDS_CONFIG`. An MCP server started
from another directory sees no config: `poll_feeds` logs "nothing to poll", and
`add_feed` creates a new one-feed `config/feeds.yaml` in that directory.

### 11. One unknown id fails a whole `mark_processed` batch (repro G)

`store/sqlite.py:491-497` has no handling for the foreign-key error. A consumer holding
one stale id (for example an item removed by `remove_feed`) gets a raw
`sqlite3.IntegrityError` and none of its marks are saved.

### 12. `feeds.yaml` writes are not atomic and `add_feed` has no rollback

`write_feeds_yaml` opens the file with `"w"` (`opml.py:129`); a crash mid-write truncates
the canonical config, and two writers (cron and MCP) can interleave. Each rewrite drops
comments and any key other than url, title and categories. `add_feed` writes the YAML and
then the store with no rollback (`api.py:219-221`); `remove_feed` has one.

### 13. Dead feeds are never retired

`doctor --deactivate` is the only path and nothing runs it. 90 of 296 feeds fail on
every poll. `aib-reader fetch` exits 0 even when every feed fails (`cli.py:46-53`), so a
cron cannot detect a total outage. HTTP 429 counts toward the dead-feed threshold.

### 14. `limit` and search input are not validated

`limit=-1` reaches SQLite as `LIMIT -1`, which means no limit: one MCP call can return
every survivor row that matches its time, category or search filter (up to the 163,868
survivors on the live store; the 7,138 hidden duplicates are never returned). `search_items("%")` and `search_items("")` match everything.
`RecentItemsQuery` (`models.py:60`) declares `ge=1, le=1000` and is used nowhere.

### 15. Storage errors in the poll loop are not isolated per feed

`api.py:122-140`: an exception from `_store_with_dedup` or `record_fetch_*` for one feed
(for example a feed removed by another process mid-poll) ends the loop; later feeds were
fetched and are discarded. Not reproduced; read from the code.

### 16. `delete_feed` drops cursors when it re-elects a survivor

`store/sqlite.py:264-270`: the replacement survivor has no `processed_items` row, so a
processed story becomes unprocessed. Has no visible effect until finding 3 is fixed.

## Maintenance findings

17. Stale text and dead code: `cli.py:8-9` and `:29` say heavy commands are stubbed, and
    three `except NotImplementedError` handlers can never fire; `dedup.py:9-11` says
    survivor selection "lands in v0.0b"; `items.content_hash` is always written as NULL
    (`store/sqlite.py:361`); `site_url` is never read from or written to the YAML; the
    user agent hardcodes `0.0.1`.
18. The library installs its own stderr handler and sets `propagate = False` at import
    (`_logging.py:30-38`), so a host application such as aib-pipeline cannot route or
    silence these logs through its own logging config.
19. Performance: one commit per item (`store/sqlite.py:365`, `378`) and two extra
    queries per returned row (`store/sqlite.py:450-455`); every API call opens a new
    connection and re-runs the schema script (`api.py:42-47`).
20. Test gaps matching the findings: no test for validator retention across a 304, for a
    malformed URL in a batch, for entries sharing a link, or for subset titles.

## Suggested order

Findings 4 and 6 are small and safe. Finding 1 is the largest source of hidden data.
Findings 2, 3 and 5 change item identity or the public contract and need a decision
before code. Finding 13 is an operations step, not a code change.
