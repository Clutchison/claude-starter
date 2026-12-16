# Implementer brief

The steps an implementer follows to build one ticket of a spec, in order. The orchestrator fills the slots and points the implementer here; it doesn't write the brief again. Each step names the rule it comes from, and that rule is the source of truth. The docs you read before you start are the list under **Required reads**, and nothing else.

Slots:

- `<ticket>`: the ticket being built.
- `<spec>`: its spec, whose spec branch is `<PREFIX>-<spec>`.
- `<worktree>`: `.claude/worktrees/<PREFIX>-<ticket>`, on branch `<PREFIX>-<ticket>`.
- `<helpers>`: shared helpers and constants earlier tickets added, by path, or "none". Only importable ones: a test-support module or a production module, never a helper that lives inside a test file, which can be reused only by copying it or importing from the test.
- `<squash order>`: the spec's squash order and this ticket's predecessor, or "none".
- `<evidence tool>`: the project's tool that stores screenshots and other files durably and prints links to them (for example `scripts/attach-evidence`), or "none".

## Required reads

Read each item in full at step 5. A path is from the project root; `path › Heading` means only that `## ` section. Any other doc a step names is a pointer: open it at that heading when the step needs it.

- `docs/agents/building-a-ticket.md`
- `docs/agents/git-workflow.md › The loop`
- `docs/agents/git-workflow.md › Green`
- `docs/agents/git-workflow.md › Waiting on CI`
- `docs/agents/issue-tracker.md › Hand-backs and found bugs`
- `CODING_STANDARDS.md` (if present)

## Steps

**Send a decision question at once, every step.** When you need a decision from the orchestrator or the user, send the question to the orchestrator at once with SendMessage, `to: "main"` (when SendMessage is deferred, load it first with ToolSearch `select:SendMessage`; it reaches `main` because you run in the background, as **Starting a spec** in `orchestrating.md` says). Name the work that depends on the answer, and go on with the work that doesn't. Don't hold the question for your final report; send it first: the report reaches the orchestrator only when you end, which may be never. When only work that depends on the answer is left, report "waiting on my question to the orchestrator: <question>" and stop; the orchestrator answers by SendMessage, which resumes you.

