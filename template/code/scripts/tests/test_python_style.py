"""check.d/16-python-style, run in a throwaway git repo with a fake uvx on PATH that
records its arguments: the step runs the pinned ruff with the fixed rule selection
over the Python files python_files finds under the "paths" setting, and fails on
ruff's findings. One test runs the real pinned ruff, when uvx is installed."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # check_d_case, from any cwd
from check_d_case import CheckDCase, command, remove_tree  # noqa: E402
from gitsandbox import FAKE_UVX_REPLY, FakeUvx, no_uvx_path  # noqa: E402


PINNED = ["--from", "ruff==0.17.7", "ruff", "check", "--isolated", "--no-cache",
          "--output-format", "concise",
          "--preview", "--select", "E3,E501,W", "--line-length", "100"]
SETTINGS = ".claude/checks/python-style.json"
NOT_WINDOWS = "the fake uvx is a #! script, which Windows doesn't start"


@unittest.skipIf(os.name == "nt", NOT_WINDOWS)
class PythonStyle(CheckDCase, unittest.TestCase):
    step = "16-python-style"

    def setUp(self):
        super().setUp()
        self.uvx = FakeUvx(tempfile.mkdtemp())
        self.fake = self.uvx.folder
        self.addCleanup(remove_tree, self.fake)

    def reply(self, code=0, output="", fail_on=None, version_code=0):
        self.uvx.reply(code=code, output=output, fail_on=fail_on, version_code=version_code)

    def run_step(self, *args, cwd=None, env=None):
        return super().run_step(*args, cwd=cwd, env={
            **self.uvx.env(os.environ["PATH"]), **(env or {})})

    def calls(self):
        """The fake's runs, less the `ruff --version` that checks ruff can be fetched."""
        return self.uvx.checks()

    def test_the_pinned_ruff_runs_with_the_fixed_rules_on_each_python_file(self):
        self.write("scripts/tool.py", "x = 1\n")
        self.assertPasses()
        self.assertEqual(self.calls(), [PINNED + ["--", "scripts/tool.py"]])

    def files(self):
        """The files the step's one ruff run was given."""
        [call] = self.calls()
        return call[call.index("--") + 1:]

    def test_python_files_found_by_suffix_or_shebang_under_scripts_by_default(self):
        self.write("scripts/a.py", "x = 1\n")
        self.write("scripts/check.d/10-step", "#!/usr/bin/env python3\nx = 1\n")
        self.write("scripts/check.d/11-shell", "#!/bin/sh\nexit 0\n")
        self.write("scripts/untracked.py", "x = 1\n", track=False)
        self.write("src/b.py", "x = 1\n")
        self.assertPasses()
        self.assertEqual(self.files(), ["scripts/a.py", "scripts/check.d/10-step"])

    def test_the_paths_setting_names_the_folders(self):
        self.write("scripts/a.py", "x = 1\n")
        self.write("src/b.py", "x = 1\n")
        self.write("bin/tool", "#!/usr/bin/python3\nx = 1\n")
        self.write(SETTINGS, json.dumps({"paths": ["src", "bin"]}))
        self.assertPasses()
        self.assertEqual(self.files(), ["bin/tool", "src/b.py"])

    def test_vendored_skills_under_agents_are_left_out(self):
        self.write("scripts/a.py", "x = 1\n")
        self.write(".agents/skills/x/scripts/y.py", "x = 1\n")
        self.write("scripts/.agents/z.py", "x = 1\n")
        self.write(SETTINGS, json.dumps({"paths": ["scripts", ".agents"]}))
        self.assertPasses()
        self.assertEqual(self.files(), ["scripts/a.py"])

    def test_no_python_files_passes_without_running_ruff(self):
        self.write("scripts/run", "#!/bin/sh\nexit 0\n")
        self.assertPasses()
        self.assertEqual(self.calls(), [])

    def test_ruffs_findings_fail_the_step(self):
        self.write("scripts/a.py", "x = 1\n")
        finding = "scripts/a.py:1:6: trailing-whitespace: Trailing whitespace\nFound 1 error.\n"
        self.reply(code=1, output=finding)
        out = self.run_step()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("scripts/a.py:1:6: trailing-whitespace", out.stdout)

    def test_a_ruff_or_uvx_error_exits_2_not_1_like_a_finding(self):
        self.write("scripts/a.py", "x = 1\n")
        self.reply(code=2, output="error: Failed to fetch ruff\n")
        self.assertBroken("exited 2")

    def test_ruff_that_uv_cant_fetch_exits_2_before_any_check(self):
        self.write("scripts/a.py", "x = 1\n")
        self.reply(version_code=1)
        self.assertBroken("can't fetch")
        self.assertEqual(self.calls(), [])

    def test_uvx_that_cant_start_exits_2_without_a_traceback(self):
        self.write("scripts/a.py", "x = 1\n")
        (self.fake / "bin" / "uvx").write_text("#!/no/such/interpreter\n")
        self.assertBroken("can't run")

    def test_a_long_file_list_runs_in_batches_and_any_failing_batch_fails(self):
        folder = "scripts/" + "d" * 200
        names = [f"{folder}/f{i:03}.py" for i in range(60)]  # about 12,900 characters
        for name in names:
            self.write(name, "x = 1\n")
        self.assertPasses()
        calls = self.calls()
        self.assertGreater(len(calls), 1)
        for call in calls:
            self.assertEqual(call[:call.index("--")], PINNED)
            self.assertLess(len(" ".join(call)), 8000)
        self.assertEqual([f for call in calls for f in call[call.index("--") + 1:]], names)
        self.reply(code=1, output="a finding\n", fail_on=names[-1])
        self.assertFails()

    # Whole-spec review of #88, 1: /new-project runs scripts/check before
    # anything is tracked, so an entry fails only when it names nothing on disk.
    def test_an_entry_on_disk_with_nothing_tracked_yet_passes_and_lints_nothing(self):
        self.write("scripts/a.py", "x = 1\n", track=False)
        self.write(SETTINGS, json.dumps({"paths": ["scripts"]}), track=False)
        self.assertPasses()
        self.assertEqual(self.calls(), [])

    def test_a_path_that_names_nothing_on_disk_exits_2_naming_it(self):
        self.write("scripts/a.py", "x = 1\n")
        self.write(SETTINGS, json.dumps({"paths": ["scripts", "scirpts"]}))
        self.assertBroken(SETTINGS, '"scirpts"')
        self.assertEqual(self.calls(), [])

    def test_an_empty_paths_list_exits_2_rather_than_lint_the_whole_repo(self):
        self.write("scripts/a.py", "x = 1\n")
        self.write(SETTINGS, json.dumps({"paths": []}))
        self.assertBroken(SETTINGS, '"paths"')
        self.assertEqual(self.calls(), [])

    def test_a_tracked_file_deleted_from_disk_is_not_passed(self):
        self.write("scripts/a.py", "x = 1\n")
        self.write("scripts/gone.py", "x = 1\n").unlink()
        self.assertPasses()
        self.assertEqual(self.files(), ["scripts/a.py"])

    def test_bad_settings_exit_2_naming_the_file(self):
        self.write("scripts/a.py", "x = 1\n")
        for bad in ('["scripts"]', '{"paths": "scripts"}', '{"path": ["scripts"]}',
                    '{"paths": [1]}', "{"):
            with self.subTest(bad):
                self.write(SETTINGS, bad)
                self.assertBroken(SETTINGS)
        self.assertEqual(self.calls(), [])

    # #201: `16-python-style <path>...` checks only the given files the whole-tree
    # run's rules cover, tracked or not; any other is skipped without starting uvx.

    def no_uvx_path(self):
        """A PATH with git and python but no uvx, so a step that starts uvx fails."""
        bare = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, bare)
        return no_uvx_path(bare / "bin")

    def test_a_given_file_with_a_finding_fails_and_only_it_is_checked(self):
        self.write("scripts/a.py", "x = 1 \n")
        self.write("scripts/b.py", "x = 1\n")
        self.reply(code=1, output="scripts/a.py:1:6: trailing-whitespace: Trailing whitespace\n")
        out = self.run_step("scripts/a.py")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("scripts/a.py:1:6: trailing-whitespace", out.stdout)
        self.assertEqual(self.files(), ["scripts/a.py"])

    def test_an_untracked_file_given_by_absolute_path_is_checked(self):
        new = self.write("scripts/new.py", "x = 1 \n", track=False)
        self.reply(code=1, output="scripts/new.py:1:6: trailing-whitespace\n")
        out = self.run_step(str(new))
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertEqual(self.files(), ["scripts/new.py"])

    def test_a_path_relative_to_the_current_directory_is_resolved_from_the_top(self):
        self.write("scripts/sub/a.py", "x = 1\n")
        self.write("scripts/b.py", "x = 1\n")
        self.assertEqual(self.run_step("a.py", cwd=self.root / "scripts" / "sub").returncode, 0)
        self.assertEqual(self.files(), ["scripts/sub/a.py"])

    def test_a_clean_given_file_passes(self):
        self.write("scripts/a.py", "x = 1\n")
        self.write("scripts/b.py", "x = 1\n")
        self.assertPasses(args=("scripts/a.py",))
        self.assertEqual(self.files(), ["scripts/a.py"])

    def test_a_shebang_python_file_given_is_checked(self):
        self.write("scripts/check.d/10-step", "#!/usr/bin/env python3\nx = 1\n")
        self.write("scripts/b.py", "x = 1\n")
        self.assertPasses(args=("scripts/check.d/10-step",))
        self.assertEqual(self.files(), ["scripts/check.d/10-step"])

    def test_files_the_step_doesnt_cover_pass_without_starting_uvx(self):
        self.write("scripts/a.py", "x = 1 \n")  # covered, but not given
        self.write("src/b.py", "x = 1 \n")
        self.write("scripts/run", "#!/bin/sh\nexit 0\n")
        self.write("scripts/notes.md", "text\n")
        self.write("scripts/.agents/skills/x.py", "x = 1 \n")
        self.write(".agents/skills/x/y.py", "x = 1 \n")
        self.write(SETTINGS, json.dumps({"paths": ["scripts", ".agents"]}))
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, outside)
        (outside / "c.py").write_text("x = 1 \n")
        for given in ("src/b.py", "scripts/run", "scripts/notes.md",
                      "scripts/.agents/skills/x.py", ".agents/skills/x/y.py",
                      "scripts/missing.py", str(outside / "c.py")):
            with self.subTest(given):
                out = self.run_step(given, env=self.no_uvx_path())
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertEqual(out.stdout + out.stderr, "")

    def test_refused_settings_exit_2_whatever_the_paths(self):
        self.write("src/b.py", "x = 1\n")
        self.write(SETTINGS, json.dumps({"paths": "scripts"}))
        out = self.run_step("src/b.py", env=self.no_uvx_path())
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn(SETTINGS, out.stderr)

    def test_no_uvx_with_a_covered_file_given_exits_2(self):
        self.write("scripts/a.py", "x = 1\n")
        out = self.run_step("scripts/a.py", env=self.no_uvx_path())
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("uvx is not installed", out.stderr)


