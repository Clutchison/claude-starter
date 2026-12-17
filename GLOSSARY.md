# Claude Starter

The template every new project starts from, and the home where lessons from working with Claude across projects collect.

## Layers

**User layer**:
The rules and settings that apply to every project on this machine, living outside any one repo.
_Avoid_: global config, home config

**Starter**:
The template repo a new project is created from; it holds only what belongs inside a repo.
_Avoid_: boilerplate, project scaffold, template project

**Self-hosted Starter**:
A project built from its own `template/`: its manifest source is `.`, so `update` installs the root's working tree into the root, and the managed copies are committed and must match `template/`. The **Starter** is one.
_Avoid_: dogfooding, meta-project

**Core**:
The part of the **Starter** every project gets, code or not: agent conventions, glossary, ADRs, the issue process.
_Avoid_: base layer, common layer

**Code layer**:
The part of the **Starter** only software projects get: the green check, hooks, the branch-and-PR workflow.
_Avoid_: dev layer

**Overlay**:
A stack-specific addition on top of the **Code layer**, such as one for Python or TypeScript.
_Avoid_: flavor, stack variant

**Light process**:
The default way a **Code layer** project works: an issue, one branch and one pull request per change, and the green check.
_Avoid_: simple mode, basic mode

**Full process**:
The opt-in way a **Code layer** project works once it works through specs: a **Spec branch**, tickets, review, and a retro.
_Avoid_: software factory (except `software-factory`), heavy mode

## Lessons

**Lesson**:
A rule learned from something that went wrong or was corrected in a real project, or adopted from published research, kept with its reason and its origin.
_Avoid_: pro tip, best practice

**Retired lesson**:
A **Lesson** whose rule was taken out of every doc that stated it, kept with the date and the reason so a later **Retro** does not learn it again.
_Avoid_: archived lesson, deprecated lesson

**Required read**:
A doc, or one section of a doc, that an agent's brief tells it to read in full before it starts; together with the `CLAUDE.md` files loaded at startup, the text the read cap counts.
_Avoid_: mandatory reading, context docs

**Starter-owned read**:
The brief plus each **Required read** it lists that the **Starter** installs, so a project can't trim it: every one but the project's own `CODING_STANDARDS.md` and `CLAUDE.md` files. `27-read-cap` caps these words apart from the total.
_Avoid_: core reading, base docs

**Local mod**:
A deliberate change a project makes to a **Vendored skill**, which must survive upstream updates.
_Avoid_: forked skill, customisation

**Vendored skill**:
A skill copied into a repo from an upstream skill collection and pinned to an upstream commit.
_Avoid_: installed skill, third-party skill

**Doc pointer**:
A span in a Markdown doc that names something which must exist elsewhere: a path, a code name, or a heading or bold lead in another doc.
_Avoid_: doc reference, doc link, cross-reference

## Work

**Green stamp**:
The tree id of the tracked tree a passing full `scripts/check` ran on, with no untracked, not-ignored file present, kept per worktree in `starter-check-green` under the git dir (beside it, `starter-check-run` holds the token of the latest run that could write one), with, under it, the blob id of each file outside the checkout a step declares it reads (`# reads: outside <path>`); the pre-commit hook skips the check for a commit of exactly that tree while those files are unchanged. Its design and the options rejected: ADR 0007 (the tree) and ADR 0008 (the outside files).
_Avoid_: check cache, green marker, pass marker

**Docs-only run**:
The run `scripts/check` takes when `CI` is unset and every changed path is a doc: only the steps that declare `# reads: docs` run, every other one is named as skipped, and it writes no **Green stamp**. When it applies: `scripts/check`'s comment.
_Avoid_: quick check, fast check

**Ticket-branch run**:
The run `scripts/check --ticket-branch` takes on a spec's ticket branch, which the pre-commit hook passes when the branch has a `branch.<branch>.starterSpec` git config key: only the steps that declare `# runs: ticket-branch` or `# reads: docs` run, its test steps only the test modules picked from the changed paths (a step that reads docs runs whole), and it writes no **Green stamp**. The squash's full check and CI stay the gate (ADR 0009). When it applies: `scripts/check`'s comment.
_Avoid_: partial check, light check

**Usage gate**:
The user layer's hook `user/hooks/usage-gate` and the rule it enforces on the subagent tool, while the five-hour usage window is open: it denies a new subagent at the deny threshold or above, and from the warn threshold unless the prompt's stated projected cost keeps the window under the deny threshold. The thresholds and the line's form are in its docstring.
_Avoid_: usage guard, quota gate

**Retro**:
A look back at a session, or at a spec after it merges, for what to change in the agent's environment: checks, coding standards, docs, lessons.
_Avoid_: review meeting, post-mortem

**Check-in**:
The comment the orchestrator posts on a spec issue when no retro trigger fired, finishing the spec in place of a **Retro**. Its two lines: `docs/agents/orchestrating.md` › Retro.
_Avoid_: mini-retro, retro summary

**Spec branch**:
The integration branch for one spec; the spec's research, glossary changes and ADRs land on it, never straight on main.
_Avoid_: feature branch, epic branch

**Spec log**:
The one comment on a spec issue that the orchestrator keeps current: where the spec stands and what to do next, read first by any session that resumes the spec.
_Avoid_: progress file, status comment, run log

**Check log**:
The file in the temp dir where `scripts/squash-ticket` keeps the full output of the `scripts/check` it runs (its name: `squash-ticket`'s docstring), named in its failure. A file on one machine, overwritten by the next run of the same squash; not the **Spec log**, which is a comment on the spec issue.
_Avoid_: squash log, output log

**Blocking finding**:
A finding of a ticket's own review that sends the ticket back to its implementer before it is squashed: a bug, or a gap against the spec. One found in a first fix round's own fixes becomes a **Follow-up ticket** instead, unless it is a **Safety finding**: `docs/agents/orchestrating.md` › Squashing into the spec branch.
_Avoid_: must-fix finding, blocker finding

**Follow-up ticket**:
A sub-issue of the spec holding a new **Blocking finding** in code a ticket's first fix round added, so the ticket is squashed without another round. Filing it: `docs/agents/orchestrating.md` › Squashing into the spec branch; when it must be squashed: `docs/agents/orchestrating.md` › Review before the PR to `main`.
_Avoid_: follow-on ticket, spin-off ticket

**Safety finding**:
A **Blocking finding** that would let through what the spec's guard must block, lose or expose data, or turn the spec branch's check red. It still gets another fix round before the squash, never a **Follow-up ticket**.
_Avoid_: critical finding, security finding

**Deferred finding**:
A finding of a ticket's own review that waits for the whole-spec fix round instead: a sentence the tip doesn't bear out, a duplicated fact, a stale docstring, or a Standards judgement call.
_Avoid_: parked finding, postponed finding
