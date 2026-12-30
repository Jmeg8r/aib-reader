---
change: 2026-12-30-fuzzy-dedup
status: accepted
accepted_by: james       # 2026-12-30, in conversation ("Accept the evals")
risk: medium
note: written 2026-12-30 before any code or test; rows map to the Proof section of plan.md; E6 is pinned to 4f220fc
---
# Evals: fuzzy-dedup

Run from the repo root under bash. A `\|` is an escaped `|`: replace each with `|` before
running.

| ID | Req | Check | Kind | Command | Expected |
|----|-----|-------|------|---------|----------|
| E1 | whole titles | "D-Day" and "My Parents and D-Day" are different stories, and the threshold is 85 | command | uv run pytest -q "tests/test_dedup.py::test_extra_words_make_a_different_story" "tests/test_dedup.py::test_same_story_threshold_is_85" | 0 |
| E2 | numbers | two advisories or two dates that differ only in a number are different stories; a "- 9to5Mac" ending does not split a true repeat | command | uv run pytest -q "tests/test_dedup.py::test_different_numbers_are_different_stories" "tests/test_dedup.py::test_publisher_ending_with_digits_still_matches" | 0 |
| E3 | same feed | in one feed, similar but different titles all stay visible after a store run | command | uv run pytest -q "tests/test_poll.py::test_same_feed_similar_titles_all_stay_visible" | 0 |
| E4 | 12 hours | in one feed, the same title is hidden at exactly 12 hours apart and visible at 12 hours and 1 minute | command | uv run pytest -q "tests/test_poll.py::test_same_feed_repeat_hidden_at_12_hours" "tests/test_poll.py::test_same_feed_repeat_visible_past_12_hours" | 0 |
| E5 | control | a true repeat from another feed is still hidden | command | uv run pytest -q "tests/test_poll.py::test_cross_feed_repeat_still_hidden" "tests/test_poll.py::test_poll_feeds_dedups_cross_feed_story" | 0 |
| E6 | all | the first commit after 4f220fc that touches `tests/` is a strict ancestor of the first that touches `aib_reader/` | command | t="$(git log --reverse --format=%H 4f220fc..HEAD -- tests/ \| head -1)" && c="$(git log --reverse --format=%H 4f220fc..HEAD -- aib_reader/ \| head -1)" && test -n "$t" && test -n "$c" && test "$t" != "$c" && git merge-base --is-ancestor "$t" "$c" | 0 |
| E7 | all | on that first tests commit, every row of E1 to E4 fails on its assertion, and E5 passes | james-check | - | comment on ASTGL-224 with the pytest output and the commit |
| E8 | all | lint passes | command | uv run ruff check . | 0 |
| E9 | all | the whole suite passes and at least 119 tests ran | command | o="$(uv run pytest -q 2>&1)"; printf '%s\n' "$o" \| tail -1 \| grep -Eq '^(119\|1[2-9][0-9]\|[2-9][0-9]{2}) passed' && ! printf '%s\n' "$o" \| tail -1 \| grep -Eq 'failed\|error' | 0 |
| E10 | live data | the built rule, replayed read-only on the pairs hidden in the live store, keeps true repeats hidden and shows different stories, on the counts and a sample James can read | james-check | - | comment on the pull request |
| E11 | all | a Codex review of the pull request has no open P1 or P2 | james-check | - | Codex output posted verbatim on the pull request with PASS |

## Baseline

Run 2026-12-30T18:55:51Z on `4f220fc` with this file uncommitted. E9's floor was 116 then; it
is 119 now, and 108 tests exist, so the row fails either way.

- E1 to E5 rc=4: at least one named test does not exist yet. The red run that matters is E7.
- E6 rc=1: no commit after the base touches the tests or the package.
- E9 rc=1: 108 tests exist, below the floor.
- E8 rc=0: control.

## Trial

Built once in a throwaway clone to prove the rows can pass. Nothing from it is on this branch.

- Tests only: 9 failed and 110 passed. E1 to E4 each had a failing test, and E5 passed.
- With the rule: every command row rc=0, and 119 tests passed.
- Replayed read-only on the live store: 3,768 pairs stay hidden (278 same feed, 3,490 other
  feeds) and 3,404 would have been shown (3,076 and 328).
