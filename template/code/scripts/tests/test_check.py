"""scripts/check, copied into a scratch project: it runs every step, and skips only
the steps .claude/starter.json names in skip_checks."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

CHECK = Path(__file__).resolve().parents[1] / "check"


class Check(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "scripts/check.d").mkdir(parents=True)
        shutil.copy(CHECK, self.root / "scripts/check")
        self.step("10-pass", "exit 0")
        self.step("20-fail", "exit 1")

    def step(self, name, body):
        p = self.root / "scripts/check.d" / name
        p.write_text(f"#!/bin/sh\n{body}\n")
        p.chmod(0o755)

    def manifest(self, **cfg):
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude/starter.json").write_text(json.dumps(cfg))

    def check(self):
        # Windows cannot start a script by its #! line; there sh (Git Bash's) runs it.
        sh = ["sh"] if os.name == "nt" else []
        return subprocess.run([*sh, self.root / "scripts/check"], capture_output=True,
                              text=True)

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


if __name__ == "__main__":
    unittest.main()
