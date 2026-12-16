"""scripts/spec-log, run as a process in a throwaway repo with a fake gh.

The sandbox repo holds spec-log and the hooks' workflow.py. Issue #54 is a spec (label
`spec`); #59 is a ticket under it. Expected values come from the ticket that added the
script (claude-starter #59): the marker line `<!-- spec-log -->`, the `gh` calls it
names, and the message "no Spec log on #<spec>"."""
import json
import sys
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import FAST_GH, GhTimedOut, GitSandbox  # noqa: E402
import workflow  # noqa: E402  (gitsandbox put the hooks on the path)

MARKER = "<!-- spec-log -->"
URL = "https://github.com/example/repo/issues/54#issuecomment-"


def comment(cid, body):
    return {"id": cid, "body": body, "html_url": f"{URL}{cid}"}


class SpecLog(unittest.TestCase):
    def setUp(self):
        s = self.s = GitSandbox()
        self.addCleanup(s.close)
        s.install(".claude/hooks/workflow.py", "scripts/lib/check_step.py",
                  "scripts/spec-log")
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
READ = "api repos/{owner}/{repo}/issues/54"


class GhTimeouts(GhTimedOut, SpecLog):
    def test_a_read_that_times_out_exits_1_writing_nothing(self):
        self.issues(comments=[comment(7, f"{MARKER}\nold")])
        for prefix in (READ, f"{READ}/comments"):
            for args in ((), ("--body-file",)):
                with self.subTest(prefix=prefix, args=args):
                    self.s.set_gh(hang=[prefix])
                    out = (self.write("new", env=FAST_GH) if args
                           else self.spec_log("54", env=FAST_GH))
                    self.timed_out(out, prefix)
                    self.assertEqual(self.writes(), [])

    def test_a_replace_that_times_out_is_maybe_made_and_safe_to_run_again(self):
        self.issues(comments=[comment(7, f"{MARKER}\nold")])
        self.s.set_gh(hang=["api -X PATCH"])
        out = self.write("new", env=FAST_GH)
        self.timed_out(out, "api -X PATCH")
        self.assertIn("may have been replaced", out.stderr)

    def test_a_create_that_landed_then_timed_out_is_looked_up_not_posted_again(self):
        self.s.set_gh(land_then_hang={"issue comment": 1})
        out = self.write("## Spec log\n", env=FAST_GH)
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
        out = self.write("## Spec log\n", env=FAST_GH)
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


# The ## Usage table (claude-starter #186). Expected values come from the ticket: the
# heading, the columns, the roles, the `?` for a figure it can't read, and the status
# file the usage gate reads. Times are UTC; SPEC_LOG_NOW is the fake clock, Unix seconds.
HEADER = ("| Subagent | Role | Start (UTC) | End (UTC) | Minutes | Before % | After % "
          "| Difference |")
T0 = 1797423600            # 2026-12-16 12:20:00 UTC
T0_TEXT = "2026-12-16 12:20:00"
T1 = T0 + 47 * 60 + 59     # 47 minutes and 59 seconds later
T1_TEXT = "2026-12-16 13:07:59"
LOG = "## Spec log: #54\n\n**Step:** 4 (Build).\n\n**Next:** squash #59.\n"


class Usage(SpecLog):
    def setUp(self):
        super().setUp()
        self.status = self.s.root / "status.json"
        self.issues([comment(8, f"{MARKER}\n{LOG}")])

    def used(self, value):
        self.status.write_text(json.dumps(
            {"rate_limits": {"five_hour": {"used_percentage": value, "resets_at": T1 + 3600}}}))

    def usage(self, role, label, phase, at=T0, env=None):
        self.s.clear_gh_calls()
        return self.spec_log("54", "--usage", role, label, phase,
                             env={"USAGE_GATE_STATUS_FILE": str(self.status),
                                  "SPEC_LOG_NOW": str(at), **(env or {})})

    def body(self):
        [log] = [c for c in self.comments() if c["body"].startswith(MARKER)]
        return log["body"][len(MARKER) + 1:]

    def rows(self):
        lines = self.body().split("## Usage\n", 1)[1].splitlines()
        return [line for line in lines if line.startswith("| ") and line != HEADER]

    def ok(self, out):
        self.assertEqual(out.returncode, 0, out.stderr)


