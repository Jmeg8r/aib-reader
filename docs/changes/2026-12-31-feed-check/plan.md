---
change: 2026-12-31-feed-check
status: accepted
track: T1
intent: ./intent.md
linear: ASTGL-234
---
# Plan: count only real feeds as read, and stop one that never finishes

## Design
Both changes are in `aib_reader/fetcher.py`. The eval rows in brackets test the exact behavior.

- **A page that is not a feed (E1, E2).** When feedparser finds no entries and no feed format, the
  result is a failed feed.
- **A feed that never finishes (E3).** The request gets `FEED_DEADLINE_SECONDS`, or the configured
  read timeout when that is longer.

## Limits
- A page that is a valid feed of something else still counts as read.
- Feeds wait for each other when there are more than the concurrency setting allows, so a whole
  refresh can take longer than one feed's limit.

## Steps
1. Tests, red. → verify: the new cases fail, the controls pass
2. The change. → verify: every command row of `evals.md`
3. Codex review and forge CI, merge, then update the local checkout the pipeline runs

## Deviations
None yet.
