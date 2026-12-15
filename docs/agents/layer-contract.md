# Layer contract

This repo's own doc, never installed into a project; `CLAUDE.md` › Working here points here.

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
  - **Enforced:** in this repo, `85-script-idioms` (tests: `tests/test_script_idioms.py`) fails a managed step that reads text, loads JSON, lists files, squeezes whitespace or splits lines (`.splitlines()`, `.split("\n")`) itself (**Shared helpers**); any Python under `template/` or `bin/` that reads git paths without `-z`, or reads patch text (`git diff`, `log -p`, `show <commit>`) outside `check_step.added_lines`; a test module (`test_*.py`) that runs `git init` instead of using `CheckDCase` or `GitSandbox`; and a `workflow.config(`, or a `config` imported from `workflow`, outside `.claude/hooks/` (`workflow.read_config` raises instead of returning `{}`); and a `gh` call (the calls its docstring's timeout rule lists) whose text has no `timeout` or has `timeout=None` (`workflow.gh_timeout()` gives the bound; Outside services in `CODING_STANDARDS.md`). Each step's tests enforce **Exit codes** through `CheckDCase.assertBroken`: exit 2, the file named, no traceback.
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