@unittest.skipIf(os.name == "nt", NOT_WINDOWS)
class GivenCoverage(CheckDCase, unittest.TestCase):
    """Review of #199, items 6 and 22: given paths, the step checks exactly the files
    the whole-tree run checks, plus the untracked files that run would check once
    added; an ignored file, tracked or not, is checked only when the whole-tree run
    checks it."""
    step = "16-python-style"

    def setUp(self):
        super().setUp()
        self.uvx = FakeUvx(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.uvx.folder)

    def run_step(self, *args):
        return super().run_step(*args, env=self.uvx.env(os.environ["PATH"]))

    def checked(self):
        """The files the fake's check runs were given, since the last forget()."""
        return [f for call in self.uvx.checks() for f in call[call.index("--") + 1:]]

    def forget(self):
        (self.uvx.folder / "calls").unlink(missing_ok=True)

    def test_a_run_given_every_path_checks_what_the_whole_tree_run_checks(self):
        # Over the kind: one file of each kind the whole-tree run tells apart.
        self.write(".gitignore", "ignored*\nscripts/build/\n")
        self.write(SETTINGS, json.dumps({"paths": ["scripts", ".agents"]}))
        kinds = {
            "scripts/a.py": "x = 1\n",                                # tracked .py
            "scripts/check.d/10-step": "#!/usr/bin/env python3\n",   # python #!
            "scripts/run": "#!/bin/sh\n",                            # shell #!
            "scripts/notes.md": "text\n",                            # not Python
            "scripts/.agents/x.py": "x = 1\n",                       # under .agents
            ".agents/skills/y.py": "x = 1\n",                        # under .agents
            "src/b.py": "x = 1\n",                                   # outside "paths"
        }
        for path, text in kinds.items():
            self.write(path, text)
        self.write("scripts/ignored_kept.py", "x = 1\n", track=False)
        self.git("add", "-f", "scripts/ignored_kept.py")              # tracked, ignored
        self.write("scripts/gone.py", "x = 1\n").unlink()            # tracked, deleted
        self.write("scripts/new.py", "x = 1\n", track=False)         # untracked
        self.write("scripts/ignored_new.py", "x = 1\n", track=False)  # untracked, ignored
        self.write("scripts/build/out.py", "x = 1\n", track=False)    # in an ignored folder
        self.assertPasses()
        whole = self.checked()
        self.assertEqual(sorted(whole), ["scripts/a.py", "scripts/check.d/10-step",
                                         "scripts/ignored_kept.py"])
        every = [*kinds, "scripts/ignored_kept.py", "scripts/gone.py", "scripts/new.py",
                 "scripts/ignored_new.py", "scripts/build/out.py"]
        for path in every:
            with self.subTest(path):
                self.forget()
                self.assertEqual(self.run_step(path).returncode, 0)
                self.assertEqual(self.checked(),
                                 [path] if path in [*whole, "scripts/new.py"] else [])


