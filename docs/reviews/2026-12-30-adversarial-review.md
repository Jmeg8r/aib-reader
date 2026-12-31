# Adversarial review of aib-reader

- Reviewed: `main` at `c232d7b`, whole codebase (not a diff).
- When: 2026-12-30T04:30Z.
- Method: every source file under `aib_reader/` read in full. Evidence is one of three
  kinds:
  - **Reproduced** by `docs/reviews/2026-12-30-adversarial-review-repro.py` against a
    temporary database and YAML: findings 1 to 11 and 14, each marked with its repro
    section.
    A section can show less than the finding's full text; the rest is read from the
    source. The main gaps: section A shows similarity scores and the
    `is_same_story` decision, not candidate selection, survivor assignment or the
    queries that then hide the row; section C exercises the ETag only, not
    Last-Modified; section D2 shows the failed poll, not the recovery steps; section F
    exercises the YAML loader, not the three API calls on top
    of it; section K prints the relative default path and does not start an MCP server;
    and for finding 14 the script shows the wildcard and empty-string searches, while
    `LIMIT -1` meaning "no limit" is SQLite's documented rule, which a one-row fixture
    cannot show.
  - **Measured** read-only on the live store `~/.aib-reader/store.db`: the counts in
    findings 1, 6 and 13 and in the status table. Counts are from the time of the
    review unless a later date is given; the store changes with every poll.
  - **Read from the source only**, with no executable confirmation: findings 12, 15,
    16 and the maintenance findings 17 to 20.

  Nothing in the live store or config was changed.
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
  `.mcp.json`, `AGENTS.md` and one file under `learnings/`. Forge PR 6 is closed as
  superseded; the GitHub mirror's PR 6, which the status table lists, is still open.
  `main` is no longer identical to `c232d7b`.
- **Finding 20 is partly closed.** PR 10 added tests for validator retention across a
  304 and for a malformed URL in a batch, at the fetcher and `poll_feeds` levels. The fix
  for finding 1 added tests for unrelated titles that a subset match wrongly joined, and
  the fix for finding 2 added tests for entries that share a link.
- **Finding 1 is fixed for new items** (Linear ASTGL-224), and **finding 3's missing read
  option is built** (forge PR 14, Linear ASTGL-219). **Finding 5's option for late arrivals
  is built** too (Linear ASTGL-229). Each finding's own section has the
  details.
- **Finding 2 is fixed for entries listed together in one fetch** (Linear ASTGL-226). Its
  section says what can still be missed.
- **Finding 19 is partly closed.** The fix for finding 2 stores each feed's items in one
  transaction, so a poll no longer commits once per item. The rest of finding 19 stands.
- **Everything else stands.** Findings 5 and 7 to 18 are not fixed, and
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
| Unmerged branches | `chore/compound-eng-setup` (2 commits not in `c232d7b`), `chore/gate-kit-sync-20261107`, `chore/track-gate-kit`, `docs/auto-refresh-20261106`, `docs/claude5-context-audit` |
| Main checkout | uncommitted: `.gitignore` edit plus 11 untracked gate-kit paths (`.github/`, `lefthook.yml`, `scripts/gitleaks-*`, `.mcp.json`, `AGENTS.md`, `learnings/`, ...) |
| `tasks/todo.md` | Step 0 still says "in progress"; Step 2 (OPML) unchecked though `opml.py` exists and is tested; the robustness gate in Step 3 is unchecked |
| MCP registration | project `.mcp.json` (untracked) only; no `aib-reader` entry under `mcpServers` in `~/.claude.json`, although `tasks/todo.md` records a user-scope registration |

The project's own "verify before done" rule asks for a clean `doctor`. It is not clean:
the worst feeds had failed 205 polls in a row.

## Findings that lose or hide data, or leave a consumer without what it assumes

### 1. Fuzzy dedup hides unrelated stories (repro A)

`dedup.py:100` scores titles with `fuzz.token_set_ratio`, which returns 100 whenever one
title's words are a subset of the other's (split on spaces, case-sensitive). `api.py:79`
treats a score of 92 or more as "same story" and hides the item being inserted behind
the first matching candidate already in the pool. That pool starts with up to 200
survivors whose feed shares a category with this one and whose publish time (or fetch
time, where that is missing) is no earlier than three days ago, newest first
(`store/sqlite.py:381-403`). There is no upper bound, so a story dated in the future is
eligible and sorts first. Survivors added earlier in the same batch follow
(`api.py:85`). The winner is the first match in that order, which need not be the oldest
story or the first one stored: on 2026-12-30, 1,420 of 7,172 hidden rows had a publish
time earlier than their survivor's.

