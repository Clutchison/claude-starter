# Git workflow

How a change is built and landed. Branch names, who may merge and what never to do to history: **Branch rules** in `docs/agents/issue-tracker.md`. These rules override any skill's own. Projects on the full process build specs as `docs/agents/spec-workflow.md` says; everything here still applies.

## The loop

1. **Issue.** Every change starts from one (file it first if needed).
2. **Check `main` before starting**: `gh run list --branch main --limit 5`. If its latest finished run failed, tell the user, naming the run, before building anything: work stacked on a red tip inherits the failure and hides its own.
3. **Branch and worktree.** From the main checkout, after `git fetch origin`:

   ```sh
   git worktree add -b <branch> .claude/worktrees/<branch> origin/main
   ```

   The main checkout stays on `main`; branch work happens only in a worktree. Then **run `scripts/setup` in the worktree**, since a worktree without it tests the main checkout's stale build.
4. **Baseline: `scripts/check` before the first edit.** Done when it exits 0 on the branch before any edit. If it is red, stop and say so, naming the failing step, rather than building on it: a red base found later is mixed with your own changes. When your issue is the fix for that red step (a fix for a red tip), go on: the fix is the work.
5. **Build** with `tdd`, to `CODING_STANDARDS.md` when it exists.
6. **Green**: `scripts/check` passes on the branch. Commit, push with `git push -u origin <branch>`.
7. **PR** to `main` (the `pr` skill writes the body); the body ends `Closes #<n>`. Wait for its CI run (**Waiting on CI**).
8. **Merge** only as **Branch rules** say. `scripts/merge-pr` prunes the worktree once the PR merges.

Never stack work on a red tip, local or CI: fix it on a new branch first.

## Green

`scripts/check` is the one definition of green. It runs every step in `scripts/check.d/` in name order; the pre-commit hook and the CI `check` job run the same script. The hook skips it for a commit of the tree a pass stamped (the green stamp: when a pass writes one, the comment starting "The green stamp" in `scripts/check`). A failing check is fixed, not reported as done, and not skipped (`--no-verify` only moves the failure to CI).

A heavy suite (browser e2e, real-engine or model tests) goes in `scripts/check.d/ci/` as a CI-only step, named like any other (`90-e2e`), so the pre-commit hook stays fast. `scripts/check` runs those steps after the rest only when `CI` is set, and names each one it skips otherwise. CI sets `CI`, and so does `--local-green`, so both run everything; to run them yourself, `CI=1 scripts/check`. Never guard a step with its own `if [ -z "$CI" ]`: then nothing says it was skipped.

A docs-only change takes a short run: when `CI` is unset and every changed path is a doc, `scripts/check` runs only the steps that declare `# reads: docs` and writes no green stamp. CI and `--local-green` always run every step. Which paths count, what a doc is and how a step opts in: the comment starting "The docs-only run" in `scripts/check`.

## Workflows that write

A workflow that writes (tags, releases, comments, uploads) keeps its token away from project code, because a job that runs `scripts/setup` or the build runs every dependency's install script:

- Top-level `permissions: {}`, and `persist-credentials: false` on every `actions/checkout` (`check.d/22-workflow-permissions` enforces both once any job grants a `write` scope).
- Write scope goes only to a job that runs no project code: it downloads the other jobs' artifacts and publishes them. Build and test jobs get `contents: read`. No check can see this part; review does.

## Waiting on CI

On a ticket branch, where the project has `scripts/ci-run` (full process), run it: it pushes, starts the project's CI workflow on the branch and waits on the run for your exact tip; rerun it while it exits 124. On any other branch, use the recipe below.

**A gate that can take longer than 180 s runs in the background, and you act on its completion notice.** The harness moves a foreground Bash call to the background after 180 s. So such a gate (`scripts/check`, a commit through the pre-commit hook, `scripts/ci-run`, `scripts/squash-ticket`, `scripts/merge-pr`, the `gh run watch` below) runs with `run_in_background`, its output sent to a file with `> <file> 2>&1`. Then end your turn; the completion notice wakes you, and you read the file. A gate you started is never polled: no `until grep`, `pgrep`, `tail --pid` or `sleep` loop over it, and no reading of the harness's task output files. Polling spends tokens and minutes on every pass, and a loop whose pattern matches its own command line never ends.

**A gate's output goes to a file, never through `tail` or `head`.** A cut pipe drops the failing test's output, which is a red gate's only evidence.

Every wait is still bounded, so a hung one ends and is run again:

```sh
id=$(gh run list --branch <branch> --limit 1 --json databaseId -q '.[0].databaseId')
timeout 580 gh run watch "$id" --exit-status > <file> 2>&1   # with run_in_background
```

While it exits 124 (timed out), run `timeout 580 gh run watch <id> --exit-status` again with the run id the first line printed: each Bash call is a new shell, so `$id` is empty there. Done when it exits 0 and `gh run view <id> --json headSha` is your tip. Write no wait loop of your own; for a merge, `scripts/merge-pr` is the waiter: its docstring says how long it waits and which exit means run it again.

Run a merge as its own command, never chained with a comment or another write (`gh pr comment … && scripts/merge-pr …`): auto mode's classifier blocks the combined command.

## Editing files

- Patch with Edit after a Read of the current file.
- Run formatters only right before committing: a reflow mid-task breaks later string patches against the old text.

## Steps for the user

- **Before handing the user a step, run each of its commands that only reads**, from the directory they will run it in, and fix what fails. Untested hand-over commands have failed for the user on the first try.
- **Agents cannot write `.claude/settings.json`**: the permission classifier refuses. Hand the user the exact JSON to paste, and where.
- **After any settings JSON edit, check it parses**: `python3 -m json.tool <file> >/dev/null`. A file that doesn't parse silently drops every setting in it.
- **A change that loads at session start** (a `SessionStart` hook, a settings `env` entry) **is proven only in a new Claude Code process** (a later `ps -o lstart= -p $PPID`) **and again after `/clear`**, which starts a new session in the same process with source `clear`. A hook whose matcher misses `clear` loses its effect after a `/clear`.
