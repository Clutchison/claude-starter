---
name: retro-for-spec
description: "Run a retro: /retro and /coding-standards harvest together, findings merged into one table for /to-spec."
disable-model-invocation: true
---

A **retro** looks back at a session, or at a spec after it merges, for what to change in the agent's environment. This skill runs both halves of one in parallel, `retro` and the _Harvest_ branch of `coding-standards`, and merges their findings into one table. The user strikes rows, then runs `/to-spec`, and the spec is the only place anything is acted on: this skill writes nothing.

## Steps

### 1. Pin the input

The input is whatever the user named: a session, or a spec (the spec issue, its tickets' hand-backs and the review PR, plus the sessions that built it). Default to the current session. The subagents start with fresh context and cannot see this conversation, so every session goes to them as a log path.

Session logs live in `~/.claude/projects/<slug>*/`, where `<slug>` is the project's absolute path with every character other than a letter or digit replaced by `-` (`/home/me/code/app` → `-home-me-code-app`). The `*` takes in the project's worktrees, whose folders share that prefix. Each session is a `<id>.jsonl` file; the subagents it started, implementers included, are `<id>/subagents/*.jsonl`.

- **The current session**: the newest `.jsonl` under those folders that contains this `/retro-for-spec` invocation (`grep -l`, then the newest by modification time). Up to four agents share this machine, so the newest file alone can be another agent's.
- **A spec**: every `.jsonl` under those folders, main logs and `subagents/` alike, that mentions the spec branch `<PREFIX>-<spec>` or any of its tickets' branches, each as a whole word so `ON-1` misses `ON-12` (`grep -rlw`; `prefix` in `.claude/starter.json`; the tickets are the spec issue's sub-issues). Also resolve the spec issue, each ticket's hand-back comment, and the review PR to their numbers.
- **A session the user named**: its log path.

Resolve everything now, so a missing log fails here and not inside two subagents.

Done when every piece of the input is a log path, issue number or PR number both subagents can open.

### 2. Run both halves in parallel

Start two `general-purpose` subagents in one message (each needs Bash, `gh` and the Skill tool), each with a fresh context window and the full list from step 1. They read the logs themselves, in full:

- **Retro**: read `.claude/skills/retro/SKILL.md` and follow it through presenting candidates.
- **Standards**: read `.claude/skills/coding-standards/SKILL.md` and follow its _Harvest_ branch through the table.

When the caller gave a projected cost, put the whole of it on a line of its own in each subagent's prompt, `Projected cost: N%`: the two start together, so each carries the batch's total. The usage-gate hook's docstring (`~/.claude/hooks/usage-gate`) says how it reads the line.

Give each this brief as well: _Report findings only. Edit no file and file no issue: the user approves everything later, in one spec. Return one row per finding: the finding, its source (your retro category or filter rung), its landing (standards rule, check, doc, glossary entry, ADR, starter lesson, or drop), the proposed text or check, and how consequential it is. Mark a finding that would help every project, not just this one, as a starter lesson._

Done when both subagents have returned.

### 3. Merge into one table

Merge the two lists. Where both halves found the same thing (the retro's _Coding standards_ category overlaps the harvest), keep one row, list both sources, and keep the more specific landing and text. Order rows most consequential first and number them. Each row's kind is _add_, _merge_ or _retire_: the halves' rows are _add_; step 4 adds the _merge_ and _retire_ rows.

| # | Kind | Finding | Source | Landing | Proposed text or check |
|---|------|---------|--------|---------|------------------------|

Done when every row from both subagents is in the table, merged or as its own row.

### 4. Weigh retiring the rules beside them

A retro weighs retiring rules as well as adding them. For each doc section a row's proposed text would change, list the doc-only lessons whose rule lives in that section. A lesson is doc-only when its **Enforced** line says "doc only" (in any case) and names no code enforcement: no check step, hook, script, test or ruleset. When "doc only" qualifies one clause of a line that also names code enforcement ("Permission itself: doc only."), only that clause's rule is doc-only: list it under the lesson's title, and a proposal may retire that rule from its doc, dropping the clause from the Enforced line, but never the lesson, whose code enforcement stays on record. Its rule lives in the doc and section its Enforced line names; when the line names no doc or no section, find the rule by searching the docs for its wording (`git grep`). The lessons are in `LESSONS.md` at the root of the starter repo: read it there when this project is the starter (`starter_repo` in `.claude/starter.json` names this repo), and otherwise with `gh api repos/<starter_repo>/contents/LESSONS.md -H 'Accept: application/vnd.github.raw'`. When `starter_repo` is absent, tell the user, and list each touched section with "lessons not read: no `starter_repo`" instead.

Under each section, give each lesson its `### ` title and a proposal with its reason: _keep_, _merge_ (naming the rule it merges into) or _retire_. Add each _merge_ and _retire_ to the table as its own row, with the lesson's title, its doc and its heading. There is no quota: a section may keep every lesson.

In another project, a _merge_ or _retire_ row lands as a starter lesson marked as a retirement: its `lesson` issue's title starts with "Retire:" and its body names the lesson's title, the rule's doc and heading, and the reason. The project edits nothing for it. When `starter_repo` is absent, tell the user and print each such issue's title and body instead.

Done when every section a row changes is listed, each with its doc-only lessons (or "none") and a proposal and reason for each.

### 5. Hand over to `/to-spec`

Below the table, write:

> Strike any rows you don't want (by number), then run `/to-spec`. When writing the spec: leave out struck rows and rows landing as _drop_; put "Source: `/retro-for-spec`" under Further Notes; make the starter lessons one ticket that files each on the starter repo as step 5 of the `retro` skill says, each retirement marked as step 4 says. In the starter itself, an accepted retirement lands as **Retro** in `docs/agents/orchestrating.md` says.

When the user strikes rows, mark each struck row _dropped_ in a reply, so `/to-spec` reads the final set from the conversation.
