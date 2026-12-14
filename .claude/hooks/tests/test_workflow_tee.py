"""workflow.tee(), called directly: a log that can't be written stops the command it
runs, so nothing keeps running in a worktree the caller is about to reset or remove
(#119 review, 1)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

from gitsandbox import HERE

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import workflow  # noqa: E402

# Writes its pid, prints a line, then runs for longer than any test waits.
SLOW = "echo $$ > pid; echo started; sleep 30"


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@unittest.skipUnless(os.path.exists("/dev/full"), "needs /dev/full, whose writes fail")
class LogWriteFails(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_a_log_write_failure_stops_the_command_and_names_the_log(self):
        start = time.monotonic()
        with self.assertRaises(workflow.LogFailed) as caught:
            workflow.tee(["sh", "-c", SLOW], str(self.dir), "/dev/full")
        self.assertIn("/dev/full", str(caught.exception))
        self.assertLess(time.monotonic() - start, 20)
        pid = int((self.dir / "pid").read_text())
        self.assertFalse(alive(pid), "the command still runs after tee gave up")


if __name__ == "__main__":
    unittest.main()
