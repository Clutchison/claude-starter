"""scripts/lib/check_step.py's helpers, called directly: what read_settings
checks holds for every step that reads its settings through it, whether or not
the step goes on to call allowed(); read_text, git_paths and python_files are
how every step reads text, git's paths and the Python files to check."""
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))  # check_d_case, from any cwd
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import subprocess  # noqa: E402

from check_d_case import CheckDCase, remove_tree  # noqa: E402  (remove_tree: gitsandbox's)
from check_step import (ATX_HEADING, CODE_SPAN, LIST_MARKER, added_lines,  # noqa: E402
                        allowed, fenced, git_paths, managed, numbered_lines, prose,
                        python_files, read_settings, read_text, squeeze, tracked,
                        unclosed_fence)

DEFAULTS = {"names": ["x"], "allow": []}


class ReadSettings(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(remove_tree, self.root)

    def settings(self, values):
        folder = Path(self.root, ".claude/checks")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "made-up.json").write_text(json.dumps(values), encoding="utf-8")

    def read(self, defaults=DEFAULTS):
        return read_settings("made-up", defaults, root=self.root)

    def assertExits2(self, *where, defaults=DEFAULTS):
        err = StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as exited:
            self.read(defaults)
        self.assertEqual(exited.exception.code, 2)
        for w in [".claude/checks/made-up.json", *where]:
            self.assertIn(w, err.getvalue())

    # Review of #73, 10: no step can skip the allow-entry check.
    def test_a_bad_allow_entry_exits_2_without_allowed_being_called(self):
        for entry in ["name", {"value": "name"}, {"value": 1, "reason": "why"}]:
            with self.subTest(entry=entry):
                self.settings({"allow": [entry]})
                self.assertExits2('"allow"')

    def test_an_allow_entry_with_other_keys_is_read(self):
        self.settings({"allow": [{"value": " a  b ", "reason": "why", "until": "v2"}]})
        self.assertEqual(allowed(self.read()), {"a b"})

    def test_squeeze_makes_each_whitespace_run_one_space_and_trims_the_ends(self):
        self.assertEqual(squeeze(" \ta  b\n c "), "a b c")

    # Review of #65, 5: a whole-number default takes only a whole number.
    def test_a_whole_number_default_rejects_a_fraction_and_true(self):
        for value in (22.5, True):
            with self.subTest(value=value):
                self.settings({"limit": value})
                self.assertExits2('"limit" must be a whole number', defaults={"limit": 22})

    def test_a_fractional_default_takes_any_number(self):
        for value in (1, 0.25):
            self.settings({"ratio": value})
            self.assertEqual(self.read({"ratio": 0.5})["ratio"], value)

    def test_an_absent_file_gives_the_defaults_and_its_path(self):
        settings = self.read()
        self.assertEqual(settings, DEFAULTS)
        self.assertEqual(settings.path, ".claude/checks/made-up.json")

    # Review of #107, 3: a step can tell a key the file set from a default,
    # even one set to the default's own value.
    def test_given_holds_only_the_keys_the_file_set(self):
        self.assertEqual(self.read().given, frozenset())
        self.settings({"allow": DEFAULTS["allow"]})
        settings = self.read()
        self.assertEqual(settings.given, frozenset({"allow"}))
        self.assertEqual(settings, DEFAULTS)

    # Whole-spec review of #88, 9: one file is named one way, by its repo path,
    # whatever is wrong with it.
    def test_a_file_that_cannot_be_read_as_json_is_named_by_its_repo_path(self):
        for data in (b"caf\xe9", b"{", b"[1]"):
            with self.subTest(data=data):
                folder = Path(self.root, ".claude/checks")
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "made-up.json").write_bytes(data)
                err = StringIO()
                with redirect_stderr(err), self.assertRaises(SystemExit):
                    self.read()
                self.assertTrue(err.getvalue().startswith(".claude/checks/made-up.json: "),
                                err.getvalue())


