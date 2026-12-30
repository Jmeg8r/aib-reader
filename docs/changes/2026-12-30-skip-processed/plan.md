---
change: 2026-12-30-skip-processed
status: accepted
track: T1
intent: ./intent.md
linear: ASTGL-219
---
# Plan: let a consumer leave out items it already processed

## Files that change
- `aib_reader/store/sqlite.py`, `aib_reader/store/__init__.py`, `aib_reader/api.py`,
  `aib_reader/mcp_server.py`
- `tests/test_store.py`, `tests/test_mcp_server.py`, new `tests/test_api.py`
- `README.md`, `docs/reviews/2026-12-30-adversarial-review.md` (finding 3 marked built)

## Order of work
1. James accepts `evals.md`.
2. **Red commit.** The tests named in `evals.md`, nothing under `aib_reader/`.
   `test_recent_items_reorders_args_to_library` gains the new argument, since it lists the
   exact call.
3. `Store.recent_items` and the SQLite store take `exclude_processed_by: str | None = None`.
   When set, both queries add a `NOT EXISTS` on `processed_items` for that consumer, inside
   the query and so before `LIMIT`. The existing primary key covers the lookup.
4. `api.fetch_recent_items` passes it through and raises `ValueError` on an empty name, so a
   blank setting cannot silently turn the filter off.
5. The MCP `recent_items` tool takes and logs the same option.
6. README: the example, the contract table and one sentence on the default.
7. Run every row of `evals.md`. Push, open a forge pull request, Codex review, merge.

## Risks
- Marks sit on the item that stands for a group of duplicates, and queries return only that
  item, so one mark covers the group. A test pins this.

## Agent pattern
none

## Proof
The rows of `evals.md`: the filter, its scope, its order against `limit`, the unchanged
default, both entry points, tests before code, lint and the whole suite.

## Options not taken
- Naming it `consumer`, as the review suggested. On a read that looks like "who is asking",
  not "what to hide".
- Filtering in aib-pipeline. It cannot see the cursors, and filtering after `limit` could
  drop new stories.

## Deviations
- `evals.md` was reopened once to add a missing `-q` to E8, before any code commit.
- Both halves were rehearsed in a scratch clone first, where the command rows E1 to E5, E7
  and the corrected E8 passed. E6 and E9 need the real commits and the pull request.
- Codex round 1: the empty-name check moved from the API into the store, so direct callers
  get it too, and the exported `RecentItemsQuery` gained the field.
- Known limit: through MCP, a consumer named `null` cannot be excluded, because the SDK
  reads the text "null" in any optional argument as unset (`category` too). Typing the
  argument as plain text would fix that but refuse a real JSON null, which clients send for
  unset options. The tool's description states the limit, and a test pins it.
