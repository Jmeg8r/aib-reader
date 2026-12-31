---
change: 2026-12-31-since-fetched
status: accepted
accepted_by: james       # 2026-12-31, in conversation ("Accept the evals")
risk: low
note: written 2026-12-31 before any code or test on this branch; rows map to the Proof section of plan.md; E7 is pinned to c63fff2
---
# Evals: since-fetched

Run from the repo root under bash. A `\|` is an escaped `|`: replace each with `|` before
running.

| ID | Req | Check | Kind | Command | Expected |
|----|-----|-------|------|---------|----------|
| E1 | late stories | a story published before the window and fetched inside it is returned by since_fetched, with and without a category, and an item fetched exactly at the cutoff counts | command | uv run pytest -q "tests/test_since_fetched.py::test_since_fetched_returns_a_story_published_before_the_window" "tests/test_since_fetched.py::test_since_fetched_includes_an_item_fetched_exactly_at_the_cutoff" | 0 |
| E2 | both windows | given since and since_fetched, an item must pass both | command | uv run pytest -q "tests/test_since_fetched.py::test_since_and_since_fetched_together_both_apply" | 0 |
| E3 | processed items | items the consumer marked are left out before limit applies | command | uv run pytest -q "tests/test_since_fetched.py::test_since_fetched_leaves_out_processed_items_before_the_limit" | 0 |
| E4 | bad input | an empty or unreadable since_fetched raises an error that names it | command | uv run pytest -q "tests/test_since_fetched.py::test_invalid_since_fetched_is_refused_by_name" | 0 |
| E5 | entry points | the query model and the MCP tool pass since_fetched through, and the MCP tool keeps the text "null" as text | command | uv run pytest -q "tests/test_since_fetched.py::test_query_model_carries_since_fetched" "tests/test_since_fetched.py::test_mcp_tool_passes_since_fetched" | 0 |
| E6 | controls | since alone, and no window at all, return what they return today | command | uv run pytest -q "tests/test_since_fetched.py::test_since_alone_still_goes_by_publish_date" "tests/test_since_fetched.py::test_no_window_still_means_the_last_24_hours_by_publish_date" | 0 |
| E7 | all | the first commit after c63fff2 that touches `tests/` is a strict ancestor of the first that touches `aib_reader/` | command | t="$(git log --reverse --format=%H c63fff2..HEAD -- tests/ \| head -1)" && c="$(git log --reverse --format=%H c63fff2..HEAD -- aib_reader/ \| head -1)" && test -n "$t" && test -n "$c" && test "$t" != "$c" && git merge-base --is-ancestor "$t" "$c" | 0 |
| E8 | all | on that first tests commit, every test of E1 to E5 fails because the option does not exist, and E6 passes | james-check | - | comment on ASTGL-229 with the pytest output and the commit |
| E9 | all | lint passes | command | uv run ruff check . | 0 |
| E10 | all | the whole suite passes and at least 205 tests ran | command | o="$(uv run pytest -q 2>&1)"; printf '%s\n' "$o" \| tail -1 \| grep -Eq '^(20[5-9]\|2[1-9][0-9]\|[3-9][0-9]{2}) passed' && ! printf '%s\n' "$o" \| tail -1 \| grep -Eq 'failed\|error' | 0 |
| E11 | live data | on a copy of the live store, since_fetched returns every visible item fetched in the window, and since returns the same items as the code on main | james-check | - | comment on the pull request with the counts |
| E12 | all | a Codex review of the pull request has no open P1 or P2 | james-check | - | Codex output posted verbatim on the pull request with PASS |

## Baseline

Run 2026-12-31T13:22:25Z on `c63fff2` with this file uncommitted. 191 tests exist there.

- E1 to E6 rc=4: the named tests do not exist yet. The red run that matters is E8.
- E7 rc=1: no commit after the base touches the tests or the package.
- E10 rc=1: 191 tests exist, below the floor.
- E9 rc=0: control.

## Trial

Built once in a throwaway clone to prove the rows can pass. Nothing from it is on this branch.

- Tests only: 12 failed and 193 passed. Every test of E1 to E5 failed, and so did the existing
  test that lists the MCP tool's exact call. E6 passed.
- With the option: every command row rc=0, and 205 tests passed.
- With `since` itself changed to go by fetch date: E6 failed, and E2.
- With `since="24h"` always applied as well: E1, E3 and E5 failed.
- With the cutoff itself left out: E1 failed.
- On a copy of the live store, for the last daily poll: `since` returned 604 items and
  `since_fetched` 679, which is every visible item fetched in that window.
