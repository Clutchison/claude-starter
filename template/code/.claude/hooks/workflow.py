"""What the hooks and the merge scripts share: the git workflow, as code.

Not a hook: no setting runs it. The hooks beside it and the scripts that need it
import it from this directory (`git grep -l "import workflow"` lists them). Rules it
encodes are the Branch rules in docs/agents/issue-tracker.md:

- ticket branches are flat, `<PREFIX>-<issue#>` (and `<PREFIX>-<spec#>-review` for a
  spec's review fixes), with PREFIX from `.claude/starter.json` key `prefix`;
- each lives in a worktree at `.claude/worktrees/<branch>`; the main checkout stays on
  main;
- a branch is *finished* (assess()) when its PR has merged, when it is a ticket (an
  issue with a parent spec) whose issue is closed, or when it is a review branch whose
  spec issue is closed or whose spec branch's PR has merged. A finished branch is never
  pushed again (git_guardrails.py) and its worktree is pruned (catch_up()).

catch_up() is the one catch-up: the SessionStart hook runs it for PRs merged in the
web UI, and scripts/merge-pr runs it once its PR has merged.

set_up() is the one way a script sets up a worktree it is about to check or leave
checked out (scripts/setup, as CI runs it before scripts/check).

tee() runs a command and copies its output to a log file as it streams, so a caller
that cuts the script's own output (`| tail`) still finds all of it in the log.
mute() points a stream whose reader went away (`| head`) at the null device, so a
script finishes its steps instead of stopping at its next line of output; muting()
calls it when is_closed_pipe() says a write failed because its reader is gone, and
re-raises any other write error. say() and warn() print a script's lines through
muting() (scripts/merge-pr, scripts/squash-ticket, scripts/ci-run).

gh_out() runs a gh command and returns its output, raising GhFailed (a RuntimeError,
which keeps gh's own message apart from the call) when it fails, and GhTimeout (a
RuntimeError) when it runs past its timeout; gh_json() parses that output as JSON;
each names the call quoted, to run as pasted. can_pass() says whether a failed gh
call in a wait may pass when asked again: the one rule for every wait's failed reads
that aren't timeouts (scripts/ci-run, scripts/merge-pr; a GhTimeout is each script's
own call: ci-run re-raises it, merge-pr tries the read again). gh_timeout() gives a
single gh call its timeout: GH_READ, GH_WRITE or GH_MERGE, or for every call the
STARTER_GH_TIMEOUT setting, which tests set to wait about 1 s. seconds_setting() reads
any such setting of seconds (gh_timeout(), python_style.py's step timeout).
Deadline is a wait's bound (look_up(), catch_up(), scripts/merge-pr, scripts/ci-run).

ci_workflow() names the project's CI workflow, and whether the project chose it,
from the .claude/starter.json read_config() reads (refusing one it can't read).
runs_on_tip() lists that workflow's runs on a branch's exact tip, newest first:
scripts/squash-ticket reads the newest on the spec branch's tip, and requires one green
on a ticket's tip when its step 3 says so; scripts/ci-run starts and waits on one.

ci_os() reads the runners CI's `os` job runs on from .claude/starter.json's text:
check.yml's `os` job and scripts/squash-ticket both ask it.

triage_labels() reads the tracker's labels from docs/agents/triage-labels.md.
is_doc() says which paths are docs: scripts/check's docs-only run and
scripts/squash-ticket both classify paths with it.

git_paths() and status() read git's paths with -z, never parsing quoted output.

run_hook() is the one driver of a tool-call hook (the PreToolUse
git_guardrails.py and data_guardrails.py, the PostToolUse python_style.py): it
reads the call, treats malformed input as nothing to check, turns an error in the
check into a systemMessage instead of a traceback, and with its context_event
option passes the check's text to Claude as additionalContext.

Ignored build output is regenerable (regenerable()): the names in CACHES plus those
the project lists in its owned .claude/regenerable, one per line. Only an ignored path
can be regenerable, so a listed name never hides a file git would commit. An ignored
folder holding no files at any depth (is_empty_tree(), read on disk; a symlink is
content) is no change either, so changes() drops both; `worktrees` is never listed,
since a non-empty .claude/worktrees/ holds real work.
"""

import contextlib
import errno
import json
import math
import os
import queue
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from typing import NamedTuple, Optional

MAIN = "main"
RULES = "Branch rules in docs/agents/issue-tracker.md"
WORKTREES = os.path.join(".claude", "worktrees")
# Set inside a git hook; they would point every git call at the wrong repo.
GIT_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR",
           "GIT_OBJECT_DIRECTORY")
# ignored paths that are only build or install output, so removing them loses nothing
CACHES = ("__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "node_modules",
          ".venv", "dist", ".angular", "test-results", "playwright-report", "build",
          "coverage")
# the project's own regenerable directory names (owned, seeded with comments only)
REGENERABLE = os.path.join(".claude", "regenerable")
# the commit status merge-pr --local-green posts; the ruleset requires it
CHECK_CONTEXT = "check"


def clean_git_env():
    for var in GIT_ENV:
        os.environ.pop(var, None)


# --- processes -------------------------------------------------------------------

def script(path, *args):
    """argv that starts the script at path with args on this OS. Windows cannot start a
    script by its #! line (WinError 193), so there a Python script runs under this
    interpreter and a shell script under sh (Git Bash's); elsewhere the #! line does."""
    argv = [str(path), *map(str, args)]
    if os.name != "nt" or not os.path.isfile(argv[0]):
        return argv
    with open(argv[0], "rb") as f:
        first = f.readline().decode("utf-8", "replace").rstrip()
    if not first.startswith("#!"):
        return argv
    if "python" in first:
        return [sys.executable, *argv]
    if first.endswith("sh"):
        return ["sh", *argv]
    return argv


