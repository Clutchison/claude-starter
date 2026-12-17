"""scripts/removed-tests, run as a process in a throwaway repo.

On `main` the base commit holds src/a.test.ts and src/b.test.ts; the ticket branch
XX-21, cut from it, deletes, renames and moves tests. Each case asserts the printed
lines, `<file>: <title>`, one per test title the branch removed. Expected values come
from the ticket that added the script (claude-starter #67) and its bean-gpt original;
pytest's default test files (`test_*.py`, `*_test.py`, not `z.py`) were checked with
pytest 9.2.0's `--collect-only`."""
import sys
import unittest
from pathlib import Path

# gitsandbox: .claude/hooks/tests in a project; in the starter, the code layer's
_tests = Path(__file__).resolve().parent
sys.path.insert(0, str(next(p for a in _tests.parents
                            for p in (a / ".claude/hooks/tests", a / "code/.claude/hooks/tests")
                            if p.is_dir())))
from gitsandbox import GitSandbox  # noqa: E402

A = """describe('the nap', () => {
  it('keeps this one', () => {});
  it('records the month the message was sent', () => {});
  it("renames this one", () => {});
  test('moves this one', () => {});
});
"""

B = """it('stays in b', () => {});
"""


def install(s):
    s.install("scripts/removed-tests", "scripts/lib/scanners.py", "scripts/lib/ts_scan.py",
              "scripts/lib/pytest_scan.py")


class Branch(unittest.TestCase):
    """main holds A and B; XX-21 is checked out from it. No tests of its own."""

    def setUp(self):
        s = self.s = GitSandbox()
        self.addCleanup(s.close)
        install(s)
        s.commit("base", {"src/a.test.ts": A, "src/b.test.ts": B})
        s.git("checkout", "--quiet", "-b", "XX-21")

    def run_removed(self, *args):
        return self.s.run([self.s.repo / "scripts" / "removed-tests", *(args or ["main"])])

    def removed(self, *args):
        out = self.run_removed(*args)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.splitlines()

    def on_base(self, files):
        """Commit files onto the base too: main moves to the new commit."""
        self.s.commit("on base", files)
        self.s.git("branch", "--quiet", "-f", "main")

    def deleted_titles(self, source, path="src/e.test.ts"):
        """The titles listed when a file at path holding source is on the base and
        deleted."""
        self.on_base({path: source})
        self.s.git("rm", "--quiet", path)
        self.s.commit("drop it")
        return [line.removeprefix(f"{path}: ") for line in self.removed()]


