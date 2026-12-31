---
change: 2026-12-30-future-dates
status: accepted
accepted_by: james       # 2026-12-30, in conversation ("Accept both")
risk: low
note: written 2026-12-30 before any test or code commit; rows map to plan.md's Proof; E5 and E7 are pinned to 4fa3b46, the intent acceptance
---
# Evals: future-dates

Run from the repo root under bash, after `uv sync --extra dev`. A `\|` is an escaped `|`.

| ID | Req | Check | Kind | Command | Expected |
|----|-----|-------|------|---------|----------|
| E1 | order | with `limit` 1, a current story is returned and one dated a month ahead is not, with and without a category; search ranks the same way | command | uv run pytest -q "tests/test_store.py::test_a_future_dated_story_does_not_crowd_out_a_current_one" "tests/test_store.py::test_search_ranks_a_future_dated_story_by_when_it_was_fetched" | 0 |
| E2 | window | a story dated ahead leaves a time window once its fetch date does | command | uv run pytest -q "tests/test_store.py::test_a_future_dated_story_leaves_the_window_like_any_other" | 0 |
| E3 | duplicates | the search for duplicates uses the same rule for its order and its window | command | uv run pytest -q "tests/test_store.py::test_duplicate_candidates_rank_a_future_dated_story_by_when_it_was_fetched" "tests/test_store.py::test_duplicate_candidates_drop_a_future_dated_story_fetched_before_the_window" | 0 |
| E4 | control | a story with no publish date still sorts by its fetch date | command | uv run pytest -q "tests/test_store.py::test_a_story_without_a_publish_date_still_sorts_by_when_it_was_fetched" | 0 |
| E5 | all | the first commit after 4fa3b46 that touches `tests/` is a strict ancestor of the first that touches `aib_reader/` | command | t="$(git log --reverse --format=%H 4fa3b46..HEAD -- tests/ \| head -1)" && c="$(git log --reverse --format=%H 4fa3b46..HEAD -- aib_reader/ \| head -1)" && test -n "$t" && test -n "$c" && test "$t" != "$c" && git merge-base --is-ancestor "$t" "$c" | 0 |
| E6 | all | on that first tests commit, the tests in E1 to E3 fail because the future date wins, and E4 passes | james-check | - | comment on ASTGL-228 with the pytest output and the commit |
| E7 | scope | only the store, its tests, `CLAUDE.md` and this folder change after 4fa3b46 | command | ! git diff --name-only 4fa3b46 HEAD \| grep -v -e '^aib_reader/store/sqlite.py$' -e '^tests/test_store.py$' -e '^CLAUDE.md$' -e '^docs/changes/2026-12-30-future-dates/' | 0 |
| E8 | all | lint passes | command | uv run ruff check . | 0 |
| E9 | all | the whole suite passes and at least 165 tests ran | command | o="$(uv run pytest -q 2>&1)"; printf '%s\n' "$o" \| tail -1 \| grep -Eq '^(16[5-9]\|1[7-9][0-9]\|[2-9][0-9]{2}) passed' && ! printf '%s\n' "$o" \| tail -1 \| grep -Eq 'failed\|error' | 0 |
| E10 | all | a Codex review of the pull request has no open P1 or P2, and forge CI is green on the same commit | james-check | - | Codex output posted verbatim on the pull request with PASS |

## Baseline

Run 2026-12-31T01:22:30Z on `4fa3b46` with this file uncommitted.

- E1 to E4 rc=4: the named tests do not exist yet. The red run that matters is E6.
- E5 rc=1: no commit after the base touches the tests or the package.
- E9 rc=1: 157 tests exist, below the floor of 165 (8 new).
- E7 and E8 rc=0: controls.
