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
  table in COPIERS (GNU coreutils 8.32, the snapshots the tests hold, plus the
  newer options the comment above it names; rsync 3.2.8 as Ubuntu builds it, plus
  the options upstream adds through 3.5.2 and its unreleased master). An option a
  later version adds and the table lacks has its value read as a path. The
  destination is the last of them, or the target directory (`-t`,
  `--target-directory`, in any of those spellings), or the command's directory for
  an `ln` of one path; an `install -d` has none, as it only makes directories. Each
  is resolved against every directory the command may run in, so a `cd` before it
  counts. A source of an `ln -s` (without `-r`) is resolved against the link's
  directory, where the link points from: the destination when it is a directory
  (a target directory, more than one source, a trailing `/`, or one on disk), else
  the destination's parent, and both when it can't be told. A source holding a `$`
  or a backtick is read as outside the worktree, since where it points can't be
  told;
- a Write or Edit whose file_path is an env file inside a worktree;
- a Bash command line holding an operation (OPERATIONS, and the project's
  `destructive_commands`) where it also mentions DATABASE_URL or names a host that
  isn't local. An operation is read, case ignored, as its words in order, each
  next to the one before, except that an operation that runs a program
  (COMMAND_OPERATIONS and the project's, not the SQL ones) may have options (each
  with one value) between its program and its next word (`alembic -c x.ini
  downgrade base`) and a version after its program (`prisma@5`), and an option
  word of it (`--force-reset`) may be anywhere in the same text. A word ends at a
  space, `;`, `)`, a quote, `,` or `:` (`rails db:drop:all`). The commands are
  those scan() reads (shell_commands.py), so one after a reserved word (`do`,
  `then`, `time`, `!`, `{`) or inside a substitution counts.
  An operation is read in the words (as the shell passes them, a `$'…'` decoded),
  the text (env assignments, words and here-strings as written) and the
  here-strings as the shell passes them (here_strings()) of each command whose
  program, past `sudo`, `env`, `exec` and `command`, is in CLIENTS or RUNNERS or is
  a command operation's first word. The DATABASE_URL or host may be in that
  command's text or in a command inside its substitutions (`psql $(heroku
  config:get DATABASE_URL)`), or in an `export` on the line. An operation is
  also read in every heredoc body scan() yields when any command of the line has
  a program in CLIENTS or a command operation's (not a runner alone), or when the
  body's own command does; then the DATABASE_URL or host may be in the body, the
  body's own command, any command read above, or an export. So a body scan()
  pairs with the wrong command is still read, and `git commit -m`/`gh --body`
  text is never read on its own. A host is named by a
  connection URL (`scheme://[user[:pass]@]host[:port]`, any scheme but the web
  ones in WEB_SCHEMES), a libpq `host=` key, or the `-h`/`--host` value of a
  client in HOST_CLIENTS, read from that client's options by read_options() (so
  `-Xh prod` counts); each of a comma-separated list counts. A local host is
  localhost, 127.0.0.1 or ::1 (case ignored), none (`postgres:///app`), or a path,
  which is a Unix socket; one holding a `$` or a backtick is not local, since where
  it points can't be told.

A command line longer than shell_commands.LONGEST characters is blocked before it
is read (shell_commands.too_long()), since reading it could outlast the hook's
time. Input that isn't a tool call (bad JSON, a `command` or `file_path` that isn't
a string) is nothing to check, and an error inside the check lets the call through
with a systemMessage naming this hook (workflow.run_hook()).

Its config is the project's optional `.claude/data-guardrails.json`, read from
$CLAUDE_PROJECT_DIR, else from the git top level of the call's cwd, and only when a
call would put an env file from outside a worktree into it (a copy) or write one
inside it (a Write or Edit), to look its name up in `safe_env_files`, or when a
Bash call holds one of TARGET_HINT's texts (`-h` only as an option letter or a
prefix of `--host`, never inside `--hard`) or runs a client in HOST_CLIENTS whose
options name a host (read_options(), so `-1h` and `-X'h'` count too). It is a
JSON object; `safe_env_files` is a list of file names, and `destructive_commands`
a list of operations, each read as the starting command operations are.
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
- an operation's words split by anything else (`DROP /* x */ TABLE`), and
  an operation inside a substitution in a client's command (`psql -c "$(cat
  x.sql)"`), which is read as the inner command's, not a client's.

