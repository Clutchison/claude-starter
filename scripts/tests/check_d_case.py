"""Shared scaffolding for the tests of scripts/check.d steps. Not a test module
itself: no test_ prefix, so discover doesn't collect it.

A test class mixes in CheckDCase before unittest.TestCase and sets `step`, the
step's file name in scripts/check.d beside this folder. Each test gets a fresh
git repo as `self.root`; `write` puts a file in it and `run_step` runs the step
there, as a subprocess started the way this OS can (gitsandbox.command), with
the arguments in `self.args` (none unless a test sets them).
assertFails, assertPasses and assertBroken run the step and check its exit
(1, 0 and 2); a class may define its own instead."""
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
    args = ()

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)
        self.git("init", "-q")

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

    def run_step(self, cwd=None, env=None):
        return subprocess.run(command([STEPS / self.step, *self.args]), cwd=cwd or self.root,
                              capture_output=True, text=True, encoding="utf-8",
                              env=None if env is None else {**os.environ, **env})

    def assertFails(self, *where):
        """The step fails, naming each of `where` (path:line:, say)."""
        out = self.run_step()
        self.assertEqual(out.returncode, 1, out.stderr)
        for w in where:
            self.assertIn(w, out.stderr)
        return out

    def assertPasses(self):
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)
        return out

    def assertBroken(self, *where):
        """The step can't run (the exit-code rule: **Exit codes** in the
        Starter's CLAUDE.md › Layer contract), with no traceback, naming each
        of `where` (the settings file, say)."""
        out = self.run_step()
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        for w in where:
            self.assertIn(w, out.stderr)
        return out
