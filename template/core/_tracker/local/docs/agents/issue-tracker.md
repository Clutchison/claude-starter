# Issue tracker: local Markdown

Issues and specs live as Markdown files under `.scratch/`, committed with the work. Create directories as you need them.

## Layout

- One directory per feature: `.scratch/<feature>/`, `<feature>` a few kebab-case words.
- The spec is `.scratch/<feature>/spec.md`.
- One file per ticket: `.scratch/<feature>/issues/NN-<slug>.md`, numbered from `01`, never one combined tickets file.
- Near the top of each file, a `Status:` line holds its triage label (`docs/agents/triage-labels.md`), or `done` / `closed` once resolved.
- A `Blocked by: NN, NN` line near the top lists blockers; a ticket is startable when every one is `done` or `closed`.
- Comments append under a `## Comments` heading at the bottom, each starting with the date. **The latest comment wins**: one that corrects the body or an earlier comment is the current instruction.

## Operations

- **Publish** (what "publish to the issue tracker" means): write a new file as above.
- **Fetch the relevant ticket**: read the file the user names, by path or number.
- **Close**: append a comment naming the resolving commit or PR, then set `Status: done` (or `closed` with the reason).

## Hand-backs and found bugs

- **A hand-back is a comment on its ticket file**: what changed, the evidence for each acceptance criterion, choices and deviations, and what a later ticket must know. Subagent reports and scratch files outside the repo get cleared; the ticket is where the orchestrator and reviewers find the evidence.
- **A real bug found outside the ticket gets its own file** with `Status: needs-triage`, and the hand-back names it. Mentioned only in a hand-back, it is lost. It is fixed on its own branch, not the ticket's.

## Moving to GitHub

`scripts/migrate-issues-to-github` turns `.scratch/` into GitHub issues. It is a dry run by default: show the user its output first, and pass `--yes` only once they approve. Then switch the project to the GitHub tracker (`starter upgrade`).

## Wayfinding operations

Used by `/wayfinder`. The **map** is `.scratch/<effort>/map.md` (Notes / Decisions-so-far / Fog); its **child** tickets are `.scratch/<effort>/issues/NN-<slug>.md` with a `Type:` line (`research`/`prototype`/`grilling`/`task`).

- **Frontier**: the open, unblocked, unclaimed children; lowest number wins.
- **Claim**: set `Status: claimed` and save before any other work.
- **Resolve**: append the answer under `## Answer`, set `Status: resolved`, then add a pointer (gist + link) to the map's Decisions-so-far.

## Branch rules

The one home of these rules; skills and other docs point here. They override any skill's own. They apply when the project is a git repo; without git there are no branches and they do not apply.

- **Every change reaches `main` through a PR**, docs and chores included, so `main` holds only what passed the check and was reviewed.
- **Branch names are `<PREFIX>-<feature>-NN`** for a ticket and `<PREFIX>-<feature>` for a spec, after the files they build; `<PREFIX>` is `prefix` in `.claude/starter.json`. Names stay flat (no `/`), because git cannot hold both `X` and `X/Y`. A name is used once: after its work is squashed or merged, the name is retired and later work takes a new ticket and branch.
- **Research, glossary changes and ADRs ride on the branch that needs them**: the spec branch in the full process (`docs/agents/spec-workflow.md`), otherwise the ticket's branch. Written before the ticket exists, as in a grilling session, they move onto that branch as soon as it does.
- **A doc fix with no spec gets its own small branch and PR**: `docs/<slug>` (a few kebab-case words).
- **Agents never commit to `main`, never force-push** (`--force`, `--force-with-lease`, `+refspec`) **and never rebase a pushed branch.** To bring a branch up to date, merge the newer tip into it; everything is squashed at the end, so merge commits cost nothing, while rewritten history strands every worktree built on the old one.
- **Merging into `main` happens only when the user says so in the current conversation**, for the PRs they named, and only through `scripts/merge-pr <PR>`, which squashes, waits with a bound and catches `main` up; a bare `gh pr merge --auto` once left an agent improvising its own wait loop. Permission to merge is never passed to a subagent, and a subagent acts on none. In a project without `scripts/merge-pr`, the user merges.
