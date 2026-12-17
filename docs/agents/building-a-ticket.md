# Building a ticket

Read by the implementer of a ticket before it builds; the steps it follows are [`implementer-brief.md`](implementer-brief.md).

## Building a ticket

- **Test seams come from the ticket.** Tests drive the real code through the seam the ticket names and assert what the outside sees.
  - **A test's expected value comes from the spec, a cited document or a literal, never from the code under test** (no calling the function to compute what it should return). A test whose expected value the code computes passes by construction.
  - **A new invariant test is shown red once** by breaking the code it guards, and the hand-back names that break. A test never seen red may test nothing.
  - **A script that proves behaviour is committed as a test that `scripts/check` runs**, a check run by hand included (a step run from `/tmp`, a command and its exit code); "checked by hand" for a criterion an agent can prove is a gap. Scratchpad proof is cleared with the session, and the next change reopens the bug with nothing failing.
  - **A "fails before the fix" proof runs the old code in its own worktree** (`git worktree add <dir> <old-sha>`, removed afterwards), never by checking old files out over your work, which risks losing it.
  - **Move or change an earlier ticket's test only when your ticket names it** under `## Tests this ticket changes`, and how it changes: for a move, where each of its assertions goes. An earlier ticket's assertion is its evidence, and a test's inputs are part of its assertion. Any other change to one, including one that blocks your change, means stop and report the conflict in the hand-back; the orchestrator settles it with the spec. An old test stays beside its replacement only when it reaches something the new interface can't. The hand-back maps each title `scripts/removed-tests origin/<PREFIX>-<spec>` lists to the test that now carries its assertions (old title → new title, the input the successor feeds and the value it expects, the same as the old test's), or says why it was dropped.
- **The merge rule: a ticket branch merges the spec tip only for a squash conflict, once.** A ticket starts from the tip after any predecessor's squash, and `squash-ticket` merges it into the tip and checks the squashed result. When that squash conflicts, the orchestrator sends it back, and the implementer merges the tip in once, resolves it, and gets its ticket-branch run passing on the merged tip. Apart from the brief's step 3, for a branch created off an old tip, there is no other merge: a sibling's squash is never a reason to merge.
- **A ticket lands by push, with no PR**: pushed only with its ticket-branch run passing on its tip, since the squash runs the full check; when CI on that push must pass: **Waiting on CI** in `git-workflow.md`. The spec's draft PR is its only PR.
- **A fix round lands as one commit.** Each commit pays for a check through the pre-commit hook: a round of claude-starter spec #172 committed in three parts took about 28 minutes more than one commit would have.
- **A hand-back is done only when every path and surface the ticket names has its evidence.** Hand-back contents and filing found bugs: **Hand-backs and found bugs** in `docs/agents/issue-tracker.md`.
- **Parallel implementers use distinct scratch file names**, each containing the branch name, so none overwrites another's.
