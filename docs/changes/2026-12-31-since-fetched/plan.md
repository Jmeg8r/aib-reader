---
change: 2026-12-31-since-fetched
status: accepted
track: T1
intent: ./intent.md
linear: ASTGL-229
---
# Plan: let a query ask for items by when they were first fetched

## Files that change
- `aib_reader/store/sqlite.py`, `aib_reader/store/__init__.py`, `aib_reader/api.py`,
  `aib_reader/_time.py`, `aib_reader/models.py`, `aib_reader/mcp_server.py`
- New `tests/test_since_fetched.py`; `tests/test_mcp_server.py`, whose exact-call test gains
  the argument
- `README.md`, `docs/reviews/2026-12-30-adversarial-review.md` (finding 5 marked fixed)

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
- **A new feed arrives all at once.** Its first fetch stores up to 14 days of stories, all
  fetched now. Adding `since` caps their age.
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