class Tracked(CheckDCase, unittest.TestCase):
    def test_it_lists_tracked_files_from_root_under_the_pathspec(self):
        for rel in ["a.md", "sub/b.md", "sub/c.txt"]:
            self.write(rel, "x\n")
        self.write("loose.md", "x\n", track=False)
        self.assertEqual(sorted(tracked(self.root)), ["a.md", "sub/b.md", "sub/c.txt"])
        self.assertEqual(tracked(self.root, ".", ":(exclude)sub/c.txt"), ["a.md", "sub/b.md"])
        self.assertEqual(sorted(tracked(self.root, untracked=True)),
                         ["a.md", "loose.md", "sub/b.md", "sub/c.txt"])
        (self.root / ".gitignore").write_text("ignored.md\n")
        (self.root / "ignored.md").write_text("x\n")
        self.assertEqual(sorted(tracked(self.root, "ignored.md", "loose.md", untracked=True)),
                         ["loose.md"])

    def test_outside_a_git_checkout_it_exits_2(self):
        err = StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as exited:
            tracked(self.root / "nowhere")
        self.assertEqual(exited.exception.code, 2)
        self.assertIn("git ls-files failed", err.getvalue())


def exits_2(test, call, *where):
    """call() exits 2, printing each of where on stderr."""
    err = StringIO()
    with redirect_stderr(err), test.assertRaises(SystemExit) as exited:
        call()
    test.assertEqual(exited.exception.code, 2)
    for w in where:
        test.assertIn(w, err.getvalue())


class ReadText(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)

    def test_a_byte_order_mark_is_dropped(self):
        (self.root / "a.md").write_bytes(b"\xef\xbb\xbf# Heading\n")
        self.assertEqual(read_text(self.root / "a.md"), "# Heading\n")

    def test_a_file_that_is_not_utf_8_exits_2_naming_it(self):
        (self.root / "latin.md").write_bytes(b"caf\xe9\n")
        exits_2(self, lambda: read_text(self.root / "latin.md"), "latin.md: not UTF-8")

    def test_a_file_that_is_not_utf_8_can_be_skipped_instead(self):
        (self.root / "latin.md").write_bytes(b"caf\xe9\n")
        self.assertIsNone(read_text(self.root / "latin.md", skip_undecodable=True))

    def test_a_file_that_cannot_be_read_exits_2_naming_it(self):
        exits_2(self, lambda: read_text(self.root / "gone.md"), "gone.md: can't be read")

    # #89 review, 3: a caller reading root / rel names the file by rel.
    def test_a_failure_names_the_file_as_the_caller_says(self):
        (self.root / "latin.md").write_bytes(b"caf\xe9\n")
        err = StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            read_text(self.root / "latin.md", name="docs/latin.md")
        self.assertTrue(err.getvalue().startswith("docs/latin.md: not UTF-8"), err.getvalue())


class NumberedLines(unittest.TestCase):
    # #115: str.splitlines() also splits on these, so every later line's number
    # ran past git's (`git grep -n`) and an editor's.
    def test_only_a_newline_ends_a_line_as_git_numbers_them(self):
        text = ("form\ffeed\n" "lone\rcr\n" "vt\x0bx\n" "fs\x1cx\n" "gs\x1dx\n"
                "rs\x1ex\n" "nel\x85x\n" "ls\u2028x\n" "ps\u2029x\n" "seventh\n")
        self.assertEqual(list(numbered_lines(text)), [
            (1, "form\ffeed"), (2, "lone\rcr"), (3, "vt\x0bx"), (4, "fs\x1cx"),
            (5, "gs\x1dx"), (6, "rs\x1ex"), (7, "nel\x85x"), (8, "ls\u2028x"),
            (9, "ps\u2029x"), (10, "seventh")])

    def test_a_crlf_ending_loses_its_cr_and_a_last_line_needs_no_newline(self):
        self.assertEqual(list(numbered_lines("one\r\ntwo\r\n\nfour\r")),
                         [(1, "one"), (2, "two"), (3, ""), (4, "four")])

    def test_no_text_is_no_lines(self):
        self.assertEqual(list(numbered_lines("")), [])


class Prose(unittest.TestCase):
    def test_fenced_lines_are_left_out_and_the_rest_keep_their_numbers(self):
        text = ("one\n```js\ncode\n```\ntwo\n~~~~\n```\nstill code\n~~~~\n"
                "> ```\n> quoted code\n> ```\nthree\n")
        self.assertEqual(list(prose(text)), [(1, "one"), (5, "two"), (13, "three")])

    def test_a_fence_closes_only_with_its_own_character_at_least_as_long(self):
        text = "````\n```\n~~~~\n````\nafter\n"
        self.assertEqual(list(prose(text)), [(5, "after")])

    def test_a_backtick_run_with_a_backtick_after_it_opens_no_fence(self):
        # CommonMark: a backtick fence's info string holds no backtick
        self.assertEqual(list(prose("``` a ` b\nnext\n")),
                         [(1, "``` a ` b"), (2, "next")])

    def test_an_unclosed_fence_runs_to_the_end(self):
        self.assertEqual(list(prose("one\n```\ntwo\n")), [(1, "one")])

    def test_four_spaces_of_indent_open_no_fence(self):
        self.assertEqual(list(prose("    ```\nnext\n")), [(1, "    ```"), (2, "next")])