And it blocks two harmless lines, the cost of reading every body on a line that
runs a client, which the user chose for #190 so that a body scan() pairs with the
wrong command is still read:
- a body that only names an operation, beside a client on the same line (`psql -h
  localhost -c 'select 1' && cat > notes.md <<EOF` with a body naming DROP TABLE
  and DATABASE_URL);
- a local client's body beside a remote client's harmless command (`psql -h
  localhost <<SQL` with DROP TABLE in its body, `&& psql -h prod -c 'select 1'`),
  since a body may take its target from any client on the line.
"""
import json
import os
import re
import sys
from typing import NamedTuple, Optional

sys.dont_write_bytecode = True
import workflow  # noqa: E402  (this directory, beside the hook)
from shell_commands import (  # noqa: E402
    Options, commands, here_strings, longs, read_options, scan, too_long, unwrapped)

RULE = "data guardrails"
CONFIG = os.path.join(".claude", "data-guardrails.json")
SAFE_ENV_FILES = {".env.example", ".env.sample", ".env.template"}
# the worktree a path is in: its `<anything>/.claude/worktrees/<name>`
WORKTREE = re.compile(r"^(.*?[/\\]\.claude[/\\]worktrees[/\\][^/\\]+)(?:[/\\]|$)")


# The copying programs' options, from each one's --help: GNU coreutils 8.32's cp, mv,
# ln and install (tests/help/ holds those snapshots), plus options later coreutils
# add: --debug in all four, cp's --keep-directory-symlink, mv's --exchange and
# --no-copy, and cp's and mv's --update taking an optional value (8.32's takes
# none); rsync's from the distro build that prints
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
        # hidden aliases rsync's options.c accepts but --help doesn't list
        "log-format", "time-limit",
        # newer than 3.2.8: upstream's rsync.1.md at 298c4291054d (2026-12-05)
        "compress-threads", "zt", "nice", "chmod-dest", "stream-size",
        "stream-timeout", "file-transfer-budget", "compare-dest-per-dir",
        "copy-dest-per-dir", "skip-dir-with", "placement-log", "config", "dparam")),
        abbreviations=False),
}
# the target directory option of cp, mv, ln and install: its letter and long name
TARGET_LETTER, TARGET_NAME = "t", "target-directory"

# --- destructive operations (module docstring) ---
SQL_OPERATIONS = ("DROP TABLE", "DROP DATABASE", "DROP SCHEMA", "TRUNCATE")
# operations that run a program, its name their first word
COMMAND_OPERATIONS = ("prisma migrate reset", "prisma db push --force-reset",
                      "rails db:drop", "rails db:reset", "dropdb",
                      "alembic downgrade base")
OPERATIONS = SQL_OPERATIONS + COMMAND_OPERATIONS
# the database clients and the command operations' programs: their words are read,
# and on a command line that runs one every heredoc body is read too
CLIENTS = {"psql", "mysql", "sqlite3", "npx", "prisma", "rails", "dropdb", "alembic"}
# runners that start a listed operation's program: only their own words are read
RUNNERS = {"bundle", "pnpm", "pnpx", "yarn", "bunx"}
# the clients whose -h and --host name a host, with their options (each one's
# --help: psql and dropdb 17, mysql 8.0, whose -p takes only an attached password)
HOST_CLIENTS = {
    "psql": Options("cdfvLoFPRThpU", longs(
        required=("command", "dbname", "file", "set", "variable", "log-file", "output",
                  "field-separator", "pset", "record-separator", "table-attr", "host",
                  "port", "username"),
        optional=("help",),
        none=("list", "version", "no-psqlrc", "single-transaction", "echo-all",
              "echo-errors", "echo-queries", "echo-hidden", "no-readline", "quiet",
              "single-step", "single-line", "no-align", "csv", "html", "tuples-only",
              "expanded", "field-separator-zero", "record-separator-zero",
              "no-password", "password"))),
    "mysql": Options("DehPSu", longs(
        required=("database", "execute", "host", "port", "socket", "user",
                  "bind-address", "character-sets-dir", "connect-timeout",
                  "default-auth", "default-character-set", "defaults-extra-file",
                  "defaults-file", "defaults-group-suffix", "delimiter",
                  "init-command", "login-path", "max-allowed-packet", "max-join-size",
                  "net-buffer-length", "plugin-dir", "prompt", "protocol",
                  "select-limit", "ssl-ca", "ssl-cert", "ssl-key", "ssl-mode", "tee"),
        optional=("password", "pager", "debug", "local-infile"),
        none=("help", "version", "batch", "raw", "silent", "verbose", "vertical",
              "xml", "html", "table", "force", "no-auto-rehash", "compress",
              "skip-column-names", "unbuffered", "safe-updates", "comments")),
        short_optional="p#"),
    "dropdb": Options("hpU", longs(
        required=("host", "port", "username", "maintenance-db"),
        none=("echo", "force", "interactive", "version", "if-exists", "help",
              "no-password", "password"))),
}
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
# a call holding none of these names no target, so its operations are not read: a
# `-h` counts only as an option letter (`-h`, `-Xh`), never inside `--hard`, and
# `--ho` and `--hos` as prefixes of `--host`
TARGET_HINT = re.compile(r"DATABASE_URL|://|host|(?<![\w-])-[A-Za-z]*h|--hos?(?![\w-])")
MENTION = re.compile(r"(?<![A-Za-z0-9_])DATABASE_URL(?![A-Za-z0-9_])")
# a connection URL's host part: `scheme://[user[:pass]@]host[:port][,host…]/…`
URL = re.compile(r"(?<![A-Za-z0-9+.-])([A-Za-z][A-Za-z0-9+.-]*)://"
                 r"(?:[^@/\s'\"]*@)?([^/?#\s'\"]*)")
WEB_SCHEMES = {"http", "https", "ftp", "ftps", "ws", "wss", "file"}
# a libpq connection string's `host=` key
HOST_KEY = re.compile(r"(?<![A-Za-z0-9_])host\s*=\s*(?:'([^']*)'|([^\s'\"&;]*))")
# an operation's word starts after a space, `;`, `(`, a quote, `=`, `/` or `,`, or
# right after a short option (`-cTRUNCATE`); it ends before a space, `;`, `)`, a
# quote, `,` or `:` (`rails db:drop:all`)
WORD_START = r"(?:(?<![^\s;('\"=/,])|(?<=\s-[A-Za-z]))"
WORD_END = r"(?![^\s;)'\",:])"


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

    def command_operations(self):
        """COMMAND_OPERATIONS and the project's own."""
        return COMMAND_OPERATIONS + tuple(self.config().get("destructive_commands", []))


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

