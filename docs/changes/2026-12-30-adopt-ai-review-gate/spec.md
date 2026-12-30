---
change: 2026-12-30-adopt-ai-review-gate
status: accepted
track: T3
intent: ./intent.md
accepted_by: claude
linear: ASTGL-214
skills_in_force: []
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
---
# Spec: adopt the forge AI review gate in aib-reader

## Flagged concerns

**C1. Trigger: `pull_request_target`.** With `pull_request` the workflow file itself runs
from the PR tree, so a PR could rewrite the steps that post the verdict. Under
`pull_request_target` the workflow and the kit come from `main`. Of the consumers read on
2026-12-30, 30 use `pull_request` and 26 use `pull_request_target`. *Ruling:*
`pull_request_target`, the stricter one. Claude picked it and told James; he had not
answered the trigger question when this was written, so he can still overrule it before
accepting evals.md.

**C2. The adopting PR gets no review run.** Nothing on `main` runs for it, so it cannot
earn a verdict and `forge-pr merge` cannot merge it. *Ruling:* James merges this one PR in
the forge web UI, with CI evidence and a Codex review posted on it. This is the documented
bootstrap for this trigger (agentic-os, revri, quorum, project-template), not a bypass.

**C3. The install is unproven until a later PR passes through it.** *Ruling:* the next PR
is the proof (E12). PR 11 is the natural candidate once `main` is merged into it.

**C4. Workflow directory.** Forgejo ignores `.github/workflows` once `.forgejo/workflows`
exists, and PR 11 puts `secret-scan.yml` in `.github/workflows`. *Ruling:* `ai-review.yml`
goes in `.github/workflows`, as project-template and claude-memory do.

**C5. The GitHub mirror is public.** GitHub would also see the workflow. *Ruling:* the
job's `if:` requires the forge's `server_url` and the `AI_REVIEW_ENABLED` variable, as in
the reference workflow.

**C6. Forgejo ignores job-level `permissions:`.** The automatic token has the forge's
default for this trigger (repo write). *Ruling:* accept, as every consumer does; the only
third-party action is pinned by SHA, and the header says so instead of claiming least
privilege.

**C7. The repo's linter flags the kit's Python.** `uv run ruff check .` reports 11 errors
in `bin/blast-radius.py` and `bin/gate-judge.py`. Fixing them would break byte identity.
*Ruling:* add `extend-exclude = ["bin"]` to `[tool.ruff]` in `pyproject.toml`.

**C8. Standards.** The gate reads bold bullets from the base branch's `CLAUDE.md` between
two patterns and fails closed on zero. *Ruling:* `^## Engineering rules` to the next
`^## ` heading, which gives 6 standards (754 bytes) from `main` on 2026-12-30.

**C9. A local end-to-end run is not possible.** `review-pr.sh` needs the broker token,
which is James's credential. *Ruling:* local proof is limited to hashes, the manifest,
`actionlint`, the standards count and the copy loop; the live proof is E12.

**C10. Policy not applied: security-review.** *Ruling:* accept. The kit is a verified copy
and the workflow matches a reviewed consumer; an attacker-style Codex review covers the
change (E10).

## Requirements
- **R1.** `bin/review-pr.sh`, `bin/blast-radius.py`, `bin/gate-judge.py` and
  `bin/gate-comment.jq` are tracked with the same blob hash and mode as sovereign-forge
  `928af50a54698f1fa762991020bcde7e1067a0ce`.
- **R2.** The `# GATE-KIT:` line of `bin/review-pr.sh` names exactly those four files and
  the workflow's copy loop materializes all four from a commit that carries them.
- **R3.** `.github/workflows/ai-review.yml` equals project-template's at `517b6b1` in every
  non-comment line except the two `STANDARDS_` values; it is valid, uses
  `pull_request_target` and runs on `arm64`.
- **R4.** The standards extraction from `CLAUDE.md` yields at least one standard.
- **R5.** Only the kit files, the workflow, three lines of `pyproject.toml` and this folder
  change. Lint and tests pass.
- **R6.** After the merge: the fleet check reports this repo CURRENT on `arm64`, a later
  PR is gated and merges through `forge-pr`, and the GitHub mirror receives the merge.

## Design
One commit adds the four kit files, the workflow and the lint exclusion.

## Security and data
No secret is added to the repo. The workflow passes `BROKER_TOKEN` and the run token to
the review step by environment only.

## Acceptance checks
E1 to E8 are commands; E9 to E13 are checks James reads on the PR.

## Open questions
See intent.md.