class UsageBefore(Usage):
    def test_the_first_before_creates_the_table_after_the_untouched_body(self):
        self.used(41)
        out = self.usage("implementer", "#59", "before")
        self.ok(out)
        self.assertEqual(out.stderr, "")
        self.assertEqual(self.body(), LOG + "\n## Usage\n\n"
                         "Other agents share the five-hour usage window, so each difference "
                         "is an upper bound on what its subagent used.\n\n"
                         f"{HEADER}\n|---|---|---|---|---|---|---|---|\n"
                         f"| #59 | implementer | {T0_TEXT} |  |  | 41 |  |  |\n")
        self.assertEqual(self.patched_ids(), ["8"])
        self.assertIn(f"{URL}8", out.stdout)

    def test_a_later_before_appends_a_row_below_the_last(self):
        self.used(41)
        self.ok(self.usage("implementer", "#59", "before"))
        self.used(42.5)
        self.ok(self.usage("implementer", "#60", "before", at=T1))
        self.assertEqual(self.rows(), [
            f"| #59 | implementer | {T0_TEXT} |  |  | 41 |  |  |",
            f"| #60 | implementer | {T1_TEXT} |  |  | 42.5 |  |  |"])

    def test_text_outside_the_section_is_byte_identical(self):
        before = "## Spec log\n\nStep 4,  two spaces\t and a tab.  \n\n\n"
        after = "## Deferred findings\n\n- #59 Spec: a stale line \u2192 fix\n\n\n"
        table = (f"## Usage\n\nNote.\n\n{HEADER}\n|---|---|---|---|---|---|---|---|\n"
                 f"| #59 | implementer | {T0_TEXT} |  |  | 41 |  |  |\n\n")
        self.issues([comment(8, f"{MARKER}\n{before}{table}{after}")])
        self.used(50)
        self.ok(self.usage("review", "#59", "before", at=T1))
        self.assertEqual(self.body(), before + table[:-1]
                         + f"| #59 | review | {T1_TEXT} |  |  | 50 |  |  |\n\n" + after)

    def test_a_body_with_no_final_newline_gets_one_before_the_table(self):
        self.issues([comment(8, f"{MARKER}\n## Spec log")])
        self.used(3)
        self.ok(self.usage("squash", "#59", "before"))
        self.assertTrue(self.body().startswith("## Spec log\n\n## Usage\n\n"), self.body())

    def test_a_level_two_usage_heading_with_trailing_space_is_the_section(self):
        self.issues([comment(8, f"{MARKER}\n## Usage  \n\n{HEADER}\n"
                                 "|---|---|---|---|---|---|---|---|\n")])
        self.used(3)
        self.ok(self.usage("retro", "#54", "before"))
        self.assertEqual(self.body().count("## Usage"), 1)
        self.assertTrue(self.body().endswith(
            f"|---|---|---|---|---|---|---|---|\n| #54 | retro | {T0_TEXT} |  |  | 3 |  |  |\n"),
            self.body())


