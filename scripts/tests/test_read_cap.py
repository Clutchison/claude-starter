"""check.d/27-read-cap, run in a scratch git repo with HOME set to an empty
temp folder, so the machine's own ~/.claude/CLAUDE.md is never counted and the
counts are the same here and in CI. Every count below is a literal: each
fixture is built from that many words or lines."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # check_d_case, from any cwd
from check_d_case import CheckDCase, remove_tree  # noqa: E402

BRIEF = "docs/agents/implementer-brief.md"
SETTINGS = ".claude/checks/read-cap.json"
SKIP_LINE = f"read-cap: no {BRIEF} (light process), so the word caps are skipped"


def text_of(n, word="word"):
    """n words, ten to a line."""
    lines = [" ".join([word] * min(10, n - i)) for i in range(0, n, 10)]
    return "\n".join(lines) + "\n" if lines else ""


def one_word_lines(n):
    """n lines of one word each."""
    return "line\n" * n


def brief(*items, before=0):
    """A brief of `before` words of steps, then a Required reads list of items
    (each the text after `- `). Its words: 12 + before + each item's, for
    `# Brief` (2), `## Required reads` (3), `Read each item in full.` (5) and
    `## Steps` (2); an item line is its words plus the `-` (`- `a.md`` is 2,
    `- `b.md › Two`` is 4)."""
    listed = "".join(f"- {item}\n" for item in items)
    return (f"# Brief\n\n{text_of(before)}\n## Required reads\n\n"
            f"Read each item in full.\n\n{listed}\n## Steps\n")


class ReadCapCase(CheckDCase):
    step = "27-read-cap"

    def setUp(self):
        super().setUp()
        self.home = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.home)

    def run_step(self, *args, cwd=None, env=None, step=None):
        return super().run_step(*args, cwd=cwd, env={"HOME": str(self.home), **(env or {})},
                                step=step)

    def settings(self, **values):
        self.write(SETTINGS, json.dumps(values))

    def self_hosted(self):
        """Make the repo the Self-hosted Starter: "source" "." in its manifest."""
        self.write(".claude/starter.json", json.dumps({"source": "."}))

    def home_claude(self, text):
        file = self.home / ".claude" / "CLAUDE.md"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")


class Counting(ReadCapCase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", text_of(100))

    def test_home_is_the_temp_dir_and_its_claude_md_is_counted(self):
        # brief 12 + 10 + 2 = 24; a.md 30; CLAUDE.md 100; ~/.claude/CLAUDE.md 40
        self.write(BRIEF, brief("`a.md`", before=10))
        self.write("a.md", text_of(30))
        self.home_claude(text_of(40))
        out = self.assertPasses()
        self.assertIn("      24  docs/agents/implementer-brief.md\n", out.stdout)
        self.assertIn("      30  a.md\n", out.stdout)
        self.assertIn("      54  Starter-owned total\n", out.stdout)
        self.assertIn("      40  ~/.claude/CLAUDE.md\n", out.stdout)
        self.assertIn("     194  total\n", out.stdout)

    def test_without_a_user_layer_claude_md_the_total_has_none(self):
        self.write(BRIEF, brief("`a.md`", before=10))
        self.write("a.md", text_of(30))
        out = self.assertPasses()
        self.assertNotIn("~/.claude/CLAUDE.md", out.stdout)
        self.assertIn("     154  total\n", out.stdout)

    def test_home_unset_empty_or_relative_has_no_user_layer(self):
        # scripts/check's outside_key hashes `~/` only under an absolute HOME, so the
        # step reads no ~/.claude/CLAUDE.md otherwise: never the passwd home
        self.write(BRIEF, brief())
        self.write("rel/.claude/CLAUDE.md", text_of(5))  # HOME=rel would find this
        for home in (None, "", "rel"):
            with self.subTest(home=home):
                out = self.run_step(env={"HOME": home})
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertNotIn("~/.claude", out.stdout)
                self.assertIn("     112  total\n", out.stdout)  # 12 + 100

    def test_in_the_self_hosted_starter_user_claude_md_is_the_user_layer_not_home(self):
        self.self_hosted()
        self.write(BRIEF, brief(before=10))
        self.write("user/CLAUDE.md", text_of(25))
        self.home_claude(text_of(4000))
        out = self.assertPasses()
        self.assertIn("      25  user/CLAUDE.md\n", out.stdout)
        self.assertNotIn("~/.claude", out.stdout)

    def test_elsewhere_a_projects_user_claude_md_is_its_own_module_not_the_layer(self):
        # #170 review item 9: a project's user/ folder is its own code; home's counts
        self.write(BRIEF, brief(before=10))
        self.write("user/CLAUDE.md", one_word_lines(300))
        self.home_claude(text_of(40))
        for manifest in (None, {"source": "/home/me/code/claude-starter"}):
            with self.subTest(manifest=manifest):
                if manifest:
                    self.write(".claude/starter.json", json.dumps(manifest))
                out = self.assertPasses()
                self.assertIn("      40  ~/.claude/CLAUDE.md\n", out.stdout)
                self.assertNotIn("user/CLAUDE.md", out.stdout)
                self.assertIn("     162  total\n", out.stdout)  # 22 + 100 + 40

    def test_under_both_limits_passes_printing_each_count_and_limit(self):
        self.write(BRIEF, brief("`a.md`", "`b.md › Two`", "`CODING_STANDARDS.md` (if present)"))
        self.write("a.md", text_of(1000))
        self.write("b.md", "# B\n\n## One\n\n" + text_of(50) + "## Two\n\n" + text_of(20))
        self.write("CODING_STANDARDS.md", text_of(3000))
        out = self.assertPasses()
        self.assertIn("Starter-owned words (limit 2500, not raisable):", out.stdout)
        self.assertIn("Total words (limit 7000):", out.stdout)
        self.assertIn("Lines per CLAUDE.md (limit 200, not raisable):", out.stdout)
        self.assertIn("      22  docs/agents/implementer-brief.md\n", out.stdout)  # 12+2+4+4
        self.assertIn("      22  b.md › Two\n", out.stdout)  # "## Two" 2 + 20
        self.assertIn("    3000  CODING_STANDARDS.md\n", out.stdout)
        self.assertIn("CODING_STANDARDS.md (the project's own: counted in the total)",
                      out.stdout)
        self.assertIn("      10  CLAUDE.md\n", out.stdout)  # lines

    def test_standards_count_once_in_the_total_not_in_the_starter_owned(self):
        # brief 12 + 4: the item line is 4 words, counted in the brief all the same
        self.write(BRIEF, brief("`CODING_STANDARDS.md` (if present)"))
        self.write("CODING_STANDARDS.md", text_of(2600))
        out = self.assertPasses()
        self.assertIn("      16  Starter-owned total\n", out.stdout)
        self.assertIn("    2716  total\n", out.stdout)  # 16 + 100 + 2600

    def test_starter_owned_over_2500_fails_naming_each_item_and_its_words(self):
        self.write(BRIEF, brief("`a.md`", "`b.md`"))
        self.write("a.md", text_of(1500))
        self.write("b.md", text_of(1000))
        out = self.assertFails("    1500  a.md\n", "    1000  b.md\n",
                               "      16  docs/agents/implementer-brief.md\n",
                               "Starter-owned words: 2516, over the limit of 2500")
        self.assertNotIn("total words:", out.stderr)

    def test_starter_owned_at_2500_passes(self):
        self.write(BRIEF, brief("`a.md`"))  # 14 words
        self.write("a.md", text_of(2486))
        self.assertIn("    2500  Starter-owned total\n", self.assertPasses().stdout)

    def test_the_starter_owned_limit_cannot_be_raised(self):
        self.write(BRIEF, brief())
        self.settings(starter_limit=9000, reason="ours are longer")
        self.assertBroken(SETTINGS, '"starter_limit"')

    def test_a_total_over_7000_fails_with_a_large_coding_standards(self):
        self.write(BRIEF, brief("`a.md`"))  # 14 words
        self.write("a.md", text_of(300))
        self.write("CODING_STANDARDS.md", text_of(6500))
        self.home_claude(text_of(90))
        out = self.assertFails("total words: 7004, over the limit of 7000",
                               f'raise "total_limit" in {SETTINGS} with a "reason"')
        self.assertIn("Starter-owned words (limit 2500, not raisable):\n"
                      "      14  docs/agents/implementer-brief.md\n"
                      "     300  a.md\n"
                      "     314  Starter-owned total\n"
                      "Total words (limit 7000):\n"
                      "     314  Starter-owned\n"
                      "     100  CLAUDE.md\n"
                      "    6500  CODING_STANDARDS.md\n"
                      "      90  ~/.claude/CLAUDE.md\n"
                      "    7004  total\n"
                      "Lines per CLAUDE.md (limit 200, not raisable):\n"
                      "      10  CLAUDE.md\n"
                      "       9  ~/.claude/CLAUDE.md\n", out.stderr)

    def test_the_total_fix_as_worded_passes(self):
        self.write(BRIEF, brief())
        self.write("CODING_STANDARDS.md", text_of(6889))
        self.assertFails("over the limit of 7000")
        self.settings(total_limit=8000, reason="our standards carry the API rules")
        out = self.assertPasses()
        self.assertIn(f"Total words (limit 8000, set in {SETTINGS}: our standards carry"
                      " the API rules):", out.stdout)

    def test_a_raised_limit_with_no_reason_fails_saying_why(self):
        self.write(BRIEF, brief())
        self.settings(total_limit=8000)
        self.assertBroken(SETTINGS, 'needs a non-empty "reason"')

    def test_a_raised_limit_with_an_empty_or_blank_reason_fails(self):
        self.write(BRIEF, brief())
        for reason in ("", "  \n\t"):
            with self.subTest(reason=reason):
                self.settings(total_limit=8000, reason=reason)
                self.assertBroken(SETTINGS, 'needs a non-empty "reason"')

    def test_the_reason_fix_as_worded_passes(self):
        self.write(BRIEF, brief())
        self.settings(total_limit=8000)
        self.assertBroken('needs a non-empty "reason"')
        self.settings(total_limit=8000, reason="a long glossary")
        self.assertPasses()

    def test_a_limit_below_one_or_not_a_whole_number_fails(self):
        self.write(BRIEF, brief())
        for limit, said in ((0, "must be 1 or more"), ("9000", "must be a whole number"),
                            (9000.5, "must be a whole number")):
            with self.subTest(limit=limit):
                self.settings(total_limit=limit, reason="r")
                self.assertBroken(SETTINGS, said)

    def test_a_settings_file_with_no_reason_fails_even_setting_nothing(self):
        # The ticket: "A file without a non-empty reason fails"
        self.write(BRIEF, brief())
        self.settings()
        self.assertBroken(SETTINGS, 'needs a non-empty "reason"')

    def test_a_settings_file_with_only_a_reason_keeps_the_default_limit(self):
        self.write(BRIEF, brief())
        self.settings(reason="kept for later")
        self.assertIn(f"Total words (limit 7000, set in {SETTINGS}: kept for later):",
                      self.assertPasses().stdout)

    def test_the_light_process_checks_the_settings_too(self):
        for values, said in (({"total_limit": 0}, "must be 1 or more"),
                             ({"total_limit": 8000}, 'needs a non-empty "reason"'),
                             ({}, 'needs a non-empty "reason"')):
            with self.subTest(values=values):
                self.write(SETTINGS, json.dumps(values))
                self.assertBroken(SETTINGS, said)

    def test_words_are_split_on_ascii_whitespace_only(self):
        # As `LC_ALL=C wc -w`: a no-break space and \x1c join words; \v and \f split
        self.write(BRIEF, brief("`a.md`"))
        self.write("a.md", "one\u00a0two three\x1cfour five\vsix\fseven\r\n")
        self.assertIn("       5  a.md\n", self.assertPasses().stdout)

    def test_a_broken_settings_file_exits_2_naming_it(self):
        self.write(BRIEF, brief())
        self.write(SETTINGS, "{not json")
        self.assertBroken(SETTINGS, "not valid JSON")


class Sections(ReadCapCase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.write("CLAUDE.md", "# Project\n")

    def test_a_heading_counts_only_its_section(self):
        self.write(BRIEF, brief("`two.md › First`", "`two.md › Second`"))
        self.write("two.md", "# Two\n\nintro words here\n\n## First\n\n" + text_of(30)
                   + "\n## Second\n\n" + text_of(7))
        out = self.assertPasses()
        self.assertIn("      32  two.md › First\n", out.stdout)  # "## First" + 30
        self.assertIn("       9  two.md › Second\n", out.stdout)  # to the end of the file

    def test_a_heading_in_a_fence_neither_starts_nor_ends_a_section(self):
        self.write(BRIEF, brief("`f.md › Real`"))
        self.write("f.md", "## Real\n\none two\n\n```md\n## Real\n## Fake\n```\n\nthree\n\n"
                           "## Next\n\nfour five\n")
        # "## Real" 2 + "one two" 2 + "```md" 1 + "## Real" 2 + "## Fake" 2 + "```" 1 + "three" 1
        self.assertIn("      11  f.md › Real\n", self.assertPasses().stdout)

    def test_a_fenced_heading_alone_is_no_heading(self):
        self.write(BRIEF, brief("`f.md › Fake`"))
        self.write("f.md", "```\n## Fake\n```\n")
        self.assertFails("`f.md › Fake`: f.md has no `## Fake` heading")

    def test_only_a_level_two_heading_ends_a_section(self):
        self.write(BRIEF, brief("`f.md › A`"))
        self.write("f.md", "## A\n\none\n\n### Sub\n\ntwo\n\n# Top\n\nthree\n\n## B\n\nfour\n")
        # "## A" 2 + one 1 + "### Sub" 2 + two 1 + "# Top" 2 + three 1
        self.assertIn("       9  f.md › A\n", self.assertPasses().stdout)

    def test_a_heading_named_twice_counts_the_first(self):
        self.write(BRIEF, brief("`f.md › A`"))
        self.write("f.md", "## A\n\none\n\n## A\n\none two three\n")
        self.assertIn("       3  f.md › A\n", self.assertPasses().stdout)

    def test_a_heading_with_closing_hashes_or_extra_spaces_matches(self):
        self.write(BRIEF, brief("`f.md › Wait on CI`"))
        self.write("f.md", "##   Wait  on CI ##\n\none\n")
        self.assertIn("       6  f.md › Wait on CI\n", self.assertPasses().stdout)

    def test_a_missing_file_fails_naming_it(self):
        self.write(BRIEF, brief("`docs/gone.md`"))
        self.assertFails("`docs/gone.md`: docs/gone.md doesn't exist")

    def test_a_missing_file_with_a_heading_fails_naming_it(self):
        self.write(BRIEF, brief("`docs/gone.md › Part`"))
        self.assertFails("`docs/gone.md › Part`: docs/gone.md doesn't exist")

    def test_a_missing_heading_fails_naming_it(self):
        self.write(BRIEF, brief("`f.md › Gone`"))
        self.write("f.md", "## Here\n\none\n")
        self.assertFails("`f.md › Gone`: f.md has no `## Gone` heading")

    def test_if_present_lets_a_missing_file_count_zero(self):
        self.write(BRIEF, brief("`OPTIONAL.md` (if present)"))
        out = self.assertPasses()
        self.assertIn("       0  OPTIONAL.md\n", out.stdout)

    def test_if_present_counts_only_right_after_the_span(self):
        for line in ("`gone.md` see the note (if present)", "`gone.md` — (if present)",
                     "`gone.md`, or `(if present)`"):
            with self.subTest(line=line):
                self.write(BRIEF, brief(line))
                self.assertFails("`gone.md`: gone.md doesn't exist")

    def test_if_present_may_follow_the_span_after_spaces(self):
        self.write(BRIEF, brief("`gone.md`   (if present), the project's own"))
        self.assertIn("       0  gone.md\n", self.assertPasses().stdout)

    def test_if_present_does_not_excuse_a_missing_heading(self):
        self.write(BRIEF, brief("`f.md › Gone` (if present)"))
        self.write("f.md", "## Here\n")
        self.assertFails("`f.md › Gone`: f.md has no `## Gone` heading")

    def test_a_path_outside_the_project_fails(self):
        for item in ("../x.md", "/etc/hosts"):
            with self.subTest(item=item):
                self.write(BRIEF, brief(f"`{item}`"))
                self.assertFails(f"`{item}`: not a path in the project")

    def test_a_brief_without_required_reads_fails(self):
        self.write(BRIEF, "# Brief\n\n## Steps\n\none\n")
        self.assertFails(f"{BRIEF} has no `## Required reads` heading")

    def test_list_forms_are_items_and_other_lines_are_not(self):
        self.write(BRIEF, "# Brief\n\n## Required reads\n\nSee `prose.md` first.\n\n"
                          "* `star.md`\n+ `plus.md`\n1. `one.md`\n  - `nested.md`\n"
                          "- no span here\n- `first.md` then `second.md`\n\n## Steps\n\n"
                          "- `after.md`\n")
        for name in ("star.md", "plus.md", "one.md", "nested.md", "first.md"):
            self.write(name, "one two\n")
        out = self.assertPasses()
        for name in ("star.md", "plus.md", "one.md", "nested.md", "first.md"):
            self.assertIn(f"       2  {name}\n", out.stdout)
        # none of these exists, so read as an item each would fail the step
        for name in ("prose.md", "second.md", "after.md", "no span"):
            self.assertNotIn(name, out.stdout)

    def test_a_list_line_in_a_fence_is_no_read(self):
        self.write(BRIEF, "# Brief\n\n## Required reads\n\n- `a.md`\n\n```md\n"
                          "- `example.md`\n```\n\n## Steps\n")
        self.write("a.md", "one\n")
        out = self.assertPasses()
        self.assertNotIn("example.md", out.stdout)

    def test_a_setext_heading_is_no_heading(self):
        self.write(BRIEF, brief("`f.md › A`"))
        self.write("f.md", "## A\n\none\n\nB\n===\n\ntwo\n\nC\n---\n\nthree\n")
        # "## A" 2 + one, B, ===, two, C, ---, three: 9
        self.assertIn("       9  f.md › A\n", self.assertPasses().stdout)
        self.write(BRIEF, brief("`f.md › B`"))
        self.assertFails("`f.md › B`: f.md has no `## B` heading")

    def test_a_blockquoted_heading_is_no_heading(self):
        self.write(BRIEF, brief("`f.md › A`"))
        self.write("f.md", "## A\n\none\n\n> ## Quoted\n\ntwo\n")
        # "## A" 2 + one + "> ## Quoted" 3 + two: 7
        self.assertIn("       7  f.md › A\n", self.assertPasses().stdout)
        self.write(BRIEF, brief("`f.md › Quoted`"))
        self.assertFails("`f.md › Quoted`: f.md has no `## Quoted` heading")

    def test_each_file_is_counted_once_however_its_path_is_written(self):
        self.write(BRIEF, brief("`a.md`", "`./a.md`", "`docs/../a.md`", "`a.md › S`",
                                "`b.md › S`", "`docs/../b.md › S`"))
        self.write("a.md", "## S\n\none two\n")
        self.write("b.md", "## S\n\none two three\n")
        out = self.assertPasses()
        self.assertIn("       4  a.md\n", out.stdout)
        for item in ("./a.md", "docs/../a.md", "a.md › S", "docs/../b.md › S"):
            self.assertIn(f"       -  {item} (counted already)\n", out.stdout)
        self.assertIn("       5  b.md › S\n", out.stdout)

    def test_a_section_listed_before_its_whole_file_is_not_counted_twice(self):
        self.write(BRIEF, brief("`a.md › S`", "`a.md`"))
        self.write("a.md", "## S\n\none two\n")
        out = self.assertPasses()
        self.assertIn("       -  a.md › S (counted already)\n", out.stdout)
        self.assertIn("       4  a.md\n", out.stdout)

    def test_the_brief_listed_again_is_counted_once(self):
        self.write(BRIEF, brief(f"`{BRIEF}`"))
        out = self.assertPasses()
        self.assertIn(f"       -  {BRIEF} (counted already)\n", out.stdout)

    def test_standards_written_another_way_is_still_the_projects_own(self):
        self.write(BRIEF, brief("`./CODING_STANDARDS.md`", "`docs/../CLAUDE.md`"))
        self.write("CODING_STANDARDS.md", text_of(50))
        out = self.assertPasses()
        for item in ("./CODING_STANDARDS.md", "docs/../CLAUDE.md"):
            self.assertIn(f"       -  {item} (the project's own: counted in the total)\n",
                          out.stdout)
        self.assertIn("      16  Starter-owned total\n", out.stdout)  # 12 + 2 * 2
        self.assertIn("      68  total\n", out.stdout)  # 16 + 2 ("# Project") + 50

    @unittest.skipIf(sys.platform == "win32", "needs symlinks")
    def test_a_symlink_out_of_the_project_fails(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, outside)
        (outside / "big.md").write_text(text_of(10), encoding="utf-8")
        (self.root / "docs").mkdir(exist_ok=True)
        (self.root / "docs/link.md").symlink_to(outside / "big.md")
        self.write(BRIEF, brief("`docs/link.md`"))
        self.assertFails("`docs/link.md`: not a path in the project")

    @unittest.skipIf(sys.platform == "win32", "needs symlinks")
    def test_a_symlink_to_a_counted_file_is_counted_once(self):
        self.write("a.md", "one two\n")
        (self.root / "alias.md").symlink_to("a.md")
        self.write(BRIEF, brief("`a.md`", "`alias.md`"))
        self.assertIn("       -  alias.md (counted already)\n", self.assertPasses().stdout)

    def test_a_read_that_is_not_utf8_exits_2_naming_it(self):
        self.write(BRIEF, brief("`bad.md`"))
        self.write("bad.md", b"\xff\xfe bad")
        self.assertBroken("bad.md", "not UTF-8")


class Lines(ReadCapCase, unittest.TestCase):
    def test_a_claude_md_over_200_lines_fails(self):
        self.write(BRIEF, brief())
        self.write("CLAUDE.md", one_word_lines(201))
        self.assertFails("CLAUDE.md: 201 lines, over the limit of 200")

    def test_a_claude_md_of_200_lines_passes(self):
        self.write(BRIEF, brief())
        self.write("CLAUDE.md", one_word_lines(200))
        self.assertIn("     200  CLAUDE.md\n", self.assertPasses().stdout)

    def test_a_user_layer_claude_md_over_200_lines_fails(self):
        self.write(BRIEF, brief())
        self.write("CLAUDE.md", one_word_lines(3))
        self.home_claude(one_word_lines(250))
        self.assertFails("~/.claude/CLAUDE.md: 250 lines, over the limit of 200")

    def test_the_self_hosted_starters_user_claude_md_over_200_lines_fails(self):
        self.self_hosted()
        self.write(BRIEF, brief())
        self.write("CLAUDE.md", one_word_lines(3))
        self.write("user/CLAUDE.md", one_word_lines(201))
        self.assertFails("user/CLAUDE.md: 201 lines, over the limit of 200")

    def test_no_brief_skips_the_word_caps_saying_so(self):
        self.write("CLAUDE.md", " ".join(["word"] * 9000) + "\n")  # over 7000, in 1 line
        out = self.assertPasses()
        self.assertIn(SKIP_LINE, out.stdout)
        self.assertNotIn("Total words", out.stdout)

    def test_no_brief_still_fails_a_claude_md_over_200_lines(self):
        self.write("CLAUDE.md", one_word_lines(201))
        out = self.assertFails("CLAUDE.md: 201 lines, over the limit of 200")
        self.assertIn(SKIP_LINE, out.stderr)

    def test_no_claude_md_counts_zero(self):
        self.write(BRIEF, brief())
        self.assertIn("       0  CLAUDE.md\n", self.assertPasses().stdout)


class Running(ReadCapCase, unittest.TestCase):
    def test_outside_a_git_checkout_exits_2(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, outside)
        out = self.run_step(cwd=outside)
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_a_manifest_that_is_not_a_json_object_exits_2_naming_it(self):
        # read to tell the Self-hosted Starter's user/CLAUDE.md from a project's own
        self.write(BRIEF, brief())
        self.write("user/CLAUDE.md", "notes\n")
        self.write(".claude/starter.json", "[]")
        self.assertBroken(".claude/starter.json: must be a JSON object")

    def test_from_a_subfolder_it_reads_the_checkout_top(self):
        self.write(BRIEF, brief())
        self.write("CLAUDE.md", one_word_lines(201))
        out = self.run_step(cwd=self.root / "docs")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("CLAUDE.md: 201 lines", out.stderr)

    def test_it_and_doc_pointers_pass_on_one_fixture(self):
        # 26-doc-pointers reads the brief and CLAUDE.md too (its heading rule reads
        # every tracked Markdown file), so one project must pass both
        self.write(BRIEF, brief("`docs/agents/loop.md › The loop`",
                                "`CODING_STANDARDS.md` (if present)"))
        self.write("docs/agents/loop.md", "# Loop\n\n## The loop\n\n" + text_of(40))
        self.write("CODING_STANDARDS.md", "# Standards\n\nGreen is **The loop** in"
                                          " `docs/agents/loop.md`.\n")
        self.write("GLOSSARY.md", "# Glossary\n")
        self.write("CLAUDE.md", "# Project\n\nRead `docs/agents/implementer-brief.md`.\n")
        for step in ("26-doc-pointers", "27-read-cap"):
            with self.subTest(step=step):
                out = self.run_step(step=step)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


if __name__ == "__main__":
    unittest.main()
