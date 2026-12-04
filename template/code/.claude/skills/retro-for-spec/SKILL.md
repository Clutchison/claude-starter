---
name: retro-for-spec
description: "Run a retro: /retro and /coding-standards harvest together, findings merged into one table for /to-spec."
disable-model-invocation: true
---

A **retro** looks back at a session, or at a spec after it merges, for what to change in the agent's environment. This skill runs both halves of one in parallel, `retro` and the _Harvest_ branch of `coding-standards`, and merges their findings into one table. The user strikes rows, then runs `/to-spec`, and the spec is the only place anything is acted on: this skill writes nothing.

## Steps

### 1. Pin the input

The input is whatever the user named: a session (a log under `~/.claude/projects/`), or a spec (the spec issue, its tickets' hand-backs and the review PR, plus the sessions that built it). Default to the current session. Resolve each piece to a path, issue number or PR number now, so a missing log fails here and not inside two subagents.

Done when every piece of the input is a concrete reference both subagents can open.

### 2. Run both halves in parallel

Start two subagents in one message, each with a fresh context window and the input from step 1:

- **Retro**: read `.claude/skills/retro/SKILL.md` and follow it through presenting candidates.
- **Standards**: read `.claude/skills/coding-standards/SKILL.md` and follow its _Harvest_ branch through the table.

Give each this brief as well: _Report findings only. Edit no file and file no issue: the user approves everything later, in one spec. Return one row per finding: the finding, its source (your retro category or filter rung), its landing (standards rule, check, doc, glossary entry, ADR, starter lesson, or drop), the proposed text or check, and how consequential it is. Mark a finding that would help every project, not just this one, as a starter lesson._

Done when both subagents have returned.

### 3. Merge into one table

Merge the two lists. Where both halves found the same thing (the retro's _Coding standards_ category overlaps the harvest), keep one row, list both sources, and keep the more specific landing and text. Order rows most consequential first and number them.

| # | Finding | Source | Landing | Proposed text or check |
|---|---------|--------|---------|------------------------|

Done when every row from both subagents is in the table, merged or as its own row.

### 4. Hand over to `/to-spec`

Below the table, write:

> Strike any rows you don't want (by number), then run `/to-spec`. When writing the spec: leave out struck rows and rows landing as _drop_; put "Source: `/retro-for-spec`" under Further Notes; make the starter lessons one ticket that files each as a `lesson` issue on the starter repo (`starter_repo` in `.claude/starter.json`, `gh issue create -R <starter_repo> --label lesson`, with the rule, why, and origin in the body).

When the user strikes rows, mark each struck row _dropped_ in a reply, so `/to-spec` reads the final set from the conversation.