class RemovedTests(Branch):

    def test_lists_a_deleted_and_a_renamed_title_but_not_a_moved_one(self):
        self.s.commit("work", {
            "src/a.test.ts": """describe('the nap', () => {
  it('keeps this one', () => {});
  it('renames this one, better', () => {});
});
""",
            "src/b.test.ts": B + "test('moves this one', () => {});\n"})
        self.assertEqual(self.removed(), [
            "src/a.test.ts: records the month the message was sent",
            "src/a.test.ts: renames this one"])

    def test_lists_every_title_in_a_deleted_file(self):
        self.s.git("rm", "--quiet", "src/a.test.ts")
        self.s.commit("drop a")
        self.assertEqual(self.removed(), [
            "src/a.test.ts: the nap",
            "src/a.test.ts: keeps this one",
            "src/a.test.ts: records the month the message was sent",
            "src/a.test.ts: renames this one",
            "src/a.test.ts: moves this one"])

    def test_a_renamed_test_file_removes_nothing(self):
        self.s.git("mv", "src/a.test.ts", "src/nap.test.ts")
        self.s.commit("rename file")
        self.assertEqual(self.removed(), [])

    def test_nothing_removed_prints_nothing(self):
        self.s.commit("more", {"src/c.test.ts": "it('new', () => {});\n"})
        self.assertEqual(self.removed(), [])

    def test_compares_with_the_merge_base_not_the_base_tip(self):
        self.s.commit("work", {"src/b.test.ts": ""})
        self.s.git("checkout", "--quiet", "main")
        self.s.commit("main moves on", {"src/a.test.ts": "",
                                        "src/d.test.ts": "it('only on main', () => {});\n"})
        self.s.git("checkout", "--quiet", "XX-21")
        self.assertEqual(self.removed(), ["src/b.test.ts: stays in b"])

    def test_a_title_kept_in_one_file_still_counts_as_removed_from_another(self):
        self.on_base({"src/c.test.ts": "it('keeps this one', () => {});\n"})
        self.s.commit("work", {"src/c.test.ts": ""})
        self.assertEqual(self.removed(), ["src/c.test.ts: keeps this one"])

    def test_reads_each_tables_multiline_titles_and_modifiers(self):
        self.assertEqual(self.deleted_titles("""it.each([
  ['a', 1],
  ['b', (2)],
])('maps %s to %d', (name, n) => {});
describe.skip(
  'a skipped block',
  () => {},
);
test.only(`a template title`, () => {});
it.each(Object.entries(sends).filter(([, call]) => call.effect))(
  'sends %s',
  () => {},
);
obj.it('not a test', () => {});
"""), ["maps %s to %d", "a skipped block", "a template title", "sends %s"])

    def test_reads_a_tagged_template_table(self):
        self.assertEqual(self.deleted_titles("""it.each`
  a    | b
  ${1} | ${2}
`("tagged $a", () => {});
describe.each`
  a
  ${'x'}
`('block $a', () => {});
"""), ["tagged $a", "block $a"])

    def test_a_quote_in_a_comment_inside_a_table_does_not_hide_later_titles(self):
        self.assertEqual(self.deleted_titles("""it.each([
  // it's fine
  [1, 2],
  /* a note */
])("adds %i", () => {});
it("next", () => {});
"""), ["adds %i", "next"])

    def test_reads_a_title_after_a_comment(self):
        self.assertEqual(self.deleted_titles("""it(/* c */ "x", () => {});
it( // why
  'y', () => {});
"""), ["x", "y"])

    def test_a_title_in_a_comment_is_not_a_test(self):
        self.assertEqual(self.deleted_titles("""// describe("old")
/* it('older', () => {}); */
it("real", () => {}); // it("trailing")
"""), ["real"])

    # Review of #76, 10: a call inside a string is not a test.
    def test_a_title_inside_a_string_is_not_a_test(self):
        self.assertEqual(self.deleted_titles("""it("renders", () => fmt("it('nested')"));
describe('outer', () => { log(`test("tpl")`); });
"""), ["renders", "outer"])

    def test_reads_every_typescript_test_file_extension(self):
        for path in ("src/e.spec.tsx", "src/e.test.mts", "src/e.spec.cts", "src/e.test.tsx"):
            with self.subTest(path):
                self.assertEqual(self.deleted_titles("it('x', () => {});\n", path), ["x"])

    def test_a_typescript_file_of_another_name_is_not_read(self):
        self.assertEqual(self.deleted_titles("it('x', () => {});\n", "src/e.ts"), [])

    def test_reads_type_arguments_after_the_call_chain(self):
        self.assertEqual(self.deleted_titles("""it.each<number>([1])('typed', (n) => {});
describe.each<[string, Array<number>]>([['a', [1]]])('nested %s', () => {});
test<Ctx>('generic', () => {});
"""), ["typed", "nested %s", "generic"])

    def test_run_from_a_subdirectory_reads_the_whole_tree(self):
        self.s.git("rm", "--quiet", "src/b.test.ts")
        self.s.commit("drop b")
        (self.s.repo / "docs").mkdir()
        out = self.s.run([self.s.repo / "scripts" / "removed-tests", "main"],
                         cwd=self.s.repo / "docs")
        self.assertEqual((out.returncode, out.stderr), (0, ""))
        self.assertEqual(out.stdout.splitlines(), ["src/b.test.ts: stays in b"])

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs a non-UTF-8 file name")
    def test_a_non_utf8_path_elsewhere_in_the_tree_is_skipped(self):
        self.on_base({"data/caf\udce9.txt": "x\n"})  # the byte 0xE9, not UTF-8
        self.s.git("rm", "--quiet", "src/b.test.ts")
        self.s.commit("drop b")
        self.assertEqual(self.removed(), ["src/b.test.ts: stays in b"])

    def test_an_unknown_base_fails_with_gits_message(self):
        out = self.run_removed("no-such-ref")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("no-such-ref", out.stderr)

    def test_a_base_with_no_shared_history_fails_naming_it(self):
        self.s.git("checkout", "--quiet", "--orphan", "unrelated")
        self.s.commit("unrelated root", {"x.txt": "x\n"})
        self.s.git("checkout", "--quiet", "XX-21")
        out = self.run_removed("unrelated")
        self.assertEqual(out.returncode, 1)
        self.assertIn("unrelated", out.stderr)
        self.assertIn("no merge base", out.stderr)


PY = """import unittest


def test_module_function():
    pass


async def test_awaits():
    pass


class TestPlain:
    def test_in_a_test_class(self):
        pass


class Guardrails(unittest.TestCase):
    def test_in_a_testcase(self):
        pass

    async def test_async_method(self):
        pass

    def helper_test_not_a_test(self):
        pass
"""


