---
change: 2026-12-30-adopt-ai-review-gate
status: accepted
track: T3                # gates and hooks
author: james
accepted_by: claude
linear: ASTGL-214
source: conversation
build: done
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
risk: medium
risk_reason: "a wrong install leaves every PR here unmergeable through forge-pr, which is today's state, or posts review verdicts from a gate that is not the reviewed one"
touches:
  - bin/review-pr.sh
  - bin/blast-radius.py
  - bin/gate-judge.py
  - bin/gate-comment.jq
  - .github/workflows/ai-review.yml
  - pyproject.toml
  - docs/changes/2026-12-30-adopt-ai-review-gate/
---
# Intent: adopt the forge AI review gate in aib-reader

Track: T3, the row for gates and hooks.

## Problem
`forge-pr merge` refuses a PR unless CI is green at its head and a verdict comment from
the forge AI review gate, bound to a successful `ai-review.yml` run at that head, exists.
aib-reader has never had that gate. PR 10 (ASTGL-212) passed its Codex review and cannot
merge; PR 11 (ASTGL-213) has green CI and `forge-pr status` reports "NO gate verdict
comment matches head". Asked on 2026-12-30 how the first merges should get through,
James chose "Adopt the AI gate".

## Proposed outcome
Every PR to `main` in this repo gets a `forgejo-actions` verdict at its head from the
review broker, and merges through `forge-pr`.

## Affected users and systems
- Every PR in this repo, and the single-slot `arm64` review lane on the forge runner.
- sovereign-forge's daily `check-gate-kit.sh`, which judges this repo as a consumer from
  the merge onward.
- The public GitHub mirror `Jmeg8r/aib-reader`, which receives the workflow file.

## Constraints
- The four kit files are byte-identical copies from sovereign-forge at a pinned commit and
  are never edited here.
- The workflow is copied from a consumer that `check-gate-kit.sh` reports CURRENT
  (project-template at `517b6b1`); only its header comment, the comment above the
  standards values and those two values change.
- The review runs on `runs-on: arm64` and does nothing on github.com.
- Credentials and repo variables are James's: the `BROKER_TOKEN` secret (James,
  2026-12-30: "it already has the token") and the `AI_REVIEW_ENABLED` variable, which the
  workflow requires to be exactly `true`. This session's token cannot read either.
- No merge is made around the gate from a session.

## Out of scope
- Any change to the kit, the broker or `forge-pr`.
- aib-pipeline, which has no gate either.
- Branch protection on the forge or on GitHub.

## Success signals
- `check-gate-kit.sh --repo aib-reader` reports CURRENT on the `arm64` lane after the
  merge.
- The next PR after this one gets a `forgejo-actions` verdict at its head and
  `forge-pr status` reports SAFE.

## Open questions
- Whether `AI_REVIEW_ENABLED` is set to `true` on the forge repo. If it is not, no review
  runs and the block stays as it is.
