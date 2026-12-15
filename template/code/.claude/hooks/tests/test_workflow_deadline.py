"""workflow.Deadline, called directly: its callers read a clamped left() and
expired() rather than clamping or comparing it by hand (#116 review, 12)."""
import sys
import time
import unittest

from gitsandbox import HERE

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import workflow  # noqa: E402


class DeadlineCase(unittest.TestCase):
    def test_before_the_bound_some_seconds_are_left(self):
        deadline = workflow.Deadline(60)
        self.assertGreater(deadline.left(), 59)
        self.assertLessEqual(deadline.left(), 60)
        self.assertFalse(deadline.expired())

    def test_past_the_bound_left_is_zero_and_it_has_expired(self):
        deadline = workflow.Deadline(-5)
        self.assertEqual(deadline.left(), 0)
        self.assertTrue(deadline.expired())

    def test_sleep_never_runs_past_the_bound(self):
        deadline = workflow.Deadline(0.2)
        start = time.monotonic()
        deadline.sleep(30)
        self.assertLess(time.monotonic() - start, 5)
        self.assertTrue(deadline.expired())


if __name__ == "__main__":
    unittest.main()
