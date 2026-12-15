"""workflow.tee(), called directly: a log that can't be written stops the command it
runs, so nothing keeps running in a worktree the caller is about to reset or remove
(#119 review, 1)."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock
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


class BackgroundChild(unittest.TestCase):
    """A command that leaves a child running with its stdout (a daemon started with `&`
    in a check step or in scripts/setup) holds the pipe open after it exits (#116
    review, 1)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.log = self.dir / "log"

    def stop_child(self):
        try:
            os.kill(int((self.dir / "bg").read_text()), 9)
        except (OSError, ValueError):
            pass

    def test_returns_once_the_command_exits_though_its_child_holds_the_pipe(self):
        self.addCleanup(self.stop_child)
        start = time.monotonic()
        code = workflow.tee(["sh", "-c", "sleep 30 & echo $! > bg; echo hi; exit 3"],
                            str(self.dir), str(self.log))
        self.assertLess(time.monotonic() - start, 10)
        self.assertEqual(code, 3)
        self.assertEqual(self.log.read_bytes(), b"hi\n")

    def test_output_queued_before_the_drain_ends_is_all_kept(self):
        """A slow reader of tee's stdout leaves output queued past TEE_DRAIN; the
        command itself wrote it, so none of it is dropped (#116 review, 1a)."""
        lines = 50000  # 4 MB, read in chunks of at most 64 KiB: 60 or more
        script = (f"import sys\nfor _ in range({lines}): sys.stdout.write('x' * 79 + '\\n')\n"
                  "print('LAST LINE: 3 tests failed')")
        echoed = []

        def slow_echo(chunk):
            if len(echoed) < 40:
                time.sleep(0.05)  # 2 s in all, past the 1 s drain
            echoed.append(chunk)

        with mock.patch.object(workflow, "_echo", slow_echo):
            code = workflow.tee([sys.executable, "-c", script], str(self.dir), str(self.log))
        self.assertEqual(code, 0)
        expected = b"x" * 79 + b"\n"
        want = expected * lines + b"LAST LINE: 3 tests failed\n"
        self.assertEqual(len(self.log.read_bytes()), len(want))
        self.assertTrue(self.log.read_bytes().endswith(b"LAST LINE: 3 tests failed\n"))
        self.assertEqual(b"".join(echoed), want)


if __name__ == "__main__":
    unittest.main()
