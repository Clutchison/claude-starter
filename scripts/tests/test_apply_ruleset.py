"""scripts/apply-ruleset, run against a fake gh: it publishes only with --yes."""
import json
import shlex
import sys
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import GitSandbox, source  # noqa: E402
import workflow  # noqa: E402  (gitsandbox put the hooks on the path)


class ApplyRuleset(unittest.TestCase):
    def setUp(self):
        self.s = GitSandbox()
        self.addCleanup(self.s.close)
        self.s.install("scripts/apply-ruleset", ".github/ruleset.json",
                       ".claude/hooks/workflow.py", "docs/agents/triage-labels.md")

    def apply(self, *args):
        return self.s.run([self.s.repo / "scripts" / "apply-ruleset", *args])

    def writes(self):
        return [c for c in self.s.gh_calls() if c[0] == "api" and "--method" in c]

    def test_without_yes_it_says_what_it_would_do_and_changes_nothing(self):
        out = self.apply()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("create ruleset 'main'", out.stdout)
        self.assertIn("allow_auto_merge=true", out.stdout)
        self.assertIn("Re-run with --yes", out.stdout)
        self.assertEqual(self.writes(), [])

    def test_with_yes_it_sets_the_repo_and_creates_the_ruleset(self):
        out = self.apply("--yes")
        self.assertEqual(out.returncode, 0, out.stderr)
        patch, post = self.writes()
        self.assertEqual(patch[:4], ["api", "--method", "PATCH", "repos/example/repo"])
        for setting in ("allow_auto_merge=true", "delete_branch_on_merge=true",
                        "allow_merge_commit=false", "allow_rebase_merge=false",
                        "allow_squash_merge=true"):
            self.assertIn(setting, patch)
        self.assertEqual(post[:4], ["api", "--method", "POST", "repos/example/repo/rulesets"])

    def test_with_yes_it_updates_an_existing_ruleset_of_that_name(self):
        self.s.set_gh(rulesets=[{"id": 42, "name": "main"}])
        out = self.apply("--yes")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.writes()[1][:4],
                         ["api", "--method", "PUT", "repos/example/repo/rulesets/42"])

    def labels_created(self):
        return [c for c in self.s.gh_calls() if c[:2] == ["label", "create"]]

    def test_with_yes_it_creates_every_label_the_triage_doc_names(self):
        # #9: the labels docs/agents/triage-labels.md tells agents to use
        out = self.apply("--yes")
        self.assertEqual(out.returncode, 0, out.stderr)
        created = self.labels_created()
        self.assertEqual([c[2] for c in created],
                         ["needs-triage", "needs-info", "ready-for-agent",
                          "ready-for-human", "wontfix", "spec"])
        for call in created:
            self.assertIn("--force", call)
            self.assertIn("--description", call)
        self.assertIn("needs-triage", out.stdout)

    def test_without_yes_it_names_the_labels_and_creates_none(self):
        out = self.apply()
        self.assertIn("needs-triage", out.stdout)
        self.assertEqual(self.labels_created(), [])

    def test_the_labels_are_read_from_the_doc(self):
        self.s.commit("relabel", {"docs/agents/triage-labels.md":
                                  "| Label | Meaning |\n| --- | --- |\n"
                                  "| `alpha` | First |\n\nProse `lesson` is no label.\n"})
        out = self.apply("--yes")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.labels_created(),
                         [["label", "create", "alpha", "--force", "--description", "First"]])

    def test_bad_arguments_change_nothing(self):
        self.assertEqual(self.apply("--force").returncode, 2)
        self.assertEqual(self.s.gh_calls(), [])


# #138: every gh call has a timeout. STARTER_GH_TIMEOUT=1 replaces each bound, so a
# fake gh that hangs (60 s) is stopped at about 1 s.
FAST = {workflow.GH_TIMEOUT_SETTING: "1"}


class GhTimeouts(unittest.TestCase):
    setUp = ApplyRuleset.setUp
    writes = ApplyRuleset.writes
    labels_created = ApplyRuleset.labels_created

    def apply(self, *args, env=FAST):
        return self.s.run([self.s.repo / "scripts" / "apply-ruleset", *args], env=env)

    def timed_out(self, out, call):
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(f"`{shlex.join(['gh', *call.split()])}", out.stderr)
        self.assertIn("stopped at the 1s deadline", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertLess(out.seconds, 30)

    def test_a_read_that_times_out_exits_1_writing_nothing(self):
        for prefix in ("repo view", "api repos/example/repo/rulesets"):
            with self.subTest(prefix=prefix):
                self.s.set_gh(hang=[prefix])
                self.s.clear_gh_calls()
                self.timed_out(self.apply("--yes"), prefix)
                self.assertEqual(self.writes(), [])
                self.assertEqual(self.labels_created(), [])

    def test_a_write_that_times_out_is_maybe_made_and_names_the_rerun(self):
        for prefix in ("api --method PATCH", "api --method POST", "label create"):
            with self.subTest(prefix=prefix):
                self.s.set_gh(hang=[prefix])
                out = self.apply("--yes")
                self.timed_out(out, prefix)
                self.assertIn("may have been made", out.stderr)
                self.assertIn("re-run scripts/apply-ruleset --yes", out.stderr)

    def test_a_bad_setting_exits_2_naming_it_only_when_gh_runs(self):
        out = self.apply("--yes", env={workflow.GH_TIMEOUT_SETTING: "fast"})
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("STARTER_GH_TIMEOUT", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(self.s.gh_calls(), [])
        (self.s.repo / ".github" / "ruleset.json").unlink()  # refused before any gh call
        out = self.apply("--yes", env={workflow.GH_TIMEOUT_SETTING: "fast"})
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("ruleset.json", out.stderr)


class RulesetFile(unittest.TestCase):
    def test_main_squash_only_strict_check_no_bypass(self):
        ruleset = json.loads(source(".github/ruleset.json").read_text())
        self.assertEqual(ruleset["conditions"]["ref_name"]["include"], ["refs/heads/main"])
        self.assertEqual(ruleset["bypass_actors"], [])
        rules = {r["type"]: r.get("parameters", {}) for r in ruleset["rules"]}
        self.assertIn("deletion", rules)
        self.assertIn("non_fast_forward", rules)
        self.assertEqual(rules["pull_request"]["allowed_merge_methods"], ["squash"])
        checks = rules["required_status_checks"]
        self.assertTrue(checks["strict_required_status_checks_policy"])
        self.assertEqual(checks["required_status_checks"], [{"context": "check"}])


if __name__ == "__main__":
    unittest.main()