class CopyPaths(NamedTuple):
    sources: list
    destination: Optional[str]  # None: there is none (`install -d`, no operand)
    into_directory: bool  # the destination is surely a directory
    links: bool  # an `ln -s` without `-r`: a source is read from the link's directory


def copy_paths(name, words, directory):
    """A copying command's CopyPaths, unresolved; directory is where it runs."""
    paths, found = read_options(words[1:], COPIERS[name], permute=True)
    given = {key for key, _ in found}
    links = name == "ln" and bool(given & {"s", "symbolic"}) \
        and not given & {"r", "relative"}
    if name == "install" and given & {"d", "directory"}:
        return CopyPaths([], None, False, False)
    target = next((value for key, value in reversed(found)
                   if key in (TARGET_LETTER, TARGET_NAME)), None)
    if target is not None:
        return CopyPaths(paths, target, True, links)
    if name == "ln" and len(paths) == 1:
        return CopyPaths(paths, directory, True, links)
    if not paths:
        return CopyPaths([], None, False, links)
    sources, destination = paths[:-1], paths[-1]
    into = len(sources) > 1 or destination.endswith(("/", "\\"))
    return CopyPaths(sources, destination, into, links)


def unknown_place(path):
    return "$" in path or "`" in path


def resolved(directory, path):
    return os.path.normpath(os.path.join(directory, os.path.expanduser(path)))