class UsageAfter(Usage):
    def test_after_completes_the_open_row_with_its_label_not_the_newest(self):
        self.used(40)
        self.ok(self.usage("implementer", "#59", "before"))
        self.used(41)
        self.ok(self.usage("implementer", "#60", "before"))
        self.used(52.4)
        out = self.usage("implementer", "#59", "after", at=T1)
        self.ok(out)
        self.assertEqual(self.rows(), [
            f"| #59 | implementer | {T0_TEXT} | {T1_TEXT} | 47 | 40 | 52.4 | 12.4 |",
            f"| #60 | implementer | {T0_TEXT} |  |  | 41 |  |  |"])

    def test_after_takes_the_latest_open_row_of_that_role_and_label(self):
        self.used(10)
        self.ok(self.usage("review", "#59", "before"))
        self.used(12)
        self.ok(self.usage("review", "#59", "after", at=T0 + 60))
        self.ok(self.usage("review", "#59", "before", at=T0 + 120))
        self.ok(self.usage("implementer", "#59", "before", at=T0 + 120))
        self.used(15)
        self.ok(self.usage("review", "#59", "after", at=T0 + 600))
        self.assertEqual(self.rows(), [
            f"| #59 | review | {T0_TEXT} | 2026-12-16 12:21:00 | 1 | 10 | 12 | 2 |",
            "| #59 | review | 2026-12-16 12:22:00 | 2026-12-16 12:30:00 | 8 | 12 | 15 | 3 |",
            "| #59 | implementer | 2026-12-16 12:22:00 |  |  | 12 |  |  |"])

    def test_a_label_with_spaces_matches_whole(self):
        self.used(10)
        self.ok(self.usage("implementer", "#59 fix 1", "before"))
        self.used(11)
        self.ok(self.usage("implementer", "#59 fix 1", "after", at=T1))
        self.assertEqual(self.rows(), [
            f"| #59 fix 1 | implementer | {T0_TEXT} | {T1_TEXT} | 47 | 10 | 11 | 1 |"])

    def test_after_with_no_open_row_exits_1_naming_role_and_label_and_its_fix_works(self):
        self.used(10)
        self.ok(self.usage("implementer", "#59", "before"))
        for role, label in (("review", "#59"), ("implementer", "#60")):
            with self.subTest(role=role, label=label):
                out = self.usage(role, label, "after")
                self.assertEqual(out.returncode, 1, out.stderr)
                self.assertIn(f"`{role}`", out.stderr)
                self.assertIn(f"`{label}`", out.stderr)
                self.assertNotIn("Traceback", out.stderr)
                self.assertEqual(self.writes(), [])
        # the refusal's fix, as worded: record its `before` first
        self.assertIn("--usage review '#59' before", self.usage("review", "#59", "after").stderr)
        self.ok(self.usage("review", "#59", "before"))
        self.ok(self.usage("review", "#59", "after", at=T1))

    def test_after_on_a_closed_row_exits_1(self):
        self.used(10)
        self.ok(self.usage("squash", "#59", "before"))
        self.ok(self.usage("squash", "#59", "after"))
        out = self.usage("squash", "#59", "after")
        self.assertEqual(out.returncode, 1, out.stderr)

    def test_after_with_no_table_exits_1(self):
        self.used(10)
        out = self.usage("fixer", "#54", "after")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("`fixer`", out.stderr)
        self.assertIn("`#54`", out.stderr)
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.body(), LOG)


class UsageUnreadable(Usage):
    def cases(self):
        yield "a missing file", None
        yield "a file that is not JSON", "{not json"
        yield "a JSON array", "[1, 2]"
        yield "no rate_limits", json.dumps({"model": "x"})
        for value in (None, "41", True, -1, float("nan")):
            yield f"used_percentage {value!r}", json.dumps(
                {"rate_limits": {"five_hour": {"used_percentage": value}}})
        yield "no used_percentage", json.dumps({"rate_limits": {"five_hour": {}}})

    def test_an_unreadable_figure_records_a_question_mark_warns_and_exits_0(self):
        for name, text in self.cases():
            with self.subTest(name):
                self.issues([comment(8, f"{MARKER}\n{LOG}")])
                self.status.unlink(missing_ok=True)
                if text is not None:
                    self.status.write_text(text)
                out = self.usage("implementer", "#59", "before")
                self.ok(out)
                self.assertIn("spec-log: warning:", out.stderr)
                self.assertIn(str(self.status), out.stderr)
                self.assertEqual(self.rows(),
                                 [f"| #59 | implementer | {T0_TEXT} |  |  | ? |  |  |"])

    def test_an_unreadable_after_figure_closes_the_row_with_question_marks(self):
        self.used(10)
        self.ok(self.usage("implementer", "#59", "before"))
        self.status.unlink()
        out = self.usage("implementer", "#59", "after", at=T1)
        self.ok(out)
        self.assertIn("spec-log: warning:", out.stderr)
        self.assertEqual(self.rows(),
                         [f"| #59 | implementer | {T0_TEXT} | {T1_TEXT} | 47 | 10 | ? | ? |"])

    def test_with_the_setting_unset_it_reads_the_status_file_under_home(self):
        home = self.s.root / ".claude"
        home.mkdir()
        (home / "statusline-input.json").write_text(json.dumps(
            {"rate_limits": {"five_hour": {"used_percentage": 77}}}))
        self.ok(self.usage("retro", "#54", "before", env={"USAGE_GATE_STATUS_FILE": ""}))
        self.assertEqual(self.rows(), [f"| #54 | retro | {T0_TEXT} |  |  | 77 |  |  |"])


