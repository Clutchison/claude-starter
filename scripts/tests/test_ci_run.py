"""scripts/ci-run, run as a process in a throwaway repo with a fake gh.

The sandbox repo holds ci-run and the hooks' workflow.py; ticket branch XX-21 is cut
from main in its worktree with one commit, not yet pushed. Expected values come from
the ticket that added the script (claude-starter #121): exit 0 when the run on HEAD
passed, 1 when it failed or the push was refused, 124 when --timeout ran out, and the
workflow names check.yml, ci.yml and the `ci_workflow` key's value."""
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

RUN_URL = "https://github.com/example/repo/actions/runs/"
# each setting at its floor (the dispatch grace well above it), so a test waits
# seconds, not minutes; --timeout's minimum is then 5
FAST = {"CI_RUN_LISTING_GRACE": "0.5", "CI_RUN_DISPATCH_GRACE": "60",
        "CI_RUN_FIRST_POLL": "0.1"}


class CiRun(unittest.TestCase):
    def setUp(self):
        s = self.s = GitSandbox()
        self.addCleanup(s.close)
        s.install(".claude/hooks/workflow.py", "scripts/ci-run")
        self.wt = s.worktree("XX-21", start="main")
        self.tip = s.commit("Ticket work", {"feature.txt": "one\n"}, cwd=self.wt)
        self.manifest = s.repo / ".claude" / "starter.json"

    def ci_run(self, *args, env=None, fast=True):
        return self.s.run([self.s.repo / "scripts" / "ci-run", *args], cwd=self.wt,
                          env={**(FAST if fast else {}), **(env or {})})

    def record(self):
        return Path(self.s.git("rev-parse", "--path-format=absolute", "--git-path",
                               "ci-run-dispatched", cwd=self.wt))

    def dispatches(self):
        return [c for c in self.s.gh_calls() if c[:2] == ["workflow", "run"]]

    def on_dispatch(self, conclusion, statuses=("in_progress", "completed")):
        self.s.set_gh(on_dispatch={"statuses": list(statuses), "conclusion": conclusion})

    def run_on(self, sha, conclusion, n, status="completed", workflow="check.yml", **more):
        return {"databaseId": n, "headBranch": "XX-21", "headSha": sha, "status": status,
                "conclusion": conclusion, "workflowName": workflow,
                "url": f"{RUN_URL}{n}", **more}

    def origin_tip(self):
        return self.s.git("rev-parse", "XX-21", cwd=self.s.origin)


class Exits(CiRun):
    def test_pushes_dispatches_and_exits_0_when_the_run_on_head_passes(self):
        self.on_dispatch("success")
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.origin_tip(), self.tip)
        self.assertEqual(self.dispatches(),
                         [["workflow", "run", "check.yml", "--ref", "XX-21"]])
        self.assertIn(f"waiting on {RUN_URL}500", out.stdout)
        listings = [c for c in self.s.gh_calls() if c[:2] == ["run", "list"]]
        self.assertTrue(listings)
        for call in listings:
            self.assertEqual(call[call.index("--commit") + 1], self.tip)

    def test_exits_1_naming_the_run_url_when_the_run_on_head_fails(self):
        self.on_dispatch("failure")
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn(RUN_URL, out.stdout + out.stderr)
        self.assertIn("failure", out.stdout + out.stderr)

    def test_exits_124_saying_to_rerun_and_the_rerun_waits_on_the_same_run(self):
        self.on_dispatch("success", statuses=("in_progress",))
        first = self.ci_run("--timeout", "5")
        self.assertEqual(first.returncode, 124, first.stdout + first.stderr)
        self.assertIn(f"rerun `scripts/ci-run --timeout 5` to keep waiting on {RUN_URL}500",
                      first.stderr)
        state = self.s.gh_state_now()
        state["runs"][0]["statuses"] = ["completed"]
        self.s.set_gh(runs=state["runs"])
        second = self.ci_run("--timeout", "60")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(len(self.dispatches()), 1)

    def test_waits_on_the_run_on_head_when_the_newest_listed_is_an_older_commit(self):
        older = self.s.git("rev-parse", "main")
        for newest, on_head, code in (("success", "failure", 1), ("failure", "success", 0)):
            with self.subTest(newest=newest, on_head=on_head):
                self.s.set_gh(runs=[self.run_on(older, newest, 2),
                                    self.run_on(self.tip, on_head, 1)])
                out = self.ci_run("--timeout", "30")
                self.assertEqual(out.returncode, code, out.stdout + out.stderr)
                self.assertEqual(self.dispatches(), [])

    def test_finds_a_dispatched_run_that_is_listed_only_after_a_while(self):
        self.s.set_gh(on_dispatch={"statuses": ["completed"],
                                   "conclusion": "success", "appear_after": 1})
        out = self.ci_run("--timeout", "30", env={"CI_RUN_FIRST_POLL": "1"})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(len(self.dispatches()), 1)


