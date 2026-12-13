"""check.d/25-glossary-avoid, run in a throwaway git repo: an avoided term fails in any
case and separator form, in code and in Markdown, outside the exempt paths, and a
backquoted literal named on its _Avoid_ line is skipped."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_root = Path(__file__).resolve().parents[2]
for _p in (_root / ".claude" / "hooks" / "tests", _root.parent / "code" / ".claude" / "hooks" / "tests"):
    if _p.is_dir():
        sys.path.insert(0, str(_p))
        break
from gitsandbox import command, remove_tree  # noqa: E402  (start/remove on any OS)

STEP = Path(__file__).resolve().parents[1] / "check.d/25-glossary-avoid"

GLOSSARY = """# Wibs

**Card**:
A card dealt to a **Wib**.
_Avoid_: Wib card, zorp

**Dozy**:
A wib who has not acted this round.
_Avoid_: zonked

**Wib key**:
The key the app sends to the wib service.
_Avoid_: zap key (except `x-zap-key`, `ACME_ZAP_KEY`)
"""


class GlossaryAvoid(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)
        subprocess.run(["git", "init", "-q", self.root], check=True)
        self.write("GLOSSARY.md", GLOSSARY)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        subprocess.run(["git", "add", rel], cwd=self.root, check=True)

    def run_step(self):
        return subprocess.run(command([STEP]), cwd=self.root, capture_output=True, text=True)

    def assertFails(self, rel, text, term):
        self.write(rel, text)
        out = self.run_step()
        self.assertEqual(out.returncode, 1, f"{rel}: {text!r} passed")
        self.assertIn(rel, out.stderr)
        self.assertIn(f"avoid {term!r}", out.stderr)

    def assertPasses(self, rel, text):
        self.write(rel, text)
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)

    # The glossary itself quotes every avoided word.
    def test_the_glossary_alone_passes(self):
        self.assertEqual(self.run_step().returncode, 0, self.run_step().stderr)

    # 5: case and separator forms
    def test_the_phrase_as_words_fails(self):
        self.assertFails("src/a.py", "# deal the wib card\n", "Wib card")

    def test_pascal_case_fails(self):
        self.assertFails("src/WibCard.tsx", "export function WibCard() {}\n",
                         "Wib card")

    def test_camel_case_fails(self):
        self.assertFails("src/a.ts", "const wibCard = 1;\n", "Wib card")

    def test_kebab_case_fails(self):
        self.assertFails("src/a.css", ".wib-card { color: red }\n", "Wib card")

    def test_snake_case_fails(self):
        self.assertFails("src/a.py", "wib_card = 1\n", "Wib card")

    def test_screaming_snake_case_fails(self):
        self.assertFails("src/a.py", "WIB_CARD = 1\n", "Wib card")

    def test_a_camel_case_part_of_a_longer_name_fails(self):
        self.assertFails("src/a.ts", "const firstWibCardList = [];\n", "Wib card")

    def test_a_single_word_as_an_identifier_part_fails(self):
        self.assertFails("src/a.ts", "const isZonked = true;\n", "zonked")

    def test_the_word_inside_a_longer_word_passes(self):
        self.assertPasses("src/a.py", "bowib cards; zorped; unzonkedly\n")

    def test_words_joined_by_another_word_pass(self):
        self.assertPasses("src/a.py", "wib_red_card = 1\n")

    # 11: Markdown is checked; only the named paths are exempt
    def test_markdown_fails(self):
        self.assertFails("docs/adr/0001-cards.md", "Each wib card is dealt.\n",
                         "Wib card")

    def test_readme_fails(self):
        self.assertFails("README.md", "A zorp game.\n", "zorp")

    def test_research_notes_are_exempt(self):
        self.assertPasses("docs/research/cards.md", "Sources call it a wib card.\n")

    def test_vendored_skills_are_exempt(self):
        for rel in [".agents/skills/x/SKILL.md", ".claude/skills/y/SKILL.md",
                    ".claude/skill-patches/0001-x.patch",
                    ".claude/skill-patches.local/0001-y.patch"]:
            self.assertPasses(rel, "the wib card\n")

    # 37: a backquoted literal on the _Avoid_ line is skipped
    def test_the_avoided_word_outside_the_literal_fails(self):
        self.assertFails("src/a.py", "zap_key = load()\n", "zap key")

    def test_a_listed_literal_passes(self):
        self.assertPasses("src/a.py", 'headers = {"x-zap-key": key}\n'
                                      'key = env["ACME_ZAP_KEY"]\n')

    def test_a_literal_is_matched_exactly(self):
        self.assertFails("src/a.py", 'headers = {"X-Zap-Key": key}\n', "zap key")

    def test_a_literal_does_not_hide_the_term_elsewhere_on_its_line(self):
        self.assertFails("src/a.py", 'h = {"x-zap-key": zap_key}\n', "zap key")

    def test_no_glossary_passes(self):
        (self.root / "GLOSSARY.md").unlink()
        subprocess.run(["git", "rm", "-q", "--cached", "GLOSSARY.md"], cwd=self.root,
                       check=True)
        self.assertPasses("src/a.py", "wib_card = 1\n")


if __name__ == "__main__":
    unittest.main()
