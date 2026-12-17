"""scripts/lib/parallel_tests.py, run as the test steps run it, on a sandbox
tests folder: it runs exactly the modules `unittest discover` loads, each in
its own process, at most 4 at once, prints each module's output whole in
module order, and fails when any module fails, crashes, can't be imported or
loads fewer tests than discovery found."""
import contextlib
import os
import random
import re
import signal
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))  # check_d_case, from any cwd
from check_d_case import CheckDCase, command, remove_tree  # noqa: E402

RUNNER = Path(__file__).resolve().parents[1] / "lib" / "parallel_tests.py"
PASSING = """\
import unittest


class T(unittest.TestCase):
    def test_one(self):
        pass
"""


def sleeper(seconds, record="", lines=0):
    """A module whose one test appends `<start> <end>` to $RECORD when record
    is set, prints `lines` numbered lines slowly, and sleeps seconds."""
    return textwrap.dedent(f"""\
        import os, sys, time, unittest


        class T(unittest.TestCase):
            def test_sleep(self):
                start = time.time()
                for i in range({lines}):
                    print(f"{{__name__}} line {{i}}", flush=True)
                    time.sleep(0.01)
                time.sleep({seconds})
                if {bool(record)}:
                    with open(os.environ["RECORD"], "a") as f:
                        f.write(f"{{start}} {{time.time()}}\\n")
        """)


