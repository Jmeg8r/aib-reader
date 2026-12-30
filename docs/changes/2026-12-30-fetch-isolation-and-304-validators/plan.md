---
change: 2026-12-30-fetch-isolation-and-304-validators
status: accepted
track: T1
intent: ./intent.md
linear: ASTGL-212
---
# Plan: isolate bad feed URLs in a poll and keep validators across a 304

## Files that change

- `tests/test_fetcher.py`: new tests (below).
- `tests/test_poll.py`: one end-to-end test for validator retention.
- `aib_reader/fetcher.py`: the fix.
- `docs/changes/2026-12-30-fetch-isolation-and-304-validators/intent.md`: `build:` and
  `touches:` updated in the building PR.

## Order of work

1. Red commit, tests only:
   - `test_malformed_url_is_isolated_in_batch` (parametrized over `http://[::1/feed`,
     `https://example.com:port/feed`, `ht!tp://x`): `fetch_many([bad, good])` returns two
     results; the bad one has `ok is False` and a non-empty `error`; the good one has
     `ok is True` and its items.
   - `test_unexpected_error_in_one_feed_is_isolated`: a transport handler that raises
     `RuntimeError` for one host; the other feed still returns `ok is True`.
   - `test_304_keeps_validators`: a feed with `etag` and `modified` set gets a 304; the
     result's `etag` and `modified` equal the feed's.
   - `test_304_prefers_validators_sent_with_the_304`: a 304 carrying a new `ETag` header
     returns that new value.
   - `test_poll_keeps_etag_across_304` (in `test_poll.py`): three polls against a route
     that answers 200 with an ETag, then 304 when the ETag is sent. The requests carry
     `If-None-Match` on polls 2 and 3, and the stored etag is the same after each poll.
   Run them and see each new test fail for the stated reason.
2. Fix commit, `aib_reader/fetcher.py`:
   - In `_fetch_one`, widen the `except` around `client.get` to
     `(httpx.HTTPError, httpx.InvalidURL, ValueError)`.
   - In `fetch_many`, wrap the `_guarded` body so any other `Exception` from one feed is
     logged with `log.exception` and returned as `FetchResult(ok=False, error=...)`.
     `asyncio.CancelledError` is a `BaseException` and still propagates.
   - In the 304 branch, return `etag=resp.headers.get("ETag") or feed.etag` and
     `modified=resp.headers.get("Last-Modified") or feed.modified`.
3. Update `intent.md` (`build: done`, `touches:`), run the full suite and ruff, push,
   open the PR, Codex review.

## Risks

- The catch-all in `_guarded` could hide a programming error as a per-feed failure. It
  logs the traceback and the feed shows as failing in `doctor`, so it is visible.
- Validators are fixed in the fetcher, not the store. A future second `Fetcher`
  implementation must echo validators on a 304 too; the test at the `poll_feeds` level
  pins the behaviour for the shipped one.

## Agent pattern

none

## Proof

- At the red commit, `uv run pytest tests/test_fetcher.py tests/test_poll.py` exits 1,
  and the only failures are the new tests.
- At the branch head, `uv run pytest` exits 0.
- At the branch head, `uv run ruff check .` exits 0.
- Codex review of the PR, posted verbatim with PASS.

## Options not taken

- `asyncio.gather(..., return_exceptions=True)`: the caller would then have to map
  exceptions back to feeds; converting inside `_guarded` keeps `FetchResult` the only
  return type.
- Keeping validators in `record_fetch_success` with `COALESCE`: it would also keep stale
  validators after a 200 that sends none.
- Validating URLs in `add_feed`: changes what the public function accepts; left for its
  own change.

## Deviations

- Codex review round 1 (commit 7a070ea) found that `https://example.com:port/feed` in
  `feeds.yaml` still aborted `poll_feeds`: `canonical_url` raised `ValueError` when
  reading the port (`aib_reader/dedup.py`), in `load_feeds_yaml`, before the fetcher was
  reached. The plan named `aib_reader/fetcher.py` as the only library file. Added:
  a guard in `canonical_url` that returns the stripped URL when the port cannot be
  parsed, `test_canonical_url_does_not_raise_on_unparseable_port` in
  `tests/test_dedup.py`, and `test_poll_isolates_malformed_feed_url` in
  `tests/test_poll.py`, which runs all three malformed URLs through the real
  load, upsert, fetch and store path. Red commit for these: 11e93e7.
