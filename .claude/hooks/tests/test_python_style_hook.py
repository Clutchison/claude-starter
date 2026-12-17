"""python_style.py, run as Claude Code runs a PostToolUse hook: the Write or Edit
call's JSON on stdin, after the tool ran.

The sandbox's main checkout `repo` holds check.d/16-python-style and the
check_step.py it imports, copied from this project; a fake uvx (gitsandbox.FAKE_UVX)
stands in for ruff, first on PATH, answering every check run with a finding unless
a test says otherwise. One test runs the real pinned ruff, when uvx is installed."""
import contextlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from gitsandbox import (FAKE_UVX_REPLY, HERE, FakeUvx, GitSandbox, HookCase, command,
                        no_uvx_path)

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import python_style  # noqa: E402

HOOK = HERE.parent / "python_style.py"
STEP = "scripts/check.d/16-python-style"
SETTINGS = ".claude/checks/python-style.json"
FINDING = "scripts/a.py:1:6: trailing-whitespace: Trailing whitespace\nFound 1 error.\n"
NOT_WINDOWS = "the fake uvx is a #! script, which Windows doesn't start"


@unittest.skipIf(os.name == "nt", NOT_WINDOWS)
class PythonStyleHook(HookCase):
    HOOK = HOOK

    def setUp(self):
        self.s = GitSandbox()
        self.addCleanup(self.s.close)
        self.s.install(STEP, "scripts/lib/check_step.py")
        self.uvx = FakeUvx(self.s.root / "uvx")
        self.fake = self.uvx.folder
        self.reply(code=1, output=FINDING)

    def reply(self, code=0, output="", fail_on=None, sleep=0):
        self.uvx.reply(code=code, output=output, fail_on=fail_on, sleep=sleep)

    def env(self, **more):
        return {**self.uvx.env(self.s.env["PATH"]), **more}

    def no_uvx(self):
        """An env whose PATH has git and python but no uvx."""
        return no_uvx_path(self.s.root / "bare")

    def file(self, rel, text="x = 1 \n", where=None):
        path = (where or self.s.repo) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def edit(self, path, tool="Write", env=None, cwd=None):
        """Run the hook on a `tool` call of path; assert it exits 0 and return it."""
        out = self.hook(tool=tool, tool_input={"file_path": str(path)}, cwd=cwd,
                        env=self.env() if env is None else env)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out

    def silent(self, path, **kwargs):
        out = self.edit(path, **kwargs)
        self.assertEqual((out.stdout, out.stderr), ("", ""))

    def told(self, path, **kwargs):
        """The hook's one JSON object, after checking it is a PostToolUse answer."""
        out = self.edit(path, **kwargs)
        answer = json.loads(out.stdout)
        self.assertEqual(answer["hookSpecificOutput"]["hookEventName"], "PostToolUse")
        return answer

    def checks(self):
        """The fake's check runs (its `ruff --version` left out)."""
        return self.uvx.checks()

    def pids(self):
        return self.uvx.pids()

    def assertGone(self, pid):
        """pid has exited (a zombie waiting on its reaper counts as gone)."""
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
            except OSError:
                return
            if state == "Z":
                return
            time.sleep(0.05)
        self.fail(f"process {pid} is still running")


class Findings(PythonStyleHook):
    def test_a_finding_goes_to_the_agent_and_the_call_is_not_blocked(self):
        for tool in ("Write", "Edit"):
            with self.subTest(tool):
                answer = self.told(self.file("scripts/a.py"), tool=tool)
                context = answer["hookSpecificOutput"]["additionalContext"]
                self.assertIn("scripts/a.py:1:6: trailing-whitespace: Trailing whitespace", context)
                self.assertNotIn("systemMessage", answer)

    def test_only_the_edited_file_is_checked(self):
        self.file("scripts/other.py")
        self.s.commit("other")
        self.told(self.file("scripts/a.py"))
        [call] = self.checks()
        self.assertEqual(call[call.index("--") + 1:], ["scripts/a.py"])

    def test_a_clean_file_prints_nothing(self):
        self.reply(code=0)
        self.silent(self.file("scripts/a.py", "x = 1\n"))
        self.assertEqual(len(self.checks()), 1)


