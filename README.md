# claude-starter

Where new projects start, and where lessons from working with Claude across projects collect.

- **Start a project**: `/new-project` in Claude Code (after `user/install`), or `bin/starter new <dir> --project <name> --prefix <PX> [--code] [--overlay python|typescript] [--process full] [--tracker local|github]`.
- **Pull starter changes into a project**: `bin/starter update --root <project>`; add a layer with `bin/starter upgrade --process full | --overlay <name> | --tracker github`.
- **Layers**: core (every project), code (light process), full (spec-driven), overlays (python, typescript). Contract: `CLAUDE.md`.
- **Why things are the way they are**: `LESSONS.md`, `docs/adr/`. Terms: `GLOSSARY.md`.
- **Green**: `scripts/check`.
