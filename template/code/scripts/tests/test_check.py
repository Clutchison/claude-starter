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
from gitsandbox import GitSandbox, command, stub_step  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
