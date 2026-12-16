"""workflow.can_pass, called directly: the one definition of a failure a wait may retry
(CODING_STANDARDS.md, Outside services; scripts/ci-run and scripts/merge-pr use it).
Each failure is a workflow.GhFailed as gh_out() raises it: the call, gh's own message,
gh's exit status."""
import sys
import unittest

from gitsandbox import HERE

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import workflow  # noqa: E402

READ = "gh pr view 5 --json number,state"


def failed(message, code=1, call=READ):
    return workflow.GhFailed(call, message, code)


class CanPass(unittest.TestCase):
    def test_failures_that_can_pass_on_a_second_try(self):
        for message in ("HTTP 502: Bad Gateway",
                        "HTTP 429: Too Many Requests",
                        "API rate limit exceeded for user",
                        "error connecting to api.github.com",
                        "could not resolve host: api.github.com"):
            with self.subTest(message):
                self.assertTrue(workflow.can_pass(failed(message)))

    def test_output_that_is_not_json_can_pass(self):
        self.assertTrue(workflow.can_pass(ValueError("Expecting value: line 1 column 1")))

    def test_failures_that_cannot_pass(self):
        for message in ("HTTP 401: Bad credentials",
                        "To get started with GitHub CLI, please run: gh auth login",
                        "gh: fake failure"):
            with self.subTest(message):
                self.assertFalse(workflow.can_pass(failed(message)))

    # #145: an unknown PR (or run) is permanent; only a DNS failure "could not
    # resolve"s its way to a pass.
    def test_an_unknown_pull_request_cannot_pass(self):
        self.assertFalse(workflow.can_pass(failed(
            "GraphQL: Could not resolve to a PullRequest with the number of 5. "
            "(repository.pullRequest)")))

    # #145 review, 1: only gh's own message is judged, never the call's arguments (a
    # branch or workflow name in ci-run's listing).
    def test_a_permanent_failure_on_a_call_naming_a_passing_word_cannot_pass(self):
        for word in ("network", "timeout", "connection", "EOF"):
            with self.subTest(word):
                call = f"gh run list --branch {word}-fix --workflow check.yml"
                self.assertFalse(workflow.can_pass(
                    failed("HTTP 401: Bad credentials", call=call)))

    # #145 re-review, 1: gh's message for a REST call echoes the request URL, whose
    # owner, repo, branch or host the caller chose; only gh's own words are judged.
    def test_a_permanent_failure_echoing_a_url_with_a_passing_word_cannot_pass(self):
        for message in (
                "HTTP 404: Not Found (https://api.github.com/repos/acme/network-sim/"
                "actions/workflows/check.yml)",
                "HTTP 401: Bad credentials (https://api.github.com/repos/acme/timeout-lib)",
                "HTTP 403: Resource not accessible by integration (https://api.github.com/"
                "repos/acme/app/actions/runs?branch=fix-connection-pool)"):
            with self.subTest(message):
                self.assertFalse(workflow.can_pass(failed(message)))

    # #151 review, 1: a permanent failure is never can-pass, even when a name in gh's
    # own message (a repo, a workflow, a branch) holds a passing word.
    def test_a_permanent_failure_naming_a_passing_word_cannot_pass(self):
        for message in (
                "GraphQL: Could not resolve to a Repository with the name "
                "'acme/network-api'. (repository)",
                "GraphQL: Could not resolve to an Issue with the number of 7 in "
                "'acme/timeout-lib'. (repository.issue)",
                "could not find any workflows named ci-timeout.yml",
                "HTTP 404: workflow connection-check.yml not found on branch eof-fix",
                "HTTP 422: No ref found for: network-sim"):
            with self.subTest(message):
                self.assertFalse(workflow.can_pass(failed(message)))

    def test_a_server_error_echoing_its_url_can_pass(self):
        self.assertTrue(workflow.can_pass(failed(
            "HTTP 502: Bad Gateway (https://api.github.com/repos/acme/app/actions/runs)")))

    # #145 review, 2: a gh killed by a signal (earlyoom's SIGKILL) says nothing, and
    # asking again can pass.
    def test_a_gh_killed_by_a_signal_can_pass(self):
        self.assertTrue(workflow.can_pass(failed("killed by signal 9", code=-9)))

    def test_an_error_that_is_not_a_gh_failure_cannot_pass(self):
        self.assertFalse(workflow.can_pass(RuntimeError("HTTP 502: Bad Gateway")))


if __name__ == "__main__":
    unittest.main()
