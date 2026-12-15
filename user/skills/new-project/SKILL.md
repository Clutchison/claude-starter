---
name: new-project
description: Create a new project from claude-starter, asking what kind of project it is.
disable-model-invocation: true
---

Build a project from `~/code/claude-starter` with its `bin/starter` tool. The layer contract and every flag: `~/code/claude-starter/docs/agents/layer-contract.md` and `bin/starter --help`.

1. **Ask**, in one AskUserQuestion round, with a recommendation each:
   - **Name** and **directory** (default `~/code/<name>`; it must be empty or absent).
   - **Ticket prefix**: 2–3 capitals from the name (recommend one).
   - **Code or not**: notes, planning and research projects get the core only.
   - **Overlays** (code only): `python`, `typescript`, both, or none.
   - **Process** (code only): `light` (default) or `full` for spec-driven work.
   - **Run** (code only): the **Start** line (the command that starts the app) and the **Smoke test** line (one action a user takes, and what they should see); "n/a" is accepted for either, as for a library or a project with no app yet.
   - **Third-party content**: does the project ingest content it doesn't own (scraping, media, APIs with terms)?

   Done when every answer is settled.

2. **Feasibility first** when it ingests third-party content: fetch one real sample, report whether the content is reachable and what the site's terms allow, and get the user's go-ahead before building anything. A project that is dead on arrival stops here.

3. **Build**: run `~/code/claude-starter/bin/starter new <dir> --project <name> --prefix <PX> [--code] [--overlay ...] [--process full]`, with `--tracker local` when the user does not want a GitHub repo yet, and `--starter-repo <owner>/claude-starter` when claude-starter has a GitHub remote (`git -C ~/code/claude-starter remote get-url origin`). Then, for code projects, replace the two placeholder lines under `## Run` in the new `CLAUDE.md` with the **Start** and **Smoke test** answers, and run `scripts/setup` and `scripts/check` in the new directory. Done when both pass and `## Run` holds no placeholder.

4. **Root commit**: `git add -A && git commit -m "Start <name> from claude-starter"`. This first commit is the one change that cannot go through a PR, because main does not exist yet.

5. **Publishing (code projects with the github tracker)**. Each step below publishes, so ask before each and act only on a yes:
   - `gh repo create <name> --private --source . --push`
   - `scripts/apply-ruleset` to preview, then `scripts/apply-ruleset --yes` (merge settings, the `main` ruleset, and every label in `docs/agents/triage-labels.md`).

   On a no, say the tracker stays `github` but nothing is pushed; `bin/starter upgrade --tracker local` switches to local issues instead.

6. **Report**: the directory, the layers and process, what was published, and the next step (a first issue, or `/grill-with-docs` to start the glossary).