class Sandbox(unittest.TestCase):
    """A scratch project root holding a tests folder, `tests`."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)
        (self.root / "tests").mkdir()

    def write(self, rel, text):
        file = self.root / "tests" / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def run_runner(self, *modules, pattern="test_*.py", folder="tests", env=None,
                   timeout=120):
        return subprocess.run(command([RUNNER, folder, pattern, *modules]), cwd=self.root,
                              capture_output=True, text=True, timeout=timeout,
                              env={**os.environ, **(env or {})})

    def ran(self, out):
        """The modules the runner names, in the order it prints them."""
        return re.findall(r"^\[([\w.]+)\] ", out.stdout, re.M)


class SameModules(Sandbox):
    def test_it_runs_exactly_the_modules_discover_loads(self):
        self.write("test_b.py", PASSING)
        self.write("test_a.py", PASSING)
        self.write("sub/__init__.py", "")
        self.write("sub/test_c.py", PASSING)
        self.write("loose/test_d.py", PASSING)  # no __init__.py: discover skips it
        self.write("helper.py", PASSING)  # doesn't match the pattern
        self.write("test-e.py", PASSING)  # not a module name
        out = self.run_runner()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.ran(out), ["sub.test_c", "test_a", "test_b"])
        serial = subprocess.run([sys.executable, "-m", "unittest", "discover", "-v", "-s",
                                 "tests", "-t", "tests", "-p", "test_*.py"],
                                cwd=self.root, capture_output=True, text=True)
        # `test_one (test_a.T)`, or from Python 3.11 `test_one (test_a.T.test_one)`
        discovered = sorted(re.findall(r"^test_one \(([\w.]+)\.T(?:\.test_one)?\)",
                                       serial.stderr, re.M))
        self.assertEqual(self.ran(out), discovered)

    def test_given_modules_only_those_run(self):
        for name in ("test_a", "test_b", "test_c"):
            self.write(f"{name}.py", PASSING)
        out = self.run_runner("test_c", "test_a")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.ran(out), ["test_a", "test_c"])

    def test_a_given_module_discovery_does_not_find_cannot_run(self):
        self.write("test_a.py", PASSING)
        self.write("helper.py", PASSING)
        out = self.run_runner("helper")
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        self.assertIn("not a test module in tests: helper", out.stderr)
        self.assertEqual(self.ran(out), [])

    def test_the_pattern_is_the_steps(self):
        self.write("test_a.py", PASSING)
        self.write("testb.py", PASSING)
        self.assertEqual(self.ran(self.run_runner(pattern="test*.py")), ["test_a", "testb"])
        self.assertEqual(self.ran(self.run_runner()), ["test_a"])

    def test_a_module_that_skips_itself_on_import_passes_as_discover_skips_it(self):
        self.write("test_a.py", "import unittest\nraise unittest.SkipTest('no tool')\n")
        out = self.run_runner()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.ran(out), ["test_a"])

    def test_a_package_with_load_tests_runs_as_one_module(self):
        self.write("pkg/__init__.py", textwrap.dedent("""\
            import os


            def load_tests(loader, tests, pattern):
                here = os.path.dirname(__file__)
                tests.addTests(loader.discover(here, pattern, os.path.dirname(here)))
                return tests
            """))
        self.write("pkg/test_x.py", PASSING)
        self.write("pkg/test_y.py", PASSING.replace("pass", "self.fail('y ran')"))
        out = self.run_runner()
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertEqual(self.ran(out), ["pkg"])
        self.assertIn("y ran", out.stdout)

    def test_a_package_whose_load_tests_discovers_its_own_folder_passes_as_serially(self):
        # The standard idiom: discover from the package's folder, which needs the
        # loader's top-level folder to be the tests folder for the relative import.
        self.write("lpkg/__init__.py", textwrap.dedent("""\
            import os


            def load_tests(loader, tests, pattern):
                return loader.discover(start_dir=os.path.dirname(__file__), pattern=pattern)
            """))
        self.write("lpkg/helper2.py", "")
        self.write("lpkg/test_in.py", "from . import helper2  # noqa: F401\n" + PASSING)
        serial = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                                 "-t", "tests", "-p", "test_*.py"],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(serial.returncode, 0, serial.stderr)
        self.assertIn("Ran 1 test in", serial.stderr)
        out = self.run_runner()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.ran(out), ["lpkg"])
        self.assertIn("Ran 1 test in", out.stdout)


class Parallel(Sandbox):
    def test_at_most_four_modules_run_at_once_and_more_than_one_does(self):
        record = self.root / "record"
        for i in range(7):
            self.write(f"test_{i}.py", sleeper(0.6, record=True))
        out = self.run_runner(env={"RECORD": str(record)})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        spans = [tuple(map(float, line.split())) for line in record.read_text().splitlines()]
        self.assertEqual(len(spans), 7)
        most = max(sum(s <= t < e for s, e in spans) for t, _ in spans)
        self.assertLessEqual(most, 4)
        self.assertGreater(most, 1)

    def test_each_modules_output_is_printed_whole_in_module_order(self):
        # test_a ends last and test_c first, all printing at once
        for name, seconds in (("test_c", 0), ("test_a", 0.8), ("test_b", 0.4)):
            self.write(f"{name}.py", sleeper(seconds, lines=30))
        out = self.run_runner()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        lines = [line for line in out.stdout.splitlines() if " line " in line]
        self.assertEqual(lines, [f"{name} line {i}" for name in ("test_a", "test_b", "test_c")
                                 for i in range(30)])
        self.assertEqual(self.ran(out), ["test_a", "test_b", "test_c"])

    def test_two_runs_at_once_in_different_folders_do_not_interfere(self):
        other = Sandbox("setUp")
        other.setUp()
        self.addCleanup(other.doCleanups)
        for box, tag in ((self, "one"), (other, "two")):
            for i in range(3):
                box.write(f"test_{tag}_{i}.py", sleeper(0.3, lines=3))
        procs = [subprocess.Popen(command([RUNNER, "tests", "test_*.py"]), cwd=box.root,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for box in (self, other)]
        outs = [p.communicate(timeout=120) for p in procs]
        for proc, (stdout, stderr), tag in zip(procs, outs, ("one", "two")):
            self.assertEqual(proc.returncode, 0, stdout + stderr)
            self.assertEqual(re.findall(r"^\[([\w.]+)\] ok", stdout, re.M),
                             [f"test_{tag}_{i}" for i in range(3)])


class Failing(Sandbox):
    """Every kind of failing module fails the run, exit 1, and is named at the end."""

    def assertFailsNaming(self, *names):
        out = self.run_runner()
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        last = out.stderr.strip().splitlines()[-1]
        self.assertIn(f"modules failed: {', '.join(names)}", last)
        for name in names:
            self.assertRegex(out.stdout, rf"(?m)^\[{name}\] FAILED")
        return out

    def test_a_failing_test(self):
        self.write("test_a.py", PASSING)
        self.write("test_b.py", PASSING.replace("pass", "self.assertEqual(1, 2)"))
        self.assertIn("AssertionError", self.assertFailsNaming("test_b").stdout)

    def test_an_erroring_test(self):
        self.write("test_a.py", PASSING.replace("pass", "raise KeyError('boom')"))
        self.assertIn("KeyError: 'boom'", self.assertFailsNaming("test_a").stdout)

    def test_a_crashing_module(self):
        self.write("test_a.py", PASSING.replace("pass", "import os; os._exit(0)"))
        self.write("test_b.py", PASSING.replace("pass", "import os; os.abort()"))
        out = self.assertFailsNaming("test_a", "test_b")
        self.assertIn("[test_a] FAILED (ended before reporting its result", out.stdout)
        if os.name != "nt":  # Windows has no signals: abort() exits 3 there
            self.assertIn("[test_b] FAILED (killed by signal 6", out.stdout)

    def test_a_module_that_cannot_be_imported(self):
        self.write("test_a.py", "import no_such_module_anywhere\n" + PASSING)
        out = self.assertFailsNaming("test_a")
        self.assertIn("No module named 'no_such_module_anywhere'", out.stdout)

    def test_a_module_that_loads_fewer_tests_than_discovery_found(self):
        # It has its test only the first time it is imported: in discovery.
        self.write("test_a.py", textwrap.dedent("""\
            import os, unittest
            MARK = os.path.join(os.path.dirname(__file__), "imported")
            if not os.path.exists(MARK):
                open(MARK, "w").close()

                class T(unittest.TestCase):
                    def test_one(self):
                        pass
            """))
        out = self.assertFailsNaming("test_a")
        self.assertIn("test_a: loaded 0 tests; discovery found 1", out.stdout)

    def test_every_failing_module_is_named(self):
        for name in ("test_a", "test_c"):
            self.write(f"{name}.py", PASSING.replace("pass", "self.fail()"))
        self.write("test_b.py", PASSING)
        self.assertFailsNaming("test_a", "test_c")


class LikeTheSerialStep(Sandbox):
    def serial(self):
        return subprocess.run([sys.executable, "-m", "unittest", "discover", "-q", "-s",
                               "tests", "-t", "tests", "-p", "test_*.py"],
                              cwd=self.root, capture_output=True, text=True)

    def test_a_folder_with_no_test_modules_passes(self):
        self.write("helper.py", PASSING)
        self.assertEqual(self.serial().returncode, 0)
        out = self.run_runner()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.ran(out), [])

    def test_a_single_module_exits_as_the_serial_step_did_with_its_output(self):
        for body, code in (("pass", 0), ("self.fail('single broke')", 1)):
            with self.subTest(code=code):
                self.write("test_a.py", PASSING.replace("pass", body))
                self.assertEqual(self.serial().returncode, code)
                out = self.run_runner()
                self.assertEqual(out.returncode, code, out.stdout + out.stderr)
                self.assertIn("Ran 1 test in", out.stdout)
                if code:
                    self.assertIn("single broke", out.stdout)


def alive(pid):
    """Whether process pid still exists, waiting up to 5 s for it to go."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        time.sleep(0.05)
    return True


