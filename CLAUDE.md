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
template/                  what projects are built from, one dir per layer
  core/                      every project
  code/                      code projects (light process)
  full/                      full process, on top of code (scripts/squash-ticket, scripts/spec-log, scripts/ci-run)
  overlays/python/           stack overlays, on top of code
  overlays/typescript/
bin/starter                the one tool that builds and updates projects (new | update | upgrade); update --check reports drift
scripts/removed-tests      the test titles a branch removed, for hand-backs and review (managed; scanners in scripts/lib/)
scripts/check              the managed green check; this repo's own steps are scripts/check.d/80-99:
  80-starter-tests           tests/ (bin/starter, the end-to-end build, this repo's own steps)
  81-layer-tests             every layer's tests under template/
  82-json-parses             every JSON file under template/ and user/
  83-self-hosted-in-sync     bin/starter update --check: root copies match template/
  84-shellcheck-sources      shellcheck on template/ and user/ (15-shellcheck covers the root copies)
  85-script-idioms           Python under template/ and bin/: managed steps read and number lines through check_step, git paths with -z, test modules build repos through the shared bases, workflow.config( only in hooks, patch text only through added_lines
scripts/lib/               shared Python for the check steps and scripts: check_step.py, ts_scan.py, pytest_scan.py (managed; from template/code/scripts/lib/)
.claude/hooks/actions_yaml.py  workflows read by line for the steps that read them (22-workflow-permissions, 24-action-refs, overlay 51 and 53): each step's or job's own pinned `uses:`, the lines outside block scalars (managed; from template/code/.claude/hooks/)
.claude/checks/            this repo's own check settings (doc-pointers.json: its prefixes, and `template/` left out of its heading rule; python-style.json: the folders 16-python-style lints; script-idioms.json: 85's allow list)
tests/                     tests for bin/starter, the end-to-end build and this repo's own check steps (85)
LESSONS.md                 every lesson: rule, why, origin, where enforced
CODING_STANDARDS.md        this repo's judgement calls the Standards reviewer enforces (owned; built from the coding-standards skill's skeleton)
```

## Layer contract

Every layer dir under `template/` follows the same rules; `bin/starter` is the only code that knows them.

- **Plain files** are *managed*: copied verbatim into the project, overwritten by `starter update`. A project never edits a managed file; changes go upstream to this repo (ADR 0002).
- **`_seed/`**: *owned* files, copied only by `starter new` (and by `upgrade` when absent), never touched again. Examples: `GLOSSARY.md` stub, the project section of `CLAUDE.md`.
- **`_fragments/`**: pieces composed across layers, in layer order core → code → full → overlays:
  - `CLAUDE.md`: concatenated into the managed block of the project's `CLAUDE.md`, between `<!-- starter:begin -->` and `<!-- starter:end -->`. Text outside the markers is owned by the project.
  - `CLAUDE.project.md` (code layer today): the project-section piece, appended to the seeded `CLAUDE.md` just above `<!-- starter:begin -->`, only by `starter new` and only for the layers chosen there (so `## Run` reaches code projects, never core-only ones). Owned once written: `update` never writes it, and `upgrade` never appends it, even when it adds the layer, since the project's `CLAUDE.md` already exists.
  - `settings.json`: deep-merged into `.claude/settings.json` (objects merge, lists concatenate without duplicates).
  - `gitignore`: concatenated into `.gitignore`'s managed block (`# starter:begin` / `# starter:end`).
  - `gitattributes`: concatenated into `.gitattributes`' managed block (same markers), so a project keeps its own lines (e.g. `export-ignore`) below it.
