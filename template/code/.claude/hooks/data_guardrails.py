#!/usr/bin/env python3
"""PreToolUse hook. It keeps the main checkout's env file out of a worktree, the
rule `### A fresh worktree's env is local-only, written by setup; never a copy of
the main checkout's` in claude-starter's LESSONS.md, and it blocks a destructive
database operation that could reach a database other than a local one, the rule
`### Production data is untouchable; destructive tooling reads its own env var and
refuses non-local hosts`.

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
- a Write or Edit whose file_path is an env file inside a worktree;
- a Bash command line holding an operation (OPERATIONS, and the project's
  `destructive_commands`) where it also mentions DATABASE_URL or names a host that
  isn't local. An operation is read, case ignored, as its words in order, each
  next to the one before, except that options (each with one value) may come
  between its program and its next word (`alembic -c x.ini downgrade base`), and
  an option word of it (`--force-reset`) may be anywhere in the same text. The
  commands are those simple_commands() reads (shell_commands.py), so one after a
  reserved word (`do`, `then`, `time`, `!`, `{`) or inside a substitution counts.
  An operation is read in the words (as the shell passes them) and the text (env
  assignments, words and here-strings as written) of each command whose program,
  past `sudo`, `env`, `exec` and `command`, is in CLIENTS or RUNNERS or is a
  listed operation's first word. The DATABASE_URL or host may be in that
  command's text or in a command inside its substitutions (`psql $(heroku
  config:get DATABASE_URL)`), or in an `export` on the line. An operation is
  also read in every heredoc body heredocs() yields when any command of the line
  has a program in CLIENTS or a listed one (not a runner alone), or when the
  body's own command does; then the DATABASE_URL or
  host may be in the body, the body's own command, any command read above, or
  an export. So a body heredocs() pairs with the wrong command is still read, and
  `git commit -m`/`gh --body` text is never read on its own. A host is named by a
  connection URL (`scheme://[user[:pass]@]host[:port]`, any scheme but the web
  ones in WEB_SCHEMES), a libpq `host=` key, or the `-h`/`--host` value of a
  client in HOST_OPTIONS; each of a comma-separated list counts. A local host is
  localhost, 127.0.0.1, ::1, none (`postgres:///app`), or a path, which is a Unix
  socket; one holding a `$` or a backtick is not local, since where it points
  can't be told.

Its config is the project's optional `.claude/data-guardrails.json`, read from
$CLAUDE_PROJECT_DIR, else from the git top level of the call's cwd, and only when a
call copies an env file into a worktree or holds one of TARGET_HINT's texts. It is
a JSON object; `safe_env_files` is a list of file names, and
`destructive_commands` a list of operations, each read as the starting ones are.
A file that can't be read that way is reported in a JSON systemMessage on stdout
and read as empty: the hook never blocks because of its own config.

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

And for destructive operations:
- a script that reads the host or the operation itself (`psql -f drop.sql`,
  `scripts/reset` not listed, `make reset`), and a client run by any other wrapper
  (`bash -c "psql …"`, `docker exec … psql`);
- a heredoc fed through a pipe to a client run by a wrapper not read (`cat <<EOF |
  bash -c "psql …"`), whose body feeds `cat`. `cat <<EOF | psql "$DATABASE_URL"`
  is read, since the line runs psql;
- a host in an env var other than DATABASE_URL (`PGHOST=…`, an `.env` the tool
  loads, or a variable a substitution filled: `x=$(heroku config:get
  DATABASE_URL); psql $x`), or a DATABASE_URL set earlier (another call,
  `source`, a plain assignment);
- an operation's words split by anything but options (`DROP /* x */ TABLE`), and
  an operation inside a substitution in a client's command (`psql -c "$(cat
  x.sql)"`), which is read as the inner command's, not a client's.
"""
import json
import os
import re
import sys

sys.dont_write_bytecode = True
import workflow  # noqa: E402  (this directory, beside the hook)
from shell_commands import (  # noqa: E402
    Options, commands, heredocs, longs, read_options, simple_commands, unwrapped)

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