def check_copy(name, words, directory, project):
    found = copy_paths(name, words, directory)
    if found.destination is None or unknown_place(found.destination):
        return
    into = resolved(directory, found.destination)
    worktree = worktree_of(into)
    if worktree is None:
        return
    # where each source is read from: the command's directory, or for a symbolic
    # link the link's directory (the destination, its parent, or either)
    starts = [directory]
    if found.links:
        starts = [into] if found.into_directory or os.path.isdir(into) else []
        if not found.into_directory:
            starts.append(os.path.dirname(into))
    for source in found.sources:
        if not env_named(source):
            continue
        inside = not unknown_place(source) and all(
            worktree_of(resolved(start, source)) == worktree for start in starts)
        if inside or os.path.basename(source.rstrip("/\\")) in project.safe_env_files():
            continue
        refuse_env(f"'{name}' of {source}", worktree)


def check_command(command, directory, project):
    refusal = too_long(command)
    if refusal:
        block(refusal)
    for record in commands(command, directory):
        words = unwrapped(record.words)
        name = program_of(words)
        if name in COPIERS:
            for d in sorted(record.dirs):
                check_copy(name, words, d, project)
    if TARGET_HINT.search(command):
        check_destructive(scan(command), project)
        return
    scanned = scan(command)
    if any(host_values(program_of(words), words)
           for words in (unwrapped(c.words) for c in scanned.commands)):
        check_destructive(scanned, project)


def program_of(words):
    """The basename of the program unwrapped words run, or ""."""
    return os.path.basename(words[0]) if words else ""


def matcher(operation, programs):
    """A function telling whether a text holds operation: its words in order, case
    ignored, each next to the one before, except that when its first word is one of
    programs, options with a value each may come between it and the next word and
    a version may follow it (`prisma@5`), and an option word (`--force-reset`) may
    be anywhere."""
    words = [w[2:] if w.startswith("./") else w for w in operation.split()]
    plain = [re.escape(w) for w in words if not w.startswith("-")]
    options = [re.compile(r"(?<!\S)" + re.escape(w) + r"(?![^\s=])", re.I)
               for w in words if w.startswith("-")]
    pattern = None
    if plain:
        first, gap = plain[0], r"\s+"
        if os.path.basename(words[0]) in programs:
            first += r"(?:@[^\s;)'\"]*)?"
            gap = r"(?:\s+-\S*(?:\s+[^-\s]\S*)?)*\s+"
        rest = r"\s+".join(plain[1:])
        pattern = re.compile(WORD_START + first + (gap + rest if rest else "")
                             + WORD_END, re.I)
    return lambda text: ((pattern is None or pattern.search(text) is not None)
                         and all(o.search(text) for o in options))


def host_values(name, words):
    """The values of -h and --host in a client's unwrapped words, read from its
    options in HOST_CLIENTS; none for a program not there."""
    if name not in HOST_CLIENTS:
        return []
    _, found = read_options(words[1:], HOST_CLIENTS[name], permute=True)
    return [value for key, value in found if key in ("h", "host") and value]


def hosts(text, name="", words=()):
    """Each host text names, and each that the -h and --host of the client name,
    running words, name."""
    for scheme, place in URL.findall(text):
        if scheme.lower() not in WEB_SCHEMES:
            yield from place.split(",")
    for quoted, plain in HOST_KEY.findall(text):
        yield from (quoted or plain).split(",")
    for value in host_values(name, words):
        yield from value.split(",")


def local(host):
    """Whether host is a local one: localhost, 127.0.0.1, ::1, none, or a path."""
    if host.startswith("[") and "]" in host:
        host = host[1:host.index("]")]
    elif host.count(":") == 1:
        host = host.partition(":")[0]  # its port
    if "$" in host or "`" in host:
        return False  # where it points can't be told
    return host.lower() in LOCAL_HOSTS or not host or host.startswith("/") \
        or host.lower().startswith("%2f")


