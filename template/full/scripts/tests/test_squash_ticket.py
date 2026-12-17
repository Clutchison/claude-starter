"""scripts/squash-ticket, run as a process in a throwaway repo with a fake gh.

The sandbox repo holds squash-ticket, the hooks' workflow.py and a scripts/check that
fails when a file FAIL exists (OneDocRule also builds a sandbox holding the real
scripts/check); the spec's integration branch XX-17 (pushed, in its
worktree) and ticket branch XX-21 cut from it with two pushed commits, in its
worktree. The fake gh says #21's parent is #17."""
import json
import os
import shlex
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import FAST_GH, GhTimedOut, GitSandbox, command  # noqa: E402
import workflow  # noqa: E402  (gitsandbox put the hooks on the path)

# what squash-ticket needs in a project: its own file, the hooks' workflow.py and the
# test scanners it reads changed tests with
SQUASH_TICKET = (".claude/hooks/workflow.py", "scripts/squash-ticket",
                 "scripts/lib/scanners.py", "scripts/lib/pytest_scan.py",
                 "scripts/lib/ts_scan.py")
CHECK = "#!/bin/sh\necho \"checking with CI=[$CI]\"\ntest ! -e FAIL\n"
TRAILER = "Co-Authored-By: Claude <noreply@example.com>"


