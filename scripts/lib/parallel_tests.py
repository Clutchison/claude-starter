#!/usr/bin/env python3
"""Run a tests folder's test modules in parallel: the shared runner of the
check steps that run Python tests (10-hook-tests, 12-script-tests and any
project step like them).

    scripts/lib/parallel_tests.py <folder> <pattern> [<module> ...]

It runs exactly the modules `python3 -m unittest discover -s <folder> -t
<folder> -p <pattern>` would load, as discover names them (`test_x`, or
`pkg.test_y` in a subpackage); with modules given, only those, each of which
must be one discovery finds. Run it from the directory the serial step ran
in: each module runs there, in its own `python3` process with
PYTHONDONTWRITEBYTECODE=1 and <folder> first on its path, as discover imports
it. At most WORKERS modules run at once; no setting changes that.

Each module's output (stdout and stderr together) goes to a file in a fresh
temp folder, never a fixed path, and is printed whole once the module ends,
under a line `[<module>] ok (<n>s)` or `[<module>] FAILED (<why>, <n>s)`, in
module order (sorted by name): two modules' outputs never interleave. The
runner waits for each module's own process, never for its output to close,
then kills what is left of its process tree (workflow.kill_tree), so a child
a module leaves running can't hang the step.

A module fails when its tests fail or error, it can't be imported, its
process dies or exits nonzero, it ends before reporting its result (an
os._exit in a test), or it loads fewer tests than discovery found in it.
A module that raises unittest.SkipTest as it is imported is skipped, as
discover skips it. A package whose __init__ defines load_tests runs as one
module, as discover hands that package's whole tree to its load_tests.

Exits 0 when every module passed (a folder with no test modules passes), 1
naming every failing module at the end, 2 when it can't run (no such folder,
an unknown module, discovery itself dying), and 130 on Ctrl-C or SIGTERM,
after killing every module still running. Once its reader is gone (`| head`)
its output goes nowhere and it runs on to its exit code, with no traceback."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True  # no __pycache__ beside .claude/hooks/*.py
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "..", ".claude", "hooks"))
import workflow  # noqa: E402

# Module processes running at once: the machine rule of at most 4 test workers,
# since up to four agents share one machine.
WORKERS = 4
# Seconds between looks at the running module processes.
POLL = 0.05

# Run in its own process, with argv <folder> <pattern> <out>: discover the way
# `unittest discover` does, recording each module it loads (or fails to import,
# or skips) with its test count, as JSON to <out>.
DISCOVER = r"""
import json, sys, unittest
folder, pattern, out = sys.argv[1:]
found, packages = {}, set()

class Recording(unittest.TestLoader):
    def loadTestsFromModule(self, module, *args, **kwargs):
        suite = super().loadTestsFromModule(module, *args, **kwargs)
        if hasattr(module, "__path__"):
            if getattr(module, "load_tests", None) is not None:
                packages.add(module.__name__)
            elif not suite.countTestCases():
                return suite
        found[module.__name__] = suite.countTestCases()
        return suite

