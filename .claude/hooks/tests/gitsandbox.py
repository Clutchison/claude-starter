"""A throwaway git setup and a fake `gh`, for tests that run hooks and scripts as
processes. Not a test module; the hook and script tests import it.

`GitSandbox()` builds, in a temp dir (removed by `close()`):

- `origin/`: a bare repo, the clone's `origin`;
- `repo/`: the main checkout, on `main`, with a root commit holding
  `.claude/starter.json` (prefix `XX`, tracker github), pushed to `origin`;
- `bin/gh`: a fake `gh`, first on `PATH` in `sandbox.env`.

`run(argv, ...)` runs a real executable with that environment, so git and gh calls
inside it hit the sandbox, never a real repo or GitHub. HOME and git's global and
system config are isolated too.

`FAKE_UVX` is a fake uvx's script, for the style step's tests and the style hook's
(its comment says what it does); `FakeUvx` installs it in a folder and reads what it
recorded, and `no_uvx_path` makes a PATH with no uvx on it.

`HookCase` is the base of a hook's tests: `hook()` runs the hook named by its HOOK on
one tool call in the sandbox `self.s` (its subclass's setUp builds it), and
`blocked()` and `allowed()` assert its exit.

Windows
-------
Windows cannot start a script by its `#!` line (WinError 193), so there `run` (and
`command`) starts a Python script as `[sys.executable, script]` and a shell script as
`["sh", script]`; elsewhere it starts the script itself, as a hook or CI does. A temp
tree with git's read-only object files is removed by `remove_tree`, which clears the
read-only bit and retries (WinError 5 otherwise).

Fake `gh`
---------
Every call appends its argv as a JSON line to `gh-calls` (`gh_calls()`). It answers
from the JSON state file `gh-state.json`, which `set_gh(**keys)` updates:

- `prs`: list of PRs, each {number, state, headRefName, baseRefName, headRefOid,
  mergeStateStatus, url}. Optional `states` / `statuses`: lists popped one per
  `pr view` into `state` / `mergeStateStatus` (the last one stays), to script a wait.
  Optional `after_update`: fields `pr update-branch` sets (it also sets
  mergeStateStatus CLEAN).
  `pr view [<n>|<branch>]` (no selector: the cwd's branch) and
  `pr list --head <b> --state <s>` read them.
- `issues`: {"<n>": {title, state, parent, labels, comments}}; an issue not listed is
  OPEN, titled "Ticket <n>", with no parent, labels or comments. `labels` is a list of
  names; `comments` a list of {id, body, html_url}, oldest first. `issue create` prints
  a new URL (from `next_issue`). `issue comment <n> --body <b>` (or `--body-file <f>`)
  appends a comment with the next id (from `next_comment`) and prints its URL.
  `api repos/{owner}/{repo}/issues/<n>` prints {number, title, state, labels: [{name}]};
  `api .../issues/<n>/comments` prints the comments, or with `--slurp` an array of
  pages of `page_size` (default 30) each, as `--paginate --slurp` does;
  `api -X PATCH .../issues/comments/<id> -F body=@<file>` (or `-f body=<text>`)
  replaces that comment's body and prints it.
- `runs`: list of {headBranch, headSha, status, conclusion, databaseId, url,
  workflowName}, newest first, for `run list --branch <b> [--commit <sha>]
  [--workflow <w>]` (a run with no `workflowName` matches any `--workflow`). Optional
  `statuses`: a list popped one per `run list` that lists the run into `status` (the
  last one stays), to script a wait; `conclusion` reads "" until `status` is
  "completed", as gh's does. Optional `hidden`: the run is left out of the next n
  such listings, as a dispatched run that GitHub hasn't listed yet.
- `on_dispatch`: fields of the run `workflow run <w> --ref <b>` adds at the front of
  `runs` (default {"status": "queued", "conclusion": ""}; `appear_after` sets
  `hidden`), on the commit origin's `<b>` points at (`git ls-remote`, from the cwd),
  numbered 500, 501 and on (the fake keeps the next number in its own `next_run`),
  with `workflowName` <w> and a url under
  https://github.com/<repo>/actions/runs/.
- `on_call`: {prefix: {key: value}}: each call matching prefix (e.g. "pr merge")
  first merges those keys into this state, so that call and every later one see
  them; a failure meant only for the calls after a script's first step (merge-pr's
  wait reads, the read after `pr update-branch`) is set this way.
- `rulesets`: what `gh api repos/<r>/rulesets` lists. `repo`: "owner/name".
- `labels`: names `label list` lists; starts as every label docs/agents/triage-labels.md
  lists (`workflow.triage_labels()`), so the fixture cannot drift from the doc.
- `unknown_flags`: flags this gh lacks: a call passing one prints gh's
  "unknown flag: <flag>" and exits 1, as an older gh does.
- `fail`: list of command prefixes (e.g. "pr view") that print an error and exit 1;
  `fail_times`: {prefix: n} fails only the next n such calls; `fail_stderr`: what
  those failures print (default "gh: fake failure"); `land_then_fail`:
  {prefix: n} does the next n such calls, then prints an error and exits 1, as a `gh`
  write that errors after it landed; `fail_stdout`: what those failures print on
  stdout (default nothing); `kill_times`: {prefix: n} kills the next n such calls
  with SIGKILL (POSIX), as earlyoom does, after printing `kill_stdout` (default
  nothing) on stdout; `not_json`: prefixes that print non-JSON and exit
  0; `hang`: prefixes that sleep 60s (in a child) first; `slow`: {prefix: seconds}
  sleeps that long, then answers; `land_then_hang`: {prefix: n} does the next n such
  calls, then sleeps 60s (in a child) before exiting, as a `gh` write that landed but
  whose answer never came.

Any other call (`issue close`, `pr merge`, `api --method POST ...`) succeeds silently;
assert on it through `gh_calls()`.

Shared test helpers
-------------------
- `FAST_GH`: the env that sets `workflow.GH_TIMEOUT_SETTING` to 1, so a script's every
  gh call is bounded at about 1 s; a run passes it with `run(..., env=FAST_GH)`.
- `GhTimedOut`: a mixin whose `timed_out(out, call)` asserts a script stopped at that
  1 s bound on the gh call `call` (a prefix such as "pr view"): exit 1, the call quoted,
  no traceback, in under half of `gh_delay`, the fake's delay (60, its `hang`; a test
  that slows gh with `slow` sets it to that delay).
- `load_script(path)`: a script with no `.py` suffix loaded as a module, writing no
  `__pycache__` beside it.
- `leading_comments(path)`: a script's leading comment block, the lines after its `#!`
  line up to the first not starting with `#`, where `scripts/check` reads a step's
  `# reads: docs`.
- `stub_step(path, name)`: the body of a stand-in for the check step at path, under
  `name`: its leading comment block, then `echo <name> ran`, so a test sees whether
  `scripts/check` ran it.
"""

