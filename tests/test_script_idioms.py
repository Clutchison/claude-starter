"""scripts/check.d/85-script-idioms, run in a throwaway git repo: a managed step
that reads text itself fails the helper rule, a git call that passes
--porcelain, --name-only or ls-files without -z fails the -z rule anywhere
under template/ or bin/, a step's .splitlines(), a test module's git init, a
workflow.config( outside the hooks and a git call that prints a patch fail
(#126), a gh call with no timeout fails (#138), a step's .split("\\n") fails
(#140), and an allowed line passes."""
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
TEST = "template/code/scripts/tests/test_fixture.py"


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

    def allow(self, value):
        self.write(".claude/checks/script-idioms.json", json.dumps(
            {"allow": [{"value": value, "reason": "a fixture's reason"}]}))

    # The numbering rule (#126): a check step numbers lines through numbered_lines.
    def test_splitlines_in_a_managed_step_fails_naming_numbered_lines(self):
        for rel in (STEP, OVERLAY_STEP):
            with self.subTest(rel=rel):
                self.assertFailsWith(rel, "lines = text.splitlines()",
                                     ".splitlines()", "check_step.numbered_lines")
                self.git("rm", "-q", "--cached", rel)

    def test_an_allowed_splitlines_passes(self):
        self.allow("lines = text.splitlines()")
        self.write(STEP, script("lines = text.splitlines()"))
        self.assertPasses()

    def test_splitlines_outside_a_step_passes(self):
        for rel in ("template/code/scripts/lib/fixture.py", BIN, HOOK):
            self.write(rel, script("lines = text.splitlines()"))
        self.assertPasses()

    # The numbering rule's split on "\n" (#140): numbered by hand like .splitlines(.
    def test_split_on_newline_in_a_managed_step_fails_naming_numbered_lines(self):
        for rel in (STEP, OVERLAY_STEP):
            for body in ('lines = text.split("\\n")', "lines = text.split('\\n')",
                         'head = text.split("\\n", 1)[0]', 'lines = re.split("\\n", text)'):
                with self.subTest(rel=rel, body=body):
                    self.assertFailsWith(rel, body, '.split("\\n")', "check_step.numbered_lines")
                    self.git("rm", "-q", "--cached", rel)

    def test_an_allowed_split_on_newline_passes(self):
        self.allow('lines = text.split("\\n")')
        self.write(STEP, script('lines = text.split("\\n")'))
        self.assertPasses()

    # Review of #140, 3: every spelling of a newline split the rule reads.
    def test_each_newline_split_spelling_fails(self):
        for body in (r'lines = re.split(r"\n", text)', r"lines = re.split(R'\n', text)",
                     r'lines = re.split(pattern=r"\n", string=text)',
                     r'lines = text.split(sep="\n")', r'lines = text.rsplit(sep = "\n")',
                     r'tail = text.rsplit("\n", 1)', r'lines = text.split( "\n")',
                     r'lines = text.split ("\n")'):
            with self.subTest(body=body):
                self.assertFailsWith(STEP, body, '.split("\\n")', "check_step.numbered_lines")
                self.git("rm", "-q", "--cached", STEP)

    # 85's docstring: the splits the numbering rule doesn't read, each pinned.
    def test_split_on_newline_outside_a_step_or_in_unread_forms_passes(self):
        for rel in ("template/code/scripts/lib/fixture.py", BIN, HOOK):
            self.write(rel, script('lines = text.split("\\n")'))
        self.write(STEP, script(r"""sep = "\n"
a = text.split(sep)
b = text.split(os.linesep)
c = str.split(text, "\n")
d = str.rsplit(text, "\n")
e = data.split(b"\n")
f = text.split("\x0a")
g = text.split("\012")
h = text.split("\u000a")
i = text.split("\N{LINE FEED}")
j = text.split("\r\n")
k = text.split('''\n''')
m = text.split(u"\n")
n = text.split(f"\n")
o = re.split("\\n", text)
q = re.split(rb"\n", data)
r = re.compile(r"\n").split(text)
s = text.partition("\n")
t = text.rpartition("\n")
u = text.split(r"\n")
w = re.split("[\n]", text)
x = re.split(string=text, pattern="\n")
y = text.split(maxsplit=1, sep="\n")
z = re.split(r"\n+", text)
zz = text.split("\n\n")
v = text.split()"""))
        self.assertPasses()

    # The sandbox rule (#126): a test module builds its repo through the shared bases.
    def test_a_test_module_running_git_init_fails_naming_the_shared_bases(self):
        for body in ("subprocess.run(['git', 'init', '-q', root])",
                     'self.s.git("init", "--quiet", cwd=fresh)'):
            with self.subTest(body=body):
                self.assertFailsWith(TEST, body, "git init", "CheckDCase", "GitSandbox")
                self.git("rm", "-q", "--cached", TEST)

    def test_an_allowed_git_init_passes(self):
        self.allow("subprocess.run(['git', 'init', '-q', root])")
        self.write(TEST, script("subprocess.run(['git', 'init', '-q', root])"))
        self.assertPasses()

    def test_git_init_outside_a_test_module_passes(self):
        for rel in ("template/code/scripts/tests/check_d_case.py",
                    "template/code/.claude/hooks/tests/gitsandbox.py", BIN):
            self.write(rel, script("subprocess.run(['git', 'init', '-q', root])"))
        self.write(TEST, script("name = 'initial'"))
        self.assertPasses()

    # The config rule (#126): outside the hooks, a missing starter.json raises.
    def test_workflow_config_outside_the_hooks_fails_naming_read_config(self):
        for rel in (BIN, STEP, "template/full/scripts/squash-fixture"):
            with self.subTest(rel=rel):
                self.assertFailsWith(rel, "settings = workflow.config(root)",
                                     "workflow.config(", "workflow.read_config")
                self.git("rm", "-q", "--cached", rel)

    def test_an_allowed_workflow_config_passes(self):
        self.allow("settings = workflow.config(root)")
        self.write(BIN, script("settings = workflow.config(root)"))
        self.assertPasses()

    def test_workflow_config_in_a_hook_passes(self):
        self.write(HOOK, script("settings = workflow.config(root)"))
        self.write("template/code/.claude/hooks/tests/test_fixture.py",
                   script("settings = workflow.config(root)"))
        self.write(BIN, script("settings = workflow.read_config(root)"))
        self.assertPasses()

    # The patch rule (#126): patch text is read through check_step.added_lines.
    def test_a_git_call_that_prints_a_patch_fails_naming_added_lines(self):
        for body in ("out = subprocess.run(['git', 'diff', 'main'])",
                     "out = git(root, 'diff', '--cached')",
                     "out = subprocess.run(['git', 'log', '-p', 'main..'])",
                     "out = self.s.git('log', '--patch')",
                     "out = git(root, 'diff', '-U0', 'main')",
                     "out = git(root, 'log', '--unified=3')",
                     "out = subprocess.run(['git', 'show', 'HEAD'])",
                     "out = self.s.git('show', sha, '--format=%H')"):
            for rel in (BIN, STEP, TEST):
                with self.subTest(body=body, rel=rel):
                    self.assertFailsWith(rel, body, "patch", "check_step.added_lines")
                    self.git("rm", "-q", "--cached", rel)

    def test_an_allowed_patch_read_passes(self):
        self.allow("out = git(root, 'diff', '-U0', 'main')")
        self.write(BIN, script("out = git(root, 'diff', '-U0', 'main')"))
        self.assertPasses()

    def test_git_calls_that_print_no_patch_pass(self):
        self.write(BIN, script(
            "a = subprocess.run(['git', 'diff', '--name-only', '-z', 'main'])\n"
            "b = git(root, 'diff', '--name-status', '-z')\n"
            "c = subprocess.run(['git', 'diff', '--quiet', '--exit-code'])\n"
            "d = git(root, 'diff', '--stat')\n"
            "e = git(root, 'log', '--format=%H %s', 'main..')\n"
            "f = self.s.git('show', 'HEAD:a.txt')\n"
            "g = self.s.git('show', f'{rev}:{path}')\n"
            "h = git(root, 'show', '--no-patch', '--format=%B', sha)\n"
            "i = git(root, 'show', '-s', sha)\n"
            "j = subprocess.run(['mkdir', '-p', 'diff'])"))
        self.assertPasses()

    # Review of #126, 5: every spelling of a splitlines call.
    def test_splitlines_with_arguments_or_through_str_fails(self):
        for body in ("lines = text.splitlines(keepends=True)",
                     "lines = str.splitlines(text)"):
            with self.subTest(body=body):
                self.assertFailsWith(STEP, body, ".splitlines()")
                self.git("rm", "-q", "--cached", STEP)

    # Review of #126, 7: only a git init is the sandbox rule's.
    def test_an_init_that_is_not_git_s_passes_in_a_test_module(self):
        self.write(TEST, script("subprocess.run([STARTER, 'init', root])\n"
                                "name = 'init'"))
        self.assertPasses()

    def test_a_git_init_after_global_options_fails(self):
        self.assertFailsWith(TEST, "subprocess.run(['git', '-C', 'x', 'init', '-q'])",
                             "git init")

    # Review of #126, 4: config imported by name from workflow.
    def test_config_imported_from_workflow_fails_outside_the_hooks(self):
        self.assertFailsWith(BIN, "from workflow import config", "workflow.config(")
        self.git("rm", "-q", "--cached", BIN)
        self.write(BIN, script("from workflow import main_checkout, config\n"
                               "settings = config(root)"))
        out = self.assertFails(f"{BIN}:5:", f"{BIN}:6:", "workflow.read_config")
        self.git("rm", "-q", "--cached", BIN)
        self.write(BIN, script("from workflow import read_config\nsettings = read_config(root)"))
        self.write(HOOK, script("from workflow import config\nsettings = config(root)"))
        self.assertPasses()

    # Review of #126, 1-3: the patch rule reads the git argv's strings only.
    def test_a_colon_that_is_not_the_shown_object_still_fails(self):
        for body in ("out = subprocess.run(['git', 'show', '--pretty=format:%H', rev])",
                     "subprocess.run(['git', 'show', rev]); print('note: x')"):
            with self.subTest(body=body):
                self.assertFailsWith(BIN, body, "check_step.added_lines")
                self.git("rm", "-q", "--cached", BIN)

    def test_exit_code_or_a_flag_outside_the_argv_does_not_suppress_the_patch(self):
        for body in ("rc = subprocess.run(['git', 'diff', '--exit-code'])",
                     "out = subprocess.run(['git', 'diff'], env={'X': '-s'})"):
            with self.subTest(body=body):
                self.assertFailsWith(BIN, body, "check_step.added_lines")
                self.git("rm", "-q", "--cached", BIN)

    def test_stash_show_passes_and_its_p_fails(self):
        self.write(BIN, script("out = git(root, 'stash', 'show')"))
        self.assertPasses()
        self.assertFailsWith(BIN, "out = git(root, 'stash', 'show', '-p')",
                             "check_step.added_lines")

    def test_a_global_option_s_variable_value_is_not_the_subcommand(self):
        self.assertFailsWith(BIN, "out = subprocess.run(['git', '-C', str(root), 'diff'])",
                             "check_step.added_lines")
        self.git("rm", "-q", "--cached", BIN)
        self.assertFailsWith(TEST, "subprocess.run(['git', '-C', path, 'init'])", "git init")

    # Review of #126, 8: the forms the four rules don't read (85's docstring).
    def test_forms_the_rules_do_not_read_pass(self):
        self.write(BIN, script(
            "a = _git(root, 'diff')\n"
            "b = run_git('show', 'HEAD')\n"
            "g = git_out(main, 'diff')\n"
            "c = subprocess.run('git diff HEAD', shell=True)\n"
            "cmd = ['diff', 'HEAD']\n"
            "d = git(root, *cmd)\n"
            "e = git(root, 'format-patch', '-1', '--stdout')\n"
            "import workflow as wf\n"
            "f = wf.config(root)"))
        self.write(TEST, script("subprocess.run('git init -q'.split())\n"
                                "subprocess.run([*inner, 'init', '-q'])"))
        self.assertPasses()

    # Re-review of #126, 1: every global option that takes a separate value.
    def test_a_global_option_s_value_is_not_the_subcommand(self):
        for option in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            with self.subTest(option=option):
                self.assertFailsWith(BIN, f"out = subprocess.run(['git', '{option}', 'v', 'diff'])",
                                     "check_step.added_lines")
                self.git("rm", "-q", "--cached", BIN)

    # Re-review of #126, 2: the patch spellings, and -p only where it means patch.
    def test_each_patch_spelling_fails(self):
        for command in ("log", "diff-tree", "diff-index", "diff-files"):
            for spelling in ("-p", "-u", "--patch", "-U0", "--unified=3", "--cc",
                             "--patch-with-stat", "--patch-with-raw"):
                with self.subTest(command=command, spelling=spelling):
                    self.assertFailsWith(
                        BIN, f"out = subprocess.run(['git', '{command}', '{spelling}'])",
                        "check_step.added_lines")
                    self.git("rm", "-q", "--cached", BIN)

    def test_p_and_u_outside_a_patch_command_pass(self):
        self.write(BIN, script("a = git(root, 'fetch', '-p')\n"
                               "b = git(root, 'grep', '-p', 'def')\n"
                               "c = subprocess.run(['git', 'add', '-p'])\n"
                               "d = git(root, 'stash', '-u')\n"
                               "e = git(root, 'stash', 'push', '-u')\n"
                               "f = git(root, 'diff-tree', '-r', '--no-commit-id', sha)"))
        self.assertPasses()

    def test_raw_and_check_diffs_print_no_patch(self):
        self.write(BIN, script("a = git(root, 'diff', '--raw')\n"
                               "b = git(root, 'diff', '--check')\n"
                               "c = git(root, 'show', '--raw', sha)"))
        self.assertPasses()

    # Re-review of #126, 3: more forms the rules don't read (85's docstring).
    def test_a_literal_path_as_a_wrappers_first_argument_passes(self):
        self.write(BIN, script("out = git('.', 'diff')"))
        self.assertPasses()

    def test_a_concatenated_argv_passes(self):
        self.write(BIN, script("out = subprocess.run(['git'] + ['diff'])"))
        self.assertPasses()

    def test_a_relative_import_of_config_passes(self):
        self.write(BIN, script("from .workflow import config\nsettings = config(root)"))
        self.assertPasses()

    def test_splitlines_passed_uncalled_passes(self):
        self.write(STEP, script("lines = list(map(str.splitlines, texts))"))
        self.assertPasses()

    # The timeout rule (#138): a gh call with no timeout can hang the script.
    def test_each_gh_call_without_a_timeout_fails_naming_the_rule(self):
        for body in ("issue = workflow.gh_json(main, 'issue', 'view', '7')",
                     "out = gh_out(here, 'issue', 'comment', '7', '--body', 'x')",
                     "runs = workflow.runs_on_tip(main, branch, tip, ci)",
                     "code, out, err = run(['gh', 'pr', 'view'], here)",
                     "out = subprocess.run(['gh', *args], cwd=ROOT, capture_output=True)",
                     "proc = subprocess.Popen(\n    ['gh', 'api', path],\n    cwd=here)",
                     "out = subprocess.run(['gh', 'label', 'create', '--timeout'])",
                     # review of #138, 5: a None timeout, more runners, gh by its path
                     "out = gh_out(here, 'pr', 'view', timeout=None)",
                     "code, out, err = run(['gh', 'pr', 'view'], here, timeout = None)",
                     "out = subprocess.check_output(['gh', 'pr', 'view'])",
                     "code = subprocess.call(['gh', 'pr', 'view'])",
                     "subprocess.check_call(['gh', 'pr', 'view'])",
                     "out = subprocess.run(['/usr/bin/gh', 'pr', 'view'])"):
            for rel in (HOOK, BIN, STEP):
                with self.subTest(body=body, rel=rel):
                    self.assertFailsWith(rel, body, "gh call with no timeout")
                    self.git("rm", "-q", "--cached", rel)

    # Re-review of #138, 2 and 3: a def's own parameters are skipped, never its body,
    # and the failure names every bound the rule accepts.
    def test_a_gh_call_in_a_one_line_def_body_fails_naming_each_bound(self):
        for body in ("def view(here): return gh_out(here, 'pr', 'view')",
                     "def view(here, timeout=None): return gh_out(here, 'pr', 'view')",
                     "async def view(here) -> dict: return gh_json(here, 'pr', 'view')"):
            with self.subTest(body=body):
                self.assertFailsWith(BIN, body, "gh call with no timeout", "GH_READ",
                                     "GH_WRITE", "GH_MERGE", "Deadline")
                self.git("rm", "-q", "--cached", BIN)

    def test_a_gh_call_with_a_timeout_passes(self):
        self.write(BIN, script(
            "a = workflow.gh_json(main, 'issue', 'view', '7', timeout=60)\n"
            "b = gh_out(here, 'issue', 'comment',\n"
            "           timeout=workflow.gh_timeout(workflow.GH_WRITE))\n"
            "c = runs_on_tip(main, branch, tip, ci, timeout=30)\n"
            "d = run(['gh', 'pr', 'view'], here, timeout=300)\n"
            "e = subprocess.run(['gh', *args], cwd=ROOT, timeout=seconds)"))
        self.assertPasses()

    def test_other_commands_and_names_in_strings_pass(self):
        self.write(BIN, script("a = subprocess.run(['git', 'status'])\n"
                               "b = run(['ghq', 'list'])\n"
                               "c = print('call gh_out(here) with a timeout')\n"
                               "def gh_out(cwd, *args, timeout=None):\n    pass"))
        self.assertPasses()

    def test_an_allowed_gh_call_passes(self):
        self.allow("proc = subprocess.Popen(['gh', *argv], cwd=directory)")
        self.write(HOOK, script("proc = subprocess.Popen(['gh', *argv], cwd=directory)"))
        self.assertPasses()

    # 85's docstring: forms the timeout rule doesn't read, each pinned. An unread call
    # passes, and so does text that merely holds "timeout"; a positional number fails.
    def test_forms_the_timeout_rule_does_not_read(self):
        self.write(BIN, script("call = ['gh', 'issue', 'close', '7']\n"
                               "a = run(call, main, check=False)\n"
                               "b = subprocess.run([*base, 'pr', 'view'])\n"
                               "c = subprocess.run(args=['gh', 'pr', 'view'])\n"
                               "d = subprocess.run('gh pr view', shell=True)\n"
                               "e = os.system('gh pr view')\n"
                               "f = gh(here, 'pr', 'merge', '5')\n"
                               "g = run(['gh', 'pr', 'view'], here, merge_timeout)\n"
                               "h = gh_out(here, 'pr', 'view', no_timeout_here)\n"
                               "limit = None\n"
                               "i = gh_out(here, 'pr', 'view', timeout=limit)\n"
                               "def v(h, x=gh_out(h, 'x')): pass"))
        self.assertPasses()
        self.assertFailsWith(BIN, "b = run(['gh', *args], here, 300)",
                             "gh call with no timeout")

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
