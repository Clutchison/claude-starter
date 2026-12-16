# Every project

Rules for every project on this machine. Why each exists: `~/code/claude-starter/LESSONS.md`. This file is managed in `~/code/claude-starter/user/`; edit it there.

## Data and publishing

- Production data is untouchable. Anything that empties, truncates, migrates, seeds or drops data reads its target from its own env var (never the app's `DATABASE_URL`), writes only to a database it created, and refuses a non-local host. When a decision of the user's would put prod data at risk, keep the guard, say so, and propose the safe alternative.
- A development run of an app that talks to the user's real accounts (calendar, mail, payments) uses a fake and its own data folder by default, reaching the real account only from the packaged or production build.
- Writes through a connector to the user's own accounts (calendar, drive, mail) go to a named sandbox where one exists, and each write is confirmed with the user first.
- A new project that ingests third-party content starts with a feasibility check on one real sample: can the content be fetched, and do the site's terms allow it? Scaffold only after that answer.
- A fresh worktree gets its env from the project's setup: a local-only one (local database and services), never a copy of the main checkout's env file, which can point at production.

## Sessions

- Work on a repo from a session started inside it: skills and settings come from the repo's own `.claude/`, not from a parent folder's.

## Hand-offs

- Results that must outlive the session go somewhere durable (a ticket comment, a committed file). Subagent reports and scratchpad files get cleared.
- Before handing the user a step, run its read-only commands yourself and give them only what needs their hands.
- Every line for the user about another repo, a file or their setup is checked with a read-only command before it reaches them. A reviewer's claim is a lead, not a fact.
- A step for the user that would write over a file they already have writes to a new path; the old file goes only once the new one is proven. A step that needs a secret first says where that secret's copies live.
- Settings files: agents cannot write `.claude/settings.json`; hand the user the exact JSON. After any settings edit, confirm the file still parses.

## Waiting

- A foreground Bash call moves to the background after 180 s, so a gate that can take longer runs with `run_in_background`, its output in a file, and you act on its completion notice, never polling. Each wait is still bounded and repeated: `timeout 580 gh run watch <id> --exit-status`, rerun on exit 124.
- Usage gate: before starting a new batch of subagents or a new spec run, read `rate_limits.five_hour.used_percentage` from `~/.claude/statusline-input.json`. At 90% or more, start nothing new; running work may finish. The usage-gate hook (`~/.claude/hooks/usage-gate`) enforces this once registered in `~/.claude/settings.json` as `~/code/claude-starter/user/README.md` shows; until then only this instruction holds. Measured costs: a small ticket with its reviews about 2–4% of the window, a large one about 12–15%; the whole-spec review and fix about 10–15%; a retro about 5%. They come from about three runs; the retro or check-in of the second spec whose Spec log has a `## Usage` table rewrites them from those two specs' tables.
- From 80%, put a line `Projected cost: N%` in each subagent's prompt, N from the cost figures in this section. Subagents started together each carry the whole batch's total as N, since each is checked against the same used percentage. Pass the projected cost to a skill you invoke that starts subagents. The usage-gate hook enforces this; its docstring has the thresholds.
- Paused at the usage gate with nothing running: start a background `sleep` that ends 60 s after `rate_limits.five_hour.resets_at` (epoch seconds, same file): `s=$(( resets_at + 60 - $(date +%s) )); sleep $(( s > 0 ? s : 0 ))`; tell the user the time it will resume, and when it fires read the Spec log and pick up from it.

## This machine

A WSL2 VM shared by up to four agents, with `earlyoom` killing the largest process when RAM and swap run low.

- Cap test workers in config, around 4 (vitest `maxWorkers`, pytest-xdist `-n 4`); uncapped runners start a worker per core (24 here).
- A command that dies with exit 137/143 or `Killed` and no error of its own was likely earlyoom: confirm with `journalctl -u earlyoom --since "15 min ago" --no-pager | grep -iE "sending|killed"`. Then check `git status` for half-written files, check `free -h`, and rerun smaller (one spec, fewer workers). Killed again with memory free: stop and tell the user.
- earlyoom's config and `.wslconfig` belong to the user; ask rather than change them, and leave other agents' processes alone.
- A test suite that opens thousands of sockets (an api suite) runs under a machine-wide lock, taken by the project's own check step with `flock` on a fixed path under `/tmp`, so two agents' suites queue rather than run out of ephemeral ports, and no agent has to remember the lock. The port settings (`ip_local_port_range`, `tcp_tw_reuse`) belong to the user.

## New projects

Start one with `/new-project`. Projects built from claude-starter keep `.claude/starter.json`; their managed files are fixed upstream in `~/code/claude-starter`, then `bin/starter update`.