import importlib.machinery
import importlib.util
import io
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The project root: a built project, or template/code in the starter repo
ROOT = HERE.parents[2]
PREFIX = "XX"

sys.path.insert(0, str(HERE.parent))
import workflow  # noqa: E402  (the hooks' module: how a script is started on this OS)

FAKE_GH = r'''
import contextlib, json, os, subprocess, sys, time

args = sys.argv[1:]
env = os.environ


@contextlib.contextmanager
def locked():
    """Hold the sandbox's gh lock: gh calls run in parallel (look_up), and on Windows
    an append is a seek then a write, so two calls could overwrite each other's line."""
    with open(os.path.join(os.path.dirname(env["FAKE_GH_LOG"]), "gh-lock"), "a+b") as f:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
            yield


with locked():
    with open(env["FAKE_GH_LOG"], "a") as f:
        f.write(json.dumps(args) + "\n")
path = env["FAKE_GH_STATE"]
with locked():
    with open(path) as f:
        state = json.load(f)


def save():
    with locked():
        with open(path, "w") as f:
            json.dump(state, f)


def matches(prefixes):
    return next((p for p in prefixes if args[:len(p.split())] == p.split()), None)


for prefix, keys in state.get("on_call", {}).items():
    if args[:len(prefix.split())] == prefix.split():
        state.update(keys)
        save()
unknown = next((a for a in args if a in state.get("unknown_flags", [])), None)
if unknown:
    print(f"unknown flag: {unknown}\n\nUsage:  gh {' '.join(args[:2])} [flags]",
          file=sys.stderr)
    sys.exit(1)
slow = matches(list(state.get("slow", {})))
if slow:
    time.sleep(state["slow"][slow])
hit = matches(state.get("hang", []))
if hit:
    child = subprocess.Popen(["sleep", "60"])
    child.wait()
hit = matches(state.get("fail", []))
times = state.get("fail_times", {})
once = matches([p for p, n in times.items() if n > 0])
if once:
    times[once] -= 1
    save()
if hit or once:
    print(state.get("fail_stdout", ""), end="")
    print(state.get("fail_stderr", "gh: fake failure"), file=sys.stderr)
    sys.exit(1)
kills = state.get("kill_times", {})
kill = matches([p for p, n in kills.items() if n > 0])
if kill:
    kills[kill] -= 1
    save()
    print(state.get("kill_stdout", ""), end="", flush=True)
    import signal
    os.kill(os.getpid(), signal.SIGKILL)
if matches(state.get("not_json", [])):
    print("<html>not JSON</html>")
    sys.exit(0)
landed = state.get("land_then_fail", {})
fail_after = matches([p for p, n in landed.items() if n > 0])
if fail_after:
    landed[fail_after] -= 1
    save()
hanging = state.get("land_then_hang", {})
hang_after = matches([p for p, n in hanging.items() if n > 0])
if hang_after:
    hanging[hang_after] -= 1
    save()


def option(name, default=None):
    return args[args.index(name) + 1] if name in args[:-1] else default


def positional(start):
    rest = args[start:]
    i = 0
    while i < len(rest):
        if rest[i].startswith("-"):
            i += 2
            continue
        return rest[i]
    return None


def method():
    return option("-X", option("--method", "GET")).upper()


def emit(value):
    """Print value as JSON in raw UTF-8, as `gh api` does, whatever the locale."""
    sys.stdout.buffer.write((json.dumps(value, ensure_ascii=False) + "\n").encode("utf-8"))


def field(name):
    """The value of `-f name=v` or `-F name=v` (`-F name=@file` reads the file)."""
    for flag, value in zip(args, args[1:]):
        if flag in ("-f", "-F", "--raw-field", "--field") and value.startswith(name + "="):
            value = value[len(name) + 1:]
            if flag in ("-F", "--field") and value.startswith("@"):
                with open(value[1:], encoding="utf-8") as f:
                    return f.read()
            return value
    return None


def issue_of(n):
    """Issue n's state, created when absent, to write to."""
    return state.setdefault("issues", {}).setdefault(str(n), {})


def issue_read(n):
    """Issue n's state as listed, or {} when it isn't; never writes."""
    return state.get("issues", {}).get(str(n), {})


def all_comments():
    return [c for issue in state.get("issues", {}).values()
            for c in issue.get("comments", [])]


def api():
    path = next((a for a in args[1:] if a.startswith("repos/")), args[1])
    parts = path.split("/")
    if path.endswith("/rulesets") and method() == "GET":
        print(json.dumps(state.get("rulesets", [])))
    elif parts[-2:-1] == ["issues"] and parts[-1].isdigit() and method() == "GET":
        n = parts[-1]
        issue = {"number": int(n), "title": f"Ticket {n}", "state": "OPEN"}
        issue.update({k: v for k, v in issue_read(n).items()
                      if k in ("title", "state")})
        issue["labels"] = [{"name": name}
                           for name in issue_read(n).get("labels", [])]
        print(json.dumps(issue))
    elif parts[-1] == "comments" and parts[-2].isdigit() and method() == "GET":
        comments = issue_read(parts[-2]).get("comments", [])
        if "--slurp" in args:
            size = state.get("page_size", 30)
            pages = [comments[i:i + size] for i in range(0, len(comments), size)] or [[]]
            emit(pages)
        else:
            emit(comments)
    elif parts[-3:-1] == ["issues", "comments"] and method() == "PATCH":
        comment = next((c for c in all_comments() if str(c["id"]) == parts[-1]), None)
        if comment is None:
            print("gh: Not Found (HTTP 404)", file=sys.stderr)
            return 1
        comment["body"] = field("body")
        save()
        emit(comment)
    else:
        print("{}")
    return 0


def comment(n):
    body = option("--body")
    if body is None and option("--body-file") is not None:
        with open(option("--body-file"), encoding="utf-8") as f:
            body = f.read()
    cid = state.get("next_comment", 1000)
    state["next_comment"] = cid + 1
    url = (f"https://github.com/{state.get('repo', 'example/repo')}/issues/{n}"
           f"#issuecomment-{cid}")
    issue_of(n).setdefault("comments", []).append({"id": cid, "body": body, "html_url": url})
    save()
    print(url)


def list_runs(branch, commit, workflow):
    listed = []
    for run in state.get("runs", []):
        if run.get("headBranch") != branch or commit not in (None, run.get("headSha")) or \
                workflow not in (None, run.get("workflowName", workflow)):
            continue
        if run.get("hidden", 0) > 0:
            run["hidden"] -= 1
            continue
        if run.get("statuses"):
            run["status"] = run["statuses"].pop(0) if len(run["statuses"]) > 1 \
                else run["statuses"][0]
        shown = {k: v for k, v in run.items() if k not in ("statuses", "hidden")}
        if shown.get("status") != "completed":
            shown["conclusion"] = ""
        listed.append(shown)
    save()
    print(json.dumps(listed))


def dispatch(workflow, ref):
    out = subprocess.run(["git", "ls-remote", "origin", f"refs/heads/{ref}"],
                         capture_output=True, text=True)
    if out.returncode != 0 or not out.stdout.split():
        print(f"could not create workflow dispatch event: no ref {ref}", file=sys.stderr)
        sys.exit(1)
    n = state.get("next_run", 500)
    state["next_run"] = n + 1
    run = {"status": "queued", "conclusion": "", **state.get("on_dispatch", {})}
    run["hidden"] = run.pop("appear_after", 0)
    run.update({"databaseId": n, "headBranch": ref, "headSha": out.stdout.split()[0],
                "workflowName": workflow,
                "url": f"https://github.com/{state.get('repo', 'example/repo')}"
                       f"/actions/runs/{n}"})
    state.setdefault("runs", []).insert(0, run)
    save()


def find_pr(selector):
    if selector is None:
        out = subprocess.run(["git", "branch", "--show-current"],
                             capture_output=True, text=True)
        selector = out.stdout.strip()
    for pr in state.get("prs", []):
        if str(pr["number"]) == selector or pr.get("headRefName") == selector:
            return pr
    return None


def main():
    cmd = args[:2]
    if cmd == ["pr", "view"]:
        pr = find_pr(positional(2))
        if pr is None:
            print("no pull requests found", file=sys.stderr)
            return 1
        for many, one in (("states", "state"), ("statuses", "mergeStateStatus")):
            if pr.get(many):
                pr[one] = pr[many].pop(0) if len(pr[many]) > 1 else pr[many][0]
        save()
        print(json.dumps({k: v for k, v in pr.items()
                          if k not in ("states", "statuses", "after_update")}))
    elif cmd == ["pr", "list"]:
        head = option("--head", "")
        wanted = option("--state", "open").upper()
        print(json.dumps([p for p in state.get("prs", []) if p.get("headRefName") == head
                          and wanted in ("ALL", p.get("state"))]))
    elif cmd == ["pr", "update-branch"]:
        pr = find_pr(positional(2))
        pr.update(pr.get("after_update", {}))
        pr["mergeStateStatus"] = "CLEAN"
        save()
    elif cmd == ["issue", "view"]:
        n = positional(2)
        issue = {"number": int(n), "title": f"Ticket {n}", "state": "OPEN", "parent": None}
        issue.update({k: v for k, v in issue_read(n).items()
                      if k not in ("comments", "labels")})
        if isinstance(issue.get("parent"), int):
            issue["parent"] = {"number": issue["parent"]}
        print(json.dumps(issue))
    elif cmd == ["issue", "comment"]:
        comment(positional(2))
    elif cmd == ["issue", "create"]:
        n = state.get("next_issue", 100)
        state["next_issue"] = n + 1
        save()
        print(f"https://github.com/{state.get('repo', 'example/repo')}/issues/{n}")
    elif cmd == ["run", "list"]:
        list_runs(option("--branch"), option("--commit"), option("--workflow"))
    elif cmd == ["workflow", "run"]:
        dispatch(positional(2), option("--ref"))
    elif cmd == ["label", "list"]:
        print(json.dumps([{"name": n} for n in state.get("labels", [])]))
    elif cmd == ["repo", "view"]:
        print(json.dumps({"nameWithOwner": state.get("repo", "example/repo")}))
    elif args[:1] == ["api"]:
        return api()
    return 0


code = main()
if hang_after:
    subprocess.Popen(["sleep", "60"]).wait()
if fail_after:
    print("gh: fake failure after the call landed", file=sys.stderr)
    code = 1
sys.exit(code)
'''


