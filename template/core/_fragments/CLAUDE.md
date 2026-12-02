## Agent docs

- **Issues, hand-backs and Branch rules**: `docs/agents/issue-tracker.md`. Read it before you file, read or close an issue, and before your first branch, commit or PR of a session.
- **Triage labels**: `docs/agents/triage-labels.md`.
- **Domain**: read `GLOSSARY.md` before naming a domain concept; `docs/agents/domain.md` says when to write to it and to `docs/adr/` (ADR format: `docs/agents/adrs.md`).
- **Managed files** change only upstream in claude-starter, then `starter update`, because `starter update` overwrites an edit made here. A file is managed when it exists as a plain file (not under `_seed/`) in `<source>/template/<layer>/` for a layer in `.claude/starter.json`. Text outside the `starter:begin`/`starter:end` markers is this project's own.
