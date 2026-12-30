---
change: 2026-12-30-gate-kit-sync
status: accepted
track: T3
intent: ./intent.md
accepted_by: claude
linear: ASTGL-213
skills_in_force: []
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
---
# Spec: track the gate kit in aib-reader, synced from kit main

## Flagged concerns

**C1. The kit replaces this repo's `.coderabbit.yaml`.** `main` has a 12-line policy file
(assertive profile, request-changes workflow, auto review). The kit template is 201 lines.
The repo's file sets `request_changes_workflow: true`, added on purpose in commit
`2e9c936` so CodeRabbit withholds approval until its comments are resolved; the kit
template sets it to `false`. An earlier draft of this spec said the local file had no
repo-specific rule, which was wrong (Codex round 1 on PR 11). *Ruling:* take the kit's
file and accept the loss of that setting. James chose this on 2026-12-30 ("Take the kit
default") after being shown the difference. Any conversation-resolution rule on GitHub is
separate and unchanged.

**C2. Untracked kit files in the main checkout sit at the tracked paths.** After the
merge, a pull in that checkout fails with "untracked working tree files would be
overwritten". That checkout also has an uncommitted edit to the tracked `.gitignore`: four of the five
kit lines (all but `lefthook-local.yml`), which blocks the pull the same way. *Ruling:*
out of scope here; on James's yes, back up and remove the untracked files by explicit
list, and restore `.gitignore` there to its committed state once a diff shows the edit is
only those four lines, before the main checkout pulls. This change does not touch that
checkout.

**C3. The workflow lands in `.github/workflows`.** The kit's provisioner writes to
`.forgejo/workflows` only when that directory already exists; this repo has neither.
PR 8's `.github/workflows/secret-scan.yml` produced the forge status
`secret-scan / scan (pull_request)` with state success, so the forge runs it from there.
*Ruling:* use `.github/workflows`.

**C4. The provisioner is not run.** `10-repo-init.sh --no-remote` would also rewrite
`core.hooksPath` and reinstall hooks in the shared `.git` directory, which every worktree
and session of this repo uses. *Ruling:* copy the files by the provisioner's own mapping
and leave hook installation as it is; the installed hooks already call lefthook.

**C5. Kit-wide hardening that lives only in other repos.** A 2026-11-08 note records that
some fleet repos carry gate hardening that never reached the kit. aib-reader has no
tracked kit to compare, so nothing here can regress; PR 6 and PR 8 are older kit builds,
not local hardening. *Ruling:* accept.

**C6. Policy not applied: security-review.** *Ruling:* accept. Every file is a verbatim
kit copy checked by hash; an attacker-style Codex review covers the change (E10).

**C7. `node-gates.sh` is new since PR 8 and this repo has no Node code.** It is part of
the kit's required script list and `lefthook.yml` calls it. *Ruling:* include it; leaving
it out would break the atomic set.

**C8. The kit's gitleaks config skips this repo's four feed fixtures.** Its global
allowlist excludes the three RSS XML files under `tests/fixtures/feeds/` and
`tests/fixtures/sample.opml`, and the binary scanner does not cover those extensions.
This repo keeps personal feed exports out of git, so a fixture is where one could slip
in. *Ruling:* accept for this change, which adds no fixture; a PR that changes a fixture
needs its content read by the reviewer, since the scanner will not.

**C9. A fresh worktree needs its dependencies before a push.** The pre-push tests step
falls back to a `pytest` on `PATH` when the worktree has no `.venv`; that one lacks the
project's dependencies and fails collection. *Ruling:* run `uv sync --all-extras` in a
new worktree before the first push. E11 covers a commit and a push.

**C10. The kit's history scan does not cover merge commits.** The workflow and the
pre-push hook call gitleaks with `--log-opts="HEAD"`, which runs `git log -p`, and that
prints no patch for a merge commit. Text introduced while resolving a merge is not
scanned. On this repo the scan covered 30 of 37 reachable commits (Codex round 2 on
PR 11; every scan was clean). So "full-history scan" in this change, E7 included, means
the non-merge commits. This is a defect in the kit at `66e27a2`, not in this copy.
*Ruling:* land the kit as it is and fix it upstream. James chose this on 2026-12-30;
the defect is filed as Linear FORGE-25 against the kit. This repo goes from no secret
scan to one with this known gap; a later kit sync closes it. Until then, a merge that
needed manual conflict resolution gets its resolved text read by the reviewer.

**C11. Limits of rows that stay as accepted.** E3 compares through command substitution,
which strips trailing newlines, so it would not see an extra blank line at the end of
`.gitignore`; the actual file matches the expected one by blob hash. E11 says "a commit";
plan step 7 and C9 require a commit and a push from a fresh worktree, and that is what
is run and reported.

## Requirements
- **R1.** These 13 paths exist and each equals its kit template at `66e27a2` by blob
  hash: `.coderabbit.yaml`, `lefthook.yml`, `.gitleaks.toml`,
  `.github/workflows/secret-scan.yml`, `.github/pull_request_template.md`, and under
  `scripts/`: `check-big-files.sh`, `gitleaks-guard.sh`, `gitleaks-version.env`,
  `node-gates.sh`, `scan-staged-binaries.sh`, `selftest-binary-scan.sh`,
  `selftest-no-big-files.sh`, `test-gitleaks-guard.sh`.
- **R2.** The seven `scripts/*.sh` kit files are tracked with mode 100755.
- **R3.** `.gitignore` contains the kit's five ignore lines.
- **R4.** Nothing else changes outside this change folder.
- **R5.** The kit's own checks pass in this repo, and the repo's tests still pass.
- **R6.** The forge reports a successful `secret-scan` status for the PR head.

## Design
One commit adds the 13 files and the `.gitignore` lines. No library code changes.

## Security and data
No secrets are added. `scripts/gitleaks-version.env` holds version pins and public
checksums. The workflow runs on the forge runner with the repository's default token.

## Acceptance checks
R1 to R6 as rows E1 to E9 of evals.md, an attacker-style Codex review (E10), and a live
check after the merge that a commit and a push from a fresh worktree run the gates (E11).

## Open questions
None.
