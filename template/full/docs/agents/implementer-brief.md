# Implementer brief

The steps an implementer follows to build one ticket of a spec, in order. The orchestrator fills the slots and points the implementer here; it doesn't write the brief again. Each step names the rule it comes from: that rule is the source of truth, so read it there.

Slots:

- `<ticket>`: the ticket being built.
- `<spec>`: its spec, whose spec branch is `<PREFIX>-<spec>`.
- `<worktree>`: `.claude/worktrees/<PREFIX>-<ticket>`, on branch `<PREFIX>-<ticket>`.
- `<helpers>`: shared helpers and constants earlier tickets added, by path, or "none". Only importable ones: a test-support module or a production module, never a helper that lives inside a test file, which can be reused only by copying it or importing from the test.
- `<squash order>`: the spec's squash order and this ticket's predecessor, or "none".
- `<evidence tool>`: the project's tool that stores screenshots and other files durably and prints links to them (for example `scripts/attach-evidence`), or "none".

## Steps

1. **Work only in `<worktree>`.** Rule: **Branches** in `spec-workflow.md`. Done when `git -C <worktree> branch --show-current` prints `<PREFIX>-<ticket>` and every repo path you edit is under `<worktree>`.
2. **Run `scripts/setup` in `<worktree>`.** Rule: **The loop** in `git-workflow.md`. Done when it exits 0.
3. **Confirm the branch is based on the spec branch.** Done when, after `git fetch origin`, `git merge-base --is-ancestor origin/<PREFIX>-<spec> HEAD` exits 0. If it doesn't and the branch has no commits of its own, reset it onto `origin/<PREFIX>-<spec>`; once it has work, merge the tip in instead.
4. **Confirm the base is green.** Run `scripts/check` on the branch. Rule: **The loop** in `git-workflow.md`. Done when it exits 0, before any edit, or when the red step is the one your ticket fixes (the exception in **The loop**). Otherwise, if it is red, post nothing to the ticket: report the failing step to the orchestrator and stop; the orchestrator fixes the spec tip (**Never stack a ticket on a red spec tip** in `implementing.md`).
5. **Read the ticket, the spec and the rules.** The ticket and spec as JSON with comments (**Reading** in `docs/agents/issue-tracker.md`; the latest comment wins), the hand-backs on tickets it is blocked by, then `implementing.md`, `git-workflow.md` and `CODING_STANDARDS.md` if present. Done when you can name the evidence each acceptance criterion needs.
6. **Build with `tdd`, reusing each helper in `<helpers>`.** Rule: **Building a ticket** in `implementing.md`. A docs ticket is written with the `writing-for-agents` skill instead. Take each expected value from the spec, a cited document or a literal; show each new invariant test red once, running old code only in its own worktree; commit every proof script as a test `scripts/check` runs, a check you ran by hand included (a step run from `/tmp`, a command and its exit code). Any change to another ticket's test assertion, its inputs included, means stop and report the conflict, unless your ticket names that test as one it moves or changes (for a move, where each of its assertions goes); an old test stays beside its replacement only when it reaches what the new interface can't. Edit `CODING_STANDARDS.md` only to repoint a path or name your change moved, and flag any other change it needs in the hand-back. Store each screenshot with `<evidence tool>` and link what it prints in the hand-back; with "none", a screenshot is not evidence, because scratch files are cleared. A screenshot only supports a criterion; a check left to the user's eye is the `ready-for-human` ticket's. Update `CLAUDE.md`'s Layout when you add a module or give one a new responsibility. Done when every criterion, and every path and surface the ticket names, has its evidence in hand.
7. **Commit on `<PREFIX>-<ticket>`.** Done when `git status` is clean.
8. **Merge the spec tip in once your predecessor has landed.** Rule: **Starting a spec** in `implementing.md`. It has landed when `gh issue view <n> --json state` prints `CLOSED`. With no predecessor, merge the current tip and go on. With one still open, don't merge: run step 9 on your own branch, post nothing, push nothing, and report "waiting on #<n>" to the orchestrator. When the orchestrator says it landed, merge the tip once, then do steps 9 to 11, so that check, push and CI each run once, on the merged tip. Done when `git merge-base --is-ancestor origin/<PREFIX>-<spec> HEAD` exits 0 after a fresh fetch.
9. **Get `scripts/check` passing.** Rule: **Green** in `git-workflow.md`. Done when it passes on the merged branch with no commits after it.
10. **Push, start CI and wait for it.** `git push -u origin <PREFIX>-<ticket>`. `check.yml` runs only on PRs and `main`, so start it on your branch: `gh workflow run check.yml --ref <PREFIX>-<ticket>`. Wait as **Waiting on CI** in `git-workflow.md` says, on the run whose `headSha` is your tip (`gh run list --branch <PREFIX>-<ticket> --workflow check.yml --json databaseId,headSha`); right after the dispatch, the newest run listed can be an older one. The push is how the ticket lands: `scripts/squash-ticket` refuses a branch without a green run on its exact tip. Done when that run passed on your tip.
11. **Post your hand-back on the ticket.** Rule: **Hand-backs and found bugs** in `docs/agents/issue-tracker.md`. Draft it in your scratchpad as `handback-<PREFIX>-<ticket>.md`, and put `<PREFIX>-<ticket>` in the name of every scratch file of yours, so parallel implementers never write one another's files. Done when the comment is posted, mapping each line `scripts/removed-tests origin/<PREFIX>-<spec>` prints to its successor (old title → new title) or saying why it was dropped, naming the break that turned each new invariant test red, any test conflict you stopped on, and the issue filed for each real bug you found outside the ticket. Leave the ticket open; `scripts/squash-ticket` closes it.
12. **Report to the orchestrator** in a few lines: the commit, the CI run, anything the hand-back flags. Done when it has the report and no background command of yours is still running.

Squashing into the spec branch and merging into `main` are the orchestrator's, never yours.

## The review-fix variant

Same steps, with `<ticket>` replaced by `<spec>-review` in the branch, worktree and scratch names. The work is the numbered fix list on the spec issue (**Review before the PR to `main`** in `implementing.md`); the hand-back goes on the spec issue and cites one list item per fix.