@unittest.skipIf(os.name == "nt", "POSIX process groups and signals")
class Processes(Sandbox):
    def test_a_child_left_holding_the_output_does_not_hang_the_run(self):
        pid = self.root / "pid"
        self.write("test_a.py", PASSING.replace("pass", textwrap.dedent(f"""\
            import subprocess
                    child = subprocess.Popen(["sleep", "600"])
                    open({str(pid)!r}, "w").write(str(child.pid))""")))
        started = time.monotonic()
        out = self.run_runner(timeout=60)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertLess(time.monotonic() - started, 30)
        self.assertFalse(alive(int(pid.read_text())), "the leftover sleep still runs")

    def test_a_closed_reader_ends_the_run_without_a_traceback(self):
        for i in range(3):
            self.write(f"test_{i}.py", sleeper(0, lines=200))
        out = subprocess.run(["sh", "-c", f"'{RUNNER}' tests 'test_*.py' | head -n 1"],
                             cwd=self.root, capture_output=True, text=True, timeout=120)
        self.assertRegex(out.stdout, r"\A\[test_0\] ok \(\d+s\)\n\Z")
        self.assertNotIn("Traceback", out.stderr)
        self.assertNotIn("Error", out.stderr)

    def test_ctrl_c_stops_every_module_and_fails(self):
        pids = self.root / "pids"
        pids.mkdir()
        for i in range(4):
            self.write(f"test_{i}.py", PASSING.replace("pass", textwrap.dedent(f"""\
                import os, time
                        open(os.path.join({str(pids)!r}, str(os.getpid())), "w").close()
                        time.sleep(600)""")))
        proc = subprocess.Popen([str(RUNNER), "tests", "test_*.py"], cwd=self.root,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                start_new_session=True)
        self.addCleanup(proc.kill)
        deadline = time.monotonic() + 60
        while len(list(pids.iterdir())) < 4:
            self.assertLess(time.monotonic(), deadline, "the modules never started")
            time.sleep(0.05)
        os.killpg(proc.pid, signal.SIGINT)
        _, stderr = proc.communicate(timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        self.assertNotIn("Traceback", stderr)
        for pid in pids.iterdir():
            self.assertFalse(alive(int(pid.name)), f"module process {pid.name} still runs")


class Steps(CheckDCase, unittest.TestCase):
    """The test steps run their folders through the runner."""

    def test_12_script_tests_runs_scripts_tests_through_the_runner(self):
        self.write("scripts/tests/test_x.py", PASSING.replace("pass", "self.fail()"))
        self.write("scripts/tests/test_y.py", PASSING)
        out = self.run_step(step="12-script-tests")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("[test_x] FAILED", out.stdout)
        self.assertIn("[test_y] ok", out.stdout)

    def test_12_script_tests_passes_without_scripts_tests(self):
        out = self.run_step(step="12-script-tests")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_10_hook_tests_runs_the_hooks_tests_through_the_runner(self):
        self.write(".claude/hooks/tests/test_x.py", PASSING)
        self.write(".claude/hooks/tests/helper.py", PASSING.replace("pass", "self.fail()"))
        out = self.run_step(step="10-hook-tests")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertRegex(out.stdout, r"\A\[test_x\] ok ")


class PicksSandbox(Sandbox):
    """Test modules tests/test_a, test_b and sub.test_s, a helper tests/helper.py, and
    more/tests/test_c; changed() writes a file of changed paths."""

    def setUp(self):
        super().setUp()
        for name in ("test_a.py", "test_b.py", "sub/__init__.py", "sub/test_s.py"):
            self.write(name, "" if name.endswith("__init__.py") else PASSING)
        self.write("helper.py", "X = 1\n")
        (self.root / "more/tests").mkdir(parents=True)
        (self.root / "more/tests/test_c.py").write_text(PASSING)

    def changed(self, *paths):
        file = self.root / "changed"
        file.write_bytes(b"".join(p.encode() + b"\0" for p in paths))
        return {"STARTER_CHANGED_PATHS": str(file)}

    def picks(self, *paths):
        out = subprocess.run(command([RUNNER, "--picks", self.changed(*paths)[
            "STARTER_CHANGED_PATHS"]]), cwd=self.root, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()


class TicketBranchPicks(PicksSandbox):
    """#203: with STARTER_CHANGED_PATHS naming a file of NUL-separated changed paths and
    no modules given, the runner runs only the picked modules of its folder; `--picks
    <file>` prints the line scripts/check shows."""

    def test_the_picks_line(self):
        cases = [
            (("tests/test_a.py",), "tests: test_a"),
            (("tests/test_a.py", "tests/test_a.py", "README.md"), "tests: test_a"),
            (("tests/sub/test_s.py", "more/tests/test_c.py", "docs/x.md"),
             "more/tests: test_c; tests: sub.test_s"),
            (("README.md", "docs/agents/x.md"), "none"),
            (("tests/test_a.py", "lib.py"), "all"),
            (("tests/helper.py",), "all"),
            (("scripts/tool",), "all"),
            (("tests/fixtures/data.json",), "all"),
            (("test_x.py",), "all"),  # under no folder named tests
            (("scripts/check.d/test_step",), "all"),
            (("docs/agents/triage-labels.md",), "all"),  # not a doc: workflow.is_doc
        ]
        for paths, line in cases:
            with self.subTest(paths=paths):
                self.assertEqual(self.picks(*paths), line)

    def test_a_changed_test_module_runs_alone_in_its_folder(self):
        out = self.run_runner(env=self.changed("tests/test_a.py"))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.ran(out), ["test_a"])
        out = self.run_runner(folder="more/tests", env=self.changed("tests/test_a.py"))
        self.assertEqual((out.returncode, self.ran(out)), (0, []), out.stdout)
        self.assertIn("no test module in more/tests changed", out.stdout)

    def test_a_changed_module_in_a_subpackage_runs_by_its_dotted_name(self):
        out = self.run_runner(env=self.changed("tests/sub/test_s.py", "tests/test_b.py"))
        self.assertEqual(self.ran(out), ["sub.test_s", "test_b"], out.stdout)

    def test_any_other_change_runs_every_module(self):
        for path in ("lib.py", "tests/helper.py", "scripts/check.d/10-x"):
            with self.subTest(path):
                out = self.run_runner(env=self.changed("tests/test_a.py", path))
                self.assertEqual(self.ran(out), ["sub.test_s", "test_a", "test_b"])

    def test_docs_alone_run_nothing(self):
        out = self.run_runner(env=self.changed("README.md"))
        self.assertEqual((out.returncode, self.ran(out)), (0, []), out.stdout)

    def test_a_deleted_module_runs_nothing(self):
        out = self.run_runner(env=self.changed("tests/test_gone.py"))
        self.assertEqual((out.returncode, self.ran(out)), (0, []), out.stdout)

    def test_a_changed_test_shaped_file_discovery_does_not_load_runs_every_module(self):
        # test_*.py discovery doesn't load testdata.py (the pattern) or a module in a
        # folder that is no package.
        self.write("testdata.py", "X = 1\n")
        self.write("plain/test_p.py", PASSING)
        for path in ("tests/testdata.py", "tests/plain/test_p.py"):
            with self.subTest(path):
                out = self.run_runner(env=self.changed(path))
                self.assertEqual(self.ran(out), ["sub.test_s", "test_a", "test_b"])
                self.assertIn("not a test module discovery loads", out.stdout)

    def test_an_unreadable_file_runs_every_module(self):
        out = self.run_runner(env={"STARTER_CHANGED_PATHS": str(self.root / "nowhere")})
        self.assertEqual(self.ran(out), ["sub.test_s", "test_a", "test_b"])
        self.assertIn("can't read STARTER_CHANGED_PATHS", out.stdout)

    def test_given_modules_win_over_the_changed_paths(self):
        out = self.run_runner("test_b", env=self.changed("tests/test_a.py"))
        self.assertEqual(self.ran(out), ["test_b"])

    def test_a_failing_picked_module_fails_and_is_named(self):
        self.write("test_a.py", PASSING.replace("pass", "self.fail()"))
        out = self.run_runner(env=self.changed("tests/test_a.py"))
        self.assertEqual(out.returncode, 1)
        self.assertIn("1 of 1 modules failed: test_a", out.stderr)

    def test_module_processes_never_see_the_variable(self):
        self.write("test_a.py", "import os, unittest\n\n\nclass T(unittest.TestCase):\n"
                   "    def test_env(self):\n"
                   "        self.assertNotIn('STARTER_CHANGED_PATHS', os.environ)\n")
        out = self.run_runner(env=self.changed("tests/test_a.py"))
        self.assertEqual((out.returncode, self.ran(out)), (0, ["test_a"]), out.stdout)


class PicksMatchTheRun(PicksSandbox):
    """Review of #199, items 7 and 28: `--picks` names exactly the modules the runner
    then runs in each folder, whether the folder is given relative or absolute."""

    FOLDERS = ("tests", "more/tests")
    PATHS = ("tests/test_a.py", "tests/test_b.py", "tests/sub/test_s.py",
             "more/tests/test_c.py", "README.md", "docs/x.md")

    def named(self, line, folder):
        """The modules the picks line names for folder; None for `all`."""
        if line == "all":
            return None
        for part in ("" if line == "none" else line).split("; "):
            if part.startswith(folder + ": "):
                return part[len(folder) + 2:].split()
        return []

    def test_the_picks_line_names_what_each_folder_runs(self):
        # Over the kind: generated sets of changed test modules and docs, each folder
        # run by a relative and an absolute path.
        rng = random.Random(199)
        cases = [rng.sample(self.PATHS, rng.randint(1, len(self.PATHS))) for _ in range(6)]
        cases.append(["tests/test_a.py", "lib.py"])  # any other path: every module
        for paths in cases:
            line = self.picks(*paths)
            for folder in self.FOLDERS:
                for given in (folder, str(self.root / folder)):
                    with self.subTest(paths=paths, folder=given):
                        out = self.run_runner(folder=given, env=self.changed(*paths))
                        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                        expected = self.named(line, folder)
                        if expected is None:
                            every = (["sub.test_s", "test_a", "test_b"] if folder == "tests"
                                     else ["test_c"])
                            self.assertEqual(self.ran(out), every)
                        else:
                            self.assertEqual(self.ran(out), sorted(expected))

    def test_a_changed_module_runs_with_the_folder_given_either_way(self):
        for given in ("tests", str(self.root / "tests"), "./tests", "tests/"):
            with self.subTest(given):
                out = self.run_runner(folder=given, env=self.changed("tests/test_a.py"))
                self.assertEqual((out.returncode, self.ran(out)), (0, ["test_a"]), out.stdout)


class OutputOrder(Sandbox):
    """Review of #199, item 25: a module's output reads in the order it was written."""

    def test_a_tests_print_comes_before_its_modules_summary(self):
        self.write("test_a.py", PASSING.replace("pass", "print('printed by the test')"))
        out = self.run_runner()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertLess(out.stdout.index("printed by the test"), out.stdout.index("Ran 1 test"))


def gone(pid):
    """Whether process pid has exited, waiting up to 5 s (a zombie counts as gone)."""
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except OSError:
            return True
        if state == "Z":
            return True
        time.sleep(0.05)
    return False


@unittest.skipUnless(Path("/proc").is_dir(), "reads /proc to see the processes")
class DieWithTheRunner(Sandbox):
    """Review of #199, items 12 and 13: no module process, nor a child it started,
    outlives the runner however it dies; Ctrl-C and SIGTERM still end with 130 and one
    "interrupted" line; a second signal can't cut the cleanup short."""

    def start(self, modules=2):
        """The runner on `modules` modules, each recording its pid and its child's in
        pids/ and sleeping; returns the runner and, once all have started, the pids."""
        pids = self.root / "pids"
        pids.mkdir()
        for i in range(modules):
            self.write(f"test_{i}.py", PASSING.replace("pass", textwrap.dedent(f"""\
                import os, subprocess, time
                        child = subprocess.Popen(["sleep", "600"])
                        for pid in (os.getpid(), child.pid):
                            open(os.path.join({str(pids)!r}, str(pid)), "w").close()
                        time.sleep(600)""")))
        proc = subprocess.Popen([str(RUNNER), "tests", "test_*.py"], cwd=self.root,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                start_new_session=True)
        self.addCleanup(proc.kill)
        deadline = time.monotonic() + 60
        while len(list(pids.iterdir())) < 2 * modules:
            self.assertLess(time.monotonic(), deadline, "the modules never started")
            time.sleep(0.05)
        found = [int(p.name) for p in pids.iterdir()]
        self.addCleanup(self.kill_left, found)
        return proc, found

    def kill_left(self, pids):
        for pid in pids:
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGKILL)

    def test_a_sigkilled_runner_leaves_no_module_or_child_running(self):
        proc, pids = self.start()
        os.kill(proc.pid, signal.SIGKILL)
        proc.communicate(timeout=30)
        for pid in pids:
            self.assertTrue(gone(pid), f"process {pid} outlived the runner")

    def test_ctrl_c_and_sigterm_end_with_130_and_one_interrupted_line(self):
        for signum in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal.Signals(signum).name):
                remove_tree(self.root / "pids")
                proc, pids = self.start()
                os.killpg(proc.pid, signum)
                _, stderr = proc.communicate(timeout=30)
                self.assertEqual(proc.returncode, 130, stderr)
                self.assertEqual(stderr.count("interrupted"), 1, stderr)
                for pid in pids:
                    self.assertTrue(gone(pid), f"process {pid} still runs")