# --- destructive operations (module docstring) ---
OPERATIONS = ("DROP TABLE", "DROP DATABASE", "DROP SCHEMA", "TRUNCATE",
              "prisma migrate reset", "prisma db push --force-reset",
              "rails db:drop", "rails db:reset", "dropdb", "alembic downgrade base")
# the database clients and the listed operations' programs: their words are read,
# and on a command line that runs one every heredoc body is read too
CLIENTS = {"psql", "mysql", "sqlite3", "npx", "prisma", "rails", "dropdb", "alembic"}
# runners that start a listed operation's program: only their own words are read
RUNNERS = {"bundle", "pnpm", "pnpx", "yarn", "bunx"}
# the clients whose -h and --host name a host (each one's --help)
HOST_OPTIONS = {"psql", "mysql", "dropdb"}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
# a call holding none of these names no target, so its operations are not read
TARGET_HINT = re.compile(r"DATABASE_URL|://|host|-h")
MENTION = re.compile(r"(?<![A-Za-z0-9_])DATABASE_URL(?![A-Za-z0-9_])")
# a connection URL's host part: `scheme://[user[:pass]@]host[:port][,host…]/…`
URL = re.compile(r"([A-Za-z][A-Za-z0-9+.-]*)://(?:[^@/\s'\"]*@)?([^/?#\s'\"]*)")
WEB_SCHEMES = {"http", "https", "ftp", "ftps", "ws", "wss", "file"}
# a libpq connection string's `host=` key
HOST_KEY = re.compile(r"(?<![A-Za-z0-9_])host\s*=\s*(?:'([^']*)'|([^\s'\"&;]*))")
# an operation's word starts after a space, `;`, `(`, a quote, `=`, `/` or `,`, or
# right after a short option (`-cTRUNCATE`); it ends before a space, `;`, `)`, a
# quote or `,`
WORD_START = r"(?:(?<![^\s;('\"=/,])|(?<=\s-[A-Za-z]))"
WORD_END = r"(?![^\s;)'\",])"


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
        listed = found.get("destructive_commands", [])
        if not (isinstance(listed, list)
                and all(isinstance(n, str) and n.split() for n in listed)):
            self.notes.append(f"data_guardrails ignored `destructive_commands` in "
                              f"{path}: it is not a list of commands.")
            found = {**found, "destructive_commands": []}
        return found

    def _broken(self, path, why):
        self.notes.append(f"data_guardrails can't read {path} ({why}); using no "
                          "project settings.")
        return {}

    def safe_env_files(self):
        return SAFE_ENV_FILES | set(self.config().get("safe_env_files", []))

    def operations(self):
        return OPERATIONS + tuple(self.config().get("destructive_commands", []))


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
    if TARGET_HINT.search(command):
        check_destructive(command, project)


def program(words):
    """The basename of the program words run, past any wrapper, or ""."""
    words = unwrapped(words)
    return os.path.basename(words[0]) if words else ""


def matcher(operation, programs):
    """A function telling whether a text holds operation: its words in order, case
    ignored, each next to the one before, except that options with a value each may
    come between a program and the next word, and an option word (`--force-reset`)
    may be anywhere."""
    words = [w[2:] if w.startswith("./") else w for w in operation.split()]
    plain = [re.escape(w) for w in words if not w.startswith("-")]
    options = [re.compile(r"(?<!\S)" + re.escape(w) + r"(?![^\s=])", re.I)
               for w in words if w.startswith("-")]
    pattern = None
    if plain:
        gap = r"\s+"
        if os.path.basename(words[0]) in programs:
            gap = r"(?:\s+-\S*(?:\s+[^-\s]\S*)?)*\s+"
        rest = r"\s+".join(plain[1:])
        pattern = re.compile(WORD_START + plain[0] + (gap + rest if rest else "")
                             + WORD_END, re.I)
    return lambda text: ((pattern is None or pattern.search(text) is not None)
                         and all(o.search(text) for o in options))