class SquashTicket(unittest.TestCase):
    def setUp(self):
        s = self.s = GitSandbox()
        self.addCleanup(s.close)
        s.install(*SQUASH_TICKET, extra={"scripts/check": CHECK})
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

    def change(self, path, text="changed\n"):
        """Commit path on XX-21 and push it; its new tip has green CI."""
        self.tip = self.s.commit(f"change {path}", {path: text}, cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        self.ci("success")

    def ticket_of(self, path):
        """XX-21 afresh, cut from XX-17's tip with one pushed commit adding path (a
        squash removes the old one; a refusal leaves it, so it is removed here); no CI
        run on its tip."""
        if self.ticket_wt.exists():
            self.s.git("worktree", "remove", "--force", str(self.ticket_wt))
        self.s.run(["git", "branch", "--quiet", "-D", "XX-21"])
        self.s.worktree("XX-21", start="XX-17")
        self.tip = self.s.commit(f"add {path}", {path: "x\n"}, cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "--force", "origin", "XX-21", cwd=self.ticket_wt)
        self.s.set_gh(runs=[])

    def configure(self, keys):
        """Write .claude/starter.json: the sandbox's own, as setUp left it, plus keys."""
        manifest = self.s.repo / ".claude/starter.json"
        if not hasattr(self, "settings"):
            self.settings = json.loads(manifest.read_text())
        manifest.write_text(json.dumps({**self.settings, **keys}) + "\n")

    def spec_ci_os(self, *value):
        """Commit ci_os = value (no value: no ci_os key) in XX-17's .claude/starter.json
        and push it; the main checkout's copy is left as it is. Cut XX-21 afresh after
        it (ticket_of) so the ticket's tip carries it."""
        manifest = self.spec_wt / ".claude/starter.json"
        settings = json.loads(manifest.read_text())
        settings.pop("ci_os", None)
        if value:
            settings["ci_os"] = value[0]
        self.s.commit("ci_os", {".claude/starter.json": json.dumps(settings) + "\n"},
                      cwd=self.spec_wt)
        self.s.git("push", "--quiet", "origin", "XX-17", cwd=self.spec_wt)

    def run_lists(self):
        """The --branch of each `gh run list` call, in order."""
        return [c[c.index("--branch") + 1] for c in self.s.gh_calls()
                if c[:2] == ["run", "list"]]

    def review_worktree(self):
        """The spec's review branch, XX-17-review, with one pushed commit and green CI;
        returns its worktree and tip."""
        review = self.s.worktree("XX-17-review", start="XX-17")
        sha = self.s.commit("fix", {"fix.txt": "f\n"}, cwd=review)
        self.s.git("push", "--quiet", "origin", "XX-17-review", cwd=review)
        self.s.set_gh(runs=[{"headBranch": "XX-17-review", "headSha": sha,
                             "status": "completed", "conclusion": "success"}])
        return review, sha

    def install_triage_labels(self):
        """Put docs/agents/triage-labels.md on main and in the ticket, so the squash
        lists the tracker's labels; the ticket's new tip has green CI."""
        self.s.install("docs/agents/triage-labels.md")
        self.s.git("merge", "--quiet", "main", cwd=self.ticket_wt)
        self.tip = self.s.git("rev-parse", "HEAD", cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        self.ci("success")

    def squash(self, *args, cwd=None, env=None):
        return self.s.run([self.s.repo / "scripts" / "squash-ticket", *args],
                          cwd=cwd or self.s.repo,
                          env={"TMPDIR": str(self.s.root), **(env or {})})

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
        self.s.set_gh(runs=[])  # #185: no CI run on the tip is needed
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
        self.review_worktree()
        out = self.squash("--review", "17")
        self.assertEqual(out.returncode, 0, out.stderr)
        tip = self.origin_tip("XX-17")
        self.assertEqual(self.s.git("log", "-1", "--format=%s", tip), "Review fixes for spec #17")
        self.assertEqual(self.writes(), [["issue", "comment", "17", "--body",
                                          f"Review fixes squashed into XX-17 as {tip}."]])

    def test_the_squash_runs_the_full_check_on_a_branch_without_the_key(self):
        # #203: the squash's check is the gate after a ticket-branch run, so it passes
        # no --ticket-branch and runs on the spec branch, which has no starterSpec key.
        record = self.s.root / "check-args"
        self.s.commit("recording check", {"scripts/check": (
            '#!/bin/sh\nb=$(git symbolic-ref --quiet --short HEAD)\n'
            f'echo "args=[$*] branch=[$b] key=[$(git config --get "branch.$b.starterSpec")]"'
            f' >> "{record}"\n')}, cwd=self.spec_wt)
        self.s.git("push", "--quiet", "origin", "XX-17", cwd=self.spec_wt)
        self.ticket_of("feature.txt")
        self.s.git("config", "branch.XX-21.starterSpec", "17")
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(record.read_text(), "args=[] branch=[XX-17] key=[]\n")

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
                         env={"CI": "", "TMPDIR": str(self.s.root)})
        self.assertEqual(out.returncode, 0, out.stderr)
        local = out.stdout.split("posted status")[0]
        self.assertIn("checking with CI=[1]", local)
        self.assertIn("CI-only", local)


class Refusals(SquashTicket):
    def test_refuses_unless_ci_passed_on_the_exact_tip(self):
        self.change(".github/workflows/x.yml")  # #185: a CI path needs CI on the tip
        for conclusion, sha, status, words in (
                ("failure", None, "completed", ("ended 'failure'",)),
                ("", None, "in_progress", ("still running",)),
                ("success", "0" * 40, "completed", ("no CI run", "scripts/ci-run"))):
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

    def test_a_failed_squash_names_ci_run_only_when_the_tips_ci_was_required(self):
        # #171 review, 4: the fix's new tip needs CI again before the re-run
        self.change("FAIL", "x\n")
        out = self.squash("21")
        self.refused(out, "scripts/check failed on the squash", "Fix it on XX-21")
        self.assertNotIn("scripts/ci-run", out.stderr)
        self.change(".github/workflows/x.yml")
        out = self.squash("21")
        self.refused(out, "scripts/check failed on the squash",
                     "Fix it on XX-21, run `scripts/ci-run` in its worktree")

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

    # #89: git's paths are read with -z, so each is named as it is, whole.
    def test_a_dirty_file_with_a_space_and_non_ascii_is_named_unquoted(self):
        for wt in (self.spec_wt, self.ticket_wt):
            with self.subTest(wt.name):
                (wt / "\u00e4 b.md").write_text("x")
                out = self.squash("21")
                (wt / "\u00e4 b.md").unlink()
                self.refused(out, f"{wt} has uncommitted changes (\u00e4 b.md)")
                self.assertNotIn('"', out.stderr)

    def test_a_modified_tracked_file_listed_first_is_named_in_full(self):
        (self.spec_wt / "scripts/check").write_text(CHECK + "# changed\n")
        self.refused(self.squash("21"), "uncommitted changes (scripts/check)")

    def test_a_conflict_in_a_file_with_a_space_is_named_whole(self):
        self.s.commit("spec side", {"a b.md": "spec\n"}, cwd=self.spec_wt)
        self.s.git("push", "--quiet", "origin", "XX-17", cwd=self.spec_wt)
        self.tip = self.s.commit("ticket side", {"a b.md": "ticket\n"}, cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        self.ci("success")
        self.refused(self.squash("21"), "conflicts in a b.md;")


# 20000 numbered lines (over 64 KiB), then a marker on stderr, then exit 1: more than
# the 40 lines a failure prints, so the printed tail and the full log differ.
LOUD_CHECK = ("#!/bin/sh\ni=1\nwhile [ $i -le 20000 ]; do echo \"line $i\"; i=$((i+1)); done\n"
              "echo MARKER-119 >&2\nexit 1\n")
# An error line, then 100 progress frames joined by bare \r on one line, then a marker.
PROGRESS_CHECK = ("#!/bin/sh\nprintf 'ERROR-START\\n'\ni=0\n"
                  "while [ $i -lt 100 ]; do printf '\\rframe %s' $i; i=$((i+1)); done\n"
                  "printf '\\nMARKER-119\\n'\nexit 1\n")


class CheckLog(SquashTicket):
    """#119: a failed squash keeps scripts/check's output in a log file under the temp
    dir and names it, however the caller pipes squash-ticket's own output."""

    def loud_check_on(self, wt, branch, text=LOUD_CHECK):
        (wt / "scripts" / "check").write_text(text)
        self.s.commit("loud check", cwd=wt)
        self.s.git("push", "--quiet", "origin", branch, cwd=wt)

    def log(self, name):
        return self.s.root / name

    def failure_line(self, out):
        return next(line for line in out.stderr.splitlines()
                    if line.startswith("squash-ticket: "))

    def make_unstartable(self, path):
        """Leave the script at path unable to start: its exec bit cleared, and on
        Windows, where workflow.script() starts a #! script through its interpreter
        whatever its bits, a #! line naming an interpreter that doesn't exist."""
        path.chmod(0o644)
        if os.name == "nt":
            lines = path.read_text().splitlines(keepends=True)
            path.write_text("".join(["#!/no/such/interpreter\n", *lines[1:]]))

    def test_a_failing_check_on_the_squash_names_a_log_holding_its_output(self):
        self.loud_check_on(self.spec_wt, "XX-17")
        out = self.squash("21")
        self.refused(out, "scripts/check failed on the squash")
        log = self.log("squash-XX-17-21-check.log")
        self.assertIn(f"; full output: {log}", self.failure_line(out))
        self.assertIn("MARKER-119", log.read_text())
        self.assertIn("line 1\n", log.read_text())

    def test_a_caller_that_cuts_the_output_still_leaves_the_full_log(self):
        """As #84 and #104 ran it: through `| tail`."""
        self.loud_check_on(self.spec_wt, "XX-17")
        argv = shlex.join(command([self.s.repo / "scripts" / "squash-ticket", "21"]))
        out = self.s.run(["sh", "-c", f"{argv} 2>&1 | tail -n 1"],
                         env={"TMPDIR": str(self.s.root)})
        self.assertNotIn("MARKER-119", out.stdout)
        text = self.log("squash-XX-17-21-check.log").read_text()
        self.assertIn("line 1\n", text)
        self.assertIn("MARKER-119", text)

    def test_stderr_before_the_failure_line_is_the_logs_last_40_lines(self):
        self.loud_check_on(self.spec_wt, "XX-17")
        out = self.squash("21")
        lines = out.stderr.splitlines()
        before = lines[:lines.index(self.failure_line(out))]
        log = self.log("squash-XX-17-21-check.log").read_text().splitlines()
        self.assertGreater(len(log), 40)
        self.assertEqual(before, log[-40:])
        self.assertEqual(before[-1], "MARKER-119")

    def test_bare_carriage_returns_do_not_push_the_error_out_of_the_tail(self):
        """#119 review, 5: the tail splits on \\n only, so progress frames count as one."""
        self.loud_check_on(self.spec_wt, "XX-17", PROGRESS_CHECK)
        out = self.squash("21")
        self.refused(out, "scripts/check failed on the squash")
        self.assertIn("ERROR-START", out.stderr)
        self.assertIn("MARKER-119", out.stderr)

    def test_a_check_that_cannot_start_names_no_log(self):
        """#119 review, 4: an earlier run's log is never this failure's evidence."""
        stale = self.log("squash-XX-17-21-check.log")
        stale.write_text("stale evidence from an earlier run\n")
        self.make_unstartable(self.spec_wt / "scripts" / "check")
        self.s.commit("unrunnable check", cwd=self.spec_wt)
        self.s.git("push", "--quiet", "origin", "XX-17", cwd=self.spec_wt)
        base = self.origin_tip("XX-17")
        out = self.squash("21")
        self.refused(out, "scripts/check could not start", "reset to")
        self.assertNotIn("full output", out.stderr)
        self.assertNotIn("stale evidence", out.stderr)
        self.assertEqual(self.origin_tip("XX-17"), base)

    def test_a_local_green_check_that_cannot_start_is_refused_naming_no_log(self):
        """#119 re-review, 1: the twin of the squash's "could not start"."""
        self.make_unstartable(self.ticket_wt / "scripts" / "check")
        self.tip = self.s.commit("unrunnable check", cwd=self.ticket_wt)
        out = self.squash("--local-green", "21")
        self.refused(out, "scripts/check could not start")
        self.assertNotIn("Traceback", out.stderr)
        self.assertNotIn("full output", out.stderr)

    def test_an_old_log_that_cannot_be_removed_is_refused_naming_it(self):
        """#119 review, 3: a fixed-name file someone else owns in a shared temp dir."""
        for args, name in ((("21",), "squash-XX-17-21-check.log"),
                           (("--local-green", "21"), "squash-XX-17-21-local-green.log")):
            with self.subTest(args=args):
                log = self.log(name)
                log.mkdir()
                (log / "theirs").write_text("x\n")
                base = self.origin_tip("XX-17")
                out = self.squash(*args)
                self.refused(out, str(log))
                self.assertNotIn("Traceback", out.stderr)
                self.assertEqual(self.origin_tip("XX-17"), base)

    def test_a_caller_that_stops_reading_still_gets_the_squash_finished(self):
        """#119 review, 2: stdout's reader is gone before the first line (`| head`);
        squash-ticket still pushes, comments, closes and cleans up, without a traceback.
        GitSandbox.run always captures, so this hands the process a pipe with no reader."""
        before = self.origin_tip("XX-17")
        read, write = os.pipe()
        os.close(read)
        try:
            out = subprocess.run(command([self.s.repo / "scripts" / "squash-ticket", "21"]),
                                 cwd=self.s.repo, stdout=write, stderr=subprocess.PIPE,
                                 env={**self.s.env, "TMPDIR": str(self.s.root)}, text=True,
                                 timeout=60)
        finally:
            os.close(write)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        tip = self.origin_tip("XX-17")
        self.assertNotEqual(tip, before)
        self.assertEqual(self.writes(), [
            ["issue", "comment", "21", "--body", f"Squashed into XX-17 as {tip}."],
            ["issue", "close", "21", "--reason", "completed"]])
        self.assertFalse(self.ticket_wt.exists())

    def test_review_names_a_log_for_the_review(self):
        self.loud_check_on(self.spec_wt, "XX-17")
        self.review_worktree()
        out = self.squash("--review", "17")
        self.refused(out, "scripts/check failed on the squash")
        log = self.log("squash-XX-17-review-check.log")
        self.assertIn(f"; full output: {log}", self.failure_line(out))
        self.assertIn("MARKER-119", log.read_text())

    def test_local_green_names_a_log_holding_the_checks_output(self):
        self.loud_check_on(self.ticket_wt, "XX-21")
        out = self.squash("--local-green", "21")
        self.refused(out, "failed locally")
        log = self.log("squash-XX-17-21-local-green.log")
        self.assertIn(f"; full output: {log}", self.failure_line(out))
        self.assertIn("MARKER-119", log.read_text())
        lines = out.stderr.splitlines()
        self.assertEqual(lines[:lines.index(self.failure_line(out))],
                         log.read_text().splitlines()[-40:])

    def test_a_local_green_setup_failure_names_no_log(self):
        stale = self.log("squash-XX-17-21-local-green.log")
        stale.write_text("stale evidence from an earlier run\n")
        setup = self.ticket_wt / "scripts" / "setup"
        setup.write_text("#!/bin/sh\necho setup broke\nexit 1\n")
        setup.chmod(0o755)
        self.s.commit("break setup", cwd=self.ticket_wt)
        out = self.squash("--local-green", "21")
        self.refused(out, "failed locally")
        self.assertNotIn("full output", out.stderr)
        self.assertNotIn("stale evidence", out.stderr)
        self.assertNotIn(str(stale), out.stderr)


class CiWorkflow(SquashTicket):
    """#105: the CI workflow squash-ticket waits on is the starter.json `ci_workflow`
    key, else ci.yml when "ci" is "own", else check.yml, so a project on its own CI
    can squash on CI alone."""

    CASES = (({}, "check.yml"), ({"ci": "own"}, "ci.yml"),
             ({"ci_workflow": "build.yml"}, "build.yml"),
             ({"ci": "own", "ci_workflow": "build.yml"}, "build.yml"))

    def setUp(self):
        super().setUp()
        self.manifest = self.s.repo / ".claude/starter.json"
        self.settings = json.loads(self.manifest.read_text())

    # #185: the spec tip's run is read first, then, for a diff touching a CI path,
    # the ticket tip's.
    def asked_for(self):
        return [c[c.index("--workflow") + 1] for c in self.s.gh_calls()
                if c[:2] == ["run", "list"]]

    def squashes_on(self, case):
        keys, name = self.CASES[case]
        self.configure(keys)
        self.change(".github/workflows/x.yml")
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.asked_for(), [name, name])

    def test_with_neither_key_it_waits_on_check_yml(self):
        self.squashes_on(0)

    def test_on_its_own_ci_it_waits_on_ci_yml_and_squashes_on_it(self):
        self.squashes_on(1)

    def test_a_ci_workflow_key_is_used_without_own_ci(self):
        self.squashes_on(2)

    def test_a_ci_workflow_key_is_used_with_own_ci(self):
        self.squashes_on(3)

    def test_refusal_without_a_run_names_the_resolved_workflow(self):
        self.change(".github/workflows/x.yml")
        for keys, name in self.CASES:
            with self.subTest(keys=keys):
                self.configure(keys)
                self.ci("success", "0" * 40)
                self.s.clear_gh_calls()
                self.refused(self.squash("21"), f"gh workflow run {name} --ref XX-21")
                self.assertEqual(self.asked_for(), [name, name])

    def test_on_its_own_ci_a_refusal_names_the_ci_workflow_key_as_the_fix(self):
        """A project whose own workflow isn't ci.yml finds no run, or gh fails on the
        unknown name; either way the fix is the key."""
        fix = "set `ci_workflow` in .claude/starter.json"
        self.change(".github/workflows/x.yml")
        for keys, gh, words in (
                ({"ci": "own"}, {"runs": []}, ("no CI run", "isn't ci.yml", fix)),
                ({"ci": "own"}, {"fail": ["run list"]}, ("gh run list", fix)),
                ({"ci_workflow": "b.yml"}, {"runs": []}, ("isn't b.yml", fix))):
            with self.subTest(keys=keys, gh=gh):
                self.configure(keys)
                self.s.set_gh(**gh)
                self.refused(self.squash("21"), *words)
        self.configure({})
        self.s.set_gh(fail=[], runs=[])
        out = self.squash("21")
        self.refused(out, "no CI run")
        self.assertNotIn("ci_workflow", out.stderr)

    def test_ci_workflow_prints_the_name_and_touches_nothing(self):
        for keys, name in self.CASES:
            with self.subTest(keys=keys):
                self.configure(keys)
                self.s.clear_gh_calls()
                before = self.state()
                for cwd in (self.s.repo, self.ticket_wt):
                    out = self.squash("--ci-workflow", cwd=cwd)
                    self.assertEqual((out.returncode, out.stdout, out.stderr),
                                     (0, f"{name}\n", ""))
                self.assertEqual(self.s.gh_calls(), [])
                self.assertEqual(self.state(), before)

    def test_ci_workflow_takes_no_other_argument(self):
        self.assertEqual(self.squash("--ci-workflow", "21").returncode, 2)

    def test_ci_workflow_refuses_without_a_readable_starter_json(self):
        outside = self.s.root / "outside"
        outside.mkdir()
        for text, cwd, words in (
                (None, outside, ("no git repo",)),
                ("{not json", self.s.repo, ("can't read", "starter.json")),
                ("[]", self.s.repo, ("starter.json", "no JSON object")),
                (False, self.s.repo, ("can't read", "starter.json"))):
            with self.subTest(text=text, cwd=cwd.name):
                if text is False:
                    self.manifest.unlink()
                elif text is not None:
                    self.manifest.write_text(text)
                out = self.squash("--ci-workflow", cwd=cwd)
                self.assertEqual((out.returncode, out.stdout), (1, ""), out.stderr)
                for word in words:
                    self.assertIn(word, out.stderr)
                self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(self.s.gh_calls(), [])

    def test_a_ci_workflow_that_is_not_a_non_empty_string_refuses(self):
        for value in ("", "  ", 7, None, ["ci.yml"]):
            with self.subTest(value=value):
                self.configure({"ci": "own", "ci_workflow": value})
                before = self.state()
                for args in (("21",), ("--ci-workflow",)):
                    out = self.squash(*args)
                    self.refused(out, ".claude/starter.json", "ci_workflow")
                    self.assertNotIn("Traceback", out.stderr)
                    self.assertEqual(out.stdout, "")
                self.assertEqual(self.state(), before)
                self.assertFalse(any(c[:2] == ["run", "list"] for c in self.s.gh_calls()))

    # Whole-spec review of #104, 3: --local-green never uses the workflow.
    def test_local_green_squashes_over_a_ci_workflow_it_never_uses(self):
        self.configure({"ci_workflow": 7})
        self.s.set_gh(runs=[])
        out = self.squash("--local-green", "21")
        self.assertEqual(out.returncode, 0, out.stderr)

    # Whole-spec review of #104, 4: the refusal names the real cause.
    def test_a_starter_json_that_cannot_be_read_is_named_not_a_missing_prefix(self):
        self.manifest.write_text("{not json")
        out = self.squash("21")
        self.refused(out, "can't read", "starter.json")
        self.assertNotIn("names no ticket prefix", out.stderr)


class CiOnTheTicketsTip(SquashTicket):
    """#185: step 5's check on the squash is the gate, so CI must pass on the ticket's
    tip only when its diff touches a path only CI runs (.claude/starter.json included),
    or when ci_os, as the ticket's tip holds it, names a runner that isn't Linux and the
    diff changes more than docs. ci_os is set on the spec branch, as a ticket's tip
    inherits it."""

    def needs_ci(self):
        """With no run on the tip the squash is refused as today, changing nothing;
        with a passing run it squashes."""
        self.s.set_gh(runs=[])
        before = self.state()
        self.refused(self.squash("21"), "no CI run", "scripts/ci-run")
        self.assertEqual(self.state(), before)
        self.ci("success")
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)

    def squashes_without_ci(self):
        self.s.set_gh(runs=[])
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("the check on the squash is the gate", out.stdout)
        # #171 review round 2, R5: the message names the docstring's three conditions
        self.assertIn("no path only CI runs or reads changed, ci_os didn't change", out.stdout)
        self.assertEqual(self.run_lists(), ["XX-17"])  # the spec tip's read alone

    def test_a_code_diff_squashes_with_no_run_on_its_tip(self):
        self.squashes_without_ci()

    def test_a_diff_touching_github_workflows_needs_ci_on_its_tip(self):
        self.change(".github/workflows/x.yml")
        self.needs_ci()

    def test_a_diff_touching_a_ci_only_step_needs_ci_on_its_tip(self):
        self.change("scripts/check.d/ci/90-e2e")
        self.needs_ci()

    def test_a_non_linux_ci_os_needs_ci_for_a_code_diff(self):
        self.spec_ci_os(["ubuntu-latest", "windows-latest"])
        self.ticket_of("feature.py")
        self.needs_ci()

    def test_a_non_linux_ci_os_squashes_a_docs_only_diff_without_ci(self):
        self.spec_ci_os(["ubuntu-latest", "windows-latest"])
        self.ticket_of("docs/guide.md")
        self.squashes_without_ci()

    def test_a_ci_os_of_ubuntu_runners_alone_or_none_requires_nothing(self):
        for value in (["ubuntu-latest", "ubuntu-22.04"],), ():
            with self.subTest(value=value):
                self.spec_ci_os(*value)
                self.ticket_of(f"feature{len(value)}.py")
                self.s.clear_gh_calls()
                self.squashes_without_ci()

    def test_a_ci_os_that_is_not_a_list_of_names_needs_ci_for_a_code_diff(self):
        # #185 review, 2: [] passes all() but CI's os job rejects it.
        for n, value in enumerate(("ubuntu-latest", [], ["ubuntu-latest", ""], [7])):
            with self.subTest(value=value):
                self.spec_ci_os(value)
                self.ticket_of(f"feature{n}.py")
                self.s.clear_gh_calls()
                self.needs_ci()

    # #185 review, 1: ci_os is the ticket's tip's, never the main checkout's.
    def test_ci_os_on_the_spec_branch_gates_a_code_diff_the_main_checkout_does_not_know(self):
        self.spec_ci_os(["ubuntu-latest", "macos-latest"])
        self.ticket_of("feature.py")
        self.needs_ci()

    def test_ci_os_only_in_the_main_checkout_does_not_gate(self):
        self.configure({"ci_os": ["ubuntu-latest", "macos-latest"]})
        self.squashes_without_ci()

    def test_a_diff_under_github_actions_needs_ci_on_its_tip(self):
        # #171 review, 3: a workflow's local action is a path CI reads too
        self.change(".github/actions/setup/action.yml")
        self.needs_ci()

    # #171 review, 2: what the gate reads of .claude/starter.json is ci_os alone.
    def test_a_ticket_changing_ci_os_needs_ci_on_its_tip(self):
        for n, settings in enumerate((
                '{"prefix": "XX", "ci_os": ["ubuntu-latest", "macos-latest"]}\n',
                '{"prefix": "XX", "ci_os": ["ubuntu-22.04"]}\n', "{not json\n")):
            with self.subTest(settings=settings):
                self.ticket_of(f"feature{n}.py")
                self.change(".claude/starter.json", settings)
                self.s.clear_gh_calls()
                self.needs_ci()

    def test_a_ticket_deleting_starter_json_needs_ci_on_its_tip(self):
        # CI's os job can't open a missing file, so ci_os changes to malformed
        self.s.git("rm", "--quiet", ".claude/starter.json", cwd=self.ticket_wt)
        self.tip = self.s.commit("no manifest", cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        self.needs_ci()

    def test_a_starter_json_change_leaving_ci_os_alone_needs_no_ci(self):
        for n, ci_os in enumerate(((), (["ubuntu-latest"],))):
            with self.subTest(ci_os=ci_os):
                self.ticket_of(f"feature{n}.py")
                settings = json.loads((self.ticket_wt / ".claude/starter.json").read_text())
                settings["skip_checks"] = ["30-x"]
                if ci_os:  # the default, written out: the same runners
                    settings["ci_os"] = ci_os[0]
                self.change(".claude/starter.json", json.dumps(settings) + "\n")
                self.s.clear_gh_calls()
                self.squashes_without_ci()

    def merge_rule_refusal(self):
        """The squash is refused, changing nothing, for ci_os differing at the spec's
        tip, even with green CI on the ticket's tip."""
        self.ci("success")
        before = self.state()
        self.refused(self.squash("21"), "ci_os", "merge XX-17 into XX-21",
                     "the merge rule", "scripts/ci-run")
        self.assertEqual(self.state(), before)

    def test_ci_os_moved_on_the_spec_tip_refuses_a_code_diff_until_it_is_merged_in(self):
        self.spec_ci_os(["ubuntu-latest", "windows-latest"])  # after XX-21 was cut
        self.merge_rule_refusal()
        # the fix as worded: merge the spec tip in, run CI on it, re-run
        self.s.git("merge", "--quiet", "--no-edit", "origin/XX-17", cwd=self.ticket_wt)
        self.tip = self.s.git("rev-parse", "HEAD", cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        self.needs_ci()

    def test_ci_os_moved_on_the_spec_tip_refuses_a_ci_path_diff_too(self):
        self.change(".github/workflows/x.yml")
        self.spec_ci_os(["ubuntu-latest", "windows-latest"])
        self.merge_rule_refusal()

    def test_ci_os_changed_on_both_tips_refuses(self):
        self.spec_ci_os(["ubuntu-latest"])
        self.ticket_of("feature.py")  # base: ubuntu alone, written out
        self.spec_ci_os(["ubuntu-latest", "windows-latest"])
        self.change(".claude/starter.json",
                    '{"prefix": "XX", "ci_os": ["ubuntu-latest", "macos-latest"]}\n')
        self.merge_rule_refusal()

    def test_ci_os_changed_by_the_ticket_alone_needs_ci_without_the_merge_rule(self):
        self.change(".claude/starter.json",
                    '{"prefix": "XX", "ci_os": ["ubuntu-latest", "windows-latest"]}\n')
        self.needs_ci()

    def test_ci_os_moved_on_the_spec_tip_squashes_a_docs_only_diff_without_ci(self):
        self.ticket_of("docs/guide.md")
        self.spec_ci_os(["ubuntu-latest", "windows-latest"])
        self.squashes_without_ci()

    def test_ci_os_moved_back_to_linux_on_the_spec_tip_squashes_without_ci(self):
        # the squash's CI runs Linux alone, which the check on the squash covers
        self.spec_ci_os(["ubuntu-latest", "windows-latest"])
        self.ticket_of("feature.py")
        self.spec_ci_os()
        self.squashes_without_ci()


class SpecTip(SquashTicket):
    """#185: the newest CI run on the spec branch's tip is read before anything else
    of the squash; a failed one refuses, naming the run. In progress, or none, passes."""

    def on_spec(self, conclusion, status="completed", sha=None):
        """The fake gh lists one run on XX-17's tip (or on sha), at https://ci/9."""
        self.s.set_gh(runs=[{"databaseId": 9, "headBranch": "XX-17",
                             "headSha": sha or self.origin_tip("XX-17"), "status": status,
                             "conclusion": conclusion, "url": "https://ci/9"}])

    def squashes(self):
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_a_failed_run_refuses_before_anything_naming_it(self):
        self.change(".github/workflows/x.yml")  # so the ticket's tip would be read too
        for conclusion in ("failure", "cancelled", "timed_out", "action_required"):
            with self.subTest(conclusion=conclusion):
                self.on_spec(conclusion)
                self.s.clear_gh_calls()
                before = self.state()
                self.refused(self.squash("21"), f"ended {conclusion!r}", "https://ci/9",
                             "fix the tip first")
                self.assertEqual(self.state(), before)
                self.assertEqual(self.run_lists(), ["XX-17"])

    def test_a_run_in_progress_squashes(self):
        self.on_spec("", status="in_progress")
        self.squashes()

    def test_no_run_squashes(self):
        self.s.set_gh(runs=[])
        self.squashes()

    def test_a_skipped_or_neutral_run_squashes(self):
        for conclusion in ("skipped", "neutral"):
            with self.subTest(conclusion=conclusion):
                self.ticket_of(f"{conclusion}.txt")
                self.on_spec(conclusion)
                self.squashes()

    def test_a_failed_run_on_an_older_spec_commit_is_ignored(self):
        older = self.origin_tip("XX-17")
        self.s.commit("spec moves on", {"spec.txt": "s\n"}, cwd=self.spec_wt)
        self.s.git("push", "--quiet", "origin", "XX-17", cwd=self.spec_wt)
        self.on_spec("failure", sha=older)
        self.squashes()

    def test_a_failed_read_refuses_changing_nothing(self):
        self.s.set_gh(fail=["run list"])
        before = self.state()
        self.refused(self.squash("21"), "gh run list")
        self.assertEqual(self.state(), before)

    # #171 review, 1: --fixes-red-tip lands a fix over a red tip, gated by the check.
    def test_fixes_red_tip_squashes_over_a_red_tip_and_says_so_naming_the_run(self):
        self.on_spec("failure")
        out = self.squash("--fixes-red-tip", "21")
        self.assertEqual(out.returncode, 0, out.stderr)
        [comment] = [c for c in self.writes() if c[:2] == ["issue", "comment"]]
        self.assertIn("over a red spec tip", comment[-1])
        self.assertIn("https://ci/9", comment[-1])

    def test_fixes_red_tip_on_a_tip_that_is_not_red_says_nothing_of_red(self):
        self.on_spec("success")
        out = self.squash("--fixes-red-tip", "21")
        self.assertEqual(out.returncode, 0, out.stderr)
        [comment] = [c for c in self.writes() if c[:2] == ["issue", "comment"]]
        self.assertNotIn("red", comment[-1])

    def test_fixes_red_tip_still_lands_nothing_the_check_on_the_squash_fails(self):
        self.change("FAIL", "x\n")
        self.on_spec("failure")
        base = self.origin_tip("XX-17")
        self.refused(self.squash("--fixes-red-tip", "21"),
                     "scripts/check failed on the squash")
        self.assertEqual(self.origin_tip("XX-17"), base)

    def test_fixes_red_tip_still_requires_ci_on_a_tickets_tip_that_needs_it(self):
        self.change(".github/workflows/x.yml")
        self.on_spec("failure")  # and no run on the ticket's tip
        before = self.state()
        self.refused(self.squash("--fixes-red-tip", "21"), "no CI run", "scripts/ci-run")
        self.assertEqual(self.state(), before)

    def test_fixes_red_tip_works_with_review(self):
        review, _ = self.review_worktree()
        self.on_spec("failure")
        out = self.squash("--fixes-red-tip", "--review", "17", cwd=review)
        self.assertEqual(out.returncode, 0, out.stderr)
        [comment] = [c for c in self.writes() if c[:2] == ["issue", "comment"]]
        self.assertIn("over a red spec tip", comment[-1])

    def test_fixes_red_tip_with_local_green_is_a_usage_error(self):
        # --local-green reads no CI, so there is no red tip for the flag to pass over
        out = self.squash("--fixes-red-tip", "--local-green", "21")
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertEqual(self.writes(), [])

    def test_local_green_reads_no_ci(self):
        self.on_spec("failure")
        out = self.squash("--local-green", "21")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.run_lists(), [])


class OneDocRule(SquashTicket):
    """#185: scripts/check's docs-only run and squash-ticket's ci_os rule take a doc to
    be the same thing (workflow.is_doc())."""

    PATHS = ("a.md", "docs/x.md", ".claude/x.md", ".agents/s/SKILL.md",
             "scripts/check.d/x.md", "docs/agents/triage-labels.md", "x.MD", "a.py")
    DOCS = ("a.md", "docs/x.md")

    def check_says_doc(self, path):
        """Whether scripts/check takes a branch adding only path as a docs-only change."""
        c = GitSandbox()
        self.addCleanup(c.close)
        c.install("scripts/check", ".claude/hooks/workflow.py",
                  extra={"scripts/check.d/10-step": "#!/bin/sh\nexit 0\n"})
        c.git("checkout", "--quiet", "-b", "t")
        c.commit("add", {path: "x\n"})
        out = c.run([c.repo / "scripts/check"], env={"CI": ""})
        return "10-step: skipped (docs-only change)" in out.stdout

    def squash_says_doc(self, path):
        """Whether squash-ticket, with Windows in the spec branch's ci_os, squashes a
        ticket adding only path with no CI run on its tip."""
        self.ticket_of(path)
        out = self.squash("21")
        if out.returncode != 0:
            self.assertIn("no CI run", out.stderr)
        return out.returncode == 0

    def test_check_and_squash_ticket_classify_paths_alike(self):
        self.spec_ci_os(["windows-latest"])
        by_check = [p for p in self.PATHS if self.check_says_doc(p)]
        by_squash = [p for p in self.PATHS if self.squash_says_doc(p)]
        self.assertEqual(by_check, by_squash)
        self.assertEqual(by_check, list(self.DOCS))


class Labels(SquashTicket):
    """#9: a bug filed with --label needs-triage needs that label on the tracker."""

    def setUp(self):
        super().setUp()
        self.install_triage_labels()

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


# #138: every gh call has a timeout. STARTER_GH_TIMEOUT=1 replaces each bound, so a
# fake gh that hangs (60 s) is stopped at about 1 s.
class GhTimeouts(GhTimedOut, SquashTicket):
    def setUp(self):
        super().setUp()
        self.install_triage_labels()

    def test_each_read_that_times_out_is_refused_changing_nothing(self):
        for prefix in ("issue view", "label list", "pr list", "run list"):
            with self.subTest(prefix=prefix):
                self.s.set_gh(hang=[prefix])
                self.s.clear_gh_calls()
                before = self.state()
                out = self.squash("21", env=FAST_GH)
                self.timed_out(out, prefix)
                self.assertEqual(self.writes(), [])
                self.assertEqual(self.state(), before)

    # #185: the spec tip's read is the only run list for a diff needing no CI on its
    # tip.
    def test_a_spec_tip_read_that_times_out_is_refused_changing_nothing(self):
        self.s.set_gh(hang=["run list"])
        before = self.state()
        out = self.squash("21", env=FAST_GH)
        self.timed_out(out, "run list --branch XX-17")
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.state(), before)

    def test_a_comment_that_times_out_is_maybe_made_and_nothing_is_closed(self):
        self.s.set_gh(hang=["issue comment"])
        out = self.squash("21", env=FAST_GH)
        self.timed_out(out, "issue comment 21")
        self.assertIn("may have been made: look at #21", out.stderr)
        self.assertNotIn(["issue", "close", "21", "--reason", "completed"], self.writes())
        self.assertEqual(self.origin_tip("XX-17"),
                         self.s.git("rev-parse", "XX-17", cwd=self.spec_wt))

    # Review of #138, 3 and 4: a comment that landed but timed out leaves the close
    # pending; the refusal names every pending write, quoted to run as pasted, and
    # reruns none of them itself.
    @unittest.skipIf(sys.platform == "win32", "pastes the commands into sh")
    def test_a_maybe_made_comment_names_the_pending_close_and_each_command_runs(self):
        self.s.set_gh(land_then_hang={"issue comment": 1})
        out = self.squash("21", env=FAST_GH)
        self.timed_out(out, "issue comment 21")
        tip = self.origin_tip("XX-17")
        comment = ["gh", "issue", "comment", "21", "--body",
                   f"Squashed into XX-17 as {tip}."]
        close = ["gh", "issue", "close", "21", "--reason", "completed"]
        cleanup = ["git", "push", "origin", "--delete", "XX-21"]
        for argv in (comment, close, cleanup):
            self.assertIn(f"`{shlex.join(argv)}", out.stderr)
        self.assertEqual([c[:2] for c in self.writes()], [["issue", "comment"]])
        self.s.clear_gh_calls()
        for argv in (comment, close):
            pasted = self.s.run(["sh", "-c", shlex.join(argv)])
            self.assertEqual(pasted.returncode, 0, pasted.stderr)
        self.assertEqual(self.writes(), [comment[1:], close[1:]])

    def test_a_failed_comment_names_the_close_too(self):
        self.s.set_gh(fail=["issue comment"])
        out = self.squash("21")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(f"`{shlex.join(['gh', 'issue', 'close', '21', '--reason', 'completed'])}`",
                      out.stderr)
        self.assertNotIn("may have been made", out.stderr)

    def test_a_close_that_times_out_is_maybe_made(self):
        self.s.set_gh(hang=["issue close"])
        out = self.squash("21", env=FAST_GH)
        self.timed_out(out, "issue close 21")
        self.assertIn("may have been made: look at #21", out.stderr)

    def test_a_bad_setting_exits_2_naming_it(self):
        for value in ("soon", "0.5", "nan", "inf", ""):
            with self.subTest(value=value):
                out = self.squash("21", env={workflow.GH_TIMEOUT_SETTING: value})
                self.assertEqual(out.returncode, 2, out.stderr)
                self.assertIn("STARTER_GH_TIMEOUT", out.stderr)
                self.assertNotIn("Traceback", out.stderr)
                self.assertEqual(self.writes(), [])

    def test_a_bad_setting_is_never_read_without_a_gh_call(self):
        out = self.squash("--ci-workflow", env={workflow.GH_TIMEOUT_SETTING: "soon"})
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.strip(), "check.yml")