- `'D-Day'` vs `'My Parents and D-Day'` scores 100.
- `'ALAS-2025-1983 (important): kernel'` vs `'ALAS-2025-1977 (important): kernel'` scores
  94.1. These are different security advisories.

On the live store, 3,761 of the 7,138 hidden rows have a title that differs from their
survivor's, and 3,337 hidden rows come from the same feed as their survivor. Examples
found there: five unrelated D-Day stories hidden behind a post titled "D-Day"; sixteen
distinct Amazon Linux advisories hidden behind one. While a row is hidden it does
not appear in `recent_items` or `search_items`.

The 3,761 is one subset worth checking, not a count of false matches and not a bound on
them. A retitled repost differs in title and is a true duplicate; and two rows with the
same title can be different stories, such as separate editions of a recurring post (on
2026-12-30, 172 hidden rows had the same title as their survivor but a different URL
and publish day).

Fix direction: use a score that penalizes unmatched extra words (`fuzz.ratio` or
`token_sort_ratio`; `token_set_ratio` is symmetric but ignores them when one title is a
subset), require a minimum title length, and never fuzzy-match two entries from the same
feed.

**Fixed for new items** in `docs/changes/2026-12-30-fuzzy-dedup/`. The rule built there
differs from the direction above: within one feed, the same title dated at most 12 hours
apart still counts as a repeat, and there is no minimum length. Items hidden before the fix
stay hidden.

### 2. Entries that share a link collapse into one item (repro B)

`item_surrogate_id` (`dedup.py:137`) prefers the canonical URL over the guid, and
`canonical_url` drops the fragment when it successfully normalizes a URL with a host
(`dedup.py:87`). A link without a host retains its fragment (`dedup.py:64-68`). A feed whose entries link to
`https://log.example.com/changelog#v1-0`, `https://log.example.com/changelog#v1-0-1` and
`https://log.example.com/changelog#v2-0`, with three distinct guids, stores one item. The other two are dropped as "exact duplicates" on every poll that
returns them, with no log line.

The same rule keeps one item and collapses every later entry for any feed whose entry
links all canonicalize to one URL (release notes, status pages, some podcasts).

Fix direction: when a feed supplies a guid, key on feed id plus guid; keep the canonical
URL for cross-feed matching only.

**Fixed for entries listed together** in `docs/changes/2026-12-30-shared-link-entries/`. The
rule built there differs from the direction above: only entries of one fetch that share a
link and have different guids get an id made from both. In one fetch of the live
feeds, keying every item on feed and guid would have stored 502 entries where 46 were
missing. An entry that is alone on its link in a fetch is still skipped when that link is
stored, since it may be a revised story. The skip is now logged when its own feed stored the
link under another guid.

### 3. Processed cursors are written and never read (repro G)

`mark_processed` inserts into `processed_items`. No query reads that table:
`recent_items` and `search_items` (`store/sqlite.py:405-445`) take no consumer and do no
join. After `mark_processed(ids, consumer="aib-pipeline")`, the same consumer gets the
same ids back from any query that still matches them.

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

**Built** in `docs/changes/2026-12-30-skip-processed/`, as `exclude_processed_by`. James
asked for it on 2026-12-30.

### 4. One malformed feed URL can abort the whole poll (repro D, D2)

Around the request, `_fetch_one` catches only `httpx.HTTPError` (`fetcher.py:228`).
`httpx.InvalidURL` is not a subclass of it, and `fetch_many` calls `asyncio.gather`
without `return_exceptions` (`fetcher.py:275`). `add_feed` validates nothing beyond
non-empty (`api.py:195`).

`add_feed("http://[::1/feed")` succeeds. The next `poll_feeds` that includes that feed
raises `InvalidURL`, and that poll stores no item from any other feed. With a daily cron
that polls every category, one such URL added through the MCP tool stops all ingest
until it is removed with `remove_feed`. Deleting its entry from the YAML by hand is not
enough, because the active row stays in the store (finding 7), and `remove_feed` then
finds nothing to remove, because it looks in the YAML first; the entry has to be put back
before `remove_feed` works. This contradicts the "per-feed errors are isolated" rule in `CLAUDE.md` and the `Fetcher` docstring.

