"""user/hooks/usage-gate, the PreToolUse hook on the Agent tool, driven as Claude Code runs it:
the tool call's JSON on stdin, its answer on stdout. Each test points it at a temporary status
file through USAGE_GATE_STATUS_FILE, fixes its clock through USAGE_GATE_NOW, and sets HOME to a
temporary folder, never the real ~/.claude. Expected output follows the PreToolUse contract the
hook's docstring cites."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

USER = Path(__file__).resolve().parent.parent / "user"
HOOK = USER / "hooks" / "usage-gate"
CALL = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Agent",
        "tool_input": {"description": "implement #1", "prompt": "..."}}
RESETS_AT = 1797316800  # 2026-12-15 06:40 UTC
NOW = RESETS_AT - 3600  # an hour before the reset: the window is open


class UsageGateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.status = self.tmp / "statusline-input.json"

    def write_usage(self, pct):
        self.status.write_text(json.dumps({"rate_limits": {
            "five_hour": {"used_percentage": pct, "resets_at": RESETS_AT},
            "seven_day": {"used_percentage": 1, "resets_at": RESETS_AT}}}))

    def env(self, now=NOW):
        return {**os.environ, "HOME": str(self.tmp), "USAGE_GATE_STATUS_FILE": str(self.status),
                "USAGE_GATE_NOW": str(now)}

    def run_hook(self, tool_name="Agent", now=NOW):
        r = subprocess.run([str(HOOK)], input=json.dumps({**CALL, "tool_name": tool_name}),
                           capture_output=True, text=True, env=self.env(now))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout

    def answer(self, tool_name="Agent", now=NOW):
        out = json.loads(self.run_hook(tool_name, now))["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        return out

    def test_at_90_and_95_the_call_is_denied_naming_the_percentage_and_reset(self):
        for pct in (90, 95):
            with self.subTest(pct=pct):
                self.write_usage(pct)
                out = self.answer()
                self.assertEqual(out["permissionDecision"], "deny")
                self.assertIn(f"{pct}%", out["permissionDecisionReason"])
                self.assertIn("2026-12-15 06:40 UTC", out["permissionDecisionReason"])

    def test_at_80_and_89_the_call_is_allowed_with_a_reminder_for_the_next_batch(self):
        for pct in (80, 89):
            with self.subTest(pct=pct):
                self.write_usage(pct)
                out = self.answer()
                self.assertNotIn("permissionDecision", out)
                self.assertIn(f"{pct}%", out["additionalContext"])
                self.assertIn("report the projected cost to the user", out["additionalContext"])
                self.assertIn("has already started; before the next batch",
                              out["additionalContext"])

    def test_the_former_tool_name_task_is_gated_too(self):
        self.write_usage(95)
        self.assertEqual(self.answer("Task")["permissionDecision"], "deny")

    def test_a_tool_other_than_the_subagent_tool_gets_no_output(self):
        for state in ("deny", "warn", "unread"):
            if state == "unread":
                self.status.unlink()
            else:
                self.write_usage(95 if state == "deny" else 85)
            for tool in ("Bash", "TaskStop", "Monitor", "agent", ""):
                with self.subTest(state=state, tool=tool):
                    self.assertEqual(self.run_hook(tool), "")

    def test_a_figure_from_a_window_that_has_reset_is_allowed_with_a_note_in_every_band(self):
        for pct in (95, 85, 50):
            self.write_usage(pct)
            for now in (RESETS_AT, RESETS_AT + 1):
                with self.subTest(pct=pct, now=now):
                    out = self.answer(now=now)
                    self.assertNotIn("permissionDecision", out)
                    self.assertIn("window that has reset", out["additionalContext"])
                    self.assertNotIn("projected cost", out["additionalContext"])

    def test_one_second_before_the_reset_the_call_is_still_denied(self):
        self.write_usage(95)
        self.assertEqual(self.answer(now=RESETS_AT - 1)["permissionDecision"], "deny")

    def test_a_clock_override_that_is_not_unix_seconds_is_allowed_with_a_note_naming_it(self):
        self.write_usage(95)
        out = self.answer(now="tomorrow")
        self.assertNotIn("permissionDecision", out)
        self.assertIn("USAGE_GATE_NOW", out["additionalContext"])

    def test_the_messages_follow_the_thresholds(self):
        hook = load_hook()
        hook.DENY_AT, hook.WARN_AT = 70, 60
        for pct, field, band in ((75, "permissionDecisionReason", "70% or more"),
                                 (65, "additionalContext", "60% or more")):
            with self.subTest(pct=pct):
                self.write_usage(pct)
                out = io.StringIO()
                with patch_env(self.env()), contextlib.redirect_stdout(out), \
                        mock.patch("sys.stdin", io.StringIO(json.dumps(CALL))):
                    self.assertEqual(hook.main(), 0)
                self.assertIn(band, json.loads(out.getvalue())["hookSpecificOutput"][field])

    def test_a_closed_stdout_still_exits_0_with_nothing_on_stderr(self):
        self.write_usage(95)
        read, write = os.pipe()
        os.close(read)
        try:
            r = subprocess.run([str(HOOK)], input=json.dumps(CALL).encode(), stdout=write,
                               stderr=subprocess.PIPE, env=self.env())
        finally:
            os.close(write)
        self.assertEqual((r.returncode, r.stderr), (0, b""))

    def test_at_79_the_call_is_allowed_with_no_output(self):
        self.write_usage(79)
        self.assertEqual(self.run_hook(), "")

    def assert_unread_usage_allows(self):
        out = self.answer()
        self.assertNotIn("permissionDecision", out)
        self.assertIn("couldn't read usage", out["additionalContext"])

    def test_a_missing_status_file_is_allowed_with_a_note(self):
        self.assert_unread_usage_allows()

    def test_a_status_file_that_is_not_json_is_allowed_with_a_note(self):
        self.status.write_text("{not json")
        self.assert_unread_usage_allows()

    def test_a_status_file_without_the_five_hour_percentage_is_allowed_with_a_note(self):
        for data in ({}, {"rate_limits": {}}, {"rate_limits": {"five_hour": {"resets_at": 1}}},
                     {"rate_limits": {"five_hour": {"used_percentage": "high"}}}, []):
            with self.subTest(data=data):
                self.status.write_text(json.dumps(data))
                self.assert_unread_usage_allows()

    def test_a_percentage_that_is_not_finite_or_is_negative_is_allowed_with_a_note(self):
        for figure in ("NaN", "Infinity", "-Infinity", "-5", "-0.5"):
            with self.subTest(figure=figure):
                self.status.write_text('{"rate_limits": {"five_hour": {"used_percentage": %s, '
                                       '"resets_at": %d}}}' % (figure, RESETS_AT))
                self.assert_unread_usage_allows()

    def test_a_reset_time_that_is_missing_or_not_a_number_is_allowed_with_a_note(self):
        for resets_at in (None, "soon", True, float("nan")):
            with self.subTest(resets_at=resets_at):
                window = {"used_percentage": 95}
                if resets_at is not None:
                    window["resets_at"] = resets_at
                self.status.write_text(json.dumps({"rate_limits": {"five_hour": window}}))
                self.assert_unread_usage_allows()


def load_hook():
    """The hook as a module, with no __pycache__ beside it (user/install links every file)."""
    sys.dont_write_bytecode = True
    loader = importlib.machinery.SourceFileLoader("usage_gate", str(HOOK))
    spec = importlib.util.spec_from_loader("usage_gate", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


@contextlib.contextmanager
def patch_env(env):
    saved = dict(os.environ)
    os.environ.clear()
    os.environ.update(env)
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(saved)


class InstallTest(unittest.TestCase):
    """user/install with HOME at a temporary folder that already holds a hook of the user's."""

    def test_install_links_the_hook_and_leaves_other_hooks_alone_twice(self):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home)
        other = home / ".claude/hooks/other.sh"
        other.parent.mkdir(parents=True)
        other.write_text("#!/bin/sh\n")
        for _ in range(2):
            subprocess.run([str(USER / "install")], env={**os.environ, "HOME": str(home)},
                           check=True, capture_output=True)
            linked = home / ".claude/hooks/usage-gate"
            self.assertTrue(linked.is_symlink())
            self.assertEqual(linked.resolve(), HOOK.resolve())
            self.assertEqual(other.read_text(), "#!/bin/sh\n")
            self.assertFalse(other.is_symlink())
            self.assertEqual(sorted(p.name for p in other.parent.iterdir()),
                             ["other.sh", "usage-gate"])

    def test_install_links_only_hook_files_never_a_folder_in_user_hooks(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        user, home = tmp / "user", tmp / "home"
        shutil.copytree(USER, user, symlinks=True)
        (user / "hooks/__pycache__").mkdir(exist_ok=True)
        (user / "hooks/__pycache__/usage-gate.cpython-310.pyc").write_bytes(b"")
        (user / "hooks/notes").mkdir()
        os.symlink("usage-gate", user / "hooks/gate-link")
        subprocess.run([str(user / "install")], env={**os.environ, "HOME": str(home)},
                       check=True, capture_output=True)
        self.assertEqual(sorted(p.name for p in (home / ".claude/hooks").iterdir()),
                         ["usage-gate"])
