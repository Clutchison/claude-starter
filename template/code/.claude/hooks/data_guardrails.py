#!/usr/bin/env python3
"""PreToolUse hook. It keeps the main checkout's env file out of a worktree, the
rule `### A fresh worktree's env is local-only, written by setup; never a copy of
the main checkout's` in claude-starter's LESSONS.md.

A worktree is a folder directly under a `.claude/worktrees/`; a path is inside one
when it is that folder or below it. An env file is one whose name starts with
`.env`, except a safe name: SAFE_ENV_FILES, and any name the project lists under
`safe_env_files` in its config. So `.envrc` (direnv's, which often exports
DATABASE_URL) and a `.env.d` folder are env files too; a project that wants one
copied lists it under `safe_env_files`.

Blocked (exit 2, the reason on stderr):
- a Bash `cp`, `mv`, `ln`, `install` or `rsync` whose destination is inside a
  worktree and one of whose sources is an env file outside that worktree, also when
  `sudo`, `env`, `exec` or `command` runs it. Sources and destination are its
  words (shell_commands.py, beside this hook: argv with redirections removed, then
  unwrapped()) less its options, which read_options() reads from the program's
  table in COPIERS (GNU coreutils 8.32; rsync 3.2.8 as Ubuntu builds it, plus the
  options upstream adds through 3.5.2 and its unreleased master: the comment above
  it). An option a later version adds and the table lacks has its value read as a
  path. The destination is the last of them, or the target directory (`-t`,
  `--target-directory`, in any of those spellings), or the command's directory for
  an `ln` of one path. Each is resolved against every directory the command may run
  in, so a `cd` before it counts. A source holding a `$` or a backtick is read as
  outside the worktree, since where it points can't be told;
- a Write or Edit whose file_path is an env file inside a worktree.

Its config is the project's optional `.claude/data-guardrails.json`, read from
$CLAUDE_PROJECT_DIR, else from the git top level of the call's cwd, and only when a
call copies an env file into a worktree. It is a JSON object; `safe_env_files` is a
list of file names. A file that can't be read that way is reported in a JSON
systemMessage on stdout and read as empty: the hook never blocks because of its own
config.

What it can't see, which the written rule (user CLAUDE.md › Data and publishing)
still covers:
- a copy done by a script or program (`scripts/x`, `python -c`, `bash -c "cp …"`):
  only the command line's own commands are read;
- a file renamed after copying (`cp ../../../.env x && mv x .env`): `x` is not an
  env file, and the `mv` stays inside the worktree;
- an env written by a redirection (`echo DATABASE_URL=… > .env`, `cat ../../../.env
  > .env`): a redirection target is not a destination;
- a destination holding a `$` or a backtick, whose place can't be told;
- a whole folder copied with the env file inside it (`cp -r ../../.. x`);
- any other wrapper (`nice`, `nohup`, `timeout`, `xargs`, `bash -c`), a command in
  `env -S "…"`, and a directory a wrapper moves to (`sudo -D`, `env -C`): the copy
  is read from the call's own directories.
"""
import json
import os
import re
import sys

sys.dont_write_bytecode = True
import workflow  # noqa: E402  (this directory, beside the hook)
from shell_commands import (  # noqa: E402
    Options, commands, longs, read_options, unwrapped)

RULE = "data guardrails"
CONFIG = os.path.join(".claude", "data-guardrails.json")
SAFE_ENV_FILES = {".env.example", ".env.sample", ".env.template"}
# the worktree a path is in: its `<anything>/.claude/worktrees/<name>`
WORKTREE = re.compile(r"^(.*?[/\\]\.claude[/\\]worktrees[/\\][^/\\]+)(?:[/\\]|$)")


# The copying programs' options that take a value, from each one's --help: GNU
# coreutils 8.32's cp, mv, ln and install; rsync's from the distro build that prints
# `rsync  version 3.2.8` (Ubuntu's 3.2.8-0ubuntu0.22.04.1; upstream has no 3.2.8),
# its `aka` aliases, and the options upstream's man page adds up to 3.5.2 and its
# unreleased master. rsync takes no prefix of an option. An unlisted long option is
# read as taking no value. A target directory is `t` or `target-directory`. The hook
# tests hold each --help as a snapshot and check the tables against it.
_GNU = ("backup", "suffix", "target-directory", "no-target-directory", "force",
        "interactive", "verbose", "help", "version", "debug", "strip-trailing-slashes")