class Fenced(unittest.TestCase):
    # #171 review round 2, R1-R2: spec-log reads fences through these.
    def test_each_line_names_the_fence_it_is_part_of(self):
        text = "one\n```sh\ncode\n```\n> ~~~\n> q\n> ~~~\ntwo\n"
        self.assertEqual([opener for _, _, opener in fenced(text)],
                         [None, 2, 2, 2, 5, 5, 5, None])

    def test_unclosed_fence_names_the_line_opening_a_fence_left_open(self):
        for text, want in (("one\n```sh\ncode\n", 2), ("```\ncode", 1),
                           ("a\n```\nb\n```\n", None), ("a\n```\nb\n```", None),
                           ("", None), ("a\n~~~~\n```\n~~~\n", 2),
                           ("> ```\n> q\n", 1), ("``` a ` b\n", None)):
            with self.subTest(text=text):
                self.assertEqual(unclosed_fence(text), want)


class MarkdownPatterns(unittest.TestCase):
    def test_code_span_takes_matching_backtick_runs(self):
        self.assertEqual([m.group(2) for m in CODE_SPAN.finditer("a `x` b ``y ` z`` c")],
                         ["x", "y ` z"])

    def test_atx_heading_gives_its_level_and_text(self):
        for line, hashes, text in (("## Green", "##", "Green"),
                                   ("   ### Wait on CI ###", "###", "Wait on CI"),
                                   ("##", "##", None)):
            with self.subTest(line=line):
                match = ATX_HEADING.fullmatch(line)
                self.assertEqual((match.group(1), match.group(2)), (hashes, text))
        for line in ("    ## code", "##no space", "####### seven", "> ## quoted"):
            with self.subTest(line=line):
                self.assertIsNone(ATX_HEADING.fullmatch(line))

    def test_list_marker_starts_an_item(self):
        item = re.compile(LIST_MARKER + "(.*)")
        for line in ("- a", "* a", "+ a", "1. a", "12) a", "  - a"):
            with self.subTest(line=line):
                self.assertEqual(item.fullmatch(line).group(1), "a")
        for line in ("-a", "a. b", "--- a"):
            with self.subTest(line=line):
                self.assertIsNone(item.fullmatch(line))


class ModuleDocstring(unittest.TestCase):
    # Whole-spec review of #88, 10: the Layer contract points at this list.
    def test_it_names_every_public_function_and_class(self):
        import ast
        import check_step
        tree = ast.parse(read_text(check_step.__file__))
        doc = set(re.findall(r"\w+", ast.get_docstring(tree)))
        public = [node.name for node in tree.body
                  if isinstance(node, (ast.FunctionDef, ast.ClassDef))
                  and not node.name.startswith("_")]
        self.assertEqual([name for name in public if name not in doc], [])