class Refusals(CiRun):
    def test_a_refused_push_exits_1_without_starting_ci(self):
        """Invariant: CI never starts on a commit that isn't pushed."""
        hook = self.s.origin / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\necho 'refused by the test' >&2\nexit 1\n")
        hook.chmod(0o755)
        self.on_dispatch("success")
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("push", out.stderr)
        self.assertEqual(self.dispatches(), [])
        self.assertEqual(self.s.gh_calls(), [])

    def test_a_detached_head_exits_1_without_pushing_or_starting_ci(self):
        self.s.git("checkout", "--quiet", "--detach", cwd=self.wt)
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("detached", out.stderr)
        self.assertEqual(self.s.gh_calls(), [])
        self.assertEqual(self.s.git("branch", "--list", "XX-21", cwd=self.s.origin), "")

    def test_bad_arguments_exit_2(self):
        for args in (("--timeout",), ("--timeout", "soon"), ("--timeout", "0"), ("x",)):
            with self.subTest(args=args):
                out = self.ci_run(*args)
                self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
                self.assertIn("usage", out.stderr)
        self.assertEqual(self.s.gh_calls(), [])

    def test_a_failed_dispatch_exits_1_naming_it(self):
        self.s.set_gh(fail=["workflow run"])
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("gh workflow run", out.stderr)
        self.assertNotIn("Traceback", out.stderr)


