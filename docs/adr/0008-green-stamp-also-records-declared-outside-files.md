# The green stamp also records the files outside the checkout that steps declare they read

ADR 0007 made the **Green stamp** the tracked tree alone: the pre-commit hook skips the check for a commit of exactly the tree that passed. Spec #170's read cap (claude-starter#182) counts the user layer's `CLAUDE.md`, which outside the Starter is `~/.claude/CLAUDE.md`, a file no tree id holds. So after a pass, an edit to it that crossed a cap left the stamp valid, and the hook skipped the check on the next commit.

A step that reads a file outside the checkout now declares it in its header, `# reads: outside <path>`, as a step that reads docs declares `# reads: docs`. The stamp holds the tree id and, under it, each declared file's blob id (missing when it can't be hashed). The hook compares both, so an edit to a declared file runs the check again. A pass stamps only while those ids are the ones its run started with. `~/` means the home folder only while `HOME` is an absolute path, and the step resolves `~` the same way. In the Starter itself, where the step reads `user/CLAUDE.md`, the key still hashes `~/.claude/CLAUDE.md`, the user layer's installed link to that file. The user chose this on #170 (https://github.com/Clutchison/claude-starter/issues/170#issuecomment-7765605279).

## Considered Options

- **Keep such a step out of the skip** (the hook runs it even on a stamped tree): the stamp stays the tree alone, but every commit runs the step, and the hook then needs its own way to find and run single steps outside `scripts/check`. Declaring the file keeps one gate and skips nothing that is unchanged.
- **Accept a stale skip** (the stamp stays the tree): only an edit to the user's own file, made between a pass and a commit, goes unchecked, and a CI runner has no such file anyway. But the hook would then skip a check whose input changed since it passed, so a commit could land over a cap the next local run fails.
- **Don't count `~/.claude/CLAUDE.md`** (only `user/CLAUDE.md` in the Starter): the stamp needs no change, but the cap leaves out a file every implementer loads at startup, which the spec counts in the total.
