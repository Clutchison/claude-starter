"""Shared scaffolding for the tests of scripts/check.d steps. Not a test module
itself: no test_ prefix, so discover doesn't collect it.

A test class mixes in CheckDCase before unittest.TestCase and sets `step`, the
step's file name in scripts/check.d beside this folder. Each test gets a fresh
git repo as `self.root`, on branch main with a committer set; `write` puts a
file in it and `run_step(*args)` runs the step there with those arguments, as a
subprocess started the way this OS can (gitsandbox.command); its `step=`
runs another step on the same repo, and its `env=` sets variables (None drops
one).
assertFails, assertPasses and assertBroken run the step (with `args`, none by
default) and check its exit (1, 0 and 2); a class may define its own instead.
Tests of scripts/lib helpers that read git use the same repo, leaving `step`
unset.

A test module that imports this one puts its own folder on sys.path first, as
a step puts ../lib on it, so it runs from any working directory: its folder,
discovery, or `python3 -m unittest scripts.tests.test_x` from the project's
top (where this folder is not on the path):

    sys.path.insert(0, str(Path(__file__).resolve().parent))  # check_d_case, from any cwd
    from check_d_case import CheckDCase  # noqa: E402
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import command, remove_tree  # noqa: E402  (start/remove on any OS)

STEPS = _tests.parent / "check.d"


class CheckDCase:
    step = None

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True)

    def write(self, rel, text, track=True):
        """Write text (UTF-8), or bytes as they are, to rel under self.root and
        stage it, unless track is False."""
        file = self.root / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            file.write_bytes(text)
        else:
            file.write_text(text, encoding="utf-8")
        if track:
            self.git("add", rel)
        return file

    def run_step(self, *args, cwd=None, env=None, step=None):
        """Run the class's step (or `step`, another step's file name in
        scripts/check.d) with args, in self.root unless cwd is given, with
        `env` set over this process's environment, a variable it sets to None
        left out."""
        if env is not None:
            env = {k: v for k, v in {**os.environ, **env}.items() if v is not None}
        return subprocess.run(command([STEPS / (step or self.step), *args]),
                              cwd=cwd or self.root,
                              capture_output=True, text=True, encoding="utf-8", env=env)

    def assertFails(self, *where, args=()):
        """The step fails, naming each of `where` (path:line:, say)."""
        out = self.run_step(*args)
        self.assertEqual(out.returncode, 1, out.stderr)
        for w in where:
            self.assertIn(w, out.stderr)
        return out

    def assertPasses(self, args=()):
        out = self.run_step(*args)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out

    def assertBroken(self, *where, args=()):
        """The step can't run (the exit-code rule: **Exit codes** in the
        Starter's docs/agents/layer-contract.md), with no traceback, naming each
        of `where` (the settings file, say)."""
        out = self.run_step(*args)
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        for w in where:
            self.assertIn(w, out.stderr)
        return out
