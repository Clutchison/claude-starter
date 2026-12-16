"""The full process's agent docs are split by role (#175): each role's doc holds
only its role's sections, so a later edit cannot put a section back in the wrong
role's doc, and the old all-roles implementing.md is gone from a built project."""
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from starter_build import new_project  # noqa: E402  (the shared build)

# Each role's doc and its `## ` headings, in order (spec #170, ticket #175)
ROLE_DOCS = {
    "writing-tickets.md": ["Writing tickets"],
    "building-a-ticket.md": ["Building a ticket"],
    "orchestrating.md": ["Planning a spec", "Starting a spec", "Squashing into the spec branch",
                         "Review before the PR to `main`", "Retro"],
}


def h2_headings(text: str) -> list[str]:
    """The text of each `## ` heading; these docs hold no fenced block."""
    return re.findall(r"^## (.+?)\s*$", text, re.M)


class AgentDocsByRole(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        try:
            cls.proj = new_project(cls.tmp / "proj", "--process", "full", "--tracker", "github")
        except AssertionError:
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_each_role_has_its_doc_and_implementing_md_is_gone(self):
        agents = self.proj / "docs/agents"
        for name in ROLE_DOCS:
            self.assertTrue((agents / name).is_file(), name)
        self.assertFalse((agents / "implementing.md").exists())

    def test_each_role_doc_holds_exactly_its_sections(self):
        for name, headings in ROLE_DOCS.items():
            with self.subTest(doc=name):
                text = (self.proj / "docs/agents" / name).read_text()
                self.assertEqual(h2_headings(text), headings)


if __name__ == "__main__":
    unittest.main()
