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
PYTHONDONTWRITEBYTECODE=1, PYTHONUNBUFFERED=1 (so its output reads in the order
it was written) and <folder> first on its path, as discover imports it.
<folder> may be relative to that directory or absolute. At most WORKERS
modules run at once; no setting changes that.

Each module's output (stdout and stderr together) goes to a file in a fresh
temp folder, never a fixed path, and is printed whole once the module ends,
under a line `[<module>] ok (<n>s)` or `[<module>] FAILED (<why>, <n>s)`, in
module order (sorted by name): two modules' outputs never interleave. The
runner waits for each module's own process, never for its output to close,
then kills what is left of its process tree (workflow.kill_tree), so a child
a module leaves running can't hang the step. On POSIX each module process
also dies with the runner, its children with it, however the runner dies
(SIGKILL included): WATCH, below.

A module fails when its tests fail or error, it can't be imported, its
process dies or exits nonzero, it ends before reporting its result (an
os._exit in a test), or it loads fewer tests than discovery found in it.
A module that raises unittest.SkipTest as it is imported is skipped, as
discover skips it. A package whose __init__ defines load_tests runs as one
module, as discover hands that package's whole tree to its load_tests.

In a ticket-branch run (scripts/check --ticket-branch) the environment
variable STARTER_CHANGED_PATHS names a file of the NUL-separated paths that
differ from the spec branch, and with no modules given the runner runs only
the modules picked from them (pick(), below); `parallel_tests.py --picks
<file>` prints the line scripts/check shows before the steps. A file it can't
read means every module runs, and so does a changed file under <folder> that
looks like a test module but that discovery doesn't load. Module processes
never see the variable, so a test that runs a check of its own picks nothing.

Exits 0 when every module passed (a folder with no test modules passes), 1
naming every failing module at the end, 2 when it can't run (no such folder,
an unknown module, discovery itself dying), and 130 on Ctrl-C or SIGTERM,
after killing every module still running (a second Ctrl-C or SIGTERM during
that cleanup is ignored, so it stops every one). Once its reader is gone (`| head`)
its output goes nowhere and it runs on to its exit code, with no traceback."""
import fnmatch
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

# The variable naming a ticket-branch run's file of changed paths.
CHANGED_PATHS = "STARTER_CHANGED_PATHS"
# Module processes running at once: the machine rule of at most 4 test workers,
# since up to four agents share one machine.
WORKERS = 4
# Seconds between looks at the running module processes.
POLL = 0.05

# Prefixed to DISCOVER and MODULE, whose last argv entry is the runner's pid: a
# daemon thread that, once the process's parent is no longer the runner (the
# runner died, even by SIGKILL, and the process was reparented), kills the
# process's own group, its children with it. Each module process leads its own
# group (start_new_session), so a signal to the runner's group never reaches it;
# this is how it dies with the runner, within the 0.2 s between its looks.
# POSIX only: Windows has no killpg.
WATCH = r"""
import os, signal, sys, threading, time
_runner = int(sys.argv.pop())

def _watch():
    while os.getppid() == _runner:
        time.sleep(0.2)
    os.killpg(os.getpgrp(), signal.SIGKILL)

if hasattr(os, "killpg"):
    threading.Thread(target=_watch, daemon=True).start()