Fix direction: catch `httpx.InvalidURL` and `ValueError` in `_fetch_one`, wrap
`_guarded` so nothing escapes, and reject unparseable URLs in `add_feed`.

### 5. An item published before the window but first seen now is missing from time queries (repro J)

Time filters use `COALESCE(published_at, fetched_at)` (`store/sqlite.py:414`, `424`). An
entry dated 30 hours ago that first appears in today's poll is stored and never returned
by `since="24h"`. Together with finding 3 there is no query that means "everything new
since my last run", which is what a daily consumer needs.

Fix direction: filter on `fetched_at` for the cron's query, or add a
`since_fetched` option. Decide together with finding 3.

**Built** in `docs/changes/2026-12-31-since-fetched/`, as `since_fetched`. James chose it over
changing `since`, which still goes by publish date, so a caller sees late stories only when it
asks for them.

## Findings that give wrong behaviour without losing data

### 6. A 304 response clears the stored ETag and Last-Modified (repro C)

The 304 branch returns a `FetchResult` with no validators (`fetcher.py:233`), and
`record_fetch_success` writes them unconditionally (`store/sqlite.py:289-290`). For a
feed that has not changed, on a server that honours validators, polls then alternate:
conditional, full, conditional, full. On the live store, 70 healthy feeds hold no
validator and 29 have `last_status = 304`. The 70 does not count the affected feeds: some
servers send no validators at all, and an affected feed holds one again after each full
fetch.

Fix: on 304, keep the existing validators.

### 7. Removing a feed from `feeds.yaml` by hand does not stop it being polled (repro E)

`poll_feeds` upserts the YAML into the store and then polls `store.list_feeds()`
(`api.py:106-108`). `upsert_feeds` never deletes or deactivates. A feed deleted from the
YAML stays active and is still fetched by every poll whose category filter matches it,
until something deactivates it or deletes it from the store. `CLAUDE.md` says the YAML
is canonical and the DB is a cache of it.

### 8. The same canonical URL in two feeds keeps only the first feed's categories (repro I)

When an `ai` feed and a `security` feed carry entries whose links resolve to the same
canonical URL, the article is stored once, under whichever feed's entry is processed
first. Within one poll that follows the store's feed order (by title). Links that differ
after canonicalization, for example by a `?format=amp` parameter, are stored separately.
In the repro that is the `ai` feed, so `fetch_recent_items(category="security")` never
returns the article. The two fixture feeds have no title, so their order there is not
pinned by anything; giving them titles that sort the `security` feed first files the
article under `security` only.

### 9. Hand-edited YAML is parsed loosely or crashes (repro F)

`opml.py:145-158`. Two different behaviours:

- **Silent misrouting.** `categories: ai` becomes `['a', 'i']`. Nothing fails: polling,
  adding and removing feeds all carry on, the feed is filed under two one-letter
  categories, and the next `add_feed`, or a `remove_feed` that removes a different feed,
  writes that back to the YAML.
- **Fatal errors.** `feeds:` with no entries raises `TypeError`, a bare-string entry
  raises `AttributeError`, and a numeric title raises a pydantic `ValidationError`. Each
  of these three stops `poll_feeds`, `add_feed` and `remove_feed`. The loader's
  docstring promises only that an entry with a missing url is skipped with a warning
  and is never fatal; these three shapes are outside that promise and are not handled.

### 10. The default feeds config path depends on the working directory (repro K)

`DEFAULT_FEEDS_CONFIG = Path("config/feeds.yaml")` (`config.py:15`). The repro prints
that relative path; what follows is read from the source. Neither the project
`.mcp.json` nor the launchd plist sets `AIB_READER_FEEDS_CONFIG`. The launchd
job is not affected, because it sets its working directory to the repo. An MCP server
started without that variable, from a directory that has no `config/feeds.yaml`, sees no
config: `poll_feeds` logs "nothing to poll", and `add_feed` creates a new one-feed
`config/feeds.yaml` in that directory.

### 11. One unknown id fails a whole `mark_processed` batch (repro G)

