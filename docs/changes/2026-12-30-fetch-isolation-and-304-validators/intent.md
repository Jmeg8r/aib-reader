---
change: 2026-12-30-fetch-isolation-and-304-validators
status: accepted
track: T1
author: james
accepted_by: claude
linear: ASTGL-212
source: conversation
build: done
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
risk: low
risk_reason: "If the fix is wrong, a poll either still aborts on a bad URL or refetches unchanged feeds, which is today's behaviour; no stored item is changed or removed."
touches:
  - aib_reader/dedup.py
  - aib_reader/fetcher.py
  - tests/test_dedup.py
  - tests/test_fetcher.py
  - tests/test_poll.py
---
# Intent: isolate bad feed URLs in a poll and keep validators across a 304

## Problem

James asked for the two small safe bugs from the adversarial review to be fixed:
"bad-URL poll abort, 304 clearing ETags" (review findings 4 and 6, written up on the
`docs/adversarial-review-20261230` branch as `docs/reviews/2026-12-30-adversarial-review.md`).

1. One malformed feed URL aborts the whole poll. `HttpxFetcher._fetch_one` catches only
   `httpx.HTTPError`. `httpx.InvalidURL` and `ValueError` are not subclasses of it, and
   `fetch_many` gathers without isolating exceptions. With `http://[::1/feed` in the
   feed list, `poll_feeds` raises and stores nothing from any feed.
2. A 304 clears the stored validators. The 304 branch returns a `FetchResult` with no
   `etag` or `modified`, and `poll_feeds` writes those back through
   `record_fetch_success`. The next poll is unconditional, so conditional GET works on
   every other poll only.

## Proposed outcome

- A feed whose URL cannot be requested becomes one failed feed (`ok=False`, with the
  error text), counted in `feeds_failed` and recorded by `record_fetch_failure`. Every
  other feed in the batch is fetched and stored as usual.
- After a 304, the feed keeps its ETag and Last-Modified, so the following poll is
  conditional again.

## Affected users and systems

- The daily cron and the `poll_feeds` MCP tool, through `aib_reader.api.poll_feeds`.
- aib-pipeline, which reads what the poll stores. No public signature changes.

## Constraints

- The public contract (`fetch_recent_items`, `mark_processed`, `Item`, the MCP tools)
  does not change.
- Per-feed errors are logged, never swallowed silently (project CLAUDE.md).
- A 200 response that carries no validators still clears stored ones, as now.
- No schema change and no change to stored items.

## Out of scope

- Rejecting malformed URLs in `add_feed`. A bad URL will show up as a failing feed in
  `doctor` instead.
- Isolating storage errors in the `poll_feeds` loop (review finding 15).
- Every other review finding.

## Success signals

- New tests fail on the commit that adds them and pass after the fix:
  `uv run pytest tests/test_fetcher.py tests/test_poll.py` exits 0 at the branch head.
- `uv run pytest` exits 0 and `uv run ruff check .` exits 0.

## Open questions

- None.