class UsageArguments(Usage):
    def test_each_role_is_accepted(self):
        self.used(1)
        for role in ("implementer", "review", "fixer", "retro", "squash"):
            with self.subTest(role):
                self.ok(self.usage(role, "#59", "before"))
        self.assertEqual([r.split(" | ")[1] for r in self.rows()],
                         ["implementer", "review", "fixer", "retro", "squash"])

    def test_an_unknown_role_exits_2_naming_the_five(self):
        out = self.usage("orchestrator", "#59", "before")
        self.assertEqual(out.returncode, 2, out.stderr)
        for role in ("implementer", "review", "fixer", "retro", "squash"):
            self.assertIn(role, out.stderr)
        self.assertEqual(self.s.gh_calls(), [])

    def test_a_bad_phase_label_or_count_exits_2_with_usage(self):
        for args in (("implementer", "#59", "during"), ("implementer", "", "before"),
                     ("implementer", "a | b", "before"), ("implementer", "a\nb", "before"),
                     ("implementer", "#59")):
            with self.subTest(args=args):
                self.s.clear_gh_calls()
                out = self.spec_log("54", "--usage", *args)
                self.assertEqual(out.returncode, 2, out.stderr)
                self.assertNotIn("Traceback", out.stderr)
                self.assertEqual(self.s.gh_calls(), [])

    def test_a_fake_clock_that_is_not_unix_seconds_exits_2_naming_it(self):
        for bad in ("soon", "-5", "1.5", ""):
            with self.subTest(bad=bad):
                out = self.usage("implementer", "#59", "before", env={"SPEC_LOG_NOW": bad})
                self.assertEqual(out.returncode, 2, out.stderr)
                self.assertIn("SPEC_LOG_NOW", out.stderr)
                self.assertEqual(self.s.gh_calls(), [])

    def test_no_spec_log_exits_1_writing_nothing(self):
        self.issues([comment(9, "Hand-back.\n")])
        self.used(1)
        out = self.usage("implementer", "#59", "before")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("no Spec log on #54", out.stderr)
        self.assertEqual(self.writes(), [])

    def test_a_ticket_number_is_refused(self):
        self.used(1)
        out = self.s.run([self.s.repo / "scripts" / "spec-log", "59", "--usage", "implementer",
                          "#59", "before"], env={"USAGE_GATE_STATUS_FILE": str(self.status)})
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("`spec`", out.stderr)


