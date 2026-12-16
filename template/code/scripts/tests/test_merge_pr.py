"""scripts/merge-pr, run as a process in a throwaway repo with a fake gh.

The sandbox repo holds merge-pr, the hooks' workflow.py and a scripts/check that
fails when a file FAIL exists. PR #5's branch XX-5 is pushed, in its worktree."""
import sys
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import FAST_GH, GhTimedOut, GitSandbox  # noqa: E402
import workflow  # noqa: E402  (gitsandbox put the hooks on the path)

CHECK = "#!/bin/sh\necho \"checking with CI=[$CI]\"\ntest ! -e FAIL\n"


class MergePr(unittest.TestCase):
    def setUp(self):
        s = self.s = GitSandbox()
        self.addCleanup(s.close)
        s.install(".claude/hooks/workflow.py", "scripts/merge-pr",
                  extra={"scripts/check": CHECK})
        self.wt = s.worktree("XX-5", start="main")
        self.tip = s.commit("work", {"XX-5.txt": "w"}, cwd=self.wt)
        s.git("push", "--quiet", "origin", "XX-5", cwd=self.wt)

    def pr(self, **more):
        self.s.set_gh(prs=[self.s.pr(5, "XX-5", head=self.tip, **more)])

    def merge(self, *args, env=None):
        return self.s.run([self.s.repo / "scripts" / "merge-pr", "--interval", "0.05",
                           *args, "5"], env=env)

    def after_merge(self, **state):
        """Set the fake gh's state once auto-merge is on (its `on_call`), so only
        the wait's reads see it, never merge-pr's first read."""
        self.s.set_gh(on_call={"pr merge": state})

    def calls(self, *prefix):
        return [c for c in self.s.gh_calls() if c[:len(prefix)] == list(prefix)]

    def main_sha(self):
        return self.s.git("rev-parse", "main")


class Paths(MergePr):
    def test_merged_after_waiting_catches_up(self):
        landed = self.s.land_on_origin("squash", {"XX-5.txt": "w"})
        self.pr(states=["OPEN", "OPEN", "OPEN", "MERGED"])
        out = self.merge()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls("pr", "merge"), [["pr", "merge", "5", "--squash", "--auto"]])
        self.assertIn("PR #5: merged", out.stdout)
        self.assertEqual(self.main_sha(), landed)
        self.assertIn("XX-5: removed worktree and branch", out.stdout)
        self.assertFalse(self.wt.exists())

    def test_already_merged_only_catches_up(self):
        self.s.land_on_origin("squash", {"XX-5.txt": "w"})
        self.pr(state="MERGED")
        out = self.merge()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("already merged", out.stdout)
        self.assertEqual(self.calls("pr", "merge"), [])
        self.assertFalse(self.wt.exists())

    def test_closed_exits_1_changing_nothing(self):
        self.s.land_on_origin()
        before = self.main_sha()
        self.pr(state="CLOSED")
        out = self.merge()
        self.assertEqual(out.returncode, 1)
        self.assertIn("closed without merging", out.stderr)
        self.assertEqual(self.calls("pr", "merge"), [])
        self.assertEqual(self.main_sha(), before)
        self.assertTrue(self.wt.exists())

    def test_closed_while_waiting_exits_1(self):
        self.pr(states=["OPEN", "OPEN", "CLOSED"])
        out = self.merge()
        self.assertEqual(out.returncode, 1)
        self.assertIn("closed without merging", out.stderr)
        self.assertTrue(self.wt.exists())

    def test_timeout_exits_3_changing_nothing(self):
        self.s.land_on_origin()
        before = self.main_sha()
        self.pr()
        out = self.merge("--timeout", "0.3")
        self.assertEqual(out.returncode, 3)
        self.assertIn("has not merged within 0.3s", out.stderr)
        self.assertEqual(self.main_sha(), before)
        self.assertTrue(self.wt.exists())

    def test_no_wait_stops_once_auto_merge_is_on(self):
        self.s.land_on_origin()
        before = self.main_sha()
        self.pr(states=["OPEN", "MERGED"])
        out = self.merge("--no-wait")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.calls("pr", "merge")), 1)
        self.assertEqual(len(self.calls("pr", "view")), 1)
        self.assertEqual(self.main_sha(), before)

    def test_refuses_a_pr_that_does_not_target_main(self):
        self.pr(base="XX-1")
        out = self.merge()
        self.assertEqual(out.returncode, 1)
        self.assertIn("targets XX-1, not main", out.stderr)
        self.assertEqual(self.calls("pr", "merge"), [])

    def test_a_pr_behind_main_is_updated_first_and_again_while_waiting(self):
        self.pr(statuses=["BEHIND", "BLOCKED", "BEHIND", "CLEAN"],
                states=["OPEN", "OPEN", "OPEN", "OPEN", "MERGED"])
        out = self.merge()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.calls("pr", "update-branch", "5")), 2)
        names = [c[1] for c in self.s.gh_calls() if c[0] == "pr"]
        self.assertLess(names.index("update-branch"), names.index("merge"))

    def test_a_conflicting_pr_stops_the_wait(self):
        self.pr(statuses=["CLEAN", "DIRTY"])
        out = self.merge()
        self.assertEqual(out.returncode, 1)
        self.assertIn("conflicts with main", out.stderr)


