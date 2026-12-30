---
change: 2026-12-30-shared-link-entries
status: accepted
accepted_by: james       # 2026-12-30, in conversation ("Accept the evals")
risk: medium
note: written 2026-12-30 before any code or test on this branch; rows map to the Proof section of plan.md; E6 is pinned to 3c6f733
---
# Evals: shared-link-entries

Run from the repo root under bash. A `\|` is an escaped `|`: replace each with `|` before
running.

| ID | Req | Check | Kind | Command | Expected |
|----|-----|-------|------|---------|----------|
| E1 | shared links | entries of one feed that share a page are all stored, whether their links differ after the # or not at all | command | uv run pytest -q "tests/test_shared_links.py::test_entries_sharing_a_link_are_all_stored" "tests/test_shared_links.py::test_entries_with_the_very_same_link_are_all_stored" | 0 |
| E2 | no repeats | polling the same entries again adds nothing, and neither does polling one of them alone | command | uv run pytest -q "tests/test_shared_links.py::test_polling_shared_links_again_adds_nothing" "tests/test_shared_links.py::test_shared_link_entry_polled_alone_later_is_not_stored_again" | 0 |
| E3 | old ids | an item stored before its link became shared keeps its id and its processed mark, and the new entry is stored | command | uv run pytest -q "tests/test_shared_links.py::test_stored_item_keeps_its_id_and_mark_when_its_link_becomes_shared" | 0 |
| E4 | log | an entry skipped because its feed has the link under another guid is logged with both guids | command | uv run pytest -q "tests/test_shared_links.py::test_dropping_a_new_guid_on_a_known_link_is_logged" | 0 |
| E5 | controls | a story revised under a new guid stays one item, and one link in two feeds stays one item | command | uv run pytest -q "tests/test_shared_links.py::test_new_guid_on_a_known_link_is_not_a_new_item" "tests/test_shared_links.py::test_same_link_in_two_feeds_is_one_item" | 0 |
| E6 | all | the first commit after 3c6f733 that touches `tests/` is a strict ancestor of the first that touches `aib_reader/` | command | t="$(git log --reverse --format=%H 3c6f733..HEAD -- tests/ \| head -1)" && c="$(git log --reverse --format=%H 3c6f733..HEAD -- aib_reader/ \| head -1)" && test -n "$t" && test -n "$c" && test "$t" != "$c" && git merge-base --is-ancestor "$t" "$c" | 0 |
| E7 | all | on that first tests commit, every row of E1 to E4 fails on its assertion, and E5 passes | james-check | - | comment on ASTGL-226 with the pytest output and the commit |
| E8 | all | lint passes | command | uv run ruff check . | 0 |
| E9 | all | the whole suite passes and at least 165 tests ran | command | o="$(uv run pytest -q 2>&1)"; printf '%s\n' "$o" \| tail -1 \| grep -Eq '^(16[5-9]\|1[7-9][0-9]\|[2-9][0-9]{2}) passed' && ! printf '%s\n' "$o" \| tail -1 \| grep -Eq 'failed\|error' | 0 |
| E10 | live data | the measured fetch, stored twice into a copy of the live store, adds the 46 missing entries once and nothing the second time, and every old id and mark is kept | james-check | - | comment on the pull request |
| E11 | all | a Codex review of the pull request has no open P1 or P2 | james-check | - | Codex output posted verbatim on the pull request with PASS |

## Baseline

Run 2026-12-30T22:40:40Z on `3c6f733` with this file uncommitted. 157 tests exist there.

- E1 to E5 rc=4: the named tests do not exist yet. The red run that matters is E7.
- E6 rc=1: no commit after the base touches the tests or the package.
- E9 rc=1: 157 tests exist, below the floor.
- E8 rc=0: control.

## Trial

Built once in a throwaway clone to prove the rows can pass. Nothing from it is on this branch.

- Tests only: 6 failed and 159 passed. Every test in E1 to E4 failed on its assertion, and E5 passed.
- With the rule: every command row rc=0, and 165 tests passed.
- With the review's suggested rule instead (key on feed and guid): both E5 tests failed, and E4.
- On a copy of the live store, the measured fetch added 392 rows the first time and 0 the second.
  Today's rule adds 346, so 46 more: 30 from the Google feed and 16 from the podcast. Every old id
  and all 121 processed marks were still there.