"""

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


def script(code):
    """argv that runs code (DISCOVER or MODULE) under WATCH in a new python3."""
    return [sys.executable, "-c", WATCH + code]


class Module:
    """One module's process, its output file and its start time. argv's last
    entry, the runner's pid, is added here (WATCH reads it)."""

    def __init__(self, name, argv, out, result=None):
        self.name, self.out, self.result = name, out, result
        self.started = time.monotonic()
        with open(out, "wb") as f:
            self.proc = subprocess.Popen(
                [*argv, str(os.getpid())], stdin=subprocess.DEVNULL, stdout=f,
                stderr=subprocess.STDOUT,
                env={**{k: v for k, v in os.environ.items() if k != CHANGED_PATHS},
                     "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1"},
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


def stop_all(modules):
    """Stop each module (kill_tree, then a wait), once each, with Ctrl-C and SIGTERM
    ignored until every one is stopped, so a second signal can't cut the cleanup
    short and orphan the rest; then the handlers are put back."""
    held = {s: signal.signal(s, signal.SIG_IGN) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        for module in modules:
            module.stop()
    finally:
        for s, handler in held.items():
            signal.signal(s, handler)


def wait(module):
    """Wait for module's process to end; Ctrl-C or SIGTERM stops it first."""
    try:
        while not module.done():
            time.sleep(POLL)
    finally:
        if module.seconds is None:
            stop_all([module])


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
        stop_all(running)
    return failed


def changed(file):
    """The paths in the NUL-separated file, as git printed them."""
    with open(file, "rb") as f:
        return [os.fsdecode(p) for p in f.read().split(b"\0") if p]


def test_folder(path):
    """The folder path is a test module of, or None: a `.py` file whose name
    starts with `test` is one of the nearest folder above it named `tests`."""
    parts = path.split("/")
    if not (fnmatch.fnmatchcase(parts[-1], "test*.py") and "tests" in parts[:-1]):
        return None
    return "/".join(parts[:len(parts) - 1 - parts[:-1][::-1].index("tests")])


# The picking rule. Tests reach the code they test through paths and subprocesses
# as often as through imports, so no import scan can say which modules a change
# affects: when every changed path is a test module (in any test folder) or a doc
# (workflow.is_doc), each test folder runs just its own changed test modules, or
# none; any other changed path (a script, a step, a hook, a library module, a test
# helper, a fixture) runs every test folder in full. A test module is told by its
# path alone (test_folder()): a `test*.py` file under a folder named `tests`.
#
# What the changed paths leave out, each covered by the squash's full check and
# by CI, which run every step and every module:
# - the modules that import a changed test module: a shared base or helper named
#   like a test module (`tests/test_base.py`) is taken as one, so changing it runs
#   it alone (when discovery loads it), not the modules built on it;
# - files outside the checkout, such as a step's `# reads: outside` file (the
#   user layer's CLAUDE.md) and anything under $HOME;
# - environment variables (CI, PATH, a tool's settings);
# - tool versions: python3, git, shellcheck and uvx's pinned tools as installed;
# - ignored files (a build output, a .venv);
# - the spec branch itself: paths changed on it since this branch's merge base
#   are not this ticket's, and the squash checks them merged with it.
def pick(paths):
    """None when every module runs; else {test folder: [module paths in it]},
    a folder absent when none of its modules changed."""
    picked = {}
    for path in dict.fromkeys(paths):  # a path can be committed, staged and unstaged
        if workflow.is_doc(path):
            continue
        folder = test_folder(path)
        if folder is None:
            return None
        picked.setdefault(folder, []).append(path)
    return picked


def module_name(folder, path):
    """The dotted name discover gives the test module at path (from the project
    root, the current directory) in the tests folder folder (relative to it or
    absolute), or None when path is not under folder. Both are resolved against
    the project root first, so either form of folder names the same modules."""
    here = os.path.relpath(os.path.abspath(folder)).replace(os.sep, "/")
    rel = os.path.relpath(os.path.abspath(path)).replace(os.sep, "/")
    if here == ".":
        inside = rel
    elif rel.startswith(here + "/"):
        inside = rel[len(here) + 1:]
    else:
        return None
    if inside.startswith("../") or not inside.endswith(".py"):
        return None
    return inside[:-3].replace("/", ".")


def picks_line(file):
    """`all`, `none`, or `<folder>: <module> <module>; ...` for the paths in file."""
    picked = pick(changed(file))
    if picked is None:
        return "all"
    if not picked:
        return "none"
    return "; ".join(f"{folder}: " + " ".join(sorted(module_name(folder, p) for p in paths))
                     for folder, paths in sorted(picked.items()))


def picked_here(folder, file):
    """The paths under folder (module_name) that pick() picked, as given relative to
    the project root; None when every module runs."""
    try:
        picked = pick(changed(file))
    except OSError as e:
        say(f"parallel_tests: can't read {CHANGED_PATHS} ({e}); running every module\n")
        return None
    if picked is None:
        return None
    return [p for paths in picked.values() for p in paths
            if module_name(folder, p) is not None]


def main(argv):
    if argv[:1] == ["--picks"] and len(argv) == 2:
        say(picks_line(argv[1]) + "\n")
        return 0
    if len(argv) < 2:
        say("usage: parallel_tests.py <folder> <pattern> [<module> ...]\n", err=True)
        return 2
    folder, pattern, wanted = argv[0], argv[1], argv[2:]
    if not os.path.isdir(folder):
        say(f"parallel_tests: no such folder: {folder}\n", err=True)
        return 2
    picked = None
    if not wanted and os.environ.get(CHANGED_PATHS):
        picked = picked_here(folder, os.environ[CHANGED_PATHS])
        if picked is not None:
            picked = [p for p in picked if os.path.isfile(p)]  # a deleted module runs nothing
            if not picked:
                say(f"parallel_tests: ticket-branch run: no test module in {folder} changed\n")
                return 0
    signal.signal(signal.SIGTERM, _terminated)
    tmp = tempfile.mkdtemp(prefix="parallel-tests-")
    try:
        return run(folder, pattern, wanted, tmp, picked)
    except (KeyboardInterrupt, Interrupted):
        say("parallel_tests: interrupted; every module process stopped\n", err=True)
        return 130
    finally:
        shutil.rmtree(tmp, ignore_errors=True)  # on Windows a leftover may hold a file


def run(folder, pattern, wanted, tmp, picked=None):
    """main()'s work, its files in the folder tmp; picked: the changed paths under
    folder whose modules alone run, or None."""
    found = os.path.join(tmp, "found.json")
    discovery = Module("discovery", [*script(DISCOVER), folder, pattern, found],
                       os.path.join(tmp, "discovery.out"))
    wait(discovery)
    if state(discovery)[1] or not os.path.exists(found):
        say(discovery.output(), err=True)
        say(f"parallel_tests: discovering the tests in {folder} failed\n", err=True)
        return 2
    with open(found) as f:
        counts = json.load(f)
    if picked is not None:
        wanted = [module_name(folder, p) for p in picked]
        if any(m not in counts for m in wanted):
            say(f"parallel_tests: ticket-branch run: a changed file in {folder} is not a "
                "test module discovery loads; running every module\n")
            wanted = []
        else:
            say(f"parallel_tests: ticket-branch run: only {', '.join(sorted(wanted))}\n")
    unknown = [m for m in wanted if m not in counts]
    if unknown:
        say(f"parallel_tests: not a test module in {folder}: {', '.join(unknown)}\n",
            err=True)
        return 2
    names = sorted(set(wanted) if wanted else counts)
    jobs = []
    for i, name in enumerate(names):
        out, result = (os.path.join(tmp, f"{i}.{kind}") for kind in ("out", "result"))
        jobs.append((name, [*script(MODULE), folder, pattern, name, str(counts[name]),
                            result], out, result))
    failed = run_all(jobs)
    if failed:
        say(f"parallel_tests: {len(failed)} of {len(names)} modules failed: "
            f"{', '.join(failed)}\n", err=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
