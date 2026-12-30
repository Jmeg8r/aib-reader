# Making a forge repo mergeable: two gates, one bootstrap, and evals that are run as written

**Problem, in one line:** aib-reader PR 10 passed its Codex review and `forge-pr merge`
still refused it, and the first diagnosis ("no CI on the forge") was only half the cause.

## Approach

1. **Read what the merge tool checks before naming the blocker.** `forge-pr status`
   reports the first failing check only. With no CI it said "no CI status at head". Once
   the secret-scan kit gave the PR a green status, it said "NO gate verdict comment matches
   head". `forge-pr merge` needs both: CI green at the head, and a verdict comment from
   `ai-review.yml` bound to a successful run at that head. Reading the header of
   `~/.local/bin/forge-pr` first would have shown both at once.
2. **Two different kits answer those two checks.** The secret-scan kit comes from
   `coderabbit-local-kit/templates` (lefthook, gitleaks, `secret-scan.yml`). The AI review
   gate comes from `sovereign-forge/bin` (four files named on the `# GATE-KIT:` line of
   `review-pr.sh`) plus a workflow copied from a consumer the fleet check reports CURRENT.
   Both are verbatim copies pinned to a commit and proven by blob hash and mode.
3. **Pick the workflow directory from what the repo already has.** Forgejo ignores
   `.github/workflows` once `.forgejo/workflows` exists. The secret-scan workflow was in
   `.github/workflows`, so the review workflow went there too, with a job-level `if:`
   that excludes github.com because the mirror is public.
4. **Under `pull_request_target` the adopting PR cannot review itself.** The workflow
   comes from the base branch, which has none yet. That one PR is merged by the owner in
   the web UI, with a Codex review posted on it. The proof is the next PR: it got a
   bound verdict and merged through `forge-pr merge` with both contexts named.
5. **An open PR gets a verdict only after `origin/main` is merged into its branch.**
6. **Stale untracked kit files block the pull afterwards.** The main checkout had nine
   untracked files at the paths the kit now tracks, plus an uncommitted `.gitignore`
   edit. Hash them against the incoming tree, back them up, verify the backup, remove
   them by explicit list, then fast-forward.

## Mistakes worth keeping

- **An eval row I reported as passing was not the row in the file.** I ran a differently
  quoted copy of the command; the row as written failed. Fix: parse `evals.md`, replace
  each escaped pipe, and run the cell under `bash -c`. Never retype a row to run it.
- **Every Codex round found a weak hand-written eval row**, and each one cost a reopen and
  a re-acceptance. Test each row with a negative control before asking for acceptance: a
  row that cannot fail proves nothing.
- **A row that checks a property with its own logic can pass while the real code fails.**
  The standards row counted bullets with its own awk and ignored one of the two patterns.
  The fix was to pull the kit's own extraction statement out of `review-pr.sh` and feed
  it the values read from the workflow.
- **`codex exec` started in the background waits on standard input** unless it is
  closed (`< /dev/null`). One run sat for fifteen minutes having never started.
  `codex review` also refuses a custom prompt together with `--base`.
- **A shared list file moves under a long-running change.** Another session added a repo
  to `chatprd-repos.json` on main, which made accepted eval rows (an exact count, a
  pinned baseline) false. Check the baseline again right before the merge.
- **A copied template can silently reverse a local setting.** The kit's `.coderabbit.yaml`
  turned off `request_changes_workflow`, which the repo had set on purpose. Diff a file
  against the one it replaces before saying nothing is lost.

## Reusable rule

> Before saying what blocks a merge, read every condition the merge tool enforces, not
> just the one it reports first. Before asking anyone to accept an eval row, run that
> exact row from the file and show that it can fail.
