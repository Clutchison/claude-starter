"""check.d/26-doc-pointers, run in a scratch git repo. Its fixtures use made-up
names only: the step leaves this file out of its search, but a real name here
would still read as a pointer."""
import json
import tempfile
import unittest
from pathlib import Path

from check_d_case import CheckDCase

SETTINGS = ".claude/checks/doc-pointers.json"


class DocPointersCase(CheckDCase):
    step = "26-doc-pointers"

    def settings(self, **values):
        self.write(SETTINGS, json.dumps(values))


class DocPointers(DocPointersCase, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.write("CODING_STANDARDS.md", "# Standards\n")
        self.write("GLOSSARY.md", "# Glossary\n")

    # Paths

    def test_a_dead_path_fails_naming_the_doc_line_and_path(self):
        self.write("CODING_STANDARDS.md",
                   "# Standards\n\nSee `src/app/gone.ts` for it.\n")
        self.assertFails("CODING_STANDARDS.md:3:", "src/app/gone.ts")

    def test_a_live_path_or_folder_passes(self):
        self.write("src/app/here.ts", "export const here = 1;\n")
        self.write("scripts/tool", "echo\n")
        self.write("GLOSSARY.md",
                   "`src/app/here.ts`, `src/app/` and `scripts/tool`.\n")
        self.assertPasses()

    def test_a_live_path_with_a_line_suffix_or_a_dot_slash_passes(self):
        self.write("src/app/here.ts", "export const here = 1;\n")
        self.write("GLOSSARY.md",
                   "`src/app/here.ts:12`, `src/app/here.ts:12:3`, "
                   "`src/app/here.ts#L3`, `src/app/here.ts#L3-L5`, "
                   "`./src/app/here.ts`, `./src/app/`.\n")
        self.assertPasses()

    def test_a_dead_path_with_a_suffix_a_dot_slash_or_a_slash_on_a_file_fails(self):
        self.write("src/app/here.ts", "export const here = 1;\n")
        self.write("GLOSSARY.md",
                   "`src/app/gone.ts:12`\n"
                   "`./src/app/gone.ts`\n"
                   "`src/app/here.ts/`\n"
                   "`` src/app/padded.ts ``\n")
        self.assertFails("GLOSSARY.md:1: `src/app/gone.ts:12`",
                         "GLOSSARY.md:2: `./src/app/gone.ts`",
                         "GLOSSARY.md:3: `src/app/here.ts/`",
                         "GLOSSARY.md:4: `src/app/padded.ts`")

    def test_a_path_with_a_glob_or_placeholder_is_skipped(self):
        self.write("CODING_STANDARDS.md",
                   "`src/**/*.test.ts`, `src/<module>/x.ts`, `src/…`, "
                   "`src/x?.ts`, `src/[ab].ts`, `src/{a,b}.ts`.\n")
        self.assertPasses()

    # Review of #76, 7: 25-glossary-avoid needs an _Avoid_ line's literals kept out of code.
    def test_an_avoid_line_is_not_read_by_the_span_rule(self):
        self.write("GLOSSARY.md",
                   "**Widget**: a part.\n"
                   "_Avoid_: blorp key (except `BlorpKeyField`, `src/blorp.ts`)\n"
                   "Not `GoneWidgetName`.\n")
        out = self.assertFails("GLOSSARY.md:3: `GoneWidgetName`")
        self.assertNotIn("Blorp", out.stderr)
        self.assertNotIn("blorp", out.stderr)

    # Review of #73, 1: a command's first word is the path.
    def test_a_path_followed_by_arguments_checks_only_the_path(self):
        self.write("scripts/tool", "echo\n")
        self.write("GLOSSARY.md", "Run `scripts/tool --fast`, not `scripts/gone --fast`.\n")
        out = self.assertFails("GLOSSARY.md:1: `scripts/gone --fast`")
        self.assertNotIn("scripts/tool", out.stderr)

    # Review of #73, 4: a pytest node id names a test in a live file.
    def test_a_test_node_id_checks_only_its_file(self):
        self.write("src/app.py", "def test_load(): pass\n")
        self.write("GLOSSARY.md",
                   "`src/app.py::test_load`, `src/app.py::Case::test_x[a-b]`, "
                   "`src/gone.py::test_load`\n")
        out = self.assertFails("GLOSSARY.md:1: `src/gone.py::test_load`")
        self.assertNotIn("src/app.py", out.stderr)

    # Which docs are read

    def test_every_doc_is_read_and_fenced_code_is_not(self):
        self.write("CODING_STANDARDS.md",
                   "- [docs/agents/renderer.md](docs/agents/renderer.md)\n"
                   "- Before it: [dates](docs/agents/dates.md#when).\n"
                   "- And [style](docs/style.md), [x](./notes/x.md).\n")
        docs = ["CODING_STANDARDS.md", "GLOSSARY.md", "docs/adr/0003-x.md",
                "docs/agents/renderer.md", "docs/agents/dates.md",
                "docs/style.md", "notes/x.md"]
        for doc in docs[1:]:
            self.write(doc, "Intro.\n\n```ts\n// `src/fenced.ts`\n```\n"
                            "Read `scripts/gone`.\n")
        self.write("CODING_STANDARDS.md",
                   (self.root / "CODING_STANDARDS.md").read_text()
                   + "\n```\n`src/fenced.ts`\n```\n`scripts/gone`\n")
        out = self.assertFails("CODING_STANDARDS.md:8:",
                               *(f"{doc}:6:" for doc in docs[1:]))
        self.assertNotIn("src/fenced.ts", out.stderr)

    def test_a_new_pointer_doc_the_standards_link_is_read(self):
        self.write("CODING_STANDARDS.md",
                   "- Before it: [new area](docs/agents/new-area.md).\n"
                   "- Also [elsewhere](guides/elsewhere.md#top).\n")
        self.write("docs/agents/new-area.md", "Read `src/gone.ts`.\n")
        self.write("guides/elsewhere.md", "Read `src/gone-too.ts`.\n")
        self.assertFails("docs/agents/new-area.md:1: `src/gone.ts`",
                         "guides/elsewhere.md:1: `src/gone-too.ts`")

    def test_a_doc_the_standards_do_not_link_is_not_read(self):
        self.write("CODING_STANDARDS.md",
                   "See [the site](https://example.com/far.md) and "
                   "[that](http://example.com/away.md).\n")
        self.write("docs/agents/other.md", "`src/app/gone.ts`\n")
        self.write("README.md", "`src/app/gone.ts`\n")
        self.write("far.md", "`src/app/gone.ts`\n")
        self.write("away.md", "`src/app/gone.ts`\n")
        self.assertPasses()

    # Review of #73, 6: link forms, and no link inside a fence.
    def test_every_form_of_relative_link_is_followed(self):
        self.write("CODING_STANDARDS.md",
                   "[a](docs/with%20space.md), [b](<docs/angle space.md#x>),\n"
                   "[c][ref] and [d](docs/titled.md \"Title\").\n\n"
                   "[ref]: docs/reference.md#part\n"
                   "[ref2]: <docs/ref angle.md> \"T\"\n")
        docs = ["docs/with space.md", "docs/angle space.md", "docs/titled.md",
                "docs/reference.md", "docs/ref angle.md"]
        for doc in docs:
            self.write(doc, "`src/gone.ts`\n")
        self.assertFails(*(f"{doc}:1:" for doc in docs))

    def test_a_link_inside_a_fence_of_the_standards_is_not_followed(self):
        self.write("CODING_STANDARDS.md",
                   "```md\n[x](docs/example.md)\n[y]: docs/example2.md\n```\n")
        self.write("docs/example.md", "`src/gone.ts`\n")
        self.write("docs/example2.md", "`src/gone.ts`\n")
        self.assertPasses()

    # The change from bean-gpt: a missing doc is skipped, not failed.
    def test_a_missing_doc_is_skipped_and_the_others_are_still_read(self):
        (self.root / "CODING_STANDARDS.md").unlink()
        self.write("GLOSSARY.md", "`src/gone.ts`\n")
        out = self.assertFails("GLOSSARY.md:1: `src/gone.ts`")
        self.assertNotIn("CODING_STANDARDS.md", out.stderr)

    def test_with_no_doc_at_all_it_passes(self):
        (self.root / "CODING_STANDARDS.md").unlink()
        (self.root / "GLOSSARY.md").unlink()
        self.assertPasses()

    def test_a_linked_doc_that_is_missing_is_skipped(self):
        self.write("CODING_STANDARDS.md", "Before it: [dates](docs/agents/dates.md).\n")
        self.assertPasses()

    # Failing safe

    def test_a_doc_that_is_not_utf_8_exits_2_naming_it(self):
        (self.root / "GLOSSARY.md").write_bytes(b"\xff\xfe `src/x.ts`\n")
        self.assertBroken("GLOSSARY.md")

    def test_outside_a_git_checkout_it_exits_2(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(Path(folder).rmdir)
        # git looks no higher than the temp folder, in case it sits in a checkout
        out = self.run_step(cwd=folder, env={"GIT_CEILING_DIRECTORIES":
                                             str(Path(folder).parent)})
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_it_runs_from_a_subfolder(self):
        self.write("CODING_STANDARDS.md", "`src/app/gone.ts`\n")
        (self.root / "src").mkdir()
        out = self.run_step(cwd=self.root / "src")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("CODING_STANDARDS.md:1:", out.stderr)

    # Fences

    def test_a_longer_fence_holding_a_shorter_one_keeps_checking_after_it(self):
        self.write("GLOSSARY.md",
                   "````md\n```\n`src/in-fence.ts`\n````\n`src/gone-a.ts`\n"
                   "~~~\n```\n~~~\n`src/gone-b.ts`\n")
        out = self.assertFails("GLOSSARY.md:5: `src/gone-a.ts`",
                               "GLOSSARY.md:9: `src/gone-b.ts`")
        self.assertNotIn("in-fence", out.stderr)

    def test_a_fence_indented_four_spaces_is_code_not_a_fence(self):
        self.write("GLOSSARY.md", "Intro.\n\n    ```\n\n`src/gone.ts`\n")
        self.assertFails("GLOSSARY.md:5: `src/gone.ts`")

    # Review of #73, 5: a fence in a blockquote is still a fence.
    def test_a_fence_inside_a_blockquote_is_code(self):
        self.write("GLOSSARY.md",
                   "> ```js\n> `src/in-fence.ts`\n> ```\n> `src/gone.ts`\n")
        out = self.assertFails("GLOSSARY.md:4: `src/gone.ts`")
        self.assertNotIn("in-fence", out.stderr)

    # Names

    def test_an_identifier_found_nowhere_outside_markdown_fails(self):
        self.write("src/app/a.ts", "export function liveName() {}\n")
        self.write("docs/agents/other.md", "deadName\n")
        self.write("CODING_STANDARDS.md",
                   "Call `liveName()`, not `deadName()` or `deadName`.\n"
                   "Then `PodKeeper.sentAt()`.\n")
        out = self.assertFails("CODING_STANDARDS.md:1: `deadName()`",
                               "CODING_STANDARDS.md:1: `deadName`",
                               "CODING_STANDARDS.md:2: `PodKeeper.sentAt()`")
        self.assertNotIn("liveName", out.stderr)

    def test_a_name_left_only_in_this_steps_own_files_fails(self):
        def allowing(reason):
            return json.dumps({"allow": [{"value": "x", "reason": reason}]})
        own = {
            "scripts/check.d/26-doc-pointers": "# `stepOnlyName`\n",
            "scripts/tests/test_doc_pointers.py": "TEST_ONLY_NAME = 1\n",
            SETTINGS: allowing("not settingsOnlyName"),
            # In the Starter each has a copy under template/code/ (the settings
            # under its _seed/).
            "template/code/scripts/check.d/26-doc-pointers": "# `stepCopyName`\n",
            "template/code/scripts/tests/test_doc_pointers.py": "TEST_COPY_NAME = 1\n",
            "template/code/_seed/" + SETTINGS: allowing("not settingsCopyName"),
        }
        for rel, text in own.items():
            self.write(rel, text)
        names = ["stepOnlyName", "TEST_ONLY_NAME", "settingsOnlyName",
                 "stepCopyName", "TEST_COPY_NAME", "settingsCopyName"]
        self.write("GLOSSARY.md", ", ".join(f"`{n}`" for n in names) + "\n")
        self.assertFails(*(f"`{n}`" for n in names))

    def test_an_identifier_found_outside_markdown_passes_in_any_file(self):
        self.write("src/app/a.ts", "export const LIVE_NAME = 1; // PodKeeper\n")
        self.write("scripts/tool.py", "def other_live(): pass\n")
        self.write("src/app/b.ts", "x.sent();\n")
        self.write("lib/untracked.rb", "def untracked_live; end\n", track=False)
        self.write("GLOSSARY.md",
                   "`LIVE_NAME`, `other_live`, `PodKeeper.sent()`, "
                   "`untracked_live`.\n")
        self.assertPasses()

    def test_a_name_only_in_an_ignored_file_fails(self):
        self.write(".gitignore", "build/\n")
        self.write("build/out.js", "const ignoredName = 1;\n", track=False)
        self.write("GLOSSARY.md", "`ignoredName`\n")
        self.assertFails("GLOSSARY.md:1: `ignoredName`")

    def test_a_match_inside_a_longer_word_does_not_count(self):
        self.write("src/app/a.ts", "const liveNameLonger = 1;\n")
        self.write("GLOSSARY.md", "`liveName`\n")
        self.assertFails("GLOSSARY.md:1:")

    def test_short_names_and_spans_that_are_not_names_are_skipped(self):
        self.write("GLOSSARY.md",
                   "`TZ`, `ask`, `x.ab()`, `InThing…`, `gone…()`, "
                   "`git grep -i`, `ThingResult<Made>`, `new Thing()`, "
                   "`gone-pressed`, `gone.test.ts`, `*.md`, "
                   "`log(`Thing refused: ${message}`)`, ``   ``.\n")
        self.assertPasses()

    # Review of #73, 2: any bare name.ext is a file name, not a code name.
    def test_a_bare_file_name_with_any_extension_is_skipped(self):
        self.write("GLOSSARY.md",
                   "`pyproject.toml`, `Cargo.toml`, `index.html`, `tsconfig.jsonc`\n")
        self.assertPasses()

    # The allow list

    def test_a_word_on_the_allow_list_passes(self):
        self.settings(allow=[{"value": "  otherApiName  ",
                              "reason": "A library's, never this project's: reasonName"}])
        self.write("docs/adr/0001-x.md",
                   "Not `otherApiName` nor `goneApiName` nor `reasonName`.\n")
        out = self.assertFails("docs/adr/0001-x.md:1: `goneApiName`",
                               "docs/adr/0001-x.md:1: `reasonName`")
        self.assertNotIn("otherApiName", out.stderr)

    # Review of #73, 3: an entry may be the whole span.
    def test_an_allow_entry_may_be_the_whole_span(self):
        self.settings(allow=[{"value": "ThirdParty.someMethod()", "reason": "a library's"}])
        self.write("GLOSSARY.md", "`ThirdParty.someMethod()`, `ThirdParty.goneMethod()`\n")
        out = self.assertFails("`ThirdParty.goneMethod()`: no file outside Markdown has"
                               " `ThirdParty`")
        self.assertNotIn("someMethod", out.stderr)

    # Review of #73, 10: an entry may carry keys besides value and reason.
    def test_an_allow_entry_may_carry_other_keys(self):
        self.settings(allow=[{"value": "otherApiName", "reason": "a library's",
                              "since": "2026"}])
        self.write("GLOSSARY.md", "`otherApiName`\n")
        self.assertPasses()

    def test_an_allow_entry_that_is_not_a_value_and_a_reason_exits_2(self):
        for entry in ["otherApiName", {"value": "otherApiName"},
                      {"reason": "why"}, {"value": "otherApiName", "reason": 3},
                      {"value": ["otherApiName"], "reason": "why"}]:
            with self.subTest(entry=entry):
                self.settings(allow=[entry])
                self.assertBroken(SETTINGS, '"allow"')

    # The settings file

    def test_without_a_settings_file_the_defaults_apply(self):
        self.write("GLOSSARY.md", "`src/gone.ts`, `scripts/gone`, `bin/gone`\n")
        out = self.assertFails("`src/gone.ts`", "`scripts/gone`")
        self.assertNotIn("bin/gone", out.stderr)

    def test_a_prefix_the_settings_name_is_checked(self):
        self.settings(prefixes=["bin/"])
        self.write("GLOSSARY.md", "`bin/gone`, `src/gone.ts`\n")
        out = self.assertFails("GLOSSARY.md:1: `bin/gone`")
        self.assertNotIn("src/gone.ts", out.stderr)

    def test_a_doc_the_settings_list_is_read(self):
        self.settings(docs=["GLOSSARY.md", "notes/*.md"])
        self.write("notes/a.md", "`src/gone-a.ts`\n")
        self.write("notes/b.md", "`src/gone-b.ts`\n")
        self.write("CODING_STANDARDS.md", "`src/gone-c.ts`\n")
        out = self.assertFails("notes/a.md:1:", "notes/b.md:1:")
        self.assertNotIn("gone-c", out.stderr)

    def test_a_key_left_out_takes_its_default(self):
        self.settings(allow=[])
        self.write("docs/adr/0002-y.md", "`src/gone.ts`\n")
        self.assertFails("docs/adr/0002-y.md:1: `src/gone.ts`")

    # Review of #73, 7: a doc glob may not leave the checkout.
    def test_a_doc_outside_the_checkout_exits_2_naming_the_settings(self):
        for entry in ["../*.md", "/tmp/*.md", "docs/../../x.md", "/etc/passwd"]:
            with self.subTest(entry=entry):
                self.settings(docs=[entry])
                self.assertBroken(SETTINGS, json.dumps(entry))

    # Review of #73, 8: ./ is the same doc.
    def test_a_dot_slash_doc_is_the_same_doc_and_read_once(self):
        self.settings(docs=["./CODING_STANDARDS.md", "CODING_STANDARDS.md",
                            "./docs/*.md"])
        self.write("CODING_STANDARDS.md", "[x](docs/agents/x.md) `src/gone.ts`\n")
        self.write("docs/agents/x.md", "`src/gone-x.ts`\n")
        out = self.assertFails("docs/agents/x.md:1:")
        self.assertEqual(out.stderr.count("CODING_STANDARDS.md:1:"), 1, out.stderr)

    def test_a_settings_file_that_is_not_json_exits_2_naming_it(self):
        self.write(SETTINGS, '{"prefixes": ["src/",]}\n')
        self.assertBroken(SETTINGS, "not valid JSON")

    def test_a_setting_of_the_wrong_type_exits_2_naming_it(self):
        for values, problem in [({"prefixes": "src/"}, '"prefixes" must be a list'),
                                ({"docs": [3]},
                                 '"docs" must list only items like "CODING_STANDARDS.md"'),
                                ({"allow": {}}, '"allow" must be a list'),
                                ({"prefix": ["src/"]}, 'unknown key "prefix"')]:
            with self.subTest(values=values):
                self.settings(**values)
                self.assertBroken(SETTINGS, problem)

    def test_a_settings_file_that_is_not_an_object_exits_2_naming_it(self):
        self.write(SETTINGS, '["src/"]\n')
        self.assertBroken(SETTINGS, "object")


class HeadingRule(DocPointersCase, unittest.TestCase):
    """The heading rule: every `**X** in `doc`` pointer in a tracked *.md names
    a heading or bold lead that doc has."""

    def test_a_heading_of_any_level_resolves(self):
        self.write("docs/guide.md", "# Top part\n\n### Deep part\n")
        self.write("notes.md", "See **Top part** in `docs/guide.md`.\n\n"
                               "And **Deep part** in `docs/guide.md`.\n")
        self.assertPasses()

    def test_a_renamed_heading_fails_naming_file_line_pointer_and_doc(self):
        self.write("docs/guide.md", "# Top part\n\n## Renamed part\n")
        self.write("skills/made-up/notes.md",
                   "Intro.\n\nFollow **Old part** in `docs/guide.md`.\n")
        self.assertFails("skills/made-up/notes.md:3:", "Old part", "docs/guide.md")

    # Bold leads

    def test_a_bold_lead_of_a_list_item_or_paragraph_resolves(self):
        self.write("docs/rules.md",
                   "# Rules\n\n"
                   "- **Never stack a made-up tip.** Wait for it.\n"
                   "- **Colon lead:** after it.\n\n"
                   "1. Open.\n2. **Begin.** Then go.\n\n"
                   "**Paragraph lead.** It opens the paragraph.\n")
        self.write("notes.md",
                   "**Never stack a made-up tip** in `docs/rules.md`, "
                   "**Colon lead** in `docs/rules.md`,\n"
                   "**Begin** in `docs/rules.md` and **Paragraph lead** in `docs/rules.md`.\n")
        self.assertPasses()

    def test_a_renamed_bold_lead_fails(self):
        self.write("docs/rules.md", "1. Open.\n2. **Commence.** Then go.\n")
        self.write("notes.md", "Do **Begin** in `docs/rules.md`.\n")
        self.assertFails("notes.md:1:", "**Begin** in `docs/rules.md`")

    def test_bold_text_that_is_not_a_lead_is_not_a_target(self):
        self.write("docs/rules.md",
                   "# Rules\n\nA sentence with **Mid bold** in it,\n"
                   "**Wrapped bold** opening its second line.\n\n"
                   "- An item, then **Item bold** later.\n")
        self.write("notes.md", "**Mid bold** in `docs/rules.md`\n\n"
                               "**Wrapped bold** in `docs/rules.md`\n\n"
                               "**Item bold** in `docs/rules.md`\n")
        self.assertFails("notes.md:1:", "notes.md:3:", "notes.md:5:")

    def test_backticks_inside_the_pointer_are_matched_as_written(self):
        self.write("docs/a.md", "## Run `tool`\n")
        self.write("docs/b.md", "## Run tool\n")
        self.write("notes.md", "**Run `tool`** in `docs/a.md`\n\n"
                               "**Run `tool`** in `docs/b.md`\n")
        out = self.assertFails("notes.md:3:")
        self.assertNotIn("notes.md:1:", out.stderr)

    # Where the doc is

    def test_a_bare_name_reads_the_pointing_files_folder(self):
        self.write("guide.md", "## Only at the root\n")
        self.write("docs/guide.md", "## Something else\n")
        self.write("docs/notes.md", "**Only at the root** in `guide.md`\n")
        self.assertFails("docs/notes.md:1:", "`guide.md`")

    def test_a_doc_with_a_slash_resolves_from_the_top(self):
        self.write("docs/guide.md", "## At the top\n")
        self.write("deep/er/notes.md", "**At the top** in `docs/guide.md`\n")
        self.write("deep/er/docs/guide.md", "## Something else\n")
        self.assertPasses()

    # What is skipped

    def test_a_target_that_is_not_markdown_is_skipped(self):
        self.write("some/file.json", "{}\n")
        self.write("notes.txt", "nothing\n")
        self.write("notes.md", "**Gone part** in `some/file.json`, "
                               "**Gone part** in `notes.txt`\n")
        self.assertPasses()

    def test_a_folder_target_is_ignored(self):
        self.write("some/folder/a.md", "# A\n")
        self.write("notes.md", "**Gone part** in `some/folder/`\n")
        self.assertPasses()

    def test_a_missing_doc_is_skipped(self):
        self.write("notes.md", "**Gone part** in `docs/absent.md`, "
                               "**Gone part** in `absent.md`\n")
        self.assertPasses()

    # Which files are read

    def test_every_tracked_markdown_file_is_read_and_nothing_else(self):
        self.write("docs/guide.md", "# Guide\n")
        self.write(".agents/skills/made-up/SKILL.md", "Text.\n\n**Gone a** in `docs/guide.md`\n")
        self.write("loose.md", "**Gone b** in `docs/guide.md`\n", track=False)
        self.write(".claude/skill-patches/0001-x.patch", "+**Gone c** in `docs/guide.md`\n")
        out = self.assertFails(".agents/skills/made-up/SKILL.md:3:")
        self.assertNotIn("Gone b", out.stderr)
        self.assertNotIn("Gone c", out.stderr)

    def test_a_pointer_in_a_fence_is_not_read(self):
        self.write("docs/guide.md", "# Guide\n")
        self.write("notes.md", "```\n**Gone a** in `docs/guide.md`\n```\n"
                               "~~~\n**Gone b** in `docs/guide.md`\n~~~\n"
                               "**Gone c** in `docs/guide.md`\n")
        out = self.assertFails("notes.md:7:")
        self.assertNotIn("Gone a", out.stderr)
        self.assertNotIn("Gone b", out.stderr)

    def test_a_heading_in_a_fence_is_not_a_target(self):
        self.write("docs/guide.md", "```md\n## Fenced part\n```\n")
        self.write("notes.md", "**Fenced part** in `docs/guide.md`\n")
        self.assertFails("notes.md:1:")

    # The "heading_exclude" setting

    def dead_pointer_under(self, *folders):
        self.write("docs/guide.md", "# Guide\n")
        for folder in folders:
            self.write(f"{folder}/notes.md", "**Gone part** in `docs/guide.md`\n")

    def test_an_excluded_prefix_is_not_read_and_others_are(self):
        self.settings(heading_exclude=["template/"])
        self.dead_pointer_under("template/code", "elsewhere")
        out = self.assertFails("elsewhere/notes.md:1:")
        self.assertNotIn("template/", out.stderr)

    def test_with_no_settings_file_or_no_key_nothing_is_excluded(self):
        self.dead_pointer_under("template/code")
        self.assertFails("template/code/notes.md:1:")
        self.settings(allow=[])
        self.assertFails("template/code/notes.md:1:")

    def test_a_heading_exclude_of_the_wrong_type_exits_2_naming_the_file(self):
        for value in ["template/", [3], {"template/": True}]:
            with self.subTest(value=value):
                self.settings(heading_exclude=value)
                self.assertBroken(SETTINGS, '"heading_exclude"')

    # Review of #75

    def test_only_one_trailing_dot_or_colon_is_dropped(self):
        self.write("docs/rules.md", "- **Ends twice..** Text.\n- **Ends colon dot:.** Text.\n")
        self.write("notes.md", "**Ends twice** in `docs/rules.md`\n\n"
                               "**Ends colon dot** in `docs/rules.md`\n")
        self.assertFails("notes.md:1:", "notes.md:3:")

    def test_a_pointer_with_its_own_trailing_dot_matches_the_lead(self):
        self.write("docs/rules.md", "- **Run.** do it\n")
        self.write("notes.md", "**Run.** in `docs/rules.md` and **Run:** in `docs/rules.md`\n")
        self.assertPasses()

    def test_a_dot_slash_or_dot_dot_doc_reads_the_pointing_files_folder(self):
        self.write("guide.md", "## At the top\n")
        self.write("docs/guide.md", "## In docs\n")
        self.write("docs/sub/notes.md", "**In docs** in `../guide.md`\n\n"
                                        "**At the top** in `../guide.md`\n")
        self.write("docs/notes.md", "**In docs** in `./guide.md`\n\n"
                                    "**At the top** in `./guide.md`\n")
        out = self.assertFails("docs/sub/notes.md:3:", "docs/notes.md:3:")
        self.assertNotIn("notes.md:1:", out.stderr)

    def test_a_pointer_inside_a_code_span_is_an_example(self):
        self.write("docs/guide.md", "# Guide\n")
        self.write("notes.md", "Write ``**Gone a** in `docs/guide.md` `` like so, "
                               "or `**Gone b** in `docs/guide.md``.\n\n"
                               "**Gone c** in `docs/guide.md`\n")
        out = self.assertFails("notes.md:3:")
        self.assertNotIn("Gone a", out.stderr)
        self.assertNotIn("Gone b", out.stderr)

    def test_a_doc_with_a_byte_order_mark_keeps_its_first_heading(self):
        (self.root / "docs").mkdir()
        (self.root / "docs/guide.md").write_bytes("\ufeff# First part\n".encode("utf-8"))
        self.git("add", "docs/guide.md")
        self.write("notes.md", "**First part** in `docs/guide.md`\n")
        self.assertPasses()

    def test_a_quoted_lead_a_wholly_bold_heading_and_extra_spaces_resolve(self):
        self.write("docs/guide.md", "> Intro.\n>\n> **Quoted lead.** Text.\n\n"
                                    "## **Bold head**\n\n## Spaced   out   head\n")
        self.write("notes.md", "**Quoted lead** in `docs/guide.md`, "
                               "**Bold head** in `docs/guide.md`,\n"
                               "**Spaced out  head** in `docs/guide.md`\n")
        self.assertPasses()

    def test_a_doc_outside_the_checkout_is_skipped_without_a_traceback(self):
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: (outside / "far.md").unlink())
        (outside / "far.md").write_bytes(b"\xff\xfe not UTF-8\n")
        self.write("notes.md", f"**Gone a** in `{outside}/far.md`\n\n"
                               f"**Gone b** in `../{outside.name}/far.md`\n\n"
                               "**Gone c** in `../../far.md`\n")
        out = self.assertPasses()
        self.assertNotIn("Traceback", out.stderr)

    def test_a_pointing_file_that_is_not_utf_8_is_skipped(self):
        self.write("docs/guide.md", "# Guide\n")
        (self.root / "latin.md").write_bytes(b"caf\xe9 **Gone** in `docs/guide.md`\n")
        self.git("add", "latin.md")
        self.assertPasses()

    def test_a_target_doc_that_is_not_utf_8_exits_2_naming_it(self):
        (self.root / "latin.md").write_bytes(b"# caf\xe9\n")
        self.git("add", "latin.md")
        self.write("notes.md", "**Gone** in `latin.md`\n")
        self.assertBroken("latin.md: not UTF-8")

    # #89 review, 3: run from a subfolder, a doc is still named from the top.
    def test_a_target_doc_that_is_not_utf_8_is_named_from_the_top_from_a_subfolder(self):
        (self.root / "docs").mkdir()
        (self.root / "docs/latin.md").write_bytes(b"# caf\xe9\n")
        self.git("add", "docs/latin.md")
        self.write("notes.md", "**Gone** in `docs/latin.md`\n")
        out = self.run_step(cwd=self.root / "docs")
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertTrue(out.stderr.startswith("docs/latin.md: not UTF-8"), out.stderr)


if __name__ == "__main__":
    unittest.main()
