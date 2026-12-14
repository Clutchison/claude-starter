"""scripts/check, copied into a scratch project: it runs every step, and skips only
the steps .claude/starter.json names in skip_checks, and the CI-only steps in
scripts/check.d/ci/ unless CI is set. With .githooks/pre-commit in a git sandbox: the
green stamp a pass writes, and the hook's skip of the exact tree that passed."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import GitSandbox, command  # noqa: E402  (start a script on any OS)

CHECK = Path(__file__).resolve().parents[1] / "check"
HOOK = Path(__file__).resolve().parents[2] / ".githooks/pre-commit"
SKIP = "pre-commit: scripts/check passed on this exact tree; skipping"


def add_step(root, name, body):
    """Write the executable step scripts/check.d/<name> under root, running body."""
    p = Path(root) / "scripts/check.d" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"#!/bin/sh\n{body}\n")
    p.chmod(0o755)


class Project(unittest.TestCase):
    """A scratch project holding scripts/check and a passing step 10-pass."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "scripts/check.d").mkdir(parents=True)
        shutil.copy(CHECK, self.root / "scripts/check")
        self.step("10-pass", "exit 0")

    def step(self, name, body):
        add_step(self.root, name, body)

    def manifest(self, **cfg):
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude/starter.json").write_text(json.dumps(cfg))

    def check(self, ci=""):
        env = {**os.environ, "CI": ci}  # CI is set when this suite itself runs in CI
        return subprocess.run(command([self.root / "scripts/check"]), capture_output=True,
                              text=True, env=env)


class Check(Project):
    def setUp(self):
        super().setUp()
        self.step("20-fail", "exit 1")

    def test_without_a_manifest_every_step_runs(self):
        out = self.check()
        self.assertEqual(out.returncode, 1)
        self.assertIn("check FAILED: 20-fail", out.stderr)

    def test_a_step_named_in_skip_checks_is_skipped_and_says_so(self):
        self.manifest(skip_checks=["20-fail"])
        out = self.check()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("20-fail: skipped", out.stdout)
        self.assertIn("==> 10-pass", out.stdout)

    def test_skip_checks_matches_whole_names_only(self):
        self.manifest(skip_checks=["20"])
        self.assertEqual(self.check().returncode, 1)


class CiOnly(Project):
    """#7: steps in scripts/check.d/ci/ run only when CI is set, and say so when skipped."""

    def setUp(self):
        super().setUp()
        self.step("ci/90-heavy", "echo heavy ran; exit 1")
        self.step("ci/91-e2e", "exit 0")

    def test_without_ci_the_ci_steps_are_skipped_and_named(self):
        out = self.check()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotIn("heavy ran", out.stdout)
        self.assertIn("ci/90-heavy: skipped (CI-only; CI is not set)", out.stdout)
        self.assertIn("ci/91-e2e: skipped (CI-only; CI is not set)", out.stdout)
        self.assertIn("==> 10-pass", out.stdout)

    def test_with_ci_set_they_run_after_the_other_steps_and_can_fail(self):
        out = self.check(ci="true")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("heavy ran", out.stdout)
        self.assertLess(out.stdout.index("==> 10-pass"), out.stdout.index("==> ci/90-heavy"))
        self.assertIn("==> ci/91-e2e", out.stdout)
        self.assertIn("check FAILED: ci/90-heavy", out.stderr)

    @unittest.skipIf(os.name == "nt", "Windows has no mode bit: Git Bash takes any file "
                     "with a #! line as executable")
    def test_a_ci_step_without_its_mode_bit_fails_the_ci_run(self):
        (self.root / "scripts/check.d/ci/90-heavy").chmod(0o644)
        out = self.check(ci="1")
        self.assertEqual(out.returncode, 1)
        self.assertIn("ci/90-heavy: not an executable file", out.stderr)

    def test_skip_checks_names_a_ci_step_by_its_path(self):
        self.manifest(skip_checks=["ci/90-heavy"])
        out = self.check(ci="1")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("ci/90-heavy: skipped (skip_checks", out.stdout)