READ = "`gh pr view 5 --json number,state,baseRefName,headRefName,headRefOid," \
       "mergeStateStatus`"


# #145: the wait retries only a read that can pass on a second try (workflow.can_pass,
# or a read that timed out, at GH_READ or the wait's deadline: GhTimeouts); any other
# failed read ends it with exit 1.
class RetriedReads(MergePr):
    def test_reads_failing_in_the_wait_loop_are_said_and_retried(self):
        self.pr(states=["OPEN", "OPEN", "MERGED"])
        # merge-pr's own first read happens before `pr merge`; fail the next two
        self.after_merge(fail_times={"pr view": 2}, fail_stderr="HTTP 502: Bad Gateway")
        out = self.merge()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(
            out.stdout.count(f"{READ} failed: HTTP 502: Bad Gateway; trying again"), 2)
        self.assertIn("PR #5: merged", out.stdout)

    def test_a_rate_limited_read_in_the_wait_is_retried(self):
        self.pr(states=["OPEN", "OPEN", "MERGED"])
        self.after_merge(fail_times={"pr view": 1},
                         fail_stderr="HTTP 429: API rate limit exceeded for user ID 1")
        out = self.merge()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.count("API rate limit exceeded for user ID 1; trying "
                                          "again"), 1)
        self.assertIn("PR #5: merged", out.stdout)

    @unittest.skipIf(sys.platform == "win32", "a signal kills a process only on POSIX")
    def test_a_read_in_the_wait_killed_by_a_signal_is_retried(self):
        self.pr(states=["OPEN", "OPEN", "MERGED"])
        self.after_merge(kill_times={"pr view": 1})
        out = self.merge()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.count(f"{READ} failed: killed by signal 9; trying "
                                          "again"), 1)
        self.assertIn("PR #5: merged", out.stdout)

    def ends_the_wait(self, stderr):
        self.pr()
        self.after_merge(fail=["pr view"], fail_stderr=stderr)
        out = self.merge("--timeout", "3")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertEqual(len(self.calls("pr", "view")), 2)  # the first read, one wait read
        self.assertIn(f"{READ} failed: {stderr}", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertNotIn("trying again", out.stdout)
        self.assertNotIn("has not merged within", out.stderr)

    def test_an_auth_error_in_the_wait_ends_it_at_once(self):
        self.ends_the_wait("HTTP 401: Bad credentials (https://api.github.com/graphql)")

    def test_a_logged_out_gh_in_the_wait_ends_it_at_once(self):
        self.ends_the_wait("To get started with GitHub CLI, please run: gh auth login")

    def test_an_unknown_pr_in_the_wait_ends_it_at_once(self):
        self.ends_the_wait("GraphQL: Could not resolve to a PullRequest with the number "
                           "of 5. (repository.pullRequest)")

    def test_reads_in_the_wait_that_are_not_json_are_retried_until_the_timeout(self):
        self.pr()
        self.after_merge(not_json=["pr view"])
        out = self.merge("--timeout", "1")
        self.assertEqual(out.returncode, 3, out.stderr)
        self.assertGreaterEqual(out.stdout.count(f"{READ} gave no JSON: "), 2)
        self.assertGreaterEqual(out.stdout.count("; trying again"), 2)
        # the last read may be one the deadline cut short, so only the call is pinned
        self.assertIn(f"the last read failed: {READ}", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_a_first_read_failing_with_a_server_error_exits_1_without_retrying(self):
        self.pr()
        self.s.set_gh(fail_times={"pr view": 1}, fail_stderr="HTTP 502: Bad Gateway")
        out = self.merge()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(f"{READ} failed: HTTP 502: Bad Gateway", out.stderr)
        self.assertEqual(len(self.calls("pr", "view")), 1)
        self.assertEqual(self.calls("pr", "merge"), [])


# #145: gh_json's ValueError never escapes main(): output that isn't JSON outside the
# wait is exit 1, naming the read.
class NotJson(MergePr):
    def test_a_first_read_that_is_not_json_exits_1_naming_it(self):
        self.pr()
        self.s.set_gh(not_json=["pr view"])
        out = self.merge()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(f"{READ} gave no JSON", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(self.calls("pr", "merge"), [])

    def test_a_read_after_an_update_that_is_not_json_exits_1_naming_it(self):
        self.pr(statuses=["BEHIND", "CLEAN"])
        self.s.set_gh(on_call={"pr update-branch": {"not_json": ["pr view"]}})
        out = self.merge()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(f"{READ} gave no JSON", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(len(self.calls("pr", "update-branch", "5")), 1)
        self.assertEqual(self.calls("pr", "merge"), [])


class GhFailures(MergePr):
    # #145: merge-pr's own gh() fell back to stdout; gh_out still says something
    def test_a_failed_call_with_an_empty_stderr_still_says_something(self):
        self.pr()
        self.s.set_gh(fail=["pr merge"], fail_stderr="")
        out = self.merge()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("`gh pr merge 5 --squash --auto` failed: no message (exit 1)",
                      out.stderr)


# Review of #138, 1: each single gh call's bound is a named constant that
# STARTER_GH_TIMEOUT replaces; a fake gh that hangs (60 s) is stopped at about 1 s, and
# merge-pr exits as it does on any failed call.
class GhTimeouts(GhTimedOut, MergePr):
    def stopped(self, out, call):
        self.timed_out(out, call)
        self.assertTrue(self.wt.exists())

    def test_a_first_read_that_times_out_exits_1(self):
        self.pr()
        self.s.set_gh(hang=["pr view"])
        self.stopped(self.merge(env=FAST_GH), "pr view 5")
        self.assertEqual(self.calls("pr", "merge"), [])

    def test_a_merge_call_that_times_out_exits_1(self):
        self.pr()
        self.s.set_gh(hang=["pr merge"])
        self.stopped(self.merge(env=FAST_GH), "pr merge 5 --squash --auto")

    # Spec #134 review, item 1 (the user's decision): inside the wait only the retried
    # PR reads are capped by what is left of --timeout; the update and the read after it
    # keep their own bounds, so a healthy PR behind main near the wait's end never exits 1.
    def test_a_healthy_pr_behind_main_at_the_end_of_the_wait_never_exits_1(self):
        self.pr(statuses=["CLEAN", "BEHIND", "CLEAN"])
        self.s.set_gh(slow={"pr view": 0.9})
        out = self.merge("--timeout", "1")
        self.assertIn(out.returncode, (0, 3), out.stderr)
        self.assertEqual(len(self.calls("pr", "update-branch", "5")), 1)
        self.assertNotIn("failed", out.stderr)

    # A hanging update in the wait runs to its own bound (STARTER_GH_TIMEOUT, here 3 s),
    # past what is left of --timeout (1 s), and fails as itself (exit 1), never as
    # "still waiting" (third review of #138, 1).
    def test_an_update_in_the_wait_keeps_its_own_bound_and_fails_as_itself(self):
        self.pr(statuses=["CLEAN", "BEHIND", "CLEAN"])
        self.s.set_gh(hang=["pr update-branch"])
        out = self.merge("--timeout", "1", env={workflow.GH_TIMEOUT_SETTING: "3"})
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("`gh pr update-branch 5` stopped at the 3s deadline", out.stderr)
        self.assertNotIn("has not merged within", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertGreaterEqual(out.seconds, 3)
        self.assertLess(out.seconds, 10)

    # Third review of #138, 1: a real failure after the wait's end is that failure.
    def test_a_check_failing_after_the_wait_ends_is_refused_not_still_waiting(self):
        new = self.s.commit("slow red check", {"scripts/check": "#!/bin/sh\nsleep 2\nexit 1\n"},
                            cwd=self.wt)
        self.s.git("push", "--quiet", "origin", "XX-5", cwd=self.wt)
        self.pr(statuses=["CLEAN", "BEHIND", "CLEAN"], after_update={"headRefOid": new})
        out = self.merge("--local-green", "--timeout", "1")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(f"PR #5: scripts/check failed locally on {new[:12]}", out.stderr)
        self.assertNotIn("has not merged within", out.stderr)

    # #151 review, 2: a read that times out at its own bound (GH_READ, here 1 s) with
    # the wait's deadline still ahead is tried again, as merge-pr's step 4 says.
    def test_a_read_in_the_wait_keeps_its_own_bound(self):
        self.pr()
        self.after_merge(hang=["pr view"])
        out = self.merge("--timeout", "5", env=FAST_GH)
        self.assertEqual(out.returncode, 3, out.stderr)
        self.assertGreaterEqual(
            out.stdout.count(f"{READ} stopped at the 1s deadline; trying again"), 2)
        self.assertIn(f"the last read failed: {READ} stopped at the", out.stderr)
        self.assertLess(out.seconds, 12)

    def test_a_status_post_that_times_out_exits_1_without_merging(self):
        self.pr(states=["OPEN", "MERGED"])
        self.s.set_gh(hang=["api --method POST"])
        out = self.merge("--local-green", env=FAST_GH)
        self.assertEqual(out.returncode, 1, out.stderr)
        for word in ("posting status check on", "gh api timed out"):
            self.assertIn(word, out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertLess(out.seconds, 30)
        self.assertTrue(self.wt.exists())
        self.assertEqual(self.calls("pr", "merge"), [])


class LocalGreen(MergePr):
    def test_green_locally_posts_the_check_status_then_merges(self):
        self.pr(states=["OPEN", "MERGED"])
        out = self.merge("--local-green")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("checking", out.stdout)  # scripts/check's own output
        posts = self.calls("api", "--method", "POST")
        self.assertEqual(len(posts), 1)
        self.assertIn(f"repos/{{owner}}/{{repo}}/statuses/{self.tip}", posts[0])
        self.assertIn("context=check", posts[0])
        self.assertIn("state=success", posts[0])
        names = [c[:2] for c in self.s.gh_calls()]
        self.assertLess(names.index(["api", "--method"]), names.index(["pr", "merge"]))
        self.assertEqual(self.s.git("worktree", "list").count("\n"), 0)  # temp one gone

    def test_setup_and_check_run_with_ci_set_and_it_says_so(self):
        """#8: --local-green stands in for CI, so the CI-only steps run too."""
        setup = self.wt / "scripts/setup"
        setup.parent.mkdir(exist_ok=True)
        setup.write_text("#!/bin/sh\necho \"setup with CI=[$CI]\"\n")
        setup.chmod(0o755)
        self.tip = self.s.commit("setup", cwd=self.wt)
        self.s.git("push", "--quiet", "origin", "XX-5", cwd=self.wt)
        self.pr(states=["OPEN", "MERGED"])
        out = self.s.run([self.s.repo / "scripts" / "merge-pr", "--interval", "0.05",
                          "--local-green", "5"], env={"CI": ""})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("setup with CI=[1]", out.stdout)
        self.assertIn("checking with CI=[1]", out.stdout)
        self.assertIn("CI=1", out.stdout.split("checking with")[0])  # announced before
        self.assertIn("CI-only", out.stdout)

    def test_a_failing_setup_is_reported_once_and_posts_nothing(self):
        setup = self.wt / "scripts/setup"
        setup.parent.mkdir(exist_ok=True)
        setup.write_text("#!/bin/sh\nexit 3\n")
        setup.chmod(0o755)
        self.tip = self.s.commit("setup", cwd=self.wt)
        self.s.git("push", "--quiet", "origin", "XX-5", cwd=self.wt)
        self.pr()
        out = self.merge("--local-green")
        self.assertEqual(out.returncode, 1)
        self.assertEqual((out.stdout + out.stderr).count("scripts/setup failed"), 1,
                         out.stdout + out.stderr)
        self.assertEqual(self.calls("api"), [])

    def test_red_locally_posts_nothing_and_does_not_merge(self):
        self.tip = self.s.commit("break", {"FAIL": "x"}, cwd=self.wt)
        self.s.git("push", "--quiet", "origin", "XX-5", cwd=self.wt)
        self.pr()
        out = self.merge("--local-green")
        self.assertEqual(out.returncode, 1)
        self.assertIn("scripts/check failed locally", out.stderr)
        self.assertEqual(self.calls("api"), [])
        self.assertEqual(self.calls("pr", "merge"), [])


# scripts/setup "installs" deps.txt as the ignored .installed, and says where it ran.
SETUP = ("#!/bin/sh\ncd \"$(dirname \"$0\")/..\" || exit 1\n"
         "! grep -q broken deps.txt || exit 1\n"
         "cp deps.txt .installed && "
         "echo \"setup ran in $(python3 -c 'import os; print(os.getcwd())')\"\n")


class SetUpMain(unittest.TestCase):
    """#28: once main is fast-forwarded, the main checkout is set up again, so a merged
    PR that adds a dependency leaves scripts/check green there."""

    def setUp(self):
        s = self.s = GitSandbox()
        self.addCleanup(s.close)
        s.install(".claude/hooks/workflow.py", "scripts/merge-pr",
                  extra={"scripts/check": CHECK, "scripts/setup": SETUP})
        s.commit("deps", {"deps.txt": "a 1\n",
                          ".gitignore": "__pycache__/\n.claude/worktrees/\n.installed\n"})
        s.git("push", "--quiet", "origin", "main")
        (s.repo / ".installed").write_text("a 1\n")
        self.wt = s.worktree("XX-5", start="main")
        self.tip = s.commit("add b", {"deps.txt": "a 1\nb 2\n"}, cwd=self.wt)
        s.git("push", "--quiet", "origin", "XX-5", cwd=self.wt)

    def merge(self, deps="a 1\nb 2\n"):
        self.s.land_on_origin("squash", {"deps.txt": deps})
        self.s.set_gh(prs=[self.s.pr(5, "XX-5", head=self.tip, states=["OPEN", "MERGED"])])
        return self.s.run([self.s.repo / "scripts" / "merge-pr", "--interval", "0.05", "5"])

    def test_setup_runs_in_the_main_checkout_after_the_fast_forward(self):
        out = self.merge()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"setup ran in {self.s.repo}", out.stdout)
        self.assertLess(out.stdout.index("fast-forwarded"), out.stdout.index("setup ran"))
        self.assertEqual((self.s.repo / ".installed").read_text(), "a 1\nb 2\n")

    def test_no_setup_when_main_did_not_move(self):
        (self.s.repo / "deps.txt").write_text("dirty\n")  # blocks the fast-forward
        out = self.merge()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("not fast-forwarded", out.stdout)
        self.assertNotIn("setup ran", out.stdout)

    def test_a_failing_setup_exits_1_and_says_what_to_run(self):
        out = self.merge(deps="broken\n")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("scripts/setup failed", out.stderr)
        self.assertIn(f"{self.s.repo}", out.stderr)


if __name__ == "__main__":
    unittest.main()
