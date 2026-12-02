# Projects split files into starter-managed and project-owned

Every file a project gets from the starter is either *managed* (overwritten by `starter update`, never edited in the project) or *owned* (seeded once, never touched again); `.claude/starter.json` records the starter version and layers. Without this, a template is copied once and drifts: the hooks in poker-coach (438 lines) and issue_hud (252) were forks of one script with different fixes, and lessons learned in one repo never reached the others. The cost is a rule a project must follow: fix a managed file upstream in claude-starter, then `starter update`.

## Considered Options

- **Copy once** (degit/cookiecutter): simplest, and the source of today's drift.
- **Git subtree/submodule of the starter**: couples project history to starter history and cannot compose layers into one `CLAUDE.md` or `settings.json`.
