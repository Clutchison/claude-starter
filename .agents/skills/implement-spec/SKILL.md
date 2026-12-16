---
name: implement-spec
description: "Implement the result of /to-spec and /to-tickets in code."
disable-model-invocation: true
---

You have been provided a spec. This spec should have tickets associated with it, describing how to implement the spec.

The issue tracker should have been provided to you. If not, tell the user to run `/setup-matt-pocock-skills`.

The goal is the entire spec implemented on a single **integration branch**, with every ticket resolved the way the issue tracker closes work.

Keep the spec's Spec log as **Spec log** in `docs/agents/spec-workflow.md` says.

The tickets are not a list of steps. They are a **task graph** with blocking relationships between them. This means there is always a **frontier** of tickets which are ready to be grabbed.

Delegate all hands-on work, including debugging, to subagents, each started with a fresh context window.

Communication to and from subagents should be sparse. Communicate primarily through **context pointers**: to the spec, tickets, research notes, and previous commits. Don't duplicate information already available via pointers.

**Implementer subagents** should be run in the background where possible for maximum concurrency.

## Steps

1. Read `process` in `.claude/starter.json`. Unless it is `full`, stop before starting anything: step 5 lands tickets with `scripts/squash-ticket` and follows `docs/agents/spec-workflow.md`, and both come only with the full process. Tell the user to run `bin/starter upgrade --process full` from the starter checkout (`source` in the same file), or to build the tickets one at a time with `/implement`. Otherwise, read the spec and tickets to understand the task graph. Done when every ticket is a sub-issue of the spec and the coverage map is posted; otherwise do **Slice** in `docs/agents/spec-workflow.md` first, which says how an existing issue becomes a ticket.

2. Create a **notes directory** outside the repo, readable and writable by every subagent. (optional) Use an **exploration subagent** to conduct any exploration required by the tickets - relevant codebase files or external documentation - and save its markdown notes there. This lets **implementer subagents** focus on implementation rather than exploration.

3. Start the integration branch (the spec branch) as **Branch rules** in `docs/agents/issue-tracker.md` says. When to open its draft PR: **Start** in `docs/agents/spec-workflow.md`.

4. Use a fresh **implementer subagent** for each ticket, each in its own worktree on its own branch. Each implementer subagent:
   - confirms its worktree is based on the integration branch before starting, and resets onto it if not;
   - runs `scripts/setup` in its fresh worktree before building or testing;
   - reads the notes directory first, and starts from the files the notes name;
   - reads `CODING_STANDARDS.md` at the repo root, if it exists, before writing code;
   - calls the Skill tool with `tdd` to build the ticket, sending independent reads, searches and edits as one parallel batch of tool calls;
   - before each commit, checks every new name against the _Avoid_ lists in `GLOSSARY.md`, and records any new domain term there;
   - writes a hand-off note to the notes directory: the files it changed, and the files each ticket it unblocks will edit;
   - merges the integration branch tip into its own branch only as the merge rule under **Building a ticket** in `docs/agents/building-a-ticket.md` says;
   - posts its hand-back as a comment on the ticket, since subagent reports get cleared from your context

   Pass `effort: medium` to the implementer of a small ticket (one area of the code, no schema change); other implementers run at their usual effort.

5. Once an **implementer subagent** completes, review its branch by ref from the main checkout, while other implementers keep working: run `git fetch origin`, then call the Skill tool with `code-review`, the fixed point `origin/<PREFIX>-<spec>` and the ref `origin/<PREFIX>-<ticket>`. Never check the ticket branch out, and never review in its worktree. Send its Blocking findings back to that same implementer (SendMessage), which fixes them on its branch; its Deferred findings go on the Spec log's list instead. Then squash its work into the integration branch with `scripts/squash-ticket`; don't merge tickets any other way. Which axes the review runs, and who squashes: **Squashing into the spec branch** in `docs/agents/orchestrating.md`.

6. If this changes the **frontier** of available tickets, kick off more **implementer subagents** to work on the new tickets. This allows for maximum concurrency.

7. Once all tickets are complete, review the spec and fix the findings as **Review before the PR to `main`** in `docs/agents/orchestrating.md` says.

8. If a draft PR exists, rewrite its body (keeping the closing references), comment the code review's reports on it and mark it ready for review. Otherwise, resolve each ticket the way the issue tracker closes work, and report the integration branch. Only the user authorises merging the spec into main: never merge it unasked and never pass the merge to a subagent. When the user authorises it, merge with `scripts/merge-pr`.

9. Clean up all **implementer subagent** worktrees.

10. Call the PushNotification tool (load it with ToolSearch `select:PushNotification` if it's deferred) with a one-line summary the user can act on: the spec, the PR link or integration branch, and anything left for them, such as failed tickets or unresolved review findings. Send it even if the run stopped early.
