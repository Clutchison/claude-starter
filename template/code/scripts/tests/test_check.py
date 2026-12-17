"""scripts/check, copied into a scratch project: it runs every step, and skips only
the steps .claude/starter.json names in skip_checks, and the CI-only steps in
scripts/check.d/ci/ unless CI is set. With .githooks/pre-commit in a git sandbox: the
green stamp a pass writes, and the hook's skip of the exact tree that passed; and the
docs-only run, which keeps only the steps that declare `# reads: docs` when CI is unset
and every changed path is a doc, and writes no stamp."""
import json
import os
import re
import shutil
import signal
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
from gitsandbox import GitSandbox, command, leading_comments, stub_step  # noqa: E402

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


DURATION = re.compile(r"^<-- (\S+): (\d+)s$", re.M)


class Durations(Project):
    """#200: after each step that ran, a line `<-- NN-name: <n>s` (whole seconds) follows
    its output, and its FAILED line on a failure; a skipped step prints none, and the
    `==>` and skip lines are as before."""

    def setUp(self):
        super().setUp()
        self.step("20-slow", "echo slow out; sleep 1")
        self.step("30-fail", "echo fail out; exit 1")
        self.step("40-skipped", "exit 0")
        self.step("ci/90-heavy", "exit 0")
        self.manifest(skip_checks=["40-skipped"])

    def merged(self):
        """scripts/check's stdout and stderr as one stream, in the order written."""
        return subprocess.run(command([self.root / "scripts/check"]), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True,
                              env={**os.environ, "CI": ""}).stdout

    def test_each_step_that_ran_prints_its_duration_after_its_output(self):
        out = self.merged()
        self.assertEqual([name for name, _ in DURATION.findall(out)],
                         ["10-pass", "20-slow", "30-fail"])
        self.assertIn("==> 20-slow\nslow out\n<-- 20-slow: ", out)
        self.assertIn("==> 30-fail\nfail out\n--> 30-fail FAILED\n<-- 30-fail: ", out)
        seconds = dict(DURATION.findall(out))
        self.assertIn(seconds["20-slow"], ("1", "2"))
        self.assertIn(seconds["10-pass"], ("0", "1"))

    def test_a_skipped_step_prints_no_duration(self):
        out = self.merged()
        names = [name for name, _ in DURATION.findall(out)]
        self.assertNotIn("40-skipped", names)
        self.assertNotIn("ci/90-heavy", names)

    def test_the_step_and_skip_lines_are_as_before(self):
        out = self.merged()
        self.assertEqual([line for line in out.splitlines() if line.startswith("==>")],
                         ["==> 10-pass",
                          "==> 20-slow",
                          "==> 30-fail",
                          "==> 40-skipped: skipped (skip_checks in .claude/starter.json)",
                          "==> ci/90-heavy: skipped (CI-only; CI is not set)"])


class DurationLine(Project):
    """Review of #199, items 23 and 24: the duration line is on stdout, and follows
    a step's last line on that line when its output lacks a final newline."""

    def test_the_duration_line_is_on_stdout_alone(self):
        self.step("20-out", "echo to stdout")
        self.step("30-err", "echo to stderr >&2; exit 1")
        out = self.check()
        self.assertEqual([name for name, _ in DURATION.findall(out.stdout)],
                         ["10-pass", "20-out", "30-err"])
        self.assertEqual(DURATION.findall(out.stderr), [])
        self.assertNotIn("<-- ", out.stderr)

    def test_output_without_a_final_newline_gets_the_duration_on_its_last_line(self):
        self.step("20-bare", "printf 'no newline'")
        out = self.check()
        self.assertRegex(out.stdout, r"(?m)^no newline<-- 20-bare: \d+s$")


class HookRepo(unittest.TestCase):
    """A GitSandbox holding scripts/check, the pre-commit hook (core.hooksPath), the
    hooks' workflow.py (the docs-only run asks its is_doc()), a step 10-record counting
    its runs outside the repo, a step 05-wait that can hold a run, and a commit of a.txt
    and b.txt; no tests of its own."""

    def setUp(self):
        self.sb = GitSandbox()
        self.addCleanup(self.sb.close)
        self.runs = self.sb.root / "check-runs"  # outside the repo: no tree change
        self.sb.env["CHECK_RUNS"] = str(self.runs)
        self.sb.install("scripts/check", ".githooks/pre-commit", ".claude/hooks/workflow.py",
                        extra={
                            "scripts/check.d/10-record":
                                '#!/bin/sh\necho run >> "$CHECK_RUNS"\n'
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

    def count(self, path=None):
        """How many times 10-record ran, or the step counting into path."""
        path = path or self.runs
        return len(path.read_text().splitlines()) if path.exists() else 0

    def stamp(self, cwd=None):
        return Path(cwd or self.sb.repo,
                    self.sb.git("rev-parse", "--git-path", "starter-check-green", cwd=cwd))

    def write(self, name, text, cwd=None):
        (Path(cwd or self.sb.repo) / name).write_text(text)

    def check_in_background(self, env=None):
        """Start scripts/check, held in step 05-wait until self.go exists; return the
        process once that step has started. env: more variables for that run."""
        env = {**self.sb.env, **(env or {}), "WAIT": str(self.go),
               "STARTED": str(self.started)}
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


class GreenStamp(HookRepo):
    """#120: a pass stamps the tracked tree it checked, per worktree; the pre-commit hook
    skips scripts/check when the tree being committed equals it, and runs it otherwise."""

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

    def outside_step(self):
        """A step declaring it reads ~/notes.md (HOME is the sandbox's root), and
        that file, both in place; the step's file is staged."""
        add_step(self.sb.repo, "20-outside", "# reads: outside ~/notes.md\nexit 0")
        (self.sb.root / "notes.md").write_text("one\n")
        self.sb.git("add", "-A")

    def test_an_unchanged_declared_outside_file_still_skips(self):
        self.outside_step()
        self.passes()
        self.assertSkipped(self.commit_with_hook())

    def test_an_edit_to_a_declared_outside_file_runs_the_check(self):
        # #182: 27-read-cap reads ~/.claude/CLAUDE.md, which no tree id holds
        self.outside_step()
        self.passes()
        (self.sb.root / "notes.md").write_text("two\n")
        self.assertChecked(self.commit_with_hook())

    def test_a_declared_outside_file_made_after_the_pass_runs_the_check(self):
        self.outside_step()
        (self.sb.root / "notes.md").unlink()
        self.passes()
        (self.sb.root / "notes.md").write_text("new\n")
        self.assertChecked(self.commit_with_hook())

    def test_outside_key_prints_each_declared_file_with_its_blob_id(self):
        self.outside_step()
        add_step(self.sb.repo, "30-twice", "# reads: outside ~/notes.md\n"
                 "# reads: outside ~/gone.md\nexit 0")
        out = self.sb.run([self.sb.repo / "scripts/check", "--outside-key"])
        self.assertEqual(out.returncode, 0, out.stderr)
        home = self.sb.root
        # git's blob id of "one\n", from `printf 'one\n' | git hash-object --stdin`
        self.assertEqual(out.stdout, f"missing {home}/gone.md\n"
                         f"5626abf0f72e58d7a153368ba57db4c673c0e171 {home}/notes.md\n")

    def test_outside_key_reads_tilde_only_under_an_absolute_home(self):
        # 27-read-cap resolves `~` the same way, so the key hashes the file it reads
        self.outside_step()
        (self.sb.repo / "rel").mkdir()
        (self.sb.repo / "rel/notes.md").write_text("one\n")  # HOME=rel would find this
        env = {k: v for k, v in self.sb.env.items() if k != "HOME"}
        for home in (None, "", "rel"):
            with self.subTest(home=home):
                out = subprocess.run(command([self.sb.repo / "scripts/check", "--outside-key"]),
                                     cwd=self.sb.repo, capture_output=True, text=True,
                                     env=env if home is None else {**env, "HOME": home})
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertEqual(out.stdout, "missing ~/notes.md\n")

    def test_outside_key_trims_trailing_whitespace_from_a_declared_path(self):
        # a trailing space kept would hash a file that isn't there: a constant `missing`
        self.outside_step()
        add_step(self.sb.repo, "20-outside", "# reads: outside ~/notes.md \t\nexit 0")
        out = self.sb.run([self.sb.repo / "scripts/check", "--outside-key"])
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, "5626abf0f72e58d7a153368ba57db4c673c0e171"
                         f" {self.sb.root}/notes.md\n")

    def test_27_read_caps_own_header_declares_the_user_layers_claude_md(self):
        # the real step's file, read through scripts/check's header: a malformed
        # declaration (a typo, a line before it that isn't a comment) drops this line
        shutil.copy2(CHECK.parent / "check.d/27-read-cap",
                     self.sb.repo / "scripts/check.d/27-read-cap")
        out = self.sb.run([self.sb.repo / "scripts/check", "--outside-key"])
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, f"missing {self.sb.root}/.claude/CLAUDE.md\n")

    def test_outside_key_reads_only_the_steps_that_will_run(self):
        # a skipped step, a file that isn't executable and a CI-only step without CI
        # read nothing, so an edit to their files must not rerun the check
        manifest = self.sb.repo / ".claude/starter.json"
        manifest.parent.mkdir(exist_ok=True)
        old = json.loads(manifest.read_text()) if manifest.exists() else {}
        manifest.write_text(json.dumps({**old, "skip_checks": ["20-skipped", "ci/23-skipped"]}))
        add_step(self.sb.repo, "20-skipped", "# reads: outside ~/a.md\nexit 0")
        add_step(self.sb.repo, "21-plain", "# reads: outside ~/b.md\nexit 0")
        (self.sb.repo / "scripts/check.d/21-plain").chmod(0o644)
        add_step(self.sb.repo, "ci/22-ci", "# reads: outside ~/c.md\nexit 0")
        add_step(self.sb.repo, "ci/23-skipped", "# reads: outside ~/d.md\nexit 0")
        home = self.sb.root
        for ci, want in (("", ""), ("1", f"missing {home}/c.md\n")):
            with self.subTest(CI=ci):
                out = self.sb.run([self.sb.repo / "scripts/check", "--outside-key"],
                                  env={"CI": ci})
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertEqual(out.stdout, want)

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


