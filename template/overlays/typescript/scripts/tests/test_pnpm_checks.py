"""The TypeScript overlay's pnpm steps against a throwaway repo:
check.d/51-package-manager (package.json names `packageManager` when a workflow's
pnpm/action-setup has no `version`), check.d/53-pnpm-only (no npm or npx in
workflows or package.json scripts) and check.d/59-test-copies (no test code copied
between files, no import from a test file; jscpd is a fake `pnpm` here). Each test
copies the step, and the code-layer files it imports (`support`), into the repo, as
a project holds them."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import command, remove_tree, source  # noqa: E402

STEPS = Path(__file__).resolve().parents[1] / "check.d"

CHECK_YML = """\
    name: check
    on: [pull_request]
    jobs:
      check:
        runs-on: ubuntu-latest
        steps:
          - uses: actions/checkout@v4
          # pnpm's version comes from package.json's `packageManager` field.
          - if: hashFiles('package.json') != ''
            uses: pnpm/action-setup@v4
          - uses: actions/setup-node@v4
            with:
              node-version: lts/*
          - run: scripts/setup
          - run: scripts/check
"""


# #89 review, 1: package.json that is UTF-8 but not one JSON object; each step
# reads it with check_step.read_json_object, so all three say the same.
NOT_AN_OBJECT = (("{", "package.json: not valid JSON"),
                 ("[]", "package.json: must be a JSON object, not a list"),
                 ("null", "package.json: must be a JSON object, not null"))


class Repo(unittest.TestCase):
    step = ""
    # The code-layer files the step imports, copied to the same paths in the repo.
    support = (".claude/hooks/actions_yaml.py", "scripts/lib/check_step.py")

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)
        subprocess.run(["git", "init", "-q", self.root], check=True)
        (self.root / ".github/workflows").mkdir(parents=True)
        for rel, src in ((f"scripts/check.d/{self.step}", STEPS / self.step),
                         *((rel, source(rel)) for rel in self.support)):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, self.root / rel)

    def workflow(self, name, text):
        (self.root / ".github/workflows" / name).write_text(textwrap.dedent(text))

    def package(self, **fields):
        (self.root / "package.json").write_text(json.dumps({"name": "demo", **fields}))

    def run_step(self, cwd=None, env=None):
        return subprocess.run(command([self.root / "scripts/check.d" / self.step]),
                              cwd=cwd or self.root, env=env, capture_output=True,
                              text=True)

    def assertPasses(self):
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def assertFails(self, *words):
        out = self.run_step()
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        for w in words:
            self.assertIn(w, out.stderr)

    def assertBroken(self, *words):
        """The step can't check (exit 2), says why without a traceback, and names
        each of words."""
        out = self.run_step()
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        self.assertNotIn("Traceback", out.stderr)
        for w in words:
            self.assertIn(w, out.stderr)


class PackageManager(Repo):
    step = "51-package-manager"

    def test_missing_package_manager_with_an_unversioned_action_setup_fails(self):
        self.workflow("check.yml", CHECK_YML)
        self.package()
        self.assertFails("packageManager", "check.yml")
        # #41 review: an example version would drift from the seed's pin; name none
        self.assertNotRegex(self.run_step().stderr, r"pnpm@\d")

    def test_package_manager_set_passes(self):
        self.workflow("check.yml", CHECK_YML)
        self.package(packageManager="pnpm@10.12.1")
        self.assertPasses()

    def test_an_action_setup_with_its_own_version_needs_no_field(self):
        self.workflow("check.yml", CHECK_YML.replace(
            "            uses: pnpm/action-setup@v4\n",
            "            uses: pnpm/action-setup@v4\n            with:\n"
            "              version: 10\n"))
        self.package()
        self.assertPasses()

    def test_a_version_in_the_next_step_does_not_count(self):
        self.workflow("check.yml", CHECK_YML.replace(
            "node-version: lts/*", "node-version: lts/*\n              version: 10"))
        self.package()
        self.assertFails("packageManager")

    def test_any_workflow_is_read_not_only_check_yml(self):
        self.workflow("check.yml", "on: [pull_request]\njobs: {}\n")
        self.workflow("release.yaml", CHECK_YML)
        self.package()
        self.assertFails("release.yaml")

    def test_an_action_setup_only_inside_a_run_script_is_not_a_step(self):
        # #97: a block scalar's text is script, not steps
        self.workflow("check.yml", CHECK_YML.replace(
            "          - if: hashFiles('package.json') != ''\n"
            "            uses: pnpm/action-setup@v4\n",
            "          - run: |\n"
            "              cat > example.yml <<'YAML'\n"
            "              - uses: pnpm/action-setup@v4\n"
            "              YAML\n"))
        self.package()
        self.assertPasses()

    def test_an_input_named_uses_under_another_steps_with_is_not_a_step(self):
        # #102: only a step's own `uses:` is a step
        self.workflow("check.yml", CHECK_YML.replace(
            "          - if: hashFiles('package.json') != ''\n"
            "            uses: pnpm/action-setup@v4\n",
            "          - uses: example/run-action@v1\n"
            "            with:\n"
            "              uses: pnpm/action-setup\n"))
        self.package()
        self.assertPasses()

    def test_no_workflow_uses_pnpm_action_setup_passes(self):
        self.workflow("check.yml", CHECK_YML.replace("pnpm/action-setup@v4",
                                                     "actions/cache@v4"))
        self.package()
        self.assertPasses()

    # #89: package.json is read with check_step.read_text, never a traceback
    def test_a_package_json_that_is_not_utf_8_exits_2_naming_it(self):
        self.workflow("check.yml", CHECK_YML)
        (self.root / "package.json").write_bytes(b'{"name": "caf\xe9"}')
        self.assertBroken("package.json", "not UTF-8")

    def test_a_package_json_that_is_not_one_json_object_exits_2_naming_it(self):
        self.workflow("check.yml", CHECK_YML)
        for text, said in NOT_AN_OBJECT:
            with self.subTest(text):
                (self.root / "package.json").write_text(text)
                self.assertBroken(said)


class PnpmOnly(Repo):
    step = "53-pnpm-only"

    def test_the_overlay_shape_passes(self):
        self.workflow("check.yml", CHECK_YML)
        self.package(scripts={"lint": "oxlint", "check": "pnpm exec tsc --noEmit",
                              "all": "npm-run-all lint check"},
                     packageManager="pnpm@10.12.1")
        self.assertPasses()

    def test_npm_in_a_workflow_run_fails(self):
        self.workflow("release.yml", CHECK_YML.replace(
            "run: scripts/check", "run: npm pkg set version=1.0.0"))
        self.package()
        self.assertFails("release.yml:15", "npm pkg set")

    def test_npx_in_a_multi_line_run_fails(self):
        self.workflow("check.yml", CHECK_YML.replace(
            "run: scripts/check", "run: |\n              scripts/check\n"
                                  "              npx playwright test"))
        self.package()
        self.assertFails("check.yml:17", "npx playwright")

    def test_npm_cache_in_setup_node_fails(self):
        self.workflow("check.yml", CHECK_YML.replace(
            "node-version: lts/*", "node-version: lts/*\n              cache: 'npm'"))
        self.package()
        self.assertFails("check.yml")

    def test_npm_named_only_in_a_comment_passes(self):
        self.workflow("check.yml", CHECK_YML.replace(
            "- run: scripts/setup", "- run: scripts/setup  # not npm install"))
        self.package()
        self.assertPasses()

    def test_npx_in_a_package_script_fails(self):
        self.package(scripts={"e2e": "npx playwright test"})
        self.assertFails("package.json", "e2e", "npx playwright test")

    def test_npm_after_a_shell_operator_in_a_package_script_fails(self):
        self.package(scripts={"build": "tsc && npm run bundle"})
        self.assertFails("package.json", "build")

    # #89: package.json is read with check_step.read_text, never a traceback
    def test_a_package_json_that_is_not_utf_8_exits_2_naming_it(self):
        (self.root / "package.json").write_bytes(b'{"name": "caf\xe9"}')
        self.assertBroken("package.json", "not UTF-8")

    def test_a_package_json_that_is_not_one_json_object_exits_2_naming_it(self):
        for text, said in NOT_AN_OBJECT:
            with self.subTest(text):
                (self.root / "package.json").write_text(text)
                self.assertBroken(said)

    def test_scripts_that_are_not_an_object_of_strings_exit_2_naming_package_json(self):
        for scripts in ("x", [], {"e2e": 1}):
            with self.subTest(scripts=scripts):
                self.package(scripts=scripts)
                self.assertBroken('package.json: "scripts" must be an object of strings')

    def test_no_package_json_and_no_workflows_passes(self):
        shutil.rmtree(self.root / ".github")
        self.assertPasses()


# A fake `pnpm` for 59-test-copies: it records each call's arguments in `calls`
# (one JSON list a line), copies the folder of files it was given (the last
# argument) to `seen`, and writes jscpd-report.json in the --output folder, as
# jscpd 5.4.3's json reporter does, from `report.json`: {"duplicates": [...],
# "code": <exit code>, "output": <printed>}. "{files}" in a duplicate's name is
# the folder of files, as --absolute makes jscpd name it.
FAKE_PNPM = r"""
import json, os, shutil, sys
here = os.environ["FAKE_PNPM_DIR"]
args = sys.argv[1:]
with open(os.path.join(here, "calls"), "a") as f:
    f.write(json.dumps(args) + "\n")
files = args[-1]
shutil.rmtree(os.path.join(here, "seen"), ignore_errors=True)
shutil.copytree(files, os.path.join(here, "seen"))
with open(os.path.join(here, "report.json")) as f:
    report = json.load(f)
for clone in report["duplicates"]:
    for side in ("firstFile", "secondFile"):
        clone[side]["name"] = clone[side]["name"].replace("{files}", files)
print(report.get("output", ""), end="")
if report.get("code", 0) == 0:
    out = args[args.index("--output") + 1]
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "jscpd-report.json"), "w") as f:
        json.dump({"duplicates": report["duplicates"], "statistics": {}}, f)
sys.exit(report.get("code", 0))
"""

# Five module-scope lines, well over the step's threshold.
SCREENS = ("const laptop = { x: 0, y: 0, width: 1920, height: 1040 };\n"
           "const monitor = { x: 1920, y: 0, width: 2560, height: 1400 };\n"
           "const twoScreens = { workAreas: [laptop, monitor], primary: laptop };\n"
           "const size = { width: 340, height: 460 };\n"
           "const defaultSpot = { x: 1920 - 340 - 24, y: 1040 - 460 - 24 };\n")
SETTINGS = ".claude/checks/test-copies.json"


def indented(text):
    return "".join("  " + line + "\n" for line in text.splitlines())


def blanked(text):
    """text as the step hands it to jscpd when every line is blanked: as many
    lines, all empty."""
    return "\n" * text.count("\n")


def side(path, start, end):
    return {"name": "{files}/" + path + ".ts", "start": start, "end": end}


class TestCopies(Repo):
    step = "59-test-copies"
    support = ("scripts/lib/check_step.py", "scripts/lib/ts_scan.py")

    def setUp(self):
        super().setUp()
        self.fake = self.root.parent / (self.root.name + "-pnpm")
        (self.fake / "bin").mkdir(parents=True)
        self.addCleanup(remove_tree, self.fake)
        pnpm = self.fake / "bin" / "pnpm"
        pnpm.write_text(f"#!{sys.executable}\n" + FAKE_PNPM)
        pnpm.chmod(0o755)
        self.report()
        self.package(devDependencies={"jscpd": "^5.4.3"})

    def write(self, rel, text):
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(text)

    def settings(self, value):
        self.write(SETTINGS, json.dumps(value))

    def report(self, *clones, code=0, output=""):
        """What the fake jscpd reports: each clone (first side, second side,
        tokens), a side from side() or a {"name", "start", "end"} of its own."""
        dups = [{"format": "typescript", "lines": a["end"] - a["start"] + 1,
                 "tokens": tokens, "firstFile": a, "secondFile": b}
                for a, b, tokens in clones]
        (self.fake / "report.json").write_text(
            json.dumps({"duplicates": dups, "code": code, "output": output}))

    def run_step(self, cwd=None, env=None):
        env = dict(os.environ, FAKE_PNPM_DIR=str(self.fake),
                   PATH=str(self.fake / "bin") + os.pathsep + os.environ["PATH"])
        return super().run_step(cwd=cwd, env=env)

    def calls(self):
        log = self.fake / "calls"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def seen(self, rel):
        """The text the step gave jscpd for rel."""
        return (self.fake / "seen" / (rel + ".ts")).read_text()

    def assertSeen(self, rel, text):
        self.run_step()
        self.assertEqual(self.seen(rel), text)

    # A copy at module scope: both blocks go to jscpd, and its clone names both.
    def test_a_block_copied_between_two_test_files_fails_naming_both(self):
        self.write("src/app/a.test.ts", SCREENS + "it('a', () => {});\n")
        self.write("src/app/b.test.ts",
                   "import { it } from 'vitest';\n\n" + SCREENS + "it('b', () => {});\n")
        self.assertSeen("src/app/a.test.ts", SCREENS + "\n")
        self.assertEqual(self.seen("src/app/b.test.ts"), "\n\n" + SCREENS + "\n")
        self.report((side("src/app/a.test.ts", 1, 5), side("src/app/b.test.ts", 3, 7), 60))
        self.assertFails("src/app/a.test.ts:1-5", "src/app/b.test.ts:3-7", "(60 tokens)",
                         "src/test-support/")

    def test_a_block_copied_from_test_support_into_a_test_fails(self):
        self.write("src/test-support/screens.ts", "export " + SCREENS)
        self.write("src/app/a.test.ts", "\n" + SCREENS)
        self.assertSeen("src/test-support/screens.ts", "export " + SCREENS)
        self.assertEqual(self.seen("src/app/a.test.ts"), "\n" + SCREENS)
        self.report((side("src/test-support/screens.ts", 1, 5),
                     side("src/app/a.test.ts", 2, 6), 58))
        self.assertFails("src/test-support/screens.ts:1-5", "src/app/a.test.ts:2-6")

    def test_the_same_block_twice_in_one_file_passes(self):
        self.write("src/app/a.test.ts", SCREENS + "\nconst gap = 1;\n\n" + SCREENS)
        self.report((side("src/app/a.test.ts", 1, 5), side("src/app/a.test.ts", 9, 13), 60))
        self.assertPasses()

    # A fixture in a describe body is compared: the describe lines stay too.
    def test_a_fixture_copied_into_two_describe_blocks_fails(self):
        a = "describe('a', () => {\n" + indented(SCREENS) + "});\n"
        self.write("src/app/a.test.ts", a)
        self.write("src/app/b.test.ts", a.replace("'a'", "'b'"))
        self.assertSeen("src/app/a.test.ts", a)
        self.report((side("src/app/a.test.ts", 1, 7), side("src/app/b.test.ts", 1, 7), 70))
        self.assertFails("src/app/a.test.ts:1-7", "src/app/b.test.ts:1-7")

    # Idiom: the same lines in test and hook bodies are never compared.
    def test_the_same_lines_inside_two_tests_pass(self):
        for name in ("a", "b"):
            self.write(f"src/app/{name}.test.ts", "describe('x', () => {\n"
                       f"  it('{name}', () => {{\n" + indented(indented(SCREENS))
                       + "  });\n  beforeEach(() => {\n" + indented(indented(SCREENS))
                       + "  });\n});\n")
        self.assertSeen("src/app/a.test.ts", "describe('x', () => {\n" + "\n" * 14 + "});\n")
        self.assertPasses()

    def test_the_same_lines_inside_skip_if_and_each_tests_pass(self):
        text = ("it.skipIf(process.platform === 'win32')('a', () => {\n" + indented(SCREENS)
                + "});\ntest.each([1, 2])('a %i', (n) => {\n" + indented(SCREENS) + "});\n"
                + "it.each`\n  a | b\n  ${1} | ${2}\n`('a $a', () => {\n" + indented(SCREENS)
                + "});\n")
        self.write("src/app/a.test.ts", text)
        self.assertSeen("src/app/a.test.ts", blanked(text))

    def test_a_fixture_holding_a_multi_line_template_is_compared_whole(self):
        fixture = ("const fixture = {\n  note: `hello\nit was fun`,\n"
                   + indented(SCREENS.replace("const ", "").replace(" = ", ": ")
                              .replace(";", ",")) + "};\n")
        self.write("src/app/a.test.ts", fixture)
        self.assertSeen("src/app/a.test.ts", fixture)

    def test_a_template_line_at_column_0_inside_a_test_keeps_the_test_blanked(self):
        text = ("it('a', () => {\n  expect(x).toBe(\n`hello\nworld`);\n" + indented(SCREENS)
                + "});\n")
        self.write("src/app/a.test.ts", text)
        self.assertSeen("src/app/a.test.ts", blanked(text))

    def test_an_export_holding_from_in_a_string_is_compared_whole(self):
        body = ("const laptop = {\n  x: 0,\n  y: 0,\n  width: 1920,\n"
                "  height: 1040,\n  label: \"sent from 'Scout'\",\n};\n")
        self.write("src/test-support/screens.ts", "export " + body)
        self.assertSeen("src/test-support/screens.ts", "export " + body)

    def test_a_fixture_using_import_meta_is_compared_whole(self):
        fixture = ("const packText = await readFile(\n  new URL('fixtures/made-up.beanpack',"
                   " import.meta.url),\n  'utf8',\n);\n"
                   "const where = new URL(\n  '../made-up.beanpack',\n  import.meta.url,\n);\n")
        self.write("src/app/a.test.ts", fixture)
        self.assertSeen("src/app/a.test.ts", fixture)

    def test_import_lists_and_re_exports_shared_by_two_files_pass(self):
        text = ("import {\n  describe,\n  expect,\n  it,\n  beforeEach,\n  afterEach,\n"
                "  vi,\n} from 'vitest';\nimport { readFile, writeFile, mkdtemp, rm } "
                "from 'node:fs/promises';\nexport { laptop, monitor, size } from "
                "'../test-support/screens.ts';\nexport * from '../test-support/fakes.ts';\n")
        self.write("src/app/a.test.ts", text)
        self.write("src/app/b.test.ts", text)
        self.assertSeen("src/app/a.test.ts", blanked(text))
        self.assertEqual(self.seen("src/app/b.test.ts"), blanked(text))
        self.assertPasses()

    # The allow list: owned, whole lines only.
    def test_a_copy_of_an_allowed_expected_value_passes(self):
        # Whitespace runs are squeezed and ends trimmed on both sides.
        self.write("src/app/a.test.ts", "describe('x', () => {\n"
                   + indented(SCREENS.replace(", ", ",  ")) + "});\n")
        self.settings({"allow": [{"value": "  " + line.replace(" ", "   ") + " ",
                                  "reason": "Electron's screen sizes, byte for byte"}
                                 for line in SCREENS.splitlines()]})
        self.assertSeen("src/app/a.test.ts", "describe('x', () => {\n" + "\n" * 5 + "});\n")
        self.assertPasses()

    def test_an_allow_list_naming_other_code_still_fails(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.write("src/app/b.test.ts", SCREENS)
        self.settings({"allow": [{"value": "const other = 1;", "reason": "x"}]})
        self.assertSeen("src/app/a.test.ts", SCREENS)
        self.report((side("src/app/a.test.ts", 1, 5), side("src/app/b.test.ts", 1, 5), 60))
        self.assertFails("src/app/a.test.ts:1-5")

    def test_an_entry_matching_part_of_a_line_exempts_nothing(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.settings({"allow": [{"value": "width", "reason": "x"}]})
        self.assertSeen("src/app/a.test.ts", SCREENS)

    def test_the_lines_left_after_one_allowed_line_still_fail(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.write("src/app/b.test.ts", SCREENS)
        self.settings({"allow": [{"value": "const size = { width: 340, height: 460 };",
                                  "reason": "x"}]})
        self.assertSeen("src/app/a.test.ts",
                        SCREENS.replace("const size = { width: 340, height: 460 };", ""))
        self.report((side("src/app/a.test.ts", 1, 3), side("src/app/b.test.ts", 1, 3), 45))
        self.assertFails("src/app/a.test.ts:1-3", "src/app/b.test.ts:1-3")

    def test_no_settings_file_or_no_allow_key_allows_nothing(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.assertSeen("src/app/a.test.ts", SCREENS)
        self.settings({})
        self.assertSeen("src/app/a.test.ts", SCREENS)

    def test_allowed_lines_are_found_from_a_subfolder_too(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.settings({"allow": [{"value": line, "reason": "x"} for line in SCREENS.splitlines()]})
        out = self.run_step(cwd=self.root / "src")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.seen("src/app/a.test.ts"), blanked(SCREENS))

    def test_a_malformed_allow_entry_exits_2_naming_the_file(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.settings({"allow": ["const size = 1;"]})
        self.assertBroken(SETTINGS)

    # The threshold: owned, 22 by default.
    def test_min_tokens_comes_from_the_settings_or_is_22(self):
        self.write("src/app/a.test.ts", SCREENS)
        for value, want in (({"min_tokens": 30}, "30"), (None, "22"), ({}, "22")):
            if value is None:
                (self.root / SETTINGS).unlink(missing_ok=True)
            else:
                self.settings(value)
            self.assertPasses()
            args = self.calls()[-1]
            self.assertEqual(args[args.index("--min-tokens") + 1], want, value)
            self.assertEqual(args[args.index("--min-lines") + 1], "4")

    # Review of #76, 9: jscpd 5 skips a file over --max-size (1mb by default).
    def test_jscpd_is_told_to_read_the_largest_file_given(self):
        big = SCREENS + "const pad = 1;\n" * 80_000
        self.write("src/app/a.test.ts", big)
        self.write("src/app/b.test.ts", SCREENS)
        self.assertPasses()
        args = self.calls()[-1]
        self.assertGreaterEqual(int(args[args.index("--max-size") + 1]),
                                len(big.encode("utf-8")))

    def test_a_min_tokens_that_is_not_a_whole_number_exits_2_naming_the_file(self):
        self.write("src/app/a.test.ts", SCREENS)
        for value in ("30", 22.5, True, 0):
            with self.subTest(value=value):
                self.settings({"min_tokens": value})
                self.assertBroken(SETTINGS, "min_tokens")
        self.assertEqual(self.calls(), [])

    # jscpd: required, and its report read wherever it runs.
    def test_jscpd_missing_from_package_json_fails_with_the_fix_without_running_pnpm(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.package(devDependencies={"vitest": "^5.0.5"}, dependencies={"zod": "^4"})
        self.assertFails("pnpm add -D jscpd")
        (self.root / "package.json").unlink()
        self.assertFails("pnpm add -D jscpd")
        self.assertEqual(self.calls(), [])

    # #89: a regression test for the move onto check_step.read_text
    def test_a_package_json_that_is_not_utf_8_exits_2_naming_it(self):
        self.write("src/app/a.test.ts", SCREENS)
        (self.root / "package.json").write_bytes(b'{"devDependencies": {"jscpd": "caf\xe9"}}')
        self.assertBroken("package.json")
        self.assertEqual(self.calls(), [])

    def test_a_package_json_that_is_not_one_json_object_exits_2_naming_it(self):
        self.write("src/app/a.test.ts", SCREENS)
        for text, said in NOT_AN_OBJECT:
            with self.subTest(text):
                (self.root / "package.json").write_text(text)
                self.assertBroken(said)
        self.assertEqual(self.calls(), [])

    def test_jscpd_failing_exits_2_with_its_output(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.report(code=1, output="ERR_PNPM_RECURSIVE_EXEC_FIRST_FAIL spawn jscpd ENOENT\n")
        self.assertBroken("jscpd failed", "spawn jscpd ENOENT")

    def test_a_windows_path_from_jscpd_is_matched_by_its_end(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.write("src/app/b.test.ts", SCREENS)
        tmp = "\\\\?\\C:\\Users\\dev\\AppData\\Local\\Temp\\tmpq1w2e3\\files\\"
        self.report(({"name": tmp + "src\\app\\a.test.ts.ts", "start": 1, "end": 5},
                     {"name": tmp + "src\\app\\b.test.ts.ts", "start": 1, "end": 5}, 60))
        self.assertFails("src/app/a.test.ts:1-5 and src/app/b.test.ts:1-5")

    def test_a_file_jscpd_was_not_given_exits_2_saying_so(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.report((side("src/app/a.test.ts", 1, 5), side("src/app/other.test.ts", 1, 5), 60))
        self.assertBroken("didn't give it", "other.test.ts")

    # Every way a test reaches into another test file, and none in a comment or string.
    def test_a_test_importing_from_another_test_file_fails(self):
        self.write("src/app/a.test.ts",
                   "import { it } from 'vitest';\nimport { laptop } from './b.test.ts';\n")
        self.write("src/app/b.test.ts", "export const laptop = 1;\n")
        self.assertFails("src/app/a.test.ts:2: import { laptop } from './b.test.ts';",
                         "src/test-support/")

    # #115: the step numbers the import as git does (line 3), so it must quote
    # git's line 3 too, not the line str.splitlines() puts there after a form feed.
    def test_an_import_after_a_form_feed_is_quoted_from_the_line_git_numbers(self):
        self.write("src/app/a.test.ts", "import { it } from 'vitest';\n\f\n"
                                        "import { laptop } from './b.test.ts';\n")
        self.write("src/app/b.test.ts", "export const laptop = 1;\n")
        self.assertFails("src/app/a.test.ts:3: import { laptop } from './b.test.ts';")

    def test_a_test_importing_from_test_support_passes(self):
        self.write("src/app/a.test.ts",
                   "import { laptop } from '../test-support/screens.ts';\n")
        self.write("src/test-support/screens.ts", "export const laptop = 1;\n")
        self.assertPasses()

    def test_dynamic_import_require_vi_mock_and_import_actual_of_a_test_file_fail(self):
        self.write("src/app/a.test.ts",
                   "vi.mock('./b.test');\n"
                   "const b = await vi.importActual('./b.test.ts');\n"
                   "const c = await import('./c.spec.js');\n"
                   "const d = require(\"./d.test\");\n")
        self.assertFails("src/app/a.test.ts:1:", "src/app/a.test.ts:2:",
                         "src/app/a.test.ts:3:", "src/app/a.test.ts:4:")

    def test_a_re_export_of_a_test_file_fails(self):
        self.write("src/test-support/screens.ts", "export { laptop } from '../app/b.test.ts';\n")
        self.assertFails("src/test-support/screens.ts:1:")

    def test_a_comment_naming_a_test_file_passes(self):
        self.write("src/app/a.test.ts",
                   "// moved here from './b.test.ts'\n/* import { x } from './b.test' */\n")
        self.assertPasses()

    def test_a_string_naming_a_test_file_passes(self):
        self.write("src/app/a.test.ts",
                   "const line = \"import { x } from './b.test'\";\n"
                   "const call = `vi.mock('./b.test.ts')`;\n"
                   "const req = 'require(\"./b.test\")';\n")
        self.assertPasses()

    # What is scanned: the checkout's src/, wherever the step runs.
    def test_run_from_a_subfolder_it_still_names_the_copies(self):
        self.write("src/app/a.test.ts", SCREENS)
        self.write("src/app/b.test.ts", SCREENS)
        self.report((side("src/app/a.test.ts", 1, 5), side("src/app/b.test.ts", 1, 5), 60))
        out = self.run_step(cwd=self.root / "src")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("src/app/a.test.ts:1-5", out.stderr)

    def test_a_tree_with_no_test_files_passes_without_running_jscpd(self):
        self.write("src/app/a.ts", SCREENS)
        self.assertPasses()
        self.assertEqual(self.calls(), [])

    def test_a_test_file_outside_src_is_not_scanned(self):
        self.write("tests/a.test.ts", "import { x } from './b.test';\n" + SCREENS)
        self.write("scripts/b.test.ts", SCREENS)
        self.assertPasses()
        self.assertEqual(self.calls(), [])
        self.write("src/app/c.test.ts", SCREENS)
        self.assertPasses()
        self.assertEqual(sorted(p.relative_to(self.fake / "seen").as_posix()
                                for p in (self.fake / "seen").rglob("*.ts")),
                         ["src/app/c.test.ts.ts"])

    def test_spec_and_tsx_test_files_are_scanned(self):
        self.write("src/app/a.spec.ts", SCREENS)
        self.write("src/app/b.test.tsx", SCREENS)
        self.write("src/app/c.ts", SCREENS)
        self.assertSeen("src/app/a.spec.ts", SCREENS)
        self.assertEqual(self.seen("src/app/b.test.tsx"), SCREENS)
        self.assertFalse((self.fake / "seen/src/app/c.ts.ts").exists())
        self.report((side("src/app/a.spec.ts", 1, 5), side("src/app/b.test.tsx", 1, 5), 60))
        self.assertFails("src/app/a.spec.ts:1-5", "src/app/b.test.tsx:1-5")

    # Review of CS-65, 1: only a real re-export is blanked, never the code before one.
    def test_code_before_a_re_export_in_a_barrel_file_is_compared(self):
        # semi: false, so no `;` stops a match from the helper's `export` to a `from`
        text = ("export function makeScreens() {\n" + indented(SCREENS.replace(";", ""))
                + "  return twoScreens\n}\n"
                "export * from './more.ts'\nexport type { Screen } from './screen.ts'\n"
                "export * as fakes from './fakes.ts'\n")
        self.write("src/test-support/screens.ts", text)
        self.assertSeen("src/test-support/screens.ts", text.split("export *")[0] + "\n\n\n")

    # Item 2: an import without a semicolon ends at its module.
    def test_imports_without_semicolons_are_blanked_and_end_at_their_module(self):
        text = ("import { describe, expect, it, beforeEach, afterEach, vi } from 'vitest'\n"
                "import {\n  readFile,\n  writeFile,\n  mkdtemp,\n} from 'node:fs/promises'\n"
                "import 'fake-indexeddb/auto'\n" + SCREENS.replace(";", "")
                + "const after = { done: true };\n")
        self.write("src/app/a.test.ts", text)
        self.assertSeen("src/app/a.test.ts", "\n" * 7 + SCREENS.replace(";", "")
                        + "const after = { done: true };\n")

    # Review of #76, 6: test.extend makes a fixture, not a test; it is compared.
    def test_a_fixture_made_with_test_extend_is_compared_whole(self):
        text = ("const screenTest = test.extend({\n  screens: async ({}, use) => {\n"
                + indented(indented(SCREENS)) + "    await use(twoScreens);\n  },\n});\n")
        self.write("src/app/a.test.ts", text)
        self.assertSeen("src/app/a.test.ts", text)

    # Review of #76, 8: an import alias without a `;` ends at its line.
    def test_an_import_alias_without_a_semicolon_ends_at_its_line(self):
        code = SCREENS.replace(";", "")
        self.write("src/app/a.test.ts", "import Screen = Geometry.Screen\n" + code)
        self.assertSeen("src/app/a.test.ts", "\n" + code)

    # Item 3: a path is matched whole, never by the end of a longer one.
    def test_a_path_ending_in_another_scanned_path_is_named_whole(self):
        self.write("src/a.test.ts", SCREENS)
        self.write("src/files/src/a.test.ts", SCREENS)
        self.write("src/b.test.ts", SCREENS)
        self.report((side("src/files/src/a.test.ts", 1, 5), side("src/b.test.ts", 1, 5), 60))
        out = self.run_step()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn("src/files/src/a.test.ts:1-5 and src/b.test.ts:1-5", out.stderr)

    # Item 4: a file the step can't read as UTF-8 is named, not a traceback.
    def test_a_test_file_that_is_not_utf_8_exits_2_naming_it(self):
        (self.root / "src/app").mkdir(parents=True)
        (self.root / "src/app/a.test.ts").write_bytes(b"const s = '\xff\xfe';\n")
        self.assertBroken("src/app/a.test.ts", "UTF-8")
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