- **`_tracker/local/`, `_tracker/github/`** (core only): files for the chosen issue tracker; treated as plain files of the layer.
- **`scripts/check.d/NN-name`**: executable steps. `scripts/check` (code layer) runs them all in name order and fails if any fails. Ranges: `00–29` code layer, `30–49` full, `50–79` overlays, `80–99` project-owned (put in `_seed/` or added by the project). Steps in `scripts/check.d/ci/` (same names and ranges) are CI-only: run after the rest, only when `CI` is set (CI, and `--local-green`, which sets `CI=1`); otherwise each is named as skipped.
  - **Exit codes:** a step exits 0 to pass, 1 on findings, or 2 when it can't run (bad settings, a file it can't read or decode, git failing), naming the file. It never ends in a traceback.
  - **Shared helpers:** a Python step gets git file lists, settings and their validation, allow matching, whitespace squeezing, file reading, line numbering (`numbered_lines`) and Python-file discovery from `scripts/lib/check_step.py`. Its tests use `CheckDCase` (`scripts/tests/check_d_case.py`). A missing helper is added there and made public, never written inside the step.
  - **Git paths with `-z`:** a Python script reads paths from git with `-z` (`check_step.git_paths` and `tracked` add it), never by parsing quoted output or splitting on whitespace, so a path with a space, a quote or a non-ASCII byte arrives whole.
  - **Enforced:** in this repo, `85-script-idioms` (tests: `tests/test_script_idioms.py`) fails a managed step that reads text, loads JSON, lists files, squeezes whitespace or splits lines (`.splitlines()`) itself (**Shared helpers**); any Python under `template/` or `bin/` that reads git paths without `-z`, or reads patch text (`git diff`, `log -p`, `show <commit>`) outside `check_step.added_lines`; a test module (`test_*.py`) that runs `git init` instead of using `CheckDCase` or `GitSandbox`; and a `workflow.config(`, or a `config` imported from `workflow`, outside `.claude/hooks/` (`workflow.read_config` raises instead of returning `{}`). Each step's tests enforce **Exit codes** through `CheckDCase.assertBroken`: exit 2, the file named, no traceback.