class Silent(PythonStyleHook):
    """Files the style step doesn't cover: the fake would report a finding, so
    silence shows the step left them out."""

    def test_a_non_python_file(self):
        self.silent(self.file("scripts/notes.md"))

    def test_a_file_outside_the_settings_paths(self):
        self.silent(self.file("src/b.py"))

    def test_a_file_under_agents(self):
        self.file(SETTINGS, json.dumps({"paths": ["scripts", ".agents"]}))
        self.silent(self.file(".agents/skills/x/y.py"))
        self.silent(self.file("scripts/.agents/y.py"))

    def test_a_file_in_no_git_checkout(self):
        self.silent(self.file("loose.py", where=self.s.root))

    def test_a_deleted_or_missing_file(self):
        gone = self.file("scripts/gone.py")
        gone.unlink()
        self.silent(gone)
        self.silent(self.s.repo / "nowhere" / "x.py")

    def test_a_checkout_without_the_style_step(self):
        other = GitSandbox()
        self.addCleanup(other.close)
        self.silent(self.file("scripts/a.py", where=other.repo))
        self.assertEqual(self.checks(), [])

    def test_malformed_input(self):
        for payload in ("not json", "[]", '{"tool_name": "Write"}',
                        '{"tool_name": "Write", "tool_input": "x"}',
                        '{"tool_name": "Write", "tool_input": {}}',
                        '{"tool_name": "Write", "tool_input": {"file_path": 5}}',
                        '{"tool_name": "Write", "tool_input": {"file_path": ""}}'):
            with self.subTest(payload):
                out = self.s.run([HOOK], input=payload, timeout=20, env=self.env())
                self.assertEqual((out.returncode, out.stdout, out.stderr), (0, "", ""))
        self.assertEqual(self.checks(), [])


class CouldNotRun(PythonStyleHook):
    def assertCouldNotRun(self, answer, *words):
        context = answer["hookSpecificOutput"]["additionalContext"]
        for text in (context, answer["systemMessage"]):
            self.assertIn("couldn't run", text)
            self.assertIn("scripts/check", text)
        for word in words:
            self.assertIn(word, context)

    def test_no_uvx_on_path(self):
        answer = self.told(self.file("scripts/a.py"), env=self.no_uvx())
        self.assertCouldNotRun(answer, "uvx is not installed")

    def test_a_settings_file_the_step_refuses(self):
        self.file(SETTINGS, json.dumps({"paths": "scripts"}))
        answer = self.told(self.file("scripts/a.py"))
        self.assertCouldNotRun(answer, SETTINGS)
        self.assertEqual(self.checks(), [])

    def test_a_ruff_that_exits_2(self):
        self.reply(code=2, output="error: ruff broke\n")
        self.assertCouldNotRun(self.told(self.file("scripts/a.py")), "exited 2")

    def test_a_step_that_runs_past_the_timeout_is_stopped_and_reported(self):
        self.reply(code=1, output=FINDING, sleep=60)
        start = time.monotonic()
        answer = self.told(self.file("scripts/a.py"),
                           env=self.env(**{python_style.TIMEOUT_SETTING: "1"}))
        self.assertLess(time.monotonic() - start, 15)
        context = answer["hookSpecificOutput"]["additionalContext"]
        for text in (context, answer["systemMessage"]):
            self.assertIn("timed out", text)
        [pid] = self.pids()
        self.assertGone(pid)

    def test_a_timeout_setting_below_its_floor_is_reported_not_used(self):
        answer = json.loads(self.edit(self.file("scripts/a.py"),
                                      env=self.env(**{python_style.TIMEOUT_SETTING: "0"})
                                      ).stdout)
        self.assertIn(python_style.TIMEOUT_SETTING, answer["systemMessage"])
        self.assertEqual(self.checks(), [])

    @unittest.skipUnless(Path("/proc").is_dir(), "reads /proc to see the process")
    def test_ctrl_c_while_the_step_runs_leaves_no_ruff_process(self):
        self.reply(code=1, output=FINDING, sleep=60)
        payload = json.dumps({"tool_name": "Write",
                              "tool_input": {"file_path": str(self.file("scripts/a.py"))},
                              "cwd": str(self.s.repo)})
        hook = subprocess.Popen(command([HOOK]), cwd=self.s.repo, text=True,
                                env={**self.s.env, **self.env()}, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        hook.stdin.write(payload)
        hook.stdin.close()
        deadline = time.monotonic() + 15
        while not self.pids() and time.monotonic() < deadline:
            time.sleep(0.05)
        [pid] = self.pids()
        hook.send_signal(signal.SIGINT)
        hook.wait(timeout=15)
        hook.stdout.close()
        hook.stderr.close()
        self.assertGone(pid)


class Stopped(PythonStyleHook):
    """Review of #199, items 20 and 21: however the hook is stopped, no step, uvx or
    ruff process outlives it; and a crash in the step is reported as a crash."""

    @unittest.skipUnless(Path("/proc").is_dir(), "reads /proc to see the process")
    def test_no_step_process_outlives_the_hook_whatever_signal_stops_it(self):
        # Over the kind: each signal that stops a hook (Ctrl-C, a kill, a closed terminal).
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal.Signals(signum).name):
                (self.fake / "pids").unlink(missing_ok=True)
                self.reply(code=1, output=FINDING, sleep=60)
                payload = json.dumps({"tool_name": "Write", "tool_input": {
                    "file_path": str(self.file("scripts/a.py"))}, "cwd": str(self.s.repo)})
                hook = subprocess.Popen(command([HOOK]), cwd=self.s.repo, text=True,
                                        env={**self.s.env, **self.env()},
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE)
                hook.stdin.write(payload)
                hook.stdin.close()
                deadline = time.monotonic() + 15
                while not self.pids() and time.monotonic() < deadline:
                    time.sleep(0.05)
                [pid] = self.pids()
                hook.send_signal(signum)
                hook.wait(timeout=15)
                hook.stdout.close()
                hook.stderr.close()
                self.assertGone(pid)

    def test_a_crash_in_the_step_is_reported_as_one_not_as_findings(self):
        lib = self.s.repo / "scripts/lib/check_step.py"
        lib.write_text(lib.read_text() + "\n\ndef python_target(*_args):\n"
                       "    raise RuntimeError('the step broke')\n")
        answer = self.told(self.file("scripts/a.py"))
        context = answer["hookSpecificOutput"]["additionalContext"]
        for text in (context, answer["systemMessage"]):
            self.assertIn("couldn't run", text)
        self.assertIn("RuntimeError: the step broke", context)
        self.assertNotIn("found style problems", context)
        self.assertEqual(self.checks(), [])