class UsageGhFailures(GhTimedOut, Usage):
    def test_a_read_that_times_out_exits_1_writing_nothing(self):
        self.used(1)
        for prefix in (READ, f"{READ}/comments"):
            with self.subTest(prefix=prefix):
                self.s.set_gh(hang=[prefix])
                out = self.usage("implementer", "#59", "before", env=FAST_GH)
                self.timed_out(out, prefix)
                self.assertEqual(self.writes(), [])

    def test_a_replace_that_times_out_may_have_landed(self):
        self.used(1)
        self.s.set_gh(hang=["api -X PATCH"])
        out = self.usage("implementer", "#59", "before", env=FAST_GH)
        self.timed_out(out, "api -X PATCH")
        self.assertIn("may have been recorded", out.stderr)

    def test_a_gh_error_exits_1_without_a_traceback(self):
        self.used(1)
        self.s.set_gh(fail=["api -X PATCH"])
        out = self.usage("implementer", "#59", "before")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertTrue(out.stderr.startswith("spec-log: "), out.stderr)
        self.assertNotIn("Traceback", out.stderr)


class FullRewriteKeepsUsage(Usage):
    def setUp(self):
        super().setUp()
        self.used(41)
        self.ok(self.usage("implementer", "#59", "before"))
        self.table = "## Usage\n" + self.body().split("## Usage\n", 1)[1]

    def test_a_new_body_with_no_usage_section_carries_the_table_over(self):
        out = self.write("## Spec log: #54\n\n**Step:** 5 (Squash).\n")
        self.ok(out)
        self.assertEqual(self.body(), "## Spec log: #54\n\n**Step:** 5 (Squash).\n\n" + self.table)

    def test_a_new_body_with_a_usage_section_keeps_the_live_table(self):
        mine = f"## Spec log\n\n## Usage\n\nNote.\n\n{HEADER}\n|---|---|---|---|---|---|---|---|\n"
        out = self.write(mine)
        self.ok(out)
        self.assertEqual(self.body(), "## Spec log\n\n" + self.table)

    def test_the_carried_table_still_takes_after(self):
        self.ok(self.write("## Spec log: #54\n\n**Step:** 5.\n\n## Next\n\nsquash #59\n"))
        self.used(45)
        self.ok(self.usage("implementer", "#59", "after", at=T1))
        self.assertTrue(self.body().startswith(
            "## Spec log: #54\n\n**Step:** 5.\n\n## Next\n\nsquash #59\n\n## Usage\n"))
        self.assertEqual(self.rows(), [
            f"| #59 | implementer | {T0_TEXT} | {T1_TEXT} | 47 | 41 | 45 | 4 |"])


