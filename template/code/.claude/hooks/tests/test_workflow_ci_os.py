"""workflow.ci_os(), called directly: the runners CI's `os` job reads from the text of
.claude/starter.json, the rule's one home (check.yml's `os` job and
scripts/squash-ticket both ask it; #171 review, 2)."""
import sys
import unittest

from gitsandbox import HERE

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import workflow  # noqa: E402


class CiOs(unittest.TestCase):
    def test_ci_os_is_the_keys_list(self):
        self.assertEqual(workflow.ci_os('{"ci_os": ["ubuntu-latest", "windows-latest"]}'),
                         ["ubuntu-latest", "windows-latest"])

    def test_without_the_key_it_is_ubuntu_latest_alone(self):
        self.assertEqual(workflow.ci_os('{"prefix": "XX"}'), ["ubuntu-latest"])

    def test_what_ci_rejects_raises_value_error_naming_ci_os_or_the_file(self):
        for text in (None, "{not json", "[]", '{"ci_os": "ubuntu-latest"}',
                     '{"ci_os": []}', '{"ci_os": [""]}', '{"ci_os": [7]}'):
            with self.subTest(text=text):
                with self.assertRaises(ValueError) as caught:
                    workflow.ci_os(text)
                self.assertRegex(str(caught.exception), r"ci_os|\.claude/starter\.json")

    def test_a_missing_file_is_named_as_missing(self):
        with self.assertRaisesRegex(ValueError, "no .claude/starter.json"):
            workflow.ci_os(None)


if __name__ == "__main__":
    unittest.main()
