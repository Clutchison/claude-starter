"""scripts/check, copied into a scratch project: it runs every step, and skips only
the steps .claude/starter.json names in skip_checks, and the CI-only steps in
scripts/check.d/ci/ unless CI is set."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import command  # noqa: E402  (start a script on any OS)

CHECK = Path(__file__).resolve().parents[1] / "check"


class Project(unittest.TestCase):
    """A scratch project holding scripts/check and a passing step 10-pass."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "scripts/check.d").mkdir(parents=True)
        shutil.copy(CHECK, self.root / "scripts/check")
        self.step("10-pass", "exit 0")

    def step(self, name, body):
        p = self.root / "scripts/check.d" / name
        p.parent.mkdir(exist_ok=True)
        p.write_text(f"#!/bin/sh\n{body}\n")
        p.chmod(0o755)

    def manifest(self, **cfg):
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude/starter.json").write_text(json.dumps(cfg))

    def check(self, ci=""):
        env = {**os.environ, "CI": ci}  # CI is set when this suite itself runs in CI
        return subprocess.run(command([self.root / "scripts/check"]), capture_output=True,
                              text=True, env=env)


class Check(Project):
    def setUp(self):
        super().setUp()
        self.step("20-fail", "exit 1")

    def test_without_a_manifest_every_step_runs(self):
        out = self.check()
        self.assertEqual(out.returncode, 1)
        self.assertIn("check FAILED: 20-fail", out.stderr)

    def test_a_step_named_in_skip_checks_is_skipped_and_says_so(self):
        self.manifest(skip_checks=["20-fail"])
        out = self.check()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("20-fail: skipped", out.stdout)
        self.assertIn("==> 10-pass", out.stdout)

    def test_skip_checks_matches_whole_names_only(self):
        self.manifest(skip_checks=["20"])
        self.assertEqual(self.check().returncode, 1)


class CiOnly(Project):
    """#7: steps in scripts/check.d/ci/ run only when CI is set, and say so when skipped."""

    def setUp(self):
        super().setUp()
        self.step("ci/90-heavy", "echo heavy ran; exit 1")
        self.step("ci/91-e2e", "exit 0")

    def test_without_ci_the_ci_steps_are_skipped_and_named(self):
        out = self.check()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotIn("heavy ran", out.stdout)
        self.assertIn("ci/90-heavy: skipped (CI-only; CI is not set)", out.stdout)
        self.assertIn("ci/91-e2e: skipped (CI-only; CI is not set)", out.stdout)
        self.assertIn("==> 10-pass", out.stdout)

    def test_with_ci_set_they_run_after_the_other_steps_and_can_fail(self):
        out = self.check(ci="true")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("heavy ran", out.stdout)
        self.assertLess(out.stdout.index("==> 10-pass"), out.stdout.index("==> ci/90-heavy"))
        self.assertIn("==> ci/91-e2e", out.stdout)
        self.assertIn("check FAILED: ci/90-heavy", out.stderr)

    @unittest.skipIf(os.name == "nt", "Windows has no mode bit: Git Bash takes any file "
                     "with a #! line as executable")
    def test_a_ci_step_without_its_mode_bit_fails_the_ci_run(self):
        (self.root / "scripts/check.d/ci/90-heavy").chmod(0o644)
        out = self.check(ci="1")
        self.assertEqual(out.returncode, 1)
        self.assertIn("ci/90-heavy: not an executable file", out.stderr)

    def test_skip_checks_names_a_ci_step_by_its_path(self):
        self.manifest(skip_checks=["ci/90-heavy"])
        out = self.check(ci="1")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("ci/90-heavy: skipped (skip_checks", out.stdout)


if __name__ == "__main__":
    unittest.main()
