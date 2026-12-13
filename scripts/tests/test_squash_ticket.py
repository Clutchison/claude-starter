"""scripts/squash-ticket, run as a process in a throwaway repo with a fake gh.

The sandbox repo holds squash-ticket, the hooks' workflow.py and a scripts/check that
fails when a file FAIL exists; the spec's integration branch XX-17 (pushed, in its
worktree) and ticket branch XX-21 cut from it with two pushed commits, in its
worktree. The fake gh says #21's parent is #17."""
import shutil
import sys
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import GitSandbox  # noqa: E402

CHECK = "#!/bin/sh\necho \"checking with CI=[$CI]\"\ntest ! -e FAIL\n"
TRAILER = "Co-Authored-By: Claude <noreply@example.com>"


class SquashTicket(unittest.TestCase):
    def setUp(self):
        s = self.s = GitSandbox()
        self.addCleanup(s.close)
        s.install(".claude/hooks/workflow.py", "scripts/squash-ticket",
                  extra={"scripts/check": CHECK})
        s.branch("XX-17", push=True)
        self.spec_wt = s.worktree("XX-17")
        self.ticket_wt = s.worktree("XX-21", start="XX-17")
        s.commit(f"Ticket work\n\n{TRAILER}", {"feature.txt": "one\n"}, cwd=self.ticket_wt)
        self.tip = s.commit("More work", {"feature.txt": "two\n"}, cwd=self.ticket_wt)
        s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        s.set_gh(issues={"21": {"parent": 17}})
        self.ci("success")

    def ci(self, conclusion, sha=None, status="completed"):
        self.s.set_gh(runs=[{"databaseId": 1, "headBranch": "XX-21",
                             "headSha": sha or self.tip, "status": status,
                             "conclusion": conclusion, "url": "https://ci/1"}])

    def squash(self, *args, cwd=None):
        return self.s.run([self.s.repo / "scripts" / "squash-ticket", *args],
                          cwd=cwd or self.s.repo)

    def origin_tip(self, branch):
        return self.s.git("rev-parse", branch, cwd=self.s.origin)

    def writes(self):
        return [c for c in self.s.gh_calls()
                if c[:2] in (["issue", "comment"], ["issue", "close"]) or c[0] == "api"]

    def state(self):
        return (self.s.git("for-each-ref", "--format=%(refname) %(objectname)"),
                self.s.git("for-each-ref", "--format=%(refname) %(objectname)",
                           cwd=self.s.origin),
                self.s.git("worktree", "list", "--porcelain"))

    def refused(self, out, *words):
        self.assertEqual(out.returncode, 1, out.stdout)
        for word in words:
            self.assertIn(word, out.stderr)
        self.assertEqual(self.writes(), [])


class Happy(SquashTicket):
    def test_squashes_pushes_comments_closes_and_cleans_up(self):
        before = self.origin_tip("XX-17")
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)
        tip = self.origin_tip("XX-17")
        self.assertEqual(self.s.git("rev-list", "--parents", "-n1", tip).split(), [tip, before])
        self.assertEqual(self.s.git("log", "-1", "--format=%B", tip).strip(),
                         f"Ticket 21 (#21)\n\n{TRAILER}")
        self.assertEqual(self.s.git("show", f"{tip}:feature.txt"), "two")
        self.assertIn("checking", out.stdout)
        self.assertEqual(self.writes(), [
            ["issue", "comment", "21", "--body", f"Squashed into XX-17 as {tip}."],
            ["issue", "close", "21", "--reason", "completed"]])
        self.assertEqual(self.s.git("branch", "--list", "XX-21", cwd=self.s.origin), "")
        self.assertFalse(self.ticket_wt.exists())
        self.assertEqual(self.s.git("branch", "--list", "XX-21"), "")

    def test_review_squashes_the_review_branch_and_comments_on_the_spec(self):
        review = self.s.worktree("XX-17-review", start="XX-17")
        sha = self.s.commit("fix", {"fix.txt": "f\n"}, cwd=review)
        self.s.git("push", "--quiet", "origin", "XX-17-review", cwd=review)
        self.s.set_gh(runs=[{"headBranch": "XX-17-review", "headSha": sha,
                             "status": "completed", "conclusion": "success"}])
        out = self.squash("--review", "17")
        self.assertEqual(out.returncode, 0, out.stderr)
        tip = self.origin_tip("XX-17")
        self.assertEqual(self.s.git("log", "-1", "--format=%s", tip), "Review fixes for spec #17")
        self.assertEqual(self.writes(), [["issue", "comment", "17", "--body",
                                          f"Review fixes squashed into XX-17 as {tip}."]])

    def test_local_green_checks_the_tip_locally_and_posts_the_status(self):
        self.s.set_gh(runs=[])
        out = self.squash("--local-green", "21")
        self.assertEqual(out.returncode, 0, out.stderr)
        posts = [c for c in self.s.gh_calls() if c[0] == "api"]
        self.assertEqual(len(posts), 1)
        self.assertIn(f"repos/{{owner}}/{{repo}}/statuses/{self.tip}", posts[0])
        self.assertIn("context=check", posts[0])
        self.assertFalse(any(c[:2] == ["run", "list"] for c in self.s.gh_calls()))


    def test_local_green_runs_the_check_with_ci_set_and_says_so(self):
        """#8: --local-green stands in for CI, so the CI-only steps run too."""
        self.s.set_gh(runs=[])
        out = self.s.run([self.s.repo / "scripts" / "squash-ticket", "--local-green", "21"],
                         env={"CI": ""})
        self.assertEqual(out.returncode, 0, out.stderr)
        local = out.stdout.split("posted status")[0]
        self.assertIn("checking with CI=[1]", local)
        self.assertIn("CI-only", local)