PY_TESTS = """import pytest


class Refusals(unittest.TestCase):
    def test_same(self):
        assert 1 == 1


class Other(unittest.TestCase):
    def test_same(self):
        assert 2 == 2


@pytest.mark.parametrize("n", [1, 2])
def test_cases(n):
    assert n


def test_kept():
    assert True


def test_twice():
    assert "first"


def test_twice():
    assert "second"
"""
TS_TESTS = """describe("outer", () => {
  it("leaf", () => {
    expect(1).toBe(1);
  });
});
"""
PY, TS = "tests/test_a.py", "src/a.test.ts"
HEADING = "## Tests this ticket changes"


class ExistingTests(SquashTicket):
    """#191: a ticket that changed or removed a test that was on its merge base with
    the spec branch squashes only when its body lists that test under HEADING."""

    def setUp(self):
        super().setUp()
        self.on_spec({PY: PY_TESTS, TS: TS_TESTS})

    def ticket(self, files, listed=None):
        """XX-21 afresh, cut from XX-17's tip, with one pushed commit writing files
        ({path: text}; None removes it); #21's body lists `listed` (lines) under
        HEADING when given."""
        self.s.git("worktree", "remove", "--force", str(self.ticket_wt))
        self.s.run(["git", "branch", "--quiet", "-D", "XX-21"])
        self.s.worktree("XX-21", start="XX-17")
        for path, text in files.items():
            if text is None:
                (self.ticket_wt / path).unlink()
        self.tip = self.s.commit("ticket", {p: x for p, x in files.items() if x is not None},
                                 cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "--force", "origin", "XX-21", cwd=self.ticket_wt)
        body = "## What to build\n\nIt.\n"
        if listed is not None:
            body += f"\n{HEADING}\n\n" + "".join(f"{line}\n" for line in listed)
        self.s.set_gh(issues={"21": {"parent": 17, "body": body}}, runs=[])

    def py(self, old, new):
        return {PY: PY_TESTS.replace(old, new, 1)}

    def refuses(self, *lines):
        """Squash #21 and assert it is refused naming each line, changing nothing:
        no branch, worktree or origin ref moved, and no gh write made."""
        before = self.state()
        out = self.squash("21")
        self.refused(out, HEADING, *lines)
        self.assertEqual(self.state(), before)
        self.assertEqual(self.origin_tip("XX-17"), self.s.git("rev-parse", "XX-17"))
        return out

    def squashes(self):
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_a_changed_assertion_is_refused_naming_the_file_and_full_title(self):
        self.ticket(self.py("assert 2 == 2", "assert 2 == 3"))
        self.refuses(f"Changed:\n{PY}: Other::test_same\n")

    def test_a_changed_parametrize_case_is_refused(self):
        self.ticket(self.py("[1, 2]", "[1]"))
        self.refuses(f"{PY}: test_cases")

    def test_a_removed_test_is_refused(self):
        self.ticket(self.py("def test_kept():\n    assert True\n", ""))
        self.refuses(f"Removed:\n{PY}: test_kept\n")

    def test_a_removed_test_file_is_refused_for_each_of_its_tests(self):
        self.ticket({TS: None})
        self.refuses(f"Removed:\n{TS}: outer > leaf\n")

    def test_a_listed_change_squashes(self):
        self.ticket(self.py("assert 2 == 2", "assert 2 == 3"),
                    listed=[f"- {PY}: Other::test_same"])
        self.squashes()

    def test_the_refusals_lines_pasted_under_the_heading_let_it_squash(self):
        files = {**self.py("assert True", "assert False"),
                 TS: TS_TESTS.replace("toBe(1)", "toBe(2)")}
        self.ticket(files)
        out = self.refuses()
        lines = [line for line in out.stderr.split("\n") if line.startswith((PY, TS))]
        self.assertEqual(lines, [f"{TS}: outer > leaf", f"{PY}: test_kept"])
        self.ticket(files, listed=lines)
        self.squashes()

    def test_new_tests_squash_beside_existing_ones(self):
        # each case adds to the file as the squash before it left it on XX-17
        for name, path, old, new in (
                ("module", PY, "def test_kept", "def test_new():\n    pass\n\n\ndef test_kept"),
                ("class", PY, "class Other(unittest.TestCase):\n",
                 "class Other(unittest.TestCase):\n    def test_new(self):\n        pass\n\n"),
                ("describe", TS, "});\n});", "});\n  it(\"new\", () => {});\n});")):
            with self.subTest(name):
                text = (self.spec_wt / path).read_text()
                self.ticket({path: text.replace(old, new, 1)})
                self.squashes()
                self.s.git("pull", "--quiet", "--ff-only", "origin", "XX-17", cwd=self.spec_wt)
                self.s.worktree("XX-21", start="XX-17")

    def test_a_rename_is_a_removal_until_listed_as_moved(self):
        renamed = self.py("def test_kept", "def test_still_kept")
        self.ticket(renamed)
        self.refuses(f"Removed:\n{PY}: test_kept\n")
        self.ticket(renamed, listed=[f"{PY}: test_kept \u2192 {PY}: test_still_kept"])
        self.squashes()

    def test_a_repeated_title_names_the_occurrence_that_changed(self):
        self.ticket(self.py('assert "second"', 'assert "third"'))
        out = self.refuses(f"{PY}: test_twice (occurrence 2)")
        self.assertNotIn("(occurrence 1)", out.stderr)
        self.assertNotIn("Refusals::test_same", out.stderr)

    def test_a_listed_occurrence_covers_only_that_one(self):
        self.ticket(self.py('assert "first"', 'assert "1st"'),
                    listed=[f"{PY}: test_twice (occurrence 2)"])
        self.refuses(f"{PY}: test_twice (occurrence 1)")

    def test_a_test_moved_to_another_class_needs_listing(self):
        moved = PY_TESTS.replace("    def test_same(self):\n        assert 2 == 2\n", "    pass\n")
        moved = moved.replace("class Refusals(unittest.TestCase):\n",
                              "class Refusals(unittest.TestCase):\n"
                              "    def test_moved(self):\n        assert 2 == 2\n\n")
        self.ticket({PY: moved})
        self.refuses(f"Removed:\n{PY}: Other::test_same\n")

    def test_an_edited_it_inside_a_describe_is_refused(self):
        self.ticket({TS: TS_TESTS.replace("toBe(1)", "toBe(2)")})
        self.refuses(f"Changed:\n{TS}: outer > leaf\n")

    def test_a_test_moved_within_its_file_unchanged_squashes(self):
        kept = "def test_kept():\n    assert True\n\n\n"
        moved = kept + PY_TESTS.replace(kept, "")
        self.ticket({PY: moved.replace("    assert True\n", "    assert True   \n")})
        self.squashes()

    def test_review_reads_the_heading_from_the_newest_fix_list(self):
        review = self.s.worktree("XX-17-review", start="XX-17")
        (review / PY).write_text(PY_TESTS.replace("assert 2 == 2", "assert 2 == 3"))
        sha = self.s.commit("fix", cwd=review)
        self.s.git("push", "--quiet", "origin", "XX-17-review", cwd=review)
        self.s.set_gh(runs=[{"headBranch": "XX-17-review", "headSha": sha,
                             "status": "completed", "conclusion": "success"}])
        stale = {"id": 1, "body": f"## Fix list\n\n{HEADING}\n\n{PY}: test_kept\n",
                 "html_url": "u1"}
        later = {"id": 3, "body": "A comment with no list", "html_url": "u3"}
        self.s.set_gh(issues={"17": {"comments": [stale, later]}})
        before = self.state()
        out = self.squash("--review", "17")
        self.assertEqual(out.returncode, 1, out.stdout)
        for words in (f"{PY}: Other::test_same", "newest comment on #17", HEADING):
            self.assertIn(words, out.stderr)
        self.assertEqual(self.state(), before)
        read = ["api", "repos/{owner}/{repo}/issues/17/comments", "--paginate", "--slurp"]
        self.assertEqual(self.writes(), [read])  # the one api call is that read
        fixes = {"id": 2, "body": f"## Fix list\n\n{HEADING}\n\n- `{PY}: Other::test_same`\n",
                 "html_url": "u2"}
        self.s.set_gh(issues={"17": {"comments": [stale, fixes, later]}})
        out = self.squash("--review", "17")
        self.assertEqual(out.returncode, 0, out.stderr)

    def review_changing_a_test(self):
        """XX-17-review, pushed with green CI, changing Other::test_same."""
        review = self.s.worktree("XX-17-review", start="XX-17")
        (review / PY).write_text(PY_TESTS.replace("assert 2 == 2", "assert 2 == 3"))
        sha = self.s.commit("fix", cwd=review)
        self.s.git("push", "--quiet", "origin", "XX-17-review", cwd=review)
        self.s.set_gh(runs=[{"headBranch": "XX-17-review", "headSha": sha,
                             "status": "completed", "conclusion": "success"}])

    # #172 review, 1: only the fix list authorises a test change
    def test_review_reads_no_comment_but_the_fix_list(self):
        self.review_changing_a_test()
        fix_list = {"id": 1, "body": f"## Fix list: spec #17\n\n1. Fix it.\n",
                    "html_url": "u1"}
        listed = f"{HEADING}\n\n{PY}: Other::test_same\n"
        for body in (f"Hand-back\n\n{listed}", f"Fix list\n\n{listed}",
                     f"Not the ## Fix list\n\n{listed}", f"\n## Fix list\n\n{listed}"):
            with self.subTest(body):
                self.s.set_gh(issues={"17": {"comments": [
                    fix_list, {"id": 2, "body": body, "html_url": "u2"}]}})
                out = self.squash("--review", "17")
                self.assertEqual(out.returncode, 1, out.stdout)
                self.assertIn(f"{PY}: Other::test_same", out.stderr)
                self.assertIn("## Fix list", out.stderr)
        self.s.set_gh(issues={"17": {"comments": [
            {"id": 1, "body": f"## Fix list: spec #17\n\n{listed}", "html_url": "u1"},
            {"id": 2, "body": "Hand-back: nothing listed", "html_url": "u2"}]}})
        out = self.squash("--review", "17")
        self.assertEqual(out.returncode, 0, out.stderr)

    # #172 review, 20: every refusal line, pasted verbatim, clears its refusal
    def test_an_empty_title_and_a_title_with_a_line_break_paste_back_verbatim(self):
        odd = ('it("", () => { a(); });\n'
               'it(`two\nlines`, () => { a(); });\n')
        self.on_spec({"src/odd.test.ts": odd})
        files = {"src/odd.test.ts": odd.replace("a();", "b();")}
        self.ticket(files)
        out = self.refuses()
        lines = [line for line in out.stderr.split("\n") if line.startswith("src/odd")]
        self.assertEqual(lines, ["src/odd.test.ts: ", "src/odd.test.ts: two\\nlines"])
        self.ticket(files, listed=lines)
        self.squashes()

    def test_a_move_line_reads_an_old_title_ending_in_an_arrow_and_an_empty_new_one(self):
        old = 'it("ends in ->", () => {});\nit("x", () => {});\n'
        self.on_spec({"src/odd.test.ts": old})
        self.ticket({"src/odd.test.ts": 'it("renamed", () => {});\nit("", () => {});\n'},
                    listed=["src/odd.test.ts: ends in -> \u2192 src/odd.test.ts: renamed",
                            "src/odd.test.ts: x -> src/odd.test.ts: "])
        self.squashes()

    def on_spec(self, files):
        """Commit files ({path: text}) on XX-17 and push it."""
        self.s.commit("more tests", files, cwd=self.spec_wt)
        self.s.git("push", "--quiet", "origin", "XX-17", cwd=self.spec_wt)

    # a describe-shaped call (Playwright's test.describe) is a group, never a leaf
    def test_a_test_added_inside_a_playwright_describe_squashes(self):
        group = 'test.describe("grp", () => {\n  test("one", () => {});\n});\n'
        self.on_spec({"e2e/p.spec.ts": group})
        self.ticket({"e2e/p.spec.ts": group.replace(
            "});\n});", "});\n  test(\"two\", () => {});\n});")})
        self.squashes()

    # each refusal line, pasted verbatim, clears it, whatever its title holds
    def test_titles_with_arrows_backticks_and_end_spaces_paste_back_verbatim(self):
        odd = ('it("maps a -> b", () => { a(); });\n'
               'it("maps c \u2192 d", () => { a(); });\n'
               'it("`quoted`", () => { a(); });\n'
               'it("ends in a space ", () => { a(); });\n')
        self.on_spec({"src/odd.test.ts": odd})
        files = {"src/odd.test.ts": odd.replace("a();", "b();")}
        self.ticket(files)
        out = self.refuses()
        lines = [line for line in out.stderr.split("\n") if line.startswith("src/odd")]
        self.assertEqual(lines, ["src/odd.test.ts: maps a -> b",
                                 "src/odd.test.ts: maps c \u2192 d",
                                 "src/odd.test.ts: `quoted`",
                                 "src/odd.test.ts: ends in a space "])
        self.ticket(files, listed=lines)
        self.squashes()

    def test_titles_shaped_like_a_move_paste_back_verbatim(self):
        odd = ('it("draft -> published: notifies", () => { a(); });\n'
               'it("x \u2192 y: z", () => { a(); });\n')
        self.on_spec({"src/odd.test.ts": odd})
        files = {"src/odd.test.ts": odd.replace("a();", "b();")}
        self.ticket(files)
        out = self.refuses()
        lines = [line for line in out.stderr.split("\n") if line.startswith("src/odd")]
        self.assertEqual(lines, ["src/odd.test.ts: draft -> published: notifies",
                                 "src/odd.test.ts: x \u2192 y: z"])
        self.ticket(files, listed=lines)
        self.squashes()

    def test_a_move_line_still_names_the_old_test_when_the_title_has_an_arrow(self):
        old = 'it("maps a -> b", () => {});\n'
        self.on_spec({"src/odd.test.ts": old})
        self.ticket({"src/odd.test.ts": 'it("maps a to b", () => {});\n'},
                    listed=["src/odd.test.ts: maps a -> b \u2192 src/odd.test.ts: maps a to b"])
        self.squashes()

    def test_a_move_out_to_any_path_clears_the_old_test(self):
        for line in (f"{TS}: outer > leaf \u2192 src/helpers.ts: leaf",
                     f"{TS}: outer > leaf -> e2e/flow.e2e.ts: leaf"):
            with self.subTest(line):
                self.ticket({TS: None}, listed=[line])
                self.squashes()
                self.s.git("pull", "--quiet", "--ff-only", "origin", "XX-17",
                           cwd=self.spec_wt)
                self.s.git("revert", "--quiet", "--no-edit", "HEAD", cwd=self.spec_wt)
                self.s.git("push", "--quiet", "origin", "XX-17", cwd=self.spec_wt)
                self.s.worktree("XX-21", start="XX-17")
        self.ticket(self.py("def test_kept():\n    assert True\n", ""),
                    listed=[f"{PY}: test_kept \u2192 tests/checks.py: kept"])
        self.squashes()

    # the review path reads the heading as the ticket path does
    def test_review_accepts_a_heading_with_crlf_and_trailing_spaces(self):
        review = self.s.worktree("XX-17-review", start="XX-17")
        (review / PY).write_text(PY_TESTS.replace("assert 2 == 2", "assert 2 == 3"))
        sha = self.s.commit("fix", cwd=review)
        self.s.git("push", "--quiet", "origin", "XX-17-review", cwd=review)
        self.s.set_gh(runs=[{"headBranch": "XX-17-review", "headSha": sha,
                             "status": "completed", "conclusion": "success"}])
        body = f"## Fix list\r\n\r\n{HEADING}  \r\n\r\n{PY}: Other::test_same\r\n"
        self.s.set_gh(issues={"17": {"comments": [{"id": 2, "body": body,
                                                   "html_url": "u2"}]}})
        out = self.squash("--review", "17")
        self.assertEqual(out.returncode, 0, out.stderr)

    # a pure addition never refuses, even with a title the file already has
    def test_a_new_test_with_an_existing_title_above_it_squashes(self):
        self.ticket(self.py("def test_kept():", "def test_kept():\n    assert \"new\"\n\n\n"
                                                "def test_kept():"))
        self.squashes()

    def test_an_edit_among_same_titled_tests_after_an_addition_names_its_occurrence(self):
        text = PY_TESTS.replace('assert "second"', 'assert "third"')
        text = text.replace("def test_twice():", 'def test_twice():\n    assert "new"\n\n\n'
                                                 "def test_twice():", 1)
        self.ticket({PY: text})
        out = self.refuses(f"Changed:\n{PY}: test_twice (occurrence 2)\n")
        self.assertNotIn("(occurrence 1)", out.stderr)

    def test_a_ticket_with_no_test_change_reads_no_listing(self):
        self.ticket({"feature.txt": "x\n"})
        self.s.clear_gh_calls()
        self.squashes()
        self.assertFalse(any(c[0] == "api" and c[1].endswith("/comments")
                             for c in self.s.gh_calls()))


