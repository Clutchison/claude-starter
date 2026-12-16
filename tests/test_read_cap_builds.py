"""27-read-cap on real builds (#182): a full-process project resolves every
Required read its brief lists, with either tracker's issue-tracker.md, and
stays under the caps; a light-process one has no brief, so only its lines
are capped. HOME is an empty temp folder, so this machine's
~/.claude/CLAUDE.md is never counted. The step's behaviour is tested in
template/code/scripts/tests/test_read_cap.py; this module checks only what the
template installs."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from starter_build import new_project, project_env  # noqa: E402  (the shared build)

STEP = "scripts/check.d/27-read-cap"
LOCAL_TRACKER = (Path(__file__).resolve().parent.parent
                 / "template/core/_tracker/local/docs/agents/issue-tracker.md")


class ReadCapOnBuilds(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        (self.tmp / "home").mkdir()

    def run_step(self, proj):
        env = project_env(self.tmp / "home")
        subprocess.run(["git", "add", "-A"], cwd=proj, env=env, check=True)
        return subprocess.run([str(proj / STEP)], cwd=proj, capture_output=True, text=True,
                              env=env, timeout=60)

    def assert_resolves_every_read(self, proj):
        # A read that doesn't exist fails the step, so its pass is the proof
        r = self.run_step(proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Starter-owned total", r.stdout)

    def test_a_github_tracker_build_resolves_every_required_read(self):
        self.assert_resolves_every_read(
            new_project(self.tmp / "github", "--process", "full", "--tracker", "github"))

    def test_the_local_trackers_issue_tracker_resolves_every_required_read(self):
        # `new` refuses the full process without GitHub, so no build has both: the
        # local tracker's doc goes in place of the GitHub one, so its heading is read
        proj = new_project(self.tmp / "local", "--process", "full", "--tracker", "github")
        shutil.copyfile(LOCAL_TRACKER, proj / "docs/agents/issue-tracker.md")
        self.assert_resolves_every_read(proj)

    def test_a_light_process_project_skips_the_word_caps(self):
        proj = new_project(self.tmp / "light", "--code", "--tracker", "local")
        r = self.run_step(proj)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("so the word caps are skipped", r.stdout)


if __name__ == "__main__":
    unittest.main()