class ARefNotCheckedOut(Branch):
    """`removed-tests <base> <ref>` from a checkout of main reads XX-21 through git."""

    def setUp(self):
        super().setUp()
        self.s.git("rm", "--quiet", "src/b.test.ts")
        self.s.commit("drop b")
        self.s.git("checkout", "--quiet", "main")

    def assert_checkout_untouched(self):
        self.assertEqual(self.s.git("status", "--porcelain", "-z"), "")
        self.assertEqual(self.s.git("rev-parse", "--abbrev-ref", "HEAD"), "main")

    def test_lists_what_the_ref_removed(self):
        self.assertEqual(self.removed("main", "XX-21"), ["src/b.test.ts: stays in b"])
        self.assert_checkout_untouched()

    def test_without_a_ref_it_reads_head(self):
        self.assertEqual(self.removed("main"), [])
        self.assert_checkout_untouched()

    def test_an_unknown_ref_fails_naming_it(self):
        out = self.run_removed("main", "no-such-ref")
        self.assertNotEqual(out.returncode, 0)
        self.assertIn("no-such-ref", out.stderr)


class RemovedPytestTests(Branch):

    def test_lists_every_pytest_title_in_a_deleted_file(self):
        self.assertEqual(self.deleted_titles(PY, "tests/test_x.py"), [
            "test_module_function", "test_awaits", "TestPlain", "test_in_a_test_class",
            "test_in_a_testcase", "test_async_method"])

    def test_lists_a_deleted_test_class(self):
        self.on_base({"tests/test_x.py": PY})
        self.s.commit("work", {"tests/test_x.py": PY.replace("class TestPlain:", "class Plain:")})
        self.assertEqual(self.removed(), ["tests/test_x.py: TestPlain"])

    def test_lists_a_deleted_method_of_a_testcase_of_any_name(self):
        self.on_base({"tests/test_x.py": PY})
        self.s.commit("work", {"tests/test_x.py": PY.replace(
            "    def test_in_a_testcase(self):\n        pass\n\n", "")})
        self.assertEqual(self.removed(), ["tests/test_x.py: test_in_a_testcase"])

    def test_a_test_moved_between_pytest_files_lists_nothing(self):
        self.on_base({"tests/test_x.py": PY, "tests/test_y.py": "import unittest\n"})
        self.s.commit("work", {
            "tests/test_x.py": PY.replace("async def test_awaits():\n    pass\n", ""),
            "tests/test_y.py": "import unittest\n\n\nasync def test_awaits():\n    pass\n"})
        self.assertEqual(self.removed(), [])

    def test_a_renamed_pytest_file_lists_nothing(self):
        self.on_base({"tests/test_x.py": PY})
        self.s.git("mv", "tests/test_x.py", "tests/guard_test.py")
        self.s.commit("rename file")
        self.assertEqual(self.removed(), [])

    def test_reads_a_suffix_test_file(self):
        self.assertEqual(self.deleted_titles("def test_one():\n    pass\n",
                                             "tests/guard_test.py"), ["test_one"])

    def test_reads_pytests_default_test_prefix_not_only_test_underscore(self):
        # pytest's default python_functions and python_classes are the prefixes
        # `test` and `Test`, so `testing_helper` is collected and `helper` isn't.
        self.assertEqual(self.deleted_titles("""def testing_helper():
    pass


def helper():
    pass


class Testable:
    pass


class Helper:
    pass
""", "tests/test_x.py"), ["testing_helper", "Testable"])

    def test_a_py_file_of_another_name_is_not_read(self):
        self.assertEqual(self.deleted_titles("def test_one():\n    pass\n", "tests/z.py"), [])


class NoTestFiles(unittest.TestCase):
    """Only the sandbox's root commit and the install commit: no test file at all."""

    def test_says_it_read_no_test_files_and_exits_0(self):
        s = GitSandbox()
        self.addCleanup(s.close)
        install(s)
        s.git("checkout", "--quiet", "-b", "XX-21")
        s.commit("work", {"notes.txt": "x\n"})
        out = s.run([s.repo / "scripts" / "removed-tests", "main"])
        self.assertEqual(out.returncode, 0, out.stderr)
        [line] = out.stdout.splitlines()
        self.assertNotIn(": ", line)  # not a `<file>: <title>` line
        self.assertIn("no test files", line)
        for shape in ("*.test.*", "*.spec.*", "test_*.py", "*_test.py"):
            self.assertIn(shape, line)


if __name__ == "__main__":
    unittest.main()
