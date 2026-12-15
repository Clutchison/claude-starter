"""scripts/spec-log, run as a process in a throwaway repo with a fake gh.

The sandbox repo holds spec-log and the hooks' workflow.py. Issue #54 is a spec (label
`spec`); #59 is a ticket under it. Expected values come from the ticket that added the
script (claude-starter #59): the marker line `<!-- spec-log -->`, the `gh` calls it
names, and the message "no Spec log on #<spec>"."""
import shlex
import sys
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import GitSandbox  # noqa: E402
import workflow  # noqa: E402  (gitsandbox put the hooks on the path)

MARKER = "<!-- spec-log -->"
URL = "https://github.com/example/repo/issues/54#issuecomment-"


def comment(cid, body):
    return {"id": cid, "body": body, "html_url": f"{URL}{cid}"}


class SpecLog(unittest.TestCase):
    def setUp(self):
        s = self.s = GitSandbox()
        self.addCleanup(s.close)
        s.install(".claude/hooks/workflow.py", "scripts/spec-log")
        self.issues(comments=[])

    def issues(self, comments, labels=("spec",)):
        self.s.set_gh(issues={"54": {"title": "A spec", "labels": list(labels),
                                     "comments": comments},
                              "59": {"title": "A ticket", "parent": 54}})

    def spec_log(self, *args, env=None):
        return self.s.run([self.s.repo / "scripts" / "spec-log", *args], env=env)

    def write(self, text, *args, n="54", env=None):
        body = self.s.root / "body.md"
        body.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        self.s.clear_gh_calls()
        return self.spec_log(n, "--body-file", str(body), *args, env=env)

    def comments(self, n="54"):
        return self.s.gh_state_now()["issues"][n].get("comments", [])

    def writes(self):
        return [c for c in self.s.gh_calls()
                if c[:2] == ["issue", "comment"] or (c[0] == "api" and "PATCH" in c)]

    def patched_ids(self):
        return [c[c.index("PATCH") + 1].rsplit("/", 1)[-1] for c in self.writes()
                if "PATCH" in c]


