# `scripts/merge-pr` is the only way into main, enforced by a hook

Merging into main goes through `scripts/merge-pr`, which enables squash auto-merge, waits with a bound, then catches main up and prunes merged worktrees; the `git-guardrails` hook blocks a bare `gh pr merge` on a main-targeted PR, and only the user may authorise a merge into main, never through a subagent. In issue_hud spec #199, "`gh pr merge --auto` and stop" left an agent that was asked to clean up after the merge writing its own wait loop; a single sanctioned waiter removes the improvisation, and the hook turns a doc rule into a check. The ruleset (squash only, strict required `check`, no bypass) means merge-pr must `update-branch` sibling PRs, and when GitHub Actions is unavailable merge-pr's `--local-green` runs `scripts/check` locally and posts the `check` status itself.

## Considered Options

- **`gh pr merge --squash --auto` and stop** (poker-coach): simplest; reopens the #199 failure.
- **Plain merge with hand-written watch loops** (swantisserie): fast for 23 PRs a day, but every agent improvises waiting and the ruleset was disabled.