COPIERS = {
    "cp": Options("St", longs(
        required=("no-preserve", "sparse", "suffix", "target-directory"),
        optional=("backup", "context", "preserve", "reflink", "update"),
        none=_GNU + ("archive", "attributes-only", "copy-contents", "dereference",
                     "keep-directory-symlink", "link", "no-clobber", "no-dereference",
                     "one-file-system", "parents", "recursive", "remove-destination",
                     "symbolic-link"))),
    "mv": Options("St", longs(
        required=("suffix", "target-directory"), optional=("backup", "update"),
        none=_GNU + ("context", "exchange", "no-clobber", "no-copy"))),
    "ln": Options("St", longs(
        required=("suffix", "target-directory"), optional=("backup",),
        none=_GNU + ("directory", "logical", "no-dereference", "physical", "relative",
                     "symbolic"))),
    "install": Options("gmoSt", longs(
        required=("group", "mode", "owner", "strip-program", "suffix",
                  "target-directory"),
        optional=("backup", "context"),
        none=_GNU + ("compare", "directory", "preserve-context", "preserve-timestamps",
                     "strip"))),
    "rsync": Options("BeTf@M", longs(required=(
        "info", "debug", "stderr", "backup-dir", "suffix", "confine-root", "chmod",
        "checksum-choice", "block-size", "rsh", "rsync-path", "max-delete", "max-size",
        "min-size", "max-alloc", "partial-dir", "usermap", "groupmap", "chown",
        "timeout", "contimeout", "modify-window", "temp-dir", "compare-dest",
        "copy-dest", "link-dest", "compress-choice", "compress-level", "skip-compress",
        "filter", "exclude", "exclude-from", "include", "include-from", "files-from",
        "copy-as", "address", "port", "sockopts", "outbuf", "remote-option",
        "out-format", "log-file", "log-file-format", "password-file", "early-input",
        "bwlimit", "stop-after", "stop-at", "write-batch", "only-write-batch",
        "read-batch", "protocol", "iconv", "checksum-seed", "cc", "zc", "zl",
        # newer than 3.2.8: upstream's rsync.1.md at 298c4291054d (2026-12-05)
        "compress-threads", "zt", "nice", "chmod-dest", "stream-size",
        "stream-timeout", "file-transfer-budget", "compare-dest-per-dir",
        "copy-dest-per-dir", "skip-dir-with", "placement-log", "config", "dparam")),
        abbreviations=False),
}
TARGET = {"t", "target-directory"}


class Project:
    """The project's config, read once on first use; problems go to notes."""

    def __init__(self, cwd, notes):
        self.cwd, self.notes, self._found = cwd, notes, None

    def config(self):
        if self._found is None:
            self._found = self._read()
        return self._found

    def _read(self):
        root = os.environ.get("CLAUDE_PROJECT_DIR")
        if not root:
            code, out, _ = workflow.git(self.cwd, "rev-parse", "--show-toplevel",
                                        timeout=5)
            if code != 0:
                return {}
            root = out.strip()
        path = os.path.join(root, CONFIG)
        try:
            with open(path, encoding="utf-8") as f:
                found = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            return self._broken(path, workflow.one_line(e))
        if not isinstance(found, dict):
            return self._broken(path, "it holds no JSON object")
        safe = found.get("safe_env_files", [])
        if not (isinstance(safe, list) and all(isinstance(n, str) for n in safe)):
            self.notes.append(f"data_guardrails ignored `safe_env_files` in {path}: "
                              "it is not a list of file names.")
            found = {**found, "safe_env_files": []}
        return found

    def _broken(self, path, why):
        self.notes.append(f"data_guardrails can't read {path} ({why}); using no "
                          "project settings.")
        return {}

    def safe_env_files(self):
        return SAFE_ENV_FILES | set(self.config().get("safe_env_files", []))


def block(reason):
    print(f"BLOCKED ({RULE}): {reason}", file=sys.stderr)
    sys.exit(2)


def worktree_of(path):
    """The worktree path is inside, or None."""
    found = WORKTREE.match(path)
    return found.group(1) if found else None


def env_named(path):
    return os.path.basename(path.rstrip("/\\")).startswith(".env")


def refuse_env(path, worktree):
    block(f"{path} would put an env file in the worktree {worktree}. A worktree's env "
          "is local-only, written by its own setup, never a copy of the main "
          "checkout's, which can point at production. Run scripts/setup in the "
          "worktree to write a local-only env.")


# --- Bash ------------------------------------------------------------------------

def operands(name, words, directory):
    """(sources, destination) of a copying command's words, unresolved."""
    paths, found = read_options(words[1:], COPIERS[name], permute=True)
    target = next((value for key, value in reversed(found) if key in TARGET), None)
    if target is not None:
        return paths, target
    if name == "ln" and len(paths) == 1:
        return paths, directory
    return paths[:-1], (paths[-1] if paths else None)


def unknown_place(path):
    return "$" in path or "`" in path


def check_copy(name, words, directory, project):
    sources, destination = operands(name, words, directory)
    if destination is None or unknown_place(destination):
        return
    into = os.path.normpath(os.path.join(directory, os.path.expanduser(destination)))
    worktree = worktree_of(into)
    if worktree is None:
        return
    for source in sources:
        if not env_named(source):
            continue
        place = os.path.normpath(os.path.join(directory, os.path.expanduser(source)))
        if not unknown_place(source) and worktree_of(place) == worktree:
            continue
        if os.path.basename(source.rstrip("/\\")) in project.safe_env_files():
            continue
        refuse_env(f"'{name}' of {source}", worktree)


def check_command(command, directory, project):
    for record in commands(command, directory):
        words = unwrapped(record.words)
        name = os.path.basename(words[0]) if words else ""
        if name in COPIERS:
            for d in sorted(record.dirs):
                check_copy(name, words, d, project)


# --- Write and Edit --------------------------------------------------------------

def check_file_path(path, directory, project):
    if not path or not env_named(path):
        return
    full = os.path.normpath(os.path.join(directory, path))
    worktree = worktree_of(full)
    if worktree and os.path.basename(full) not in project.safe_env_files():
        refuse_env(f"Writing {path}", worktree)


# --- driver ----------------------------------------------------------------------

def main():
    data = json.load(sys.stdin)
    directory = data.get("cwd") or os.getcwd()
    tool_input = data.get("tool_input") or {}
    notes = []
    project = Project(directory, notes)
    if data.get("tool_name") in ("Write", "Edit"):
        check_file_path(tool_input.get("file_path") or "", directory, project)
    else:
        check_command(tool_input.get("command") or "", directory, project)
    if notes:
        print(json.dumps({"systemMessage": " ".join(dict.fromkeys(notes))}))


if __name__ == "__main__":
    main()