# A fake uvx, for the tests of check.d/16-python-style and of the hook that runs it
# (python_style.py). It appends its arguments to `calls` in the folder FAKE_UVX_DIR
# names, as one JSON line, then prints `output` and exits `code` (from that folder's
# `reply.json`, as ruff reports), or, when `fail_on` names a file, exits `code` only
# for a run given it (0 otherwise). `ruff --version` exits `version_code` instead: uv
# exits 1 when it can't fetch ruff (offline, say), as ruff does on a finding. With
# `sleep`, a check run first appends its pid to `pids` and sleeps that many seconds.
FAKE_UVX = r"""
import json, os, sys, time
here = os.environ["FAKE_UVX_DIR"]
with open(os.path.join(here, "calls"), "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\n")
with open(os.path.join(here, "reply.json")) as f:
    reply = json.load(f)
if sys.argv[-1] == "--version":
    sys.exit(reply["version_code"])
if reply.get("sleep"):
    with open(os.path.join(here, "pids"), "a") as f:
        f.write(f"{os.getpid()}\n")
    time.sleep(reply["sleep"])
if reply.get("fail_on") and reply["fail_on"] not in sys.argv:
    sys.exit(0)
print(reply["output"], end="")
sys.exit(reply["code"])
"""

# The keys of FAKE_UVX's reply.json, each always written by FakeUvx.reply().
FAKE_UVX_REPLY = ("code", "output", "fail_on", "version_code", "sleep")