class Deadline(CiRun):
    """Every way the deadline can run out exits 124 with the command to rerun."""

    def timed_out(self, out):
        self.assertEqual(out.returncode, 124, out.stdout + out.stderr)
        self.assertIn("rerun `scripts/ci-run", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_a_listing_that_hangs_past_the_deadline_exits_124(self):
        self.s.set_gh(runs=[self.run_on(self.tip, "", 7, status="in_progress")],
                      hang=["run list"])
        out = self.ci_run("--timeout", "5")
        self.timed_out(out)
        self.assertLess(out.seconds, 30)

    def test_a_dispatch_that_hangs_past_the_deadline_exits_124_and_stays_recorded(self):
        """A dispatch with no answer may have landed, so a rerun waits for it."""
        self.s.set_gh(hang=["workflow run"])
        self.timed_out(self.ci_run("--timeout", "5"))
        self.assertEqual(len(self.dispatches()), 1)
        # recorded, so a rerun waits for it (DispatchOnce shows a record stops a resend)
        self.assertTrue(self.record().is_file())

    def test_a_timeout_above_the_bash_cap_is_refused(self):
        for value in ("581", "600", "9999"):
            with self.subTest(value=value):
                out = self.ci_run("--timeout", value)
                self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
                self.assertIn("580", out.stderr)
        self.assertEqual(self.s.gh_calls(), [])


class FailedListing(CiRun):
    """A `gh run list` that fails in a way that can pass (an HTTP 5xx, a rate limit, a
    network error, output that isn't JSON) says nothing about CI, so it is tried again
    until the deadline (#116 review, 2); one that can't pass (no auth, a 4xx, an
    unknown workflow) exits 1 at once, naming gh's message (#116 review, 2a)."""

    def test_a_listing_that_fails_then_answers_is_tried_again(self):
        for stderr in ("HTTP 502: Bad Gateway (https://api.github.com/graphql)",
                       "API rate limit exceeded for user ID 1.",
                       "error connecting to api.github.com"):
            with self.subTest(stderr=stderr):
                self.s.set_gh(runs=[self.run_on(self.tip, "success", 7)],
                              fail_times={"run list": 2}, fail_stderr=stderr)
                out = self.ci_run("--timeout", "30")
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                self.assertEqual(out.stdout.count("trying again"), 2, out.stdout)
                self.assertEqual(self.dispatches(), [])

    def test_a_listing_that_keeps_failing_exits_124_naming_the_failure(self):
        self.s.set_gh(fail=["run list"], fail_stderr="HTTP 503: Service Unavailable")
        out = self.ci_run("--timeout", "5")
        self.assertEqual(out.returncode, 124, out.stdout + out.stderr)
        self.assertIn("trying again", out.stdout)
        self.assertIn("rerun `scripts/ci-run --timeout 5`", out.stderr)
        self.assertIn("HTTP 503", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_a_listing_that_cannot_pass_exits_1_at_once_naming_it(self):
        for stderr in ("HTTP 401: Bad credentials (https://api.github.com/graphql)",
                       "could not find any workflows named check.yml",
                       "HTTP 404: Not Found (https://api.github.com/repos/x/y)",
                       "To get started with GitHub CLI, please run:  gh auth login"):
            with self.subTest(stderr=stderr):
                self.s.set_gh(fail=["run list"], fail_stderr=stderr)
                out = self.ci_run("--timeout", "30")
                self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
                self.assertIn(stderr.split("  ")[0], out.stderr)
                self.assertNotIn("trying again", out.stdout)
                self.assertLess(out.seconds, 15)
                self.assertNotIn("Traceback", out.stderr)


class DispatchOnce(CiRun):
    def test_a_rerun_before_the_dispatched_run_is_listed_does_not_dispatch_again(self):
        self.s.set_gh(on_dispatch={"statuses": ["queued"], "conclusion": "",
                                   "appear_after": 1000})
        first = self.ci_run("--timeout", "5")
        self.assertEqual(first.returncode, 124, first.stdout + first.stderr)
        self.assertIn("for the run it dispatched", first.stderr)
        self.assertEqual(len(self.dispatches()), 1)
        second = self.ci_run("--timeout", "5")
        self.assertEqual(second.returncode, 124, second.stdout + second.stderr)
        self.assertEqual(len(self.dispatches()), 1)

    def test_a_run_the_push_started_is_waited_on_rather_than_dispatched_over(self):
        self.s.set_gh(runs=[self.run_on(self.tip, "success", 9, hidden=2)])
        out = self.ci_run("--timeout", "30", env={"CI_RUN_LISTING_GRACE": "5"})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.dispatches(), [])

    def test_a_dispatch_gh_refused_is_sent_again_by_a_rerun(self):
        self.s.set_gh(fail=["workflow run"])
        self.assertEqual(self.ci_run("--timeout", "30").returncode, 1)
        self.s.set_gh(fail=[])
        self.on_dispatch("success")
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(len(self.dispatches()), 2)


class FailedRuns(CiRun):
    def test_every_conclusion_but_success_exits_1_naming_it_and_how_to_retry(self):
        for conclusion in ("failure", "cancelled", "timed_out", "action_required",
                           "neutral", "skipped", "startup_failure", "stale"):
            with self.subTest(conclusion=conclusion):
                self.s.set_gh(runs=[self.run_on(self.tip, conclusion, 7)])
                out = self.ci_run("--timeout", "30")
                self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
                self.assertIn(repr(conclusion), out.stderr)
                self.assertIn("gh run rerun 7", out.stderr)
                self.assertIn(f"{RUN_URL}7", out.stderr)
        self.assertEqual(self.dispatches(), [])

    def test_after_gh_run_rerun_it_waits_on_the_new_attempt(self):
        self.s.set_gh(runs=[self.run_on(self.tip, "failure", 7)])
        self.assertEqual(self.ci_run("--timeout", "30").returncode, 1)
        self.s.set_gh(runs=[self.run_on(self.tip, "success", 7,
                                        statuses=["in_progress", "completed"])])
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.dispatches(), [])