class Crash(CheckDCase, unittest.TestCase):
    """Review of #199, item 20: the step exits 1 only on ruff's findings; a crash in it
    exits 2 with its traceback, so the hook reports a crash as one."""

    def test_a_crash_in_the_step_exits_2_not_1(self):
        copy = self.root / "copy"
        (copy / "check.d").mkdir(parents=True)
        (copy / "lib").mkdir()
        step = copy / "check.d" / "16-python-style"
        shutil.copy(Path(__file__).resolve().parents[1] / "check.d" / "16-python-style", step)
        lib = (Path(__file__).resolve().parents[1] / "lib" / "check_step.py").read_text()
        (copy / "lib" / "check_step.py").write_text(
            lib + "\n\ndef python_target(*_args):\n    raise RuntimeError('the step broke')\n")
        self.write("scripts/a.py", "x = 1\n")
        for args in ((), ("scripts/a.py",)):
            with self.subTest(args=args):
                out = subprocess.run(command([step, *args]), cwd=self.root, capture_output=True,
                                     text=True, timeout=60)
                self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
                self.assertIn("RuntimeError: the step broke", out.stderr)


class NoUvx(CheckDCase, unittest.TestCase):
    step = "16-python-style"

    @unittest.skipIf(os.name == "nt", "builds a PATH of symlinks to git and python")
    def test_no_uvx_exits_2_with_an_install_hint(self):
        self.write("scripts/a.py", "x = 1\n")
        bare = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, bare)
        (bare / "git").symlink_to(shutil.which("git"))
        (bare / "python3").symlink_to(sys.executable)
        out = self.run_step(env={"PATH": str(bare)})
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("uvx is not installed", out.stderr)
        self.assertIn("https://docs.astral.sh/uv/", out.stderr)


@unittest.skipIf(shutil.which("uvx") is None, "uvx is not installed, so the real ruff can't run")
class RealRuff(CheckDCase, unittest.TestCase):
    """The pinned ruff itself, through the real uvx: the flags reach the rules."""
    step = "16-python-style"

    def test_one_blank_line_before_a_def_fails_which_needs_preview(self):
        self.write("scripts/a.py", "import os\n\ndef f():\n    return os.sep\n")
        out = self.run_step()
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("scripts/a.py:3:1: missing-blank-lines-before-top-level-definition",
                      out.stdout.replace("\\", "/"))  # ruff names scripts\a.py on Windows

    def test_a_101_column_line_fails_and_a_100_column_line_passes(self):
        self.write("scripts/a.py", "x = '" + "a" * 94 + "'\n")  # 100 columns
        self.assertPasses()
        self.write("scripts/a.py", "x = '" + "a" * 95 + "'\n")  # 101 columns
        out = self.run_step()
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("scripts/a.py:1:101: line-too-long", out.stdout.replace("\\", "/"))


if __name__ == "__main__":
    unittest.main()
