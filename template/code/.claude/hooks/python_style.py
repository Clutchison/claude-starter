#!/usr/bin/env python3
"""PostToolUse hook on Write and Edit: the rule `### Style slips are reported per
edit, in seconds, by the style check step itself` in claude-starter's LESSONS.md.

After a Write or Edit, it runs the style check step (scripts/check.d/16-python-style)
on that one file, `tool_input.file_path`, as a subprocess with the path as its
argument, from the top of the git checkout that holds the file: so a file in a
ticket worktree is checked against that worktree's step and settings. The step alone
decides whether it covers the file (its docstring says which files it checks); the
rules, the pinned ruff and the uvx lookup stay in it.

It never blocks (the tool already ran) and always exits 0. What it prints, as one
JSON object through workflow.run_hook():

- the step found style problems (exit 1): its output, for Claude, in
  hookSpecificOutput's additionalContext;
- the step passed, or covers no such file (exit 0): nothing;
- the step couldn't run (exit 2, as with no uvx or a settings file it refuses; any
  other exit; a step that can't start) or ran past STEP_TIMEOUT seconds (then its
  whole process group is killed, as on Ctrl-C): the step's message in
  additionalContext, and a systemMessage for the user, both saying the style check
  couldn't run and scripts/check will run it.

Nothing to check, printing nothing: input that isn't a call, a call with no
file_path or one that isn't a non-empty string, a file that isn't on disk (deleted
or missing), a file in no git checkout, and a checkout without the step. A bug in the
hook lets the call through with run_hook's note, a systemMessage naming this hook.

Ctrl-C, SIGTERM or SIGHUP while the step runs kills the step's whole process group
(uvx and ruff with it) before the hook exits (128 plus the signal's number for SIGTERM
and SIGHUP).

It keeps no file of its own, so two runs at once don't meet. TIMEOUT_SETTING
(STARTER_STYLE_HOOK_TIMEOUT), when set, replaces STEP_TIMEOUT so a test waits a
second; a value that isn't a finite number of at least TIMEOUT_FLOOR seconds is an
error, reported through run_hook's note, and the step doesn't run."""
import os
import signal
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import workflow  # noqa: E402

NAME = "python_style"
STEP = os.path.join("scripts", "check.d", "16-python-style")
SHOWN = "scripts/check.d/16-python-style"
# Well under Claude Code's 600 s default for a command hook, with room for uvx to
# fetch the pinned ruff the first time.
STEP_TIMEOUT = 120
TIMEOUT_SETTING = "STARTER_STYLE_HOOK_TIMEOUT"
TIMEOUT_FLOOR = 1.0


def step_timeout():
    """STEP_TIMEOUT, or TIMEOUT_SETTING's value when it is set; ValueError, naming the
    setting, when that isn't a finite number of at least TIMEOUT_FLOOR seconds
    (workflow.seconds_setting)."""
    return workflow.seconds_setting(TIMEOUT_SETTING, STEP_TIMEOUT, TIMEOUT_FLOOR)


def checkout_of(path):
    """The top of the git checkout holding the file at path, or None outside one."""
    code, out, _ = workflow.git(os.path.dirname(path), "rev-parse", "--show-toplevel")
    return out.strip() if code == 0 and out.strip() else None


def could_not_run(path, why, notes):
    """The text for Claude when the step couldn't check path; a note for the user."""
    notes.append(f"{NAME}: the style check couldn't run on {path}, so scripts/check "
                 f"will run it: {workflow.one_line(why)}")
    return (f"The style check ({SHOWN}) couldn't run on {path}, so this edit is "
            f"unchecked for style; scripts/check will run it. Why:\n{why}")


def check(tool, tool_input, cwd, notes):
    """The hook's check of one Write or Edit, for workflow.run_hook(): the text for
    Claude, or None."""
    path = tool_input.get("file_path")
    if not (isinstance(path, str) and path):
        return None
    path = os.path.join(cwd, path)  # an absolute file_path stays as it is
    if not os.path.isfile(path):
        return None
    top = checkout_of(path)
    if top is None or not os.path.isfile(os.path.join(top, STEP)):
        return None
    timeout = step_timeout()
    code, out, err = workflow.run(workflow.script(os.path.join(top, STEP), path), top,
                                  timeout=timeout, encoding="utf-8")
    if code == 0:
        return None
    if code == 1:
        return (f"The style check ({SHOWN}) found style problems in {path}; "
                f"scripts/check fails on them, so fix them now:\n{out.strip()}")
    if code is None:
        return could_not_run(path, f"it timed out after {timeout:g} s and was stopped",
                             notes)
    why = (err.strip() or out.strip() or "no message")
    return could_not_run(path, f"{why} (exit {code})", notes)


def _stopped(signum, _frame):
    """SIGTERM or SIGHUP: raise, as Ctrl-C does, so workflow.run() kills the step's
    process group before the hook exits."""
    raise SystemExit(128 + signum)


def main():
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):  # Windows has no SIGHUP
            signal.signal(getattr(signal, name), _stopped)
    workflow.run_hook(NAME, check, context_event="PostToolUse")


if __name__ == "__main__":
    main()
