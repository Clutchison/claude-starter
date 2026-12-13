"""catch_up.py, run as the SessionStart hook runs: from CLAUDE_PROJECT_DIR, always
exiting 0, one "catch-up: " line per step."""
import json
import os
import subprocess
import unittest

from gitsandbox import HERE, GitSandbox

HOOK = HERE.parent / "catch_up.py"


class CatchUp(unittest.TestCase):
    def setUp(self):
        self.s = GitSandbox()
        self.addCleanup(self.s.close)

    def catch_up(self, cwd=None):
        out = self.s.run([HOOK], cwd=cwd or self.s.root,
                         env={"CLAUDE_PROJECT_DIR": str(cwd or self.s.repo)})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(all(line.startswith("catch-up: ")
                            for line in out.stdout.splitlines()), out.stdout)
        return out.stdout

    def merged_worktree(self, branch="XX-5", number=5):
        """A worktree whose branch has one pushed commit and a merged PR."""
        wt = self.s.worktree(branch, start="main")
        tip = self.s.commit("work", {f"{branch}.txt": "w"}, cwd=wt)
        self.s.git("push", "--quiet", "origin", branch, cwd=wt)
        self.s.set_gh(prs=[self.s.pr(number, branch, state="MERGED", head=tip)])
        return wt


class Main(CatchUp):
    def test_fast_forwards_main_to_origin(self):
        sha = self.s.land_on_origin()
        self.assertIn(f"main: fast-forwarded to origin/main at {sha[:7]}", self.catch_up())
        self.assertEqual(self.s.git("rev-parse", "main"), sha)

    def test_says_when_up_to_date(self):
        self.assertIn("main: up to date", self.catch_up())

    def test_skips_with_uncommitted_changes_or_off_main(self):
        self.s.land_on_origin()
        (self.s.repo / ".gitignore").write_text("changed\n")
        self.assertIn("uncommitted changes: M .gitignore", self.catch_up())
        self.s.git("checkout", "--quiet", "--", ".gitignore")
        self.s.git("checkout", "--quiet", "-b", "elsewhere")
        self.assertIn("is on elsewhere, not main", self.catch_up())

    def test_skips_when_main_has_commits_origin_lacks(self):
        self.s.land_on_origin()
        self.s.commit("local only")
        self.assertIn("main has commits origin/main lacks", self.catch_up())

    def test_without_an_origin_remote_it_says_so_quietly(self):
        self.s.git("remote", "remove", "origin")
        out = self.catch_up()
        self.assertIn("main: no origin remote yet", out)
        self.assertNotIn("failed", out)

    def test_outside_a_git_repo_it_says_so_and_exits_0(self):
        outside = self.s.root / "plain"
        outside.mkdir()
        self.assertIn("catch-up: failed:", self.catch_up(cwd=outside))


