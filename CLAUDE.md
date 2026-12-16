# claude-starter

The template every new project starts from, plus the user layer (`~/.claude`) and the lessons behind both. Terms: `GLOSSARY.md`. Decisions: `docs/adr/`. Why each rule exists: `LESSONS.md`.

This repo is a Self-hosted Starter: a project built from itself (layers core and code, process full), so the managed block below, `.claude/`, `.agents/skills/`, `docs/agents/` and the managed `scripts/` are installed from its own `template/` by `bin/starter update` and committed.

## Run

- **Start**: n/a (no app; `bin/starter new <scratch dir> --project demo --prefix DM --code` builds a project from `template/`)
- **Smoke test**: n/a (that scratch project's `scripts/setup` and `scripts/check` pass)

<!-- starter:begin -->
## Agent docs

- **Issues, hand-backs and Branch rules**: `docs/agents/issue-tracker.md`. Read it before you file, read or close an issue, and before your first branch, commit or PR of a session.
- **Triage labels**: `docs/agents/triage-labels.md`.
- **Domain**: read `GLOSSARY.md` before naming a domain concept; `docs/agents/domain.md` says when to write to it and to `docs/adr/` (ADR format: `docs/agents/adrs.md`).
- **Managed files** change only upstream in claude-starter, then `starter update`, because `starter update` overwrites an edit made here. A file is managed when it exists as a plain file (not under `_seed/`) in `<source>/template/<layer>/` for a layer in `.claude/starter.json`. Text outside the `starter:begin`/`starter:end` markers is this project's own.

## Workflow

- **Every change**: issue → branch → PR → `scripts/check` green → merge when the user says. Read `docs/agents/git-workflow.md` before your first edit of a session; Branch rules are in `docs/agents/issue-tracker.md`.
- **`scripts/check` is the one definition of green**: the pre-commit hook and CI run it. Run it before every push and fix what it reports.
- **Fresh worktree: run `scripts/setup` first**; without it the check tests a stale build.
- **Coding rules**: read `CODING_STANDARDS.md`, when it exists, before writing code.
- **Running the app**: when the project section has no `## Run`, add it the first time you need to start the app: a **Start** line (the command that starts it, or "n/a") and a **Smoke test** line (one action a user takes, and what they should see, or "n/a").

## Specs (full process)

- **Building a spec**: spec → spec branch → tickets squashed in → three-axis review → PR → `/retro-for-spec`. The steps: `docs/agents/spec-workflow.md`.
- **Writing tickets, building one, reviewing, retros**: the rules are in `docs/agents/writing-tickets.md` (read it before slicing a spec or writing a triage Agent Brief), `docs/agents/building-a-ticket.md` (the implementer's) and `docs/agents/orchestrating.md` (the orchestrator's: planning, starting implementers, squashing, review and retro).
- **An implementer** follows `docs/agents/implementer-brief.md`, with its slots filled by the orchestrator.
<!-- starter:end -->

## Layout

```
user/                      user layer; user/install symlinks CLAUDE.md, each skill and each hook file into ~/.claude (hooks/ never as a folder: it holds the user's own hooks too); the user registers hooks/usage-gate in settings.json (user/README.md)
template/                  what projects are built from, one dir per layer: core, code, full, overlays/<stack> (how they stack: docs/agents/layer-contract.md)
bin/starter                builds and updates projects; `update --check` reports drift
scripts/check.d/80-99      this repo's own check steps (the ranges: docs/agents/layer-contract.md). Each step's header says what it checks
scripts/lib/               shared Python for the check steps and scripts (managed; from template/code/scripts/lib/)
.claude/hooks/actions_yaml.py  lives under hooks/ but serves the check steps that read workflows (22, 24, overlay 51 and 53) (managed; from template/code/.claude/hooks/)
.claude/checks/            this repo's settings for its check steps (16, 26, 85); doc-pointers.json leaves template/ out of its heading rule
tests/                     this repo's own tests (bin/starter, the end-to-end build, update-skills, the usage-gate hook and user/install, steps 83 and 85); tests/starter_build.py is the shared project build for tests; each layer's tests live under template/
docs/agents/layer-contract.md  owned; the other files in docs/agents/ are managed, installed from template/
```

## Working here

- **Editing `template/`, `bin/` or `scripts/`**: read `docs/agents/layer-contract.md` first: what each layer dir holds and how it reaches a project, the check-step rules, and `.claude/starter.json` with its optional keys.
- **Changing a managed file** (anything listed under `managed` in `.claude/starter.json`, the managed block above, or the `.gitignore`/`.gitattributes` blocks): edit it under `template/`, run `bin/starter update`, and commit both the `template/` change and the root copies. Never edit the root copy; step `83-self-hosted-in-sync` fails on a hand-edited root copy and on a `template/` change committed without the update. No hook runs `update` for you.
- Upstream skills are pristine under `template/core/.agents/skills/`; every local change is a patch in `template/core/.claude/skill-patches/` (ADR 0001). Never edit a vendored skill in place.
- **Placing a skill patch**: a hunk, context lines included, touches only lines no other patch of the same skill changes or uses as context. `grep -Hn -e '^+++' -e '^@@' $(grep -l 'skills/<skill>/' template/core/.claude/skill-patches/*.patch)` lists each file's ranges taken, context included; to change a region one of them holds, extend the patch that holds it.
- **Bumping the vendored skills**: `template/core/scripts/update-skills --root template/core --pristine [--ref REF]` fetches upstream into the pristine copy and records each skill's commit and `computedHash` (the `skills` CLI's hash of the pristine folder) in `skills-lock.json`, applying no patch. Then refit each patch that no longer applies to the pristine copy (its `# Why:` header says what to keep; redo the change against the new upstream file and regenerate the patch by diffing the pristine copy against the edit; delete a patch whose intent upstream now carries). Then `bin/starter update`, and commit the template and the root copies together. Never run it without `--pristine` against `template/core`: that applies the patches into the pristine copy.
- Every lesson added to a layer gets a `LESSONS.md` entry with its enforcement.
- **Porting a project's code** into a layer: before the spec's PR, file an issue on the project it came from, asking it to delete its copy at its next `starter update` and listing the bugs the port's review fixed.
- Overlays install packages, so `tests/test_e2e.py` leaves them out: after changing an overlay, build a project with it (`bin/starter new <scratch dir> ... --overlay <name>`) and run its `scripts/setup` and `scripts/check`.