def kill_tree(proc):
    """Kill proc and every process it started: its process group (started with
    start_new_session) on POSIX; on Windows, which has no killpg, its process tree."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       stdin=subprocess.DEVNULL, capture_output=True)
    else:
        os.killpg(proc.pid, signal.SIGKILL)


def run(argv, cwd, timeout=None, encoding=None):
    """Run argv in cwd; return (returncode, stdout, stderr), decoded with encoding (the
    locale's when None). On timeout kill its whole process group and return returncode
    None; one that can't start returns 127. On any other exception while it runs
    (Ctrl-C's KeyboardInterrupt included) kill the group, wait for it, and re-raise."""
    try:
        proc = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding=encoding, errors="replace",
                                start_new_session=True)
    except OSError as e:
        return 127, "", str(e)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        proc.communicate()
        return None, "", ""
    except BaseException:
        try:
            kill_tree(proc)
        except OSError:
            pass  # the whole group has already exited; the exception still propagates
        proc.wait()
        raise
    return proc.returncode, out, err


def git(cwd, *args, timeout=None):
    return run(["git", *args], cwd, timeout)


class GhFailed(RuntimeError):
    """A gh call that exited non-zero (gh_out()): str() names the call and the
    message; message, on one line, is gh's stderr, or its stdout when stderr is empty,
    or `no message (exit N)` when both are; for a gh killed by a signal it is
    `killed by signal N`, followed by any of that output. code is gh's exit status
    (negative: killed by that signal)."""

    def __init__(self, call, message, code):
        super().__init__(f"`{call}` failed: {message}")
        self.message, self.code = message, code


class GhTimeout(RuntimeError):
    """A gh call stopped at its timeout: it gave no answer, so what it asked for may
    still have happened."""


class Deadline:
    """A wait's bound, seconds from now."""

    def __init__(self, seconds):
        self.end = time.monotonic() + seconds

    def left(self):
        """Seconds until the bound; zero once it has passed, never less."""
        return max(0.0, self.end - time.monotonic())

    def expired(self):
        """Whether the bound has passed."""
        return self.left() == 0

    def sleep(self, seconds):
        """Sleep seconds, but never past the bound."""
        time.sleep(min(seconds, self.left()))


# A single gh call's bounds, in seconds: a read, a write (longer, since a write that
# times out is maybe made: CODING_STANDARDS.md, Outside services), and scripts/merge-pr's
# calls that wait on GitHub's own work (`pr merge`, `pr update-branch`).
GH_READ = 60
GH_WRITE = 120
GH_MERGE = 300
# Set, its value replaces every bound above, so a test waits seconds, not minutes.
GH_TIMEOUT_SETTING = "STARTER_GH_TIMEOUT"
GH_TIMEOUT_FLOOR = 1.0


def seconds_setting(name, default, floor):
    """default, or the environment variable name's value as seconds when it is set;
    ValueError, naming the setting, when that isn't a finite number of at least floor
    seconds. Each caller decides what a bad value does to it."""
    value = os.environ.get(name)
    if value is None:
        return default
    try:
        seconds = float(value)
    except ValueError:
        seconds = math.nan
    if not (math.isfinite(seconds) and seconds >= floor):
        raise ValueError(f"{name}={value!r} is not a number of seconds of at least "
                         f"{floor:g}: unset it, or set it to one")
    return seconds


def gh_timeout(seconds):
    """The timeout for a gh call bounded by seconds (GH_READ, GH_WRITE or GH_MERGE): seconds, or
    STARTER_GH_TIMEOUT's value when it is set. Read when a gh call is about to run, so
    a script that calls no gh never reads it; a value that isn't a finite number of at
    least GH_TIMEOUT_FLOOR seconds exits 2 naming the setting."""
    try:
        return seconds_setting(GH_TIMEOUT_SETTING, seconds, GH_TIMEOUT_FLOOR)
    except ValueError as e:
        print(e, file=sys.stderr)
        sys.exit(2)


def gh_out(cwd, *args, timeout=None):
    """gh's stdout, read as UTF-8 (as gh writes it); raise GhFailed naming the call on
    failure (its message: GhFailed), GhTimeout when it runs past timeout seconds
    (None: no limit)."""
    code, out, err = run(["gh", *args], cwd, timeout=timeout, encoding="utf-8")
    if code is None:
        raise GhTimeout(f"`{shlex.join(['gh', *args])}` stopped at the {timeout:.0f}s "
                        "deadline")
    if code != 0:
        said = one_line(err) or one_line(out)
        if code < 0:
            why = f"killed by signal {-code}" + (f": {said}" if said else "")
        else:
            why = said or f"no message (exit {code})"
        raise GhFailed(shlex.join(["gh", *args]), why, code)
    return out


def gh_json(cwd, *args, timeout=None):
    """gh's stdout parsed as JSON; raise as gh_out() does on failure (GhFailed) or at
    the timeout (GhTimeout), and ValueError naming the call when the output is not
    JSON."""
    out = gh_out(cwd, *args, timeout=timeout)
    try:
        return json.loads(out)
    except ValueError as e:
        raise ValueError(f"`{shlex.join(['gh', *args])}` gave no JSON: {e}") from None


def issue_comments(cwd, n, timeout):
    """Every comment on issue n, oldest first, each as GitHub's API gives it (body,
    id, html_url, ...). `gh api --paginate --slurp` prints an array of pages (and
    cannot be combined with --jq), so the pages are joined here. Raises as gh_json()
    does."""
    pages = gh_json(cwd, "api", f"repos/{{owner}}/{{repo}}/issues/{n}/comments",
                    "--paginate", "--slurp", timeout=timeout)
    return [c for page in pages for c in page]


# the cases: can_pass()'s docstring
_PASSING = re.compile(r"HTTP 5\d\d|HTTP 429|rate limit|timed? ?out|timeout|connection|"
                      r"connecting|could not resolve host|no such host|dial tcp|"
                      r"unexpected EOF|\bEOF\b|TLS handshake|network", re.IGNORECASE)
# a permanent failure, judged first, so a name in gh's message (a repo, a workflow, a
# branch) that holds a _PASSING word never makes it pass: can_pass()'s docstring
_PERMANENT = re.compile(r"HTTP 4(?!29)\d\d|could not resolve to an?\b|"
                        r"could not find any workflows", re.IGNORECASE)
# a URL gh echoes in its message (`HTTP 404: Not Found (https://…)`), whose owner, repo,
# branch or host the caller chose
_URL = re.compile(r"\bhttps?://[^\s()\"']*", re.IGNORECASE)


def can_pass(error):
    """Whether a failed gh call in a wait may pass when asked again: output that isn't
    JSON (ValueError, gh_json()); a gh killed by a signal (GhFailed.code below 0, e.g.
    out of memory); or gh's own message (GhFailed.message, never the call's arguments
    nor a URL gh echoes, whose names the caller chose) naming an HTTP 5xx, an HTTP 429
    or rate limit, or a network error (a timeout, a connection error, a DNS failure:
    `could not resolve host`, an EOF, a TLS handshake). Anything else won't: an auth
    error, any other HTTP 4xx, an unknown PR, run or workflow, an error that isn't a
    GhFailed; a message naming a permanent failure (an HTTP 4xx other than 429,
    `Could not resolve to a …`, `could not find any workflows`) never passes, even
    when a name in it holds one of the words above. A GhTimeout isn't judged here: a
    wait that retries a call cut short by its deadline says so itself."""
    if isinstance(error, ValueError):
        return True
    if isinstance(error, GhFailed):
        if error.code < 0:
            return True
        said = _URL.sub("", error.message)
        return not _PERMANENT.search(said) and bool(_PASSING.search(said))
    return False


def git_out(cwd, *args):
    """git's stdout, stripped; raise RuntimeError on failure."""
    code, out, err = git(cwd, *args)
    if code != 0:
        raise RuntimeError(f"git {' '.join(args)}: {one_line(err)}")
    return out.strip()


def git_paths(cwd, command, *args):
    """The NUL-separated fields of `git <command> -z <args>` in cwd: each path
    byte-for-byte as git stores it, decoded with surrogateescape (never quoted,
    never split on a space). As scripts/lib/check_step.git_paths, which a hooks
    module can't import, but raising RuntimeError on failure."""
    try:
        out = subprocess.run(["git", command, "-z", *args], cwd=cwd, capture_output=True,
                             stdin=subprocess.DEVNULL)
    except OSError as e:
        raise RuntimeError(f"git {command}: {one_line(e)}") from e
    if out.returncode != 0:
        raise RuntimeError(f"git {command} {' '.join(args)}: "
                           f"{one_line(out.stderr.decode('utf-8', 'replace'))}")
    return [f for f in out.stdout.decode("utf-8", "surrogateescape").split("\0") if f]


def status(cwd, *args):
    """One `XY path` entry per line `git status --porcelain <args>` would print in
    cwd, read with -z (git_paths), so the path is never quoted; a rename or copy is
    named by its new path."""
    fields, entries = git_paths(cwd, "status", "--porcelain", *args), []
    i = 0
    while i < len(fields):
        entries.append(fields[i])
        i += 2 if "R" in fields[i][:2] or "C" in fields[i][:2] else 1
    return entries


def shown(text):
    """text printable on any stream: a byte git's path held that isn't UTF-8
    (surrogateescape) as U+FFFD."""
    return text.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def one_line(text):
    return " ".join(str(text).split())


def main_checkout(here):
    """The main checkout of the repo holding here (from any worktree)."""
    common = git_out(here, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return os.path.dirname(os.path.normpath(common))  # git says C:/... on Windows


def read_config(here):
    """The project's .claude/starter.json, read from its main checkout; raise ValueError
    naming the problem when here is in no repo or the file can't be read as a JSON
    object."""
    try:
        root = main_checkout(here)
    except (RuntimeError, OSError) as e:
        raise ValueError(f"{here} is in no git repo, so there is no .claude/starter.json "
                         f"to read ({one_line(e)})") from e
    path = os.path.join(root, ".claude", "starter.json")
    try:
        with open(path, encoding="utf-8") as f:
            found = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"can't read {path}: {one_line(e)}") from e
    if not isinstance(found, dict):
        raise ValueError(f"{path} holds no JSON object")
    return found


def config(here):
    """The project's .claude/starter.json (read_config()); {} if none or unreadable."""
    try:
        return read_config(here)
    except ValueError:
        return {}


# the CI workflow scripts/squash-ticket waits on: the starter's, or a project's own
CI_WORKFLOW = "check.yml"
OWN_CI_WORKFLOW = "ci.yml"


class CiWorkflow(NamedTuple):
    name: str  # the workflow's file name
    configured: bool  # the project chose it: `"ci": "own"` or a `ci_workflow` key


def ci_workflow(found):
    """The project's CI workflow, from `found`, its .claude/starter.json as read_config()
    gives it: `ci_workflow` when set, else OWN_CI_WORKFLOW when `"ci"` is `"own"`, else
    CI_WORKFLOW, with `configured` true for either key, since then a wrong name is the
    project's to fix in starter.json. Raise ValueError when `ci_workflow` isn't a
    non-empty string. This is the rule's one home in code; `scripts/squash-ticket
    --ci-workflow` prints its name, for the implementer brief and agents to ask."""
    if "ci_workflow" in found:
        name = found["ci_workflow"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f".claude/starter.json key ci_workflow must be a workflow's "
                             f"file name (a non-empty string), not {name!r}")
        return CiWorkflow(name.strip(), True)
    if found.get("ci") == "own":
        return CiWorkflow(OWN_CI_WORKFLOW, True)
    return CiWorkflow(CI_WORKFLOW, False)


STARTER_JSON = ".claude/starter.json"  # its path in the repo, as git names it
DEFAULT_CI_OS = ["ubuntu-latest"]  # the runners when starter.json has no ci_os


def ci_os(text):
    """The runners CI's `os` job runs scripts/check on, from text, the contents of
    .claude/starter.json (None when there is no such file): its `ci_os`, or
    DEFAULT_CI_OS without the key. Raise ValueError naming the problem when the file is
    missing (the `os` job can't open it), isn't a JSON object, or `ci_os` isn't a
    non-empty list of non-empty strings. The rule's one home: check.yml's `os` job
    fails with that message, and scripts/squash-ticket reads it at a commit."""
    if text is None:
        raise ValueError(f"there is no {STARTER_JSON}, so CI's os job can't read ci_os")
    try:
        found = json.loads(text)
    except ValueError as e:
        raise ValueError(f"{STARTER_JSON} isn't JSON: {one_line(e)}") from e
    if not isinstance(found, dict):
        raise ValueError(f"{STARTER_JSON} holds no JSON object")
    oses = found.get("ci_os", DEFAULT_CI_OS)
    if not (isinstance(oses, list) and oses and all(isinstance(o, str) and o for o in oses)):
        raise ValueError(f"ci_os in {STARTER_JSON} must be a non-empty list of runner "
                         f"names, e.g. [\"ubuntu-latest\", \"windows-latest\"]; got "
                         f"{oses!r}")
    return oses


GH_RUN_LIST_COMMIT = "2.40.0"  # the first gh with `run list --commit` (cli/cli#8350)


class GhTooOld(RuntimeError):
    """This gh lacks a flag the call needs; trying again can't help."""


def runs_on_tip(cwd, branch, sha, ci, timeout=None):
    """The runs of workflow ci (a file name, ci_workflow()'s) on branch whose headSha
    is sha, newest first, as gh lists them: {databaseId, headSha, status, conclusion,
    url}. Right after a dispatch the newest run on the branch can be an older commit's,
    so a caller keys on the exact tip; gh is asked for that commit's runs (--commit), so
    newer runs on the branch never push them past --limit (gh GH_RUN_LIST_COMMIT or
    later; an older gh raises GhTooOld naming it). Raise RuntimeError when gh fails
    (GhTimeout past timeout seconds), ValueError when it prints no JSON."""
    try:
        runs = gh_json(cwd, "run", "list", "--branch", branch, "--commit", sha,
                       "--workflow", ci, "--json",
                       "databaseId,headSha,status,conclusion,url", "--limit", "20",
                       timeout=timeout)
    except RuntimeError as e:
        if "unknown flag: --commit" in str(e):
            raise GhTooOld(f"this gh has no `run list --commit`, which needs gh "
                               f"{GH_RUN_LIST_COMMIT} or later: upgrade gh") from e
        raise
    return [r for r in runs if r.get("headSha") == sha]


TRIAGE_LABELS = os.path.join("docs", "agents", "triage-labels.md")
_LABEL_ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*(.*?)\s*\|\s*$")


def triage_labels(root):
    """[(label, meaning)] for every row of a table in root's docs/agents/triage-labels.md
    whose first cell is a backquoted label, in order; None if the doc is absent. The
    doc is the one list of the tracker's labels: scripts/apply-ruleset creates them and
    scripts/squash-ticket refuses while one is missing."""
    try:
        with open(os.path.join(root, TRIAGE_LABELS)) as f:
            lines = f.read().splitlines()
    except OSError:
        return None
    return [(m.group(1), m.group(2)) for m in map(_LABEL_ROW.match, lines) if m]


# what is never a doc: a folder holding skills, settings, patches or check steps, and
# a doc that scripts parse
_NOT_DOC_FOLDERS = frozenset({".claude", ".agents", "scripts"})
_PARSED_DOC = ("docs", "agents", "triage-labels.md")


def is_doc(path):
    """Whether path (a repo path as git prints it with -z, `/`-separated) is a doc: it
    ends in `.md` (case-sensitive), no folder in it is named .claude, .agents or scripts
    (a file in scripts/check.d is a step), it isn't docs/agents/triage-labels.md at any
    depth, and it holds no newline (such a name is never taken for a doc). The rule's
    one home: scripts/check's docs-only run and scripts/squash-ticket both classify
    paths with it."""
    parts = path.split("/")
    return (path.endswith(".md") and "\n" not in path
            and _NOT_DOC_FOLDERS.isdisjoint(parts[:-1]) and tuple(parts[-3:]) != _PARSED_DOC)


def branch_of(directory):
    code, out, _ = git(directory, "symbolic-ref", "--quiet", "--short", "HEAD", timeout=5)
    return out.strip() if code == 0 else ""


# --- GitHub lookups --------------------------------------------------------------

class Failed(NamedTuple):
    """A gh lookup that gave no answer, and why."""
    why: str


def look_up(directory, wanted, seconds):
    """{name: gh's JSON answer, or Failed} for each {name: gh argv} in wanted, all run
    at once in directory and sharing one deadline of seconds."""
    deadline = Deadline(seconds)
    procs = {}
    for name, argv in wanted.items():
        try:
            procs[name] = subprocess.Popen(
                ["gh", *argv], cwd=directory, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                errors="replace", start_new_session=True)
        except OSError as e:
            procs[name] = Failed(f"failed: {one_line(e)}")
    answers = {}
    for name, proc in procs.items():
        if isinstance(proc, Failed):
            answers[name] = proc
            continue
        try:
            out, err = proc.communicate(timeout=deadline.left())
        except subprocess.TimeoutExpired:
            # kill the whole group: a child of gh holding the pipes would keep us waiting
            kill_tree(proc)
            proc.communicate()
            answers[name] = Failed(f"stopped at the {seconds}s deadline")
            continue
        if proc.returncode != 0:
            answers[name] = Failed(f"failed: {one_line(err) or 'exit ' + str(proc.returncode)}")
            continue
        try:
            answers[name] = json.loads(out)
        except ValueError:
            answers[name] = Failed("failed: gh gave no JSON")
    return answers


# --- finished branches -----------------------------------------------------------

def numbered(prefix, branch):
    """(n, is_review) for <prefix>-<n> or <prefix>-<n>-review, else None."""
    if not prefix:
        return None
    m = re.fullmatch(rf"{re.escape(prefix)}-(\d+)(-review)?", branch)
    return (m.group(1), bool(m.group(2))) if m else None


def guarded(prefix, branch):
    """Whether branch is a ticket branch of this project (<prefix>-*)."""
    return bool(prefix) and branch.startswith(f"{prefix}-")


def lookups(prefix, branch, issues=True):
    """{name: gh argv} of what assess() needs for branch. issues=False (a local
    tracker) skips the issue lookups: only the branch's PR can finish it."""
    found = {"prs": ["pr", "list", "--head", branch, "--state", "all",
                     "--json", "number,state,url,headRefOid"]}
    parts = numbered(prefix, branch)
    if parts and issues:
        n, review = parts
        found["issue"] = ["issue", "view", n, "--json", "number,state,parent"]
        if review:
            found["spec prs"] = ["pr", "list", "--head", f"{prefix}-{n}", "--state",
                                 "merged", "--json", "number,url"]
    return found


class Holder(NamedTuple):
    name: str  # as output names it, e.g. "origin/XX-17"
    ref: str


class Finished(NamedTuple):
    signal: str  # e.g. "PR #12 merged"
    why: str  # for a block reason, e.g. "its PR #12 has merged (<url>)"
    reopen: Optional[str]  # the issue to reopen instead, if any
    by_pr: bool  # finished by its own merged PR
    holders: list  # Holders its commits may have landed on


class Unknown(Exception):
    """A lookup the decision needs gave no answer."""


MAIN_HOLDER = Holder(f"origin/{MAIN}", f"refs/remotes/origin/{MAIN}")


def assess(prefix, branch, answers):
    """Finished if branch is finished, else a str saying why not. answers holds
    look_up()'s answers to lookups(prefix, branch); raise Unknown naming a needed one
    that failed."""
    def answer(name, what):
        got = answers.get(name)
        if got is None:
            return None
        if isinstance(got, Failed):
            raise Unknown(f"looking up {what} {got.why}")
        return got

    prs = answer("prs", "its PR")
    opened = [p for p in prs if p.get("state") == "OPEN"]
    if opened:
        return f"PR #{opened[0].get('number')} is open"
    merged = sorted((p for p in prs if p.get("state") == "MERGED"),
                    key=lambda p: p.get("number") or 0)
    if merged:
        pr = merged[-1]
        head = pr.get("headRefOid") or ""
        held = [Holder("the PR's head", head)] if head else []
        return Finished(f"PR #{pr.get('number')} merged",
                        f"its PR #{pr.get('number')} has merged ({pr.get('url')})",
                        None, True, held + [MAIN_HOLDER])
    why_not = f"PR #{prs[0].get('number')} is {str(prs[0].get('state')).lower()}" \
        if prs else "no PR"
    parts = numbered(prefix, branch)
    issue = answer("issue", f"issue #{parts[0]}") if parts else None
    if issue is None:
        return why_not
    n, review = parts
    if review:
        spec = n
    elif issue.get("parent"):
        spec = str(issue["parent"]["number"])
    else:
        return why_not  # a spec, or an issue with no spec: its PR alone decides
    holders = [Holder(f"origin/{prefix}-{spec}", f"refs/remotes/origin/{prefix}-{spec}"),
               MAIN_HOLDER]
    if issue.get("state") == "CLOSED":
        return Finished(f"issue #{n} closed", f"issue #{n} is closed", n, False, holders)
    if review:
        spec_prs = answer("spec prs", f"{prefix}-{spec}'s PR")
        if spec_prs:
            pr = spec_prs[0]
            return Finished(f"{prefix}-{spec}'s PR #{pr.get('number')} merged",
                            f"{prefix}-{spec}'s PR #{pr.get('number')} has merged "
                            f"({pr.get('url')})", None, False, holders)
    return f"{why_not}, and issue #{n} is open"


# --- catch-up --------------------------------------------------------------------

def fast_forward(main, seconds):
    """Fetch origin and fast-forward main if it safely can; return what happened."""
    if git(main, "remote", "get-url", "origin")[0] != 0:
        return "no origin remote yet; nothing to catch up"
    code, _, err = git(main, "fetch", "--quiet", "origin", timeout=seconds)
    if code is None:
        return f"not fast-forwarded: fetching origin stopped at the {seconds}s deadline"
    if code != 0:
        return f"not fast-forwarded: fetching origin failed: {one_line(err)}"
    target = git_out(main, "rev-parse", f"refs/remotes/origin/{MAIN}")
    branch = branch_of(main)
    if not branch:
        return "not fast-forwarded: the main checkout has no branch checked out"
    if branch != MAIN:
        return f"not fast-forwarded: the main checkout is on {branch}, not {MAIN}"
    changes = status(main, "--untracked-files=no")
    if changes:
        listed = shown(", ".join(c.lstrip() for c in changes))
        return f"not fast-forwarded: the main checkout has uncommitted changes: {listed}"
    if git_out(main, "rev-parse", f"refs/heads/{MAIN}") == target:
        return f"up to date with origin/{MAIN} at {target[:7]}"
    ahead = git_out(main, "rev-list", "--abbrev-commit", f"refs/heads/{MAIN}",
                    "--not", target)
    if ahead:
        return (f"not fast-forwarded: {MAIN} has commits origin/{MAIN} lacks: "
                f"{', '.join(ahead.split())}")
    git_out(main, "merge", "--ff-only", "--quiet", target)
    return f"fast-forwarded to origin/{MAIN} at {target[:7]}"


def worktrees(main, prefix):
    """(path, branch) of each worktree under .claude/worktrees on a <prefix>-* branch."""
    root = os.path.realpath(os.path.join(main, WORKTREES))
    found, path = [], None
    for line in git_out(main, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line.startswith("branch refs/heads/"):
            branch = line[len("branch refs/heads/"):]
            if guarded(prefix, branch) and \
                    os.path.dirname(os.path.realpath(path)) == root:
                found.append((path, branch))
    return found


def within(directory, path):
    return path == directory or path.startswith(directory + os.sep)


def working_in(directory):
    """'pid <n> (<name>)' of each other process whose working directory is in
    directory. Reads /proc; where there is none (macOS) it finds none."""
    found = []
    try:
        pids = [p for p in os.listdir("/proc") if p.isdigit()]
    except OSError:
        return found
    for pid in pids:
        if int(pid) == os.getpid():
            continue
        try:
            cwd = os.readlink(f"/proc/{pid}/cwd")
            with open(f"/proc/{pid}/comm") as f:
                name = f.read().strip()
        except OSError:
            continue  # gone, or not ours to read
        if within(directory, cwd):
            found.append(f"pid {pid} ({name})")
    return found


def listed_regenerable(tree):
    """The directory names tree's .claude/regenerable lists (blank lines and # comments
    skipped); () when it has none."""
    try:
        with open(os.path.join(tree, REGENERABLE)) as f:
            lines = f.read().splitlines()
    except OSError:
        return ()
    return tuple(name.strip().strip("/") for name in lines
                 if name.strip() and not name.strip().startswith("#"))


def regenerable(entry, names=()):
    """Whether a status() entry run with --ignored=matching is ignored build or
    install output, which removing a worktree loses nothing by deleting: a path with a
    part named in CACHES or names, a .pyc or an .egg-info."""
    path = entry[3:].rstrip("/")
    return entry.startswith("!! ") and (path.endswith(".pyc") or any(
        part in CACHES or part in names or part.endswith(".egg-info")
        for part in path.split("/")))


def is_empty_tree(folder):
    """Whether folder is a real folder holding nothing but folders, at any depth. A
    symlink, to anything, is content and is not followed. Walked with a stack, so no
    depth is too deep."""
    if os.path.islink(folder):
        return False
    stack = [folder]
    while stack:
        try:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    if not entry.is_dir(follow_symlinks=False):
                        return False
                    stack.append(entry.path)
        except OSError:  # gone, not a folder, unreadable: assume it holds work
            return False
    return True


def changes(path, untracked_all=False):
    """Uncommitted changes, untracked and ignored files in path, but not build output
    (regenerable()) and not an ignored folder holding no files (is_empty_tree()):
    git prints the same `!! dir/` line for an empty folder and a full one, so that is
    read on disk."""
    extra = ["--untracked-files=all"] if untracked_all else []
    names = listed_regenerable(path)
    return [entry for entry in status(path, "--ignored=matching", *extra)
            if not regenerable(entry, names)
            and not (entry.startswith("!! ") and entry.endswith("/")
                     and is_empty_tree(os.path.join(path, entry[3:])))]


def is_commit(main, ref):
    return bool(ref) and git(main, "cat-file", "-e", f"{ref}^{{commit}}")[0] == 0


def holds_content(main, holder, branch):
    """Whether merging branch into holder changes nothing (as after a squash merge);
    None when that merge conflicts, so it can't tell."""
    code, out, err = git(main, "merge-tree", "--write-tree", holder, f"refs/heads/{branch}")
    if code == 1:
        return None
    if code != 0:
        raise RuntimeError(f"git merge-tree {holder} {branch}: {one_line(err)}")
    return out.split()[:1] == [git_out(main, "rev-parse", f"{holder}^{{tree}}")]


def prune_one(main, here, path, branch, done):
    """Remove path's worktree and branch, finished by done, unless that loses work."""
    dirty = changes(path)
    if dirty:
        listed = shown(", ".join(c.lstrip() for c in dirty))
        return f"kept: {done.signal}, but it has uncommitted changes: {listed}"
    holders = [h for h in done.holders if is_commit(main, h.ref)]
    unheld = git_out(main, "rev-list", "--abbrev-commit", f"refs/heads/{branch}",
                     "--not", *(h.ref for h in holders))
    held = {h.name: holds_content(main, h.ref, branch) for h in holders} if unheld else {}
    if unheld and True not in held.values():
        conflicted = [name for name, holds in held.items() if holds is None]
        if conflicted:
            return (f"kept: {done.signal}, but merging it into {' or '.join(conflicted)} "
                    "conflicts, so it can't confirm its commits landed. If its work is "
                    f"in, remove it by hand: git worktree remove {path} && "
                    f"git branch -D {branch}")
        names = [h.name for h in done.holders]
        where = f"neither {' nor '.join(names)}" if len(names) > 1 else f"not {names[0]}"
        return (f"kept: {done.signal}, but it has unpushed commits, in {where}: "
                f"{', '.join(unheld.split())}")
    directory = os.path.realpath(path)
    if within(directory, os.path.realpath(here)):
        return f"kept: {done.signal}, but you are inside it"
    running = working_in(directory)
    if running:
        return (f"kept: {done.signal}, but a running process is working in it: "
                f"{', '.join(running)}")
    git_out(main, "worktree", "remove", path)
    git_out(main, "branch", "--quiet", "-D", branch)
    return f"removed worktree and branch: {done.signal}"


def catch_up(here, seconds):
    """Fetch origin, fast-forward main in the main checkout when nothing can be lost,
    then prune finished <prefix>-* worktrees under .claude/worktrees. The fetch and the
    GitHub lookups share seconds. Returns one line per step: main, then each worktree.
    Never changes a ref other than main and the pruned branches."""
    deadline = Deadline(seconds)
    main = main_checkout(here)
    settings = config(here)
    prefix = settings.get("prefix")
    lines = []
    try:
        lines.append("main: " + fast_forward(main, seconds))
    except Exception as e:
        lines.append(f"main: not fast-forwarded: {one_line(e)}")
    if not prefix:
        lines.append("worktrees: none pruned: .claude/starter.json names no ticket prefix")
        return lines
    trees = worktrees(main, prefix)
    issues = settings.get("tracker") != "local"
    wanted = {(branch, name): argv for _, branch in trees
              for name, argv in lookups(prefix, branch, issues).items()}
    answers = look_up(main, wanted, deadline.left()) if wanted else {}
    for path, branch in trees:
        mine = {name: a for (b, name), a in answers.items() if b == branch}
        try:
            done = assess(prefix, branch, mine)
            if isinstance(done, str):
                lines.append(f"{branch}: left alone: {done}")
            else:
                lines.append(f"{branch}: " + prune_one(main, here, path, branch, done))
        except Unknown as e:
            lines.append(f"{branch}: left alone: {e}")
        except Exception as e:
            lines.append(f"{branch}: kept: {one_line(e)}")
    return lines


# --- setting up and checking a worktree --------------------------------------------

def set_up(tree, say=print, env=None, piped=False):
    """Run tree's scripts/setup in tree, as CI does before scripts/check; return
    whether it passed (True when tree has none). Its output goes to this process's.
    env, when given, replaces this process's environment for it. piped: its output
    passes through this process (tee() with no log), so a reader of this process's
    stdout that goes away mid-setup (`| head`) mutes it instead of killing setup with
    SIGPIPE."""
    exe = os.path.join(tree, "scripts", "setup")
    if not os.path.exists(exe):
        return True
    say(f"running scripts/setup in {tree}")
    try:
        if piped:
            code = tee(script(exe), tree, None, env)
        else:
            code = subprocess.run(script(exe), cwd=tree, env=env).returncode
    except OSError as e:
        say(f"scripts/setup could not start in {tree}: {one_line(e)}")
        return False
    if code != 0:
        say(f"scripts/setup failed in {tree} (exit {code})")
    return code == 0


class LogFailed(Exception):
    """tee() could not write its log; the command it ran is stopped."""


# The errnos, besides BrokenPipeError's, that a write fails with once its reader is
# gone: on Windows EINVAL, as its C runtime reports ERROR_NO_DATA, a pipe whose reader
# has closed; elsewhere none, since EINVAL there is a real write error (an O_DIRECT
# file, procfs).
CLOSED_PIPE_ERRNOS = frozenset({errno.EINVAL}) if os.name == "nt" else frozenset()


def is_closed_pipe(error):
    """Whether OSError error is a write's reader having gone: a BrokenPipeError, or an
    errno in CLOSED_PIPE_ERRNOS (EINVAL, only on Windows)."""
    return isinstance(error, BrokenPipeError) or error.errno in CLOSED_PIPE_ERRNOS


def mute(stream):
    """Point stream (sys.stdout or sys.stderr) at the null device: its reader is gone
    (is_closed_pipe()), so later writes, this process's and its children's, go nowhere
    instead of failing."""
    null = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(null, stream.fileno())
    finally:
        os.close(null)


@contextlib.contextmanager
def muting(stream):
    """Run the block's writes to stream; when one fails because stream's reader is
    gone (is_closed_pipe()), mute stream and go on after the block. Any other OSError
    is raised."""
    try:
        yield
    except OSError as e:
        if not is_closed_pipe(e):
            raise
        mute(stream)


def say(line):
    """A line of progress on stdout; once its reader is gone (`| head`), none."""
    with muting(sys.stdout):
        print(line, flush=True)


def warn(text):
    """text on stderr; once its reader is gone, nowhere."""
    with muting(sys.stderr):
        print(text, file=sys.stderr, flush=True)


def _echo(chunk):
    with muting(sys.stdout):  # once the caller stops reading, the log still gets it all
        sys.stdout.buffer.write(chunk)
        sys.stdout.buffer.flush()


# Seconds tee() waits for more output once its command has exited: a child it left
# running with the command's stdout (a daemon started with `&`) would hold the pipe open
# forever. Output already read by then is always kept.
TEE_DRAIN = 1.0


def _pump(pipe, chunks, stop):
    """Put each chunk read from pipe on chunks until stop is set (later chunks are read
    and dropped, so a writer never blocks on a full pipe), then None at end of file or
    on a read error, then close pipe. Runs in tee()'s reader thread, which alone owns
    pipe."""
    with pipe:
        try:
            for chunk in iter(lambda: os.read(pipe.fileno(), 65536), b""):
                if not stop.is_set():
                    chunks.put(chunk)
        except OSError:
            pass
        chunks.put(None)


def tee(argv, cwd, log, env=None):
    """Run argv in cwd and return its exit code. Its stdout and stderr, combined, stream
    to this process's stdout and, unless log is None, are copied as they come to the
    file log, truncated first: a caller that cuts this process's output (`| tail`)
    never cuts the log, and one that stops reading it (`| head`) never stops the
    command. Reading stops at the end of the output, or TEE_DRAIN seconds after argv
    exits while a child it left running still holds its stdout: what was read by then
    is all copied, however slow this process's reader; the child keeps running, and
    what it writes later goes nowhere. The log is opened only once argv
    has started, so it exists only for a command that ran. Raises OSError when argv
    can't start, and LogFailed when the log can't be written, after killing argv and
    everything it started (so too on any other exception, Ctrl-C included): nothing
    keeps running in a tree the caller then resets or removes. argv runs in its own
    session (start_new_session), with stdin from the null device, so a terminal's
    Ctrl-C reaches it only as kill_tree()'s SIGKILL: its own INT or TERM traps don't
    run."""
    with muting(sys.stdout):
        sys.stdout.flush()
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            start_new_session=True)
    chunks, stop = queue.Queue(), threading.Event()
    reader = threading.Thread(target=_pump, args=(proc.stdout, chunks, stop), daemon=True)
    reader.start()
    try:
        try:
            # unbuffered: nothing left to flush on close
            copy = open(os.devnull if log is None else log, "wb", buffering=0)
        except OSError as e:
            raise LogFailed(f"can't write the log {log}: {e}") from e
        with copy:
            for chunk in _chunks(proc, chunks, stop):
                try:
                    view = memoryview(chunk)
                    while view:
                        view = view[copy.write(view):]
                except OSError as e:
                    raise LogFailed(f"writing the log {log} failed: {e}") from e
                _echo(chunk)
    except BaseException:
        try:
            kill_tree(proc)
        except OSError:
            pass  # it and everything it started have already exited
        proc.wait()
        raise
    return proc.wait()


def _chunks(proc, chunks, stop):
    """tee()'s output chunks from its reader thread's queue, until end of file. Once
    proc has exited, waiting for more is bounded by TEE_DRAIN: then stop is set and
    what is already queued is yielded, never dropped."""
    until = None
    while True:
        if until is None and proc.poll() is not None:
            until = time.monotonic() + TEE_DRAIN
        wait = 0.1 if until is None else until - time.monotonic()
        try:
            chunk = chunks.get(timeout=wait) if wait > 0 else chunks.get_nowait()
        except queue.Empty:
            if wait > 0:
                continue
            stop.set()
            yield from _queued(chunks)
            return
        if chunk is None:
            return
        yield chunk


def _queued(chunks):
    """The chunks already on the queue, up to end of file."""
    while True:
        try:
            chunk = chunks.get_nowait()
        except queue.Empty:
            return
        if chunk is None:
            return
        yield chunk


def check_locally(main, sha, say=print, log=None):
    """Set up (set_up()) then run scripts/check on commit sha, in a throwaway worktree;
    return whether both passed. Their output goes to this process's. Both run with
    CI=1, as in CI, so scripts/check runs the CI-only steps (scripts/check.d/ci/) too:
    a local green stands in for CI's and must not check less. With log, a path, the
    check's output is also copied there (tee()); the file is written only once the
    check starts, never when setup fails or sha has no scripts/check. With log, setup's
    output is piped too (set_up(piped=True)), so the caller's stdout may close early."""
    env = {**os.environ, "CI": "1"}
    tmp = tempfile.mkdtemp(prefix="local-green-")
    path = os.path.join(tmp, "tree")
    try:
        git_out(main, "worktree", "add", "--quiet", "--detach", path, sha)
        exe = os.path.join(path, "scripts", "check")
        if not os.path.exists(exe):
            say(f"local green: {sha[:12]} has no scripts/check")
            return False
        if not set_up(path, say, env, piped=log is not None):  # it says why
            return False
        say(f"local green: running scripts/check on {sha[:12]} with CI=1, as CI does, "
            "so its CI-only steps (scripts/check.d/ci/) run too")
        if log is None:
            code = subprocess.run(script(exe), cwd=path, env=env).returncode
        else:
            code = tee(script(exe), path, log, env)
        if code != 0:
            say(f"local green: scripts/check failed on {sha[:12]}")
            return False
        return True
    finally:
        git(main, "worktree", "remove", "--force", path)
        shutil.rmtree(tmp, ignore_errors=True)
        git(main, "worktree", "prune")


def post_check_status(main, sha, why):
    """Post commit status `check` = success on sha, bounded by gh_timeout(GH_WRITE);
    return None, or why it failed."""
    code, out, err = run(["gh", "api", "--method", "POST",
                          f"repos/{{owner}}/{{repo}}/statuses/{sha}",
                          "-f", "state=success", "-f", f"context={CHECK_CONTEXT}",
                          "-f", f"description={why}"], main,
                         timeout=gh_timeout(GH_WRITE))
    if code != 0:
        return one_line(err or out) or "gh api timed out"
    return None


def run_hook(name, check, context_event=None):
    """Run the hook name, a PreToolUse or PostToolUse hook: check(tool_name,
    tool_input, cwd, notes) on the tool call that is JSON on stdin. Input that isn't
    a call (not JSON, not an object, or a tool_input that isn't an object) is nothing
    to check. An exception from check, or from reading the cwd when the call names
    none, lets the call through with a note naming name, so a bug in a hook never
    blocks all work and is never silent; a PreToolUse check blocks with sys.exit(2).

    With context_event (the hook's event, "PostToolUse"), the text check returns,
    when it returns any, is for Claude: it goes out as hookSpecificOutput's
    additionalContext under that hookEventName. Notes go out as a systemMessage,
    for the user. Both share the one JSON object printed on stdout; with neither,
    nothing is printed."""
    try:
        data = json.loads(sys.stdin.read())
    except ValueError:  # a UnicodeDecodeError too
        return
    if not isinstance(data, dict) or not isinstance(data.get("tool_input"), dict):
        return
    notes = []
    context = None
    try:
        cwd = data.get("cwd")
        if not (isinstance(cwd, str) and cwd):
            cwd = os.getcwd()  # raises when the process's own directory is gone
        context = check(data.get("tool_name"), data["tool_input"], cwd, notes)
    except Exception as error:  # noqa: BLE001  (any bug: report it, never block)
        notes.append(f"{name} could not check this call, so it was let through "
                     f"unchecked: {type(error).__name__}: {one_line(error)}")
    answer = {}
    if context_event and context:
        answer["hookSpecificOutput"] = {"hookEventName": context_event,
                                        "additionalContext": context}
    if notes:
        answer["systemMessage"] = " ".join(dict.fromkeys(notes))
    if answer:
        print(json.dumps(answer))
