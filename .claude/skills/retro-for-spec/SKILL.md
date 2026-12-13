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

Give each this brief as well: _Report findings only. Edit no file and file no issue: the user approves everything later, in one spec. Return one row per finding: the finding, its source (your retro category or filter rung), its landing (standards rule, check, doc, glossary entry, ADR, starter lesson, or drop), the proposed text or check, and how consequential it is. Mark a finding that would help every project, not just this one, as a starter lesson._

Done when both subagents have returned.

### 3. Merge into one table

Merge the two lists. Where both halves found the same thing (the retro's _Coding standards_ category overlaps the harvest), keep one row, list both sources, and keep the more specific landing and text. Order rows most consequential first and number them.

| # | Finding | Source | Landing | Proposed text or check |
|---|---------|--------|---------|------------------------|

Done when every row from both subagents is in the table, merged or as its own row.

### 4. Hand over to `/to-spec`

Below the table, write:

> Strike any rows you don't want (by number), then run `/to-spec`. When writing the spec: leave out struck rows and rows landing as _drop_; put "Source: `/retro-for-spec`" under Further Notes; make the starter lessons one ticket that files each as a `lesson` issue on the starter repo (`starter_repo` in `.claude/starter.json`, `gh issue create -R <starter_repo> --label lesson`, with the rule, why, and origin in the body), after searching its open issues for each (`gh issue list -R <starter_repo> --state open --search '<key words>'`) and commenting on a match with the new occurrence instead of filing.

When the user strikes rows, mark each struck row _dropped_ in a reply, so `/to-spec` reads the final set from the conversation.
