# Local skill mods are patch files over a pristine upstream copy

Upstream skills (mattpocock/skills) are vendored untouched, and every local mod is a patch file in `.claude/skill-patches/` that `scripts/update-skills` reapplies after each update and `scripts/check` verifies is applied. Before this, each project edited its vendored copy in place: by December 2026 there were four divergent `code-review`s and four `implement`s across repos, mods were "reapplied by hand after an update", and the one repo that planned an upstream branch with a 3-way merge (swantisserie's `update-skills.sh`) never had the branch.

## Considered Options

- **Edit in place, reapply by hand**: what poker-coach and issue_hud did; mods silently dropped on update unless a bespoke check guarded each one.
- **`skills-upstream` branch + 3-way merge**: keeps history, but needs per-repo branch bookkeeping nobody set up, and conflicts surface as merge state rather than as one named mod.
- **Patch files** (chosen): each mod is one reviewable file with its reason in the header; a patch that no longer applies fails loudly by name.
