## Workflow

- **Every change**: issue → branch → PR → `scripts/check` green → merge when the user says. Read `docs/agents/git-workflow.md` before your first commit of a session; Branch rules are in `docs/agents/issue-tracker.md`.
- **`scripts/check` is the one definition of green**: the pre-commit hook and CI run it. Run it before every push and fix what it reports.
- **Fresh worktree: run `scripts/setup` first**; without it the check tests a stale build.
- **Coding rules**: read `CODING_STANDARDS.md`, when it exists, before writing code.
