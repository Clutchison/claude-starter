# Issue tracker: GitHub

Issues and specs live as GitHub issues, worked with the `gh` CLI. `gh` infers the repo from the clone.

## Reading

- **An issue** (what "fetch the relevant ticket" means): `gh issue view <n> --json title,body,comments,labels`.
- **A PR**: `gh pr view <n> --json number,title,body,comments,reviews`; the diff with `gh pr diff <n>`.
- Read as JSON: off a terminal, `--comments` prints the comments without the body.
- **The latest comment wins.** A comment that corrects the body or an earlier comment is the current instruction.
- **List**: `gh issue list --state open --json number,title,labels --jq '[.[] | {number, title, labels: [.labels[].name]}]'`, with `--label` filters.
- A bare `#42` may be an issue or a PR (one number space): try `gh pr view 42`, then `gh issue view 42`.

## Writing

- **Create** (what "publish to the issue tracker" means): `gh issue create --title "..." --body-file <file>`. Before the first create of a session, check `gh repo view --json nameWithOwner` names the user's repo, because in a fork `gh` can default to the upstream parent.
- **Sub-issue**: `gh issue create --parent <parent> ...`, or `gh issue edit <parent> --add-sub-issue <child>`.
- **Blocking**: native issue dependencies. `gh issue create --blocked-by <n>,<n> ...` or `gh issue edit <child> --add-blocked-by <blocker>`. A ticket is startable when every blocker is closed: `gh api repos/{owner}/{repo}/issues/<n> --jq .issue_dependencies_summary.blocked_by` prints `0`.
- **Comment**: `gh issue comment <n> --body-file <file>`. **Labels**: `gh issue edit <n> --add-label ... --remove-label ...`.
- **Close**: comment the reason (naming the resolving commit or PR), then `gh issue close <n>`. On an already-closed issue `gh issue close --comment` drops the comment and still exits 0.
- **A `gh` write that errors may still have landed.** Read it back (the comment list, the state, the body) and retry only once it is confirmed missing.

## Hand-backs and found bugs

- **A hand-back is a comment on its ticket** (`gh issue comment <ticket>`): what changed, the evidence for each acceptance criterion, choices and deviations, and what a later ticket must know. Subagent reports and scratch files get cleared; the ticket is where the orchestrator and reviewers find the evidence.
- **A real bug found outside the ticket is filed**, `gh issue create --label needs-triage`, and the hand-back names the new issue. Mentioned only in a hand-back, it is lost. It is fixed on its own branch, not the ticket's.

## Specs

A spec is a parent issue labelled `spec`; its tickets are sub-issues. A ticket closes when its work lands: a standalone ticket through its PR's `Closes #<n>`, a spec's ticket through `scripts/squash-ticket` (full process). The spec closes through its PR's `Closes #<spec>`.

## PRs as a triage surface

**PRs as a request surface: no.** _(`/triage` reads this flag.)_

## Wayfinding operations

Used by `/wayfinder`. The **map** is one issue labelled `wayfinder:map` holding the Notes / Decisions-so-far / Fog body; its **child** tickets are sub-issues labelled `wayfinder:<research|prototype|grilling|task>`.

- **Frontier**: the map's open sub-issues with no open blocker and no assignee; first in map order wins.
- **Claim**: `gh issue edit <n> --add-assignee @me`, the session's first write.
- **Resolve**: comment the answer, close the child, then add a pointer (gist + link) to the map's Decisions-so-far.

## Branch rules

The one home of these rules; skills and other docs point here. They override any skill's own.

- **Every change reaches `main` through a PR**, docs and chores included, so `main` holds only what passed the check and was reviewed.
- **Branch names are `<PREFIX>-<n>`**, after the issue the branch builds; `<PREFIX>` is `prefix` in `.claude/starter.json`. Names stay flat (never `<PREFIX>-1/2`), because git cannot hold both `X-1` and `X-1/2`. A name is used once: after its work is squashed or merged, the name is retired and later work takes a new issue and branch.
- **Research, glossary changes and ADRs ride on the branch that needs them**: the spec branch in the full process (`docs/agents/spec-workflow.md`), otherwise the ticket's branch. Written before the issue exists, as in a grilling session, they move onto that branch as soon as it does.
- **A doc fix with no spec gets its own small branch and PR**: `<PREFIX>-<n>` when it has an issue, otherwise `docs/<slug>` (a few kebab-case words).
- **Agents never commit to `main`, never force-push** (`--force`, `--force-with-lease`, `+refspec`) **and never rebase a pushed branch.** To bring a branch up to date, merge the newer tip into it; everything is squashed at the end, so merge commits cost nothing, while rewritten history strands every worktree built on the old one.
- **Merging into `main` happens only when the user says so in the current conversation**, for the PRs they named, and only through `scripts/merge-pr <PR>`, which squashes, waits with a bound and catches `main` up; a bare `gh pr merge --auto` once left an agent improvising its own wait loop. Permission to merge is never passed to a subagent, and a subagent acts on none. In a project without `scripts/merge-pr`, the user merges.
