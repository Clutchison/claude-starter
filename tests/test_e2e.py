"""Build real projects from the real template and run their own scripts/check.

Overlays are left out here because their setup installs packages from the network;
run an overlay build by hand when an overlay changes (see CLAUDE.md, Working here).
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

STARTER = Path(__file__).resolve().parent.parent / "bin" / "starter"


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def new(self, *args):
        proj = self.tmp / "proj"
        r = subprocess.run([str(STARTER), "new", str(proj), "--project", "demo",
                            "--prefix", "DM", *args], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return proj

    def test_full_process_project_passes_its_own_check(self):
        proj = self.new("--process", "full", "--tracker", "github")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        r = subprocess.run(["scripts/check"], cwd=proj, capture_output=True, text=True,
                           env=env, timeout=540)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        for f in ("scripts/squash-ticket", "scripts/merge-pr", "docs/agents/spec-workflow.md",
                  ".claude/hooks/git_guardrails.py", ".github/workflows/check.yml"):
            self.assertTrue((proj / f).exists(), f)
        settings = json.loads((proj / ".claude/settings.json").read_text())
        self.assertIn("SessionStart", settings["hooks"])
        # #3: the project's own regenerable list is seeded (owned, so not managed)
        self.assertTrue((proj / ".claude/regenerable").is_file())
        manifest = json.loads((proj / ".claude/starter.json").read_text())
        self.assertNotIn(".claude/regenerable", manifest["managed"])

    def test_core_only_project_is_docs_and_skills(self):
        proj = self.new()
        self.assertFalse((proj / "scripts/check").exists())
        self.assertIn(".scratch", (proj / "docs/agents/issue-tracker.md").read_text())
        r = subprocess.run(["scripts/update-skills", "--check"], cwd=proj,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