def reaches(text, name="", words=()):
    """Why text, with the -h and --host of the client name running words, could
    reach a database that isn't local, or None."""
    if MENTION.search(text):
        return "it mentions DATABASE_URL"
    far = next((h for h in hosts(text, name, words) if not local(h)), None)
    return f"it names the host {far}" if far is not None else None


def check_destructive(scanned, project):
    """Block a listed operation that could reach a non-local database (module
    docstring). The commands are scanned's (scan()'s answer); one whose program
    is in CLIENTS or RUNNERS or is a command operation's is read: the operation in
    its words as the shell passes them, its text as written, or its here-strings,
    and the DATABASE_URL or host in its text, in a command `inside` its
    substitutions, or in an `export` on the line. A heredoc body is read when a CLIENTS or command
    operation's program (not a runner alone) is on the line, or runs the body."""
    command_operations = project.command_operations()
    openers = CLIENTS | {os.path.basename(o.split()[0].removeprefix("./"))
                         for o in command_operations}
    read_programs = openers | RUNNERS
    matchers = [(o, matcher(o, read_programs))
                for o in SQL_OPERATIONS + command_operations]
    simple = scanned.commands
    ran = [unwrapped(c.words) for c in simple]
    names = [program_of(words) for words in ran]
    # why each command, with the commands inside it, could reach a far database;
    # those inside come first, so one pass reads each text once
    reasons = []
    for c, name, words in zip(simple, names, ran):
        reasons.append(reaches(f" {c.text} ", name, words)
                       or next((reasons[i] for i in c.inside if reasons[i]), None))
    exported = next((reasons[i] for i, name in enumerate(names)
                     if name == "export" and reasons[i]), None)
    read = [i for i, name in enumerate(names) if name in read_programs]
    for i in read:
        reason = reasons[i] or exported
        if not reason:
            continue
        texts = [f" {' '.join(simple[i].words)} ", f" {simple[i].text} "] \
            + [f" {h} " for h in here_strings(simple[i].text)]
        for operation, holds in matchers:
            if any(holds(text) for text in texts):
                refuse_operation(operation, reason)
    if not scanned.heredocs:
        return
    line_opens = any(names[i] in openers for i in read)
    nearby = next((reasons[i] for i in read if reasons[i]), None) or exported
    for words, body in scanned.heredocs:
        feeder = unwrapped(words)
        feeder_name = program_of(feeder)
        if not line_opens and feeder_name not in openers:
            continue
        text = f" {body} "
        for operation, holds in matchers:
            if holds(text):
                reason = reaches(text) \
                    or reaches(f" {' '.join(words)} ", feeder_name, feeder) or nearby
                if reason:
                    refuse_operation(operation, reason)


def refuse_operation(operation, why):
    block(f"'{operation}' could reach a database other than a local one: {why}. "
          "Production data is untouchable: point destructive tooling at its own env "
          "var (never the app's DATABASE_URL), naming a database it created on a "
          "local host (localhost, 127.0.0.1, ::1 or a socket path).")


# --- Write and Edit --------------------------------------------------------------

def check_file_path(path, directory, project):
    if not env_named(path):
        return
    full = os.path.normpath(os.path.join(directory, path))
    worktree = worktree_of(full)
    if worktree and os.path.basename(full) not in project.safe_env_files():
        refuse_env(f"Writing {path}", worktree)


# --- driver ----------------------------------------------------------------------

def check(tool, tool_input, directory, notes):
    """The hook's check of one tool call, for workflow.run_hook()."""
    project = Project(directory, notes)
    if tool in ("Write", "Edit"):
        path = tool_input.get("file_path")
        if isinstance(path, str) and path:
            check_file_path(path, directory, project)
        return
    command = tool_input.get("command")
    if isinstance(command, str):
        check_command(command, directory, project)


def main():
    workflow.run_hook("data_guardrails", check)


if __name__ == "__main__":
    main()
