---
change: 2026-12-31-feed-check
status: accepted
accepted_by: james       # 2026-12-31, in conversation ("Accept both")
risk: low
note: written 2026-12-31 before any test or code commit; E4 and E6 are pinned to fc9ac38, the plan acceptance
---
# Evals: feed-check

Run from the repo root under bash, after `uv sync --extra dev`. A `\|` is an escaped `|`.

| ID | Req | Check | Kind | Command | Expected |
|----|-----|-------|------|---------|----------|
| E1 | page | a login page, other XML, plain text or an empty body with HTTP 200 is a failed feed, and its validators are not kept | command | uv run pytest -q "tests/test_fetcher.py::test_a_page_that_is_not_a_feed_is_a_failed_feed" | 0 |
| E2 | page control | a real RSS or Atom feed with no entries is read, and entries are kept when the page names no format | command | uv run pytest -q "tests/test_fetcher.py::test_a_real_feed_with_no_entries_is_still_read" "tests/test_fetcher.py::test_stories_are_kept_when_the_page_names_no_format" | 0 |
| E3 | time | a feed that keeps sending data is stopped at the limit and a healthy one beside it is read; the limit is 60 seconds, or a longer configured read timeout | command | uv run pytest -q "tests/test_fetcher.py::test_a_feed_that_never_finishes_is_stopped_and_the_others_are_read" "tests/test_fetcher.py::test_a_feed_gets_a_minute_or_its_longer_read_timeout" | 0 |
| E4 | all | the first commit after fc9ac38 that touches `tests/` is a strict ancestor of the first that touches `aib_reader/` | command | t="$(git log --reverse --format=%H fc9ac38..HEAD -- tests/ \| head -1)" && c="$(git log --reverse --format=%H fc9ac38..HEAD -- aib_reader/ \| head -1)" && test -n "$t" && test -n "$c" && test "$t" != "$c" && git merge-base --is-ancestor "$t" "$c" | 0 |
| E5 | all | on that first tests commit, E1 and E3 fail because the behavior is missing, and E2 passes | james-check | - | comment on ASTGL-234 with the pytest output and the commit |
| E6 | scope | only the fetcher, its tests and this folder change after fc9ac38 | command | ! git diff --name-only fc9ac38 HEAD \| grep -v -e '^aib_reader/fetcher.py$' -e '^tests/test_fetcher.py$' -e '^docs/changes/2026-12-31-feed-check/' | 0 |
| E7 | all | lint passes | command | uv run ruff check . | 0 |
| E8 | all | the whole suite passes and at least 254 tests ran | command | o="$(uv run pytest -q 2>&1)"; printf '%s\n' "$o" \| tail -1 \| grep -Eq '^(25[4-9]\|2[6-9][0-9]\|[3-9][0-9]{2}) passed' && ! printf '%s\n' "$o" \| tail -1 \| grep -Eq 'failed\|error' | 0 |
| E9 | all | a Codex review of the pull request has no open P1 or P2, and the forge checks are green on the same commit | james-check | - | Codex output posted verbatim on the pull request with PASS |

## Baseline

On the base commit, E1 to E3 rc=4 (the named tests do not exist), E4 rc=1 (nothing committed yet)
and E8 rc=1 (245 tests, below the floor of 254). E6 and E7 rc=0 are controls.
