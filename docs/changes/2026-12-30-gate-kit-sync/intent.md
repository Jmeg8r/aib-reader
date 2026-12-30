---
change: 2026-12-30-gate-kit-sync
status: accepted
track: T3                # gates, hooks and secret scanning
author: james
accepted_by: claude
linear: ASTGL-213
source: conversation
build: done
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
risk: medium
risk_reason: "a wrong or partial kit copy blocks every commit and push in this repo, or leaves a secret-scan gate that looks installed but checks nothing"
touches:
  - .coderabbit.yaml
  - .github/
  - .gitignore
  - .gitleaks.toml
  - lefthook.yml
  - scripts/check-big-files.sh
  - scripts/gitleaks-guard.sh
  - scripts/gitleaks-version.env
  - scripts/node-gates.sh
  - scripts/scan-staged-binaries.sh
  - scripts/selftest-binary-scan.sh
  - scripts/selftest-no-big-files.sh
  - scripts/test-gitleaks-guard.sh
  - docs/changes/2026-12-30-gate-kit-sync/
---
# Intent: track the gate kit in aib-reader, synced from kit main

Track: T3, the row for gates, hooks and secrets.

## Problem
James, 2026-12-30: "land the gate kit so PR 10 can merge". The gate kit (lefthook config,
gitleaks config, gate scripts, the secret-scan workflow) has never been tracked on `main`
in this repo. Three different copies exist: forge PR 6 (`chore/track-gate-kit`, the August
kit), forge PR 8 (`chore/gate-kit-sync-20261107`, closed on 2026-12-08 as superseded, with
the note that "a new sync should start from kit main"), and untracked files in the main
checkout that match neither.

Because no workflow is tracked, the forge reports no CI status for any PR here, and
`forge-pr merge` fails closed. PR 10 (ASTGL-212) passed Codex and cannot merge. A fresh
worktree also has no `lefthook.yml`, so the installed hooks find no config and no secret
scan runs on commits made there.

## Proposed outcome
`main` tracks the kit exactly as `coderabbit-local-kit` ships it at commit `66e27a2`
(kit `origin/main` on 2026-12-30). PRs in this repo get the `secret-scan` CI status on the
forge, and commits in any worktree run the kit's gates.

## Affected users and systems
- Every commit and push in this repo, in every worktree (lefthook pre-commit and pre-push).
- Forge CI for every PR here once its branch contains this change. An open PR (9, 10)
  gets a status only after `origin/main` is merged into its branch.
- The main checkout at `/Volumes/Projects/Repositories/aib-reader`, which holds untracked
  kit files at the paths this change tracks.

## Constraints
- Files are copied from a static extract of the kit at the pinned commit, never from a
  working tree, and each is checked against the kit by hash afterwards.
- The kit set is atomic: `lefthook.yml` calls the gate scripts, so all of them land in one
  commit.
- No hook is skipped to make a commit pass. A gate that fails is fixed or reported.
- The untracked kit files in the main checkout are not deleted by this change. Removing
  them is a separate step that needs James's yes to an explicit list.

## Out of scope
- The forge AI review gate (`ai-review.yml`, `bin/review-pr.sh`) from sovereign-forge.
  `forge-pr merge` needs its verdict as well as green CI, so this change alone does not
  make any PR here mergeable through `forge-pr`; adopting that gate is the next change.
- Running the kit provisioner's hook reinstall or any GitHub-side setup (app grant, repo
  settings, rulesets).
- Any change to the kit itself, or repo-specific edits to kit files.
- Closing PR 6 and merging PR 10; both follow this change.

## Success signals
- Every kit file in the repo has the same blob hash as its template at kit `66e27a2`.
- The kit's three self-test suites, `actionlint`, `lefthook validate`, a full-history
  gitleaks scan and `uv run pytest` all exit 0 on the branch.
- The PR for this branch shows the `secret-scan` status as success on the forge.

## Open questions
None.
