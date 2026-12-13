# claude-starter

The template every new project starts from, plus the user layer (`~/.claude`) and the lessons behind both. Terms: `GLOSSARY.md`. Decisions: `docs/adr/`. Why each rule exists: `LESSONS.md`.

## Layout

```
user/                      user layer; installed by symlink into ~/.claude (see user/README.md)
  CLAUDE.md                  -> ~/.claude/CLAUDE.md
  skills/new-project/        -> ~/.claude/skills/new-project
template/                  what projects are built from, one dir per layer
  core/                      every project
  code/                      code projects (light process)
  full/                      full process, on top of code
  overlays/python/           stack overlays, on top of code
  overlays/typescript/
bin/starter                the one tool that builds and updates projects (new | update | upgrade)
scripts/check              green for this repo: starter's own tests + every layer's tests
tests/                     tests for bin/starter and the end-to-end build
LESSONS.md                 every lesson: rule, why, origin, where enforced
```

## Layer contract

Every layer dir under `template/` follows the same rules; `bin/starter` is the only code that knows them.

- **Plain files** are *managed*: copied verbatim into the project, overwritten by `starter update`. A project never edits a managed file; changes go upstream to this repo (ADR 0002).
- **`_seed/`**: *owned* files, copied only by `starter new` (and by `upgrade` when absent), never touched again. Examples: `GLOSSARY.md` stub, the project section of `CLAUDE.md`.
- **`_fragments/`**: pieces composed across layers, in layer order core → code → full → overlays:
  - `CLAUDE.md`: concatenated into the managed block of the project's `CLAUDE.md`, between `<!-- starter:begin -->` and `<!-- starter:end -->`. Text outside the markers is owned by the project.
  - `settings.json`: deep-merged into `.claude/settings.json` (objects merge, lists concatenate without duplicates).
  - `gitignore`: concatenated into `.gitignore`'s managed block (`# starter:begin` / `# starter:end`).
  - `gitattributes`: concatenated into `.gitattributes`' managed block (same markers), so a project keeps its own lines (e.g. `export-ignore`) below it.
- **`_tracker/local/`, `_tracker/github/`** (core only): files for the chosen issue tracker; treated as plain files of the layer.
- **`scripts/check.d/NN-name`**: executable steps. `scripts/check` (code layer) runs them all in name order and fails if any fails. Ranges: `00–29` code layer, `30–49` full, `50–79` overlays, `80–99` project-owned (put in `_seed/` or added by the project). Steps in `scripts/check.d/ci/` (same names and ranges) are CI-only: run after the rest, only when `CI` is set (CI, and `--local-green`, which sets `CI=1`); otherwise each is named as skipped.
- **`scripts/setup.d/NN-name`**: executable steps that install dependencies; `scripts/setup` (code layer) runs them in order. CI runs `scripts/setup` then `scripts/check`, and so must every fresh worktree (a worktree without setup silently tests the main checkout's stale build).
- **Skills**: `template/core/.agents/skills/` is the pristine upstream copy and is not copied as plain files; `bin/starter` copies it and then runs the project's `scripts/update-skills --from <pristine dir>`, which applies `.claude/skill-patches/*.patch` (managed) then `.claude/skill-patches.local/*.patch` (owned). `.claude/skills/<name>` are relative symlinks into `.agents/skills/<name>`.
- **Branch rules** live once, in `docs/agents/issue-tracker.md` under the heading `## Branch rules`; skills and other docs point there, never restate them.
- Executables keep their mode bit; scripts are Python 3.10 stdlib or POSIX sh, no other runtime dependencies.

A project records what it was built from in `.claude/starter.json`:

```json
{"source": "~/code/claude-starter", "version": "<git sha>", "layers": ["core","code"], "process": "light", "overlays": ["python"], "tracker": "github", "project": "<name>", "prefix": "<TICKET-PREFIX, e.g. PC>"}
```

A `"source"` of `"."` means the root being updated, working tree and uncommitted changes included (the Self-hosted Starter); it is stored as `.` with no `version`, so an unchanged tree never changes the manifest. Any other source is stored as an absolute path with a `version`.

Three optional keys, set by hand, for a project whose own setup cannot fit a managed file; `bin/starter` keeps them on every update:

- `"ci": "own"`: the project keeps its own CI workflow and `.github/workflows/check.yml` is not installed (an existing copy is removed). The project's workflow must have a job named `check` that passes only when the rest do, because `.github/ruleset.json` requires that status.
- `"ci_os": ["ubuntu-latest", "windows-latest"]`: the runners `check.yml` runs setup and check on, one matrix entry each (default `["ubuntu-latest"]`); the required `check` job passes only when every one passed. Add an OS the product ships to.
- `"skip_checks": ["25-glossary-avoid"]`: `scripts/check` skips these managed `check.d` steps by exact name and prints that it did. A project-owned step is deleted instead of skipped.

Adopting an existing repo: there is no `adopt` command. Add the `CLAUDE.md` markers, write `.claude/starter.json` by hand (`"managed": []`), then run `bin/starter upgrade`; it seeds only files that are absent, but overwrites every managed file, so first move what the project changed in a managed file into a file of its own.

## Working here

- Run `scripts/check` before every push.
- Upstream skills are pristine under `template/core/.agents/skills/`; every local change is a patch in `template/core/.claude/skill-patches/` (ADR 0001). Never edit a vendored skill in place.
- Every lesson added to a layer gets a `LESSONS.md` entry with its enforcement.

- Overlays install packages, so `tests/test_e2e.py` leaves them out: after changing an overlay, build a project with it (`bin/starter new <scratch dir> ... --overlay <name>`) and run its `scripts/setup` and `scripts/check`.