class SharedFakeUvx(unittest.TestCase):
    """Review of #199, item 3: the style step's suite and this one share one fake uvx,
    whose reply.json always holds the same keys."""

    def test_reply_json_holds_every_key_the_fake_reads(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        uvx = FakeUvx(folder)
        for kwargs in ({}, {"code": 1, "output": "x"}, {"sleep": 1}, {"version_code": 1},
                       {"fail_on": "a.py"}):
            with self.subTest(kwargs):
                uvx.reply(**kwargs)
                self.assertEqual(sorted(json.loads((folder / "reply.json").read_text())),
                                 sorted(["code", "output", "fail_on", "version_code", "sleep"]))
        self.assertEqual(sorted(FAKE_UVX_REPLY),
                         sorted(["code", "output", "fail_on", "version_code", "sleep"]))


class Checkouts(PythonStyleHook):
    def test_a_file_in_a_worktree_is_checked_against_that_worktrees_settings(self):
        wt = self.s.worktree("XX-7", start="main")
        self.file(SETTINGS, json.dumps({"paths": ["src"]}), where=wt)
        answer = self.told(self.file("src/b.py", where=wt))  # the call's cwd: repo
        self.assertIn("trailing-whitespace", answer["hookSpecificOutput"]["additionalContext"])
        self.silent(self.file("src/b.py"))  # the main checkout's paths: scripts

    def test_two_runs_at_once_dont_interfere(self):
        self.reply(code=1, output=FINDING, fail_on="scripts/a.py", sleep=1)
        payloads = [json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(p)},
                                "cwd": str(self.s.repo)})
                    for p in (self.file("scripts/a.py"), self.file("scripts/b.py"))]
        runs = [subprocess.Popen(command([HOOK]), cwd=self.s.repo, text=True,
                                 env={**self.s.env, **self.env()}, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                for _ in payloads]
        outs = [run.communicate(payload, timeout=30) for run, payload in zip(runs, payloads)]
        self.assertEqual([run.returncode for run in runs], [0, 0])
        self.assertEqual(len(self.pids()), 2)
        context = json.loads(outs[0][0])["hookSpecificOutput"]["additionalContext"]
        self.assertIn("trailing-whitespace", context)
        self.assertEqual(outs[1], ("", ""))


class ABugInTheHook(PythonStyleHook):
    def test_is_let_through_with_a_note_naming_the_hook(self):
        payload = json.dumps({"tool_name": "Write",
                              "tool_input": {"file_path": str(self.file("scripts/a.py"))},
                              "cwd": str(self.s.repo)})
        stdout = io.StringIO()
        with mock.patch.object(python_style, "checkout_of",
                               side_effect=RuntimeError("boom")), \
                mock.patch("sys.stdin", io.StringIO(payload)), \
                contextlib.redirect_stdout(stdout):
            python_style.main()
        answer = json.loads(stdout.getvalue())
        self.assertIn("python_style", answer["systemMessage"])
        self.assertIn("RuntimeError: boom", answer["systemMessage"])
        self.assertNotIn("hookSpecificOutput", answer)


@unittest.skipIf(shutil.which("uvx") is None, "uvx is not installed, so the real ruff can't run")
class RealRuff(unittest.TestCase):
    """The real pinned ruff through the real uvx, in a sandbox with the HOME of
    this process (uv's cache)."""

    def test_a_missing_blank_line_reaches_the_agent(self):
        s = GitSandbox()
        self.addCleanup(s.close)
        s.install(STEP, "scripts/lib/check_step.py")
        path = s.repo / "scripts" / "a.py"
        path.write_text("import os\n\ndef f():\n    return os.sep\n")
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(path)},
                              "cwd": str(s.repo)})
        out = s.run([HOOK], input=payload, timeout=300, env={"HOME": os.environ["HOME"]})
        self.assertEqual(out.returncode, 0, out.stderr)
        context = json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("scripts/a.py:3:1: missing-blank-lines-before-top-level-definition",
                      context.replace("\\", "/"))


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    unittest.main()
