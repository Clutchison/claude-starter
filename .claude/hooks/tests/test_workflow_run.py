"""workflow.seconds_setting() and workflow.run(), called directly (review of spec
#199, items 4 and 19): one reading of a setting of seconds, whose callers each keep
their own failure mode; and run() re-raising the exception that stopped it even when
the process group it kills is already gone."""
import contextlib
import io
import os
import random
import subprocess
import sys
import unittest
from unittest import mock

from gitsandbox import HERE

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import python_style  # noqa: E402
import workflow  # noqa: E402

SETTING = "STARTER_TEST_SECONDS"


def bad_values():
    """Values that are no finite number of at least 1 second: named forms, plus
    generated numbers below the floor."""
    rng = random.Random(199)
    generated = [repr(rng.uniform(-1e6, 1)) for _ in range(20)]
    return ["", "soon", "nan", "inf", "-inf", "0", "-1", "0.999", "1e-9", " ", *generated]


class SecondsSetting(unittest.TestCase):
    def read(self, value):
        env = {SETTING: value} if value is not None else {}
        with mock.patch.dict(os.environ, env):
            if value is None:
                os.environ.pop(SETTING, None)
            return workflow.seconds_setting(SETTING, 60, 1.0)

    def test_unset_is_the_default(self):
        self.assertEqual(self.read(None), 60)

    def test_a_number_at_or_above_the_floor_is_used(self):
        for value, seconds in (("1", 1.0), ("2.5", 2.5), ("600", 600.0), (" 3 ", 3.0)):
            with self.subTest(value):
                self.assertEqual(self.read(value), seconds)

    def test_any_other_value_raises_value_error_naming_the_setting(self):
        for value in bad_values():
            with self.subTest(value):
                with self.assertRaises(ValueError) as caught:
                    self.read(value)
                self.assertIn(f"{SETTING}={value!r}", str(caught.exception))
                self.assertIn("at least 1", str(caught.exception))


class EachCallerKeepsItsFailureMode(unittest.TestCase):
    def test_gh_timeout_exits_2_naming_the_setting(self):
        for value in bad_values():
            with self.subTest(value):
                err = io.StringIO()
                with mock.patch.dict(os.environ, {workflow.GH_TIMEOUT_SETTING: value}), \
                        contextlib.redirect_stderr(err), \
                        self.assertRaises(SystemExit) as caught:
                    workflow.gh_timeout(workflow.GH_READ)
                self.assertEqual(caught.exception.code, 2)
                self.assertIn(f"{workflow.GH_TIMEOUT_SETTING}={value!r}", err.getvalue())

    def test_the_style_hooks_timeout_raises_for_run_hooks_note(self):
        for value in bad_values():
            with self.subTest(value):
                with mock.patch.dict(os.environ, {python_style.TIMEOUT_SETTING: value}), \
                        self.assertRaises(ValueError) as caught:
                    python_style.step_timeout()
                self.assertIn(python_style.TIMEOUT_SETTING, str(caught.exception))


class RunReRaises(unittest.TestCase):
    def test_the_original_exception_propagates_when_the_group_is_already_gone(self):
        # Over the kind: an interrupt, an exit and an error stopping the wait, each
        # meeting each error killing the group can raise.
        for stop in (KeyboardInterrupt, SystemExit(143), RuntimeError("boom")):
            for gone in (ProcessLookupError, PermissionError):
                with self.subTest(stop=repr(stop), gone=gone.__name__):
                    with mock.patch.object(subprocess.Popen, "communicate",
                                           side_effect=stop), \
                            mock.patch.object(workflow, "kill_tree", side_effect=gone), \
                            self.assertRaises(type(stop) if isinstance(stop, BaseException)
                                              else stop):
                        workflow.run([sys.executable, "-c", "pass"], ".")


if __name__ == "__main__":
    unittest.main()
