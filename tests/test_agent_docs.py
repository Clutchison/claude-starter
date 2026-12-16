"""The full process's agent docs are split by role (#175): each role's doc holds
only its role's sections, so a later edit cannot put a section back in the wrong
role's doc, and the old all-roles implementing.md is gone from a built project.
The conditional ticket checklists under Writing tickets each open with their trigger,
and the installed to-tickets skill points to those triggers in its publish step
(#177), so a checklist reaches exactly the tickets that match it."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from starter_build import new_project  # noqa: E402  (the shared build)

sys.dont_write_bytecode = True  # no __pycache__ beside scripts/lib/*.py
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "template/code/scripts/lib"))
from check_step import ATX_HEADING, prose  # noqa: E402  (the steps' Markdown reading)

# Each role's doc and its `## ` headings, in order (spec #170, ticket #175)
ROLE_DOCS = {
    "writing-tickets.md": ["Writing tickets"],
    "building-a-ticket.md": ["Building a ticket"],
    "orchestrating.md": ["Planning a spec", "Starting a spec", "Squashing into the spec branch",
                         "Review before the PR to `main`", "Retro"],
}

# What each conditional checklist under Writing tickets applies to (spec #170, ticket #177):
# its trigger reads "Applies when the ticket <clause>." and its bold lead
# "**A ticket that <clause>", so the two say the same thing
CHECKLIST_CLAUSES = [
    "adds state the page saves in the background, or moves state out of a component into a"
    " shared or longer-lived owner (a service, a parent-owned controller)",
    "adds a state (a mode, a status, a new enum value)",
    "adds or changes an async call",
    "starts a process, reads a pipe, waits against a deadline, calls an outside service or"
    " writes a cache that lets a later gate skip",
]
WRITING_TICKETS_POINTER = "**Writing tickets** in `docs/agents/writing-tickets.md`"


def h2_headings(text: str) -> list[str]:
    """The text of each `## ` heading outside fenced blocks, as the check steps
    read headings."""
    return [match.group(2) or "" for _, line in prose(text)
            for match in [ATX_HEADING.fullmatch(line)] if match and match.group(1) == "##"]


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

    def test_each_checklist_opens_with_its_trigger_in_its_leads_words(self):
        lines = (self.proj / "docs/agents/writing-tickets.md").read_text().splitlines()
        triggers = [ln for ln in lines if ln.startswith("  - Applies when ")]
        self.assertEqual(triggers, [f"  - Applies when the ticket {c}." for c in CHECKLIST_CLAUSES])
        for clause, trigger in zip(CHECKLIST_CLAUSES, triggers):
            with self.subTest(clause=clause):
                i = lines.index(trigger)
                self.assertEqual(lines[i + 1], "")
                self.assertTrue(lines[i + 2].startswith(f"    **A ticket that {clause}"),
                                lines[i + 2])

    def test_to_tickets_points_to_the_triggers_in_its_publish_step(self):
        skill = (self.proj / ".agents/skills/to-tickets/SKILL.md").read_text().splitlines()
        steps = [i for i, ln in enumerate(skill)
                 if "trigger" in ln.lower() and WRITING_TICKETS_POINTER in ln]
        self.assertEqual(len(steps), 1, steps)
        start = next(i for i, ln in enumerate(skill) if ln.startswith("### 5."))
        self.assertLess(start, steps[0])
        self.assertLess(steps[0], skill.index("<local-ticket-template>"))
        # never between a sentence ending in ":" and the list that colon introduces
        before = next(ln for ln in reversed(skill[:steps[0]]) if ln.strip())
        self.assertFalse(before.endswith(":"), before)


if __name__ == "__main__":
    unittest.main()