class Create(SpecLog):
    def test_no_spec_log_creates_one_comment_starting_with_the_marker(self):
        out = self.write("## Spec log\n\n- **Step:** 2\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.writes()), 1)
        self.assertEqual(self.writes()[0][:3], ["issue", "comment", "54"])
        self.assertIn("--body-file", self.writes()[0])
        [made] = self.comments()
        self.assertEqual(made["body"].splitlines()[0], MARKER)
        self.assertEqual(made["body"], f"{MARKER}\n## Spec log\n\n- **Step:** 2\n")
        self.assertIn(f"{URL}1000", out.stdout)


class Replace(SpecLog):
    def test_a_later_hand_back_is_left_alone_and_the_spec_log_patched(self):
        self.issues([comment(7, "## Coverage map\n"),
                     comment(8, f"{MARKER}\n## Spec log\n\n- **Step:** 2\n"),
                     comment(9, "Hand-back: done.\n")])
        out = self.write("## Spec log\n\n- **Step:** 4\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len(self.writes()), 1, self.writes())
        [patch] = self.writes()
        self.assertEqual(patch[:4], ["api", "-X", "PATCH",
                                     "repos/{owner}/{repo}/issues/comments/8"])
        self.assertNotIn("9", self.patched_ids())
        self.assertFalse(any(c[:2] == ["issue", "comment"] for c in self.s.gh_calls()))
        bodies = [c["body"] for c in self.comments()]
        self.assertEqual(bodies, ["## Coverage map\n",
                                  f"{MARKER}\n## Spec log\n\n- **Step:** 4\n",
                                  "Hand-back: done.\n"])
        self.assertIn(f"{URL}8", out.stdout)

    def test_a_body_that_already_starts_with_the_marker_gets_no_second_one(self):
        self.issues([comment(8, f"{MARKER}\nold\n")])
        out = self.write(f"{MARKER}\nnew\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual([c["body"] for c in self.comments()], [f"{MARKER}\nnew\n"])

    def test_the_marker_on_a_later_line_is_not_a_spec_log(self):
        quoted = f"The orchestrator's log starts with\n{MARKER}\nas its first line.\n"
        self.issues([comment(8, quoted)])
        out = self.write("## Spec log\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.patched_ids(), [])
        self.assertEqual([c["body"] for c in self.comments()],
                         [quoted, f"{MARKER}\n## Spec log\n"])


class Read(SpecLog):
    def test_no_body_prints_the_spec_log_without_the_marker(self):
        self.issues([comment(8, f"{MARKER}\n## Spec log\n\n- **Step:** 4\n"),
                     comment(9, "Hand-back: done.\n")])
        out = self.spec_log("54")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, "## Spec log\n\n- **Step:** 4\n")
        self.assertEqual(self.writes(), [])

    def test_no_spec_log_exits_non_zero_saying_so(self):
        self.issues([comment(9, "Hand-back: done.\n")])
        out = self.spec_log("54")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("no Spec log on #54", out.stderr)
        self.assertEqual(out.stdout, "")


class TwoSpecLogs(SpecLog):
    def setUp(self):
        super().setUp()
        self.issues([comment(8, f"{MARKER}\nolder\n"), comment(9, "Hand-back.\n"),
                     comment(10, f"{MARKER}\nnewer\n")])

    def test_updates_the_newest_and_warns_naming_the_other(self):
        out = self.write("latest\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.patched_ids(), ["10"])
        self.assertEqual(len(self.writes()), 1)
        self.assertIn(f"{URL}8", out.stderr)
        self.assertEqual(out.stderr.count("warning"), 1, out.stderr)
        self.assertEqual([c["body"] for c in self.comments()],
                         [f"{MARKER}\nolder\n", "Hand-back.\n", f"{MARKER}\nlatest\n"])

    def test_reading_prints_the_newest_and_warns_naming_the_other(self):
        out = self.spec_log("54")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, "newer\n")
        self.assertIn(f"{URL}8", out.stderr)


class NotASpec(SpecLog):
    def test_an_issue_without_the_spec_label_is_refused_naming_the_label(self):
        self.issues([], labels=("enhancement",))
        out = self.write("## Spec log\n")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("`spec`", out.stderr)
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.comments(), [])

    def test_a_ticket_number_is_refused(self):
        out = self.write("## Spec log\n", n="59")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("#59", out.stderr)
        self.assertIn("`spec`", out.stderr)
        self.assertEqual(self.writes(), [])


class Arguments(SpecLog):
    def test_a_non_ascii_digit_prints_usage_and_exits_2(self):
        out = self.spec_log("\u00b2")
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("usage: scripts/spec-log", out.stderr)
        self.assertNotIn("Traceback", out.stderr)


class FailedWrites(SpecLog):
    def test_a_create_that_errors_but_landed_is_not_posted_twice(self):
        self.s.set_gh(land_then_fail={"issue comment": 1})
        out = self.write("## Spec log\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(len([c for c in self.writes() if c[:2] == ["issue", "comment"]]), 1)
        self.assertEqual([c["body"] for c in self.comments()], [f"{MARKER}\n## Spec log\n"])
        self.assertIn(f"{URL}1000", out.stdout)

    def test_a_create_that_errors_and_did_not_land_is_retried_once_after_a_list(self):
        self.s.set_gh(fail_times={"issue comment": 1})
        out = self.write("## Spec log\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        calls = [c[:2] for c in self.s.gh_calls()]
        creates = [i for i, c in enumerate(calls) if c == ["issue", "comment"]]
        self.assertEqual(len(creates), 2)
        between = calls[creates[0] + 1:creates[1]]
        self.assertTrue(any(c[0] == "api" for c in between), calls)
        self.assertEqual([c["body"] for c in self.comments()], [f"{MARKER}\n## Spec log\n"])

    def test_a_create_that_keeps_failing_exits_non_zero_after_one_retry(self):
        self.s.set_gh(fail=["issue comment"])
        out = self.write("## Spec log\n")
        self.assertNotEqual(out.returncode, 0)
        self.assertEqual(len([c for c in self.writes() if c[:2] == ["issue", "comment"]]), 2)
        self.assertEqual(self.comments(), [])


# #138: every gh call has a timeout. STARTER_GH_TIMEOUT=1 replaces each bound, so a
# fake gh that hangs (60 s) is stopped at about 1 s.
FAST = {workflow.GH_TIMEOUT_SETTING: "1"}
READ = "api repos/{owner}/{repo}/issues/54"


class GhTimeouts(SpecLog):
    def timed_out(self, out, call):
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(f"`{shlex.join(['gh', *call.split()])}", out.stderr)
        self.assertIn("stopped at the 1s deadline", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertLess(out.seconds, 30)

    def test_a_read_that_times_out_exits_1_writing_nothing(self):
        self.issues(comments=[comment(7, f"{MARKER}\nold")])
        for prefix in (READ, f"{READ}/comments"):
            for args in ((), ("--body-file",)):
                with self.subTest(prefix=prefix, args=args):
                    self.s.set_gh(hang=[prefix])
                    out = (self.write("new", env=FAST) if args
                           else self.spec_log("54", env=FAST))
                    self.timed_out(out, prefix)
                    self.assertEqual(self.writes(), [])

    def test_a_replace_that_times_out_is_maybe_made_and_safe_to_run_again(self):
        self.issues(comments=[comment(7, f"{MARKER}\nold")])
        self.s.set_gh(hang=["api -X PATCH"])
        out = self.write("new", env=FAST)
        self.timed_out(out, "api -X PATCH")
        self.assertIn("may have been replaced", out.stderr)

    def test_a_create_that_landed_then_timed_out_is_looked_up_not_posted_again(self):
        self.s.set_gh(land_then_hang={"issue comment": 1})
        out = self.write("## Spec log\n", env=FAST)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("stopped at the 1s deadline", out.stderr)
        self.assertIn("but the Spec log was created", out.stderr)
        calls = [c[:2] for c in self.s.gh_calls()]
        create = calls.index(["issue", "comment"])
        self.assertEqual(calls.count(["issue", "comment"]), 1)
        self.assertEqual(calls[create + 1][0], "api")  # the look after the timeout
        self.assertEqual([c["body"] for c in self.comments()], [f"{MARKER}\n## Spec log\n"])
        self.assertIn(f"{URL}1000", out.stdout)

    def test_a_create_that_keeps_timing_out_looks_before_its_one_retry(self):
        self.s.set_gh(hang=["issue comment"])
        out = self.write("## Spec log\n", env=FAST)
        self.timed_out(out, "issue comment 54")
        calls = [c[:2] for c in self.s.gh_calls()]
        creates = [i for i, c in enumerate(calls) if c == ["issue", "comment"]]
        self.assertEqual(len(creates), 2)
        self.assertEqual(calls[creates[0] + 1][0], "api")
        self.assertEqual(calls[creates[1] + 1:][:1], [calls[creates[0] + 1]])
        self.assertEqual(self.comments(), [])

    def test_a_bad_setting_exits_2_naming_it_and_only_when_gh_runs(self):
        out = self.write("x", env={workflow.GH_TIMEOUT_SETTING: "0"})
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("STARTER_GH_TIMEOUT", out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(self.s.gh_calls(), [])
        missing = str(self.s.root / "missing.md")  # refused before any gh call
        out = self.spec_log("54", "--body-file", missing, env={workflow.GH_TIMEOUT_SETTING: "0"})
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("missing.md", out.stderr)


class Pages(SpecLog):
    def test_comments_across_two_pages_are_all_searched(self):
        self.s.set_gh(page_size=2)
        self.issues([comment(7, "a\n"), comment(8, "b\n"),
                     comment(9, f"{MARKER}\non page two\n")])
        out = self.spec_log("54")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, "on page two\n")
        listed = [c for c in self.s.gh_calls() if c[0] == "api" and c[1].endswith("/comments")]
        self.assertTrue(listed and all("--paginate" in c and "--slurp" in c for c in listed))
        out = self.write("updated\n")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.patched_ids(), ["9"])


class LooseMarker(SpecLog):
    """A web-UI edit can leave a trailing space or a byte-order mark on the marker line."""

    def test_a_marker_with_trailing_space_or_bom_is_still_the_spec_log(self):
        for first in (f"{MARKER} ", f"\ufeff{MARKER}", f"{MARKER}\t\r"):
            with self.subTest(first=first):
                self.issues([comment(8, f"{first}\nold\n"), comment(9, "Hand-back.\n")])
                out = self.write("new\n")
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertEqual(self.patched_ids(), ["8"])
                self.assertEqual(len(self.writes()), 1)
                self.assertEqual(self.spec_log("54").stdout, "new\n")

    def test_a_body_file_whose_first_line_is_a_loose_marker_gets_no_second_one(self):
        for first in (f"{MARKER}  ", f"\ufeff{MARKER}"):
            with self.subTest(first=first):
                self.issues([])
                out = self.write(f"{first}\nbody\n")
                self.assertEqual(out.returncode, 0, out.stderr)
                [made] = self.comments()
                self.assertEqual(made["body"].count(MARKER), 1, made["body"])
                self.assertEqual(self.spec_log("54").stdout, "body\n")


class Encoding(SpecLog):
    # An ASCII locale with coercion off, so only an explicit utf-8 keeps the text intact
    ASCII = {"LC_ALL": "C", "LANG": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0",
             "PYTHONIOENCODING": ""}

    def test_a_non_ascii_body_round_trips(self):
        text = "## Spec log\n\n- **Next:** café → squash #56 ✓\n"
        out = self.write(text, env=self.ASCII)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.comments()[0]["body"], f"{MARKER}\n{text}")
        out = self.s.run([self.s.repo / "scripts" / "spec-log", "54"], env=self.ASCII)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout, text)

    def test_a_body_file_that_is_not_utf8_is_refused_without_a_traceback(self):
        out = self.write(b"\xff\xfe not utf-8 \xff\n")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertTrue(out.stderr.startswith("spec-log: "), out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        self.assertEqual(self.writes(), [])


if __name__ == "__main__":
    unittest.main()