DOCS_ONLY = "skipped (docs-only change)"
DOCS_PASSED = "check passed (docs-only change; CI runs every step)"


class DocsOnly(HookRepo):
    """#150: with CI unset and every path that differs from the merge base with the
    default branch a doc, scripts/check runs only the steps whose leading comment block
    holds `# reads: docs`, names every other one as skipped, and writes no stamp.
    "Short" is that run; "full" runs 10-record and names no step skipped for docs."""

    def setUp(self):
        super().setUp()
        self.doc_runs = self.sb.root / "doc-runs"
        self.doc_fail = self.sb.root / "doc-fail"  # outside the repo: no path changes
        self.sb.env.update(CI="", DOC_RUNS=str(self.doc_runs), DOC_FAIL=str(self.doc_fail))
        add_step(self.sb.repo, "30-docs", '# reads: docs\necho run >> "$DOC_RUNS"\n'
                 '[ ! -e "$DOC_FAIL" ]')
        self.on_base({"README.md": "readme\n", ".gitignore": "__pycache__/\n*.log\n"})

    def commit(self, message, files=None, cwd=None):
        """The test's own commits run no hook, so no check."""
        return self.sb.commit(message, files, cwd, verify=False)

    def on_base(self, files=None):
        """Commit what is on disk, with files, and push it: the merge base moves to it."""
        self.commit("base", files)
        self.sb.git("push", "--quiet", "origin", "HEAD:main")

    def run_check(self, cwd=None, env=None):
        """scripts/check's result, with how many times 10-record ran (`ran`) and 30-docs
        ran (`docs_ran`)."""
        before = self.count(), self.count(self.doc_runs)
        out = self.check(cwd, env)
        out.ran, out.docs_ran = self.count() - before[0], self.count(self.doc_runs) - before[1]
        return out

    def assertShort(self, out):
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual((out.ran, out.docs_ran), (0, 1), out.stdout)
        self.assertIn(f"==> 10-record: {DOCS_ONLY}", out.stdout)
        self.assertEqual(out.stdout.strip().splitlines()[-1], DOCS_PASSED)

    def assertFull(self, out):
        self.assertEqual(out.ran, 1, out.stdout + out.stderr)
        self.assertNotIn(DOCS_ONLY, out.stdout)

    def short(self, cwd=None, env=None):
        self.assertShort(self.run_check(cwd, env))

    def full(self, cwd=None, env=None):
        self.assertFull(self.run_check(cwd, env))

    def test_a_markdown_only_change_runs_only_the_steps_that_read_docs(self):
        self.commit("notes", {"notes.md": "notes\n"})
        out = self.run_check()
        self.assertShort(out)
        self.assertEqual([line for line in out.stdout.splitlines() if "skipped" in line],
                         [f"==> 05-wait: {DOCS_ONLY}", f"==> 10-record: {DOCS_ONLY}"])
        self.assertIn("==> 30-docs\n", out.stdout)

    def test_a_docs_only_run_prints_a_duration_only_for_the_steps_it_ran(self):
        self.commit("notes", {"notes.md": "notes\n"})
        out = self.run_check()
        self.assertShort(out)
        self.assertEqual([name for name, _ in DURATION.findall(out.stdout)], ["30-docs"])

    def reset(self):
        """Back to origin/main, with no untracked file."""
        self.sb.git("checkout", "--quiet", "main")
        self.sb.git("reset", "--quiet", "--hard", "origin/main")
        self.sb.git("clean", "--quiet", "-fd")

    def test_staged_and_unstaged_markdown_changes_are_counted(self):
        self.write("README.md", "unstaged\n")
        self.short()
        self.sb.git("checkout", "--", "README.md")
        self.write("notes.md", "staged\n")
        self.sb.git("add", "notes.md")
        self.short()

    def test_an_untracked_doc_counts(self):
        self.write("notes.md", "untracked\n")
        self.short()

    def test_an_untracked_code_file_runs_every_step(self):
        self.commit("notes", {"notes.md": "notes\n"})
        self.write("helper.py", "x = 1\n")
        self.full()

    def test_an_ignored_file_does_not_count(self):
        self.commit("notes", {"notes.md": "notes\n"})
        self.write("build.log", "noise\n")
        self.short()

    def test_no_changed_path_runs_every_step(self):
        self.full()

    def test_markdown_under_dot_claude_runs_every_step(self):
        self.commit("notes", {".claude/notes.md": "notes\n"})
        self.full()

    def test_markdown_under_dot_agents_runs_every_step(self):
        self.commit("skill", {".agents/skills/x/SKILL.md": "skill\n"})
        self.full()

    def test_markdown_under_scripts_runs_every_step(self):
        # A file in scripts/check.d is a step: this one fails as not executable.
        for path in ("scripts/check.d/README.md", "scripts/notes.md"):
            with self.subTest(path):
                self.commit("notes", {path: "notes\n"})
                self.full()
                self.reset()

    def test_triage_labels_runs_every_step(self):
        self.commit("labels", {"docs/agents/triage-labels.md": "labels\n"})
        self.full()

    # #151 review, 10: the upper-case name is one neither the base (README.md) nor
    # notes.md holds in any case, since Windows' file system ignores case.
    def test_a_non_markdown_change_runs_every_step(self):
        for path in ("a.txt", "GUIDE.MD"):
            with self.subTest(path):
                self.commit("change", {"notes.md": "notes\n", path: "changed\n"})
                self.full()
                self.reset()

    def test_ci_set_runs_every_step(self):
        self.commit("notes", {"notes.md": "notes\n"})
        self.full(env={"CI": "1"})

    def test_a_docs_only_pass_writes_no_stamp_and_removes_an_earlier_one(self):
        self.commit("notes", {"notes.md": "notes\n"})
        self.passes(env={"CI": "1"})
        self.assertTrue(self.stamp().is_file())
        self.short()
        self.assertFalse(self.stamp().exists())
        out = self.hook("--allow-empty")
        self.assertNotIn(SKIP, out.stdout + out.stderr)
        self.assertEqual((out.ran, out.docs_ran), (0, 1))

    def test_a_full_run_overtaken_by_a_docs_only_run_writes_no_stamp(self):
        self.commit("notes", {"notes.md": "notes\n"})
        full = self.check_in_background(env={"CI": "1"})
        self.short()
        rc, out = self.finish(full)
        self.assertEqual(rc, 0, out)
        self.assertIn("==> 10-record\n", out)
        self.assertFalse(self.stamp().exists())

    def test_a_failing_doc_step_fails_the_docs_only_run(self):
        self.commit("notes", {"notes.md": "notes\n"})
        self.doc_fail.touch()
        out = self.run_check()
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("check FAILED: 30-docs", out.stderr)
        self.assertEqual(out.ran, 0)
        self.assertFalse(self.stamp().exists())

    @unittest.skipIf(os.name == "nt", "a #! shim on PATH isn't started as git on Windows")
    def test_a_failing_git_read_runs_every_step(self):
        git = shutil.which("git", path=self.sb.env["PATH"])
        self.commit("notes", {"notes.md": "notes\n"})
        self.short()
        # --cached: the staged read; --others: the untracked one (tree_id's too).
        for flag in ("--cached", "--others"):
            with self.subTest(flag):
                shim = self.sb.root / flag.strip("-") / "git"
                shim.parent.mkdir()
                shim.write_text(f'#!/bin/sh\ncase " $* " in *" {flag} "*) exit 128 ;; esac\n'
                                f'exec "{git}" "$@"\n')
                shim.chmod(0o755)
                self.full(env={"PATH": f"{shim.parent}{os.pathsep}{self.sb.env['PATH']}"})

    def test_a_project_step_with_the_header_runs(self):
        add_step(self.sb.repo, "88-project-docs", "# reads: docs\necho project docs ran")
        py = self.sb.repo / "scripts/check.d/87-py-docs"
        py.write_text('#!/usr/bin/env python3\n# reads: docs\n"""A doc step."""\n'
                      'print("py docs ran")\n')
        py.chmod(0o755)
        self.on_base()
        self.commit("notes", {"notes.md": "notes\n"})
        out = self.run_check()
        self.assertShort(out)
        self.assertIn("project docs ran", out.stdout)
        self.assertIn("py docs ran", out.stdout)

    def test_only_the_exact_line_in_the_leading_comment_block_counts(self):
        steps = {"40-none": "# a step", "41-no-space": "#reads: docs",
                 "42-more": "# reads: docs, code", "43-trailing": "# reads: docs  ",
                 "44-late": "echo late\n# reads: docs"}
        for name, head in steps.items():
            add_step(self.sb.repo, name, f"{head}\necho {name} ran")
        self.on_base()
        self.commit("notes", {"notes.md": "notes\n"})
        out = self.run_check()
        self.assertShort(out)
        for name in steps:
            self.assertIn(f"==> {name}: {DOCS_ONLY}", out.stdout)
            self.assertNotIn(f"{name} ran", out.stdout)

    def stub_of(self, name, as_name=None):
        """Write step as_name (default name): the real managed step name's leading
        comment block under #!/bin/sh, then `echo <as_name> ran`. Found in the
        project's scripts/check.d or, in the starter, in its TypeScript overlay; skips
        the test when this project has no such step."""
        real = next((p for a in Path(__file__).resolve().parents
                     for p in (a / "scripts/check.d" / name,
                               a / "overlays/typescript/scripts/check.d" / name,
                               a / "template/overlays/typescript/scripts/check.d" / name)
                     if p.is_file()), None)
        if real is None:
            self.skipTest(f"this project has no {name}")
        as_name = as_name or name
        add_step(self.sb.repo, as_name, stub_step(real, as_name))

    def test_the_managed_doc_steps_declare_the_header(self):
        for name in ("25-glossary-avoid", "26-doc-pointers", "52-prettier-check"):
            with self.subTest(name):
                self.stub_of(name)
                self.on_base()
                self.commit("notes", {f"{name}.md": "notes\n"})
                out = self.run_check()
                self.assertShort(out)
                self.assertIn(f"{name} ran", out.stdout)

    def test_the_runner_holds_no_step_names(self):
        # A step takes part by its own header: renamed, it still runs; a step bearing
        # a doc step's name but not its header is skipped.
        self.stub_of("25-glossary-avoid", "77-renamed-docs")
        add_step(self.sb.repo, "25-glossary-avoid", "echo 25-glossary-avoid ran")
        self.on_base()
        self.commit("notes", {"notes.md": "notes\n"})
        out = self.run_check()
        self.assertShort(out)
        self.assertIn("77-renamed-docs ran", out.stdout)
        self.assertIn(f"==> 25-glossary-avoid: {DOCS_ONLY}", out.stdout)
        self.assertNotIn("25-glossary-avoid ran", out.stdout)

    def test_skip_checks_and_ci_only_reasons_win_in_a_docs_only_run(self):
        manifest = self.sb.repo / ".claude/starter.json"
        manifest.write_text(json.dumps({**json.loads(manifest.read_text()),
                                        "skip_checks": ["10-record"]}))
        add_step(self.sb.repo, "ci/90-heavy", "exit 0")
        self.on_base()
        self.commit("notes", {"notes.md": "notes\n"})
        out = self.run_check()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(out.stdout.strip().splitlines()[-1], DOCS_PASSED)
        self.assertIn("==> 10-record: skipped (skip_checks in .claude/starter.json)",
                      out.stdout)
        self.assertIn("==> ci/90-heavy: skipped (CI-only; CI is not set)", out.stdout)
        self.assertIn(f"==> 05-wait: {DOCS_ONLY}", out.stdout)

    @unittest.skipIf(os.name == "nt", "Windows has no mode bit: Git Bash takes any file "
                     "with a #! line as executable")
    def test_a_non_executable_step_fails_a_docs_only_run(self):
        add_step(self.sb.repo, "40-plain", "exit 0")
        (self.sb.repo / "scripts/check.d/40-plain").chmod(0o644)
        self.on_base()
        self.commit("notes", {"notes.md": "notes\n"})
        out = self.run_check()
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("40-plain: not an executable file", out.stderr)
        self.assertEqual((out.ran, out.docs_ran), (0, 1))

    def test_a_branch_with_no_commits_runs_every_step(self):
        self.sb.git("checkout", "--quiet", "--orphan", "new")
        self.write("notes.md", "notes\n")
        self.sb.git("add", "notes.md")
        self.full()

    def test_unrelated_history_runs_every_step(self):
        # The orphan commit holds every file, so only the missing base can force full.
        self.sb.git("checkout", "--quiet", "--orphan", "new")
        self.commit("unrelated", {"notes.md": "notes\n"})
        self.full()

    def test_a_shallow_clone_runs_every_step(self):
        shallow = self.sb.root / "shallow"
        self.sb.git("clone", "--quiet", "--depth", "1", self.sb.origin.as_uri(),
                    str(shallow), cwd=self.sb.root)
        self.commit("notes", {"notes.md": "notes\n"}, cwd=shallow)
        self.full(cwd=shallow)

    def test_several_merge_bases_run_every_step(self):
        # Criss-cross: x and y each merge the other's first commit, so HEAD and
        # origin/main share two merge bases; either alone would leave only docs.
        self.sb.git("checkout", "--quiet", "-b", "x")
        x1 = self.commit("x", {"x.md": "x\n"})
        self.sb.git("checkout", "--quiet", "-b", "y", "main")
        self.commit("y", {"y.md": "y\n"})
        self.sb.git("checkout", "--quiet", "x")
        self.sb.git("merge", "--quiet", "--no-edit", "y")
        self.sb.git("push", "--quiet", "origin", "x:main")
        self.sb.git("checkout", "--quiet", "y")
        self.sb.git("merge", "--quiet", "--no-edit", x1)
        self.commit("notes", {"notes.md": "notes\n"})
        self.assertEqual(len(self.sb.git("merge-base", "--all", "HEAD",
                                         "origin/main").split()), 2)
        self.full()

    def test_origin_head_names_the_default_branch_when_it_resolves(self):
        self.sb.git("checkout", "--quiet", "-b", "dev")
        self.commit("code", {"code.py": "x = 1\n"})
        self.sb.git("push", "--quiet", "origin", "dev")
        self.sb.git("remote", "set-head", "origin", "dev")
        self.sb.git("checkout", "--quiet", "-b", "feat")
        self.commit("notes", {"notes.md": "notes\n"})
        self.short()
        self.sb.git("update-ref", "-d", "refs/remotes/origin/dev")  # origin/HEAD dangles
        self.full()
        self.reset()
        self.commit("notes", {"notes.md": "notes\n"})
        self.short()

    def test_without_origin_head_or_origin_main_every_step_runs(self):
        self.commit("notes", {"notes.md": "notes\n"})
        self.sb.git("remote", "remove", "origin")
        self.full()

    def test_a_detached_head_takes_the_docs_only_run(self):
        self.sb.git("checkout", "--quiet", "--detach")
        self.commit("notes", {"notes.md": "notes\n"})
        self.short()

    def test_a_rename_counts_both_paths(self):
        self.on_base({"code.py": "x = 1\n", "a.md": "a\n"})
        self.sb.git("mv", "code.py", "notes.md")
        self.commit("rename code")
        self.full()
        self.reset()
        self.sb.git("mv", "a.md", "b.md")
        self.commit("rename doc")
        self.short()

    def test_a_deleted_path_counts(self):
        self.on_base({"old.md": "old\n", "old.py": "x = 1\n"})
        self.sb.git("rm", "--quiet", "old.md")
        self.commit("delete doc")
        self.short()
        self.reset()
        (self.sb.repo / "old.md").unlink()
        self.short()
        self.reset()
        self.sb.git("rm", "--quiet", "old.py")
        self.commit("delete code")
        self.full()

    def test_paths_with_spaces_are_read_whole(self):
        self.commit("notes", {"a doc.md": "notes\n"})
        self.write("my notes.md", "notes\n")
        self.short()
        self.write("my file.py", "x = 1\n")
        self.full()

    def test_a_root_module_shadowing_the_stdlib_never_takes_the_docs_only_run(self):
        # #171 review, 6: the inline python3 runs isolated (-I), so a root json.py that
        # would end the import of workflow with exit 0 is never imported; one that
        # breaks the import means the full run.
        for body in ("raise SystemExit(0)\n", "raise ImportError('shadow')\n"):
            with self.subTest(body=body):
                self.reset()
                self.commit("shadow", {"json.py": body, "notes.md": "notes\n"})
                self.full()

    @unittest.skipIf(os.name == "nt", "Windows allows no newline in a file name")
    def test_a_path_holding_a_newline_runs_every_step(self):
        self.write("a\nb.md", "notes\n")
        self.full()

    def submodule(self, path):
        """Add a submodule at path on the base; return its source repo, holding one
        more commit the submodule can move to."""
        src = self.sb.root / "subsrc"
        self.sb.git("init", "--quiet", "--initial-branch=main", str(src))
        self.commit("sub", {"s.txt": "s\n"}, cwd=src)
        self.sb.git("-c", "protocol.file.allow=always", "submodule", "add", "--quiet",
                    str(src), path)
        self.on_base()
        self.commit("sub 2", {"s.txt": "s2\n"}, cwd=src)
        return src

    def move(self, path):
        """Move the submodule at path to its source's newest commit and stage it."""
        self.sb.git("fetch", "--quiet", "origin", "main", cwd=self.sb.repo / path)
        self.sb.git("checkout", "--quiet", "--detach", "FETCH_HEAD", cwd=self.sb.repo / path)
        # Not `git add`: a newer git won't stage a submodule whose ignore is all.
        sha = self.sb.git("rev-parse", "HEAD", cwd=self.sb.repo / path)
        self.sb.git("update-index", "--cacheinfo", f"160000,{sha},{path}")
        self.assertIn(path, self.sb.git("diff", "--cached", "--ignore-submodules=none",
                                        "--name-only", "-z").split("\0"))

    def test_a_submodule_change_hidden_by_an_ignore_setting_runs_every_step(self):
        # A change that isn't only docs never takes the short run, whatever git is
        # told to hide from its own diffs.
        self.submodule("sub")
        with self.subTest("diff.ignoreSubmodules"):
            self.sb.git("config", "diff.ignoreSubmodules", "all")
            self.move("sub")
            self.write("README.md", "edited\n")
            self.full()
            self.reset()
            self.sb.git("submodule", "--quiet", "update", "sub")
            self.sb.git("config", "--unset", "diff.ignoreSubmodules")
        with self.subTest(".gitmodules"):
            self.sb.git("config", "-f", ".gitmodules", "submodule.sub.ignore", "all")
            self.on_base()
            self.move("sub")
            self.write("README.md", "edited\n")
            self.full()

    def test_a_submodule_named_like_a_doc_runs_every_step(self):
        # A gitlink is never a doc, whatever its path ends in.
        self.submodule("vendor.md")
        with self.subTest("moved"):
            self.move("vendor.md")
            self.commit("moved")
            self.full()
            self.reset()
            self.sb.git("submodule", "--quiet", "update", "vendor.md")
        with self.subTest("dirty"):
            self.write("vendor.md/s.txt", "dirty\n")
            self.full()

    def test_a_local_ref_named_like_the_remote_ref_is_never_the_base(self):
        # rev-parse prefers a tag or local branch named origin/... to the remote ref.
        self.commit("code", {"code.py": "x = 1\n"})
        for make in (("branch", "origin/main", "HEAD"), ("tag", "origin/HEAD", "HEAD")):
            with self.subTest(make[0]):
                self.sb.git(*make)
                self.commit("notes", {"notes.md": f"notes {make[0]}\n"})
                self.full()
                self.sb.git(make[0], "-d", make[1])

    def hook(self, *args):
        """commit_with_hook, with how many times 30-docs ran as `docs_ran`."""
        before = self.count(self.doc_runs)
        out = self.commit_with_hook(*args)
        out.docs_ran = self.count(self.doc_runs) - before
        return out

    def test_the_hook_takes_the_docs_only_run(self):
        self.write("notes.md", "notes\n")
        self.sb.git("add", "notes.md")
        out = self.hook()
        self.assertNotIn(SKIP, out.stdout + out.stderr)
        self.assertEqual((out.ran, out.docs_ran), (0, 1))

    def test_the_hook_runs_every_step_for_staged_code_reverted_on_disk(self):
        self.write("a.txt", "a2\n")
        self.write("notes.md", "notes\n")
        self.sb.git("add", "a.txt", "notes.md")
        self.write("a.txt", "a\n")
        self.assertEqual(self.hook().ran, 1)
        self.assertEqual(self.sb.git("show", "HEAD:a.txt"), "a2")

    def test_the_hook_runs_every_step_for_a_staged_file_deleted_from_disk(self):
        self.write("new.py", "x = 1\n")
        self.write("notes.md", "notes\n")
        self.sb.git("add", "new.py", "notes.md")
        (self.sb.repo / "new.py").unlink()
        self.assertEqual(self.hook().ran, 1)
        self.assertEqual(self.sb.git("show", "HEAD:new.py"), "x = 1")

    def test_the_hook_runs_every_step_for_commit_only_over_committed_code(self):
        # HEAD holds a code change the index and the work tree revert; --only keeps it.
        for how in (("--only", "notes.md"), ("-a",)):
            with self.subTest(how):
                self.commit("code", {"a.txt": "a2\n"})
                self.write("a.txt", "a\n")
                self.write("notes.md", f"notes {how}\n")
                self.sb.git("add", "a.txt", "notes.md")
                self.assertEqual(self.hook(*how).ran, 1)
                self.reset()


