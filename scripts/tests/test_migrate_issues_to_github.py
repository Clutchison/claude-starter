"""scripts/migrate-issues-to-github, run against a fake gh: a dry run by default,
publishing only with --yes."""
import json
import sys
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import GitSandbox  # noqa: E402

ISSUES = {
    ".scratch/feat/issues/01-first.md": "# First thing\n\nStatus: ready-for-agent\n\nDo it.\n",
    ".scratch/feat/issues/02-done.md": "# Done thing\n\nStatus: resolved\n\nDone.\n",
    ".scratch/feat/issues/10-no-title.md": "Status: wontfix\n\nNope.\n",
    ".scratch/feat/spec.md": "# Not an issue\n",
}


class Migrate(unittest.TestCase):
    def setUp(self):
        self.s = GitSandbox(tracker="local")
        self.addCleanup(self.s.close)
        self.s.install("scripts/migrate-issues-to-github", extra=None)
        for name, text in ISSUES.items():
            path = self.s.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def migrate(self, *args):
        return self.s.run([self.s.repo / "scripts" / "migrate-issues-to-github", *args])

    def tracker(self):
        return json.loads((self.s.repo / ".claude" / "starter.json").read_text())["tracker"]

    def test_by_default_it_only_says_what_it_would_create(self):
        for args in ((), ("--dry-run",)):
            out = self.migrate(*args)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("Would migrate 3 issue file(s)", out.stdout)
            self.assertIn("'First thing' [label ready-for-agent]", out.stdout)
            self.assertIn("'Done thing', then close (completed)", out.stdout)
            self.assertIn("'no title', then close (not planned)", out.stdout)
        self.assertEqual(self.s.gh_calls(), [])
        self.assertEqual(self.tracker(), "local")

    def test_with_yes_it_creates_closes_and_switches_the_tracker(self):
        out = self.migrate("--yes")
        self.assertEqual(out.returncode, 0, out.stderr)
        creates = [c for c in self.s.gh_calls() if c[:2] == ["issue", "create"]]
        self.assertEqual([c[c.index("--title") + 1] for c in creates],
                         ["First thing", "Done thing", "no title"])
        body = creates[0][creates[0].index("--body") + 1]
        self.assertTrue(body.startswith("Do it."))
        self.assertNotIn("Status:", body.split("---")[0])
        self.assertIn("--label", creates[0])
        closes = [c for c in self.s.gh_calls() if c[:2] == ["issue", "close"]]
        self.assertEqual([c[-1] for c in closes], ["completed", "not planned"])
        self.assertEqual(self.tracker(), "github")
        self.assertIn("Migrated: https://github.com/example/repo/issues/100",
                      (self.s.repo / ".scratch/feat/issues/01-first.md").read_text())

    def test_a_failure_keeps_the_tracker_and_a_rerun_skips_what_migrated(self):
        self.s.set_gh(fail_times={"issue close": 1})
        out = self.migrate("--yes")
        self.assertEqual(out.returncode, 1)
        self.assertEqual(self.tracker(), "local")
        self.s.clear_gh_calls()
        out = self.migrate("--yes")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("01-first.md: already migrated", out.stdout)
        titles = [c[c.index("--title") + 1] for c in self.s.gh_calls()
                  if c[:2] == ["issue", "create"]]
        self.assertEqual(titles, ["no title"])
        closes = [c for c in self.s.gh_calls() if c[:2] == ["issue", "close"]]
        self.assertEqual([c[2] for c in closes],
                         ["https://github.com/example/repo/issues/101",
                          "https://github.com/example/repo/issues/102"])
        self.assertEqual(self.tracker(), "github")


if __name__ == "__main__":
    unittest.main()