class UsageReviewFixes(GhTimedOut, Usage):
    """The three Blocking findings of #186's Correctness review."""

    SEP = "|---|---|---|---|---|---|---|---|"

    def test_a_body_with_no_final_newline_keeps_one_section_and_one_row_per_line(self):
        open_row = f"| #59 | implementer | {T0_TEXT} |  |  | 41 |  |  |"
        for name, tail in (("ending in a row", f"{HEADER}\n{self.SEP}\n{open_row}"),
                           ("ending in the heading", ""), ("ending in the note", "Note.")):
            with self.subTest(name):
                usage = "## Usage" + (f"\n\nNote.\n\n{tail}" if tail and tail != "Note."
                                      else "\n\nNote." if tail else "")
                self.issues([comment(8, f"{MARKER}\n## Spec log\n\n{usage}")])
                self.used(50)
                self.ok(self.usage("review", "#59", "before", at=T1))
                body = self.body()
                self.assertEqual(body.count("## Usage"), 1, body)
                self.assertEqual(body.count(HEADER), 1, body)
                self.assertIn(f"\n| #59 | review | {T1_TEXT} |  |  | 50 |  |  |\n", body)
                for line in body.splitlines():
                    if line.startswith("|"):
                        self.assertEqual(line.count("|"), 9, line)

    def test_a_rerun_before_that_landed_adds_no_row_and_exits_0(self):
        self.used(41)
        self.ok(self.usage("implementer", "#59", "before"))
        landed = self.body()
        self.used(43)
        out = self.usage("implementer", "#59", "before", at=T1)
        self.ok(out)
        self.assertIn("already", out.stderr)
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.body(), landed)

    def test_a_rerun_after_that_landed_changes_no_row(self):
        self.used(41)
        self.ok(self.usage("implementer", "#59", "before"))
        self.ok(self.usage("implementer", "#59", "after", at=T1))
        landed = self.body()
        out = self.usage("implementer", "#59", "after", at=T1 + 600)
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.body(), landed)

    def test_a_usage_write_that_times_out_says_to_look_before_rerunning(self):
        self.used(1)
        self.s.set_gh(hang=["api -X PATCH"])
        out = self.usage("implementer", "#59", "before", env=FAST_GH)
        self.timed_out(out, "api -X PATCH")
        self.assertIn("scripts/spec-log 54", out.stderr)
        self.assertNotIn("replaces it in place", out.stderr)

    def test_a_stale_body_file_never_changes_a_usage_row(self):
        self.used(41)
        self.ok(self.usage("implementer", "#59", "before"))
        saved = self.spec_log("54").stdout
        self.used(45)
        self.ok(self.usage("implementer", "#59", "after", at=T1))
        live = self.rows()
        self.ok(self.write(saved.replace("**Step:** 4", "**Step:** 5")))
        self.assertEqual(self.rows(), live)
        self.assertEqual(self.body().count("## Usage"), 1)
        self.assertIn("**Step:** 5", self.body())

    def test_a_body_file_usage_section_is_dropped_when_there_is_no_live_table(self):
        mine = (f"## Spec log\n\n## Usage\n\nNote.\n\n{HEADER}\n{self.SEP}\n"
                "| x | review | a |  |  | 1 |  |  |\n\n## Next\n\nsquash\n")
        self.ok(self.write(mine))
        self.assertEqual(self.body(), "## Spec log\n\n## Next\n\nsquash\n")

    def test_a_body_file_with_two_usage_sections_leaves_exactly_one(self):
        self.used(41)
        self.ok(self.usage("implementer", "#59", "before"))
        live = self.rows()
        mine = (f"## Spec log\n\n## Usage\n\nNote.\n\n{HEADER}\n{self.SEP}\n\n"
                "## Usage\n\nold dup\n")
        self.ok(self.write(mine))
        self.assertEqual(self.body().count("## Usage"), 1, self.body())
        self.assertNotIn("old dup", self.body())
        self.assertEqual(self.rows(), live)
        self.used(45)
        self.ok(self.usage("implementer", "#59", "after", at=T1))
        self.assertEqual(self.rows(), [
            f"| #59 | implementer | {T0_TEXT} | {T1_TEXT} | 47 | 41 | 45 | 4 |"])

    def test_a_no_op_before_names_the_open_rows_start_and_used_percentage(self):
        self.used(41)
        self.ok(self.usage("implementer", "#59", "before"))
        out = self.usage("implementer", "#59", "before", at=T1)
        self.ok(out)
        self.assertIn(T0_TEXT, out.stderr)
        self.assertIn("41%", out.stderr)


