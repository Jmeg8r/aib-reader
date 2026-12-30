---
change: 2026-12-30-gate-kit-sync
status: accepted
accepted_by: james       # 2026-12-30, in conversation ("Accept evals", after the reopen)
risk: medium
note: reopened 2026-12-30 after Codex round 1 on PR 11 (E3, E4 and E6 rewritten; first accepted at 9c2e4b6); written 2026-12-30 before any kit file was committed; rows map to spec R1 to R6; E1 is pinned to kit commit 66e27a2ba89462c43e4de6dfeb9774f0906d9d56
---
# Evals: gate-kit-sync

Run from the repo root under bash, on a clean tree. A `\|` is an escaped `|`: replace
each with `|` before running. E4 uses extended regular expressions, so its unescaped `|`
is alternation. `KIT` is
`/Volumes/Projects/Repositories/coderabbit-local-kit`, which is only read.

| ID | Req | Check | Kind | Command | Expected |
|----|-----|-------|------|---------|----------|
| E1 | R1 | all 13 kit files are tracked and equal the kit template at the pinned commit, by blob hash | command | KIT=/Volumes/Projects/Repositories/coderabbit-local-kit; K=66e27a2ba89462c43e4de6dfeb9774f0906d9d56; n=0; while read -r dst src; do [ "$(git rev-parse "HEAD:$dst")" = "$(git -C "$KIT" rev-parse "$K:templates/$src")" ] \|\| exit 1; n=$((n+1)); done < <(printf '%s\n' ".coderabbit.yaml .coderabbit.yaml" "lefthook.yml lefthook.yml" ".gitleaks.toml .gitleaks.toml" ".github/workflows/secret-scan.yml secret-scan.yml" ".github/pull_request_template.md pull_request_template.md"; for s in check-big-files.sh gitleaks-guard.sh gitleaks-version.env node-gates.sh scan-staged-binaries.sh selftest-binary-scan.sh selftest-no-big-files.sh test-gitleaks-guard.sh; do printf '%s\n' "scripts/$s scripts/$s"; done); test "$n" -eq 13 | 0 |
| E2 | R2 | the seven kit shell scripts are tracked as executable | command | test "$(git ls-files -s scripts/check-big-files.sh scripts/gitleaks-guard.sh scripts/node-gates.sh scripts/scan-staged-binaries.sh scripts/selftest-binary-scan.sh scripts/selftest-no-big-files.sh scripts/test-gitleaks-guard.sh \| grep -c '^100755 ')" -eq 7 | 0 |
| E3 | R3 | `.gitignore` is the old file, byte for byte, followed by exactly the five kit lines | command | test "$(git show HEAD:.gitignore)" = "$(git show c232d7b:.gitignore; printf '%s\n' .coderabbit.local.yaml .lefthook-local.yml lefthook-local.yml .cr-cache/ '*.cr-review.md')" | 0 |
| E4 | R4 | only the kit paths, `.gitignore` and this folder change, and `lefthook.yml` does change; a grep error fails the row | command | f="$(git diff --name-only --no-renames "$(git merge-base origin/main HEAD)" HEAD)" && printf '%s\n' "$f" \| grep -qx 'lefthook\.yml' && { printf '%s\n' "$f" \| grep -vxE '\.coderabbit\.yaml\|lefthook\.yml\|\.gitleaks\.toml\|\.gitignore\|\.github/workflows/secret-scan\.yml\|\.github/pull_request_template\.md\|scripts/(check-big-files\|gitleaks-guard\|node-gates\|scan-staged-binaries\|selftest-binary-scan\|selftest-no-big-files\|test-gitleaks-guard)\.sh\|scripts/gitleaks-version\.env\|docs/changes/2026-12-30-gate-kit-sync/.*'; test $? -eq 1; } | 0 |
| E5 | R5 | the workflow and the lefthook config are valid | command | actionlint .github/workflows/secret-scan.yml && lefthook validate | 0 |
| E6 | R5 | the kit's three self-test suites pass, and so does the size gate's negative control that pre-push runs | command | bash scripts/test-gitleaks-guard.sh && bash scripts/selftest-no-big-files.sh && bash scripts/selftest-no-big-files.sh --self-check && bash scripts/selftest-binary-scan.sh | 0 |
| E7 | R5 | a full-history secret scan with the kit config finds nothing | command | gitleaks git --config .gitleaks.toml --no-banner --redact . | 0 |
| E8 | R5 | the repo's tests pass | command | uv run pytest -q | 0 |
| E9 | R6 | the forge reports `secret-scan` as success at the PR head | james-check | - | `forge-pr status` output in a PR comment |
| E10 | all | an attacker-style Codex review has no open P1 or P2 | james-check | - | PR comment |
| E11 | R1, R5 | after the merge, a commit made in a fresh worktree of `main` runs the lefthook gates | james-check | - | PR comment after the merge |

## Red check

Run 2026-12-30T05:07:09Z on `c232d7b` (`origin/main`), nothing committed.

- E1 rc=1 (stopped at its first file: `.coderabbit.yaml` differs and `lefthook.yml` is not tracked).
- E2 rc=1, E3 rc=1: the scripts and ignore lines are not tracked.
- E4 rc=1: `lefthook.yml` is not in the diff.
- E5 to E7 cannot run on `c232d7b`: their inputs do not exist there.
- E8 rc=0 (85 passed): control.

Trial run, same day, with the 13 files copied into the working tree but not committed:
hashes matched the kit for all 13; `actionlint` rc=0; `lefthook validate` reported "All
good"; gitleaks scanned 44 commits and found no leaks; `test-gitleaks-guard.sh` rc=0;
`selftest-no-big-files.sh` 21 passed, 0 failed; `selftest-binary-scan.sh` 33 passed, 0
failed; pytest 85 passed.

## Reopen check

Run 2026-12-30 on `1e566bb`, clean tree, each command row taken from this file by a
parser that splits the table on unescaped pipes and replaces `\|` with `|`, then run
under `bash -c`.

- E1 to E8 rc=0.
- Negative controls: E4's filter with a file outside the allowed paths rc=1; E4's filter
  with a pattern grep cannot compile rc=1; E3 with one of the old ignore lines removed
  rc=1.
