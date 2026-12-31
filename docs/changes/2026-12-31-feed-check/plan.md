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

- **A page that is not a feed (E1, E2).** `_is_feed` decides. A page counts as a feed when it has
  a story with some content, or when it is built as an Atom, RSS or RDF feed.
- **A feed that never finishes (E3).** The request is cancelled after `FEED_DEADLINE_SECONDS`, or
  after the configured read timeout when that is longer.

## Limits
- The check is on how the page is built, not on what it says. An error message written as a feed,
  or as a story, counts as read.
- The cancellation waits its turn behind other work in the process. An answer that completes in
  the meantime is kept, because throwing away a good one helps nobody.
- Feeds wait for each other when there are more than the concurrency setting allows, so a whole
  refresh can take longer than one feed's limit.

## Steps
1. Tests, red. → verify: the new cases fail, the controls pass
2. The change. → verify: every command row of `evals.md`
3. Codex review and forge CI, merge, then update the local checkout the pipeline runs

## Deviations
- Codex rounds 1 to 3 each found another page that passed. The rule for one kind of page became a
  definition of a feed. Both new failures are also logged.
