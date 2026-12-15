"""scripts/migrate-issues-to-github, run against a fake gh: a dry run by default,
publishing only with --yes."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shlex
import sys
import unittest
from unittest import mock
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import GitSandbox, source  # noqa: E402
import workflow  # noqa: E402  (gitsandbox put the hooks on the path)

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


# #138: every gh call has a timeout. STARTER_GH_TIMEOUT=1 replaces each bound, so a
# fake gh slowed to 30 s is stopped at about 1 s.
FAST = {workflow.GH_TIMEOUT_SETTING: "1"}
SLOW = 30


class GhTimeouts(unittest.TestCase):
    setUp = Migrate.setUp
    tracker = Migrate.tracker

    def migrate(self, *args, env=FAST):
        return self.s.run([self.s.repo / "scripts" / "migrate-issues-to-github", *args],
                          env=env)

    def timed_out(self, out, call):
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(f"`{shlex.join(['gh', *call.split()])}", out.stderr)
        self.assertIn("stopped at the 1s deadline", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertLess(out.seconds, SLOW)
        self.assertEqual(self.tracker(), "local")

    def test_a_create_that_times_out_is_maybe_made_naming_the_file_to_mark(self):
        self.s.set_gh(slow={"issue create": SLOW})
        out = self.migrate("--yes")
        self.timed_out(out, "issue create")
        self.assertIn("may have been created", out.stderr)
        self.assertIn("'First thing'", out.stderr)
        self.assertIn("Migrated: <url>", out.stderr)
        self.assertNotIn("Migrated:",
                         (self.s.repo / ".scratch/feat/issues/01-first.md").read_text())

    def test_a_close_that_times_out_exits_1_and_a_rerun_retries_it(self):
        self.s.set_gh(slow={"issue close": SLOW})
        self.timed_out(self.migrate("--yes"), "issue close")
        self.s.set_gh(slow={})
        out = self.migrate("--yes")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("02-done.md: already migrated", out.stdout)

    def test_a_label_create_that_times_out_is_passed_over_like_a_failed_one(self):
        self.s.set_gh(slow={"label create": SLOW})
        out = self.migrate("--yes")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertLess(out.seconds, SLOW)
        self.assertEqual(self.tracker(), "github")

    def test_a_bad_setting_exits_2_naming_it_only_when_gh_runs(self):
        out = self.migrate("--yes", env={workflow.GH_TIMEOUT_SETTING: "-1"})
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("STARTER_GH_TIMEOUT", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(self.s.gh_calls(), [])
        out = self.migrate(env={workflow.GH_TIMEOUT_SETTING: "-1"})  # a dry run calls no gh
        self.assertEqual(out.returncode, 0, out.stderr)


def migrate_module():
    """scripts/migrate-issues-to-github loaded as a module (its main() runs only as a
    script)."""
    loader = importlib.machinery.SourceFileLoader(
        "migrate_issues_to_github", str(source("scripts/migrate-issues-to-github")))
    module = importlib.util.module_from_spec(
        importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


def refusal(gh_timeout, value):
    """(exit code, stderr) of gh_timeout(120) with the setting at value; code None when
    it returns."""
    err = io.StringIO()
    with mock.patch.dict(os.environ, {workflow.GH_TIMEOUT_SETTING: value}), \
            contextlib.redirect_stderr(err):
        try:
            gh_timeout(120)
        except SystemExit as e:
            return e.code, err.getvalue()
    return None, err.getvalue()


# Review of #138, 8: migrate-issues-to-github is in the core layer, which has no
# workflow.py, so it keeps its own copy of the gh timeout; the copy matches workflow's.
class MatchesWorkflow(unittest.TestCase):
    def test_its_gh_timeout_copy_matches_workflow_py(self):
        migrate = migrate_module()
        self.assertEqual(migrate.GH_WRITE, workflow.GH_WRITE)
        self.assertEqual(migrate.GH_TIMEOUT_SETTING, workflow.GH_TIMEOUT_SETTING)
        self.assertEqual(migrate.GH_TIMEOUT_FLOOR, workflow.GH_TIMEOUT_FLOOR)
        for value in ("soon", "0.5", "nan", "inf", ""):
            with self.subTest(value=value):
                theirs = refusal(workflow.gh_timeout, value)
                self.assertEqual(theirs[0], 2)
                self.assertEqual(refusal(migrate.gh_timeout, value), theirs)


if __name__ == "__main__":
    unittest.main()