class FakeUvx:
    """FAKE_UVX installed as `bin/uvx` in folder (made if missing), answering with
    reply()'s values: the one fake uvx of the style step's and the style hook's
    tests. Put env(path) over a run's environment to put it first on PATH."""

    def __init__(self, folder):
        self.folder = Path(folder)
        (self.folder / "bin").mkdir(parents=True, exist_ok=True)
        uvx = self.folder / "bin" / "uvx"
        uvx.write_text(f"#!{sys.executable}\n" + FAKE_UVX)
        uvx.chmod(0o755)
        self.reply()

    def reply(self, code=0, output="", fail_on=None, version_code=0, sleep=0):
        """Set what the fake answers (FAKE_UVX's comment says what each key does)."""
        values = {"code": code, "output": output, "fail_on": fail_on,
                  "version_code": version_code, "sleep": sleep}
        (self.folder / "reply.json").write_text(json.dumps(
            {key: values[key] for key in FAKE_UVX_REPLY}))

    def env(self, path):
        """The variables that make a run find this fake before path's commands."""
        return {"FAKE_UVX_DIR": str(self.folder),
                "PATH": f"{self.folder / 'bin'}{os.pathsep}{path}"}

    def checks(self):
        """The fake's check runs' argv, its `ruff --version` runs left out."""
        log = self.folder / "calls"
        calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        return [call for call in calls if call[-1] != "--version"]

    def pids(self):
        """The pids of the check runs that slept (`sleep`)."""
        log = self.folder / "pids"
        return [int(n) for n in log.read_text().split()] if log.exists() else []


