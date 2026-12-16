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

- **Building a spec**: spec → spec branch → tickets squashed in → three-axis review → PR → `/retro-for-spec`. The steps: `docs/agents/spec-workflow.md`. These override `implement-spec`, `implement`, `to-tickets`, `code-review` and `retro` wherever they disagree.
- **Writing tickets, building one, reviewing, retros**: the rules are in `docs/agents/implementing.md`. Read it before slicing a spec, starting an implementer, or writing a triage Agent Brief.
- **An implementer** follows `docs/agents/implementer-brief.md`, with its slots filled by the orchestrator.
<!-- starter:end -->

## Layout

```
user/                      user layer; installed by symlink into ~/.claude (see user/README.md)
  CLAUDE.md                  -> ~/.claude/CLAUDE.md
  skills/new-project/        -> ~/.claude/skills/new-project
  hooks/usage-gate           -> ~/.claude/hooks/usage-gate (each file linked, never the folder); the usage gate as a PreToolUse hook on the subagent tool (thresholds in its docstring); the user registers it in settings.json (user/README.md)
template/                  what projects are built from, one dir per layer
  core/                      every project
  code/                      code projects (light process)
  full/                      full process, on top of code (scripts/squash-ticket, scripts/spec-log, scripts/ci-run)
  overlays/python/           stack overlays, on top of code
  overlays/typescript/
bin/starter                the one tool that builds and updates projects (new | update | upgrade); update --check reports drift
scripts/removed-tests      the test titles a branch removed, for hand-backs and review (managed; scanners in scripts/lib/)
scripts/check              the managed green check; this repo's own steps are scripts/check.d/80-99:
  80-starter-tests           tests/ (bin/starter, the end-to-end build, update-skills, the user layer, this repo's own steps)
  81-layer-tests             every layer's tests under template/
  82-json-parses             every JSON file under template/ and user/
  83-self-hosted-in-sync     bin/starter update --check: root copies match template/
  84-shellcheck-sources      shellcheck on template/ and user/ (15-shellcheck covers the root copies)
  85-script-idioms           Python under template/ and bin/: managed steps read and number lines through check_step, git paths with -z, test modules build repos through the shared bases, workflow.config( only in hooks, patch text only through added_lines, every gh call with a timeout
scripts/lib/               shared Python for the check steps and scripts: check_step.py, ts_scan.py, pytest_scan.py (managed; from template/code/scripts/lib/)
.claude/hooks/actions_yaml.py  workflows read by line for the steps that read them (22-workflow-permissions, 24-action-refs, overlay 51 and 53): each step's or job's own pinned `uses:`, the lines outside block scalars (managed; from template/code/.claude/hooks/)
.claude/checks/            this repo's own check settings (doc-pointers.json: its prefixes, and `template/` left out of its heading rule; python-style.json: the folders 16-python-style lints; script-idioms.json: 85's allow list)
tests/                     tests for bin/starter, the end-to-end build, update-skills, the user layer (the usage-gate hook and user/install) and this repo's own check steps (83-self-hosted-in-sync in a docs-only run, 85)
docs/agents/layer-contract.md  the rules bin/starter implements: layer dirs, check steps, .claude/starter.json (owned; the other files in docs/agents/ are installed from template/, managed)
LESSONS.md                 every lesson: rule, why, origin, where enforced
CODING_STANDARDS.md        this repo's judgement calls the Standards reviewer enforces (owned; built from the coding-standards skill's skeleton)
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
