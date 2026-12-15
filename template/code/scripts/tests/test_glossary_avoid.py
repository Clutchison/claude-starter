"""check.d/25-glossary-avoid, run in a throwaway git repo: an avoided term fails in any
case and separator form, in code and in Markdown, outside the exempt paths, and a
backquoted literal named on its _Avoid_ line is skipped."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # check_d_case, from any cwd
from check_d_case import CheckDCase  # noqa: E402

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


class GlossaryAvoid(CheckDCase, unittest.TestCase):
    step = "25-glossary-avoid"

    def setUp(self):
        super().setUp()
        self.write("GLOSSARY.md", GLOSSARY)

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
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)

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

    # #44: in the Starter the vendored trees sit under template/<layer>/
    def test_nested_vendored_skills_are_exempt(self):
        for rel in ["template/core/.agents/skills/x/SKILL.md",
                    "template/core/.claude/skills/y/SKILL.md",
                    "template/core/.claude/skill-patches/0001-x.patch",
                    "template/full/.claude/skill-patches.local/0001-y.patch"]:
            self.assertPasses(rel, "the wib card\n")

    def test_nested_markdown_outside_the_vendored_trees_fails(self):
        self.assertFails("template/core/docs/agents/domain.md", "the wib card\n",
                         "Wib card")

    def test_a_folder_only_named_like_a_vendored_tree_fails(self):
        self.assertFails("template/core/.claude/skills-notes.md", "the wib card\n",
                         "Wib card")

    # #41 review: a Starter-managed file cannot be edited by the project, so it is exempt
    def manage(self, *paths):
        self.write(".claude/starter.json", json.dumps({"managed": list(paths)}))

    def test_a_managed_file_is_exempt(self):
        self.manage("docs/agents/domain.md", "scripts/check.d/25-glossary-avoid")
        self.assertPasses("docs/agents/domain.md", "Never write wib card here.\n")

    def test_an_owned_file_beside_a_managed_one_still_fails(self):
        self.manage("docs/agents/domain.md")
        self.assertFails("docs/agents/notes.md", "A wib card.\n", "Wib card")

    def test_the_managed_block_of_claude_md_is_exempt(self):
        self.manage()
        self.assertPasses("CLAUDE.md", "# Demo\n\n<!-- starter:begin -->\n"
                                       "The wib card rule.\n<!-- starter:end -->\n")

    def test_claude_md_outside_the_managed_block_fails(self):
        self.manage()
        self.write("CLAUDE.md", "# Demo\n\n<!-- starter:begin -->\nfine\n"
                                "<!-- starter:end -->\n\nOur zorp rules.\n")
        out = self.run_step()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("CLAUDE.md:7:", out.stderr)
        self.assertIn("avoid 'zorp'", out.stderr)

    # #115: a form feed ends no line for git, so the hit is on git's line 3.
    def test_a_hit_after_a_form_feed_is_on_the_line_git_numbers(self):
        self.write("src/a.py", "# page one\n\f# page two\nwib_card = 1\n")
        out = self.run_step()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("src/a.py:3:wib_card = 1", out.stderr)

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
        self.git("rm", "-q", "--cached", "GLOSSARY.md")
        self.assertPasses("src/a.py", "wib_card = 1\n")

    # #89: a file the step reads is decoded by check_step.read_text, never a traceback
    def test_a_glossary_that_is_not_utf_8_exits_2_naming_it(self):
        (self.root / "GLOSSARY.md").write_bytes(b"_Avoid_: caf\xe9\n")
        self.assertBroken("GLOSSARY.md", "not UTF-8")

    def test_a_manifest_that_is_not_utf_8_exits_2_naming_it(self):
        (self.root / ".claude").mkdir()
        (self.root / ".claude/starter.json").write_bytes(b'{"managed": ["caf\xe9"]}')
        self.assertBroken("starter.json", "not UTF-8")

    # #90 review, 4: the manifest is read through check_step.read_json_object.
    def test_a_manifest_that_is_not_a_json_object_exits_2_naming_it(self):
        for text in ("{", "[]"):
            with self.subTest(text=text):
                self.write(".claude/starter.json", text, track=False)
                self.assertBroken("starter.json")


class DeclaredSince(CheckDCase, unittest.TestCase):
    """#106: --declared-since <ref> (or the "declared_since" setting) reports only
    names declared on lines added since the ref, and never fails. Each test
    starts from a commit on main and a branch "work"."""

    step = "25-glossary-avoid"

    def setUp(self):
        super().setUp()
        self.write("GLOSSARY.md", GLOSSARY)
        self.write("src/old.py", "class WibCard:\n    pass\n")
        self.git("commit", "-q", "-m", "base")
        self.git("checkout", "-q", "-b", "work")

    def warns(self, rel, text):
        """Add text to rel, run --declared-since main: exit 0, the output."""
        self.write(rel, text)
        out = self.run_step("--declared-since", "main")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        return out.stderr

    def assertWarns(self, rel, text, where, name, term):
        out = self.warns(rel, text)
        self.assertIn(f"{rel}:{where}: {name}", out)
        self.assertIn(f"avoid {term!r}", out)

    def assertSilent(self, rel, text):
        out = self.warns(rel, text)
        self.assertNotIn("avoid", out)

    # One per language form
    def test_a_python_def_is_reported(self):
        self.assertWarns("src/a.py", "x = 1\n\ndef deal_wib_card():\n    pass\n",
                         3, "deal_wib_card", "Wib card")

    def test_a_python_class_is_reported(self):
        self.assertWarns("src/a.py", "class ZorpTable:\n    pass\n", 1, "ZorpTable", "zorp")

    def test_a_python_module_level_assignment_is_reported(self):
        self.assertWarns("src/a.py", "ZONKED_LIMIT: int = 3\n", 1, "ZONKED_LIMIT",
                         "zonked")

    def test_a_python_script_without_py_is_read_as_python(self):
        self.assertWarns("bin/tool", "#!/usr/bin/env python3\nzorp = 1\n", 2, "zorp",
                         "zorp")

    def test_a_typescript_const_is_reported(self):
        self.assertWarns("src/a.ts", "export const wibCard = 1;\n", 1, "wibCard",
                         "Wib card")

    def test_a_typescript_function_is_reported(self):
        self.assertWarns("src/a.tsx", "export default async function ZorpView() {}\n",
                         1, "ZorpView", "zorp")

    def test_a_typescript_type_is_reported(self):
        self.assertWarns("src/a.ts", "type IsZonked = boolean;\n", 1, "IsZonked",
                         "zonked")

    def test_typescript_let_var_interface_and_enum_are_reported(self):
        out = self.warns("src/a.ts", "let zorpA = 1;\nvar zorpB = 2;\n"
                                     "export interface ZorpC {}\nconst enum ZorpD {}\n"
                                     "class ZorpE {}\nfunction* zorpF() {}\n")
        for n, name in enumerate(["zorpA", "zorpB", "ZorpC", "ZorpD", "ZorpE", "zorpF"], 1):
            self.assertIn(f"src/a.ts:{n}: {name}", out)

    # Test titles
    def test_an_it_title_is_reported(self):
        self.assertWarns("src/a.test.ts", 'it("deals a wib card", () => {});\n', 1,
                         "deals a wib card", "Wib card")

    def test_test_and_describe_titles_are_reported(self):
        out = self.warns("src/a.test.js", "describe('zorp rules', () => {\n"
                                          "  test.only(`a zonked wib`, () => {});\n});\n")
        self.assertIn("src/a.test.js:1: zorp rules", out)
        self.assertIn("src/a.test.js:2: a zonked wib", out)

    def test_a_python_test_function_is_reported(self):
        self.assertWarns("tests/test_a.py", "def test_a_wib_card_is_dealt(self):\n", 1,
                         "test_a_wib_card_is_dealt", "Wib card")

    # Not declared names
    def test_a_comment_is_not_reported(self):
        self.assertSilent("src/a.py", "# the wib card\n")
        self.assertSilent("src/b.ts", "// const wibCard = 1;\n/* class Zorp */\n")

    def test_a_string_that_is_not_a_test_title_is_not_reported(self):
        self.assertSilent("src/a.py", 'print("a wib card")\n')
        self.assertSilent("src/b.ts", 'log("zorp");\nconst ok = "zorp";\n')

    def test_an_indented_python_assignment_is_not_reported(self):
        self.assertSilent("src/a.py", "def f():\n    zorp = 1\n")

    def avoid_too(self, words):
        self.write("GLOSSARY.md", GLOSSARY + f"_Avoid_: {words}\n")
        self.git("commit", "-q", "-m", "more avoided words")

    def test_a_python_keyword_before_an_assignment_is_not_a_name(self):
        self.avoid_too("try")
        self.assertSilent("src/a.py", "try: x = 1\nexcept OSError: pass\n")

    # Review of #106, 4
    def test_the_name_after_else_try_or_finally_is_reported(self):
        out = self.warns("src/a.py", "if c:\n    pass\nelse: ZorpA = 1\n"
                                     "try: zorp_b = 2\nfinally: ZORP_C = 3\n")
        for n, name in [(3, "ZorpA"), (4, "zorp_b"), (5, "ZORP_C")]:
            self.assertIn(f"src/a.py:{n}: {name}", out)

    def test_a_typescript_name_that_is_a_python_keyword_is_reported(self):
        self.avoid_too("from, assert, async")
        out = self.warns("src/a.ts", "const from = 1;\nfunction assert() {}\nlet async = 2;\n")
        for n, name in [(1, "from"), (2, "assert"), (3, "async")]:
            self.assertIn(f"src/a.ts:{n}: {name}", out)

    # Review of #106, 5 and 9: TypeScript is read as code (ts_scan)
    def test_an_indented_typescript_declaration_is_reported(self):
        self.assertWarns("src/a.ts", "function f() {\n  const zorpInner = 1;\n}\n", 2,
                         "zorpInner", "zorp")

    def test_typescript_in_a_block_comment_or_template_literal_is_not_reported(self):
        self.assertSilent("src/a.ts", "/*\nconst zorpA = 1;\n*/\nconst s = `\n"
                                      "const zorpB = 1;\nit('zorp c')\n`;\n")

    def test_an_each_title_is_reported_and_one_inside_a_string_is_not(self):
        out = self.warns("src/a.test.ts", 'it.each([1])("zorp %s", (n) => {});\n'
                                          "fmt(\"it('a zonked wib')\");\n")
        self.assertIn("src/a.test.ts:1: zorp %s", out)
        self.assertNotIn("zonked", out)

    # Whole-spec review of #104, 2: lines are counted as git counts them, on
    # "\n" only, so a form feed or other line break inside a line shifts none.
    def test_a_typescript_line_after_a_form_feed_keeps_its_number(self):
        for sep in ("\f", "\x0b", "\x1c", "\x85", " ", "\r"):
            with self.subTest(sep=repr(sep)):
                self.assertWarns("src/a.ts", f"const ok = 1;{sep}// x\nconst zorpA = 2;\n",
                                 2, "zorpA", "zorp")

    def test_markdown_is_not_reported(self):
        self.assertSilent("README.md", "A zorp game.\nzorp = 1\n")

    def test_a_declaration_on_an_unchanged_line_is_not_reported(self):
        self.assertSilent("src/old.py", "class WibCard:\n    pass\n\nok = 1\n")

    # except literals, exempt files
    def manage(self, *paths):
        self.write(".claude/starter.json", json.dumps({"managed": list(paths)}))

    def test_a_name_equal_to_an_except_literal_is_not_reported(self):
        self.assertSilent("src/a.py", "ACME_ZAP_KEY = 1\n")
        self.assertWarns("src/b.py", "zap_key = 1\n", 1, "zap_key", "zap key")

    def test_exempt_files_are_not_read(self):
        self.manage("src/managed.py")
        for rel in ["docs/research/a.py", ".agents/skills/x/a.py",
                    "template/core/.claude/skills/y/a.py", "src/managed.py"]:
            with self.subTest(rel=rel):
                self.assertSilent(rel, "class WibCard: pass\n")

    # Exit codes
    def test_hits_exit_0_where_the_full_mode_fails(self):
        self.write("src/a.py", "class ZorpTable: pass\n")
        self.assertEqual(self.run_step().returncode, 1)
        self.assertWarns("src/a.py", "class ZorpTable: pass\n", 1, "ZorpTable", "zorp")

    def test_a_ref_that_does_not_resolve_warns_naming_it_and_exits_0(self):
        self.write("src/a.py", "class ZorpTable: pass\n")
        out = self.run_step("--declared-since", "origin/no-such-branch")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("origin/no-such-branch", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_a_glossary_that_is_not_utf_8_still_exits_2(self):
        (self.root / "GLOSSARY.md").write_bytes(b"_Avoid_: caf\xe9\n")
        self.assertBroken("GLOSSARY.md", "not UTF-8", args=["--declared-since", "main"])

    # The "declared_since" setting
    def settings(self, text):
        self.write(".claude/checks/glossary-avoid.json", text)

    def test_the_setting_runs_the_warn_only_mode(self):
        self.write("src/old.py", "class WibCard:\n    pass\n# a zorp\n")
        self.git("commit", "-q", "-am", "unchanged since work began")
        self.settings('{"declared_since": "main"}')
        self.git("commit", "-q", "-m", "settings")
        self.write("src/a.py", "class ZorpTable: pass\n")
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("src/a.py:1: ZorpTable", out.stderr)
        self.assertNotIn("old.py", out.stderr)

    def test_the_flag_overrides_the_setting(self):
        self.settings('{"declared_since": "no-such-ref"}')
        self.write("src/a.py", "class ZorpTable: pass\n")
        out = self.run_step("--declared-since", "main")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("src/a.py:1: ZorpTable", out.stderr)
        self.assertNotIn("no-such-ref", out.stderr)

    def test_an_empty_setting_keeps_the_full_mode(self):
        self.settings('{"declared_since": ""}')
        self.write("src/a.py", "# a zorp\n")
        self.assertEqual(self.run_step().returncode, 1)

    def test_a_setting_of_the_wrong_type_exits_2_naming_the_file(self):
        self.settings('{"declared_since": 1}')
        self.assertBroken(".claude/checks/glossary-avoid.json", "declared_since")


if __name__ == "__main__":
    unittest.main()
