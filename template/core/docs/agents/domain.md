# Domain docs

How to use this project's domain vocabulary (`GLOSSARY.md`) and decisions (`docs/adr/`).

## Reading

- Read `GLOSSARY.md` before naming a domain concept anywhere: an issue title, a test name, an identifier, a doc. If `GLOSSARY-MAP.md` exists at the root, it points at one `GLOSSARY.md` per context; read each one the topic touches.
- Read the ADRs in `docs/adr/` that touch the area you are about to change (in a multi-context repo, also `<context>/docs/adr/`).
- Load both lazily, when the task reaches them. When either is absent, proceed silently: it gets created the first time a term or decision is settled.

## Writing

- **A term goes into `GLOSSARY.md` the moment it is introduced**, in the same change, through the `domain-modeling` skill. A term written down later is a term two agents have already named differently.
- Use the glossary's term, never a synonym under its _Avoid_ line. A concept with no entry is either language the project doesn't use (pick the existing term) or a gap (add the entry).
- **When one word keeps drifting into names** (a synonym for a defined state, a looser word for a defined thing), put that single word on the term's _Avoid_ line, not only the phrase it came in. `scripts/check.d/25-glossary-avoid` fails on every _Avoid_ word in code and Markdown, in any case and joined any way (`fooBar`, `foo-bar`, `FOO_BAR` for "foo bar"). It skips the files the project cannot edit (those in `.claude/starter.json`'s `managed` list, and `CLAUDE.md` between its `starter:begin`/`starter:end` markers); an avoided word there is fixed upstream in claude-starter.
- **A word you avoid but cannot rename** in someone else's API (a field, a header, a library identifier): name the exact text after the word, in backquotes: `_Avoid_: foo key (except `x-foo-key`, `FOO_KEY`)`. The check skips text equal to a listed literal, case-sensitively, and still fails on the word anywhere else.
- When a glossary term collides with a file's name (the term **plan** and `PLAN.md`), call the file by a distinct name ("the project plan"), so a sentence never leaves the reader guessing which one is meant.
- A decision that passes the ADR bar gets an ADR (`docs/agents/adrs.md`).
- Glossary and ADR changes ride on a branch like any change (**Branch rules** in `docs/agents/issue-tracker.md`).

## ADR conflicts

When your work contradicts an ADR, stop and say so to the user before going on:

> _Contradicts ADR 0007 (event-sourced orders), but worth reopening because…_

If they agree, write the new ADR in the same change.