class GreenStamp(unittest.TestCase):
    """#120: a pass stamps the tracked tree it checked, per worktree; the pre-commit hook
    skips scripts/check when the tree being committed equals it, and runs it otherwise."""

    def setUp(self):
        self.sb = GitSandbox()
        self.addCleanup(self.sb.close)
        self.runs = self.sb.root / "check-runs"  # outside the repo: no tree change
        self.sb.env["CHECK_RUNS"] = str(self.runs)
        self.sb.install("scripts/check", ".githooks/pre-commit", extra={
            "scripts/check.d/10-record": '#!/bin/sh\necho run >> "$CHECK_RUNS"\n'
                                         '[ ! -e "$(dirname "$0")/../../FAIL" ]\n'})
        self.started, self.go = self.sb.root / "started", self.sb.root / "go"
        add_step(self.sb.repo, "05-wait", 'if [ -n "${WAIT:-}" ]; then touch "$STARTED"\n'
                 'while [ ! -e "$WAIT" ]; do sleep 0.1; done; fi')
        self.sb.git("config", "core.hooksPath", ".githooks")
        self.sb.commit("base", {"a.txt": "a\n", "b.txt": "b\n"})

    def check(self, cwd=None, env=None):
        return self.sb.run([(cwd or self.sb.repo) / "scripts/check"], cwd=cwd, env=env)

    def passes(self, cwd=None, env=None):
        out = self.check(cwd, env)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def commit_with_hook(self, *args, cwd=None):
        """git commit args, running the hook; the result, with how many times the check
        ran as `ran`."""
        before = self.count()
        out = self.sb.run(["git", "commit", "--quiet", "-m", "c", *args], cwd=cwd)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        out.ran = self.count() - before
        return out

    def count(self):
        return len(self.runs.read_text().splitlines()) if self.runs.exists() else 0

    def stamp(self, cwd=None):
        return Path(cwd or self.sb.repo,
                    self.sb.git("rev-parse", "--git-path", "starter-check-green", cwd=cwd))

    def write(self, name, text, cwd=None):
        (Path(cwd or self.sb.repo) / name).write_text(text)

    def check_in_background(self):
        """Start scripts/check, held in step 05-wait until self.go exists; return the
        process once that step has started."""
        env = {**self.sb.env, "WAIT": str(self.go), "STARTED": str(self.started)}
        proc = subprocess.Popen(command([self.sb.repo / "scripts/check"]), cwd=self.sb.repo,
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True)
        self.addCleanup(proc.wait)
        self.addCleanup(self.go.touch)
        deadline = time.monotonic() + 30
        while not self.started.exists():
            self.assertLess(time.monotonic(), deadline, "the check never reached 05-wait")
            time.sleep(0.05)
        return proc

    def finish(self, proc):
        self.go.touch()
        out, _ = proc.communicate(timeout=60)
        return proc.returncode, out

    def assertSkipped(self, out):
        self.assertIn(SKIP, out.stdout + out.stderr)
        self.assertEqual(out.ran, 0)

    def assertChecked(self, out):
        self.assertNotIn(SKIP, out.stdout + out.stderr)
        self.assertEqual(out.ran, 1)

    def test_an_unchanged_fully_staged_tree_is_checked_once(self):
        self.write("a.txt", "a2\n")
        self.sb.git("add", "-A")
        self.passes()
        self.assertSkipped(self.commit_with_hook())

    def test_an_edit_after_the_pass_runs_the_check(self):
        self.write("a.txt", "a2\n")
        self.sb.git("add", "-A")
        self.passes()
        self.write("a.txt", "a3\n")
        self.sb.git("add", "-A")
        self.assertChecked(self.commit_with_hook())

    def test_a_new_file_after_the_pass_runs_the_check(self):
        self.write("a.txt", "a2\n")
        self.passes()
        self.write("new.txt", "new\n")
        self.sb.git("add", "-A")
        self.assertChecked(self.commit_with_hook())

    def test_an_untracked_file_at_the_pass_means_the_next_commit_runs_the_check(self):
        # Steps read the disk, so the pass may depend on it: no stamp is written.
        for how in (("-a",), ()):
            with self.subTest(how):
                self.write("a.txt", f"a{how}\n")
                self.write("helper.py", "x = 1\n")
                self.passes()
                self.assertFalse(self.stamp().exists())
                if not how:
                    self.sb.git("add", "-A")
                self.assertChecked(self.commit_with_hook(*how))

    def test_a_partly_staged_commit_runs_the_check(self):
        self.write("a.txt", "a2\n")
        self.write("b.txt", "b2\n")
        self.passes()
        self.sb.git("add", "a.txt")
        self.assertChecked(self.commit_with_hook())

    def test_commit_only_a_file_runs_the_check_when_the_rest_differs(self):
        # The real index ends up equal to the stamp; the commit holds less.
        self.write("b.txt", "b2\n")
        self.sb.git("add", "b.txt")
        self.write("a.txt", "a2\n")
        self.passes()
        self.assertChecked(self.commit_with_hook("--only", "a.txt"))

    def test_commit_all_of_the_tree_that_passed_skips(self):
        self.write("a.txt", "a2\n")
        self.write("b.txt", "b2\n")
        self.passes()
        self.assertSkipped(self.commit_with_hook("-a"))

    def test_an_ignored_file_does_not_block_the_stamp(self):
        self.write(".gitignore", "__pycache__/\n.claude/worktrees/\n*.log\n")
        self.sb.git("add", "-A")
        self.write("build.log", "noise\n")
        self.passes()
        self.assertSkipped(self.commit_with_hook())

    def test_a_deleted_file_counts(self):
        (self.sb.repo / "b.txt").unlink()
        self.passes()
        self.assertSkipped(self.commit_with_hook("-a"))

    def test_a_failed_check_leaves_no_stamp_and_removes_an_earlier_one(self):
        self.passes()
        self.assertTrue(self.stamp().is_file())
        self.write("FAIL", "")
        self.assertEqual(self.check().returncode, 1)
        self.assertFalse(self.stamp().exists())
        (self.sb.repo / "FAIL").unlink()
        self.assertChecked(self.commit_with_hook("--allow-empty"))

    def test_the_stamp_is_per_worktree(self):
        other = self.sb.worktree("other", start="main")
        self.passes()
        self.assertNotEqual(self.stamp(), self.stamp(other))
        self.assertChecked(self.commit_with_hook("--allow-empty", cwd=other))
        self.assertSkipped(self.commit_with_hook("--allow-empty"))

    def test_the_real_index_is_unchanged_by_the_stamp(self):
        self.write("a.txt", "a2\n")
        self.write("b.txt", "b2\n")
        self.sb.git("add", "a.txt")
        before = (self.sb.git("diff", "--cached"), self.sb.git("status", "--porcelain", "-z"))
        self.passes()
        self.assertTrue(self.stamp().is_file())
        self.assertEqual(before, (self.sb.git("diff", "--cached"),
                                  self.sb.git("status", "--porcelain", "-z")))

    def test_an_assume_unchanged_or_skip_worktree_entry_writes_no_stamp(self):
        # git add -u would not see an edit to such a file, so the stamp could lie.
        for flag in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(flag):
                self.sb.git("update-index", flag, "a.txt")
                self.write("a.txt", "edited\n")
                self.passes()
                self.assertFalse(self.stamp().exists())
                self.sb.git("update-index", flag.replace("--", "--no-"), "a.txt")
                self.sb.git("checkout", "--", "a.txt")

    def test_a_submodule_writes_no_stamp(self):
        # An edit inside a submodule leaves the superproject's tree id unchanged.
        src = self.sb.root / "subsrc"
        self.sb.git("init", "--quiet", "--initial-branch=main", str(src))
        self.sb.commit("sub", {"s.txt": "s\n"}, cwd=src)
        self.sb.git("-c", "protocol.file.allow=always", "submodule", "add", "--quiet",
                    str(src), "sub")
        self.sb.commit("add sub")
        self.passes()
        self.assertFalse(self.stamp().exists())
        self.write("sub/s.txt", "edited\n")
        self.assertChecked(self.commit_with_hook("-a", "--allow-empty"))

    def test_a_tree_that_changed_while_the_steps_ran_is_not_stamped(self):
        add_step(self.sb.repo, "20-write", "echo x >> a.txt")
        self.sb.git("add", "-A")
        self.passes()
        self.assertFalse(self.stamp().exists())

    def test_a_pass_that_a_later_run_overtook_writes_no_stamp(self):
        # Run A waits mid-way; run B starts on the same tree and fails; A then passes.
        a = self.check_in_background()
        self.write("FAIL", "")
        self.assertEqual(self.check().returncode, 1)
        (self.sb.repo / "FAIL").unlink()
        rc, out = self.finish(a)
        self.assertEqual(rc, 0, out)
        self.assertFalse(self.stamp().exists())

    def test_a_failed_run_removes_a_stamp_written_while_it_ran(self):
        # An earlier run can pass its token test, then stamp after this run started.
        self.write("FAIL", "")
        b = self.check_in_background()
        self.stamp().write_text(self.sb.git("write-tree") + "\n")
        rc, out = self.finish(b)
        self.assertEqual(rc, 1, out)
        self.assertFalse(self.stamp().exists())

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0,
                     "needs a mode bit that stops this user writing")
    def test_an_unwritable_git_dir_writes_no_stamp_and_keeps_the_result(self):
        for name in ("starter-check-green", "starter-check-run"):
            (self.sb.repo / ".git" / name).unlink(missing_ok=True)
        self.read_only_git_dir()
        out = self.check()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("check passed", out.stdout)
        self.assertFalse(self.stamp().exists())

    @unittest.skipIf(os.name == "nt" or os.geteuid() == 0,
                     "needs a mode bit that stops this user writing")
    def test_a_failed_run_voids_a_stamp_it_cannot_remove(self):
        self.passes()
        tree = self.stamp().read_text().strip()
        self.read_only_git_dir()
        self.write("FAIL", "")
        self.assertEqual(self.check().returncode, 1)
        self.assertNotEqual(self.stamp().read_text().strip(), tree)

    def read_only_git_dir(self):
        git_dir = self.sb.repo / ".git"
        git_dir.chmod(0o555)
        self.addCleanup(git_dir.chmod, 0o755)

    def test_a_pass_with_ci_set_writes_the_stamp_too(self):
        self.passes(env={"CI": "1"})
        self.assertTrue(self.stamp().is_file())


if __name__ == "__main__":
    unittest.main()
