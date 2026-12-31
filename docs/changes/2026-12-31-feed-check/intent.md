---
change: 2026-12-31-feed-check
status: accepted
track: T1
author: james
accepted_by: claude
linear: ASTGL-234
source: conversation
build: done
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
risk: low
risk_reason: "if the check is wrong a working feed is reported as failed and its new stories wait; stored stories are untouched"
touches:
  - aib_reader/fetcher.py
  - tests/test_fetcher.py
  - docs/changes/2026-12-31-feed-check/
---
# Intent: count only real feeds as read, and stop one that never finishes

Track: T1, two rules in the fetcher. No new surface.

## Problem
Findings 4 and 5 (P2) of Codex round 10 on aib-pipeline pull request 1. A login or error page
sent with HTTP 200 counts as a feed that was read, so a refresh that reached no feed looks fine.
And a feed that keeps sending a little data never reaches the read timeout, so the whole refresh
waits for it, and the pipeline's daily run with it.

## Proposed outcome
Such a page is a failed feed, within the limits plan.md states. After a minute, or the configured
read timeout when that is longer, a request is cancelled and is a failed feed. An answer that
completes before the cancellation arrives is kept. The other feeds are read as before.

## Constraints
- A real feed with no entries still counts as read, and stories are kept even when the page
  names no feed format.
- Tests make no network call.

## Out of scope
The dead feeds, and a limit on the size of a feed.

## Success signals
Both cases, run again, give a failed feed, beside a healthy one that is read.

## Open questions
None.