def no_uvx_path(folder):
    """{"PATH": folder}, folder made to hold links to git and python3 only, so a run
    with it finds no uvx."""
    bare = Path(folder)
    bare.mkdir(parents=True, exist_ok=True)
    (bare / "git").symlink_to(shutil.which("git"))
    (bare / "python3").symlink_to(sys.executable)
    return {"PATH": str(bare)}


FAST_GH = {workflow.GH_TIMEOUT_SETTING: "1"}


class GhTimedOut:
    """Mixin for a unittest.TestCase that runs a script with env=FAST_GH."""

    gh_delay = 60  # seconds the fake gh stalls: its `hang` sleep, or the test's `slow`

    def timed_out(self, out, call):
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(f"`{shlex.join(['gh', *call.split()])}", out.stderr)
        self.assertIn("stopped at the 1s deadline", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertLess(out.seconds, self.gh_delay / 2)


def leading_comments(path):
    """The lines of the script at path after its #! line, up to the first line not
    starting with #."""
    lines = Path(path).read_text().splitlines()[1:]
    end = next((i for i, line in enumerate(lines) if not line.startswith("#")), len(lines))
    return lines[:end]


def stub_step(path, name):
    """The body (no #! line) of a stand-in for the check step at path, written as step
    name: the step's leading_comments(), which say which runs keep it, then
    `echo <name> ran`."""
    return "\n".join([*leading_comments(path), f"echo {name} ran"])


def load_script(path):
    """The script at path (no .py suffix) as a module, named after its file; its main()
    runs only as a script. It writes no __pycache__ beside the script."""
    path = Path(path)
    loader = importlib.machinery.SourceFileLoader(path.name.replace("-", "_"), str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name,
                                                                             loader))
    saved, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = saved
    return module


