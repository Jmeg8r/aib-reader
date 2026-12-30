---
change: 2026-12-30-adopt-ai-review-gate
status: accepted
track: T3
intent: ./intent.md
linear: ASTGL-214
---
# Plan: adopt the forge AI review gate in aib-reader

## Files that change
`bin/review-pr.sh`, `bin/blast-radius.py`, `bin/gate-judge.py`, `bin/gate-comment.jq`,
`.github/workflows/ai-review.yml`, `pyproject.toml`, and this folder.

## Order of work
1. James accepts `evals.md`, confirms or overrules the trigger (spec C1), and confirms
   `AI_REVIEW_ENABLED` is `true` on the forge repo (E9).
2. Copy the four kit files with `git -C ~/Projects/sovereign-forge show <sha>:bin/<file>`
   at the pinned commit and set their modes to match. Copy the workflow from
   project-template at `517b6b1`, replace its header comment, the comment above the
   `STANDARDS_` values and those two values, and add the lint exclusion.
3. Commit all of it as one commit. Update `build:` and `touches:` in the intent.
4. On a clean tree, run E1 to E8 by parsing `evals.md`, not from a retyped copy.
5. Push, open the PR with `forge-pr create`, run the attacker-style Codex review (E10)
   and post it verbatim. Fix P1 and P2 findings and re-review.
6. James merges this PR in the forge web UI (spec C2). No session merges it.
7. After the merge: run `check-gate-kit.sh --repo aib-reader` (E11). Merge `origin/main`
   into PR 11 and wait for its `forgejo-actions` verdict and `forge-pr status` (E12); then
   PR 11 merges with one `forge-pr merge` call. Check the GitHub mirror (E13). Then
   `origin/main` goes into PR 10 and PR 9.

## Risks
- `AI_REVIEW_ENABLED` unset or not exactly `true`: the job is skipped, no verdict appears,
  and the repo stays blocked. E9 asks James before the merge; E12 would show it after.
- A wrong `BROKER_TOKEN` value shows up only as a failed review run on the first gated PR.
- GitHub branch protection on the mirror could reject the push mirror after the first
  merge, as it did for project-template. E13 checks it; changing protection is James's.
- Rollback is one revert commit; the repo returns to "no verdict, cannot merge".

## Agent pattern
none

## Proof
E1 to E13.

## Options not taken
- `pull_request` trigger: lets a PR change its own reviewer. See spec C1.
- `.forgejo/workflows`: would stop `secret-scan.yml` in `.github/workflows` from running.
- Merging PR 10 and PR 11 by hand and skipping the gate: every later PR would hit the same
  block.
- Editing the kit's Python to satisfy the linter: breaks byte identity.

## Deviations

- Codex review round 1 (commit 93876a0) found that E5 could pass while the gate would
  extract zero standards, or unintended ones: it checked only the begin pattern and ran
  its own awk with fixed boundaries. evals.md was reopened; E5 now takes the extraction
  statement out of `bin/review-pr.sh`, feeds it the two patterns read from the workflow,
  and compares the result with the six standards measured on 2026-12-30. E2 and E13 were
  reworded to claim only what they check. Two workflow comments were corrected: what
  differs from the reference file, and that `secret-scan.yml` arrives with PR 11.
