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
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import subprocess  # noqa: E402

from check_d_case import remove_tree  # noqa: E402  (gitsandbox's, found as check_d_case finds it)
from check_step import (allowed, git_paths, managed, python_files,  # noqa: E402
                        read_settings, read_text, squeeze, tracked)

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


class Tracked(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)

    def test_it_lists_tracked_files_from_root_under_the_pathspec(self):
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)
        for rel in ["a.md", "sub/b.md", "sub/c.txt", "loose.md"]:
            (self.root / rel).parent.mkdir(exist_ok=True)
            (self.root / rel).write_text("x\n")
        subprocess.run(["git", "-C", str(self.root), "add", "a.md", "sub"], check=True)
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


class GitPaths(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)

    def test_a_path_with_a_space_a_quote_and_a_non_utf_8_byte_comes_back_unchanged(self):
        name = os.fsdecode(b'a "b\xff.md')
        try:
            (self.root / name).write_text("x\n")
        except (OSError, UnicodeEncodeError):
            self.skipTest("this file system takes only UTF-8 names")
        subprocess.run(["git", "-C", str(self.root), "add", "--", name], check=True)
        self.assertEqual(git_paths(self.root, "ls-files"), [name])
        self.assertEqual(tracked(self.root), [name])
        self.assertTrue((self.root / tracked(self.root)[0]).is_file())

    def test_a_git_failure_exits_2_saying_why(self):
        exits_2(self, lambda: git_paths(self.root, "ls-files", "--no-such-option"),
                "git ls-files failed", "no-such-option")


class PythonFiles(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)

    def add(self, rel, data):
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_bytes(data)
        subprocess.run(["git", "-C", str(self.root), "add", "--", rel], check=True)

    def test_py_and_python_shebang_files_are_found_and_binary_and_shell_are_not(self):
        self.add("bin/lib.py", b"x = 1\n")
        self.add("bin/tool", b"#!/usr/bin/env python3\nprint(1)\n")
        self.add("bin/run", b"#!/bin/sh\necho hi\n")
        self.add("bin/blob", b"\x89PNG\r\n\x1a\n\xff\xfe\x00python")
        self.add("bin/empty", b"")
        self.add("other/far.py", b"x = 1\n")
        self.assertEqual(sorted(python_files(self.root, ["bin"])), ["bin/lib.py", "bin/tool"])

    def test_a_path_with_an_excluded_folder_is_left_out(self):
        self.add("t/a.py", b"")
        self.add("t/.agents/b.py", b"")
        self.add("t/x/tests/c.py", b"")
        self.add("t/tests.py", b"")  # a file, not a folder, named like one
        self.assertEqual(sorted(python_files(self.root, ["t"], exclude=(".agents/", "tests"))),
                         ["t/a.py", "t/tests.py"])

    # Whole-spec review of #88, 3: every step that reads the list skips a
    # tracked file deleted from disk (not yet staged), a .py one included.
    def test_a_tracked_file_deleted_from_disk_is_left_out(self):
        self.add("bin/a.py", b"x = 1\n")
        self.add("bin/gone.py", b"x = 1\n")
        self.add("bin/gone-tool", b"#!/usr/bin/env python3\n")
        (self.root / "bin/gone.py").unlink()
        (self.root / "bin/gone-tool").unlink()
        self.assertEqual(python_files(self.root, ["bin"]), ["bin/a.py"])


if __name__ == "__main__":
    unittest.main()