# scripts/setup "installs" deps.txt as the ignored .installed; scripts/check fails
# unless what is installed matches deps.txt, as tsc fails on a stale node_modules.
SETUP = ("#!/bin/sh\ncd \"$(dirname \"$0\")/..\" || exit 1\n"
         "! grep -q broken deps.txt || exit 1\n"
         "cp deps.txt .installed && "
         "echo \"setup ran in $(python3 -c 'import os; print(os.getcwd())')\"\n")
DEPS_CHECK = "#!/bin/sh\necho checking\ncmp -s deps.txt .installed\n"
IGNORE = "__pycache__/\n.claude/worktrees/\n.installed\ndist/\nout/\nkeep/\n"


class Setup(unittest.TestCase):
    """#2: the spec worktree is set up before its check, so a ticket that changes
    dependencies is not checked against the old ones."""

    def setUp(self):
        s = self.s = GitSandbox()
        self.addCleanup(s.close)
        s.install(*SQUASH_TICKET, extra={"scripts/check": DEPS_CHECK, "scripts/setup": SETUP})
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
        return self.s.run([self.s.repo / "scripts" / "squash-ticket", "21"],
                          env={"TMPDIR": str(self.s.root)})

    def test_a_ticket_that_adds_a_dependency_squashes(self):
        out = self.squash()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn(f"setup ran in {self.spec_wt}", out.stdout)
        self.assertLess(out.stdout.index("setup ran"), out.stdout.index("checking"))
        self.assertEqual((self.spec_wt / ".installed").read_text(), "a 1\nb 2\n")
        self.assertEqual(self.s.git("show", "origin/XX-17:deps.txt"), "a 1\nb 2")

    def test_a_reader_that_leaves_while_setup_runs_does_not_stop_it(self):
        """#119 re-review, 2: `| head -n N` whose last line is setup's first. setup
        prints a line, waits for the file go, prints again: its output passes through
        squash-ticket, so the second line is dropped, not a SIGPIPE that kills setup."""
        go = self.s.root / "go"
        setup = self.spec_wt / "scripts" / "setup"
        setup.write_text(SETUP.replace(
            "#!/bin/sh\n", f"#!/bin/sh\necho setup line 1\n"
                           f"while [ ! -e '{go}' ]; do sleep 0.05; done\n"
                           f"echo setup line 2\n", 1))
        self.s.commit("chatty setup", cwd=self.spec_wt)
        self.s.git("push", "--quiet", "origin", "XX-17", cwd=self.spec_wt)
        self.s.git("merge", "--quiet", "XX-17", cwd=self.ticket_wt)
        self.tip = self.s.git("rev-parse", "HEAD", cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        self.s.set_gh(runs=[{"headBranch": "XX-21", "headSha": self.tip,
                             "status": "completed", "conclusion": "success"}])
        proc = subprocess.Popen(command([self.s.repo / "scripts" / "squash-ticket", "21"]),
                                cwd=self.s.repo, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,
                                env={**self.s.env, "TMPDIR": str(self.s.root)})
        try:
            for line in proc.stdout:
                if line.startswith(b"setup line 1"):
                    break
            proc.stdout.close()  # the reader leaves mid-setup
            go.touch()
            err = proc.stderr.read().decode()
            self.assertEqual(proc.wait(timeout=60), 0, err)
        finally:
            go.touch()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            proc.stderr.close()
        self.assertNotIn("Traceback", err)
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

    def test_a_refusal_over_ignored_output_names_regenerable_and_its_format(self):
        """#105: the orchestrator lists build output once, in the project, not per
        worktree."""
        self.ignore("keep/\n")
        self.fill("keep")
        (self.ticket_wt / "stray.txt").write_text("x")
        out = self.squash("21")
        self.refused(out, "uncommitted changes", "keep/", ".claude/regenerable",
                     "one name per line", "gitignored", "commit that on the spec branch "
                     "or main and merge it into this branch")

    def test_the_hinted_fix_lets_this_worktree_squash(self):
        """The hint's claim: listed on the spec branch and merged in, it passes."""
        self.ignore("keep/\n")
        self.fill("keep")
        self.refused(self.squash("21"), ".claude/regenerable")
        self.s.commit("list keep", {".claude/regenerable": "keep\n"}, cwd=self.spec_wt)
        self.s.git("push", "--quiet", "origin", "XX-17", cwd=self.spec_wt)
        self.s.git("merge", "--quiet", "--no-edit", "XX-17", cwd=self.ticket_wt)
        self.tip = self.s.git("rev-parse", "HEAD", cwd=self.ticket_wt)
        self.s.git("push", "--quiet", "origin", "XX-21", cwd=self.ticket_wt)
        self.ci("success")
        out = self.squash("21")
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_a_refusal_over_only_untracked_or_modified_files_does_not(self):
        (self.ticket_wt / "feature.txt").write_text("changed\n")
        (self.ticket_wt / "stray.txt").write_text("x")
        out = self.squash("21")
        self.refused(out, "uncommitted changes", "feature.txt", "stray.txt")
        self.assertNotIn("regenerable", out.stderr)

    def squashes_with_folders(self, *folders, wt=None, args=("21",)):
        wt = wt or self.ticket_wt
        for folder in folders:
            (wt / folder).mkdir(parents=True)
        out = self.squash(*args)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertFalse(wt.exists())

    def test_an_empty_ignored_folder_is_no_change(self):
        """#74: a stray .claude/worktrees/ left empty loses nothing when the worktree
        goes."""
        self.squashes_with_folders(".claude/worktrees")

    def test_nested_empty_folders_are_empty_too(self):
        self.squashes_with_folders(".claude/worktrees/x/y")

    @unittest.skipIf(os.name == "nt", "Windows can't remove a worktree nested past its path limit")
    def test_empty_folders_deeper_than_pythons_recursion_limit_are_empty_too(self):
        folder = str(self.ticket_wt / ".claude/worktrees")
        os.mkdir(folder)
        for _ in range(sys.getrecursionlimit() + 200):  # one at a time: makedirs recurses
            folder = os.path.join(folder, "d")
            os.mkdir(folder)
        self.squashes_with_folders()

    def test_a_file_anywhere_under_the_ignored_folder_still_refuses(self):
        (self.ticket_wt / ".claude/worktrees/x").mkdir(parents=True)
        (self.ticket_wt / ".claude/worktrees/x/f").write_text("work")
        self.refused(self.squash("21"), "uncommitted changes", ".claude/worktrees/")

    @unittest.skipUnless(sys.platform != "win32",
                         "creating a symlink on Windows may need privileges")
    def test_a_symlink_under_the_ignored_folder_is_content(self):
        """A link to a folder is not followed into, and a dangling one is not skipped:
        either may point at real work."""
        (self.ticket_wt / ".claude/worktrees/x").mkdir(parents=True)
        link = self.ticket_wt / ".claude/worktrees/x/link"
        for target in (self.s.root, self.s.root / "nowhere"):
            with self.subTest(target.name):
                link.symlink_to(target, target_is_directory=True)
                self.refused(self.squash("21"), "uncommitted changes",
                             ".claude/worktrees/")
                link.unlink()

    def test_an_empty_ignored_file_is_still_a_change(self):
        self.ignore(".claude/worktrees/\nkeep.txt\n")
        (self.ticket_wt / "keep.txt").write_text("")
        self.refused(self.squash("21"), "uncommitted changes", "keep.txt")

    def test_review_reaches_the_same_check(self):
        review, _ = self.review_worktree()
        self.squashes_with_folders(".claude/worktrees", wt=review, args=("--review", "17"))


if __name__ == "__main__":
    unittest.main()