def command(argv):
    """argv as a list of str, startable on this OS (workflow.script: on Windows a
    script's #! line is turned into its interpreter)."""
    return workflow.script(*argv)


def triage_label_names():
    """Every label docs/agents/triage-labels.md lists, read as the scripts read it."""
    doc = source(workflow.TRIAGE_LABELS)
    return [name for name, _ in workflow.triage_labels(doc.parents[2])]


def fake_gh_exe(dest):
    """Write the fake gh as dest, a gh.exe, for Windows: `subprocess.run(["gh", ...])`
    there finds only gh.exe on PATH, so a script named gh would be passed over for the
    real gh. The exe is pip's script launcher followed by a #! line naming this Python
    and a zip whose __main__.py is FAKE_GH, as pip builds its own pip.exe.

    pip's launcher is not stdlib (pip vendors it, privately). The stdlib has no
    launcher that runs a script named by the exe: venv's launcher, copied as gh.exe,
    starts the base python.exe with gh's arguments, so the fake could only run from a
    .pth file at interpreter startup and exit the process from there. So pip's stays,
    and its absence is an error naming the cause, never a skip: a Windows run that
    silently skipped every gh test would look green."""
    try:
        from pip._vendor import distlib
    except ImportError as e:
        raise RuntimeError("Windows: the fake gh.exe is built from pip's script launcher "
                           f"(pip._vendor.distlib), which this Python lacks: {e}") from e
    launcher = Path(distlib.__file__).parent / "t64.exe"
    if not launcher.is_file():
        raise RuntimeError(f"Windows: pip's script launcher {launcher} is missing, so the "
                           "fake gh.exe cannot be built")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("__main__.py", FAKE_GH)
    dest.write_bytes(launcher.read_bytes() + f'#!"{sys.executable}"\r\n'.encode()
                     + archive.getvalue())