class Refusals(SquashTicket):
    def test_refuses_unless_ci_passed_on_the_exact_tip(self):
        for conclusion, sha, status, words in (
                ("failure", None, "completed", ("ended 'failure'",)),
                ("", None, "in_progress", ("still running",)),
                ("success", "0" * 40, "completed", ("no CI run", "gh workflow run"))):
            with self.subTest(conclusion=conclusion, status=status):
                self.ci(conclusion, sha, status)
                before = self.state()
                self.refused(self.squash("21"), *words)
                self.assertEqual(self.state(), before)

    def test_local_green_refuses_on_a_red_check(self):
        self.tip = self.s.commit("break", {"FAIL": "x"}, cwd=self.ticket_wt)
        before = self.state()
        self.refused(self.squash("--local-green", "21"), "failed locally")
        self.assertEqual(self.state()[:2], before[:2])

    def test_a_failing_check_on_the_squash_resets_and_pushes_nothing(self):
        self.s.commit("spec breaks", {"FAIL": "x"}, cwd=self.spec_wt)
        self.s.git("push", "--quiet", "origin", "XX-17", cwd=self.spec_wt)
        base = self.origin_tip("XX-17")
        out = self.squash("21")
        self.refused(out, "scripts/check failed on the squash", "reset to")
        self.assertEqual(self.origin_tip("XX-17"), base)
        self.assertEqual(self.s.git("rev-parse", "XX-17"), base)
        self.assertTrue(self.ticket_wt.exists())

    def test_refuses_a_spec_as_a_ticket_and_bad_arguments(self):
        self.s.set_gh(issues={})
        self.refused(self.squash("21"), "has no parent spec")
        self.assertEqual(self.squash("x").returncode, 2)
        self.assertEqual(self.squash().returncode, 2)
        out = self.squash("\u00b2")
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_gh_printing_non_json_is_refused_without_a_traceback(self):
        self.s.set_gh(not_json=["run list"])
        before = self.state()
        out = self.squash("21")
        self.refused(out, "squash-ticket:")
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(self.state(), before)

    def test_refuses_once_the_spec_pr_has_merged(self):
        self.s.set_gh(prs=[self.s.pr(3, "XX-17", state="MERGED")])
        self.refused(self.squash("21"), "has merged")

    def test_refuses_a_dirty_worktree(self):
        (self.ticket_wt / "stray.txt").write_text("x")
        self.refused(self.squash("21"), "uncommitted changes", "stray.txt")


class Labels(SquashTicket):
    """#9: a bug filed with --label needs-triage needs that label on the tracker."""

    def setUp(self):
        super().setUp()
        self.s.install("docs/agents/triage-labels.md")
        self.s.git("merge", "--quiet", "main", cwd=self.ticket_wt)
        self.tip = self.s.git("rev-parse", "HEAD", cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        self.ci("success")

    def test_refuses_early_naming_the_missing_labels_and_the_fix(self):
        self.s.set_gh(labels=["ready-for-agent", "ready-for-human", "wontfix", "spec"])
        before = self.state()
        out = self.squash("21")
        self.refused(out, "needs-triage", "needs-info", "scripts/apply-ruleset --yes")
        self.assertEqual(self.state(), before)
        self.assertFalse(any(c[:2] == ["run", "list"] for c in self.s.gh_calls()))

    def test_squashes_when_every_label_exists(self):
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)



