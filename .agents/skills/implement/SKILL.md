---
name: implement
description: "Implement a piece of work based on a spec or set of tickets."
disable-model-invocation: true
---

Implement the work described by the user in the spec or tickets.

Before starting work: if the working tree is dirty, stop and ask. Otherwise start the branch, named as **Branch rules** in `docs/agents/issue-tracker.md` say, the way **The loop** in `docs/agents/git-workflow.md` says; in a project without `git-workflow.md`, switch to `main`, pull it up to date (`git pull --ff-only`), then start it there. In a fresh worktree, run `scripts/setup` before building or testing anything.

If the user passes a ticket reference, fetch it (and its spec, if any) from the issue tracker and state its title before starting. If the reference is ambiguous, ask.

Fetch the ticket with its comments, and read the body and every comment before planning or touching code. Comments can narrow, amend or override the body; where they conflict, the latest comment wins. If a comment leaves the scope unclear, ask.

If `CODING_STANDARDS.md` exists at the repo root, read it before writing code.

Call the Skill tool with "tdd" where possible, at pre-agreed seams.

Read whole files only where you will edit them; elsewhere, read the parts you need.

Run typechecking regularly, single test files regularly, and the full check when **The loop** in `docs/agents/git-workflow.md` says; in a project without that doc, the full test suite once at the end.

Once done, commit your work to the current branch.

Then call the Skill tool with "code-review" to review the work. Commit any fixes on top.
