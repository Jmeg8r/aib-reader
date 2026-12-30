---
change: 2026-12-30-skip-processed
status: accepted
accepted_by: james       # 2026-12-30, in conversation ("Accept the fix")
risk: low
note: written 2026-12-30 before any test or code commit; rows map to plan.md's Proof; E5 is pinned to 27c73fe, the intent acceptance
---
# Evals: skip-processed

Run from the repo root under bash, after `uv sync --extra dev`. A `\|` is an escaped `|`.

| ID | Req | Check | Kind | Command | Expected |
|----|-----|-------|------|---------|----------|
| E1 | filter | a consumer's marked items are left out, with and without a category, and another consumer still gets them | command | uv run pytest -q "tests/test_store.py::test_exclude_processed_hides_only_that_consumers_items" "tests/test_store.py::test_exclude_processed_with_category" | 0 |
| E2 | order | with `limit` 1 and the newest item marked, the next new item is returned; one mark covers a whole duplicate group | command | uv run pytest -q "tests/test_store.py::test_exclude_processed_applies_before_limit" "tests/test_store.py::test_exclude_processed_covers_duplicate_group" | 0 |
| E3 | default | without the option, marked items are still returned (control) | command | uv run pytest -q "tests/test_store.py::test_processed_items_are_returned_by_default" | 0 |
| E4 | entry points | the library function filters end to end and refuses an empty name, and the MCP tool passes the option through | command | uv run pytest -q "tests/test_api.py::test_fetch_leaves_out_processed_items" "tests/test_api.py::test_empty_consumer_is_refused" "tests/test_mcp_server.py::test_recent_items_passes_exclude_processed_by" | 0 |
| E5 | all | the first commit after 27c73fe that touches `tests/` is a strict ancestor of the first that touches `aib_reader/` | command | t="$(git log --reverse --format=%H 27c73fe..HEAD -- tests/ \| head -1)" && c="$(git log --reverse --format=%H 27c73fe..HEAD -- aib_reader/ \| head -1)" && test -n "$t" && test -n "$c" && test "$t" != "$c" && git merge-base --is-ancestor "$t" "$c" | 0 |
| E6 | all | on that first tests commit, the tests in E1, E2 and E4 fail because the option is missing, and E3 passes | james-check | - | comment on ASTGL-219 with the pytest output and the commit |
| E7 | all | lint passes | command | uv run ruff check . | 0 |
| E8 | all | the whole suite passes and at least 104 tests ran | command | o="$(uv run pytest -q 2>&1)"; printf '%s\n' "$o" \| tail -1 \| grep -Eq '^(10[4-9]\|1[1-9][0-9]\|[2-9][0-9]{2}) passed' && ! printf '%s\n' "$o" \| tail -1 \| grep -Eq 'failed\|error' | 0 |
| E9 | all | a Codex review of the pull request has no open P1 or P2 | james-check | - | Codex output posted verbatim on the pull request with PASS |

## Baseline

Run 2026-12-30T15:28:24Z on `27c73fe` with this file uncommitted.

- E1 to E4 rc=4: at least one named test does not exist yet. The red run that matters is E6.
- E5 rc=1: no commit after the base touches the tests or the package.
- E8 rc=1: 96 tests exist, below the floor of 104 (8 new).
- E7 rc=0: control.

## Reopened

Accepted at f4ff44f, then reopened before any code commit. E8 ran `uv run pytest` without
`-q`, so its last line started with `=====` and the pattern could never match. The row
failed on a working trial with 104 tests passing. Only `-q` was added; no other row changed.
