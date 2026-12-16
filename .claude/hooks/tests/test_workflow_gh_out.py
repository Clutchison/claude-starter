"""workflow.gh_out and gh_json, called directly against the sandbox's fake gh: the error
text they build for a failed gh call (#145). Not every gh call goes through them:
post_check_status() (#155) and look_up() still build their own."""
import os
import sys
import unittest
from unittest import mock

from gitsandbox import HERE, GitSandbox

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import workflow  # noqa: E402


class GhErrors(unittest.TestCase):
    def setUp(self):
        self.s = GitSandbox()
        self.addCleanup(self.s.close)
        patched = mock.patch.dict(os.environ, self.s.env)
        patched.start()
        self.addCleanup(patched.stop)

    def failure(self, *args):
        with self.assertRaises(workflow.GhFailed) as caught:
            workflow.gh_out(self.s.repo, *args, timeout=30)
        return caught.exception

    def test_gh_s_message_is_one_line_after_the_call(self):
        self.s.set_gh(fail=["pr merge"], fail_stderr="HTTP 502: Bad Gateway\n  try later")
        e = self.failure("pr", "merge", "5", "--squash")
        self.assertEqual(str(e), "`gh pr merge 5 --squash` failed: HTTP 502: Bad Gateway "
                                 "try later")
        self.assertEqual(e.message, "HTTP 502: Bad Gateway try later")
        self.assertEqual(e.code, 1)

    def test_an_empty_stderr_falls_back_to_stdout(self):
        self.s.set_gh(fail=["pr merge"], fail_stderr="", fail_stdout="said on stdout\n")
        self.assertEqual(str(self.failure("pr", "merge", "5")),
                         "`gh pr merge 5` failed: said on stdout")

    def test_no_output_at_all_says_so_with_the_exit_status(self):
        self.s.set_gh(fail=["pr merge"], fail_stderr="")
        self.assertEqual(str(self.failure("pr", "merge", "5")),
                         "`gh pr merge 5` failed: no message (exit 1)")

    @unittest.skipIf(sys.platform == "win32", "a signal kills a process only on POSIX")
    def test_a_gh_killed_by_a_signal_says_which(self):
        self.s.set_gh(kill_times={"pr view": 1})
        e = self.failure("pr", "view", "5")
        self.assertEqual(str(e), "`gh pr view 5` failed: killed by signal 9")
        self.assertEqual(e.code, -9)

    # #145 re-review, 2: partial stdout from a killed gh never stands in for the reason
    @unittest.skipIf(sys.platform == "win32", "a signal kills a process only on POSIX")
    def test_a_gh_killed_after_partial_output_still_says_it_was_killed(self):
        self.s.set_gh(kill_times={"pr view": 1}, kill_stdout='{"number": ')
        e = self.failure("pr", "view", "5")
        self.assertEqual(e.message, 'killed by signal 9: {"number":')
        self.assertEqual(e.code, -9)

    def test_output_that_is_not_json_names_the_call(self):
        self.s.set_gh(not_json=["pr view"])
        with self.assertRaises(ValueError) as caught:
            workflow.gh_json(self.s.repo, "pr", "view", "5", "--json", "number",
                             timeout=30)
        self.assertTrue(str(caught.exception).startswith(
            "`gh pr view 5 --json number` gave no JSON: "), caught.exception)


if __name__ == "__main__":
    unittest.main()
