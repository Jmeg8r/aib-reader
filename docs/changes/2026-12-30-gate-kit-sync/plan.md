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
6. Before the merge: compare `origin/main` with the commit E1 to E8 ran on. Merge with
   `forge-pr merge`.
7. After the merge: with James's yes, back up and remove the untracked kit files in the
   main checkout by explicit list, then pull there. Run E11. Close PR 6 as superseded.
   Merge `origin/main` into PR 10 so it gets a CI status, then merge it.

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