`store/sqlite.py:491-497` has no handling for the foreign-key error. A consumer holding
one stale id (for example an item removed by `remove_feed`) gets a raw
`sqlite3.IntegrityError`, and none of the marks in that batch are saved (the repro
counts the consumer's cursor rows after the failed call: zero).

### 12. `feeds.yaml` writes are not atomic and `add_feed` has no rollback

`write_feeds_yaml` opens the file with `"w"` (`opml.py:129`); a crash mid-write can leave
the canonical config truncated, and two concurrent writers can interleave. The writers are
`add_feed`, `remove_feed` and `import-opml`; the scheduled poll only reads the YAML.
Each rewrite drops hand-written comments and any key other than url, title and
categories. `add_feed`
writes the YAML and then the store with no rollback (`api.py:219-221`). `remove_feed`
rolls the YAML back only when `delete_feed` fails; it builds the store before that
handler (`api.py:252`), so a failure to open or initialise the store leaves the YAML
changed and the database unchanged.

### 13. Dead feeds are never retired

`doctor --deactivate` is the only command that marks a feed inactive, and nothing in the
repo runs it on a schedule (`remove_feed` deletes one feed at a time, by URL). At review
time 90 active feeds had five or more failures in a row, the worst 205; that measures
the current streak of each, not that all 90 failed on every poll. `aib-reader fetch`
exits 0 even when every feed fails with an error the fetcher isolates, such as a timeout
or an HTTP error (`cli.py:46-53`), so a cron cannot detect such a total
outage from the exit status alone; the printed counts and the returned `PollSummary` do
carry it. HTTP 429 counts toward the dead-feed threshold.

### 14. `limit` and search input are not validated (repro H)

`limit=-1` reaches SQLite as `LIMIT -1`, which means no limit: one MCP call can return
every survivor row that matches its time, category or search filter (up to the 163,868
survivors on the live store; the 7,138 hidden duplicates are never returned).
`search_items("%")` and `search_items("")` match every survivor that has a title or a
summary; a row with both NULL is not matched by `LIKE`.
`RecentItemsQuery` (`models.py:60`) declares `ge=1, le=1000`; the package exports it, but
nothing in the repo uses it to check a query.

### 15. Storage errors in the poll loop are not isolated per feed

`api.py:122-140`: an exception from `_store_with_dedup` or `record_fetch_*` for one feed
(for example inserting a new item for a feed that another process removed mid-poll, which
breaks the foreign key) ends the loop; later feeds were
fetched and are discarded. Not reproduced; read from the code.

### 16. `delete_feed` drops cursors when it re-elects a survivor

`store/sqlite.py:264-270`: the cursor rows of the deleted survivor go with it and are
not copied to the replacement. Queries never returned the replacement while it was
hidden, so it normally has no `processed_items` row, and a processed story becomes
unprocessed. No read shows this until finding 3 is fixed, but a
consumer can see it today in the return value of `mark_processed`: marking the promoted
survivor writes a new row and returns 1, where repeating a mark returns 0.

## Maintenance findings

17. Stale text and dead code: `cli.py:8-9` and `:29` say heavy commands are stubbed, and
    three `except NotImplementedError` handlers can never fire; `dedup.py:9-11` says
    survivor selection "lands in v0.0b"; `items.content_hash` is always written as NULL
    (`store/sqlite.py:361`); `site_url` is never read from or written to the YAML; the
    user agent hardcodes `0.0.1`.
18. The library installs its own stderr handler and sets `propagate = False` at import
    (`_logging.py:30-38`), so a host application's root-logger configuration does not
    reach these messages. A host can still configure the named `aib_reader` logger
    directly; the cost is that it has to know to.
19. Performance: one commit per inserted item and a second for each fuzzy duplicate
    (`store/sqlite.py:365`, `378`), and two extra queries per returned row
    (`store/sqlite.py:450-455`); every API call that reaches the store opens a new
    connection and re-runs the schema script (`api.py:42-47`).
20. Test gaps matching the findings: no test for validator retention across a 304, for a
    malformed URL in a batch, for entries sharing a link, or for an unrelated pair of
    titles that a subset match joins (the suite has a positive subset-title case).

## Suggested order

Findings 4 and 6 are small and safe. Finding 1 hides the most rows that can be counted
(the rows marked as duplicates); finding 2's losses happen before storage, so the
database cannot say how they compare.
Findings 2, 3 and 5 change item identity or the public contract and need a decision
before code. Finding 13 is an operations step, not a code change.