sys.path.insert(0, str(RUNNER.parent))
import parallel_tests  # noqa: E402


@unittest.skipIf(os.name == "nt", "POSIX signals")
class CleanupUnderSignals(unittest.TestCase):
    """Review of #199, item 13: each module started gets kill_tree and a wait exactly
    once, with a further Ctrl-C arriving during every kill."""

    def test_every_module_is_stopped_once_however_many_signals_arrive(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, tmp)
        started, killed = [], []

        class Recorded(parallel_tests.Module):
            def __init__(self, *args):
                super().__init__(*args)
                started.append(self)
                self_test.addCleanup(lambda p=self.proc: (p.poll() is None and p.kill(),
                                                          p.wait()))

        self_test = self
        real_kill = parallel_tests.workflow.kill_tree

        def kill(proc):
            killed.append(proc)
            os.kill(os.getpid(), signal.SIGINT)  # another Ctrl-C, mid-cleanup
            real_kill(proc)

        jobs = [(f"m{i}", [sys.executable, "-c", "import time; time.sleep(600)"],
                 str(tmp / f"{i}.out"), None) for i in range(3)]
        timer = threading.Timer(1.0, os.kill, (os.getpid(), signal.SIGINT))
        with mock.patch.object(parallel_tests, "Module", Recorded), \
                mock.patch.object(parallel_tests.workflow, "kill_tree", kill):
            timer.start()
            with self.assertRaises(KeyboardInterrupt):
                parallel_tests.run_all(jobs)
        timer.join()
        self.assertEqual(len(started), 3)
        self.assertEqual(sorted(p.pid for p in killed), sorted(m.proc.pid for m in started))
        for module in started:
            self.assertIsNotNone(module.proc.returncode, f"{module.name} was never waited on")
        self.assertIs(signal.getsignal(signal.SIGINT), signal.default_int_handler)


if __name__ == "__main__":
    unittest.main()
