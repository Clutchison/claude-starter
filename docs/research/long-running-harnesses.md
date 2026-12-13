# Long-running agent harnesses

Findings from Anthropic's "Effective harnesses for long-running agents" (Justin Young, Anthropic Engineering, 2025-11-26): <https://www.anthropic.com/research/effective-harnesses-for-long-running-agents>. Read in full on 2026-12-13 for spec #54. Quotes are verbatim; the rest is paraphrase. The article links a reference implementation (`anthropics/claude-quickstarts`, `autonomous-coding`), not read here.

## The problem

Long tasks span many context windows, and each new session starts with no memory of the last. Compaction alone is not enough: even Opus 4.5 looping across windows on a high-level prompt ("build a clone of claude.ai") fell short of a production-quality app. Two failure modes:

1. **One-shotting.** The agent tries to build everything at once, runs out of context mid-feature, and leaves the next session a half-built, undocumented feature to reverse-engineer. This happens even with compaction, which doesn't always pass clear instructions on.
2. **Premature victory.** Later in a project, an agent sees progress and declares the job done.

The goal the article sets: each session makes incremental progress and leaves the environment clean, meaning code fit to merge to main (no major bugs, orderly, documented) so the next developer starts a feature without cleaning up first.

## Practices

- **Initializer and coding agent.** The first session uses its own prompt to set up the environment: an `init.sh` that runs the dev server, a `claude-progress.txt` log of what agents have done, and an initial git commit. Every later session is a coding agent making incremental progress. The two differ only in their first user prompt.
- **Progress file plus git history** are "the key insight": together they let a fresh context window understand the state of work quickly.
- **Feature list.** The initializer expands the prompt into a JSON list of every feature (over 200 for the clone), each with a category, a description, user-level steps and `"passes": false`. Coding agents may change only `passes`; the prompt says "It is unacceptable to remove or edit tests because this could lead to missing or buggy functionality." JSON was chosen because the model is less likely to rewrite it than Markdown.
- **One feature per session**, which the article calls critical against doing too much at once.
- **Clean state through git.** Commit with descriptive messages and write a progress summary at the end of each session; git lets the model revert bad changes.
- **Test as a user would.** Claude marked features done after unit tests or `curl` against the dev server while they failed end to end. Prompting it to use browser automation (Puppeteer MCP) and test "as a human user would" "dramatically improved performance". Limits: it cannot see browser-native alert modals, and features relying on them were buggier.
- **Session start routine.** `pwd`; read the git log and progress file; read the feature list and pick the highest-priority unfinished feature; start the server with `init.sh`; run a basic end-to-end test. If the app is broken, fix it before new work, since a new feature "would likely make the problem worse".
- **Session end.** A git commit and a progress update.

| Failure mode | Initializer | Coding agent |
|---|---|---|
| Declares the project done too early | Feature list from the spec | Read the list, pick one feature |
| Leaves bugs or undocumented progress | Git repo and progress file | Read progress and git log, run a basic test first; commit and update progress at the end |
| Marks features done prematurely | Feature list, all failing | Self-verify end to end before marking passing |
| Spends time working out how to run the app | `init.sh` | Start by running `init.sh` |

## Caveats

- "This research demonstrates one possible set of solutions"; open questions remain.
- Untested: whether specialised agents (testing, QA, cleanup) beat one general coding agent.
- Tuned for full-stack web apps; other domains are future work.
- No measured results beyond qualitative statements.

## What the Starter took (spec #54)

| Finding | Starter |
|---|---|
| One feature per session | Already: one ticket per fresh implementer |
| Feature list against premature victory | Already: acceptance criteria, coverage map, hand-back read before squash. The JSON list itself is rejected (`.out-of-scope/json-feature-list.md`) |
| Progress file across windows | **Spec log** for the orchestrator (ADR 0004); `handoff` posts to the issue |
| Smoke test before new work | Baseline `scripts/check` before the first edit |
| Test as a user would | End-to-end evidence rule for user-visible criteria |
| `init.sh` | `## Run` section in a code project's `CLAUDE.md` |
