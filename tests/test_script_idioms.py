"""scripts/check.d/85-script-idioms, run in a throwaway git repo: a managed step
that reads text itself fails the helper rule, a git call that passes
--porcelain, --name-only or ls-files without -z fails the -z rule anywhere
under template/ or bin/, and an allowed line passes."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "tests"))
from check_d_case import CheckDCase  # noqa: E402

STEP = "template/code/scripts/check.d/30-fixture"
OVERLAY_STEP = "template/overlays/python/scripts/check.d/50-fixture"
HOOK = "template/code/.claude/hooks/fixture.py"
BIN = "bin/fixture"


def script(body):
    """A Python script with a module docstring and body."""
    return f'#!/usr/bin/env python3\n"""A fixture."""\nimport subprocess\n\n{body}\n'


class ScriptIdioms(CheckDCase, unittest.TestCase):
    step = "85-script-idioms"

    def assertFailsWith(self, rel, body, *where):
        self.write(rel, script(body))
        return self.assertFails(f"{rel}:5:", *where)

    def test_a_clean_tree_passes(self):
        self.write(STEP, script("print('ok')"))
        self.assertPasses()

    def test_a_step_that_opens_a_file_for_text_fails(self):
        self.assertFailsWith(STEP, "text = open('a.txt').read()", "open(")

    def test_each_text_read_fails_in_a_managed_step(self):
        for body in ("text = open('a.txt', encoding='utf-8').read()",
                     "text = Path('a.txt').read_text()",
                     "data = json.load(f)",
                     "data = json.loads(read_text('a.json'))",
                     "x = (open('a.txt').read(), 'rb')",
                     "out = subprocess.run(['git', 'ls-files', '-z'])",
                     "line = ' '.join(text.split())",
                     'line = " ".join(text.split())'):
            for rel in (STEP, OVERLAY_STEP):
                with self.subTest(body=body, rel=rel):
                    self.assertFailsWith(rel, body)
                    self.git("rm", "-q", "--cached", rel)

    def test_a_binary_open_passes(self):
        self.write(STEP, script("with open('a.bin', 'rb') as f:\n    data = f.read()\n"
                                "with open('b.bin', mode='wb') as f:\n    f.write(data)"))
        self.assertPasses()

    def test_helper_calls_and_other_opens_pass_in_a_step(self):
        self.write(STEP, script("paths = git_paths(root, 'ls-files', '--', '*.md')\n"
                                "names = tracked(root, 'ls-files')\n"
                                "fd = os.open('a', os.O_RDONLY)\n"
                                "with tarfile.open('a.tar') as t:\n    pass"))
        self.assertPasses()

    def test_text_reads_outside_a_step_are_not_the_helper_rule(self):
        self.write(HOOK, script("text = open('a.txt').read()"))
        self.write(BIN, script("data = json.load(open('a.json'))"))
        self.assertPasses()

    def test_each_git_flag_without_z_fails_in_a_hook_and_a_bin_script(self):
        for command, flag in (("diff", "--porcelain"), ("diff", "--name-only"),
                              ("ls-files", "ls-files"), ("diff", "--name-status"),
                              ("status", "-s"), ("status", "--short")):
            for rel in (HOOK, BIN):
                with self.subTest(flag=flag, rel=rel):
                    self.assertFailsWith(
                        rel, f"out = subprocess.run(['git', '{command}', '{flag}'])", flag, "-z")
                    self.git("rm", "-q", "--cached", rel)

    def test_a_short_flag_outside_git_status_passes(self):
        self.write(BIN, script("sha = subprocess.run(['git', 'rev-parse', '--short', 'HEAD'])\n"
                               "subprocess.run(['ln', '-s', 'a', 'b'])"))
        self.assertPasses()

    def test_a_flag_with_z_on_the_next_line_passes(self):
        self.write(BIN, script("out = subprocess.run(['git', 'diff', '--name-only',\n"
                               "                      '-z', 'HEAD'])"))
        self.assertPasses()

    def test_git_paths_supplies_the_z(self):
        self.write(HOOK, script("names = git_paths(root, 'diff', '--name-only')"))
        self.assertPasses()

    def test_a_pattern_in_a_docstring_or_comment_passes(self):
        self.write(STEP, script('def f():\n    """Reads `git ls-files --porcelain`,\n'
                                '    open(x) and json.load(f)."""\n'
                                "    return 1  # open(y).read_text()"))
        self.assertPasses()

    def test_vendored_skills_are_not_scanned(self):
        self.write("template/core/.agents/skills/x/run.py",
                   script("out = subprocess.run(['git', 'status', '--porcelain'])"))
        self.assertPasses()

    # Whole-spec review of #88, 4: story 12 exempts no folder from the -z rule.
    def test_a_test_file_without_z_fails_the_z_rule(self):
        self.assertFailsWith("template/code/scripts/tests/test_x.py",
                             "out = subprocess.run(['git', 'status', '--porcelain'])",
                             "--porcelain", "-z")

    # Whole-spec review of #88, 3: a tracked file deleted from disk is skipped,
    # as 16 and 26 skip it, not read and exited 2 on.
    def test_a_tracked_file_deleted_from_disk_is_skipped(self):
        self.write(BIN, script("print('ok')"))
        self.write(HOOK, script("print('ok')")).unlink()
        self.assertPasses()

    def test_an_allowed_line_passes_and_names_only_that_line(self):
        allowed = "out = subprocess.run(['git', 'status', '--porcelain'])"
        self.write(".claude/checks/script-idioms.json", json.dumps(
            {"allow": [{"value": "out  =  subprocess.run(['git',\n 'status', '--porcelain'])",
                        "reason": "only tests for no output"}]}))
        self.write(BIN, script(allowed))
        self.assertPasses()
        self.write(HOOK, script("out = subprocess.run(['git', 'status', '--porcelain', '.'])"))
        out = self.assertFails(f"{HOOK}:5:")
        self.assertNotIn(BIN, out.stderr)

    def test_malformed_settings_exit_2(self):
        self.write(BIN, script("print('ok')"))
        for text in ("{", '{"allow": [{"value": "x"}]}', '{"deny": []}'):
            with self.subTest(text=text):
                self.write(".claude/checks/script-idioms.json", text)
                self.assertBroken(".claude/checks/script-idioms.json")

    def test_a_script_that_is_not_utf8_exits_2(self):
        self.write(BIN, b"#!/usr/bin/env python3\nx = '\xff'\n")
        self.assertBroken(BIN)

    def test_a_script_that_does_not_tokenize_exits_2(self):
        self.write(BIN, script("x = (1,"))
        self.assertBroken(BIN)


if __name__ == "__main__":
    unittest.main()