class UsageRobustness(Usage):
    """The whole-spec review of #171, item 17: after any write the Spec log has exactly
    one `## Usage` section, no --body-file write changes a usage row, and no row is ever
    dropped."""

    SEP = "|---|---|---|---|---|---|---|---|"
    ROW_A = f"| #59 | implementer | {T0_TEXT} |  |  | 41 |  |  |"
    ROW_B = f"| #60 | review | {T0_TEXT} | {T1_TEXT} | 47 | 41 | 45 | 4 |"

    def table(self, *rows):
        return f"## Usage\n\nNote.\n\n{HEADER}\n{self.SEP}\n" + "".join(r + "\n" for r in rows)

    # (a)
    def test_a_usage_heading_inside_a_fence_in_a_body_file_is_kept_whole(self):
        fenced = ("## Spec log\n\n```md\n## Usage\n\n| a | b |\n```\n\n"
                  "~~~\n## Usage\n~~~\n\n## Next\n\nsquash\n")
        self.ok(self.write(fenced))
        self.assertEqual(self.body(), fenced)

    def test_a_fenced_usage_heading_in_the_live_log_is_not_the_section(self):
        fenced = "## Spec log\n\n```\n## Usage\n```\n"
        self.issues([comment(8, f"{MARKER}\n{fenced}")])
        self.used(3)
        self.ok(self.usage("squash", "#59", "before"))
        self.assertTrue(self.body().startswith(fenced + "\n## Usage\n"), self.body())

    # (b)
    def test_two_live_usage_sections_merge_into_one_keeping_every_row_on_usage(self):
        two = (f"## Spec log\n\n{self.table(self.ROW_A)}\n## Next\n\nsquash\n\n"
               f"{self.table(self.ROW_B)}")
        self.issues([comment(8, f"{MARKER}\n{two}")])
        self.used(50)
        self.ok(self.usage("fixer", "#54", "before", at=T1))
        self.assertEqual(self.body().count("## Usage"), 1, self.body())
        self.assertEqual(self.rows(), [self.ROW_A, self.ROW_B,
                                       f"| #54 | fixer | {T1_TEXT} |  |  | 50 |  |  |"])
        self.assertIn("## Next\n\nsquash\n", self.body())

    def test_two_live_usage_sections_merge_into_one_keeping_every_row_on_body_file(self):
        two = f"{self.table(self.ROW_A)}\n## Next\n\nx\n\n{self.table(self.ROW_B)}"
        self.issues([comment(8, f"{MARKER}\n## Spec log\n\n{two}")])
        self.ok(self.write("## Spec log\n\n**Step:** 5.\n"))
        self.assertEqual(self.body().count("## Usage"), 1, self.body())
        self.assertEqual(self.rows(), [self.ROW_A, self.ROW_B])

    # Round 2, R1: a fence the body never closes would swallow the appended table.
    def test_a_body_whose_fence_never_closes_is_refused_and_no_row_is_lost(self):
        self.issues([comment(8, f"{MARKER}\n## Spec log\n\n{self.table(self.ROW_A)}")])
        before = self.body()
        out = self.write("## Spec log\n\n```sh\nscripts/check\n")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("line 3", out.stderr)
        self.assertIn("never closes", out.stderr)
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.body(), before)
        self.used(47)
        self.ok(self.usage("implementer", "#59", "after", at=T1))
        self.ok(self.write("## Spec log\n\n```sh\nscripts/check\n```\n"))
        self.assertEqual(self.body().count("## Usage"), 1, self.body())
        self.assertEqual(self.rows(),
                         [f"| #59 | implementer | {T0_TEXT} | {T1_TEXT} | 47 | 41 | 47 | 6 |"])

    # Round 2, R2: fences are read by check_step's one rule, info string and quotes too.
    def test_fences_follow_the_shared_rule_in_a_body_file(self):
        # a backtick run with a backtick after it opens no fence, so the heading is
        # read (and refused); a fence in a blockquote holds the heading as text
        out = self.write("## Spec log\n\n``` a ` b\n## usage\n")
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("'## usage'", out.stderr)
        quoted = "## Spec log\n\n> ```\n## usage\n> ```\n"
        self.ok(self.write(quoted))
        self.assertTrue(self.body().startswith(quoted), self.body())

    # Round 2, R3: a merge moves only the later usage table's rows, keeping its text.
    def test_merging_keeps_the_later_sections_text_and_moves_only_its_usage_rows(self):
        later = (f"## Usage\n\nKept note.\n\n{HEADER}\n{self.SEP}\n{self.ROW_B}\n\n"
                 "```\n| fenced | line |\n```\n\n### Sub\n\n| Sub | table |\n|---|---|\n"
                 "| s | t |\n")
        self.issues([comment(8, f"{MARKER}\n## Spec log\n\n{self.table(self.ROW_A)}\n"
                                f"## Next\n\nx\n\n{later}")])
        self.used(50)
        self.ok(self.usage("fixer", "#54", "before", at=T1))
        body = self.body()
        self.assertEqual(body.count("## Usage"), 1, body)
        self.assertEqual(self.rows()[:3], [self.ROW_A, self.ROW_B,
                                           f"| #54 | fixer | {T1_TEXT} |  |  | 50 |  |  |"])
        for kept in ("Kept note.", "```\n| fenced | line |\n```", "### Sub",
                     "| Sub | table |\n|---|---|\n| s | t |"):
            self.assertIn(kept, body)

    # (c)
    def test_a_difference_that_rounds_to_zero_prints_0_not_minus_0(self):
        self.used(41)
        self.ok(self.usage("implementer", "#59", "before"))
        self.used(40.98)  # 40.98 - 41 rounds to -0.0
        self.ok(self.usage("implementer", "#59", "after", at=T1))
        self.assertEqual(self.rows(), [
            f"| #59 | implementer | {T0_TEXT} | {T1_TEXT} | 47 | 41 | 41 | 0 |"])

    # (d)
    def test_a_row_goes_into_the_first_table_never_a_later_subsection_table(self):
        later = "### Notes\n\n| Note | Who |\n|---|---|\n| x | y |\n"
        self.issues([comment(8, f"{MARKER}\n## Spec log\n\n{self.table(self.ROW_A)}\n{later}")])
        self.used(50)
        self.ok(self.usage("review", "#59", "before", at=T1))
        new = f"| #59 | review | {T1_TEXT} |  |  | 50 |  |  |"
        self.assertEqual(self.body(),
                         f"## Spec log\n\n{self.table(self.ROW_A, new)}\n{later}")

    # (e)
    def test_a_row_whose_column_count_does_not_match_the_header_is_named(self):
        short = f"| #59 | implementer | {T0_TEXT} |  |  | 41 |"
        self.issues([comment(8, f"{MARKER}\n## Spec log\n\n{self.table(short)}")])
        self.used(50)
        for phase in ("after", "before"):
            with self.subTest(phase=phase):
                out = self.usage("implementer", "#59", phase, at=T1)
                self.assertEqual(out.returncode, 1, out.stderr)
                self.assertIn("6 cells", out.stderr)
                self.assertIn(short, out.stderr)
                self.assertNotIn("before` first", out.stderr)
                self.assertEqual(self.writes(), [])

    # (f): refused, not normalised
    def test_a_usage_heading_of_another_level_or_case_is_refused(self):
        for heading in ("## usage", "### Usage", "# Usage", "## USAGE  "):
            with self.subTest(heading=heading):
                log = f"## Spec log\n\n{heading}\n\nrows\n"
                self.issues([comment(8, f"{MARKER}\n{log}")])
                self.used(3)
                out = self.usage("squash", "#59", "before")
                self.assertEqual(out.returncode, 1, out.stderr)
                self.assertIn(repr(heading), out.stderr)
                self.assertIn("## Usage", out.stderr)
                self.assertEqual(self.writes(), [])
                out = self.write(log)
                self.assertEqual(out.returncode, 1, out.stderr)
                self.assertIn(repr(heading), out.stderr)
                self.assertEqual(self.writes(), [])
                self.assertEqual(self.body(), log)

    # (g)
    def test_a_label_ending_in_a_backslash_exits_2(self):
        out = self.usage("implementer", "#59\\", "before")
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("\\", out.stderr)
        self.assertEqual(self.s.gh_calls(), [])

    # (h)
    def test_an_out_of_range_fake_clock_exits_2_naming_it(self):
        for bad in ("99999999999999999999", "9" * 400):
            with self.subTest(bad=bad[:24]):
                out = self.usage("implementer", "#59", "before", env={"SPEC_LOG_NOW": bad})
                self.assertEqual(out.returncode, 2, out.stderr)
                self.assertIn("SPEC_LOG_NOW", out.stderr)
                self.assertNotIn("Traceback", out.stderr)
                self.assertEqual(self.s.gh_calls(), [])


if __name__ == "__main__":
    unittest.main()
