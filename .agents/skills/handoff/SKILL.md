---
name: handoff
description: Compact the current conversation into a handoff document for another agent to pick up.
argument-hint: "What will the next session be used for?"
disable-model-invocation: true
---

Write a handoff document summarising the current conversation so a fresh agent can continue the work. Save to the temporary directory of the user's OS (`$TMPDIR`, else `/tmp`; `%TEMP%` on Windows) - not the current workspace.

Start the document with the date and time you wrote it, and tell the next agent that every claim was true then but may have moved on: check any state (branches, PRs, issues) before acting on it.

Include a "suggested skills" section in the document, naming which skills the next agent should call the Skill tool for.

Do not duplicate content already captured in other artifacts (specs, plans, ADRs, issues, commits, diffs). Reference them by path or URL instead.

Redact any sensitive information, such as API keys, passwords, or personally identifiable information.

If the user passed arguments, treat them as a description of what the next session will focus on and tailor the doc accordingly.

Last, once the document is written and redacted, post it to the first destination that applies, since the temporary directory is cleared and an issue comment is public to the repo:

1. **You are the spec's orchestrator** (not an implementer on a ticket or review-fix branch), and the project has `scripts/spec-log`: read the current Spec log with `scripts/spec-log <spec>`, then write a new full one holding both what **Spec log** in `docs/agents/spec-workflow.md` says it holds and the handoff's content.
2. **The branch builds an issue**, as **Branch rules** in `docs/agents/issue-tracker.md` names branches: comment the document on that issue as that doc says.
   - An implementer on a ticket branch posts here.
   - A review-fix implementer posts where **The review-fix variant** in `docs/agents/implementer-brief.md` puts its hand-back.
   - On the local tracker, the issue is its file under `.scratch/`; with no such file, go to 3.
3. **Otherwise** (`main`, `docs/<slug>`, a repo without these docs): keep the file only, and tell the user it is not durable.