1. **Work only in `<worktree>`.** Rule: **Branches** in `spec-workflow.md`. Done when `git -C <worktree> branch --show-current` prints `<PREFIX>-<ticket>` and every repo path you edit is under `<worktree>`.
2. **Run `scripts/setup` in `<worktree>`.** Rule: **The loop** in `git-workflow.md`. Done when it exits 0.
3. **Confirm the branch is based on the spec branch.** Done when, after `git fetch origin`, `git merge-base --is-ancestor origin/<PREFIX>-<spec> HEAD` exits 0. If it doesn't and the branch has no commits of its own, reset it onto `origin/<PREFIX>-<spec>`; once it has work, merge the tip in instead.
4. **Confirm the base is green.** The base is green when CI passed on the spec tip's exact SHA: with `<sha>` from `git rev-parse origin/<PREFIX>-<spec>` (your HEAD after step 3, when the branch has no commits of its own) and `<workflow>` the name `scripts/squash-ticket --ci-workflow` prints, `gh run list --commit <sha> --workflow <workflow> --json conclusion,status,event` lists a run whose `conclusion` is `success` (`--commit` needs gh 2.40.0 or later). Any event counts: on a spec branch CI often runs only as the draft PR's `pull_request` runs. When no run on that SHA has passed (none listed, still running, cancelled or failed), or HEAD is not that SHA, run `scripts/check` on the branch (Rule: **The loop** in `git-workflow.md`). Done when CI's pass is listed or `scripts/check` exits 0, before any edit, or when the red step is the one your ticket fixes (the exception in **The loop**). Otherwise, if it is red, post nothing to the ticket: report the failing step to the orchestrator and stop; the orchestrator fixes the spec tip (**Never stack a ticket on a red spec tip** in `orchestrating.md`).
5. **Read the ticket, the spec and the Required reads.** The ticket and spec as JSON with comments (**Reading** in `docs/agents/issue-tracker.md`; the latest comment wins), the hand-backs on tickets it is blocked by, then each item under **Required reads**. Done when you can name the evidence each acceptance criterion needs.
6. **Build with `tdd`, reusing each helper in `<helpers>`.** Rule: **Building a ticket** in `building-a-ticket.md`. A docs ticket is written with the `writing-for-agents` skill instead. Take each expected value from the spec, a cited document or a literal; show each new invariant test red once, running old code only in its own worktree; commit every proof script as a test `scripts/check` runs, a check you ran by hand included (a step run from `/tmp`, a command and its exit code). Any change to another ticket's test assertion, its inputs included, means stop and report the conflict, unless your ticket names that test as one it moves or changes (for a move, where each of its assertions goes); an old test stays beside its replacement only when it reaches what the new interface can't. Edit `CODING_STANDARDS.md` only to repoint a path or name your change moved, and flag any other change it needs in the hand-back. Store each screenshot with `<evidence tool>` and link what it prints in the hand-back; with "none", a screenshot is not evidence, because scratch files are cleared. A screenshot only supports a criterion; a check left to the user's eye is the `ready-for-human` ticket's. Done when every criterion, and every path and surface the ticket names, has its evidence in hand.
7. **Commit on `<PREFIX>-<ticket>`.** Done when `git status` is clean.
8. **Merge the spec tip in only as the merge rule says.** Rule: the merge rule under **Building a ticket** in `building-a-ticket.md`. With no predecessor, merge nothing and go on. A predecessor has landed when `gh issue view <n> --json state` prints `CLOSED`. With one still open, don't merge: run step 9 on your own branch, post nothing, push nothing, and report "waiting on #<n>" to the orchestrator. When the orchestrator says it landed, merge the tip once, then do steps 9 to 11, so that check, push and CI each run once, on the merged tip. Done when you merged nothing (no predecessor), or, at the one merge, when `git merge-base --is-ancestor origin/<PREFIX>-<spec> HEAD` exits 0 after a fresh fetch; it is checked then, not before each push.
9. **Get `scripts/check` passing.** Rule: **Green** in `git-workflow.md`; run it in the background (**Waiting on CI** in `git-workflow.md`). Done when it passes on your tip with no commits after it.
10. **Push, start CI and wait for it.** Run `scripts/ci-run` in `<worktree>`: it pushes `<PREFIX>-<ticket>`, starts the project's CI workflow on it (the name `scripts/squash-ticket --ci-workflow` prints) and waits on the run whose `headSha` is your tip. Rerun it while it exits 124; its docstring says what each other exit means and what to do next. Write no dispatch or wait of your own. Run it in the background: **Waiting on CI** in `git-workflow.md`. The push is how the ticket lands: `scripts/squash-ticket` refuses a branch without a green run on its exact tip. Done when `scripts/ci-run` exits 0.
11. **Post your hand-back on the ticket.** Rule: **Hand-backs and found bugs** in `docs/agents/issue-tracker.md`, for what it contains. Before posting, check every sentence you added to a doc, docstring, comment or the hand-back against your tip, and take each count or list (tests, files, findings) from a command run there. Draft it in your scratchpad as `handback-<PREFIX>-<ticket>.md`, and put `<PREFIX>-<ticket>` in the name of every scratch file of yours, so parallel implementers never write one another's files. Done when every such sentence is borne out by the tip and the comment is posted, mapping each line `scripts/removed-tests origin/<PREFIX>-<spec>` prints to its successor (old title → new title, with the input the successor feeds and the value it expects, the same as the old test's) or saying why it was dropped, naming the break that turned each new invariant test red, any test conflict you stopped on, and the issue filed for each real bug you found outside the ticket. Leave the ticket open; `scripts/squash-ticket` closes it.
12. **Report to the orchestrator** in a few lines: the commit, the CI run, anything the hand-back flags. Done when it has the report and no background command of yours is still running.

Squashing into the spec branch and merging into `main` are the orchestrator's, never yours.

## The review-fix variant

Same steps and the same Required reads, with `<ticket>` replaced by `<spec>-review` in the branch, worktree and scratch names. The work is the numbered fix list on the spec issue (**Review before the PR to `main`** in `orchestrating.md`); the hand-back goes on the spec issue and cites one list item per fix.
