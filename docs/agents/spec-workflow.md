# Spec workflow

The order a spec is built in, from grilling to retro, and the git side of each step. The rules each step applies are in [`writing-tickets.md`](writing-tickets.md), [`building-a-ticket.md`](building-a-ticket.md) and [`orchestrating.md`](orchestrating.md); branch names and who may merge are **Branch rules** in `docs/agents/issue-tracker.md`; worktrees, green and CI waits are in `git-workflow.md`.

## Branches

```
main
 └── <PREFIX>-<spec>             spec branch: the spec's integration branch
      ├── <PREFIX>-<ticket>      ticket branch, one per ticket, cut from the spec branch
      └── <PREFIX>-<spec>-review review-fix branch, one per spec
```

- Each branch has one worktree at `.claude/worktrees/<branch>`; the main checkout stays on `main`.
- **Always squash.** A ticket lands on the spec branch as one commit; the spec lands on `main` as one commit. Git does not record a squash as a merge, so a squashed branch takes no more pushes and its name is retired.

## Steps

**Announce long waits.** Before any wait longer than 5 minutes (CI, an implementer, a squash's check), the orchestrator tells the user what it is waiting on and when it expects the wait to end. A silent wait looks like a stalled run.

1. **Plan.** Grill the spec, then file it with `/to-spec`. A spec that changes what the user sees is grilled on that behaviour before `/to-spec`, even one from `/improve-codebase-architecture`. Commit what grilling settled to the spec branch as soon as the spec issue exists (**Planning a spec** in `orchestrating.md`).
2. **Start.** Check `main`'s CI (**The loop** in `git-workflow.md`). Build on `<PREFIX>-<spec>` if it exists, locally or on `origin`; otherwise cut it from `origin/main`. Its worktree is `.claude/worktrees/<PREFIX>-<spec>`. Open the spec's draft PR once the branch has a commit ahead of `main` (`gh pr create --draft --base main --head <PREFIX>-<spec>`, unless `gh pr list --head <PREFIX>-<spec>` shows one); its body ends `Closes #<spec>`. Create the spec's Spec log (**Spec log** below). Details: **Starting a spec** in `orchestrating.md`.
3. **Slice** into tickets with `/to-tickets`, by **Writing tickets** in `writing-tickets.md`, and post the coverage map and any squash order on the spec issue.
   - **Existing issues as tickets**: link each as a sub-issue and post a `Ticket-ready (spec #<n>)` comment on it naming its files by path, its chain and predecessor, and every brief fact re-checked against the current tip; the latest comment wins. Then the coverage map.
4. **Build each frontier ticket**: one whose blockers are closed and whose predecessor, if any, is squashed in (**Starting a spec** in `orchestrating.md`). The orchestrator creates the ticket's worktree before starting its implementer, from the main checkout:

   ```sh
   git fetch origin
   git worktree add --no-track -b <PREFIX>-<ticket> .claude/worktrees/<PREFIX>-<ticket> origin/<PREFIX>-<spec>
   git config branch.<PREFIX>-<ticket>.starterSpec <spec>
   ```

   `--no-track` leaves the branch without an upstream; the implementer sets its own on first push. The `starterSpec` key makes the branch's commits take the ticket-branch run (ADR 0009). A fresh implementer subagent per ticket follows [`implementer-brief.md`](implementer-brief.md): it builds, merges the spec tip in only as the merge rule under **Building a ticket** in `building-a-ticket.md` says, gets green, pushes (waiting on CI only when `squash-ticket` requires CI on its tip), and posts its hand-back. The ticket gets no PR.
5. **Squash each ticket in**, as the orchestrator, from the main checkout: `scripts/squash-ticket <ticket>`. It refuses while CI's newest run on the spec branch's tip failed, and requires a finished pass on the ticket branch's exact tip only in the cases its docstring's step 3 names. It squashes the branch into the spec branch as one commit, runs `scripts/setup` then `scripts/check` in the spec worktree, pushes, comments the squash on the ticket and closes it. Read the hand-back first (**Squashing into the spec branch** in `orchestrating.md`). Update the Spec log after each squash. Each squash can open new frontier tickets: back to step 4.
6. **Review** once every ticket is in: it starts only when every Follow-up ticket has been squashed. Review by ref from the main checkout, then squash the fixes in with `scripts/squash-ticket --review <spec>`: **Review before the PR to `main`** in `orchestrating.md`.
7. **PR.** Write the review summary into the PR body, mark it ready, and wait for its CI. Merge only as **Branch rules** say: when the user says so, through `scripts/merge-pr <PR>`.
8. **Retro or check-in.** After the merge, **Retro** in `orchestrating.md` says which is due, from the triggers the Spec log's final update records, and when the spec is finished.

## Spec log

The orchestrator keeps where the spec stands in one comment on the spec issue, its **Spec log**, so that a session resuming the spec after `/clear`, compaction or a new day doesn't rebuild it from memory.

- **Created at step 2** (Start), **updated after every numbered step and every squash**, by the orchestrator only: `scripts/spec-log <spec> --body-file <file>` creates it or replaces it in place. Never post it with `gh issue comment` or edit it with `--edit-last`, which can hit a hand-back.
- **Read it first.** Any orchestrator session on the spec runs `scripts/spec-log <spec>` before reading the spec issue's other comments, then checks what it says against the branches and issues before acting.
- **Contents**: the step above the spec is at, the squash order, tickets squashed, each Follow-up ticket beside the ticket it came from, implementers running (ticket, branch, worktree), what's blocked and on what, and the next action. Free-form Markdown; the script parses only its `## Usage` section.
- **Deferred findings**: a list in the Spec log of every per-ticket review finding labelled Deferred, each with its ticket, its axis and one line. When each is added and how the whole-spec fix round takes them: **Squashing into the spec branch** and **Review before the PR to `main`** in `orchestrating.md`.
- **Usage and time**: a `## Usage` table in the Spec log, one row per subagent or squash. `scripts/spec-log <spec> --usage <role> <label> before|after` adds and completes the rows, so the table is never edited by hand, and a `--body-file` rewrite keeps it. Its docstring has the columns, the roles, what a rerun does, and what it records for a figure it can't read.
- **Bracket every subagent and every squash**: run `--usage <role> <label> before` just before starting an implementer, a review, the whole-spec fixer or a retro, before resuming an implementer for a fix round (a SendMessage resume counts as a subagent run), and before each `scripts/squash-ticket`; run `after` when it reports or the squash ends, one at a time. Labels: `#<ticket>` for a ticket's build (role implementer), its reviews (review) and its squash (squash); `#<ticket> fix <k>` for the implementer's k-th fix round (role implementer); `#<spec>` for the whole-spec review, its fixer and the retro. A skill that starts several subagents at once (`/code-review`, `/retro-for-spec`) is one row. A ticket's build, review, fixes and squash then read from its rows, and the cost figures and ticket sizes are rewritten from them (**Retro** in `orchestrating.md`).
- **The final update**, at step 8, gives the spec's total wall-clock time (the first row's start to the last row's end) and its ticket count, read against the aim of about an hour for a medium spec (3–5 tickets). It also lists the retro triggers (**Retro** in `orchestrating.md`) that fired, or "none", each with its evidence: the red CI run's link, the ticket number, the fix list's length, the gate's denial, the bug's issue.

## Keeping branches current

Merge `main` into the spec branch when it falls behind (never rebase: **Branch rules**). A ticket branch merges the spec tip only as the merge rule under **Building a ticket** in `building-a-ticket.md` says, not each time the tip moves.

## Fixes after a squash

A fix to a ticket already squashed in gets a new issue and its own branch off the current spec tip, squashed in like any ticket. The old ticket's branch is retired. A fix for a red spec tip squashes with `scripts/squash-ticket --fixes-red-tip` (its docstring's step 3 says what that skips).