def remove_tree(path):
    """shutil.rmtree that clears the read-only bit Windows sets on git's object files
    and retries, instead of failing with WinError 5. A missing path is fine."""
    def retry(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    if not os.path.lexists(path):
        return
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=retry)
    else:
        shutil.rmtree(path, onerror=retry)


def source(rel):
    """The file rel (a project path, e.g. scripts/merge-pr) in this project, or, in the
    starter repo, in whichever template layer holds it."""
    candidates = [ROOT / rel]
    if ROOT.parent.name == "template":
        candidates += [ROOT.parent / layer / rel for layer in ("core", "code", "full")]
    for path in candidates:
        if path.exists():
            return path
    raise FileNotFoundError(rel)


class GitSandbox:
    """A temp dir with a bare `origin`, a main checkout `repo` and a fake `gh`."""

    def __init__(self, prefix=PREFIX, tracker="github"):
        self.root = Path(tempfile.mkdtemp(prefix="gitsandbox-")).resolve()
        self.origin = self.root / "origin"
        self.repo = self.root / "repo"
        self.bin = self.root / "bin"
        self.gh_log = self.root / "gh-calls"
        self.gh_state = self.root / "gh-state.json"
        self.bin.mkdir()
        if os.name == "nt":
            fake_gh_exe(self.bin / "gh.exe")
        else:
            gh = self.bin / "gh"
            gh.write_text(f"#!{sys.executable}\n" + FAKE_GH)
            gh.chmod(0o755)
        self.gh_log.touch()
        self.gh_state.write_text(json.dumps({"repo": "example/repo",
                                             "labels": triage_label_names()}))
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.pop("CLAUDE_PROJECT_DIR", None)
        self.env = {
            **env,
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(self.root),
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@example.com",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@example.com",
            "PYTHONDONTWRITEBYTECODE": "1",
            "FAKE_GH_LOG": str(self.gh_log),
            "FAKE_GH_STATE": str(self.gh_state),
        }
        self.git("init", "--quiet", "--bare", "--initial-branch=main", str(self.origin),
                 cwd=self.root)
        self.git("clone", "--quiet", str(self.origin), str(self.repo), cwd=self.root)
        settings = {"layers": ["core", "code"], "tracker": tracker, "project": "sandbox"}
        if prefix:
            settings["prefix"] = prefix
        self.commit("root", {".claude/starter.json": json.dumps(settings) + "\n",
                             ".gitignore": "__pycache__/\n.claude/worktrees/\n"})
        self.git("push", "--quiet", "origin", "main")

    def close(self):
        remove_tree(self.root)

    # --- git ---

    def git(self, *args, cwd=None):
        out = subprocess.run(["git", *args], cwd=cwd or self.repo, env=self.env,
                             check=True, capture_output=True, text=True)
        return out.stdout.strip()

    def branch(self, name, start="main", push=False):
        self.git("branch", name, start)
        if push:
            self.git("push", "--quiet", "origin", name)

    def worktree(self, branch, start=None):
        """Check out branch (created from start if given) at
        repo/.claude/worktrees/<branch>; return its path."""
        path = self.repo / ".claude" / "worktrees" / branch
        extra = ["-b", branch, str(path), start] if start else [str(path), branch]
        self.git("worktree", "add", "--quiet", *extra)
        return path

    def commit(self, message, files=None, cwd=None, verify=True):
        """Write files ({path: text}) in cwd and commit them; return the SHA. verify=False
        skips the pre-commit hook (--no-verify)."""
        cwd = Path(cwd or self.repo)
        for name, text in (files or {}).items():
            (cwd / name).parent.mkdir(parents=True, exist_ok=True)
            (cwd / name).write_text(text)
        self.git("add", "--all", cwd=cwd)
        self.git("commit", "--quiet", "--allow-empty", *([] if verify else ["--no-verify"]),
                 "-m", message, cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def install(self, *rels, extra=None):
        """Copy project files (from this project or the template layers) into repo,
        with extra {path: text} files, commit them on main and push."""
        for rel in rels:
            dest = self.repo / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source(rel), dest)
        for name, text in (extra or {}).items():
            dest = self.repo / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text)
            dest.chmod(0o755)
        self.commit("install")
        self.git("push", "--quiet", "origin", "main")

    def land_on_origin(self, message="landed", files=None):
        """Push a commit to origin/main from another clone, as a merge on GitHub
        would; return its SHA."""
        other = self.root / "other"
        if not other.exists():
            self.git("clone", "--quiet", str(self.origin), str(other), cwd=self.root)
        self.git("pull", "--quiet", "--ff-only", cwd=other)
        sha = self.commit(message, files or {f"{message}.txt": message}, cwd=other)
        self.git("push", "--quiet", "origin", "main", cwd=other)
        return sha

    # --- fake gh ---

    def set_gh(self, **keys):
        state = json.loads(self.gh_state.read_text())
        state.update(keys)
        self.gh_state.write_text(json.dumps(state))

    def gh_state_now(self):
        return json.loads(self.gh_state.read_text())

    def gh_calls(self):
        return [json.loads(line) for line in self.gh_log.read_text().splitlines()]

    def clear_gh_calls(self):
        self.gh_log.write_text("")

    def pr(self, number, branch, state="OPEN", base="main", head="", status="CLEAN",
           **more):
        """A fake PR's fields."""
        return {"number": number, "state": state, "headRefName": branch,
                "baseRefName": base, "headRefOid": head, "mergeStateStatus": status,
                "url": f"https://github.com/example/repo/pull/{number}", **more}

    # --- running ---

    def run(self, argv, cwd=None, input=None, timeout=60, env=None):
        start = time.monotonic()
        result = subprocess.run(command(argv), cwd=cwd or self.repo,
                                env={**self.env, **(env or {})}, input=input,
                                capture_output=True, text=True, timeout=timeout)
        result.seconds = time.monotonic() - start
        return result


