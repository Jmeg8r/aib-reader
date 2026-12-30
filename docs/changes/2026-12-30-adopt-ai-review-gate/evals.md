---
change: 2026-12-30-adopt-ai-review-gate
status: accepted
accepted_by: james       # 2026-12-30, in conversation ("Accept evals"; keeps pull_request_target)
risk: medium
note: written 2026-12-30 before any kit file was committed; rows map to spec R1 to R6; E1 is pinned to sovereign-forge 928af50a54698f1fa762991020bcde7e1067a0ce and E3 to project-template 517b6b1
---
# Evals: adopt-ai-review-gate

Run from the repo root under bash, on a clean tree. A `\|` is an escaped `|`: replace each
with `|` before running. E6 uses extended regular expressions. The sovereign-forge and
project-template checkouts named in E1 and E3 are only read.

| ID | Req | Check | Kind | Command | Expected |
|----|-----|-------|------|---------|----------|
| E1 | R1 | the four kit files are tracked with the same mode and blob hash as sovereign-forge at the pinned commit | command | test "$(git ls-tree HEAD bin/blast-radius.py bin/gate-comment.jq bin/gate-judge.py bin/review-pr.sh \| awk '{print $1, $3, $4}')" = "$(git -C /Users/jamescruce/Projects/sovereign-forge ls-tree 928af50a54698f1fa762991020bcde7e1067a0ce bin/blast-radius.py bin/gate-comment.jq bin/gate-judge.py bin/review-pr.sh \| awk '{print $1, $3, $4}')" && test "$(git ls-tree HEAD bin/blast-radius.py bin/gate-comment.jq bin/gate-judge.py bin/review-pr.sh \| wc -l)" -eq 4 | 0 |
| E2 | R2 | the manifest names exactly the four files, and the workflow's copy loop materializes all four | command | test "$(git show HEAD:bin/review-pr.sh \| sed -n 's/^# GATE-KIT: //p')" = 'review-pr.sh blast-radius.py gate-judge.py gate-comment.jq' && d="$(mktemp -d)" && for f in $(git show HEAD:bin/review-pr.sh \| sed -n 's/^# GATE-KIT: //p'); do git show "HEAD:bin/$f" > "$d/$f" \|\| exit 1; test -s "$d/$f" \|\| exit 1; done && test "$(ls "$d" \| wc -l)" -eq 4 | 0 |
| E3 | R3 | every non-comment line of the workflow equals project-template's at the pinned commit, apart from the two standards values | command | diff <(git -C /Volumes/Projects/Repositories/project-template show 517b6b1:.github/workflows/ai-review.yml \| grep -v '^[[:space:]]*#' \| sed 's/STANDARDS_BEGIN: .*/STANDARDS_BEGIN: X/; s/STANDARDS_END: .*/STANDARDS_END: X/') <(git show HEAD:.github/workflows/ai-review.yml \| grep -v '^[[:space:]]*#' \| sed 's/STANDARDS_BEGIN: .*/STANDARDS_BEGIN: X/; s/STANDARDS_END: .*/STANDARDS_END: X/') | 0 |
| E4 | R3 | the workflow is valid, triggers on pull_request_target and runs on the arm64 review lane | command | actionlint .github/workflows/ai-review.yml && test "$(grep -cx '  pull_request_target:' .github/workflows/ai-review.yml)" -eq 1 && test "$(grep -cx '    runs-on: arm64' .github/workflows/ai-review.yml)" -eq 1 && ! grep -q '^  pull_request:' .github/workflows/ai-review.yml | 0 |
| E5 | R4 | the standards patterns in the workflow select at least one bold bullet from CLAUDE.md (6 measured on 2026-12-30) | command | test "$(grep -c "STANDARDS_BEGIN: '^## Engineering rules'" .github/workflows/ai-review.yml)" -eq 1 && test "$(git show HEAD:CLAUDE.md \| awk '/^## Engineering rules/{f=1;next} f&&/^## /{f=0} f&&/^- \*\*/{n++} END{print n+0}')" -ge 1 | 0 |
| E6 | R5 | only the kit files, the workflow, pyproject.toml and this folder change; the workflow does change; a grep error fails the row | command | f="$(git diff --name-only --no-renames "$(git merge-base origin/main HEAD)" HEAD)" && printf '%s\n' "$f" \| grep -qx '\.github/workflows/ai-review\.yml' && { printf '%s\n' "$f" \| grep -vxE 'bin/(review-pr\.sh\|blast-radius\.py\|gate-judge\.py\|gate-comment\.jq)\|\.github/workflows/ai-review\.yml\|pyproject\.toml\|docs/changes/2026-12-30-adopt-ai-review-gate/.*'; test $? -eq 1; } | 0 |
| E7 | R5 | pyproject.toml gains exactly three lines and loses none | command | test "$(git diff --numstat "$(git merge-base origin/main HEAD)" HEAD -- pyproject.toml \| awk '{print $1, $2}')" = '3 0' | 0 |
| E8 | R5 | lint and tests pass | command | uv run ruff check . && uv run pytest -q | 0 |
| E9 | C1, intent | James confirms the forge repo variable AI_REVIEW_ENABLED is exactly true, and the trigger choice | james-check | - | his answer recorded in a PR comment |
| E10 | all | an attacker-style Codex review has no open P1 or P2 | james-check | - | PR comment |
| E11 | R6 | after the merge, `check-gate-kit.sh --repo aib-reader` reports CURRENT on the arm64 lane | james-check | - | its output in a PR comment |
| E12 | R6 | the next PR gets a forgejo-actions verdict bound to its head, `forge-pr status` reports SAFE, and it merges through `forge-pr merge` | james-check | - | `forge-pr status` and merge output in that PR |
| E13 | R6 | after that merge, `github/main` equals `origin/main` | james-check | - | both SHAs in a PR comment |

## Red check

Run 2026-12-30T05:28:25Z on `c232d7b` (`origin/main`), nothing committed, each command
row taken from this file by a parser that splits on unescaped pipes.

- E1, E2, E3, E6, E7 rc=1: the kit files and the workflow are not tracked, and
  `pyproject.toml` is unchanged.
- E5 rc=0: it reads the uncommitted workflow and `CLAUDE.md`, which already has the six
  bullets.

Trial, same day: the same files committed in a throwaway detached worktree that was then
removed (commit `1b03efe`, on no branch). E1 to E8 rc=0. Negative control: with one line
appended to `bin/gate-judge.py`, E1 rc=1.