- **`scripts/lib/`** (code layer): shared Python for check steps and scripts (`check_step.py`, whose module docstring lists its helpers; `ts_scan.py` and `pytest_scan.py`: each kind's `TEST_FILE` and `titles()`, for test-file scans such as `scripts/removed-tests`; `ts_scan.titles_at()` and `code_only()` also serve `25-glossary-avoid`'s warn-only mode), imported and never run. It sits outside `check.d` because `scripts/check` runs, and fails on, every file there. A step or script imports it by a path from its own file (`../lib` from `check.d`, `lib` from `scripts/`, with `sys.dont_write_bytecode = True`), so the import works under `template/code/scripts/` and in a project's `scripts/`.
- **`.claude/checks/<step>.json`**: a managed step's owned settings, one JSON object per step, seeded by the layer's `_seed/` and read through `check_step.read_settings`. A key left out, or no file (`update` never seeds), takes the step's built-in default; a broken file exits 2 naming it. A seed sets only keys that differ from the default, so a changed default reaches every project whose settings file doesn't set that key (ADR 0006).
- **`scripts/setup.d/NN-name`**: executable steps that install dependencies; `scripts/setup` (code layer) runs them in order. CI runs `scripts/setup` then `scripts/check`, and so must every fresh worktree (a worktree without setup silently tests the main checkout's stale build).
- **Skills**: `template/core/.agents/skills/` is the pristine upstream copy and is not copied as plain files; `bin/starter` copies it and then runs the project's `scripts/update-skills --from <pristine dir>`, which applies `.claude/skill-patches/*.patch` (managed) then `.claude/skill-patches.local/*.patch` (owned). `.claude/skills/<name>` are relative symlinks into `.agents/skills/<name>`.
- **Branch rules** live once, in `docs/agents/issue-tracker.md` under the heading `## Branch rules`; skills and other docs point there, never restate them.
- Executables keep their mode bit; scripts are Python 3.10 stdlib or POSIX sh, no other runtime dependencies.

A project records what it was built from in `.claude/starter.json`:

```json
{"source": "~/code/claude-starter", "version": "<git sha>", "layers": ["core","code"], "process": "light", "overlays": ["python"], "tracker": "github", "project": "<name>", "prefix": "<TICKET-PREFIX, e.g. PC>"}
```

A `"source"` of `"."` means the root being updated, working tree and uncommitted changes included (the Self-hosted Starter); it is stored as `.` with no `version`, so an unchanged tree never changes the manifest. Any other source is stored as an absolute path with a `version`.

Four optional keys, set by hand, for a project whose own setup cannot fit a managed file; `bin/starter` keeps them on every update:

- `"ci": "own"`: the project keeps its own CI workflow and `.github/workflows/check.yml` is not installed (an existing copy is removed). The project's workflow must have a job named `check` that passes only when the rest do, because `.github/ruleset.json` requires that status. It must also make `uvx` available (`astral-sh/setup-uv`), because `16-python-style` runs ruff only through `uvx`. Which workflow `squash-ticket` waits on, and what it needs: `"ci_workflow"`.
- `"ci_workflow": "build.yml"`: the file name of the CI workflow `scripts/squash-ticket` waits on, and `scripts/ci-run` dispatches, for a green run on a ticket's tip. Default `ci.yml` when `"ci"` is `"own"`, else `check.yml`; `scripts/squash-ticket --ci-workflow` prints the resolved name (the rule lives in `workflow.ci_workflow()`). What the workflow needs (a trigger `gh workflow run` can start): step 3 of `scripts/squash-ticket`'s docstring.
- `"ci_os": ["ubuntu-latest", "windows-latest"]`: the runners `check.yml` runs setup and check on, one matrix entry each (default `["ubuntu-latest"]`); the required `check` job passes only when every one passed. Add an OS the product ships to.
- `"skip_checks": ["25-glossary-avoid"]`: `scripts/check` skips these managed `check.d` steps by exact name and prints that it did. A project-owned step is deleted instead of skipped.

Adopting an existing repo: there is no `adopt` command. Add the `CLAUDE.md` markers, write `.claude/starter.json` by hand (`"managed": []`), then run `bin/starter upgrade`; it seeds only files that are absent, but overwrites every managed file, so first move what the project changed in a managed file into a file of its own.

## Working here

- **Changing a managed file** (anything listed under `managed` in `.claude/starter.json`, the managed block above, or the `.gitignore`/`.gitattributes` blocks): edit it under `template/`, run `bin/starter update`, and commit both the `template/` change and the root copies. Never edit the root copy; step `83-self-hosted-in-sync` fails on a hand-edited root copy and on a `template/` change committed without the update. No hook runs `update` for you.
- Upstream skills are pristine under `template/core/.agents/skills/`; every local change is a patch in `template/core/.claude/skill-patches/` (ADR 0001). Never edit a vendored skill in place.
- **Bumping the vendored skills**: `template/core/scripts/update-skills --root template/core --pristine [--ref REF]` fetches upstream into the pristine copy and records each skill's commit and `computedHash` (the `skills` CLI's hash of the pristine folder) in `skills-lock.json`, applying no patch. Then refit each patch that no longer applies to the pristine copy (its `# Why:` header says what to keep; redo the change against the new upstream file and regenerate the patch by diffing the pristine copy against the edit; delete a patch whose intent upstream now carries). Then `bin/starter update`, and commit the template and the root copies together. Never run it without `--pristine` against `template/core`: that applies the patches into the pristine copy.
- Every lesson added to a layer gets a `LESSONS.md` entry with its enforcement.
- **Porting a project's code** into a layer: before the spec's PR, file an issue on the project it came from, asking it to delete its copy at its next `starter update` and listing the bugs the port's review fixed.
- Overlays install packages, so `tests/test_e2e.py` leaves them out: after changing an overlay, build a project with it (`bin/starter new <scratch dir> ... --overlay <name>`) and run its `scripts/setup` and `scripts/check`.
