# Implementer brief

The steps an implementer follows to build one ticket of a spec, in order. The orchestrator fills the slots and points the implementer here; it doesn't write the brief again. Each step names the rule it comes from, and that rule is the source of truth. The docs you read before you start are the list under **Required reads**, and nothing else.

Slots:

- `<ticket>`: the ticket being built.
- `<spec>`: its spec, whose spec branch is `<PREFIX>-<spec>`.
- `<worktree>`: `.claude/worktrees/<PREFIX>-<ticket>`, on branch `<PREFIX>-<ticket>`.
- `<helpers>`: shared helpers and constants earlier tickets added, by path, or "none".
- `<squash order>`: the tickets building beside this one, or "none"; a predecessor is squashed in before this ticket starts.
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
4. **Confirm the base is green.** The base is green when the newest CI run on the spec tip's exact SHA passed or is still running (`squash-ticket` checked the squashed result before pushing it): with `<sha>` from `git rev-parse origin/<PREFIX>-<spec>` (your HEAD after step 3, when the branch has no commits of its own) and `<workflow>` the name `scripts/squash-ticket --ci-workflow` prints, the first run `gh run list --commit <sha> --workflow <workflow> --json conclusion,status,event` lists (newest first) has `conclusion` `success` or a `status` other than `completed` (`--commit` needs gh 2.40.0 or later). Any event counts: on a spec branch CI often runs only as the draft PR's `pull_request` runs. When none is listed, the newest finished any other way, or HEAD is not that SHA, run `scripts/check` on the branch (Rule: **The loop** in `git-workflow.md`). Done when that run is listed or `scripts/check` exits 0, before any edit, or when the red step is the one your ticket fixes (the exception in **The loop**). Otherwise, if it is red, post nothing to the ticket: report the failing step to the orchestrator and stop; the orchestrator fixes the spec tip (**Never stack a ticket on a red spec tip** in `orchestrating.md`).
5. **Read the ticket, the spec and the Required reads.** The ticket and spec as JSON with comments (**Reading** in `docs/agents/issue-tracker.md`; the latest comment wins), the hand-backs on tickets it is blocked by, then each item under **Required reads**. Done when you can name the evidence each acceptance criterion needs.
6. **Build with `tdd`, reusing each helper in `<helpers>`.** Rule: **Building a ticket** in `building-a-ticket.md`. A docs ticket is written with the `writing-for-agents` skill instead. Store each screenshot with `<evidence tool>` and link what it prints in the hand-back; with "none", a screenshot is not evidence, because scratch files are cleared. A screenshot only supports a criterion; a check left to the user's eye is the `ready-for-human` ticket's. Done when every criterion, and every path and surface the ticket names, has its evidence in hand.
7. **Commit on `<PREFIX>-<ticket>`.** Done when `git status` is clean.
8. **Merge the spec tip in only when a squash conflict comes back.** Rule: the merge rule under **Building a ticket** in `building-a-ticket.md`. You start after any predecessor's squash, so merge only when the orchestrator reports your squash conflicting: merge the tip in once, resolve it, and go on from step 9. Done when you merged nothing, or, after the one merge, `git merge-base --is-ancestor origin/<PREFIX>-<spec> HEAD` exits 0 after a fresh fetch.
9. **Get `scripts/check` passing.** Rule: **Green** in `git-workflow.md`; run it in the background (**Waiting on CI** in `git-workflow.md`). Done when it passes on your tip with no commits after it.
10. **Push** once `scripts/check` is green on your tip (a pass of the pre-commit hook's run counts): `git push -u origin <PREFIX>-<ticket>`. The push is how the ticket lands. Only when `scripts/squash-ticket` would require CI on your tip (its docstring's step 3 says when), push with `scripts/ci-run` in `<worktree>` instead, run in the background (**Waiting on CI** in `git-workflow.md`); its docstring says what each exit means. Write no dispatch or wait of your own. Done when the push succeeded, and with `ci-run`, when it exits 0.
11. **Post your hand-back on the ticket.** Rule: **Hand-backs and found bugs** in `docs/agents/issue-tracker.md`, and what **Building a ticket** in `building-a-ticket.md` asks a hand-back to name. Before posting, check every sentence you added to a doc, docstring, comment or the hand-back against your tip, and take each count or list (tests, files, findings) from a command run there. Draft it in your scratchpad as `handback-<PREFIX>-<ticket>.md`. Done when every such sentence is borne out by the tip and the comment is posted. Leave the ticket open; `scripts/squash-ticket` closes it.
12. **Report to the orchestrator** in a few lines: the commit, the CI run when step 10 started one, anything the hand-back flags. Done when it has the report and no background command of yours is still running.

Squashing into the spec branch and merging into `main` are the orchestrator's, never yours.

## The review-fix variant

Same steps and the same Required reads, with `<ticket>` replaced by `<spec>-review` in the branch, worktree and scratch names. The work is the numbered fix list on the spec issue (**Review before the PR to `main`** in `orchestrating.md`); the hand-back goes on the spec issue and cites one list item per fix.
