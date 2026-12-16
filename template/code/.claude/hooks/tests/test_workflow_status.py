"""workflow.status(), called directly: each `git status --porcelain` entry read
with -z, so a path is named as git stores it, never quoted (#89 review, 2)."""
import os
import sys
import unittest

from gitsandbox import HERE, GitSandbox

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import workflow  # noqa: E402


class Status(unittest.TestCase):
    def setUp(self):
        self.s = GitSandbox()
        self.addCleanup(self.s.close)

    def status(self):
        return workflow.status(str(self.s.repo), "--untracked-files=all")

    @unittest.skipIf(os.name == "nt", "Windows file names can't hold a double quote")
    def test_a_path_with_a_double_quote_is_named_unquoted(self):
        (self.s.repo / 'say "hi".md').write_text("x")
        self.assertEqual(self.status(), ['?? say "hi".md'])

    def test_a_non_ascii_path_is_named_as_it_is(self):
        (self.s.repo / "café.md").write_text("x")
        self.assertEqual(self.status(), ["?? café.md"])

    def test_a_rename_is_named_by_its_new_path_and_its_old_path_skipped(self):
        self.s.commit("old", {"old name.md": "x\n"})
        self.s.git("mv", "old name.md", "new name.md")
        self.assertEqual(self.status(), ["R  new name.md"])

    def test_a_modified_file_keeps_its_leading_space(self):
        self.s.commit("a", {"a.md": "x\n"})
        (self.s.repo / "a.md").write_text("y\n")
        self.assertEqual(self.status(), [" M a.md"])


if __name__ == "__main__":
    unittest.main()