class HookCase(unittest.TestCase):
    """Tests of the hook at HOOK, run as Claude Code runs it: tool-call JSON on
    stdin, in the GitSandbox self.s, which the subclass's setUp builds."""
    HOOK = None

    def hook(self, command=None, cwd=None, tool="Bash", tool_input=None, env=None):
        """Run the hook on a `tool` call: a Bash command, or another tool's tool_input."""
        payload = json.dumps({"tool_name": tool,
                              "tool_input": tool_input or {"command": command},
                              "cwd": str(cwd or self.s.repo)})
        return self.s.run([self.HOOK], input=payload, timeout=20, env=env)

    def blocked(self, command, *words, cwd=None, tool="Bash", tool_input=None, env=None):
        out = self.hook(command, cwd, tool, tool_input, env)
        call = tool_input or command
        self.assertEqual(out.returncode, 2, f"{call!r} was allowed: {out.stdout}")
        self.assertTrue(out.stderr.startswith("BLOCKED"), out.stderr)
        for word in words:
            self.assertIn(word, out.stderr)
        return out

    def allowed(self, command, cwd=None, tool="Bash", tool_input=None, env=None):
        out = self.hook(command, cwd, tool, tool_input, env)
        call = tool_input or command
        self.assertEqual(out.returncode, 0, f"{call!r} was blocked: {out.stderr}")
        return out