def managed_steps():
    """Every managed check step that isn't CI-only: in the starter, each one under
    template/ (layers and overlays); in a project, the scripts/check.d/ entries its
    .claude/starter.json lists as managed."""
    for a in Path(__file__).resolve().parents:
        if (a / "template/code/scripts/check.d").is_dir():
            return sorted(p for p in a.glob("template/**/scripts/check.d/*") if p.is_file())
        manifest = a / ".claude/starter.json"
        if manifest.is_file():
            managed = json.loads(manifest.read_text()).get("managed", [])
            return sorted(a / rel for rel in managed if rel.startswith("scripts/check.d/")
                          and not rel.startswith("scripts/check.d/ci/"))
    return []


TICKET = "skipped (ticket-branch run)"
TICKET_PASSED = "check passed (ticket-branch run; the squash and CI run every step)"
PASSING_TEST = ("import unittest\n\n\nclass T(unittest.TestCase):\n"
                "    def test_ok(self):\n        pass\n")
FAILING_TEST = PASSING_TEST.replace("pass", "self.fail('it broke')")


class TicketBranch(HookRepo):
    """#203: on a spec's ticket branch (a git config key branch.<branch>.starterSpec),
    the pre-commit hook runs `scripts/check --ticket-branch`: only the steps whose header
    holds `# runs: ticket-branch`, its test step only the test modules picked from the
    paths that differ from origin/<prefix>-<spec>, and no stamp. Every other run is
    full. "Short" is the ticket-branch run; "full" runs 10-record and skips nothing for
    the ticket branch. The sandbox: spec branch XX-17 (pushed) and ticket branch XX-21
    cut from it, checked out in the main checkout, with its key; a step 30-fast that
    declares the header, and 40-tests, which runs the folders tests and more/tests
    through the runner."""

    def setUp(self):
        super().setUp()
        self.fast_runs = self.sb.root / "fast-runs"
        self.sb.env.update(CI="", FAST_RUNS=str(self.fast_runs))
        self.sb.install("scripts/lib/parallel_tests.py")
        add_step(self.sb.repo, "30-fast", '# runs: ticket-branch\necho run >> "$FAST_RUNS"')
        add_step(self.sb.repo, "40-tests", "# runs: ticket-branch\nstatus=0\n"
                 "for d in tests more/tests; do\n"
                 "\tscripts/lib/parallel_tests.py $d 'test_*.py' || status=1\ndone\n"
                 "exit $status")
        self.commit("tests", {"tests/test_a.py": PASSING_TEST, "tests/test_b.py": PASSING_TEST,
                              "tests/helper.py": "X = 1\n",
                              "more/tests/test_c.py": PASSING_TEST, "lib.py": "x = 1\n",
                              "README.md": "readme\n"})
        self.sb.git("push", "--quiet", "origin", "main")
        self.sb.branch("XX-17", push=True)
        self.sb.git("checkout", "--quiet", "-b", "XX-21", "XX-17")
        self.sb.git("config", "branch.XX-21.starterSpec", "17")

    def commit(self, message, files=None, cwd=None):
        """The test's own commits run no hook, so no check."""
        return self.sb.commit(message, files, cwd, verify=False)

    def run_check(self, *args, cwd=None, env=None):
        """scripts/check args' result, with how many times 10-record ran (`ran`) and
        30-fast ran (`fast_ran`)."""
        before = self.count(), self.count(self.fast_runs)
        out = self.sb.run([(cwd or self.sb.repo) / "scripts/check", *args], cwd=cwd, env=env)
        out.ran, out.fast_ran = self.count() - before[0], self.count(self.fast_runs) - before[1]
        return out

    def assertShort(self, out):
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual((out.ran, out.fast_ran), (0, 1), out.stdout)
        self.assertIn(f"==> 10-record: {TICKET}", out.stdout)
        self.assertEqual(out.stdout.strip().splitlines()[-1], TICKET_PASSED)

    def assertFull(self, out, why=None):
        self.assertEqual((out.ran, out.fast_ran), (1, 1), out.stdout + out.stderr)
        self.assertNotIn(TICKET, out.stdout)
        if why is not None:
            self.assertIn(f"==> ticket-branch run not taken ({why}); running every step",
                          out.stdout)

    def picks(self, out):
        return re.search(r"^==> ticket-branch run against \S+; test modules: (.*)$",
                         out.stdout, re.M).group(1)

    def ran_modules(self, out):
        return re.findall(r"^\[([\w.]+)\] ", out.stdout, re.M)

    # --- when it runs

    def test_a_ticket_branch_run_runs_only_the_declared_steps_and_says_so(self):
        self.commit("code", {"lib.py": "x = 2\n"})
        out = self.run_check("--ticket-branch")
        self.assertShort(out)
        self.assertEqual([line for line in out.stdout.splitlines() if "skipped" in line],
                         [f"==> 05-wait: {TICKET}", f"==> 10-record: {TICKET}"])
        self.assertIn("==> ticket-branch run against refs/remotes/origin/XX-17; "
                      "test modules: all\n", out.stdout)
        self.assertLess(out.stdout.index("test modules:"), out.stdout.index("==> 05-wait"))

    def hook(self, *args):
        """commit_with_hook, with how many times 30-fast ran as `fast_ran`."""
        before = self.count(self.fast_runs)
        out = self.commit_with_hook(*args)
        out.fast_ran = self.count(self.fast_runs) - before
        return out

    def test_the_hook_runs_the_ticket_branch_run_only_on_a_branch_with_the_key(self):
        self.write("lib.py", "x = 2\n")
        self.sb.git("add", "lib.py")
        out = self.hook()
        self.assertEqual((out.ran, out.fast_ran), (0, 1), out.stdout + out.stderr)
        self.assertIn(TICKET_PASSED, out.stdout + out.stderr)
        # The spec branch, main and a branch without the key: the full check.
        for branch in ("XX-17", "main", "XX-30"):
            with self.subTest(branch):
                self.sb.run(["git", "checkout", "--quiet", "-B", branch])
                self.write("lib.py", f"x = '{branch}'\n")
                self.sb.git("add", "lib.py")
                out = self.hook()
                self.assertEqual((out.ran, out.fast_ran), (1, 1), out.stdout + out.stderr)
                self.assertNotIn("ticket-branch run", out.stdout + out.stderr)

    def test_the_hook_passes_the_flag_for_any_key_and_the_check_says_why_it_ran_in_full(self):
        self.sb.git("config", "branch.XX-21.starterSpec", "seventeen")
        self.write("lib.py", "x = 2\n")
        self.sb.git("add", "lib.py")
        out = self.hook()
        self.assertEqual(out.ran, 1)
        self.assertIn("ticket-branch run not taken (branch.XX-21.starterSpec is not a "
                      "whole number: seventeen)", out.stdout + out.stderr)

    def test_the_green_stamp_skip_still_comes_first(self):
        self.write("lib.py", "x = 2\n")
        self.sb.git("add", "lib.py")
        self.assertEqual(self.check().returncode, 0)  # the full run stamps
        self.assertTrue(self.stamp().exists())
        out = self.hook()
        self.assertIn(SKIP, out.stdout + out.stderr)
        self.assertEqual((out.ran, out.fast_ran), (0, 0))

    def test_without_the_flag_a_ticket_branch_runs_every_step(self):
        self.commit("code", {"lib.py": "x = 2\n"})
        out = self.run_check()
        self.assertFull(out)
        self.assertNotIn("ticket-branch run", out.stdout)

    def test_a_ticket_branch_run_writes_no_stamp_and_removes_an_earlier_one(self):
        self.commit("code", {"lib.py": "x = 2\n"})
        self.assertFull(self.run_check())
        self.assertTrue(self.stamp().exists())
        self.assertShort(self.run_check("--ticket-branch"))
        self.assertFalse(self.stamp().exists())

    # --- falling back to the full run, saying why

    def test_ci_set_runs_every_step(self):
        self.commit("code", {"lib.py": "x = 2\n"})
        self.assertFull(self.run_check("--ticket-branch", env={"CI": "1"}), "CI is set")

    def test_a_missing_key_runs_every_step(self):
        self.commit("code", {"lib.py": "x = 2\n"})
        self.sb.git("config", "--unset", "branch.XX-21.starterSpec")
        self.assertFull(self.run_check("--ticket-branch"),
                        "branch.XX-21.starterSpec is not set")

    def test_a_key_that_is_not_a_whole_number_runs_every_step(self):
        self.commit("code", {"lib.py": "x = 2\n"})
        for value in ("", "17a", "1.5", "-17", " 17"):
            with self.subTest(value=value):
                self.sb.git("config", "branch.XX-21.starterSpec", value)
                self.assertFull(self.run_check("--ticket-branch"),
                                f"branch.XX-21.starterSpec is not a whole number: {value}")

    def test_a_detached_head_runs_every_step(self):
        self.commit("code", {"lib.py": "x = 2\n"})
        self.sb.git("checkout", "--quiet", "--detach")
        self.assertFull(self.run_check("--ticket-branch"), "HEAD is on no branch")

    def test_a_spec_ref_that_does_not_resolve_runs_every_step(self):
        self.commit("code", {"lib.py": "x = 2\n"})
        self.sb.git("config", "branch.XX-21.starterSpec", "99")
        self.assertFull(self.run_check("--ticket-branch"),
                        "refs/remotes/origin/XX-99 doesn't resolve")
        # A local branch named like the spec branch is never the base.
        self.sb.git("branch", "XX-99", "XX-17")
        self.assertFull(self.run_check("--ticket-branch"),
                        "refs/remotes/origin/XX-99 doesn't resolve")

    def test_no_prefix_runs_every_step(self):
        manifest = self.sb.repo / ".claude/starter.json"
        settings = json.loads(manifest.read_text())
        del settings["prefix"]
        self.commit("code", {".claude/starter.json": json.dumps(settings)})
        self.assertFull(self.run_check("--ticket-branch"), "no prefix in .claude/starter.json")

    def test_no_changed_path_runs_every_step(self):
        self.assertFull(self.run_check("--ticket-branch"),
                        "the changed paths against refs/remotes/origin/XX-17 can't be read")

    @unittest.skipIf(os.name == "nt", "a #! shim on PATH isn't started as git on Windows")
    def test_a_failing_git_read_runs_every_step(self):
        git = shutil.which("git", path=self.sb.env["PATH"])
        self.commit("code", {"lib.py": "x = 2\n"})
        for flag in ("--cached", "--others", "--raw"):
            with self.subTest(flag):
                shim = self.sb.root / flag.strip("-") / "git"
                shim.parent.mkdir()
                shim.write_text(f'#!/bin/sh\ncase " $* " in *" {flag} "*) exit 128 ;; esac\n'
                                f'exec "{git}" "$@"\n')
                shim.chmod(0o755)
                self.assertFull(
                    self.run_check("--ticket-branch",
                                   env={"PATH": f"{shim.parent}{os.pathsep}{self.sb.env['PATH']}"}),
                    "the changed paths against refs/remotes/origin/XX-17 can't be read")

    def test_a_shallow_clone_runs_every_step(self):
        self.commit("code", {"lib.py": "x = 2\n"})
        shallow = self.sb.git("rev-parse", "--git-path", "shallow")
        Path(self.sb.repo, shallow).write_text(self.sb.git("rev-parse", "XX-17") + "\n")
        self.assertFull(self.run_check("--ticket-branch"),
                        "the changed paths against refs/remotes/origin/XX-17 can't be read")

    # --- what it runs: the picked test modules

    def test_a_changed_test_module_picks_only_itself_in_its_folder(self):
        self.commit("test", {"tests/test_a.py": PASSING_TEST + "# changed\n"})
        out = self.run_check("--ticket-branch")
        self.assertShort(out)
        self.assertEqual(self.picks(out), "tests: test_a")
        self.assertEqual(self.ran_modules(out), ["test_a"])
        self.assertIn("no test module in more/tests changed", out.stdout)

    def test_changed_test_modules_in_two_folders_each_pick_their_own(self):
        self.write("more/tests/test_d.py", PASSING_TEST)  # untracked counts
        self.commit("test", {"tests/test_b.py": PASSING_TEST + "# changed\n"})
        out = self.run_check("--ticket-branch")
        self.assertShort(out)
        self.assertEqual(self.picks(out), "more/tests: test_d; tests: test_b")
        self.assertEqual(self.ran_modules(out), ["test_b", "test_d"])

    def test_any_other_changed_path_runs_every_folder_in_full(self):
        cases = {"a library module": ("lib.py", "x = 2\n"),
                 "a script without .py": ("scripts/tool", "#!/bin/sh\n"),
                 "a check step": ("scripts/check.d/30-fast",
                                  '#!/bin/sh\n# runs: ticket-branch\n# changed\n'
                                  'echo run >> "$FAST_RUNS"\n'),
                 "a hook": (".claude/hooks/workflow.py", None),
                 "a test helper": ("tests/helper.py", "X = 2\n"),
                 "a fixture": ("tests/fixtures/data.json", "{}\n")}
        for case, (path, text) in cases.items():
            with self.subTest(case):
                if text is None:
                    text = (self.sb.repo / path).read_text() + "# changed\n"
                self.commit(case, {path: text,
                                   "tests/test_a.py": PASSING_TEST + f"# {case}\n"})
                out = self.run_check("--ticket-branch")
                self.assertShort(out)
                self.assertEqual(self.picks(out), "all")
                self.assertEqual(self.ran_modules(out), ["test_a", "test_b", "test_c"])
                self.sb.git("reset", "--quiet", "--hard", "XX-17")

    def test_a_changed_doc_alone_picks_none(self):
        self.commit("doc", {"README.md": "changed\n", "notes.md": "new\n"})
        out = self.run_check("--ticket-branch")
        self.assertShort(out)
        self.assertEqual(self.picks(out), "none")
        self.assertEqual(self.ran_modules(out), [])

    def test_a_picked_module_that_fails_fails_the_commit_and_is_named(self):
        self.write("tests/test_a.py", FAILING_TEST)
        self.sb.git("add", "tests/test_a.py")
        out = self.sb.run(["git", "commit", "--quiet", "-m", "c"])
        self.assertEqual(out.returncode, 1, out.stdout)
        text = out.stdout + out.stderr
        self.assertIn("[test_a] FAILED", text)
        self.assertIn("AssertionError: it broke", text)
        self.assertIn("1 of 1 modules failed: test_a", text)
        self.assertIn("check FAILED: 40-tests", text)

    def test_a_deleted_test_module_runs_nothing_in_its_folder(self):
        self.sb.git("rm", "--quiet", "tests/test_b.py")
        self.commit("delete")
        out = self.run_check("--ticket-branch")
        self.assertShort(out)
        self.assertEqual(self.ran_modules(out), [])

    def test_every_managed_step_declares_the_header(self):
        # Over the kind: every managed step that isn't CI-only (each layer's and
        # overlay's in the starter; the manifest's managed steps in a project) runs in
        # a ticket-branch run: lint, style, type-check and test steps alike. Only a
        # project's own heavy step (the starter's 80-starter-tests) leaves it out.
        steps = managed_steps()
        self.assertTrue(steps, "no managed step found")
        for step in steps:
            with self.subTest(str(step)):
                self.assertIn("# runs: ticket-branch", leading_comments(step))

    def test_every_step_that_reads_docs_runs_whole_on_a_doc_change(self):
        # Over the kind: each managed step declaring `# reads: docs`, stubbed with its
        # own leading comments, runs in a ticket-branch run on a doc change, with no
        # changed-paths file, so it checks what the docs-only run would.
        names = []
        for step in managed_steps():
            if "# reads: docs" in leading_comments(step):
                names.append(step.name)
                add_step(self.sb.repo, step.name, "\n".join(
                    [*leading_comments(step),
                     f'echo "{step.name} ran paths=[${{STARTER_CHANGED_PATHS:-}}]"']))
        self.assertTrue(names, "no managed step reads docs")
        # A project's own step that reads docs but doesn't declare the run.
        add_step(self.sb.repo, "77-own-docs",
                 '# reads: docs\necho "77-own-docs ran paths=[${STARTER_CHANGED_PATHS:-}]"')
        self.commit("steps")
        self.sb.git("push", "--quiet", "origin", "HEAD:XX-17")
        self.commit("doc", {"README.md": "changed\n"})
        out = self.run_check("--ticket-branch")
        self.assertShort(out)
        for name in [*names, "77-own-docs"]:
            with self.subTest(name):
                self.assertIn(f"{name} ran paths=[]", out.stdout)

    def test_a_test_step_that_reads_docs_runs_every_module_on_a_doc_change(self):
        # #203 review: a doc test reading README.md fails on BAD; the docs-only run
        # would run its step and fail, so the ticket-branch run must too.
        add_step(self.sb.repo, "45-doc-tests", "# runs: ticket-branch\n# reads: docs\n"
                 "exec scripts/lib/parallel_tests.py tests 'test_*.py'")
        self.commit("doc test", {"tests/test_docs.py": (
            "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_readme(self):\n"
            "        self.assertNotIn('BAD', open('README.md').read())\n")})
        self.sb.git("push", "--quiet", "origin", "HEAD:XX-17")
        self.commit("doc", {"README.md": "BAD\n"})
        out = self.run_check("--ticket-branch")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("[test_docs] FAILED", out.stdout)
        self.assertIn("check FAILED: 45-doc-tests", out.stderr)
        # 40-tests, which doesn't read docs, still picks none.
        self.assertIn("no test module in tests changed", out.stdout)

    # --- review of #199

    def test_an_empty_or_non_string_prefix_runs_every_step_saying_why(self):
        # Item 5: the prefix comes from workflow.config(); a missing one is
        # test_no_prefix_runs_every_step.
        manifest = self.sb.repo / ".claude/starter.json"
        settings = json.loads(manifest.read_text())
        for prefix in ("", 17, None, ["XX"]):
            with self.subTest(prefix=prefix):
                self.commit("code", {".claude/starter.json": json.dumps(
                    {**settings, "prefix": prefix})})
                self.assertFull(self.run_check("--ticket-branch"),
                                "no prefix in .claude/starter.json")

    def test_a_failed_picking_runs_every_step_naming_the_picking(self):
        # Item 8: each fallback line names its own cause.
        self.commit("code", {"lib.py": "x = 2\n"})
        self.write("scripts/lib/parallel_tests.py", "import sys\nsys.exit(1)\n")
        out = self.run_check("--ticket-branch")
        self.assertFull(out, "picking the test modules failed: "
                             "scripts/lib/parallel_tests.py --picks")
        self.assertNotIn("can't be read", out.stdout)

    def whole(self, out):
        return re.search(r"^==> ticket-branch run: steps run whole \(they read docs\): (.*)$",
                         out.stdout, re.M).group(1)

    def test_the_announcement_names_the_steps_that_run_whole(self):
        # Item 29: a doc-reading test step runs whole though the picks line says none.
        self.commit("doc", {"README.md": "changed\n"})
        out = self.run_check("--ticket-branch")
        self.assertShort(out)
        self.assertEqual((self.picks(out), self.whole(out)), ("none", "none"))
        add_step(self.sb.repo, "45-doc-tests", "# runs: ticket-branch\n# reads: docs\n"
                 "exec scripts/lib/parallel_tests.py tests 'test_*.py'")
        add_step(self.sb.repo, "46-docs", "# reads: docs\nexit 0")
        add_step(self.sb.repo, "47-skipped", "# reads: docs\nexit 0")
        self.sb.git("config", "--unset", "branch.XX-21.starterSpec")
        manifest = self.sb.repo / ".claude/starter.json"
        self.commit("steps", {".claude/starter.json": json.dumps(
            {**json.loads(manifest.read_text()), "skip_checks": ["47-skipped"]})})
        self.sb.git("push", "--quiet", "origin", "HEAD:XX-17")
        self.sb.git("config", "branch.XX-21.starterSpec", "17")
        self.commit("doc", {"README.md": "changed again\n"})
        out = self.run_check("--ticket-branch")
        self.assertShort(out)
        self.assertEqual((self.picks(out), self.whole(out)), ("none", "45-doc-tests 46-docs"))
        self.assertIn("[test_a] ok", out.stdout)  # 45-doc-tests ran every module

    # --- two runs at once, and Ctrl-C

    def hold(self, cwd, tag):
        """Start a ticket-branch run in cwd, held in step 06-hold until <tag>-go exists;
        return the process and the file of changed paths it was given."""
        started, go = self.sb.root / f"{tag}-started", self.sb.root / f"{tag}-go"
        env = {**self.sb.env, "HOLD": str(go), "HELD": str(started)}
        proc = subprocess.Popen(command([cwd / "scripts/check", "--ticket-branch"]), cwd=cwd,
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, start_new_session=True)
        self.addCleanup(proc.wait)
        self.addCleanup(go.touch)
        deadline = time.monotonic() + 30
        while not (started.exists() and started.read_text().endswith("\n")):
            self.assertLess(time.monotonic(), deadline, "the run never reached 06-hold")
            time.sleep(0.05)
        return proc, Path(started.read_text().strip()), go

    def add_hold_step(self):
        add_step(self.sb.repo, "06-hold", '# runs: ticket-branch\n'
                 'if [ -n "${HOLD:-}" ]; then echo "$STARTER_CHANGED_PATHS" > "$HELD"\n'
                 'while [ ! -e "$HOLD" ]; do sleep 0.1; done; fi')
        self.commit("hold step")  # on the spec branch: a changed step would pick all
        self.sb.git("push", "--quiet", "origin", "HEAD:XX-17")

    def test_two_runs_at_once_in_two_worktrees_do_not_interfere(self):
        self.add_hold_step()
        other = self.sb.worktree("XX-22", start="XX-21")
        self.sb.git("config", "branch.XX-22.starterSpec", "17")
        self.write("tests/test_a.py", PASSING_TEST + "# 21\n")
        self.write("more/tests/test_c.py", PASSING_TEST + "# 22\n", cwd=other)
        one, one_paths, one_go = self.hold(self.sb.repo, "one")
        two, two_paths, two_go = self.hold(other, "two")
        self.assertNotEqual(one_paths, two_paths)
        self.assertIn(b"tests/test_a.py\0", one_paths.read_bytes())
        self.assertNotIn(b"more/tests/test_c.py", one_paths.read_bytes())
        self.assertIn(b"more/tests/test_c.py\0", two_paths.read_bytes())
        self.assertNotIn(b"tests/test_a.py\0", two_paths.read_bytes().replace(
            b"more/tests/test_a.py", b""))
        one_go.touch()
        two_go.touch()
        out_one, _ = one.communicate(timeout=120)
        out_two, _ = two.communicate(timeout=120)
        self.assertEqual((one.returncode, two.returncode), (0, 0), out_one + out_two)
        self.assertEqual(re.findall(r"^\[(\w+)\] ok", out_one, re.M), ["test_a"])
        self.assertEqual(re.findall(r"^\[(\w+)\] ok", out_two, re.M), ["test_c"])
        self.assertFalse(one_paths.exists())
        self.assertFalse(two_paths.exists())

    @unittest.skipIf(os.name == "nt", "no SIGINT to a process group on Windows")
    def test_ctrl_c_removes_the_changed_paths_file(self):
        self.add_hold_step()
        self.write("tests/test_a.py", PASSING_TEST + "# changed\n")
        proc, paths, _ = self.hold(self.sb.repo, "int")
        self.assertTrue(paths.exists())
        os.killpg(proc.pid, signal.SIGINT)
        proc.communicate(timeout=60)
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse(paths.exists())


if __name__ == "__main__":
    unittest.main()