class Managed(unittest.TestCase):
    """Whole-spec review of #88, 2: the managed list 25 and 26 both skip."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)

    def manifest(self, data):
        (self.root / ".claude").mkdir(exist_ok=True)
        (self.root / ".claude/starter.json").write_bytes(data)

    def test_the_manifest_s_managed_list_is_read_from_root(self):
        self.manifest(b'{"managed": ["docs/agents/a.md", "scripts/check"]}')
        self.assertEqual(managed(self.root), {"docs/agents/a.md", "scripts/check"})

    def test_no_manifest_or_no_managed_list_is_none_managed(self):
        self.assertEqual(managed(self.root), set())
        self.manifest(b'{"project": "demo"}')
        self.assertEqual(managed(self.root), set())

    def test_a_manifest_that_is_not_one_json_object_exits_2_naming_it(self):
        for data in (b"caf\xe9", b"{", b"[]"):
            with self.subTest(data=data):
                self.manifest(data)
                err = StringIO()
                with redirect_stderr(err), self.assertRaises(SystemExit) as exited:
                    managed(self.root)
                self.assertEqual(exited.exception.code, 2)
                self.assertTrue(err.getvalue().startswith(".claude/starter.json: "),
                                err.getvalue())


class GitPaths(CheckDCase, unittest.TestCase):
    @unittest.skipIf(os.name == "nt",
                     "Windows file names can't hold a double quote or a non-UTF-8 byte")
    def test_a_path_with_a_space_a_quote_and_a_non_utf_8_byte_comes_back_unchanged(self):
        name = os.fsdecode(b'a "b\xff.md')
        try:
            (self.root / name).write_text("x\n")
        except (OSError, UnicodeEncodeError):
            self.skipTest("this file system takes only UTF-8 names")
        self.git("add", "--", name)
        self.assertEqual(git_paths(self.root, "ls-files"), [name])
        self.assertEqual(tracked(self.root), [name])
        self.assertTrue((self.root / tracked(self.root)[0]).is_file())

    def test_a_git_failure_exits_2_saying_why(self):
        exits_2(self, lambda: git_paths(self.root, "ls-files", "--no-such-option"),
                "git ls-files failed", "no-such-option")


class PythonFiles(CheckDCase, unittest.TestCase):

    def test_py_and_python_shebang_files_are_found_and_binary_and_shell_are_not(self):
        self.write("bin/lib.py", b"x = 1\n")
        self.write("bin/tool", b"#!/usr/bin/env python3\nprint(1)\n")
        self.write("bin/run", b"#!/bin/sh\necho hi\n")
        self.write("bin/blob", b"\x89PNG\r\n\x1a\n\xff\xfe\x00python")
        self.write("bin/empty", b"")
        self.write("other/far.py", b"x = 1\n")
        self.assertEqual(sorted(python_files(self.root, ["bin"])), ["bin/lib.py", "bin/tool"])

    def test_a_path_with_an_excluded_folder_is_left_out(self):
        self.write("t/a.py", b"")
        self.write("t/.agents/b.py", b"")
        self.write("t/x/tests/c.py", b"")
        self.write("t/tests.py", b"")  # a file, not a folder, named like one
        self.assertEqual(sorted(python_files(self.root, ["t"], exclude=(".agents/", "tests"))),
                         ["t/a.py", "t/tests.py"])

    # Whole-spec review of #88, 3: every step that reads the list skips a
    # tracked file deleted from disk (not yet staged), a .py one included.
    def test_a_tracked_file_deleted_from_disk_is_left_out(self):
        self.write("bin/a.py", b"x = 1\n")
        self.write("bin/gone.py", b"x = 1\n")
        self.write("bin/gone-tool", b"#!/usr/bin/env python3\n")
        (self.root / "bin/gone.py").unlink()
        (self.root / "bin/gone-tool").unlink()
        self.assertEqual(python_files(self.root, ["bin"]), ["bin/a.py"])


class AddedLines(CheckDCase, unittest.TestCase):
    """#106: the lines a branch adds since a ref's merge-base with HEAD, the
    working tree included, for checks that read only what changed."""

    def commit(self):
        self.git("commit", "-q", "-m", "x")

    def test_lines_added_since_the_merge_base_are_found_and_unchanged_ones_are_not(self):
        self.write("a.py", "one\ntwo\nthree\n")
        self.write("gone.py", "x\n")
        self.commit()
        self.git("checkout", "-q", "-b", "work")
        self.write("a.py", "one\nTWO\nthree\nfour\n")
        self.commit()
        self.write("a.py", "one\nTWO\nthree\nfour\nfive\n")  # staged, not committed
        (self.root / "b.py").write_text("new\n", encoding="utf-8")
        self.git("add", "-N", "b.py")
        self.git("rm", "-q", "gone.py")
        self.assertEqual(added_lines(self.root, "main"),
                         {"a.py": [(2, "TWO"), (4, "four"), (5, "five")],
                          "b.py": [(1, "new")]})

    def test_a_ref_ahead_of_head_counts_only_the_branch_s_own_lines(self):
        self.write("a.py", "one\n")
        self.commit()
        self.git("checkout", "-q", "-b", "work")
        self.git("checkout", "-q", "main")
        self.write("main.py", "on main only\n")
        self.commit()
        self.git("checkout", "-q", "work")
        self.write("a.py", "one\ntwo\n")
        self.assertEqual(added_lines(self.root, "main"), {"a.py": [(2, "two")]})

    def test_a_pathspec_limits_the_files(self):
        self.write("a.py", "")
        self.commit()
        self.write("a.py", "x\n")
        self.write("docs/research/b.md", "y\n")
        self.assertEqual(added_lines(self.root, "HEAD", ".", ":(exclude)docs/research/"),
                         {"a.py": [(1, "x")]})

    def test_a_renamed_file_counts_only_its_changed_lines(self):
        self.write("old.py", "".join(f"line {n}\n" for n in range(20)))
        self.commit()
        self.git("mv", "old.py", "new.py")
        (self.root / "new.py").write_text(
            "".join(f"line {n}\n" for n in range(20)) + "added\n", encoding="utf-8")
        self.assertEqual(added_lines(self.root, "HEAD"), {"new.py": [(21, "added")]})

    # Review of #106, 1: one diff's file headers are never read as added lines.
    def test_many_files_in_one_diff_keep_their_own_lines(self):
        self.write("a.py", "a\n")
        self.write("b.py", "b\n")
        self.write("c.py", "c\n")
        self.commit()
        self.write("a.py", "a\n+a2\n")
        self.write("b.py", "")
        self.write("c.py", "c\n++c2\n")
        self.write("d.py", "d\n")
        self.assertEqual(added_lines(self.root, "HEAD"),
                         {"a.py": [(2, "+a2")], "c.py": [(2, "++c2")], "d.py": [(1, "d")]})

    def test_a_file_turned_into_a_symlink_counts_the_link_as_its_one_line(self):
        self.write("a.py", "x\n")
        self.write("z.py", "z\n")
        self.commit()
        (self.root / "a.py").unlink()
        try:
            os.symlink("target", self.root / "a.py")
        except OSError:
            self.skipTest("this file system makes no symlinks")
        self.write("z.py", "z\nz2\n")
        self.assertEqual(added_lines(self.root, "HEAD"),
                         {"a.py": [(1, "target")], "z.py": [(2, "z2")]})

    # Review of #106, 3: paths are from root, not the top, as tracked() gives them.
    def test_from_a_folder_below_the_top_paths_are_from_that_folder(self):
        self.write("sub/a.py", "")
        self.write("top.py", "")
        self.commit()
        self.write("sub/a.py", "x\n")
        self.write("sub/b c.py", "y\n")
        self.write("top.py", "z\n")
        self.assertEqual(added_lines(self.root / "sub", "HEAD"),
                         {"a.py": [(1, "x")], "b c.py": [(1, "y")]})
        self.assertEqual(added_lines(self.root / "sub", "HEAD", "a.py"), {"a.py": [(1, "x")]})

    @unittest.skipIf(os.name == "nt", "Windows file names can't hold a double quote")
    def test_a_path_with_a_space_and_a_quote_arrives_whole(self):
        self.write("a.py", "")
        self.commit()
        self.write('my "dir"/a b.py', "x\n")
        self.assertEqual(added_lines(self.root, "HEAD"), {'my "dir"/a b.py': [(1, "x")]})

    # Whole-spec review of #104, 1: a submodule has no lines of its own, however
    # the user's diff.submodule setting prints it.
    def test_a_changed_submodule_gives_no_lines_and_leaves_the_others_theirs(self):
        sub = self.root / "sub"
        sub.mkdir()
        inner = ["git", "-C", str(sub), "-c", "user.email=t@example.com", "-c", "user.name=t"]
        subprocess.run([*inner, "init", "-q"], check=True)
        subprocess.run([*inner, "commit", "-q", "--allow-empty", "-m", "one"], check=True)
        self.git("-c", "advice.addEmbeddedRepo=false", "add", "sub")
        self.write("a.py", "a\n")
        self.write("b.py", "b\n")
        self.commit()
        subprocess.run([*inner, "commit", "-q", "--allow-empty", "-m", "two"], check=True)
        self.write("a.py", "a\na2\n")
        self.write("b.py", "b\nb2\n")
        for setting in ("log", "diff", "short"):
            with self.subTest(setting=setting):
                self.git("config", "diff.submodule", setting)
                self.assertEqual(added_lines(self.root, "HEAD"),
                                 {"a.py": [(2, "a2")], "b.py": [(2, "b2")]})

    def test_a_ref_that_does_not_resolve_is_none_not_an_exit(self):
        self.write("a.py", "")
        self.commit()
        err = StringIO()
        with redirect_stderr(err):
            self.assertIsNone(added_lines(self.root, "origin/no-such-branch"))
        self.assertEqual(err.getvalue(), "")

    def test_no_commit_yet_is_none(self):
        self.assertIsNone(added_lines(self.root, "main"))

    # Review of #106, 11
    def test_a_git_failure_after_the_ref_resolves_exits_2_saying_why(self):
        self.write("a.py", "")
        self.commit()
        exits_2(self, lambda: added_lines(self.root, "HEAD", ":(nosuchmagic)a.py"),
                "git diff failed", "nosuchmagic")


if __name__ == "__main__":
    unittest.main()