# scripts/setup "installs" deps.txt as the ignored .installed; scripts/check fails
# unless what is installed matches deps.txt, as tsc fails on a stale node_modules.
SETUP = ("#!/bin/sh\ncd \"$(dirname \"$0\")/..\" || exit 1\n"
         "! grep -q broken deps.txt || exit 1\n"
         "cp deps.txt .installed && echo \"setup ran in $(python3 -c 'import os; print(os.getcwd())')\"\n")
DEPS_CHECK = "#!/bin/sh\necho checking\ncmp -s deps.txt .installed\n"
IGNORE = "__pycache__/\n.claude/worktrees/\n.installed\ndist/\nout/\nkeep/\n"


class Setup(unittest.TestCase):
    """#2: the spec worktree is set up before its check, so a ticket that changes
    dependencies is not checked against the old ones."""

    def setUp(self):
        s = self.s = GitSandbox()
        self.addCleanup(s.close)
        s.install(".claude/hooks/workflow.py", "scripts/squash-ticket",
                  extra={"scripts/check": DEPS_CHECK, "scripts/setup": SETUP})
        s.commit("deps", {"deps.txt": "a 1\n", ".gitignore": IGNORE})
        s.git("push", "--quiet", "origin", "main")
        s.branch("XX-17", push=True)
        self.spec_wt = s.worktree("XX-17")
        (self.spec_wt / ".installed").write_text("a 1\n")  # set up once, before the ticket
        self.ticket_wt = s.worktree("XX-21", start="XX-17")
        self.tip = s.commit("Add b", {"deps.txt": "a 1\nb 2\n"}, cwd=self.ticket_wt)
        s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        s.set_gh(issues={"21": {"parent": 17}},
                 runs=[{"headBranch": "XX-21", "headSha": self.tip,
                        "status": "completed", "conclusion": "success"}])

    def squash(self):
        return self.s.run([self.s.repo / "scripts" / "squash-ticket", "21"])

    def test_a_ticket_that_adds_a_dependency_squashes(self):
        out = self.squash()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"setup ran in {self.spec_wt}", out.stdout)
        self.assertLess(out.stdout.index("setup ran"), out.stdout.index("checking"))
        self.assertEqual((self.spec_wt / ".installed").read_text(), "a 1\nb 2\n")
        self.assertEqual(self.s.git("show", "origin/XX-17:deps.txt"), "a 1\nb 2")

    def test_a_failing_setup_resets_and_pushes_nothing(self):
        base = self.s.git("rev-parse", "XX-17", cwd=self.s.origin)
        self.tip = self.s.commit("Break setup", {"deps.txt": "broken\n"}, cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        self.s.set_gh(runs=[{"headBranch": "XX-21", "headSha": self.tip,
                             "status": "completed", "conclusion": "success"}])
        out = self.squash()
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("scripts/setup failed", out.stderr)
        self.assertIn("reset to", out.stderr)
        self.assertNotIn("checking", out.stdout)
        self.assertEqual(self.s.git("rev-parse", "XX-17", cwd=self.s.origin), base)
        self.assertEqual(self.s.git("rev-parse", "XX-17"), base)


class BuildOutput(SquashTicket):
    """#3: ignored build output in the ticket worktree is regenerable, so it does not
    refuse the squash; anything else ignored, or untracked, still does."""

    def ignore(self, text):
        self.s.commit("ignore", {".gitignore": text}, cwd=self.ticket_wt)
        self.tip = self.s.git("rev-parse", "HEAD", cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        self.ci("success")

    def fill(self, *dirs):
        for d in dirs:
            (self.ticket_wt / d).mkdir(parents=True, exist_ok=True)
            (self.ticket_wt / d / "out.js").write_text("x")

    def test_the_six_build_directories_are_regenerable(self):
        named = ["dist", ".angular", "test-results", "playwright-report", "build",
                 "coverage"]
        self.ignore("".join(f"{d}/\n" for d in named) + "web/dist/\n")
        self.fill(*named, "web/dist")
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertFalse(self.ticket_wt.exists())

    def test_a_directory_the_project_lists_is_regenerable(self):
        self.s.commit("list out", {".claude/regenerable": "# ours\n\nout\n"},
                      cwd=self.ticket_wt)
        self.ignore("out/\n")
        self.fill("out")
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_other_ignored_or_untracked_output_still_refuses(self):
        self.s.commit("list out", {".claude/regenerable": "out\n"}, cwd=self.ticket_wt)
        self.ignore("keep/\n")
        for d, word in (("keep", "keep/"), ("dist", "dist/"), ("out", "out/")):
            with self.subTest(d):
                self.fill(d)
                self.refused(self.squash("21"), "uncommitted changes", word)
                shutil.rmtree(self.ticket_wt / d)


if __name__ == "__main__":
    unittest.main()
