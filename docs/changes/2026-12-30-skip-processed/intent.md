---
change: 2026-12-30-skip-processed
status: accepted
track: T1
author: james
accepted_by: claude
linear: ASTGL-219
source: conversation
build: done
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
risk: low
risk_reason: "if the filter is wrong a consumer sees a story twice or misses one; the option is off by default and no stored row changes"
touches:
  - aib_reader/api.py
  - aib_reader/mcp_server.py
  - aib_reader/models.py
  - aib_reader/store/__init__.py
  - aib_reader/store/sqlite.py
  - tests/
  - README.md
  - docs/reviews/
  - docs/changes/2026-12-30-skip-processed/
---
# Intent: let a consumer leave out items it already processed

Track: T1, one optional argument on an existing function and its MCP tool. It is not a new
public surface, and every existing call behaves as before.

## Problem
Finding 3 of `docs/reviews/2026-12-30-adversarial-review.md`: `mark_processed` writes
cursors that no query reads, so the same consumer gets the same stories again.
aib-pipeline needs this for its daily run. James asked for it on 2026-12-30 ("Finish
finding 1", finding 1 of the aib-pipeline review). The review says widening the contract
needs a deliberate decision; that request is it.

## Proposed outcome
`fetch_recent_items(..., exclude_processed_by="aib-pipeline")` leaves out the items that
consumer has marked. The MCP `recent_items` tool takes the same option.

## Affected users and systems
- aib-pipeline, the first user of the option. Existing callers see no change.

## Constraints
- Off by default.
- One consumer's marks never hide an item from another.
- The filter applies before `limit`, so a page of used items cannot hide new ones.
- An empty consumer name is refused, as `mark_processed` already does.
- No schema change.

## Out of scope
- `search_items`.
- Marks lost when `remove_feed` deletes the item that stood for a group of duplicates. The
  replacement would look new. Removing a feed is rare and done by hand.
- The other findings in that review.

## Success signals
- The new tests for the option fail on `1295004`, the control for the unchanged default
  passes there, and all of them pass on the branch.
- `uv run pytest` passes with at least 104 tests, and `uv run ruff check .` is clean.

## Open questions
None.
