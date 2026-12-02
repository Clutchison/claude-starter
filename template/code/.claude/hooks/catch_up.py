#!/usr/bin/env python3
"""SessionStart hook (startup|resume|clear|compact): start each session from current
main, without finished worktrees, after PRs merged in GitHub's web UI.

It runs workflow.catch_up(), the same catch-up scripts/merge-pr runs after a merge:
fetch origin; fast-forward main in the main checkout only when it is on main, has no
uncommitted changes to tracked files and origin/main descends from it; then remove each
finished <PREFIX>-* worktree under .claude/worktrees and its branch, keeping (and
naming) any with uncommitted, untracked or ignored files other than build output, with
commits that haven't landed, or that the session or a running process is inside. The
fetch and GitHub lookups share DEADLINE seconds.

Prints one "catch-up: ..." line per step. Always exits 0. Run it by hand from any
checkout: .claude/hooks/catch_up.py
"""
import os
import sys

DEADLINE = 10  # seconds, for the fetch and the GitHub lookups together


def main():
    sys.dont_write_bytecode = True
    try:
        import workflow
        workflow.clean_git_env()
        lines = workflow.catch_up(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(),
                                  DEADLINE)
    except Exception as e:  # a session start must never fail
        lines = [f"failed: {' '.join(str(e).split())}"]
    for line in lines:
        print("catch-up: " + line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