class Prune(CatchUp):
    def test_removes_a_clean_worktree_whose_pr_merged(self):
        wt = self.merged_worktree()
        self.assertIn("XX-5: removed worktree and branch: PR #5 merged", self.catch_up())
        self.assertFalse(wt.exists())
        self.assertEqual(self.s.git("branch", "--list", "XX-5"), "")

    def test_also_from_inside_another_worktree(self):
        wt = self.merged_worktree()
        other = self.s.worktree("XX-6", start="main")
        self.assertIn("XX-5: removed", self.catch_up(cwd=other))
        self.assertFalse(wt.exists())

    def test_leaves_a_worktree_whose_pr_is_open_or_missing(self):
        self.s.worktree("XX-5", start="main")
        self.s.set_gh(prs=[self.s.pr(5, "XX-5")])
        self.assertIn("XX-5: left alone: PR #5 is open", self.catch_up())
        self.s.set_gh(prs=[])
        self.assertIn("XX-5: left alone: no PR", self.catch_up())

    def test_keeps_a_merged_worktree_with_uncommitted_or_ignored_files(self):
        wt = self.merged_worktree()
        for name in ("new.txt", "notes.pyc.keep"):
            (wt / name).write_text("x")
            with self.subTest(name):
                self.assertIn("kept: PR #5 merged, but it has uncommitted changes",
                              self.catch_up())
            (wt / name).unlink()
        (wt / ".gitignore").write_text("secret.env\n")
        self.s.commit("ignore", cwd=wt)
        self.s.git("push", "--quiet", "origin", "XX-5", cwd=wt)
        self.s.set_gh(prs=[self.s.pr(5, "XX-5", state="MERGED",
                                     head=self.s.git("rev-parse", "HEAD", cwd=wt))])
        (wt / "secret.env").write_text("x")
        self.assertIn("!! secret.env", self.catch_up())
        self.assertTrue(wt.exists())

    def test_build_output_does_not_keep_it(self):
        wt = self.merged_worktree()
        (wt / "__pycache__").mkdir()
        (wt / "__pycache__" / "m.pyc").write_text("x")
        self.assertIn("XX-5: removed", self.catch_up())

    def test_ignored_build_output_does_not_keep_it(self):
        wt = self.merged_worktree()
        self.s.commit("ignore", {".gitignore": "dist/\ntest-results/\n"}, cwd=wt)
        self.s.git("push", "--quiet", "origin", "XX-5", cwd=wt)
        self.s.set_gh(prs=[self.s.pr(5, "XX-5", state="MERGED",
                                     head=self.s.git("rev-parse", "HEAD", cwd=wt))])
        for d in ("dist", "test-results"):
            (wt / d).mkdir()
            (wt / d / "out").write_text("x")
        self.assertIn("XX-5: removed", self.catch_up())

    def test_an_empty_ignored_folder_does_not_keep_it(self):
        """#74: the sandbox ignores .claude/worktrees/; one holding no files is no change."""
        wt = self.merged_worktree()
        (wt / ".claude/worktrees/x").mkdir(parents=True)
        self.assertIn("XX-5: removed", self.catch_up())
        self.assertFalse(wt.exists())

    def test_an_empty_ignored_folder_named_with_a_space_does_not_keep_it(self):
        """Review of #76, 11: git quotes the name (`!! "ig a/"`)."""
        wt = self.merged_worktree()
        self.s.commit("ignore", {".gitignore": "ig a/\n"}, cwd=wt)
        self.s.git("push", "--quiet", "origin", "XX-5", cwd=wt)
        self.s.set_gh(prs=[self.s.pr(5, "XX-5", state="MERGED",
                                     head=self.s.git("rev-parse", "HEAD", cwd=wt))])
        (wt / "ig a" / "sub").mkdir(parents=True)
        self.assertIn("XX-5: removed", self.catch_up())
        self.assertFalse(wt.exists())

    def test_keeps_it_when_the_ignored_folder_holds_a_file(self):
        wt = self.merged_worktree()
        (wt / ".claude/worktrees/x").mkdir(parents=True)
        (wt / ".claude/worktrees/x/f").write_text("work")
        self.assertIn("kept: PR #5 merged, but it has uncommitted changes", self.catch_up())
        self.assertTrue((wt / ".claude/worktrees/x/f").exists())

    def test_keeps_a_merged_worktree_with_unpushed_commits(self):
        wt = self.merged_worktree()
        self.s.commit("after the merge", {"late.txt": "l"}, cwd=wt)
        self.assertIn("kept: PR #5 merged, but it has unpushed commits", self.catch_up())
        self.assertTrue(wt.exists())

    def test_removes_one_whose_commits_reached_origin_main_by_squash(self):
        wt = self.merged_worktree()
        self.s.set_gh(prs=[self.s.pr(5, "XX-5", state="MERGED")])  # no head known
        self.s.land_on_origin("squash", {"XX-5.txt": "w"})
        self.assertIn("XX-5: removed", self.catch_up())
        self.assertFalse(wt.exists())

    def test_keeps_the_worktree_the_session_is_in(self):
        wt = self.merged_worktree()
        self.assertIn("kept: PR #5 merged, but you are inside it", self.catch_up(cwd=wt))

    @unittest.skipUnless(os.path.isdir("/proc"), "finding a process's directory reads /proc, "
                         "which only Linux has; elsewhere the hook finds none")
    def test_keeps_a_worktree_a_running_process_is_in(self):
        wt = self.merged_worktree()
        proc = subprocess.Popen(["sleep", "30"], cwd=wt)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        self.assertIn("a running process is working in it", self.catch_up())
        self.assertTrue(wt.exists())

    def test_a_failing_gh_leaves_worktrees_alone(self):
        wt = self.merged_worktree()
        self.s.set_gh(fail=["pr list"])
        self.assertIn("XX-5: left alone: looking up its PR failed", self.catch_up())
        self.assertTrue(wt.exists())

    def test_ignores_branches_without_the_prefix(self):
        self.merged_worktree(branch="feature")
        self.assertNotIn("feature", self.catch_up())

    def test_with_no_prefix_it_prunes_nothing(self):
        wt = self.merged_worktree()
        (self.s.repo / ".claude" / "starter.json").write_text(json.dumps({}))
        self.s.commit("no prefix")
        self.assertIn("names no ticket prefix", self.catch_up())
        self.assertTrue(wt.exists())

    def test_removes_a_squashed_ticket_whose_issue_is_closed(self):
        self.s.branch("XX-7", push=True)
        wt = self.s.worktree("XX-21", start="XX-7")
        self.s.commit("ticket", {"t.txt": "t"}, cwd=wt)
        other = self.s.root / "spec"
        self.s.git("clone", "--quiet", "--branch", "XX-7", str(self.s.origin), str(other),
                   cwd=self.s.root)
        self.s.commit("Ticket 21 (#21)", {"t.txt": "t"}, cwd=other)
        self.s.git("push", "--quiet", "origin", "XX-7", cwd=other)
        self.s.set_gh(issues={"21": {"state": "CLOSED", "parent": 7}})
        self.assertIn("XX-21: removed worktree and branch: issue #21 closed",
                      self.catch_up())

    def test_leaves_a_ticket_whose_issue_is_open(self):
        self.s.worktree("XX-21", start="main")
        self.s.set_gh(issues={"21": {"parent": 7}})
        self.assertIn("XX-21: left alone: no PR, and issue #21 is open", self.catch_up())


if __name__ == "__main__":
    unittest.main()
