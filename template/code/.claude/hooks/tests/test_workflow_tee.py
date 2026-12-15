"""workflow.tee(), called directly: a log that can't be written stops the command it
runs, so nothing keeps running in a worktree the caller is about to reset or remove
(#119 review, 1). ClosedPipe drives say(), warn() and tee() on a stream that fails as
Windows reports a gone reader, OSError EINVAL, which Linux's pipes never give (#147).
"""
import errno
import io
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
        script = ("import sys\nsys.stdout.reconfigure(newline='\\n')\n"  # \n on Windows too
                  f"for _ in range({lines}): sys.stdout.write('x' * 79 + '\\n')\n"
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


def fail(code):
    """Raise OSError(code), as a write to a stream fails."""
    raise OSError(code, os.strerror(code))


class Raw:
    """A stand-in for a text stream's binary buffer: its write and flush fail with
    OSError(code), or with code None, succeed."""

    def __init__(self, code=None):
        self.code = code

    def write(self, b):
        if self.code is not None:
            fail(self.code)
        return len(b)

    def flush(self):
        if self.code is not None:
            fail(self.code)


class Stream(io.TextIOBase):
    """A text stream whose write and flush fail with OSError(code), or with code None,
    succeed; buffer is a Raw failing with buffer_code."""

    def __init__(self, code=None, buffer_code=None):
        super().__init__()
        self.code = code
        self.buffer = Raw(buffer_code)

    def write(self, s):
        if self.code is not None:
            fail(self.code)
        return len(s)

    def flush(self):
        if self.code is not None:
            fail(self.code)


class ClosedPipe(unittest.TestCase):
    """On Windows a write to a pipe whose reader has gone (`squash-ticket | head`)
    raises OSError EINVAL, not BrokenPipeError; without muting it the script crashed
    with exit 120 (#147). Elsewhere EINVAL is a real write error (an O_DIRECT file,
    procfs) and still raises. The EINVAL tests run on any OS as on Windows, through
    workflow.GONE_READER_ERRNOS."""

    def setUp(self):
        self.muted = []
        patcher = mock.patch.object(workflow, "mute", self.muted.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def as_on_windows(self):
        return mock.patch.object(workflow, "GONE_READER_ERRNOS", frozenset({errno.EINVAL}))

    def test_say_mutes_stdout_when_its_reader_is_gone_as_windows_reports_it(self):
        stdout = Stream(errno.EINVAL)
        with self.as_on_windows(), mock.patch.object(sys, "stdout", stdout):
            workflow.say("x")
        self.assertEqual(self.muted, [stdout])

    def test_warn_mutes_stderr_when_its_reader_is_gone_as_windows_reports_it(self):
        stderr = Stream(errno.EINVAL)
        with self.as_on_windows(), mock.patch.object(sys, "stderr", stderr):
            workflow.warn("x")
        self.assertEqual(self.muted, [stderr])

    def test_tee_runs_its_command_to_the_end_when_stdouts_reader_is_gone(self):
        streams = {"tee's first flush": Stream(errno.EINVAL),
                   "_echo's write": Stream(buffer_code=errno.EINVAL)}
        for where, stdout in streams.items():
            with self.subTest(where), tempfile.TemporaryDirectory() as tmp:
                self.muted.clear()
                log = Path(tmp) / "log"
                with self.as_on_windows(), mock.patch.object(sys, "stdout", stdout):
                    code = workflow.tee(["sh", "-c", "echo one; echo two; exit 3"],
                                        tmp, str(log))
                self.assertEqual(code, 3)
                self.assertEqual(log.read_bytes(), b"one\ntwo\n")
                self.assertIn(stdout, self.muted)

    def test_another_write_error_still_raises(self):
        with self.as_on_windows(), mock.patch.object(sys, "stdout", Stream(errno.EIO)):
            with self.assertRaises(OSError) as caught:
                workflow.say("x")
        self.assertEqual(caught.exception.errno, errno.EIO)
        self.assertEqual(self.muted, [])

    @unittest.skipIf(os.name == "nt", "there EINVAL is how a gone reader shows up")
    def test_einval_off_windows_is_a_real_write_error_and_still_raises(self):
        """An O_DIRECT file or a procfs file refuses a write with EINVAL; muting it
        would drop the script's output and its children's without a word."""
        with mock.patch.object(sys, "stdout", Stream(errno.EINVAL)):
            with self.assertRaises(OSError) as caught:
                workflow.say("x")
        self.assertEqual(caught.exception.errno, errno.EINVAL)
        self.assertEqual(self.muted, [])


if __name__ == "__main__":
    unittest.main()
