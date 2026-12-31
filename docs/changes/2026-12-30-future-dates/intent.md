---
change: 2026-12-30-future-dates
status: accepted
track: T1
author: james
accepted_by: claude
linear: ASTGL-228
source: conversation
build: done
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
risk: low
risk_reason: "if the rule is wrong stories sort in the wrong order or miss a window; existing rows are untouched, but the rule can change which story a newly fetched duplicate is stored under"
touches:
  - aib_reader/store/sqlite.py
  - tests/test_store.py
  - CLAUDE.md
  - docs/changes/2026-12-30-future-dates/
---
# Intent: rank a future-dated story by when it was fetched

Track: T1, one ordering rule in the store. No new surface and no schema change.

## Problem
Finding 7 (P2) of the Codex round 7 review of aib-pipeline pull request 1. Queries used
the publish date when present and the fetch date otherwise. A future publish date could make a
story outrank current stories fetched later, and keep it eligible long after its fetch date
fell outside the requested window. With a limit, it could push current stories out of the
daily briefing.

## Proposed outcome
For ranking and time windows, a publish date later than the fetch date counts as the fetch
date.

## Affected users and systems
- Every caller of the recent and search queries.
- The search for duplicates. A story dated ahead leaves its pool with its fetch date, so a
  later copy can be stored as a story of its own.

## Constraints
- The stored dates, and the ones callers see on an item, do not change.
- A story with no publish date still counts from its fetch date.

## Out of scope
- Dates that are wrong but in the past.

## Success signals
- With `limit` 1, a current story is returned, not one dated a month ahead that was fetched
  before the current story was published.
