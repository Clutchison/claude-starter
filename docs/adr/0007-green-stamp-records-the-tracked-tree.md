# The green stamp records the tracked tree as it stands on disk, and only a clean run writes it

In spec #104 the pre-commit hook re-ran the full check on trees that had just passed it, minutes per commit. Spec #116 added the **Green stamp** (`GLOSSARY.md`) so the hook skips a commit of exactly the tree that passed. Its design changed three times in review (claude-starter#120); this is the one that stands:

- **What it records**: the tree id of the tracked files as they stand on disk, unstaged edits and deletions included: `git add -u` into a copy of the index, then `git write-tree`, so the real index is never written. It lives at `git rev-parse --git-path starter-check-green`, one per worktree. The hook compares it with the tree of the index git hands the hook, so an edit, a newly staged file or a partly staged commit runs the check. ADR 0008 adds the files outside the checkout that steps declare they read; the stamp is no longer the tree id alone.
- **When none is written**: outside a git repo; while any untracked, not-ignored file exists; while an index entry is assume-unchanged or skip-worktree (`git add -u` doesn't see its edits); while the index holds a gitlink (an edit inside a submodule leaves the tree id unchanged); when the tree changed while the steps ran; or after a docs-only run, which runs only the steps that read docs.
- **Who may write it**: only the run started last. Each run writes its token to `starter-check-run` beside the stamp, and a pass stamps only while that token is still its own.

Known limits, as `scripts/check` states them: the tree and the untracked-file test run only at a run's start and end, so a file made and removed mid-run, or a tracked edit made and reverted mid-run, is not seen. Ignored files are never part of the stamp, so a step that reads one is trusted to read the same file at commit time.

## Considered Options

The reasons below come from #120's hand-back comments, which the code doesn't hold, and for 25-glossary-avoid, from its code.

- **Untracked files included in the stamp** (`git add -A` into the copy; #120's first hand-back): a file untracked at the pass gave the stamped tree once `git add -A` staged it, so the hook skipped the check on the commit that added it. Steps that read only tracked files, such as 25-glossary-avoid, had never read that file. Replaced by `git add -u` in the second hand-back.
- **Tracked files only, untracked files ignored** (#120's second hand-back): steps read untracked files from disk (12-script-tests discovers and imports test files, 26-doc-pointers runs `git grep --untracked`, the overlays' linters and test runners read the whole folder), so a pass could depend on a file the commit leaves out, and `git commit -a` after creating one skipped the check. Replaced in the third hand-back by writing no stamp while any untracked, not-ignored file exists.