class Dispatch(CiRun):
    def test_a_dispatch_too_near_the_deadline_is_neither_sent_nor_recorded(self):
        """A slow listing leaves under the 3 s a dispatch needs."""
        self.s.set_gh(slow={"run list": 2.5})
        first = self.ci_run("--timeout", "5")
        self.assertEqual(first.returncode, 124, first.stdout + first.stderr)
        self.assertIn("no CI was started yet", first.stderr)
        self.assertEqual(self.dispatches(), [])
        self.assertFalse(self.record().exists())
        self.s.set_gh(slow={})
        self.on_dispatch("success")
        second = self.ci_run("--timeout", "30")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(len(self.dispatches()), 1)

    def test_a_record_that_cannot_be_written_is_reported_and_the_wait_goes_on(self):
        self.record().mkdir()
        self.on_dispatch("success")
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("was sent", out.stderr)
        self.assertIn(str(self.record()), out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(len(self.dispatches()), 1)

    def test_a_run_never_listed_is_dispatched_again_once_then_refused(self):
        self.s.set_gh(on_dispatch={"statuses": ["queued"], "conclusion": "",
                                   "appear_after": 1000})
        out = self.ci_run("--timeout", "30", env={"CI_RUN_DISPATCH_GRACE": "1"})
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertEqual(len(self.dispatches()), 2)
        self.assertIn("never listed", out.stderr)
        self.assertIn(str(self.record()), out.stderr)
        # the refusal's fix, as worded: remove the record, then rerun
        self.record().unlink()
        self.on_dispatch("success")
        out = self.ci_run("--timeout", "30", env={"CI_RUN_DISPATCH_GRACE": "1"})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(len(self.dispatches()), 3)

    def test_a_gh_without_run_list_commit_is_named_as_too_old(self):
        self.s.set_gh(unknown_flags=["--commit"])
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("gh 2.40.0", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_a_setting_outside_its_range_exits_2_naming_it(self):
        for name, value in (("CI_RUN_DISPATCH_GRACE", "0"), ("CI_RUN_DISPATCH_GRACE", "0.9"),
                            ("CI_RUN_LISTING_GRACE", "0.4"), ("CI_RUN_FIRST_POLL", "0.05"),
                            ("CI_RUN_FIRST_POLL", "2")):
            with self.subTest(name=name, value=value):
                out = self.ci_run("--timeout", "30", env={name: value})
                self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
                self.assertIn(name, out.stderr)
        self.assertEqual(self.s.gh_calls(), [])

    def test_a_timeout_below_the_minimum_is_refused_naming_it(self):
        """The minimum leaves the listing grace, one poll and the 3 s a dispatch
        needs: 5 s + 1 s + 3 s, plus 1 s, by default; 0.5 + 0.1 + 3 + 1 rounded up in
        FAST."""
        for fast, low, minimum in ((True, "4", "5"), (False, "9", "10")):
            with self.subTest(fast=fast):
                out = self.ci_run("--timeout", low, fast=fast)
                self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
                self.assertIn(f"at least {minimum}", out.stderr)
        self.assertEqual(self.s.gh_calls(), [])

    def test_a_grace_that_is_not_a_number_exits_2_naming_it(self):
        for name in FAST:
            with self.subTest(name=name):
                out = self.ci_run("--timeout", "30", env={name: "soon"})
                self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
                self.assertIn(name, out.stderr)
        self.assertEqual(self.s.gh_calls(), [])


class Workflow(CiRun):
    """The name comes from workflow.ci_workflow(), read from .claude/starter.json."""

    def dispatches_on(self, keys, name):
        settings = json.loads(self.manifest.read_text())
        self.manifest.write_text(json.dumps({**settings, **keys}) + "\n")
        self.on_dispatch("success")
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.dispatches(), [["workflow", "run", name, "--ref", "XX-21"]])
        listed = [c[c.index("--workflow") + 1] for c in self.s.gh_calls()
                  if c[:2] == ["run", "list"]]
        self.assertTrue(listed)
        self.assertEqual(set(listed), {name})

    def test_with_neither_key_it_dispatches_check_yml(self):
        self.dispatches_on({}, "check.yml")

    def test_on_its_own_ci_it_dispatches_ci_yml(self):
        self.dispatches_on({"ci": "own"}, "ci.yml")

    def test_a_ci_workflow_key_names_the_workflow(self):
        self.dispatches_on({"ci_workflow": "build.yml"}, "build.yml")

    def test_an_unreadable_ci_workflow_key_exits_1_before_pushing(self):
        settings = json.loads(self.manifest.read_text())
        self.manifest.write_text(json.dumps({**settings, "ci_workflow": 7}) + "\n")
        out = self.ci_run("--timeout", "30")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("ci_workflow", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(self.s.gh_calls(), [])
        self.assertEqual(self.s.git("branch", "--list", "XX-21", cwd=self.s.origin), "")


if __name__ == "__main__":
    unittest.main()
