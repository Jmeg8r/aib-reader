---
change: 2026-12-31-since-fetched
status: accepted
track: T1
intent: ./intent.md
linear: ASTGL-229
---
# Plan: let a query ask for items by the fetch that stored them

## Files that change
- `aib_reader/store/sqlite.py`, `aib_reader/store/__init__.py`, `aib_reader/api.py`,
  `aib_reader/_time.py`, `aib_reader/models.py`, `aib_reader/mcp_server.py`
- New `tests/test_since_fetched.py`; `tests/test_mcp_server.py`, whose exact-call test gains
  the argument
- `README.md`, `docs/reviews/2026-12-30-adversarial-review.md` (finding 5 marked built)

## Order of work
1. James accepts `evals.md`.
2. **Red commit.** The tests, nothing under `aib_reader/`.
3. The store's `recent_items` takes `since_fetched` and lets `since` be None. Each one given adds
   its own condition to the query, so both apply before `LIMIT`.
4. `api.fetch_recent_items` takes `since_fetched` as its last argument, so positional calls keep
   working. With neither window given it uses `since="24h"`.
5. `parse_since` takes the argument's name for its error message.
6. `RecentItemsQuery` gains the field, and its `since` defaults to None for the same reason.
7. The MCP tool takes and logs it. Both windows use the type that keeps the exact text sent, so
   the text "null" is refused and not read as unset.
8. README and the review document.
9. Compare both windows on a copy of the live store. Run every row of `evals.md`. Push, open a
   forge pull request, Codex review, merge.

## Risks
- **`limit` can cut late stories.** Results stay newest-published first, so late stories come
  last. The median daily poll stores 807 visible items over all categories, above the default
  limit of 100. AI World never passed 47 in the 60 polls measured. The README says to raise
  `limit` or name a category.
- **A new feed arrives in bulk.** Its first fetch stores the entries inside its horizon (14 days
  unless `AIB_READER_FIRST_FETCH_HORIZON_DAYS` says otherwise), and a later fetch can store the
  older ones the feed still lists. All of them count as fetched when they were stored. Adding
  `since` caps their age.
- **A gap between runs.** Two daily runs are not exactly 24 hours apart. A consumer should ask for
  a wider window together with `exclude_processed_by`. The README example does this.

## Agent pattern
none

## Proof
The rows of `evals.md`: the new window, its edge, both windows together, the order against
`limit`, bad input, the entry points, the unchanged defaults, tests before code, lint, the whole
suite and the live comparison.

## Options not taken
- Changing what `since` means. It would change results for every current caller.
- `since_fetched` silently replacing `since` when both are given. Applying both keeps each
  argument meaning one thing, and gives a way to cap the age of late stories.
- Sorting by fetch date. All items of one feed's fetch share one fetch time, so the order within
  a feed would be arbitrary.

## Deviations
- Codex round 1: a value that is well formed but out of range raises a `ValueError` naming its
  argument, for `since` too. It raised an unnamed `OverflowError` before, or an unnamed
  `ValueError` for a number of thousands of digits.
- Codex round 1: both windows use one clock reading.
- Codex round 1: the option is described by the fetch that stored the item. "First fetched" was
  wrong for an entry that a new feed's first fetch had left out.
- Codex round 2: a timestamp with digits finer than a microsecond loses them, as it already did
  for `since`. That is now documented and tested, not changed: no stored time and no Python
  `datetime` can hold them.
- Codex rounds 3 and 4: `since_fetched` has its own parser, `parse_since_fetched`, and not the one
  `since` uses with another name in the message, as step 5 planned. That parser reads
  `"20260601120000"` as 20:00 and `"2026101 120000"` as a day in October. The new one accepts a
  duration, a date, or a date and time, and refuses everything else. The query model refuses
  values that are not text. `since` keeps its parser, because this change must not alter it;
  making it strict too would be a change of its own.
