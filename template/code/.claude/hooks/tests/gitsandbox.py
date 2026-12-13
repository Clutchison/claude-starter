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
- `issues`: {"<n>": {title, state, parent}}; an issue not listed is OPEN, titled
  "Ticket <n>", with no parent. `issue create` prints a new URL (from `next_issue`).
- `runs`: list of {headBranch, headSha, status, conclusion, databaseId, url} for
  `run list --branch <b>`.
- `rulesets`: what `gh api repos/<r>/rulesets` lists. `repo`: "owner/name".
- `labels`: names `label list` lists; starts as every label docs/agents/triage-labels.md
  lists (`workflow.triage_labels()`), so the fixture cannot drift from the doc.
- `fail`: list of command prefixes (e.g. "pr view") that print an error and exit 1;
  `fail_times`: {prefix: n} fails only the next n such calls; `hang`: prefixes that
  sleep 60s (in a child) first.

Any other call (`issue comment`, `pr merge`, `api --method POST ...`) succeeds silently;
assert on it through `gh_calls()`.
"""

import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The project root: a built project, or template/code in the starter repo
ROOT = HERE.parents[2]
PREFIX = "XX"

sys.path.insert(0, str(HERE.parent))
import workflow  # noqa: E402  (the hooks' module: how a script is started on this OS)

FAKE_GH = r'''
import contextlib, json, os, subprocess, sys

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
    print("gh: fake failure", file=sys.stderr)
    sys.exit(1)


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


def find_pr(selector):
    if selector is None:
        out = subprocess.run(["git", "symbolic-ref", "--short", "HEAD"],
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
        issue.update(state.get("issues", {}).get(n, {}))
        if isinstance(issue.get("parent"), int):
            issue["parent"] = {"number": issue["parent"]}
        print(json.dumps(issue))
    elif cmd == ["issue", "create"]:
        n = state.get("next_issue", 100)
        state["next_issue"] = n + 1
        save()
        print(f"https://github.com/{state.get('repo', 'example/repo')}/issues/{n}")
    elif cmd == ["run", "list"]:
        branch = option("--branch")
        print(json.dumps([r for r in state.get("runs", []) if r.get("headBranch") == branch]))
    elif cmd == ["label", "list"]:
        print(json.dumps([{"name": n} for n in state.get("labels", [])]))
    elif cmd == ["repo", "view"]:
        print(json.dumps({"nameWithOwner": state.get("repo", "example/repo")}))
    elif args[:1] == ["api"]:
        if args[1].endswith("/rulesets") and "--method" not in args:
            print(json.dumps(state.get("rulesets", [])))
        else:
            print("{}")
    return 0


sys.exit(main())
'''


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

    def commit(self, message, files=None, cwd=None):
        """Write files ({path: text}) in cwd and commit them; return the SHA."""
        cwd = Path(cwd or self.repo)
        for name, text in (files or {}).items():
            (cwd / name).parent.mkdir(parents=True, exist_ok=True)
            (cwd / name).write_text(text)
        self.git("add", "--all", cwd=cwd)
        self.git("commit", "--quiet", "--allow-empty", "-m", message, cwd=cwd)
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
