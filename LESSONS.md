# Lessons

Every rule the starter carries, why it exists, where it came from, and what enforces it; a Retired entry records when and why its rule went instead. A lesson whose **Enforced** line says _doc only_ is a sentence an agent can skip; turning it into a check is always welcome.

New lessons arrive as issues labelled `lesson` on this repo (filed by `/retro` in any starter project). To add one: land the rule in the right layer, then add an entry here in the same change.

Layers: **user** = `user/` (→ `~/.claude`), **core**, **code**, **full**, **python**, **typescript** = `template/…`.

## Git and merging

### Every change reaches main through a pull request, docs and chores included
- **Why:** Direct-to-main doc commits made main diverge from what CI had checked, and one stale memory still told an agent to do it after the rule changed.
- **Origin:** poker-coach & issue_hud `docs/agents/git-workflow.md`; contradicted by swantisserie a-3 memory `docs-changes-straight-to-main.md` (deleted 2026-12-02).
- **Enforced:** code `git_guardrails.py` (blocks commits on main); core `docs/agents/issue-tracker.md` → Branch rules.

### Research, glossary changes and ADRs ride on the branch of the spec or ticket that needs them
- **Why:** User decision 2026-12-02: keeps a spec's reasoning reviewable with the spec, and keeps main PR-only.
- **Origin:** claude-starter design session; swantisserie a-1 `37a6d13`, `04ecb6b` (branch rules in skills).
- **Enforced:** core Branch rules; skill patches for `triage`, `grill-with-docs`, `research` point there.

### Only `scripts/merge-pr` merges into main, only when the user says so, never via a subagent
- **Why:** "Merge with `--auto` and stop" left an agent asked to clean up writing its own wait loop.
- **Origin:** issue_hud spec #199 → `821ed87` (#216); poker-coach `docs/agents/git-workflow.md:109` (subagent rule). ADR 0003.
- **Enforced:** code `git_guardrails.py` blocks bare `gh pr merge` on main-targeted PRs; ruleset (squash only, strict `check`, no bypass) via `scripts/apply-ruleset`. Permission itself: doc only.

### A merge on main fast-forwards only, with `--ff-only` as the last ff flag
- **Why:** git obeys the last of `--ff-only`/`--no-ff`; `--ff-only --no-ff` made a merge commit on main.
- **Origin:** issue_hud `821ed87`.
- **Enforced:** code `git_guardrails.py`.

### Never force-push, never rebase a pushed branch, never `--no-verify`
- **Why:** Rewritten pushed history broke sibling worktrees; `--no-verify` skipped the one definition of green.
- **Origin:** poker-coach `git-guardrails.py`, `docs/agents/git-workflow.md`.
- **Enforced:** code `git_guardrails.py`.

### Required checks are strict: a PR must be up to date with main to merge
- **Why:** A non-strict check let PRs merge onto a moved main; main stayed red from spec #6 to spec #181 unnoticed.
- **Origin:** issue_hud `docs/agents/implementing.md:27`.
- **Enforced:** code `.github/ruleset.json`; `merge-pr` runs `gh pr update-branch`.

### Check main's CI before starting work; never stack work on a red tip
- **Origin:** poker-coach & issue_hud `implementing.md`.
- **Enforced:** code `docs/agents/git-workflow.md`; full `squash-ticket` refuses red CI. Starting on red: doc only.

### When GitHub Actions is unavailable, local `scripts/check` is green
- **Why:** Out of Actions minutes, PR checks never run and every CI wait hangs.
- **Origin:** horse-whisperer session 2026-11-27.
- **Enforced:** code `merge-pr --local-green` and full `squash-ticket --local-green` run `scripts/check` and post the `check` status.

### A local green runs what CI runs: `--local-green` sets `CI=1`
- **Why:** `--local-green` ran `scripts/check` with `CI` unset, so a project whose heavy suites run only in CI posted a green `check` on less than CI runs, and nothing said so.
- **Origin:** over-notes spec #14 whole-spec Correctness review (#8).
- **Enforced:** code `workflow.check_locally()` runs `scripts/setup` and `scripts/check` with `CI=1` and prints that the CI-only steps run. Tests: `test_merge_pr.py` and `test_squash_ticket.py` (`..._with_ci_set_...`).

### After a merge, catch up: fast-forward main, prune merged worktrees, keep dirty or unpushed ones
- **Origin:** issue_hud `internal/prune`, `scripts/prune-merged`; poker-coach `catch-up.py`.
- **Enforced:** code `catch_up.py` (SessionStart) and `merge-pr`.

### Ignored build output is regenerable; a project lists its own in `.claude/regenerable`
- **Why:** Only install caches counted, so an ignored `dist/` refused every squash and kept every merged worktree, and every implementer brief said "delete dist/, .angular/, test-results/ before reporting".
- **Origin:** over-notes specs #1, #14, #21 and bean-gpt spec #1 (#3).
- **Enforced:** code `workflow.CACHES` (adds `dist`, `.angular`, `test-results`, `playwright-report`, `build`, `coverage`) and the owned `.claude/regenerable` (seeded with comments only), read by `workflow.changes()` for `squash-ticket`'s clean check and the catch-up's pruning. Only an ignored path can be regenerable, so a listed name never hides a file git would commit. Tests: `test_squash_ticket.py` `BuildOutput`, `test_catch_up.py`.

