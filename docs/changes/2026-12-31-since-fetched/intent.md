---
change: 2026-12-31-since-fetched
status: accepted
track: T1
author: james
accepted_by: claude
linear: ASTGL-229
source: conversation
build: not-started
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
risk: low
risk_reason: "if the new window is wrong a consumer that asks for it misses a story or sees an old one; calls that do not use it behave as before and no stored row changes"
touches:
  - aib_reader/_time.py
  - aib_reader/api.py
  - aib_reader/mcp_server.py
  - aib_reader/models.py
  - aib_reader/store/__init__.py
  - aib_reader/store/sqlite.py
  - tests/
  - README.md
  - docs/reviews/
  - docs/changes/2026-12-31-since-fetched/
---
# Intent: let a query ask for items by when they were first fetched

Track: T1, one optional argument on an existing function and its MCP tool, as in
`2026-12-30-skip-processed`. No schema change.

## Problem
Finding 5 of `docs/reviews/2026-12-30-adversarial-review.md`. `since` goes by publish date. A
story published 30 hours ago that is first fetched today is stored, and `since="24h"` never
returns it.

Measured read-only on the live store on 2026-12-31, over the 60 most recent daily polls, asking
at the end of each for the last 24 hours:
- **All categories:** 47,351 visible items were fetched. `since` returned 41,139 and missed 6,212,
  about 13%.
- **AI World:** 896 were fetched. `since` returned 779 and missed 117.

Missed days add to this: a poll after a 48-hour gap stores a day of stories that are already
older than 24 hours.

James chose a new option over changing `since` ("Yes start with since_fetched").

## Proposed outcome
- `fetch_recent_items(since_fetched="24h")` returns the items first fetched in the last 24 hours,
  whatever their publish date. The MCP `recent_items` tool and `RecentItemsQuery` take it too.
- Given both `since` and `since_fetched`, an item must pass both.
- Given neither, the window is `since="24h"`, as today.
- Results stay newest-published first.

## Affected users and systems
No current caller changes. `aib-pipeline` sees late stories only once it asks for them, which is
a change in that repo.

## Constraints
- A call that uses only `since`, or no window, returns what it returns today.
- `since` has to default to None, so that `since_fetched` alone is not also cut to 24 hours by
  publish date. An explicit `since=None`, an error today, now counts as not given.
- An invalid `since_fetched` raises `ValueError` naming it.
- No schema change and no `mcp` import in the library path.

## Out of scope
- Using the option in `aib-pipeline`.
- `search_items`, which has no time window.
- Sorting by fetch date.

## Success signals
- The rows of `evals.md` pass.
- On a copy of the live store, `since_fetched` returns every visible item fetched in the window
  and `since` returns the same items as before.

## Open questions
None.