def walk(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            walk(test)
        elif type(test).__name__ in ("_FailedTest", "ModuleSkipped"):
            found.setdefault(test._testMethodName, 1)

walk(Recording().discover(folder, pattern, folder))
for name in list(found):
    if any(name.startswith(p + ".") for p in packages):
        del found[name]
with open(out, "w") as f:
    json.dump(found, f)
"""

# Run in its own process, with argv <folder> <pattern> <module> <count>
# <result>: import the module as discover does, load its tests, and run them as
# `python3 -m unittest -q` would; exit 1 when it loads fewer than <count>. Only
# once its tests have all run does it write `ok` or `failed` to the file
# <result>, so a module that exits early (os._exit, sys.exit in a test) fails.
MODULE = r"""
import importlib, os, sys, traceback, unittest
folder, pattern, name, count, result = sys.argv[1:]
sys.path.insert(0, folder)

def report(ok):
    with open(result, "w") as f:
        f.write("ok" if ok else "failed")
    sys.exit(0 if ok else 1)

try:
    module = importlib.import_module(name)
except unittest.SkipTest as e:
    print(f"{name}: skipped: {e}")
    report(True)
except BaseException:
    traceback.print_exc()
    report(False)
loader = unittest.TestLoader()
# discover's top-level folder, which a package's load_tests calling
# loader.discover() with no top_level_dir relies on: unittest keeps it only here.
loader._top_level_dir = os.path.abspath(folder)
suite = loader.loadTestsFromModule(module, pattern=pattern)
if suite.countTestCases() < int(count):
    print(f"{name}: loaded {suite.countTestCases()} tests; discovery found {count}")
    report(False)
runner = unittest.TextTestRunner(verbosity=0,
                                 warnings=None if sys.warnoptions else "default")
report(runner.run(suite).wasSuccessful())
"""


class Interrupted(Exception):
    """SIGTERM arrived: stop as for Ctrl-C."""


def _terminated(_signum, _frame):
    raise Interrupted


def say(text, err=False):
    """text on stdout (stderr with err); once its reader is gone, nowhere."""
    stream = sys.stderr if err else sys.stdout
    with workflow.muting(stream):
        stream.write(text)
        stream.flush()


class Module:
    """One module's process, its output file and its start time."""

    def __init__(self, name, argv, out, result=None):
        self.name, self.out, self.result = name, out, result
        self.started = time.monotonic()
        with open(out, "wb") as f:
            self.proc = subprocess.Popen(
                argv, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
                start_new_session=True)
        self.seconds = None

    def done(self):
        """Whether the process has exited; once it has, what it left is killed."""
        if self.proc.poll() is None:
            return False
        if self.seconds is None:
            self.seconds = round(time.monotonic() - self.started)
            self.stop()
        return True

    def stop(self):
        """Kill the process and everything it started, and reap it."""
        try:
            workflow.kill_tree(self.proc)
        except OSError:
            pass  # the whole group has already exited
        self.proc.wait()

    def output(self):
        with open(self.out, "rb") as f:
            return f.read().decode("utf-8", "replace")


def wait(module):
    """Wait for module's process to end; Ctrl-C or SIGTERM stops it first."""
    try:
        while not module.done():
            time.sleep(POLL)
    finally:
        if module.seconds is None:
            module.stop()


def state(module):
    """`ok (<n>s)` or `FAILED (<why>, <n>s)`, and whether it failed: a module
    with a result file passes only when it exited 0 having written `ok` there."""
    code = module.proc.returncode
    if code < 0:
        why = f"killed by signal {-code}"
    elif code > 0:
        why = f"exit {code}"
    elif module.result is not None and read(module.result) != "ok":
        why = "ended before reporting its result"
    else:
        return f"ok ({module.seconds}s)", False
    return f"FAILED ({why}, {module.seconds}s)", True


def read(path):
    """The text of the file at path, or None when there is none."""
    try:
        with open(path) as f:
            return f.read()
    except FileNotFoundError:
        return None


def run_all(jobs):
    """Run jobs, (name, argv, out, result) sorted by name, at most WORKERS at once;
    print each one's output whole, in that order, as soon as it and every
    earlier one have ended. Returns the names that failed."""
    pending, running, finished, failed = list(jobs), [], {}, []
    order = [job[0] for job in jobs]
    try:
        while pending or running:
            while pending and len(running) < WORKERS:
                running.append(Module(*pending.pop(0)))
            for module in [m for m in running if m.done()]:
                running.remove(module)
                finished[module.name] = module
            while order and order[0] in finished:
                module = finished.pop(order.pop(0))
                line, bad = state(module)
                if bad:
                    failed.append(module.name)
                text = module.output()
                if text and not text.endswith("\n"):
                    text += "\n"
                say(f"[{module.name}] {line}\n{text}")
            if running:
                time.sleep(POLL)
    finally:
        for module in running:
            module.stop()
    return failed


def main(argv):
    if len(argv) < 2:
        say("usage: parallel_tests.py <folder> <pattern> [<module> ...]\n", err=True)
        return 2
    folder, pattern, wanted = argv[0], argv[1], argv[2:]
    if not os.path.isdir(folder):
        say(f"parallel_tests: no such folder: {folder}\n", err=True)
        return 2
    signal.signal(signal.SIGTERM, _terminated)
    tmp = tempfile.mkdtemp(prefix="parallel-tests-")
    try:
        return run(folder, pattern, wanted, tmp)
    except (KeyboardInterrupt, Interrupted):
        say("parallel_tests: interrupted; every module process stopped\n", err=True)
        return 130
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # on Windows a leftover may hold a file


def run(folder, pattern, wanted, tmp):
    """main()'s work, its files in the folder tmp."""
    found = os.path.join(tmp, "found.json")
    discovery = Module("discovery", [sys.executable, "-c", DISCOVER, folder, pattern, found],
                       os.path.join(tmp, "discovery.out"))
    wait(discovery)
    if state(discovery)[1] or not os.path.exists(found):
        say(discovery.output(), err=True)
        say(f"parallel_tests: discovering the tests in {folder} failed\n", err=True)
        return 2
    with open(found) as f:
        counts = json.load(f)
    unknown = [m for m in wanted if m not in counts]
    if unknown:
        say(f"parallel_tests: not a test module in {folder}: {', '.join(unknown)}\n",
            err=True)
        return 2
    names = sorted(set(wanted) if wanted else counts)
    jobs = []
    for i, name in enumerate(names):
        out, result = (os.path.join(tmp, f"{i}.{kind}") for kind in ("out", "result"))
        jobs.append((name, [sys.executable, "-c", MODULE, folder, pattern, name,
                            str(counts[name]), result], out, result))
    failed = run_all(jobs)
    if failed:
        say(f"parallel_tests: {len(failed)} of {len(names)} modules failed: "
            f"{', '.join(failed)}\n", err=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
