---
change: 2026-12-30-fetch-isolation-and-304-validators
status: accepted
accepted_by: james
risk: low
note: Written 2026-12-30 before any code. Rows map to plan.md Proof lines. E1 is pinned to the red commit, which does not exist yet; its SHA is recorded in the PR description when it is made.
---
# Evals: fetch-isolation-and-304-validators

| ID | Req | Check | Kind | Command | Expected |
|----|-----|-------|------|---------|----------|
| E1 | Proof 1 | At the red commit (tests only), the new tests fail and nothing else does | command | `uv run pytest tests/test_fetcher.py tests/test_poll.py` | 1, with failures only in `test_malformed_url_is_isolated_in_batch`, `test_unexpected_error_in_one_feed_is_isolated`, `test_304_keeps_validators`, `test_304_prefers_validators_sent_with_the_304`, `test_poll_keeps_etag_across_304` |
| E2 | Proof 2 | At the branch head, the whole suite passes | command | `uv run pytest` | 0 |
| E3 | Proof 3 | At the branch head, lint is clean | command | `uv run ruff check .` | 0 |
| E4 | Proof 4 | Codex review of the PR | james-check | - | Codex output posted verbatim as a PR comment with PASS |