def host_values(words):
    """The values of -h and --host in a client's words after its name, when they
    name a host for it (HOST_OPTIONS)."""
    words = unwrapped(words)
    if not words or os.path.basename(words[0]) not in HOST_OPTIONS:
        return
    i = 1
    while i < len(words):
        word = words[i]
        i += 1
        if word in ("-h", "--host") and i < len(words):
            yield words[i]
            i += 1
        elif word.startswith("--host="):
            yield word[len("--host="):]
        elif word.startswith("-h") and not word.startswith("--") and len(word) > 2:
            yield word[2:]


def hosts(text, clients):
    """Each host text names, and each that clients' words (each a client's, for -h
    and --host) name."""
    for scheme, place in URL.findall(text):
        if scheme.lower() not in WEB_SCHEMES:
            yield from place.split(",")
    for quoted, plain in HOST_KEY.findall(text):
        yield from (quoted or plain).split(",")
    for words in clients:
        for value in host_values(words):
            yield from value.split(",")


def local(host):
    """Whether host is a local one: localhost, 127.0.0.1, ::1, none, or a path."""
    if host.startswith("[") and "]" in host:
        host = host[1:host.index("]")]
    elif host.count(":") == 1:
        host = host.partition(":")[0]  # its port
    if "$" in host or "`" in host:
        return False  # where it points can't be told
    return host in LOCAL_HOSTS or not host or host.startswith("/") \
        or host.lower().startswith("%2f")


def reaches(text, clients):
    """Why text, with clients' words, could reach a database that isn't local, or
    None."""
    if MENTION.search(text):
        return "it mentions DATABASE_URL"
    far = next((h for h in hosts(text, clients) if not local(h)), None)
    return f"it names the host {far}" if far is not None else None


def check_destructive(command, project):
    """Block a listed operation that could reach a non-local database (module
    docstring). The commands are simple_commands()'; one whose program is in
    CLIENTS or RUNNERS or is a listed operation's is read: the operation in its
    words as the shell passes them or in its text as written (here-strings), and
    the DATABASE_URL or host in its text, in a command `inside` its substitutions,
    or in an `export` on the line. A heredoc body is read when a CLIENTS or listed
    program (not a runner alone) is on the line, or runs the body."""
    operations = project.operations()
    clients = CLIENTS | {os.path.basename(o.split()[0].removeprefix("./"))
                         for o in operations}
    readers = clients | RUNNERS
    found = [(o, matcher(o, readers)) for o in operations]
    every = list(simple_commands(command))
    # why each command, with the commands inside it, could reach a far database;
    # those inside come first, so one pass reads each text once
    why = []
    for record in every:
        why.append(reaches(f" {record.text} ", [record.words])
                   or next((why[i] for i in record.inside if why[i]), None))
    exported = next((why[i] for i, r in enumerate(every)
                     if program(r.words) == "export" and why[i]), None)
    read = [i for i, r in enumerate(every) if program(r.words) in readers]
    for i in read:
        text = f" {every[i].text} "
        words = f" {' '.join(every[i].words)} "
        for operation, holds in found:
            if (holds(words) or holds(text)) and (why[i] or exported):
                refuse_operation(operation, why[i] or exported)
    if "<<" not in command:
        return
    opened = any(program(every[i].words) in clients for i in read)
    around = next((why[i] for i in read if why[i]), None) or exported
    for words, body in heredocs(command):
        if not opened and program(words) not in clients:
            continue
        text = f" {body} "
        for operation, holds in found:
            if holds(text):
                because = reaches(text, []) or reaches(f" {' '.join(words)} ", [words]) \
                    or around
                if because:
                    refuse_operation(operation, because)


def refuse_operation(operation, why):
    block(f"'{operation}' could reach a database other than a local one: {why}. "
          "Production data is untouchable: point destructive tooling at its own env "
          "var (never the app's DATABASE_URL), naming a database it created on a "
          "local host (localhost, 127.0.0.1, ::1 or a socket path).")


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