### An ignored folder with no files is no change; the doubled worktree path is blocked
- **Why:** in bean-gpt spec #31 squash-ticket refused a ticket because of a stray empty `.claude/worktrees/` in its worktree, which loses nothing when removed. git prints the same `!! .claude/worktrees/` line for an empty folder and a full one, so only the folder on disk can tell them apart; listing `worktrees` as regenerable would drop real work. The stray folder comes from a Write or Edit into a worktree's own `.claude/worktrees/`.
- **Origin:** retro of bean-gpt spec #31, Clutchison/bean-gpt#40 story 59 → #74.
- **Enforced:** code `workflow.changes()` drops an ignored folder holding no files at any depth (`workflow.is_empty_tree()`; a symlink is content), for `squash-ticket`'s clean check and the catch-up's pruning; `git_guardrails.py` blocks a Write or Edit whose `file_path` holds `.claude/worktrees/` twice (`/` or `\`), registered for `Write|Edit` in the code layer's settings fragment. Tests: `test_squash_ticket.py` `BuildOutput`, `test_catch_up.py` `Prune`, `test_git_guardrails.py` `DoubledWorktreePath`, `tests/test_e2e.py` `test_full_process_project_passes_its_own_check`.

### `squash-ticket` waits on the project's own CI workflow, named once in `starter.json`
- **Why:** `squash-ticket` and the implementer brief named only `check.yml`, so a project on its own CI (`"ci": "own"`, workflow `ci.yml`) couldn't squash on CI: all 9 squashes of swantisserie spec #999 fell back to `--local-green`, which ran the check twice (about 90 minutes).
- **Origin:** retro of Clutchison/swantisserie#999 → spec #104, #105.
- **Enforced:** code `workflow.ci_workflow()` (the `ci_workflow` key of `.claude/starter.json`, else `ci.yml` when `"ci"` is `"own"`, else `check.yml`, and whether the project chose it; a value that isn't a non-empty string refuses); full `squash-ticket` waits on it (refusing a `starter.json` it can't read, and resolving the workflow only when it waits on CI, never under `--local-green`), names the `ci_workflow` key as the fix when a project on its own CI has no run or gh fails on the name, and prints it with `--ci-workflow`, which `implementer-brief.md` step 10 points at instead of naming a workflow. Tests: `test_squash_ticket.py` `CiWorkflow`.

### A refusal over ignored files names `.claude/regenerable` as the fix
- **Why:** `squash-ticket` refused over ignored build output without saying that listing it in `.claude/regenerable` fixes it once for the project, so the orchestrator cleaned it per worktree.
- **Origin:** retro of Clutchison/swantisserie#999 → spec #104, #105.
- **Enforced:** full `squash-ticket`'s clean check names `.claude/regenerable` and its format (one directory name per line, gitignored too) when an ignored path is among the changes, and only then, with where to commit it: on the spec branch or main, merged into the ticket branch, since each worktree reads its own copy. Tests: `test_squash_ticket.py` `BuildOutput` (`test_a_refusal_over_ignored_output_names_regenerable_and_its_format`, `test_a_refusal_over_only_untracked_or_modified_files_does_not`, `test_the_hinted_fix_lets_this_worktree_squash`).

## Green

### `scripts/check` is the one definition of green; pre-commit and CI both run it
- **Origin:** poker-coach & issue_hud `CLAUDE.md`, `.githooks/pre-commit`.
- **Enforced:** code `.githooks/pre-commit`, `.github/workflows/check.yml`.

### The pre-commit hook skips a tree `scripts/check` just passed on
- **Why:** In spec #104 the hook re-ran the full check on trees that had just passed it, minutes per commit on the critical path. A pass now writes a **Green stamp**: the tracked tree as it stands in the working tree, through `git add -u` into a copy of the index, per worktree. The hook skips only a commit of exactly that tree, read from the index git hands it, so an edit, a newly staged file, or a partly staged or `--only` commit still runs the check. No stamp is written while any untracked, not-ignored file exists, because steps read the disk (test discovery and imports, `git grep --untracked`, overlay tools), so a pass can depend on a file the commit leaves out. Nor when an index entry is assume-unchanged or skip-worktree (`git add -u` can't see its edits), when the index holds a submodule (an edit inside it leaves the tree id unchanged), when the tree changed during the run, or when a later run in the same worktree has started (its token in `starter-check-run`). A failed run removes the stamp at its start and its end, or voids it (empties it) when it can't be removed. Writing the token or the stamp is best-effort and never changes the check's result. A docs-only run writes no stamp, since it ran only the steps that read docs. Known limits: the tree and untracked-file tests run only at a run's start and end, so a file made and removed mid-run, or a tracked edit made and reverted, isn't seen; ignored files aren't stamped. The design and the options rejected: ADR 0007.
- **Origin:** retro of spec #104 → spec #116, #120.
- **Enforced:** code `scripts/check` writes `$(git rev-parse --git-path starter-check-green)` on a pass and removes it at the start of every run and the end of a failed one; `.githooks/pre-commit` compares `git write-tree` to it. Tests: `test_check.py` `GreenStamp`.

### A docs-only change runs only the steps that read docs, and a ticket-branch commit only the fast steps; the squash and CI run every step
- **Why:** In bean-gpt, triage added a single `.md` file and the full `scripts/check` took about 5 minutes locally, twice (baseline and after the edit), while the steps that can see a Markdown change took about 9 s together; `58-vitest` alone took 164 s, and no `.md` change can change its result. Skipping the local check outright was the wrong fix: prettier and `26-doc-pointers` read the new file, so their failures would only move past the push. A doc is a fixed list, not "anything that isn't code": Markdown under `.claude/`, `.agents/` or `scripts/`, and `docs/agents/triage-labels.md`, are read by steps as more than prose. Any state the runner can't decide falls to the full run, and CI always runs in full. The ticket-branch run is a second mode of the same mechanism: on spec #172 about 1½ h of fix rounds went to full checks that `squash-ticket` repeated on the squashed result, so a commit on a spec's ticket branch runs only the steps that declare `# runs: ticket-branch` (every managed step but CI-only ones, overlays included) or `# reads: docs`, its test steps only the modules picked from its changed paths (a step that reads docs runs whole, so it never checks less than the docs-only run), while the squash's full check and CI stay the gate (ADR 0009).
- **Origin:** triage of Clutchison/bean-gpt#111, PR Clutchison/bean-gpt#133 → claude-starter#150, spec #151. Ticket-branch run: spec #199, #203.
- **Enforced:** code `scripts/check`'s `docs_only` and the `# reads: docs` header line (declared by `25-glossary-avoid`, `26-doc-pointers`, overlay `52-prettier-check`, and here `83-self-hosted-in-sync`). Tests: `test_check.py` `DocsOnly`; this repo's `tests/test_self_hosted_steps.py`. Ticket-branch run: code `scripts/check --ticket-branch`, the `# runs: ticket-branch` header line, `.githooks/pre-commit`'s `starterSpec` test and `scripts/lib/parallel_tests.py`'s picking. Tests: `test_check.py` `TicketBranch`, `test_parallel_tests.py` `TicketBranchPicks`, `test_squash_ticket.py` `test_the_squash_runs_the_full_check_on_a_branch_without_the_key`.

### Heavy suites are CI-only steps in `scripts/check.d/ci/`, so pre-commit stays fast
- **Why:** over-notes put a Playwright e2e test and real RapidOCR tests (~830 MB peak) in `scripts/check`, so every commit on a shared WSL2 VM with earlyoom ran OCR plus Chromium.
- **Origin:** over-notes spec #1 (#7).
- **Enforced:** code `scripts/check` runs `scripts/check.d/ci/*` after the other steps only when `CI` is set, and names each one it skips; CI sets `CI`, and so does `--local-green`. Documented in `git-workflow.md` › Green. Tests: `test_check.py` `CiOnly`.

### The test steps run their modules in parallel through one shared runner, at most 4 at a time
- **Why:** In spec #172 one `scripts/check` here took about 11½ minutes and ran about 35 times; `12-script-tests` alone took 214 s in a freshly built full-process project, running its modules one after another. One runner, shared by every test step, keeps the speed-up and its fixes in one place, and it must be exactly as strict as the serial step it replaces: the same modules, and a step that fails whenever any module fails or can't run. A function that starts processes must end them on every path, and output from parallel processes must never interleave; the runner's docstring says how it does both. The cap of 4 is the machine rule for test workers (user `CLAUDE.md` › This machine), a constant with no setting, so a parallel step never starves the agents sharing the machine.
- **Origin:** spec #199, ticket #200.
- **Enforced:** code `scripts/lib/parallel_tests.py` (`WORKERS`), called by `check.d/10-hook-tests` and `12-script-tests`, and here by `81-layer-tests`. Tests: `test_parallel_tests.py`.

### `scripts/check` prints each step's duration after it runs
- **Why:** Spec #199's speed-ups were found by timing steps by hand; with a duration line after each step, the next slow step shows in any check's output. Only a line is added: the `==>` and skip lines stay byte-for-byte, so anything reading the output reads what it read before, and a skipped step prints no duration. The check doesn't read a step's output, so a step whose output lacks a final newline gets its duration on its last line.
- **Origin:** spec #199, ticket #200.
- **Enforced:** code `scripts/check`'s `run_step` (`<-- NN-name: <n>s`). Tests: `test_check.py` `Durations`, and `DocsOnly` `test_a_docs_only_run_prints_a_duration_only_for_the_steps_it_ran`.

### A standard that can be a check becomes a check
- **Why:** "A check can fail; a sentence can't."
- **Origin:** poker-coach `coding-standards` skill; `glossary-avoid.txt`.
- **Enforced:** code `check.d/25-glossary-avoid`; `coding-standards` skill's filter, rung 1.

### Python style is a check: blank lines, whitespace and lines over 100 columns fail `scripts/check`
- **Why:** The check steps and their tests are Python, but nothing linted `scripts/` Python in a project without the Python overlay, so line-length and blank-line nits cost bean-gpt#53 a review round. ruff is a tool, not a dependency: `scripts/` stays stdlib-only.
- **How:** ruff pinned to one version, run only through `uvx` (never from `PATH`, so every machine runs the same one), `--isolated` from any project ruff config, with `--preview` (without it ruff skips E3) and `--select E3,E501,W --line-length 100`, over the files `check_step.python_files` finds under the owned `.claude/checks/python-style.json`'s `paths` (default `scripts`), `.agents/` left out, each entry matching a tracked file. Findings exit 1; a step that can't run (no `uvx`, ruff unfetchable) exits 2, so it never looks like a finding. Every code project's CI installs `uv`; a `"ci": "own"` workflow must too.
- **Origin:** retro of bean-gpt spec #59 (bean-gpt#63, filed by bean-gpt#68); claude-starter#84 (spec #88).
- **Enforced:** code `check.d/16-python-style`, tested in `scripts/tests/test_python_style.py` (a fake `uvx`, and the real pinned ruff when `uvx` is installed); `check.yml` installs `astral-sh/setup-uv` with no `if:`, asserted in `tests/test_e2e.py`.

### Style slips are reported per edit, in seconds, by the style check step itself
- **Why:** In spec #172 a blank line or an over-long line showed up only at the end of a 12-minute `scripts/check`, costing 4–5 full reruns (about 40–75 minutes). A hook that runs the step on the one edited file reports the slip before the check starts. It runs the step itself, with the file's path as its argument, so the rules, the pinned ruff and the files it covers stay in one place. It never blocks (a PostToolUse hook can't undo the write; the check stays the gate), stays silent on files the step doesn't cover, and says when the step couldn't run, for Claude and for the user.
- **Origin:** spec #199 (claude-starter#201).
- **Enforced:** code `.claude/hooks/python_style.py`, registered on `PostToolUse` for `Write|Edit` by the settings fragment, tested in `.claude/hooks/tests/test_python_style_hook.py` (a fake `uvx`, and the real pinned ruff when `uvx` is installed); `16-python-style`'s path arguments tested in `scripts/tests/test_python_style.py`; the registration asserted in `tests/test_e2e.py`.

### A managed folder holding Python goes in the python overlay's seeded ruff exclude
- **Why:** A fresh python-overlay build failed `50-ruff`: `ruff format --check` wanted to reformat the managed `scripts/lib` files, which joined the code layer after the seeded `pyproject.toml`'s `extend-exclude` was written (#99). Upstream lints managed Python with `16-python-style` only, never `ruff format`, so a project's own ruff must never see a file it may not edit. The list stays exact, so the project's own Python is still linted; `.agents` stays on it unjustified, as vendored skills may gain Python on any bump.
- **Origin:** spec #88's whole-spec correctness review; claude-starter#99.
- **Enforced:** `tests/test_starter.py` `test_python_seed_excludes_every_managed_python_folder_and_nothing_more`.

### An avoided glossary term fails in any case and separator form: "Player card" also catches `PlayerCard`, `playerCard`, `player-card`, `player_card`
- **Why:** The check matched whole words only, so identifiers, CSS classes and selectors built from an avoided term passed; only a reviewer caught `PlayerCard.tsx`, and every later brief carried a manual warning.
- **Origin:** over-notes spec #1 (#2's `PlayerCard`, `.player-card`); claude-starter #5.
- **Enforced:** code `check.d/25-glossary-avoid` (words joined by space, `-`, `_` or nothing, at word or identifier boundaries); `scripts/tests/test_glossary_avoid.py`.

### Avoided glossary terms are checked in Markdown too; only the glossary, research notes, vendored skills and **Starter**-managed files are exempt
- **Why:** Names are introduced in ADRs, the README, `CODING_STANDARDS.md` and agent docs, then copied into code; skipping `*.md` and `docs/` let those slips through to a review round trip. Managed files are exempt because the project cannot edit them: a hit there could only be silenced by skipping the whole step.
- **Origin:** over-notes spec #14 (ADR 0002/0003, README, `CODING_STANDARDS.md`); claude-starter #11; managed-file exemption: claude-starter #41 review.
- **Enforced:** code `check.d/25-glossary-avoid` (exempts every `GLOSSARY.md`, `docs/research/`, `.agents/`, `.claude/skills/`, the skill-patch folders, every path in `.claude/starter.json`'s `managed` list and `CLAUDE.md`'s managed block); `scripts/tests/test_glossary_avoid.py`; core `docs/agents/domain.md` → Writing.

### Put the single drifting word on the _Avoid_ line; name an external literal you cannot rename as an exception
- **Why:** _Avoid_ lines held phrases, so the one word that drifted ("asleep" for a defined state) passed; and a word that is also an API's field could only be avoided by leaving it off the list.
- **Origin:** bean-gpt#16, retro of bean-gpt spec #1; claude-starter #37.
- **Enforced:** code `check.d/25-glossary-avoid` skips text equal to a literal named as `_Avoid_: word (except `literal`)`; core `docs/agents/domain.md` → Writing; skill patch 0013 (`domain-modeling` GLOSSARY-FORMAT). The single-word choice: doc only.

### A new glossary term gets its entry, and renames every mention of the old name, in the same change, swept with `git grep -iw` until only exempt files and `except` literals remain; a code name never reuses a glossary term for another thing
- **Why:** In bean-gpt spec #31, "Bean setup" replaced "startup", but the standards file, an ADR, a module, a type field and a test helper kept the old names; five review items were renames. The existing rules add the new term and avoid drifting words; nothing asked for the sweep of the old one. In claude-starter spec #116 a term with no glossary entry (**Green stamp**) was a hard finding, and a code name (`class Spec`) clashed with a glossary term.
- **Origin:** bean-gpt spec #31 retro, bean-gpt#40 (stories 29–30), from bean-gpt#31 review items 6–10 and bean-gpt#34; claude-starter #72; retro of claude-starter spec #116; spec #134 (#140, story 36).
- **Enforced:** core `docs/agents/domain.md` › Writing (the entry, the sweep and the code-name rule: doc only; this repo's `CODING_STANDARDS.md` › Where else standards live points there for the Standards reviewer); code `check.d/25-glossary-avoid` keeps the old word out once it is on the new term's _Avoid_ line.

### A project too noisy for the glossary _Avoid_ check runs its warn-only mode for newly declared names instead of skipping it
- **Why:** On a real repo the full check is so noisy that swantisserie listed it in `skip_checks`, and _Avoid_ names then reached review. Reporting only the names a branch declares (classes, functions, consts, types, test titles) keeps the signal; it stays advisory because on swantisserie's #999 diff even those gave 38 hits, mostly false.
- **How:** `25-glossary-avoid --declared-since <ref>`, or `"declared_since": "<ref>"` in the owned, seeded `.claude/checks/glossary-avoid.json` (with the step taken out of `skip_checks`, which otherwise never runs it), reads only the lines added since the ref's merge-base with HEAD (`check_step.added_lines`) and always exits 0. CI's shallow checkout can't resolve the ref, so there it warns and exits 0; the mode works locally and in the pre-commit hook.
- **Origin:** Clutchison/swantisserie#999 retro; claude-starter #106 (spec #104).
- **Enforced:** code `check.d/25-glossary-avoid`, tested in `scripts/tests/test_glossary_avoid.py` (`DeclaredSince`); `check_step.added_lines`, tested in `scripts/tests/test_check_step.py` (`AddedLines`); `ts_scan.titles_at`, in `scripts/tests/test_ts_scan.py`; the seeded settings, in `tests/test_e2e.py`. Known limits: the step's docstring.

### A standards doc's backticked paths and names, and every doc's heading pointers, still resolve, or the check fails naming `doc:line:`
- **Why:** A rename stranded a pointer: a standards doc's backticked path or name went stale, ticket #34 missed one, and spec #31's renames were repointed by hand in review. A dead pointer sends the implementer to code that isn't there. Hyphenated spans were skipped outright, so a renamed or deleted check step kept its old name in the docs; bean-gpt's port failed fine kebab-case names instead, raised in review four times (Clutchison/bean-gpt#67). Skill patches point at a doc's heading the same way (`**Writing tickets** in `docs/agents/writing-tickets.md``), and a renamed heading broke them silently.
- **Origin:** bean-gpt spec #31 review items 6–7 and #34, through Clutchison/bean-gpt#40 and #50 (claude-starter #73); the heading rule: the whole-spec Standards review of spec #54 (claude-starter #75); hyphenated spans: the retro of bean-gpt spec #59, lost when #73 closed, built in spec #88 (claude-starter #87).
- **Enforced:** code `check.d/26-doc-pointers` (`CODING_STANDARDS.md`, the `*.md` it links to, `GLOSSARY.md`, `docs/adr/*.md`; settings in the owned `.claude/checks/doc-pointers.json`); a hyphenated span shaped like a step's name must name a tracked file in a folder ending `scripts/check.d`, `scripts/check.d/ci` or `scripts/setup.d`, and any other lowercase hyphenated span must be a tracked file's or folder's name or a quoted literal in code, patches left out (digits and hyphens only skipped); its heading rule reads every tracked `*.md` for `**X** in `doc`` and needs a heading or a list item's or paragraph's bold lead X in that doc (a missing or non-Markdown doc skipped; `"heading_exclude"` names prefixes left out, `template/` here); tested in `scripts/tests/test_doc_pointers.py`. Known limits: a span or pointer split across lines, other pointer forms (`**X** below`, an arrow, an anchor link), a pointer in an indented code block, a name surviving as a common word in another file, and a hyphenated name surviving as an unrelated file's name or a quoted literal in a comment are not caught.

### A monorepo's workspace folders are doc-pointer paths by default
- **Why:** `26-doc-pointers` treated a span as a path only under `src/` or `scripts/`, so in swantisserie's monorepo (`web/`, `api/`, `contract/`, `engine/`) no pointer into a workspace was checked, and a dead one (`docs/double-picks`) went unseen.
- **Origin:** Clutchison/swantisserie#999 retro (spec #104, claude-starter #107).
- **Enforced:** code `check.d/26-doc-pointers`: with no `"prefixes"` key the default is `src/`, `scripts/`, `docs/`, plus each workspace `package.json` or `pnpm-workspace.yaml` declares (cut at its first glob to a folder, a `!` entry skipped), or, when none is declared, whichever of `web/`, `api/`, `packages/`, `apps/` hold a tracked file; the seeded `.claude/checks/doc-pointers.json` no longer pins `"prefixes"`. Tested in `scripts/tests/test_doc_pointers.py`, `scripts/tests/test_check_step.py` (`Settings.given`, which tells a set key from a default) and `tests/test_e2e.py` (the seed).

### A seeded `.claude/checks/<step>.json` sets only keys that differ from the step's default
- **Why:** The four seeds repeated their steps' defaults, and a project owns its seed, so `starter update` never rewrites it: a default changed upstream never reached a project, whose file still held the old value. `26-doc-pointers`' `"prefixes"` was left out of its seed for this reason (#107); the rest were not. A seed may be `{}`, so a project still finds where its settings go; each step's docstring lists its keys. A project built before this owns frozen defaults until it deletes every key equal to the step's default (ADR 0006).
- **Origin:** retro of spec #104 (claude-starter #116, #118).
- **Enforced:** `tests/test_e2e.py` `test_no_seeded_settings_key_freezes_its_steps_default` (every seeded settings file in a build of each layer and overlay: core, code, full, python and typescript; each key against its step's `DEFAULTS`).

### A fresh worktree runs `scripts/setup` before anything else
- **Why:** Without its own install/build/codegen, tests in a new worktree silently ran the main checkout's stale build.
- **Origin:** swantisserie a-1 memory `fresh-worktree-setup.md`.
- **Enforced:** code `scripts/setup` + overlay `setup.d`; `implement` skill patch; CI runs setup. Worktrees: doc only.

### Confirm the base is green before the first edit; a red base stops the work
- **Why:** The article found that a session should run a basic end-to-end test before new work and fix a broken app first, since a new feature "would likely make the problem worse"; a red base found after editing is mixed with the session's own changes. On a spec branch, CI's pass on the exact SHA is that test already run (› Tickets and specs, "An implementer's base is green when the newest CI run on the spec tip's exact SHA passed or is still running").
- **Origin:** `docs/research/long-running-harnesses.md`; spec #54 (claude-starter #56); claude-starter spec #116 (#127).
- **Enforced:** code `docs/agents/git-workflow.md` › The loop step 4 (`scripts/check`; a fix for the red step goes on), reached before the first edit through the code `CLAUDE.md` block; full `implementer-brief.md` step 4 (the newest CI run on the spec tip's exact SHA, passed or still running, counts, else `scripts/check`; red: report to the orchestrator, don't build). Doc only.

### A script sets up every worktree it checks or leaves checked out
- **Why:** A ticket or PR that adds a dependency left the spec worktree (or, after a merge, the main checkout) on the old install: the squash's `scripts/check` failed on `tsc` from a stale `node_modules`, and `main` was red until someone ran `scripts/setup` by hand.
- **Origin:** over-notes spec #1 and bean-gpt spec #1 (#2, #25); bean-gpt#16 (#28).
- **Enforced:** code `workflow.set_up()`, run by `merge-pr` in the main checkout once `main` moves and by `--local-green` in its throwaway worktree; full `squash-ticket` runs it in the spec worktree before `scripts/check`. Tests: `test_squash_ticket.py` `Setup`, `test_merge_pr.py` `SetUpMain`.

### A code project's `CLAUDE.md` says how to start its app and one smoke test, in `## Run`
- **Why:** Without it, each session works out again how to run the app, and proving behaviour the way a user meets it has no starting point; the article's fix is an `init.sh` every session reads.
- **Origin:** `docs/research/long-running-harnesses.md` (Anthropic, "Effective harnesses for long-running agents"); spec #54, ticket #57.
- **Enforced:** code `_fragments/CLAUDE.project.md` (the `## Run` piece, appended by `starter new`) and the managed rule in `_fragments/CLAUDE.md` (add it when missing); user `new-project` asks for both lines; `tests/test_e2e.py` (new, core-only, update, upgrade).

### Hooks are tested against a sandbox repo with a fake `gh`
- **Why:** Hook regressions block every session; they were caught only by hand before tests existed.
- **Origin:** issue_hud `.claude/hooks/test_*.py`; poker-coach `tests/gitsandbox.py`.
- **Enforced:** code `check.d/10-hook-tests`.

### Bytecode is never tracked; Python test steps set `PYTHONDONTWRITEBYTECODE=1`
- **Why:** The template shipped seven `.pyc` files as managed files; every test run rewrote them, so the tree was dirty after `scripts/check` and an agent mid-squash had to work out the change wasn't its own.
- **Origin:** over-notes spec #14, tickets #15 and #17 (#10).
- **Enforced:** `bin/starter` never copies `__pycache__/` and `update`/`upgrade` run `git rm --cached` on every tracked `.pyc` (`untrack_bytecode()`, test `test_starter.py`); code `scripts/lib/parallel_tests.py`, which `check.d/10-hook-tests` and `12-script-tests` run their tests through, sets `PYTHONDONTWRITEBYTECODE=1` for each test module's process; `.gitignore` fragment ignores `__pycache__/`.

### A test module puts its own folder on `sys.path` before importing its shared base, so it runs from any working directory
- **Why:** The six test modules that import `check_d_case` ran from their own folder and by discovery, but `python3 -m unittest scripts.tests.test_check_step` from a project's top failed with `ModuleNotFoundError: check_d_case`; spec #104 lost two diagnosis rounds to it before running a module the way that worked.
- **Origin:** claude-starter spec #104; spec #116 (#117).
- **Enforced:** code `scripts/tests/check_d_case.py`'s docstring gives the two lines; `tests/test_e2e.py` `test_full_process_project_passes_its_own_check` runs every module under the built project's `scripts/tests/` that imports `check_d_case` (found by reading the files) as `scripts.tests.<module>` from the top and asserts exit 0.

### A check step numbers lines through `check_step.numbered_lines`, never `splitlines()` or `split("\n")`
- **Why:** `str.splitlines()` also ends a line at a form feed, a lone `\r`, `\x0b`, `\x1c`–`\x1e`, `\x85`, U+2028 and U+2029, so after one of them every finding named a line past the one `git grep -n` and an editor show, and `59-test-copies` quoted the wrong line beside a right number (#115). `numbered_lines` numbers lines as git does, splitting only on `\n`; the `\r` of a `\r\n` is dropped from the text (git keeps it).
- **Why `split("\n")` too:** a step that splits on `"\n"` and numbers the pieces itself keeps a copy of `numbered_lines` (the `\r` of a `\r\n` stays in its text), which the `.splitlines()` rule didn't catch.
- **Origin:** claude-starter spec #104 (#115); spec #116 (#125); retro of spec #116, spec #134 (#140).
- **Enforced:** code `scripts/lib/check_step.py` `numbered_lines`, tested in `scripts/tests/test_check_step.py` (`NumberedLines`: literal numbers for each of those characters, `\r\n` and a missing final newline); its users `check.d/25-glossary-avoid` (full mode), `check.d/26-doc-pointers` (`prose()`) and the typescript overlay's `check.d/59-test-copies` each have a test with a form feed above the finding (`test_glossary_avoid.py`, `test_doc_pointers.py`, `test_pnpm_checks.py`); enforced by `85-script-idioms`, which fails a `.splitlines()`, and a `.split(`, `.rsplit(` or `re.split(` on the string `"\n"`, in a managed check step and names `numbered_lines` (test `tests/test_script_idioms.py`; the forms of the split it doesn't read are in its docstring's numbering rule; the reads and the split that number no lines are allowed in `.claude/checks/script-idioms.json`).

### Test modules build repos through the shared bases, only the hooks call `workflow.config(`, and only `check_step.added_lines` reads patch text
- **Why:** Each was found in more than one review round of spec #104: test fixtures that ran their own `git init` and copied what `CheckDCase` and `GitSandbox` already build; a config reader that returned `{}` on any error and hid the real cause (`workflow.config`; `workflow.read_config` raises and names it); and patch parsing that broke under the user's git config (colour, external diff, textconv), which `added_lines` turns off.
- **Origin:** claude-starter spec #104 (its review rounds); spec #116 (#126).
- **Enforced:** `85-script-idioms` (tests `tests/test_script_idioms.py`, a failing and an allowed case per rule): a git call in a `test_*.py` whose subcommand is `init`; outside a `.claude/hooks/` folder, a `workflow.config(` or a `config` imported from `workflow`; a `diff`, `log`, `show` (or `diff-tree`, `stash show` and the like) call that passes a patch option (`-p`, `-u`, `--patch`, `-U<n>`, `--unified`, `--cc`, `--patch-with-stat`/`-raw`), or a `diff` or `show` without an option that turns the patch off (`--exit-code` doesn't; a `show` of a `<rev>:<path>` blob passes). The forms it doesn't read (other git wrappers, shell strings, argv built earlier) are listed in its docstring and pinned by a test. Each legitimate use is allowed with its reason in `.claude/checks/script-idioms.json`.

### A SessionStart change is proven only in a new Claude process, and again after `/clear`; its matcher is `startup|resume|clear|compact`
- **Origin:** issue_hud #88, #93; `~/.claude/hooks/go-path.sh`.
- **Enforced:** code settings fragment (matcher); proof: doc only (`git-workflow.md`).

### Settings JSON must still parse after every edit; agents hand settings changes to the user
- **Why:** The permission classifier refuses agent writes to `.claude/settings.json`; a broken file silently drops every hook.
- **Origin:** poker-coach `docs/agents/implementing.md`.
- **Enforced:** code `check.d/00-settings-json`; user `CLAUDE.md`.

### A product that ships to an OS is checked on it in CI
- **Why:** An app built and tested only on Linux found its Windows-only bugs (paths, the OS keyring, line endings, process handling) in release tag runs, after the code had merged.
- **Origin:** bean-gpt spec #1 retro (Clutchison/bean-gpt#16) → claude-starter #31.
- **Enforced:** code `.github/workflows/check.yml`: its `os` job reads `ci_os` from `.claude/starter.json` through `workflow.ci_os()` (its default; malformed fails), `checks` runs setup and check once per OS, and the required `check` job passes only when every OS passed; `bin/starter` keeps `ci_os` on update. Tests: `tests/test_e2e.py` `EveryOs`, `tests/test_starter.py`.

### The managed check steps run on every OS a project's CI uses
- **Why:** On `windows-latest`, `10-hook-tests` (95 errors) and `12-script-tests` started scripts and the fake `gh` by their `#!` line (WinError 193), and a CRLF checkout failed `15-shellcheck` (SC1017) and `52-prettier-check` on every file, so a Windows project skipped whole managed steps. After #40, a probe of `windows-latest` (claude-starter #147) still found 11 failing tests in `10-hook-tests` and `12-script-tests`; among them, `squash-ticket | head` crashed with exit 120, because Windows reports a gone reader as `OSError` `EINVAL`, not `BrokenPipeError`.
- **Origin:** bean-gpt #23 (spec #16) → claude-starter #40; claude-starter #147 (spec #151).
- **Enforced:** code `workflow.script` starts a script through its interpreter on Windows (used by `check_locally`, `squash-ticket` and the tests' `gitsandbox.run`); `gitsandbox` builds the fake `gh` as `gh.exe` there (from pip's launcher; without it the tests error, never skip), so the real `gh` is never reached, and `remove_tree` clears read-only git objects; the fake `gh` appends its log and writes its state under a lock (parallel calls overwrote each other's line on Windows); `workflow.kill_tree` uses `taskkill` where there is no `killpg`; `workflow.main_checkout` returns a native path; a test that needs Linux (`/proc`), a mode bit or a shell-script `gh` skips itself on Windows and says why, and so does a test whose input Windows can't hold (a `"` or a non-UTF-8 byte in a file name) or a worktree git there can't remove (one nested past the path limit); code `workflow.is_closed_pipe` treats `EINVAL` as a gone reader on Windows only (`workflow.CLOSED_PIPE_ERRNOS`; elsewhere it is a real write error and raises), through `workflow.muting`, used by `say`, `warn`, `_echo` and `tee`; test `test_workflow_tee.py` `ClosedPipe`. Proof: a `windows-latest` run of a built full and TypeScript project (Clutchison/claude-starter Actions run 49087166183); `10-hook-tests` and `12-script-tests` run, not skipped, on `windows-latest` (Actions run 49667955507, #147). core `_fragments/gitattributes` puts `* text=auto eol=lf` in the managed block of `.gitattributes`; `check.yml` runs bash with `PYTHONUTF8=1` on every OS.
## Workflows and packages

### A workflow that writes sets `permissions: {}` and `persist-credentials: false`; write scope only in a job that runs no project code
- **Why:** A job that runs `pnpm install` or the build runs every dependency's install script; with a write token in scope, or left in `.git/config` by checkout, a compromised dependency can push or publish.
- **Origin:** bean-gpt spec #1 retro (Clutchison/bean-gpt#16), release workflow Clutchison/bean-gpt#11; starter #38.
- **Enforced:** code `check.d/22-workflow-permissions` (top-level `permissions: {}`, `persist-credentials: false` on every checkout, in any workflow whose top-level or job `permissions:` grants a write scope; a step input named `permissions` is not a grant, nor one named `uses` a checkout step (#102)), reading workflows through code `.claude/hooks/actions_yaml.py`; write scope only in the publishing job: doc only (`git-workflow.md` → Workflows that write).

### One action is pinned at one ref across every workflow, keyed on its `owner/repo`
- **Why:** A starter update bumps the managed `check.yml` and leaves a project's own workflows on their old refs; in bean-gpt that drift was the whole of Clutchison/bean-gpt#58 (`check-windows.yml`), and `release.yml` drifted the same way (Clutchison/bean-gpt#62), noticed only by the spec-wide review. When GitHub retires the runtime an old ref needs, that workflow stops. Sub-actions and reusable workflows of one repo are one checkout, and GitHub reads owner and repo case-insensitively, so the key is the lower-cased `owner/repo`; a `uses:` line inside a block scalar (`run: |`) is script text, not a step.
- **Origin:** bean-gpt spec #59's retro (Clutchison/bean-gpt#63), prototype Clutchison/bean-gpt#65; starter #78, built in spec #88.
- **Enforced:** code `check.d/24-action-refs` (fails on one action repo at two refs, in one workflow or across several, naming `file:line:` and check.yml's ref, or every ref when check.yml doesn't pin it at one; only a step's or a job's own `uses:`, never a `with:` input of that name; `${{ }}` refs, `./` and `docker://` actions skipped; a workflow that isn't UTF-8 exits 2), reading workflows through code `.claude/hooks/actions_yaml.py` (`pinned_uses` on `USES_PINNED` and `lines_outside_scalars`), tested in `scripts/tests/test_action_refs.py` and `.claude/hooks/tests/test_actions_yaml.py`.

### TypeScript: `package.json` pins `packageManager`
- **Why:** `pnpm/action-setup` without a `version` reads pnpm's version from `packageManager`; without it every CI run failed at setup while `scripts/check` passed locally.
- **Origin:** bean-gpt spec #1 retro (Clutchison/bean-gpt#16), Clutchison/bean-gpt#14; starter #29.
- **Enforced:** typescript seed `package.json`; `check.d/51-package-manager` (fails when the field is missing while any workflow runs `pnpm/action-setup` without `version`; only a step's own `uses:`, never a `with:` input of that name (#102)).

### TypeScript: pnpm and `pnpm exec`, never `npm` or `npx`
- **Why:** `npm install` and `npx` ignore `pnpm-lock.yaml`, resolve other versions, and `npx` can run a package that isn't a dependency; review caught an `npm pkg set` that no check did.
- **Origin:** bean-gpt spec #1 retro (Clutchison/bean-gpt#16), Clutchison/bean-gpt#11; starter #39.
- **Enforced:** typescript `check.d/53-pnpm-only` (workflows and `package.json` `scripts`); elsewhere (docs, shell scripts): typescript `CLAUDE.md` fragment, doc only.

### TypeScript: test code two test files share lives once in `src/test-support/`; never copy it, never import from a test file
- **Why:** a "never copy test helpers" rule in the standards file did not stop it: reviewers found copied fixtures, fakes and setup in six of eight ticket reviews of one spec, each costing a review round. A helper inside a test file can be reused only by copying it or importing from the test, so an orchestrator pointing an implementer at one (`<helpers>`) invites both.
- **Calibration** (bean-gpt#44), for a project tuning `min_tokens` in `.claude/checks/test-copies.json`:
  - Plain jscpd over whole test files can't tell copies from idiom (the largest clones on the clean base were import lists and a describe/temp-folder/`beforeEach` idiom), so the step blanks imports, `export … from` re-exports and every `it`/`test`/`before…`/`after…` call, and compares module scope and `describe` bodies.
  - The band is thin: at `--min-lines 4` only `--min-tokens` 21 and 22 caught both copy tips (23 and 24 tokens) and passed the base (largest copy 20); 22 is the default.
  - Move shared setup into `src/test-support/` before tuning, then recalibrate on your own tips, running the step at each candidate value: jscpd splits clones differently at each `--min-tokens`, so one low run doesn't predict a higher one.
  - jscpd 5's `--min-lines N` reports a clone only when it spans more than N lines.
  - Limits: a copy adapted rather than copied (one of three tips, missed above 16 tokens) and a copy inside a test body are missed. It is a habit guard, not a proof.
  - On Windows jscpd names files with a `\\?\` prefix, so its paths are matched by their end.
  - It runs as `pnpm exec jscpd`, never npx (`53-pnpm-only`).
- **Origin:** Clutchison/bean-gpt#31 review item 12 (copied window setup, copied credit-refusal fixtures), also #33, #34, #38; retro of bean-gpt spec #31, filed as Clutchison/bean-gpt#40 through #50; calibration Clutchison/bean-gpt#44; starter #65.
- **Enforced:** typescript `check.d/59-test-copies` (cross-file copies by jscpd, imports of `.test`/`.spec` modules; threshold and allow list in the owned `.claude/checks/test-copies.json`) and its tests in typescript `scripts/tests/test_pnpm_checks.py`; `jscpd` in the typescript seed `package.json`; importable helpers only: **Starting a spec** in `docs/agents/orchestrating.md`, where the orchestrator fills `<helpers>`, doc only.

### Read paths from git with `-z`, and text through `check_step.read_text`
- **Why:** Git quotes a path holding a space, a quote or a non-ASCII byte in its plain output, and a parser that splits on whitespace cuts one in two: `squash-ticket` named a conflict in `a b.md` as `a, b.md`, and `git()`'s `.strip()` cut the first letter off a modified file's name. Steps decoded text five different ways, and five tickets of spec #76 ended in a traceback on a file that wasn't UTF-8 or a byte-order mark that hid a heading.
- **How:** a step or script reads git's paths as `docs/agents/layer-contract.md` says (**Git paths with `-z`**), each decoded with `surrogateescape` (`workflow.git_paths` and `workflow.status` where a hook or a script beside the hooks reads them), and reads text with `check_step.read_text` (`utf-8-sig`; a file it can't read or decode exits 2 naming it). A hooks module, which can't import `scripts/lib`, decodes the same way and exits 2 itself (`actions_yaml.read`).
- **Origin:** retro of spec #76 (#63, #65, #67, #73, #75); spec #88, #89.
- **Enforced:** `85-script-idioms` (this repo's step: a git call passing `--porcelain`, `--name-only`, `--name-status`, `ls-files` or `status -s`/`--short` without `-z` fails anywhere under `template/` and `bin/`, a managed step's own text read fails), tested in `tests/test_script_idioms.py`; the helpers' tests in code `scripts/tests/test_check_step.py`, and each caller's non-UTF-8 test.

### A check step exits 0 to pass, 1 on findings, 2 when it can't run, naming the file; never a traceback. These codes bind check steps only: a script's exits are in its docstring
- **Why:** in spec #76 a step ended in a traceback instead of exiting 2 five times (#63, #65, #67, #73, #75), and the contract was written only in docstrings. A traceback reads as a bug in the step, not as the file the user must fix, and an exit of 1 there reads as a finding. In spec #116 review read `scripts/ci-run`'s exit 124 (timed out, rerun) against the step contract and flagged it twice: the contract didn't say it binds only steps.
- **Origin:** retro of spec #76 (#63, #65, #67, #73, #75); spec #88, #90; spec #134 (story 37), from spec #116.
- **Enforced:** `docs/agents/layer-contract.md` (**Exit codes**, whose last sentence limits the codes to check steps; review reads it, no test does); each step's tests through `CheckDCase.assertBroken` (exit 2, no `Traceback`, the file named), whose docstring points at the Layer contract; `85-script-idioms` fails a managed step that reads text itself, the commonest source of the traceback.

### A Python check step reads through `check_step`; a missing helper is added there, never written inside the step
- **Why:** in spec #76, helpers that `check_step` and `CheckDCase` had, or should have had, were rebuilt inside steps: the allow-list whitespace squeeze four times, `git ls-files` three times, and `assertBroken` kept local, each copy found only at review. One public helper in `scripts/lib/check_step.py`, tested once, gives every step the same behaviour, and `CheckDCase` gives every step's tests the same scaffold.
- **Origin:** retro of spec #76; spec #88 (#89 moved today's callers onto the helpers, #90 the check).
- **Enforced:** `85-script-idioms` (helper rule: in a step under `template/*/scripts/check.d/` or `template/overlays/*/scripts/check.d/`, a bare `open(` without a binary mode, `.read_text(`, `json.load(` or `json.loads(`, `ls-files` outside `git_paths`/`tracked`, or a `" ".join(` over `.split()` fails; allow list in `.claude/checks/script-idioms.json`), tested in `tests/test_script_idioms.py`; `docs/agents/layer-contract.md` (**Shared helpers**), and `CheckDCase` in code `scripts/tests/check_d_case.py`, whose `assertBroken` each step's tests use.

## Skills

### Local skill mods are patch files over pristine upstream
- **Why:** Four divergent `code-review`s and four `implement`s across repos; mods silently lost on update.
- **Origin:** skill inventory 2026-12-02. ADR 0001.
- **Enforced:** code `check.d/20-skill-patches` (`update-skills --check`).

### The Starter's pristine skills are refreshed fetch-only, never patched in place
- **Why:** `update-skills --root template/core` fetched and then applied every patch into `template/core/.agents/skills/`, so the only way to bump the vendored skills left the pristine copy patched, and every patch would then fail against it.
- **Origin:** spec #54 (claude-starter#55).
- **Enforced:** core `update-skills --pristine` (fetch and record only; refused with `--from` or `--check` and on a tree with a patch applied; replaces nothing when a locked skill is missing upstream), tested in `tests/test_update_skills.py` (`Pristine`); `check.d/83-self-hosted-in-sync`; `check.d/20-skill-patches`. The bump steps: this repo's `CLAUDE.md` → Working here.

### A vendored skill that contradicts our process gets a pointer patch, not a restatement, and no doc claims to override a skill
- **Why:** A fact has one home; elsewhere, a pointer to it, whether the other place is a skill patch, an agent doc or a docstring, because a rule written twice drifts until the copies disagree. The case that showed it: `to-tickets` said to avoid file paths where **Writing tickets** demands them, and `tdd` said to confirm seams with a user an implementer subagent doesn't have; "our docs override the skills" left every agent to settle the clash itself, and Claude Code's memory docs say "if two instructions contradict each other, Claude may pick one arbitrarily" (https://code.claude.com/docs/en/memory; `docs/research/process-patterns-evidence.md`, section 2). So no doc claims precedence over a skill: each disagreement is settled in the skill, where the agent meets it. A patch that restates the rule makes a second copy that drifts, so the patch replaces the step with one line naming the doc and heading that own the rule, and only for a direct contradiction (a step an agent cannot follow without breaking a rule). The audit: claude-starter#58.
- **Origin:** spec #54 (claude-starter#58); widened to agent docs and docstrings by spec #88 (claude-starter#95); the precedence sentences removed by spec #170 (claude-starter#174).
- **Enforced:** code `check.d/26-doc-pointers` (heading rule: each `**X** in `doc`` pointer in a tracked `*.md`, the installed skills included, names a heading or bold lead that doc has), tested in `scripts/tests/test_doc_pointers.py`; `check.d/20-skill-patches` proves the pointer patches still apply: 0005 (and, from spec #170, its step-5 pointer to the review axes), 0014, 0015, 0023, and spec #170's 0004 (`implement` to **The loop**), 0024 (`wayfinder` findings to **Resolve**), 0025 (`setup-pre-commit` to **Green**), 0026 (`prototype` capture on the issue) and 0027 (`ask-matt` to that capture); "no doc claims to override a skill" is doc only; `check.d/83-self-hosted-in-sync`. The rule itself: core `docs/agents/domain.md` › Writing (spec #134, #140), which this repo's `CODING_STANDARDS.md` › Where else standards live points to; doc only.

### A skill patch's hunks, context lines included, stay off lines another patch of the same skill changes or uses as context
- **Why:** Patches apply in order, so a hunk whose context overlaps another patch's lines stops applying the moment that patch changes; spec #104's planning had to simulate the patch stack to learn where a new change could go. Listing each patch's `@@` ranges answers it in one command, and extending the patch that owns a region keeps one owner per region.
- **Origin:** claude-starter spec #104 (its retro); spec #116 (claude-starter#128).
- **Enforced:** this repo's `CLAUDE.md` › Working here (**Placing a skill patch**, which holds the recipe); `check.d/20-skill-patches` fails a patch that no longer applies, after the fact.

### A handoff goes where the work lives: the Spec log, else the branch's issue, else the temp directory, said to be not durable
- **Why:** Upstream `handoff` and `claude-handoff` save only to the temp directory, which breaks the user layer's rule that results outliving a session go somewhere durable (`user/CLAUDE.md` › Hand-offs); the article's end-of-session progress summary is what the next session resumes from. The skills point to the owners (**Spec log**, **Branch rules**, the tracker doc) rather than restating them, and redact before posting, since an issue comment is public to the repo.
- **Origin:** `docs/research/long-running-harnesses.md` (the article's `claude-progress.txt` summary at the end of each session); spec #54 (claude-starter#60).
- **Enforced:** core skill patches 0016 (`handoff`) and 0017 (`claude-handoff`); code `check.d/20-skill-patches` proves they apply, `check.d/83-self-hosted-in-sync`. The destinations themselves are doc only.

### Code review has three axes: Standards, Spec, Correctness; the Spec axis reads the spec issue's comments
- **Origin:** issue_hud `31a4533` (#55), `5bc290d` (#226, retro of spec #175); poker-coach `002a053`.
- **Enforced:** core skill patch `code-review`.

### A ticket, and the whole spec, is reviewed by ref from the main checkout, never by checking it out
- **Why:** In bean-gpt spec #31 a reviewer checked out in a live implementer's worktree and detached it while the implementer was still working.
- **Origin:** retro of bean-gpt spec #31 (Clutchison/bean-gpt#40, story 28) → claude-starter#71.
- **Enforced:** core skill patches 0018 (`code-review`: a given ref is diffed, logged and read with `git show <ref>:<path>`) and 0005 (`implement-spec` step 5); full `docs/agents/orchestrating.md` › **Review before the PR to `main`** and `spec-workflow.md` step 6 for the whole-spec review; code `check.d/20-skill-patches` proves the patches apply, `check.d/83-self-hosted-in-sync`. That nobody checks out is doc only.

### A prose-only ticket skips only the Standards and Correctness reviewers; it keeps the Spec reviewer with its coverage-map rows
- **Why:** Spec #76's seven doc-only tickets were reviewed by the orchestrator alone, which no doc allowed, and the rule that followed allowed it: a three-axis review of prose costs a round for little. In claude-starter spec #104 the prose-only tickets so got no Spec reviewer, and the orchestrator's own read of #108 missed a spec gap (a reviewer rule changed without the brief step that produces it) that only the whole-spec review caught. The Spec reviewer, given the ticket's coverage-map rows, is the one a prose ticket can't skip; it also reads the diff against **Writing** in `domain.md` and the rule that a fact has one home.
- **Origin:** retro of spec #76 (claude-starter#88, story 38; ticket #94); retro of claude-starter spec #104, #108 (spec #116, #127).
- **Enforced:** full `docs/agents/orchestrating.md` › **Squashing into the spec branch**. Doc only.

### A reviewer's model is chosen by its job: the per-ticket Spec review on Sonnet; the per-ticket Correctness review, the whole-spec review and its fixer on the session's model
- **Why:** In spec Clutchison/bean-gpt#59 the per-ticket reviews ran on Sonnet and missed a stale doc comment (Clutchison/bean-gpt#55) and `release.yml`'s drifted actions (Clutchison/bean-gpt#62); the spec-wide review on Opus caught both. The whole-spec review is the backstop, so it keeps its strength. Choosing the model by usage pressure tied review quality to the clock; the job decides instead: the criterion-by-criterion Spec check runs on Sonnet, and the reviews whose misses cost the most rounds never weaken (`docs/research/process-patterns-evidence.md`, recommendation 4).
- **Origin:** retro of spec Clutchison/bean-gpt#59, recorded in Clutchison/bean-gpt#63 and filed by Clutchison/bean-gpt#68 (claude-starter#85, moved into #94); chosen by job, not usage, in spec #171 (claude-starter#184).
- **Enforced:** full `docs/agents/orchestrating.md` › **Squashing into the spec branch** and **Review before the PR to `main`**; core skill patch 0001 (`code-review` takes a model per axis), which `check.d/20-skill-patches` proves applies. The choice of model is doc only.

### Per-ticket review is Spec and Correctness; Standards waits for the whole-spec review
- **Why:** Each ticket got all three axes and the whole spec got all three again, so Standards was reviewed twice, and Standards findings on one ticket were usually reworked at the whole-spec review anyway. Per-ticket Spec review catches a ticket that drifts from its criteria before it lands; per-ticket Standards review overlaps most with the checks and the whole-spec Standards pass (`docs/research/process-patterns-evidence.md`, section 5 and recommendation 7). The fix-round Standards review stays, for structure a fix adds.
- **Origin:** claude-starter spec #171 (#184).
- **Enforced:** full `docs/agents/orchestrating.md` › **Squashing into the spec branch**; core skill patch 0001 (`code-review` runs the axes it is given) and 0005 (`implement-spec` step 5 points to that section), which `check.d/20-skill-patches` proves apply. Which axes run is doc only.

### Only a Blocking finding sends a ticket back; Deferred findings wait for the whole-spec fix round, and a prose-only fix round is checked by the orchestrator
- **Why:** Spec #170 (10 tickets) took about 7¼ hours, with about 12 fix rounds, most of them fixing nits, each waiting about 13 minutes for CI. A bug or a spec gap is worth a round before the squash; a wording or Standards point is fixed as well in the whole-spec fix round, which takes every Deferred finding from the Spec log, so deferring is never dropping. A fix round that changes only prose needs no fresh reviewer: its fix list is the check.
- **Origin:** claude-starter spec #171 (#184).
- **Enforced:** full `docs/agents/orchestrating.md` › **Squashing into the spec branch** and **Review before the PR to `main`**, `spec-workflow.md` › **Spec log**; core skill patch 0005 (`implement-spec` step 5 sends only Blocking findings back), which `check.d/20-skill-patches` proves applies. The labels are doc only.

### Implementers read `CODING_STANDARDS.md` before writing code
- **Why:** User decision 2026-12-02: catching a known rule in review means rework.
- **Origin:** claude-starter design session.
- **Enforced:** core skill patch `implement`; code `coding-standards` skill.

### A test's expected value comes from the spec, a cited document or a literal; a new invariant test is shown red once
- **Why:** A test whose expected value is computed by the code under test passes by construction; reviewers had no written rule to cite.
- **Origin:** bean-gpt spec #1 retro (bean-gpt#16); claude-starter #34.
- **Enforced:** code `coding-standards` skill, _Skeleton_ › Tests (a _Hard._ rule; _Audit_ adds it to an existing file); full `docs/agents/building-a-ticket.md` › Building a ticket, which `implementer-brief.md` step 6 points to (the hand-back names the break: step 11 points there too). Doc only.

### A test-only option on production code throws on input it cannot honour exactly; a timing setting tests shorten has a floor, and a test of timing code injects its intervals and clock
- **Why:** over-notes' `openDatabase(path, { version })` silently did nothing for an older version and left a transaction open for a newer one, on the function that opens the user's notes. In claude-starter spec #116, `CI_RUN_DISPATCH_GRACE=0` dispatched twice, and the suite slept 111 s for 3.5 s of CPU because its tests ran the real intervals.
- **Origin:** over-notes spec #21, ticket #22; claude-starter #21; retro of claude-starter spec #116 (#121), spec #134 (#140, stories 32 and 33).
- **Enforced:** code `coding-standards` skill, _Skeleton_ › Tests (_Judgement._); this repo's `CODING_STANDARDS.md` › Tests; enforced by the Standards reviewer. Doc only.

### A list the page loads is `null` until loaded; `[]` means empty
- **Why:** over-notes' Category list started as `[]`; a click before it loaded read "no Categories" and cleared the Player's Category (the spec's only High finding).
- **Origin:** over-notes spec #21, ticket #23; claude-starter #18.
- **Enforced:** code `coding-standards` skill, _Skeleton_ › UI state (_Judgement._, kept only in projects with a UI). Doc only.

### A coding-standards rule about an interface points at the interface's own doc and lists none of its options
- **Why:** In swantisserie spec #999 a coding-standards rule that listed an interface's options went stale when the interface changed.
- **Origin:** retro of Clutchison/swantisserie#999; claude-starter spec #104 (#110).
- **Enforced:** code `coding-standards` skill, _Writing a rule_ › Interface. Doc only.

### A doc says what the code does at that commit, names options by purpose not count, and a rename is followed by a search of docs and comments; an Enforced line names only what fails, and an exit-code or timeout sentence is checked by running that path
- **Why:** In swantisserie spec #999 docs, comments and hand-backs said more than the code did, three times, and only review caught it. In claude-starter spec #116 such a sentence was a hard finding on nearly every ticket, so the rule is _Hard._: a lesson claimed enforcement its check lacked, and claims like "exits 124 on a timeout" went untested.
- **Origin:** retro of Clutchison/swantisserie#999; claude-starter spec #104 (#110); retro of claude-starter spec #116, spec #134 (#140, stories 25–27).
- **Enforced:** code `coding-standards` skill, _Skeleton_ › Docs (_Hard._; _Audit_ adds it to an existing file); this repo's `CODING_STANDARDS.md` › Docs (_Hard._); enforced by the Standards reviewer. Doc only.

### A doc that mentions a script's behaviour (exits, file names, conditions) points at its docstring and never restates it
- **Why:** In claude-starter spec #116 facts about a script's behaviour were written in up to four places, and the copies drifted from the script.
- **Origin:** retro of claude-starter spec #116 (whole-spec items 7–10); spec #134 (#140, story 28).
- **Enforced:** code `coding-standards` skill, _Skeleton_ › Docs (_Hard._); this repo's `CODING_STANDARDS.md` › Docs (_Hard._); enforced by the Standards reviewer. Doc only.

### A write whose answer was lost is maybe made: look before saying it failed or writing it again; a test record is named in every failure after the write
- **Why:** In bean-gpt spec #84 a write whose answer was lost (a timeout, an unreadable reply) was treated as failed or as safe to repeat, in four tickets, two of them High: that duplicates or loses the user's records.
- **Origin:** retro of Clutchison/bean-gpt#84; claude-starter spec #116 (#124, story 32).
- **Enforced:** code `coding-standards` skill, _Skeleton_ › Outside services (_Judgement._); enforced by the Standards reviewer. Doc only.

### Every call to an outside service has a deadline in a named constant, answered with a fixed reason, tested just before and at it with fake timers
- **Why:** In bean-gpt spec #84 an outside call with no deadline hung a confirm forever.
- **Origin:** retro of Clutchison/bean-gpt#84; claude-starter spec #116 (#124, story 33).
- **Enforced:** code `coding-standards` skill, _Skeleton_ › Outside services (_Judgement._); enforced by the Standards reviewer. Doc only.

### A wait retries only a failure that can pass on a second try; any other ends it at once, naming the service's message
- **Why:** In claude-starter spec #116 a wait retried every failed listing, so a permanent failure (an auth error, an unknown workflow) became an endless "still waiting"; its fix then let a failure through that could pass (regression 2a). merge-pr's wait kept the first bug, and the classifier's bare `could not resolve` read an unknown PR ("Could not resolve to a PullRequest") as one that could pass: an unknown PR is permanent, a DNS failure (`could not resolve host`) can pass.
- **Origin:** retro of claude-starter spec #116, whole-spec item 2 and regression 2a; spec #134 (#138); spec #151: merge-pr's wait retried every failed read (claude-starter #145). The model is `workflow.can_pass`, the one classifier every wait uses (`scripts/ci-run`, `scripts/merge-pr`).
- **Enforced:** `workflow.can_pass` and its unit test `template/code/.claude/hooks/tests/test_workflow_can_pass.py` (an unknown PR can't pass, a DNS failure can); `template/code/scripts/tests/test_merge_pr.py` (an auth error or unknown PR in merge-pr's wait is exit 1 after one read; a 5xx, a rate limit, non-JSON output and a read cut short are retried); code `coding-standards` skill, _Skeleton_ › Outside services (_Judgement._); this repo's `CODING_STANDARDS.md` › Outside services (_Hard._), enforced by the Standards reviewer for any other wait.

### Every `gh` call has a timeout: outside a wait from `workflow.gh_timeout()`, which `STARTER_GH_TIMEOUT` shortens for tests; inside a wait, never more than what is left of its `Deadline`
- **Why:** In claude-starter spec #116 `gh` calls with no timeout were found in every review round of #121; a silent `gh` hangs the script that waits on it.
- **Origin:** retro of claude-starter spec #116; spec #134 (#138).
- **Enforced:** this repo's `85-script-idioms` (tests: `tests/test_script_idioms.py`) fails, under `template/` and `bin/`, a `gh` call whose text has no `timeout` or has `timeout=None`; which calls it reads, and the forms it doesn't, are in its docstring's timeout rule. `STARTER_GH_TIMEOUT`'s floor: the scripts' tests (`test_squash_ticket`, `test_spec_log`, `test_apply_ruleset`, `test_migrate_issues_to_github`).

### claude-starter keeps its own `CODING_STANDARDS.md`, built from the skeleton, with the rules #104's reviews found
- **Why:** claude-starter had no `CODING_STANDARDS.md`, so its own implementers never saw the skeleton's Tests and Docs rules, and #104's reviews found the same kinds of mistake in more than one round: a caller re-deriving part of a rule's one home, hand-parsers missing forms of a standard format, a setting validated on a path that never used it, a refusal's fix never tested as worded, a shared test base given a class-state option.
- **Origin:** retro of claude-starter spec #104 (whole-spec review items 1, 3, 7 and 11; the review of #105); claude-starter spec #116 (#124, stories 36 and 37).
- **Enforced:** this repo's `CODING_STANDARDS.md` (each rule _Judgement._ unless marked _Hard._); enforced by the Standards reviewer; `26-doc-pointers` keeps its pointers live.

### A step that hand-parses a format takes its forms from the format's own reference, and reuses a constant another module keeps
- **Why:** In claude-starter spec #104 and again in spec #116 the list of forms a hand-written parser doesn't read was never complete.
- **Origin:** retro of claude-starter spec #104 (whole-spec review item 1); retro of spec #116, spec #134 (#140, story 31).
- **Enforced:** this repo's `CODING_STANDARDS.md` › Scripts (the hand-parsed format rule); enforced by the Standards reviewer. Doc only.

### Before writing a helper in a script or test, search `workflow.py`, `check_step.py`, `gitsandbox.py` and `check_d_case.py`; a second copy moves there
- **Why:** In claude-starter spec #116 shared helpers were rewritten instead of used.
- **Origin:** retro of claude-starter spec #116; spec #134 (#140, story 29).
- **Enforced:** this repo's `CODING_STANDARDS.md` › Scripts (_Hard._); enforced by the Standards reviewer. Doc only.

### A function that starts a process ends it on every path, and bounds its read by that process's exit
- **Why:** In claude-starter spec #116 `tee` needed three fixes for the lifetime of the process it starts: a child left running held the pipe, so a read bounded by its end of file alone never ended. The rule follows `workflow.tee`: it waits for the process, kills the tree on an error or Ctrl-C, and stops reading at the end of the output or a drain after the exit, whichever comes first.
- **Origin:** retro of claude-starter spec #116; spec #134 (#140, story 34). The model is `workflow.tee`.
- **Enforced:** this repo's `CODING_STANDARDS.md` › Scripts; enforced by the Standards reviewer. Doc only.

### Read issues and PRs as JSON; the latest comment wins
- **Why:** Off a TTY, `gh pr view --comments` prints only the comments, not the body.
- **Origin:** issue_hud `b4253be` (#86); swantisserie `implement`.
- **Enforced:** core skill patches; `issue-tracker.md`.

### `implement-spec` stops at once on a project whose `process` is not `full`
- **Why:** It lands tickets with `scripts/squash-ticket` and `spec-workflow.md`, which only the full layer ships; a light project found out midway.
- **Origin:** over-notes spec #1 (claude-starter#4).
- **Enforced:** core skill patch `implement-spec` (step 1 reads `.claude/starter.json`, points to `starter upgrade --process full` or `/implement`).

### PR Evidence output is pasted from a real run, never composed
- **Why:** A composed sample reads as proof but proves nothing, and it can be wrong; reviewers trust Evidence most.
- **Origin:** over-notes PR #20, spec #14 (claude-starter#12).
- **Enforced:** core skill patch `pr` (Evidence section). Doc only.

## Tickets and specs (full process)

### Ticket-writing rules
Name the existing helpers to use; state the invariant each acceptance criterion protects; give every other path that could break it its own criterion; a criterion that names a command names one that runs the changed code; map every story, and every Solution and Implementation Decision sentence quoted verbatim, to a criterion.
- **Why:** Each rule traces to a ticket that passed its criteria and still shipped the bug.
- **Origin:** poker-coach & issue_hud `docs/agents/implementing.md`.
- **Enforced:** full `docs/agents/writing-tickets.md`; Spec review axis. Doc only at write time.

### Check each criterion against every other ticket's criteria that touch the same state, and each user story against the Implementation Decisions and Out of Scope; writes count
- **Why:** Contradictions between tickets surfaced only at review, or as bugs: one ticket stored names "exactly as typed" while another trimmed them, so every Import duplicated a Player. In bean-gpt spec #84 three contradictions inside the spec surfaced only in implementation: a story promised guests on a restored event while a decision ruled out attendees; "only five fields reach the model" left change and delete with no way to name their target; "no development run touches the real calendar" contradicted the stories that made the fake an opt-in switch.
- **Origin:** over-notes spec #1 (claude-starter #6); retro of Clutchison/bean-gpt#84; claude-starter spec #116 (#122).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### A list a later ticket will extend is pinned exactly in one test, and every other test asserts membership; an extending ticket lists the tests it changes
- **Why:** In bean-gpt spec #84 later tickets had to loosen an earlier ticket's exact-list assertions four times, costing two stopped implementers and four orchestrator decisions.
- **Origin:** retro of Clutchison/bean-gpt#84; claude-starter spec #116 (#122; #124, story 34).
- **Enforced:** writing the tickets: full `docs/agents/writing-tickets.md` › Writing tickets (under the reversal bullet). The test itself: code `coding-standards` skill, _Skeleton_ › Tests (_Judgement._), and this repo's `CODING_STANDARDS.md` › Tests; enforced by the Standards reviewer. Doc only.

### `to-tickets` puts a slicing decision that changes the spec into its body
- **Why:** The vendored `to-tickets` said not to modify the parent issue, while **Planning a spec** edits slicing decisions into the spec body; in spec #104 the planner reconciled the two by hand.
- **Origin:** retro of claude-starter spec #104; spec #116 (#122).
- **Enforced:** core skill patch 0023 (a pointer to `orchestrating.md` › Planning a spec), applied by code `check.d/20-skill-patches`, its pointer checked by `check.d/26-doc-pointers`, kept in sync by `check.d/83-self-hosted-in-sync`.

### Fewer, larger tickets: same-doc tickets are one, a split only past about 200k tokens of implementer context, chains of at most 2 in a medium spec
- **Why:** Every ticket costs a review, a squash and a check. Spec #170's ten tickets, chained mostly by shared docs, took about 7¼ hours. A split pays off only where one implementer's context would not hold the work (about 8 files, or more than one script with its tests); a long chain runs one ticket at a time. The numbers are estimates (when they are rewritten: full `orchestrating.md` › Retro).
- **Origin:** claude-starter spec #171 (#186).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets (**Fewer, larger tickets**), read at step 3 of `docs/agents/spec-workflow.md`. Doc only.

### A background save's lifecycle events are paths, each with a criterion and its prior-art module
- **Why:** About half of a spec's review fixes were lifecycle paths no ticket named (tab close inside the debounce, panel destroyed, edited in another tab, referent deleted, list not loaded); a ticket cited the module that already handled them only for how it schedules saves.
- **Origin:** over-notes spec #21, tickets #23, #24 (claude-starter #16).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### State moved into a shared or longer-lived owner lists both lifecycles as paths: destroyed or rebuilt, a late answer, what clears what
- **Why:** Tickets that moved a component's state into a shared owner broke "players see no difference" four times: the tickets never listed the component's lifecycle (destroyed, rebuilt, an answer arriving after it's gone), and review caught each case.
- **Origin:** Clutchison/swantisserie#999 retro (spec #104, #109).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets (the lifecycle-events bullet). Doc only.

### A ticket that adds a state gets one criterion per surface that reacts to state, naming its owner ticket
- **Why:** The new state's ticket covered where it was entered; surfaces owned by other tickets misbehaved in it until review found each one.
- **Origin:** bean-gpt spec #1 retro, bean-gpt#16 (claude-starter #32).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### A ticket that adds or changes an async call lists what can arrive while it waits, each with a criterion
- **Why:** No ticket asked what can arrive while a call waits, so every late-answer race was found by the Correctness reviewer instead. The worst: a refusal from the old, over-budget key arriving after a successful import of a new one would have put the app to sleep for a month on a working key. The background-save and new-state rules cover lifecycle events and a new state's surfaces; neither covers an in-flight request.
- **Origin:** bean-gpt spec #31 retro, bean-gpt#40 (story 13), from bean-gpt#31 review item 1, bean-gpt#35 and bean-gpt spec #1 review item 7 (claude-starter #66).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### A conditional ticket checklist applies only when its trigger matches, and its criteria go into the ticket
- **Why:** The ticket-writing checklists (background saves and moved state, a new state, an async call, process failure paths) are good risk checklists, but the Writing tickets section that holds them ran past 2,100 words, loaded for every ticket in every project, and many of its rules came from one spec (`docs/research/process-patterns-evidence.md`, row 4 and recommendation 6). Instruction-following drops as instructions pile up (IFScale, same note), so each checklist opens with a one-line trigger, a ticket that matches gets the checklist's items as its own criteria, and the implementer never reads the checklist.
- **Origin:** claude-starter spec #170 (#177).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets (each checklist's "Applies when" line); core skill patch `0028-to-tickets-checklist-triggers.patch` (`to-tickets` checks the triggers before it writes criteria), proved to apply by `check.d/20-skill-patches`; `tests/test_agent_docs.py` pins the four triggers in their leads' words and the `to-tickets` step inside its step 5 in a built project, run by `80-starter-tests`. That a checklist reaches exactly the matching tickets: doc only.

### Each shared piece of code has one owner ticket, first in the squash order, named in every ticket that uses or extends it; "as X does" names the helper to extract and its module, and the Standards reviewer reads the whole interface a diff adds an option to
- **Why:** Five parallel tickets each built their own logging, file reads, guards and fakes; seven of thirteen review fixes only undid that duplication. "As X does" read as prior art to copy, so the implementer copied it and review asked for the extraction, a second round per ticket. In swantisserie spec #999 one shared module gained an option per ticket, and its owner was "whichever ticket lands first": that ended in a merge conflict, and each hunk, reasonable alone, grew the interface by options only one caller used, so it now needs narrowing. Seen from the ticket writer, the owner and the options it adds are named up front; seen from the reviewer, reading the whole interface at the tip shows the drift on the ticket that adds to it.
- **Origin:** bean-gpt spec #1 retro, bean-gpt#16 (claude-starter #26); over-notes spec #21, tickets #22, #23 (claude-starter #22); Clutchison/swantisserie#999 retro (spec #104: the ticket writer's rule in #109, the reviewer's in #108).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets (the owner, the options a later ticket adds, "as X does"); core skill patch 0019 (`code-review` step 3: the Standards reviewer flags an option only one caller uses, a judgement call). Doc only.

### Before drafting agents split the tickets, the orchestrator writes a shared-contract table for every drafter
- **Why:** Drafting agents split spec #76's tickets with the shared helpers, constants, settings keys and fixtures left unwritten, each naming them its own way, so the fresh-subagent check of every criterion before filing found about 50 problems. The table, posted on the spec issue, gives every drafter each piece's name and signature before writing.
- **Origin:** claude-starter spec #76 retro (spec #88 story 29, #92).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### Input only the user can supply starts with one real sample; the fixture copies its shapes
- **Why:** A fixture written from a guess at an export format passed its tests while the real export's records had shapes the reader never handled.
- **Origin:** bean-gpt spec #1 retro, bean-gpt#16 (claude-starter #27).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets (first `ready-for-human` step). Doc only.

### A fresh subagent checks every criterion's evidence, the machine it needs, and every named field, type, module and command before tickets are filed, with at most 3 rechecks before the user decides
- **Why:** Spec #31 criteria could not be met as written (a real-app criterion needed a state the UI blocks, so the tool could not reach it) and were reworded mid-build. The ticket writer checks its own work, and nothing checked that a named field or module exists; a reader without the writer's context catches what the writer assumed. Unbounded rechecks made `/to-tickets` runs take a long time, and a criterion that keeps failing needs the user's decision, not another rewording. A criterion needed the Windows Credential Manager on a Linux agent machine, so its test was skipped and the gap found at review.
- **Origin:** bean-gpt spec #31 retro, bean-gpt#40 (story 26), from the decision on bean-gpt#37's real-app criterion on bean-gpt#31 (claude-starter #69); recheck cap: observed in `/to-tickets` runs (claude-starter #129); bean-gpt spec #1 retro, bean-gpt#16 (claude-starter #35).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### A ticket that widens what a check fails on lists every new failure, found by running the rule
- **Why:** bean-gpt#53 widened a check and its ticket counted the new failures by hand. The count missed the doc-pointers step itself and bean-gpt#47's test fixture, and both surfaced mid-build. Running the widened rule as a throwaway patch over the tree and the step's own tests finds them all, each with a planned fix.
- **Origin:** bean-gpt spec #59 retro, bean-gpt#63, filed by bean-gpt#68 (claude-starter #82, moved into #92).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### A ticket names an edit site by heading or bold lead when another ticket of the spec edits the same file
- **Why:** #65, #67, #68 and #74 pointed at edits by line number, and other tickets' squashes had moved the lines by the time each was built. The squash order is set only at Start, so the rule keys on any other ticket of the spec.
- **Origin:** claude-starter spec #76 retro (spec #88 story 31, #92).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### Eye checks are `ready-for-human` steps on a seeded page; screenshots only support them, a criterion asks for one only with a tool that takes one, and an undrivable action is a `ready-for-human` step too
- **Why:** Criteria asked for screenshots "attached to the hand-back"; they stayed in a cleared scratchpad and the spec merged with the colours and layout unseen by the user. In bean-gpt spec #84 one ticket asked for a screenshot with no evidence tool, and another for an import through a native file dialog the drive tool can't work.
- **Origin:** over-notes spec #21 (claude-starter #19); retro of Clutchison/bean-gpt#84; claude-starter spec #116 (#122).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets; `implementer-brief.md` step 6 and its `<evidence tool>` slot (screenshots go through the project's durable evidence tool, never a scratchpad). Doc only.

### A user-visible criterion's evidence is a run that drives the real app, started as `## Run` says
- **Why:** Features were marked done on unit tests and `curl` against a server, then failed end to end; having the agent drive the app as a user would (browser automation) "dramatically improved performance".
- **Origin:** `docs/research/long-running-harnesses.md` (Anthropic, "Effective harnesses for long-running agents"); spec #54, ticket #61.
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### When CI must pass on a ticket's tip, `scripts/ci-run` starts the project's CI workflow on the ticket branch and waits on the run at the exact tip
- **Why:** `check.yml` runs only on PRs and `main`; the fact lived only in `squash-ticket`'s docstring, so each implementer discovered it or the orchestrator repeated it in every brief, and `gh run list --limit 1` right after a dispatch could pick up an older run. Naming the `gh workflow run` command in the brief still left each implementer to write the dispatch and wait itself.
- **Origin:** over-notes spec #1 and spec #21; bean-gpt spec #1 (claude-starter #6); moved into a script by claude-starter spec #116 (#121); needed only when `squash-ticket` requires CI on the tip since claude-starter spec #171 (#185).
- **Enforced:** full `scripts/ci-run` (keys on HEAD's SHA through `workflow.runs_on_tip()`), tested in `scripts/tests/test_ci_run.py`; `docs/agents/implementer-brief.md` step 10; `scripts/squash-ticket` refuses a branch without a green run on its exact tip, through the same `runs_on_tip()`, in the cases its docstring's step 3 names (tests: `test_squash_ticket.py` `CiOnTheTicketsTip`).

### An implementer starts and waits on CI only through `scripts/ci-run`, and only when `squash-ticket` requires CI on its tip, and never polls the harness's task output files
- **Why:** In claude-starter #107 a `;` chain, which runs each command whatever the one before it did, started CI on a stale commit. Implementers who waited by polling the harness's task output files left orphan loops running. One script that pushes first, refuses to dispatch after a failed push, and bounds its own wait removes both.
- **Origin:** claude-starter spec #104 retro (spec #116, #121); only when required, claude-starter spec #171 (#185).
- **Enforced:** full `scripts/ci-run`, tested in `scripts/tests/test_ci_run.py` (a refused push starts no CI); when it runs: full `implementer-brief.md` step 10 and code `docs/agents/git-workflow.md` › Waiting on CI (doc only); the no-polling rule: code `docs/agents/git-workflow.md` › Waiting on CI, which `implementer-brief.md` step 10 points to (doc only).

### A proof script, a check run by hand included, is committed as a test; "fails before the fix" runs the old code in its own worktree
- **Why:** About 64 browser checks of page-state races, and nine Electron drive scripts, lived only in cleared scratchpads, so a later ticket reopened a bug with nothing failing; proving "fails on the old code" meant checking old files out over the implementer's own work. In Clutchison/bean-gpt#52, story 25 was "checked by hand" with no committed test; the review flagged it and it cost a fix round. The proof-script rule didn't say a hand-run check is one.
- **Origin:** over-notes spec #21, tickets #23, #24; bean-gpt spec #1 (claude-starter #17); retro of spec Clutchison/bean-gpt#59, recorded in Clutchison/bean-gpt#63 and filed by Clutchison/bean-gpt#68 (claude-starter#81, moved into #94).
- **Enforced:** full `docs/agents/building-a-ticket.md` › Building a ticket, which `implementer-brief.md` step 6 points to; `docs/agents/orchestrating.md` › **Squashing into the spec branch** (reading the hand-back). Doc only.

### Move or change an earlier ticket's test only when your ticket names it; the hand-back maps each removed test
- **Why:** An earlier ticket's assertion is its evidence; one implementer rewrote another ticket's assertions, removing protection the user had accepted while the check stayed green. The bare "stop and report" rule that followed blocked every deepening spec, since moving behaviour behind a new interface means moving its tests, and reviewers ruled differently on whether that was allowed. Meanwhile moved tests lost assertions, and one ticket deleted an invariant test with no successor and no mention. A list of removed titles makes each loss a line someone must account for. Later a ticket dropped a case from an earlier test's inputs because the spec reversed that behaviour, and the rule didn't say whether inputs count as the assertion; now the ticket names each test it moves or changes, and inputs count.
- **Origin:** bean-gpt spec #1 retro, bean-gpt#16 (claude-starter #33); Clutchison/bean-gpt#31 review item 4, tickets #10, #16, #34, #37, through Clutchison/bean-gpt#40 and #50; a reversal and a test's inputs: retro of Clutchison/bean-gpt#59, recorded in Clutchison/bean-gpt#63 (#53 dropped a case from #47's test inputs) (claude-starter #67).
- **Enforced:** full `scripts/squash-ticket` refuses a ticket that changed or removed an existing test (a leaf at its merge base, read by `leaves()` in `scripts/lib/ts_scan.py` and `pytest_scan.py`) not listed under `## Tests this ticket changes` in its body, or with `--review` in the fix list, tested in `scripts/tests/test_squash_ticket.py` (`ExistingTests`); code `scripts/removed-tests` (TS and pytest titles, scanners in `scripts/lib/ts_scan.py` and `pytest_scan.py`), tested in `scripts/tests/test_removed_tests.py`; core skill patch 0019 (`code-review`: the Standards reviewer gets its output); full `docs/agents/writing-tickets.md` › Writing tickets and `docs/agents/building-a-ticket.md` › Building a ticket, which `implementer-brief.md` steps 6 and 11 point to. Whether each removed title is mapped: doc and review only.

### A removed test's mapping names the survivor with the same input and expected value
- **Why:** In swantisserie spec #999 a removed test was accepted as a "repeat" of one that checked the same rule with different inputs, so its case was lost. Matching by the rule's name hides that; matching by input and expected value shows it.
- **Origin:** retro of Clutchison/swantisserie#999 (claude-starter #104, #108).
- **Enforced:** core skill patch 0019 (`code-review`: the Standards reviewer matches each removed title by input); full `docs/agents/building-a-ticket.md` › Building a ticket (the hand-back's mapping). Doc only.

### The Standards reviewer checks each sentence a diff adds to a doc, comment or hand-back against the tip
- **Why:** In swantisserie spec #999, docs, comments and hand-backs said more than the code did, three times, and only review caught it. A sentence the tip doesn't bear out is now a hard finding, so it is caught on the ticket that wrote it.
- **Origin:** retro of Clutchison/swantisserie#999 (claude-starter #104, #108).
- **Enforced:** core skill patch 0019 (`code-review` step 3). Doc only.

### A decision that changes the spec is edited into its body when made
- **Why:** Reviewers read the spec body; over-notes decided the `category-not-found` error and the colour `CHECK` during tickets but recorded them only at review, so `errors.ts` went stale against the body.
- **Origin:** over-notes spec #21 (claude-starter #20).
- **Enforced:** full `docs/agents/orchestrating.md` › Planning a spec, beside "Work moved to another spec". Doc only.

### A change to what the user sees is grilled on that behaviour before it is filed, even from an architecture review
- **Why:** bean-gpt spec #31 came from an architecture review, changed what the user sees, and went to `/to-spec` without grilling on that behaviour. Three decisions came up mid-build instead: a wake rule written as "the later of" the local and UTC month start was, worked through with a real time zone, a month-long sleep; "an import during a nap" was undecided; and one real-app criterion had to be reworded. Each cost a pause for the user and rework.
- **Origin:** bean-gpt spec #31 retro, bean-gpt#40 (stories 23–25), from the decision comments on bean-gpt#31 (claude-starter #68).
- **Enforced:** full `docs/agents/orchestrating.md` › Planning a spec (and its pointer from › Retro); `spec-workflow.md` step 1. Doc only.

### `ready-for-human` criteria are ticked only as the user confirms them, with a hand-back
- **Why:** A `ready-for-human` ticket was closed with a post-merge step ticked before it had happened, so the real step was lost.
- **Origin:** bean-gpt spec #1 retro, bean-gpt#16 (claude-starter #36).
- **Enforced:** full `docs/agents/orchestrating.md` › Starting a spec. Doc only.

### Hand-backs go on the ticket; bugs found outside the ticket get filed with `needs-triage`
- **Why:** Subagent reports and scratchpad files get cleared; a bug mentioned only in a report is lost.
- **Origin:** poker-coach & issue_hud `implementer-brief.md`.
- **Enforced:** core `issue-tracker.md`; `implement-spec` patch.

### Every label the triage doc names exists on the tracker
- **Why:** The docs tell agents to file found bugs with `--label needs-triage`; with the label missing, bug #19 went out with only `bug`, so triage never saw it as untriaged, and the gap surfaced only after the spec had finished.
- **Origin:** over-notes spec #14 (#9); this repo lacked `spec` and `ready-for-agent` when spec #41 was filed.
- **Enforced:** code `scripts/apply-ruleset --yes` creates (`gh label create --force`) every label in a table of core `docs/agents/triage-labels.md`, read by `workflow.triage_labels()` so the list cannot drift; full `squash-ticket` refuses at its first step while one is missing, naming that command. Tests: `test_apply_ruleset.py`, `test_squash_ticket.py` `Labels`.

### `squash-ticket` merges a ticket into its spec branch only once `scripts/check` passes on the squashed result, and on green CI at the ticket's exact tip only when its diff needs CI; then it closes the ticket
- **Origin:** poker-coach `scripts/squash-ticket`; CI on the tip only when needed, claude-starter spec #171 (#185).
- **Enforced:** full `scripts/squash-ticket` (its docstring's steps 3 and 5). Tests: `test_squash_ticket.py` `CiOnTheTicketsTip`, `Refusals`.

### A ticket squashes on the check of the squashed result; CI runs on the spec branch, and a red spec tip refuses the next squash
- **Why:** Spec #170 (10 tickets) took about 7¼ hours with about 12 fix rounds, and each ticket and each fix round waited about 13 minutes for CI on the ticket's tip before its squash, although `squash-ticket` already ran `scripts/check` on the squashed result. CI's own catch (other OSes, CI-only steps, the workflows themselves) moves to the spec branch, so a ticket whose diff only CI can judge (a CI path, or more than docs under a non-Linux `ci_os`) still needs CI on its tip, and refusing to squash onto a red spec tip keeps a broken tip from being built on.
- **Origin:** claude-starter spec #171 (#185), from spec #170's timings; `docs/research/process-patterns-evidence.md` (section 4).
- **Enforced:** full `scripts/squash-ticket` (its docstring's step 3, `--fixes-red-tip` included), with `workflow.ci_os()` and `workflow.is_doc()`. Tests: `test_squash_ticket.py` `SpecTip`, `CiOnTheTicketsTip`, `OneDocRule`, `GhTimeouts`; `test_workflow_ci_os.py`; `tests/test_e2e.py` `EveryOs`. Waiting on the spec branch's CI after each squash: full `orchestrating.md` › Squashing into the spec branch; doc only.

### A gate's output goes to a file, and its failure names that file
- **Why:** In bean-gpt spec #84 a squash's `scripts/check` failed on a race, but the command ran through `| tail`, so the failing test's output, the race's only evidence, was lost; claude-starter spec #104 lost a failing check's output the same way. A log the gate writes itself survives whatever its caller does to its output.
- **Origin:** bean-gpt spec #84; claude-starter spec #104 (spec #116, ticket #119).
- **Enforced:** full `scripts/squash-ticket` copies `scripts/check`'s output, as it streams, to a Check log in the temp dir (its name: `squash-ticket`'s docstring; `--local-green`'s too, through `workflow.tee`), prints its last 40 lines on failure and names it; a log it can't write stops the check and says so. Tests: `test_squash_ticket.py` `CheckLog`, `test_workflow_tee.py`. That every gate (`squash-ticket`, `merge-pr`, `scripts/check`) is run into a file, never through `tail` or `head`: code `docs/agents/git-workflow.md` › Waiting on CI (#127; moved there by spec #134, #135), which full `orchestrating.md` › Squashing into the spec branch points to; doc only.

### A spec run keeps a Spec log: one marked comment on the spec issue, replaced after every step and squash, read first on resume
- **Why:** The orchestrator's state (squash order, what's squashed, which implementers run where, what's next) lived only in its context; compaction loses it, and a `/clear` or a new day left the next session to rebuild it. `gh issue comment --edit-last` edits the user's newest comment, which may be a hand-back, so the Spec log is found by its marker.
- **Origin:** `docs/research/long-running-harnesses.md` (the article's state file, `claude-progress.txt`); spec #54 (claude-starter #59); why a comment, not a file: ADR 0004.
- **Enforced:** full `scripts/spec-log` (finds the comment whose first line is `<!-- spec-log -->`, replaces only it, refuses an issue without the `spec` label, re-lists before retrying a failed create); tests: `test_spec_log.py`. When to write and read it: full `docs/agents/spec-workflow.md` › Spec log, pointed to by the `implement-spec` patch (0005); doc only.

### The Spec log records measured usage and time per subagent; cost figures and ticket sizes come from it
- **Why:** The cost figures in user `CLAUDE.md` › Waiting came from about three runs, and the ticket-size limit was a guess, so the usage gate's projections and the slicing rules rested on estimates. The research's recommendation 15 is to measure, not estimate (`docs/research/process-patterns-evidence.md`, section 9). Spec #170's ten tickets took about 7¼ hours with no record of where the time went; a row per subagent and squash, with its start, end and the window's used percentage before and after, shows each ticket's build, review, fixes and squash. Other agents share the window, so each difference is an upper bound.
- **Origin:** claude-starter spec #171 (#186).
- **Enforced:** full `scripts/spec-log --usage` (adds and completes the `## Usage` table's rows; a `--body-file` rewrite always keeps the live table; a rerun `before` adds no row; an unreadable figure is `?` and never blocks), tests: `test_spec_log.py` (`UsageBefore`, `UsageAfter`, `UsageUnreadable`, `UsageArguments`, `UsageGhFailures`, `FullRewriteKeepsUsage`, `UsageReviewFixes`, `UsageRobustness`). When to record and the final update's time against the aim: full `docs/agents/spec-workflow.md` › Spec log; doc only.

### A predecessor shares a hunk, a helper or a fake, not just a file
- **Why:** Spec #76's coverage map made every ticket the predecessor of the next only because each appended to `LESSONS.md`: 11 serial rounds of merge, check, CI and squash, about 20 minutes on the critical path, and only 3 of the 12 merges conflicted. `squash-ticket` checks the squashed result, so separate entries in one file need no order; a conflict goes back to the implementer.
- **Origin:** spec #76's retro, recorded on claude-starter#83 (claude-starter#93).
- **Enforced:** full `docs/agents/orchestrating.md` › Starting a spec (two tickets share a hunk when their texts name the same section, function, helper or fake to edit). Doc only.

### A ticket with a predecessor starts only after that predecessor is squashed in, from the spec tip it left; a ticket branch merges the spec tip only when its own squash conflicts
- **Why:** In bean-gpt spec #84 tickets built ahead of their turn merged the spec branch after every squash: #92 merged five times and #91 three, each with a full check and two CI runs. In claude-starter spec #104 implementers with no predecessor merged again each time a sibling landed: #106 merged three times, each followed by a 3-minute check, about 12 minutes on the critical path. `squash-ticket` merges and checks the squashed result anyway, and sends a conflict back. In bean-gpt spec #59 implementers pushed and ran CI before their predecessor landed, then merged it and ran CI again: an extra Linux and Windows round per ticket. Merging the tip before the predecessor lands is a second merge for the same reason (`spec-workflow.md` › Keeping branches current).
- **Origin:** retro of Clutchison/bean-gpt#84; retro of claude-starter spec #104, #106 (spec #116, #127); retro of Clutchison/bean-gpt#59, recorded in Clutchison/bean-gpt#63 (Clutchison/bean-gpt#55 and #52), lesson claude-starter#83 (claude-starter#93); start after the predecessor's squash, claude-starter spec #171 (#185).
- **Enforced:** full `docs/agents/orchestrating.md` › Starting a spec (a ticket with a predecessor is not startable until it is squashed in) and › Squashing into the spec branch (after each squash, start the tickets whose predecessor landed); `docs/agents/building-a-ticket.md` › Building a ticket (the merge rule, its one home), which `implementer-brief.md` step 8 points to; `spec-workflow.md` step 4 (a frontier ticket). Doc only.

### An implementer's base is green when the newest CI run on the spec tip's exact SHA passed or is still running
- **Why:** In claude-starter spec #104 all seven implementers ran the base check on a SHA that CI had already passed. Any event counts, since on a spec branch CI often runs only as the draft PR's `pull_request` runs; with no passed run on that SHA, `scripts/check` runs as before.
- **Origin:** retro of claude-starter spec #104 (spec #116, #127); a run still in progress counts since claude-starter spec #171 (#185), because `squash-ticket` checked the squashed result before pushing it.
- **Enforced:** full `docs/agents/implementer-brief.md` step 4 (`gh run list --commit <sha> --workflow <workflow>`). Doc only.

### Before the hand-back, an implementer checks every sentence it added against its tip and takes each count from a command
- **Why:** In claude-starter spec #104 all three code tickets had a sentence the tip didn't bear out, in a doc, a docstring or the hand-back: "27 tests" when there were 26, limits said to be "documented" that weren't, a refusal hint that said "on main". Patch 0019 made it a hard review finding, but no implementer step asked for the check, so each was caught only by the reviewer.
- **Origin:** retro of claude-starter spec #104 (spec #116, #127).
- **Enforced:** full `docs/agents/implementer-brief.md` step 11 (doc only); the reviewer's side: core skill patch 0019.

### A fix list waiting on a question to the user starts on the items that don't depend on the answer
- **Why:** In bean-gpt spec #84 the whole-spec fix list waited about 5 hours overnight on one question to the user, though 11 of its 13 items didn't depend on the answer.
- **Origin:** retro of Clutchison/bean-gpt#84 (claude-starter spec #116, #127).
- **Enforced:** full `docs/agents/orchestrating.md` › Review before the PR to `main`. Doc only.

### A fix round that adds a helper, fixture, test base or public option gets the Standards reviewer before the squash
- **Why:** In claude-starter spec #104 fixes from a review round were never reviewed for Standards, and the whole-spec review reworked them a second time: a shared test base given a class-state option, and a test fixture that copied the base.
- **Origin:** retro of claude-starter spec #104 (spec #116, #127).
- **Enforced:** full `docs/agents/orchestrating.md` › Squashing into the spec branch. Doc only.

### A ticket that starts a process, reads a pipe, waits against a deadline, calls an outside service or writes a cache that lets a later gate skip names its failure paths as criteria
- **Why:** In claude-starter spec #116 the three tickets that built process and timing code (`tee` in squash-ticket, the green stamp, `scripts/ci-run`) took about five hours and three or four review rounds each, while the prose tickets took about 40 minutes. Every Correctness finding in those rounds was one of a small set of failure paths no ticket had named: a child holding the pipe, a closed reader, Ctrl-C, a deadline, an outside call's failure, a second run, an input the cache key left out.
- **Origin:** retro of claude-starter spec #116 (PR #130) → spec #134 (claude-starter#137).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### A ticket that saves state the user relies on names what the user sees when the save fails, as a criterion
- **Why:** In Clutchison/bean-gpt spec #112, bean-gpt #115 took three fix rounds. One finding was failed-save behaviour no ticket named, so it waited on the user's decision at review time, and its fix needed a Standards re-review of its own.
- **Origin:** triage of Clutchison/bean-gpt#121, item 4 (claude-starter#148) → spec #151.
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets. Doc only.

### Each fix-list item states the invariant its fix must keep, and the fixer tests it, over the whole kind for an invariant over every input of a kind
- **Why:** In claude-starter spec #116 the three process and timing tickets took three or four review rounds each. Fix lists said how to fix a bug but not what the fix had to keep working, and the whole-spec fix round added two regressions of its own (one: `tee` dropped queued output under a slow reader). In spec #172 all three third review rounds came from a rule over every input of a kind tested only on the inputs a reviewer had named, so such an invariant, and a ticket criterion like it, is tested over the kind: generated values, a differential run against the old code, or the source's own list.
- **Origin:** retro of claude-starter spec #116 (PR #130) → spec #134 (claude-starter#137); retro of spec #172 → spec #199 (#202).
- **Enforced:** full `docs/agents/orchestrating.md` › Review before the PR to `main` and `docs/agents/writing-tickets.md` › Writing tickets; this repo's `CODING_STANDARDS.md` › Tests. Doc only.

### A ticket lands after one fix round: a new bug in that round's fixes becomes a Follow-up ticket, and a round the user is asked about starts while asking
- **Why:** In claude-starter spec #116 the process and timing tickets took three or four review rounds each, and each round's fixes brought new findings; nothing said when to stop sending rounds. In spec #172 the rounds that fixed the previous round's own bugs, and the waits on the user before a third round, held back every ticket that depended on them: about 3 h 55 min of the chain, of which this rule with starting while asking would have saved about 2½ hours. A Safety finding still gets its round, and every Follow-up ticket lands before the whole-spec review, so nothing reaches `main` unfixed.
- **Origin:** retro of claude-starter spec #116 (PR #130) → spec #134 (claude-starter#137); retro of spec #172 → spec #199 (#202).
- **Enforced:** full `docs/agents/orchestrating.md` › Squashing into the spec branch, › Review before the PR to `main` and › Retro (incident 2); `docs/agents/spec-workflow.md` step 6. Doc only.

### A ticket that reads shell command lines, SQL or a tool's options states its threat model and the forms it reads
- **Why:** In claude-starter spec #172 the reviewers of the shell, SQL and option readers had no stated scope, so every new input form they found was Blocking and cost a fix round. A form outside the stated scope is now Deferred unless it lets an in-scope command through.
- **Origin:** retro of claude-starter spec #172 → spec #199 (#202).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets; `docs/agents/orchestrating.md` › Squashing into the spec branch (the reviewer's labels). Doc only.

### A fix round lands as one commit
- **Why:** Each commit pays for a check through the pre-commit hook. In claude-starter spec #172 a fix round committed in three parts took about 28 minutes more than one commit would have, and `squash-ticket` squashes the branch anyway.
- **Origin:** retro of claude-starter spec #172 → spec #199 (#202).
- **Enforced:** full `docs/agents/building-a-ticket.md` › Building a ticket. Doc only.

### Before a review finding changes a spec decision, check the new rule against every reader of the state it touches
- **Why:** In claude-starter spec #116 the three process and timing tickets took three or four review rounds each, and the green stamp's rule changed in review (#120): some steps read only tracked files and others read the disk, so with an untracked file present a commit could skip a check that would fail. A rule checked only against the finding in hand leaves the next reader to the next round.
- **Origin:** retro of claude-starter spec #116 (PR #130) → spec #134 (claude-starter#137).
- **Enforced:** full `docs/agents/orchestrating.md` › Planning a spec (the bullet on decisions that change the spec body). Doc only.

### A Correctness review of process, timing or outside-call code runs its scenarios, on the session's model
- **Why:** In claude-starter spec #116 the three process and timing tickets took three or four review rounds each, and the bugs that cost those rounds were hangs and lost output (a closed reader, a slow reader, a child holding the pipe), which show when the code runs and which reading the diff missed round after round. A cheaper reviewer would miss the bugs that cost the most rounds.
- **Origin:** retro of claude-starter spec #116 (PR #130) → spec #134 (claude-starter#137).
- **Enforced:** full `docs/agents/orchestrating.md` › Squashing into the spec branch (the per-ticket review bullet puts the Correctness reviewer on the session's model). Doc only.

### A lesson that needs a new script with process or timing behaviour goes in a spec of its own
- **Why:** In claude-starter spec #116 the prose tickets were done in about 40 minutes, while its three process and timing tickets took about five hours and three or four review rounds each; in one spec, the hard code held up the rules that could land at once.
- **Origin:** retro of claude-starter spec #116 (PR #130) → spec #134 (claude-starter#137).
- **Enforced:** full `docs/agents/orchestrating.md` › Retro. Doc only.

### Before a ticket is squashed, each comment it turned down or deferred is filed as its own issue
- **Why:** A finding left only on a ticket is lost when the ticket closes: #73's kebab-case rule was declined there and lost when #73 closed, until spec #76's retro filed it again as #87.
- **Origin:** spec #76's retro, #73 → #87 (claude-starter#93).
- **Enforced:** full `docs/agents/orchestrating.md` › Squashing into the spec branch. Doc only.

### A lesson matching a ticket of an open spec is filed as a new issue, not a comment
- **Why:** A comment from another project's retro widened #67 seven minutes after its implementer started, so the ticket changed under the build. A new `lesson` issue linking the ticket waits for the next spec.
- **Origin:** spec #76's retro, #67 (claude-starter#93).
- **Enforced:** core skill patch 0010 (`retro` step 5, the rule's home: the match's parent from `gh issue view <n> --json parent`, then that parent's labels from `gh issue view <parent> --json labels`); code `retro-for-spec` points there; `check.d/20-skill-patches` proves 0010 applies. Doc only.

### The coverage map quotes every Solution and Implementation Decision sentence verbatim, and a criterion covers its story's whole subject; a ticket allowing less records it under "Decisions made while slicing"
- **Why:** Three spec sentences were weakened while slicing. The map paraphrased them, so the weakening was invisible until the whole-spec review. In bean-gpt spec #84 the coverage map narrowed a story's "no development run" to "no driven run", and nobody saw it until the whole-spec review.
- **Origin:** Clutchison/swantisserie#999 retro (spec #104, #109); retro of Clutchison/bean-gpt#84; claude-starter spec #116 (#122).
- **Enforced:** full `docs/agents/writing-tickets.md` › Writing tickets (the coverage-map bullet). Doc only.

### The per-ticket Spec reviewer is given that ticket's coverage-map rows
- **Why:** Per-ticket Spec reviews judged against the ticket, so a spec sentence the ticket had weakened passed them; only the whole-spec review caught it.
- **Origin:** Clutchison/swantisserie#999 retro (spec #104, #109).
- **Enforced:** full `docs/agents/orchestrating.md` › Squashing into the spec branch. Doc only.

### Existing issues become tickets as sub-issues with a `Ticket-ready` comment, then the coverage map
- **Why:** In spec Clutchison/bean-gpt#59 the tickets were existing issues and grilling stopped before Slice; nothing said how an existing issue becomes a ticket, so the orchestrator improvised it.
- **Origin:** retro of Clutchison/bean-gpt#59, recorded in Clutchison/bean-gpt#63, lesson claude-starter#80 (claude-starter#93).
- **Enforced:** full `docs/agents/spec-workflow.md` step 3 (**Slice**); core skill patch 0005 (`implement-spec` step 1's done criterion points there); `check.d/26-doc-pointers` checks that pointer, `check.d/20-skill-patches` proves 0005 applies. Doc only.

### Parallel orchestrators keep their worktrees until their PR merges; implementers get distinct scratch names
- **Why:** A pruned orchestrator worktree could not be resumed; shared scratch names clobbered each other.
- **Origin:** swantisserie a-1 memory `multi-spec-runs.md`; poker-coach `implementer-brief.md`.
- **Enforced:** code `catch_up.py` keeps unmerged worktrees; names: doc only.

### The orchestrator arms a `Monitor` heartbeat on each implementer before waiting on it, and never waits on its report alone
- **Why:** In Clutchison/bean-gpt spec #112, the implementer of Clutchison/bean-gpt#116 committed and stopped before pushing to ask a question. The harness held its report though nothing ran, nothing watched the branch, and about 11.5 hours passed until the user asked. One message resumed it.
- **Origin:** triage of Clutchison/bean-gpt#121, item 1 (claude-starter#146) → spec #151.
- **Enforced:** full `docs/agents/orchestrating.md` › Starting a spec. Doc only.

### An implementer sends a decision question to the orchestrator when it arises and goes on with the rest; the orchestrator answers it as it arrives
- **Why:** An implementer wrote its question into its final report, so the question reached the orchestrator only when the implementer ended, which may be never; one answer would have unblocked it. The incident is told under "The orchestrator arms a `Monitor` heartbeat on each implementer" above. "A fix list waiting on a question to the user starts on the items that don't depend on the answer" is the same habit, applied to the orchestrator's fix list.
- **Origin:** triage of Clutchison/bean-gpt#121, item 5 (claude-starter#149) → spec #151.
- **Enforced:** full `docs/agents/implementer-brief.md` › Steps; full `docs/agents/orchestrating.md` › Starting a spec. Doc only.

### Out of Scope "don't change X" means X's behaviour; a comment in X the spec makes false is in scope
- **Why:** Spec Clutchison/bean-gpt#59 said `one-at-a-time.ts` "is not changed"; Clutchison/bean-gpt#55 removed a caller its doc comment named, and the comment went stale. Three per-ticket reviews missed it; the spec-wide review caught it, at the cost of a fixer, a CI round and a squash.
- **Origin:** retro of bean-gpt spec #59 (Clutchison/bean-gpt#63, filed by Clutchison/bean-gpt#68) → claude-starter#79; spec #88 (claude-starter#95).
- **Enforced:** core skill patch 0022 (`to-spec`, Out of Scope), applied by code `check.d/20-skill-patches` and kept in sync by `check.d/83-self-hosted-in-sync`; the rule itself is doc only.

### Lessons that would help every project go back to the starter
- **Why:** Lessons learned in one repo never reached the others; this file had to be assembled by hand.
- **Origin:** claude-starter design session.
- **Enforced:** core skill patch `retro` (files a `lesson` issue on claude-starter).

### Search the starter's open issues before filing a lesson; comment on a match
- **Why:** A duplicate splits the evidence across two issues, and the fix gets prioritised on half of it.
- **Origin:** bean-gpt#16: claude-starter#25 duplicated #2, and its `dist/` comment duplicated #3 (claude-starter#30).
- **Enforced:** core skill patch `retro` (step 5); code `retro-for-spec` skill points there. Doc only.

### The Starter works under its own rules, tools and skills (a Self-hosted Starter)
- **Why:** Spec #41 ran on a stale, unpatched skill copy from a parent folder, so none of the Starter's own skill patches applied, and its PR skipped `merge-pr`.
- **Origin:** claude-starter spec #45, after spec #41 (PR #42).
- **Enforced:** check step `83-self-hosted-in-sync` (`bin/starter update --check`: root copies match `template/`); the ruleset (`.github/ruleset.json`, applied by `scripts/apply-ruleset`); user `CLAUDE.md` (a session starts inside the repo it works on).

### The brief lists every Required read; a read off the list is a review finding
- **Why:** A longer read lowers adherence (the evidence is under "Agent docs are split by role", below). The brief told an implementer to read whole docs in passing, in step 5, so nobody could say what an implementer read or count it (`docs/research/process-patterns-evidence.md`, section 1, recommendation 5).
- **Origin:** claude-starter spec #170 (#176).
- **Enforced:** full `docs/agents/implementer-brief.md` › Required reads (one list; every other mention is a pointer by doc and heading); the reviewers' finding in `docs/agents/orchestrating.md` › Review before the PR to `main`. Doc only.

### Agent docs are split by role; an agent reads only its role's doc
- **Why:** Instruction-following drops as instructions pile up (IFScale: the best frontier models reached 68% at 500 instructions), reasoning degrades with input length far below the context limit (Levy 2024), and Claude Code's docs say a longer `CLAUDE.md` reduces adherence. An implementer was told to read all 4,874 words of the one implementing doc, by the research's count, of which only "Building a ticket" (586 words) was its own job (`docs/research/process-patterns-evidence.md`, section 1).
- **Origin:** claude-starter spec #170 (#175).
- **Enforced:** full `docs/agents/writing-tickets.md` (the orchestrator, when it slices), `docs/agents/building-a-ticket.md` (the implementer) and `docs/agents/orchestrating.md` (the orchestrator), which replace the one implementing doc; `tests/test_agent_docs.py` pins each doc's `## ` sections, run by `80-starter-tests`. That each agent reads only its own: doc only.

### A check caps what agents must read: 2,500 Starter-owned words, 7,000 in all, 200 lines per `CLAUDE.md`
- **Why:** Instruction-following drops as instructions pile up (IFScale: the best frontier models reached 68% at 500 instructions), reasoning accuracy drops with input length far below the context limit (Levy 2024: from 0.92 to 0.68 by 3,000 tokens), and Claude Code's memory docs say a longer `CLAUDE.md` reduces adherence and set a target of under 200 lines per file (`docs/research/process-patterns-evidence.md`, section 1). Spec #170 cut the implementer's Starter-owned read from 2,919 words to 2,430; without a cap, each lesson added grows it back.
- **Origin:** claude-starter spec #170 (#182).
- **Enforced:** code `check.d/27-read-cap` (what it counts, the settings in the owned `.claude/checks/read-cap.json`, and its known limits: its docstring), tested in `scripts/tests/test_read_cap.py`, `scripts/tests/test_check.py` (`GreenStamp`, the user layer's file in the stamp) and `tests/test_read_cap_builds.py`.

### Each retro proposes retiring doc-only lessons in the sections it touches; the user decides
- **Why:** Lessons were added and never retired: `LESSONS.md` grew from 38 lessons to 174 in 13 days with no pruning step, while instruction-following drops as instructions pile up. The research's first recommendation is to stop adding rules without retiring any (`docs/research/process-patterns-evidence.md`, rows 35 and 37, recommendation 1).
- **Origin:** claude-starter spec #170 (#178).
- **Enforced:** code `retro-for-spec` skill, step 4 (each section a row changes, its doc-only lessons, keep, merge or retire; the table's kind column); full `docs/agents/orchestrating.md` → Retro (an accepted retirement lands as a Retired lesson). Doc only.

### A retro is required only after an incident (the five triggers); otherwise a two-line check-in
- **Why:** A retro ran after every spec whatever happened, and each one produced a spec of new rules, while research on retrospectives finds little evidence that per-spec retros improve outcomes. Google SRE writes postmortems only on triggers and counts their cost (`docs/research/process-patterns-evidence.md`, section 7, recommendation 9). The triggers are listed exactly so the orchestrator never judges whether one is due; a smooth spec still leaves a two-line check-in (what surprised it, and a rule to retire or none), so small lessons aren't lost. Trigger 5 counts only the whole-spec review's own items, since the fix list also carries the Deferred findings.
- **Origin:** claude-starter spec #171 (#186, which took in #187).
- **Enforced:** full `docs/agents/orchestrating.md` › Retro (the five triggers, the check-in, the exceptions) and `docs/agents/spec-workflow.md` step 8 and › Spec log (the trigger record). Doc only.

## Editing

### Read whole files only where you will edit them
- **Why:** Token waste reading files end to end for context.
- **Origin:** swantisserie `27920fd` (ST-241 retro, #249).
- **Enforced:** core skill patch `implement`.

### The Layer contract lives in `docs/agents/layer-contract.md`, behind one pointer in `CLAUDE.md`
- **Why:** `CLAUDE.md` loads into every agent's context on every turn, and the Layer contract (about half the file) bears only on edits to `template/`, `bin/` or `scripts/`. One pointer naming those three paths keeps the always-loaded file small and still reaches every agent that needs the contract.
- **Origin:** claude-starter spec #104 (its retro); spec #116 (claude-starter#128).
- **Enforced:** this repo's `CLAUDE.md` › Working here (**Editing `template/`, `bin/` or `scripts/`**). Doc only.

## Data, publishing, the machine (user layer)

### Production data is untouchable; destructive tooling reads its own env var and refuses non-local hosts
- **Origin:** swantisserie triage memory `never-wipe-prod-data.md` (#307, 2026-11-04); `local-dev-database.md`.
- **Enforced:** code `data_guardrails.py` (blocks a listed destructive operation, run by a database client or in a heredoc on its command line, when the call also mentions `DATABASE_URL` or names a host that isn't local), tested in `.claude/hooks/tests/test_data_guardrails.py`; user `CLAUDE.md` › Data and publishing for what its docstring says it can't see.

### A development run uses a fake and its own data folder by default; only the packaged or production build reaches the user's real account
- **Why:** In bean-gpt spec #84 a development run could reach the user's real Google calendar: the fake was an opt-in switch, and only the whole-spec review caught it.
- **Origin:** retro of bean-gpt spec #84 (Clutchison/bean-gpt#84) → spec #116 (claude-starter#116).
- **Enforced:** user `CLAUDE.md` › Data and publishing, beside the production-data rule it extends. Doc only.

### Connector writes go to a sandbox and are confirmed first
- **Origin:** claude-research memory `google-calendar-ground-rules.md`.
- **Enforced:** user `CLAUDE.md`. Doc only.

### A fresh worktree's env is local-only, written by setup; never a copy of the main checkout's
- **Why:** A fresh worktree has no env file, and copying the main checkout's would point the worktree at production data.
- **Origin:** retro of swantisserie spec #999 (Clutchison/swantisserie#999) → spec #104 (claude-starter#111).
- **Enforced:** code `data_guardrails.py` (blocks a `cp`, `mv`, `ln`, `install` or `rsync` of an env file from outside a worktree into it, and a Write or Edit of one inside it), tested in `.claude/hooks/tests/test_data_guardrails.py`; user `CLAUDE.md` › Data and publishing for what its docstring says it can't see.

### Check a third-party content source before scaffolding a project around it
- **Why:** horse-whisperer was scaffolded, glossaried, then found DOA: `nodownload` video, no transcripts, viewing analytics.
- **Origin:** horse-whisperer session 2026-11-27.
- **Enforced:** user `new-project` skill step 2; user `CLAUDE.md`.

### Every wait is bounded: `timeout 580 gh run watch --exit-status`, rerun on 124
- **Why:** A wait with no bound never ends when the watched run hangs. The bound was first set by a 10-minute cap on one Bash call; the harness now moves a call to the background at 180 s instead (next entry), and the bound stays so a stuck wait ends in 124 and a rerun.
- **Origin:** poker-coach `docs/agents/implementer-brief.md`; reason restated by spec #134 (#135).
- **Enforced:** code `merge-pr`, full `ci-run` (each bounds its own wait); code `docs/agents/git-workflow.md` › Waiting without ci-run; user `CLAUDE.md` › Waiting.

### A gate that can take longer than 180 s runs in the background, its output in a file, and the agent acts on the completion notice; a gate it started is never polled
- **Why:** The rules described a 10-minute foreground Bash cap, but the harness moves a foreground call to the background after 180 s. Around that gap, spec #116's agents wrote 172 polling loops (`until grep`, `pgrep`, `tail --pid`, `sleep` loops), spending tokens and minutes on every pass; one matched its own command line and never ended.
- **Origin:** spec #116 (PR #130), retro → spec #134 (#135).
- **Enforced:** code `docs/agents/git-workflow.md` › Waiting on CI (the one home; full `implementer-brief.md` steps 9 and 10 point to it); user `CLAUDE.md` › Waiting keeps one sentence. Doc only.

### Before any wait longer than 5 minutes, the orchestrator says what it is waiting on and when it expects the wait to end
- **Why:** The user asked three times whether a spec run had stalled. Each time it was in a long, unannounced wait.
- **Origin:** Clutchison/swantisserie#999 retro (spec #104, #109).
- **Enforced:** full `docs/agents/spec-workflow.md` › Steps. Doc only.

### Usage gate: no new work at ≥90% of the five-hour limit
- **Origin:** swantisserie a-1 memory `usage-gate.md` (2026-11-15).
- **Enforced:** user `CLAUDE.md`; reads `~/.claude/statusline-input.json`. The usage-gate hook denies the `Agent` tool at 90% or more (next entry).

### A user-layer `PreToolUse` hook on the `Agent` tool enforces the usage gate: it denies at ≥90% while the window is open, from 80% denies a subagent whose prompt states no projected cost or one that would reach 90%, and never blocks when it can't read usage
- **Why:** Spec #116 started six implementers at 74% with no usage read: a gate that is only an instruction is skipped when the agent forgets to read the file. A broken status line must never block work, so a missing or unreadable file allows the call with a note. From 80% the hook first left only a reminder, which reached the agent after the subagent had started, so the "+10" rule stayed prose an agent could skip. Spec #171 (Q19 of its grilling) made the band a gate: the agent writes the cost it projects as a `Projected cost: N%` line in the subagent's prompt, and the hook denies the start unless used plus N stays under 90. Subagents started together are each checked against the same used percentage, so each carries the whole batch's cost as N, and a batch whose total would reach 90 is denied in full; `retro-for-spec` writes the cost its caller passed in each of its two halves.
- **Origin:** retro of spec #116 → spec #134 (claude-starter#136); the 80% band: spec #171 (claude-starter#183).
- **Enforced:** the usage-gate hook (`user/hooks/usage-gate`, linked by `user/install`, registered by the user in `~/.claude/settings.json` as `user/README.md` shows), `tests/test_usage_gate.py`.

### Estimated costs: a small ticket with reviews 2–4% of the window, a large one 12–15%, the whole-spec review and fix 10–15%, a retro 5%
- **Why:** Spec Clutchison/bean-gpt#59's run started at 85%, under the 90% gate, and crossed 90% within 6 minutes. The gate checks only the start, not what the run it allows will spend. The old flat estimate (four tickets, about 10%) hid how much cost varies with ticket size: bean-gpt spec #84 used about 12–15% per ticket with reviews, and claude-starter spec #104's seven small tickets used about 19% together, its whole-spec review and fix about 10%, its retro about 5%.
- **Origin:** retro of bean-gpt spec #59 (Clutchison/bean-gpt#63, filed by Clutchison/bean-gpt#68) → claude-starter#86; spec #88 (claude-starter#95). Ranges: retro of bean-gpt spec #84 (Clutchison/bean-gpt#84) → spec #116 (claude-starter#116); claude-starter spec #104 (PR #113) → spec #116.
- **Enforced:** user `CLAUDE.md` › Waiting; when the estimates are rewritten: full `orchestrating.md` › Retro. Doc only.

### From 80%, a subagent starts only when its stated projected cost keeps usage under 90%
- **Why:** In bean-gpt spec #84 two implementers started at 86–87% pushed usage to 94%, and the run stalled mid-ticket until a scheduled resume.
- **Origin:** retro of bean-gpt spec #84 (Clutchison/bean-gpt#84) → spec #116 (claude-starter#116); enforced by the hook from spec #171 (claude-starter#183).
- **Enforced:** the usage-gate hook (`user/hooks/usage-gate`), `tests/test_usage_gate.py`. Writing the line: user `CLAUDE.md` › Waiting.

### A run paused at the usage gate resumes on its own at the window's reset plus 60 s, from the Spec log
- **Why:** In spec #116 nothing resumed the run when the five-hour window reset after its pause at the gate, so it sat idle for 1 h 36 m until the user noticed and typed "continue". A background `sleep` until `resets_at` (in the same status file as the used percentage) wakes the agent without polling.
- **Origin:** spec #116 (PR #130), retro → spec #134 (#135).
- **Enforced:** user `CLAUDE.md` › Waiting. Doc only.

### Before a spec's first batch, the orchestrator adds up its cost and starts only what fits
- **Why:** Spec #116 started six implementers at 74% usage with no usage read, and its twelve tickets could never fit in the window. The gate checks each start, not whether the whole run fits, so the run stalled halfway.
- **Origin:** spec #116 (PR #130), retro → spec #134 (#135).
- **Enforced:** full `docs/agents/orchestrating.md` › Starting a spec, using the estimated costs in user `CLAUDE.md` › Waiting. Doc only.

### Cap test workers; recognise and recover from earlyoom kills
- **Why:** Uncapped vitest started 23 workers (~9 GB); two agents running suites triggered earlyoom.
- **Origin:** `swantisserie/CLAUDE.md`. The old CLI-flag form (`--maxWorkers=4`) was superseded by config in a-1 (`ng test` rejects the flag).
- **Enforced:** typescript `vitest.config.ts` (`maxWorkers`); code `scripts/lib/parallel_tests.py` (`WORKERS`, the Python test steps); user `CLAUDE.md`.

### A socket-heavy suite runs under a machine-wide `flock`, taken by the project's check step
- **Why:** Two api suites at once ran the machine out of ephemeral ports; the only fix was a lock every agent had to remember. Taken by the check step, the lock holds without anyone remembering it.
- **Origin:** retro of swantisserie spec #999 (Clutchison/swantisserie#999) → spec #104 (claude-starter#111).
- **Enforced:** user `CLAUDE.md` › This machine. Doc only.

## Working with the user

### Every line for the user about another repo, a file or their setup is checked with a read-only command first; a reviewer's claim is a lead, not a fact
- **Why:** In claude-starter spec #104 a reviewer's claim ("swantisserie keeps its old `prefixes`, so it keeps the old defaults") reached the Spec log, the PR body and the final summary unchecked. That repo's settings file sets only `allow`; a `cat` would have shown it.
- **Origin:** claude-starter spec #104 (PR #113) → spec #116 (claude-starter#116).
- **Enforced:** user `CLAUDE.md` › Hand-offs. Doc only.

### A step for the user never writes over a file they have: it writes a new path, and the old file goes once the new one is proven; a step that needs a secret first says where its copies live
- **Why:** In bean-gpt spec #84 a step handed to the user overwrote their only copy of a file that held a secret, and the user learned where the secret's copies were only after the step had destroyed one. A safe path came only after the user asked.
- **Origin:** retro of bean-gpt spec #84 (Clutchison/bean-gpt#84) → spec #116 (claude-starter#116), both halves.
- **Enforced:** user `CLAUDE.md` › Hand-offs. Doc only.

### Every grilling question carries a recommendation worded so "yes" accepts it
- **Why:** The user accepts most recommendations and engages on exceptions.
- **Origin:** horse-whisperer and claude-starter sessions.
- **Enforced:** user memory (`grilling-recommended-answers`); the `grilling` skill's format.

## Retired

Each entry here is a **Retired lesson** (`GLOSSARY.md`).

### A ticket that adds a module or a module's responsibility updates the `CLAUDE.md` Layout on its branch
- **Why:** The Layout is how a fresh agent finds the owning module; nobody owned it, so over three tickets it missed new modules and new responsibilities until the spec review.
- **Origin:** over-notes spec #21, spec review item 8 (claude-starter #23).
- **Retired:** 2026-12-15
- **Reason:** It cost a Layout edit on every ticket for no measured benefit: Anthropic's best practices list describing the file layout in `CLAUDE.md` under "What you can stop doing", and repository overviews did not help agents (`docs/research/process-patterns-evidence.md`, row 47 and recommendation 3). The narrower guidance replaces it: the seed `CLAUDE.md`'s **Layout** line names only what a name doesn't show (the module that owns a responsibility its name doesn't suggest, or why something lives where it does), and a project with nothing to say deletes the line (spec #170, claude-starter #173).

### A managed check step's header describes what it covers, not the files it happens to run
- **Why:** `12-script-tests` listed four scripts; a project's own `scripts/tests/test_boundaries.py` ran through it unmentioned, and the managed header was stale where the project could not fix it.
- **Origin:** over-notes spec #14 (#15); starter #13.
- **Retired:** 2026-12-16
- **Reason:** One incident (over-notes #14, fixed in #13), with no recurrence found in `LESSONS.md` or this repo's issues, and no doc carried the rule (spec #170: proposal #179, approved on #170, applied by #181).

### An end-to-end test across a restart waits for the saved state before stopping the app, and polls for a state before reading it
- **Why:** In bean-gpt spec #84 a real-app restart test ran `stop` before the app had saved what the restart reads.
- **Origin:** retro of Clutchison/bean-gpt#84; claude-starter spec #116 (#124, story 35).
- **Retired:** 2026-12-16
- **Reason:** One incident (bean-gpt #84) with no recurrence found; a test that stops the app too early fails where it runs, so the failure shows itself (spec #170: proposal #179, approved on #170, applied by #181).

### A ticket that changes a rule a reviewer enforces also changes the step that produces what is reviewed
- **Why:** In claude-starter spec #104 a ticket changed a rule the reviewer enforces (match removed tests by input) without changing the implementer-brief step that tells the implementer to produce it. Only the whole-spec review caught it.
- **Origin:** retro of claude-starter spec #104; spec #116 (#122).
- **Retired:** 2026-12-16
- **Reason:** One incident (spec #104), caught by the whole-spec review; it applied only to specs that edit reviewer rules, and no recurrence was found (spec #170: proposal #179, approved on #170, applied by #181).

### A ticket that wraps an external tool lists the tool's silent default limits, each with a test-case criterion
- **Why:** jscpd skips files over 1 MB without a word. #65 wrapped it without saying so, so a skipped file would pass green, and only spec #76's whole-spec review asked about it.
- **Origin:** claude-starter spec #76 retro, from #65 (spec #88 story 30, #92).
- **Retired:** 2026-12-16
- **Reason:** One incident (#65, jscpd), caught by the whole-spec review; it applied only to tickets wrapping a tool, and no recurrence was found (spec #170: proposal #179, approved on #170, applied by #181).

### A ticket adding a check step that reads files another step reads runs both on one fixture
- **Why:** `25-glossary-avoid` and `26-doc-pointers` both read `GLOSSARY.md` and disagreed on its avoid lines. No scratch build seeded a glossary, so nothing ran both on one file until review.
- **Origin:** claude-starter spec #76 retro (spec #88 story 28, #92).
- **Retired:** 2026-12-16
- **Reason:** One incident (#76, two check steps on `GLOSSARY.md`); it applied only to new check steps, and no recurrence was found (spec #170: proposal #179, approved on #170, applied by #181).

### An implementer edits `CODING_STANDARDS.md` only to repoint what its change moved; any other change is flagged in the hand-back
- **Why:** In bean-gpt spec #31 an implementer reworded a coding standard to fit its own design, and the reviewer then checked the code against the reworded rule. Standards drift toward whatever the last ticket built unless changes go through the filter in `/coding-standards`.
- **Origin:** bean-gpt spec #31 retro, bean-gpt#40 (story 27) (claude-starter #70).
- **Retired:** 2026-12-16
- **Reason:** One incident (bean-gpt #31) with no recurrence found; a standards edit shows in the diff the reviewers read, and the rule cost every implementer 91 words of reading (spec #170: proposal #179, approved on #170, applied by #181).

### Post a decision comment and run a merge as separate commands
- **Why:** Auto mode blocked `gh pr merge` when combined with a comment in one command.
- **Origin:** swantisserie a-1 memory `multi-spec-runs.md`.
- **Retired:** 2026-12-16
- **Reason:** Auto mode's classifier blocks the chained command itself, so the mistake costs one retry, and implementers never merge (spec #170: proposal #179, approved on #170, applied by #181).

### A spec that ports a project's code files an issue on that project before its PR
- **Why:** Spec #76 ported code from bean-gpt into the starter, and bean-gpt's copies, with the bugs our review fixed, stayed to run beside the managed steps until its retro filed Clutchison/bean-gpt#75 late.
- **Origin:** retro of spec #76 (Clutchison/bean-gpt#75); spec #88 (claude-starter#95).
- **Retired:** 2026-12-16
- **Reason:** One incident (spec #76); porting specs are rare, and the always-loaded `CLAUDE.md` paid for the rule every turn (spec #170: proposal #179, approved on #170, applied by #181).

### Patch with Edit after Read; run formatters only right before committing
- **Why:** Formatter reflow broke later exact-string patches.
- **Origin:** swantisserie memory `patch-with-edit-not-prettier-reflow.md`.
- **Retired:** 2026-12-16
- **Reason:** The Edit tool already refuses a file not Read first; the formatter half was one incident (a swantisserie memory) (spec #170: proposal #179, approved on #170, applied by #181).

### When a domain term collides with a document name, rename the document in speech
- **Example:** say "the project plan", not "the plan", for `PLAN.md`.
- **Origin:** swantisserie memory `project-plan-naming.md`.
- **Retired:** 2026-12-16
- **Reason:** One incident (a swantisserie memory), a naming style, with no recurrence found (spec #170: proposal #179, approved on #170, applied by #181).

### Private folders are gitignored and never sent to external services
- **Origin:** a personal planning repo's `CLAUDE.md`.
- **Retired:** 2026-12-16
- **Reason:** No Starter doc stated it; a project with private folders keeps its own rule (spec #170: proposal #179, approved on #170, applied by #181).

### Data folders hold data only: no tooling in a synced folder, edits on explicit request, formatting and line endings preserved
- **Origin:** obsidian `CLAUDE.md`.
- **Retired:** 2026-12-16
- **Reason:** No Starter doc stated it; the vault project keeps its own rule (spec #170: proposal #179, approved on #170, applied by #181).

### Commits in data/vault projects may skip the ask; code projects ask
- **Origin:** obsidian `CLAUDE.md` (vault changes committed without asking).
- **Retired:** 2026-12-16
- **Reason:** No Starter doc stated it; the vault project keeps its own rule (spec #170: proposal #179, approved on #170, applied by #181).
