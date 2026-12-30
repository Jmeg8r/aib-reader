---
change: 2026-12-30-gate-kit-sync
status: accepted
track: T3
intent: ./intent.md
linear: ASTGL-213
---
# Plan: track the gate kit in aib-reader, synced from kit main

## Files that change
The 13 kit paths in spec R1, `.gitignore`, and this folder.

## Order of work
1. James accepts `evals.md`. The red check is recorded in it.
2. Extract `templates/` from the kit at `66e27a2` with `git archive` into a static
   directory. Copy each file by the provisioner's mapping (`secret-scan.yml` to
   `.github/workflows/`, `pull_request_template.md` to `.github/`, scripts with `cp -p`).
   Append the five ignore lines that are missing.
3. Commit all of it as one commit, with hooks running. Update `build:` and `touches:` in
   the intent.
4. With the tree clean, run E1 to E8.
5. Push, open the PR with `forge-pr create`, wait for the forge status (E9), run the
   attacker-style Codex review (E10) and post it verbatim.
6. Before the merge: compare `origin/main` with the commit E1 to E8 ran on. This PR
   cannot merge through `forge-pr` until the repo has the forge AI review gate, because
   `forge-pr merge` requires that gate's verdict at the head. It waits for the gate
   adoption change; whether it then merges through `forge-pr` or by James in the forge
   web UI is decided in that change. It is never merged around the gate from a session.
7. After the merge: with James's yes, in the main checkout, back up and remove the
   untracked kit files by explicit list and restore the tracked `.gitignore` to its
   committed state (spec C2), then pull there. Run E11, which makes a commit and a push
   from a fresh worktree after `uv sync --all-extras`. Close PR 6 as superseded. Merge
   `origin/main` into PR 10 and PR 9 so each gets a CI status.

## Risks
- A partial copy blocks every commit. E1 checks all 13 files; the copy is one commit.
- The pre-push tests step may pick a Python without the project's dependencies in a
  worktree with no `.venv`. If a gate cannot pass locally it is reported, not skipped.
- Rollback is one revert commit; the installed hooks then find no config and do nothing,
  which is today's state.

## Agent pattern
none

## Proof
E1 to E11.

## Options not taken
- Merging PR 6 or reopening PR 8. Both are older kit builds; PR 8's closing note asks for
  a sync from kit main.
- Committing the untracked files from the main checkout. They match neither PR nor the
  kit at `66e27a2`.
- Running `10-repo-init.sh`. See spec C4.

## Deviations

- Codex review round 1 (commit 1e566bb) found four P2 and five P3. Changed in response:
  the merge step (6) no longer claims `forge-pr merge` will work with this kit alone; the
  cleanup step (7) covers the uncommitted `.gitignore` edit in the main checkout, PR 9,
  and dependencies in a fresh worktree; spec C1 records the `request_changes_workflow`
  loss and James's decision; spec C8 and C9 are new.
- evals.md was reopened as a draft for the same review: E4 failed when run as written
  (basic regular expression with literal pipes) and could pass on a grep error; E3 could
  pass with existing ignore lines deleted; E6 left out the size gate's negative control.
  The E4 result reported before the review came from a differently quoted copy of the
  command, not from the row. Rows are now run by parsing the file itself.
- Codex review round 2 (commit 27d5125) found one P2 in the kit itself: its history scan
  skips merge-commit patches. James chose to land the kit as it is and file the defect
  (Linear FORGE-25). Spec C10 records the gap and what "full-history" means here; C11
  records two limits in accepted rows (E3 and trailing newlines, E11's wording). No kit
  file and no eval row changed.

