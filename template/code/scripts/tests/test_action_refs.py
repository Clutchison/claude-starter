"""check.d/24-action-refs against a throwaway repo: one action repository is
pinned at one ref across .github/workflows/*.yml (#78)."""
import sys
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # check_d_case, from any cwd
from check_d_case import CheckDCase  # noqa: E402


def job(*uses):
    """A workflow whose one job's steps are each `- uses: <use>`, from line 5."""
    steps = "".join(f"      - uses: {u}\n" for u in uses)
    return f"on: push\njobs:\n  build:\n    steps:\n{steps}"


class ActionRefs(CheckDCase, unittest.TestCase):
    step = "24-action-refs"

    def workflow(self, name, text):
        self.write(f".github/workflows/{name}", textwrap.dedent(text))

    def test_two_files_at_different_refs_fail_naming_check_ymls_ref(self):
        self.workflow("check.yml", job("actions/checkout@v4"))
        self.workflow("release.yml", job("actions/checkout@v3"))
        out = self.assertFails()
        self.assertIn(".github/workflows/release.yml:5: actions/checkout@v3 "
                      "(check.yml has @v4)\n", out.stderr)
        self.assertNotIn("check.yml:5", out.stderr)
        self.assertTrue(out.stderr.startswith(
            "One action is pinned at two refs across the workflows; "
            "move each line to check.yml's ref:\n"), out.stderr)

    def test_a_mix_of_both_cases_says_what_to_do_in_each(self):
        self.workflow("check.yml", job("actions/checkout@v4"))
        self.workflow("release.yml", job("actions/checkout@v3", "a/b@v1"))
        self.workflow("x.yml", job("a/b@v2"))
        out = self.assertFails()
        self.assertTrue(out.stderr.startswith(
            "One action is pinned at two refs across the workflows; move each line "
            "to check.yml's ref, or, where check.yml doesn't pin one, pick one ref "
            "and move every line to it:\n"), out.stderr)

    def test_owner_and_repo_are_compared_case_insensitively(self):
        self.workflow("check.yml", job("actions/checkout@v3"))
        self.workflow("release.yml", job("Actions/Checkout@v4"))
        self.assertFails(".github/workflows/release.yml:5: Actions/Checkout@v4 "
                         "(check.yml has @v3)")

    def test_two_sub_actions_of_one_repo_share_its_ref(self):
        self.workflow("codeql.yml", job("github/codeql-action/init@v3",
                                        "github/codeql-action/analyze@v2"))
        self.assertFails(".github/workflows/codeql.yml:5: github/codeql-action/init@v3 "
                         "(refs differ: @v2, @v3)",
                         ".github/workflows/codeql.yml:6: github/codeql-action/analyze@v2 "
                         "(refs differ: @v2, @v3)")

    def test_a_reusable_workflow_at_job_level_shares_its_repos_ref(self):
        self.workflow("check.yml", job("o/r/sub@v2"))
        self.workflow("call.yml", """\
            on: push
            jobs:
              call:
                uses: o/r/.github/workflows/x.yml@v1
            """)
        self.assertFails(".github/workflows/call.yml:4: o/r/.github/workflows/x.yml@v1 "
                         "(check.yml has @v2)")

    def test_a_uses_line_in_any_block_scalar_is_text_and_passes(self):
        for opening in ("- run: |", "- run: >-", "- run: &s |", "- run: !!str |",
                        '- "run": |', "- 'run': |", "- |"):
            with self.subTest(opening):
                self.workflow("check.yml", f"""\
                    on: push
                    jobs:
                      build:
                        steps:
                          - uses: actions/checkout@v4
                          {opening}
                              uses: actions/checkout@v3
                    """)
                self.assertPasses()

    def test_an_action_at_one_ref_passes_in_one_file_or_several(self):
        self.workflow("check.yml", job("actions/checkout@v4", "actions/checkout@v4"))
        self.workflow("release.yml", job("actions/checkout@v4", "pnpm/action-setup@v6"))
        self.assertPasses()

    def test_two_refs_within_one_file_fail(self):
        self.workflow("check.yml", job("actions/checkout@v4", "actions/checkout@v3"))
        out = self.assertFails(".github/workflows/check.yml:5: actions/checkout@v4 "
                               "(refs differ: @v3, @v4)",
                               ".github/workflows/check.yml:6: actions/checkout@v3 "
                               "(refs differ: @v3, @v4)")
        self.assertTrue(out.stderr.startswith(
            "One action is pinned at two refs across the workflows; "
            "pick one ref for each and move every line to it:\n"), out.stderr)

    def test_refs_differ_names_every_ref_when_check_yml_doesnt_pin_it(self):
        self.workflow("a.yml", job("actions/setup-node@v4"))
        self.workflow("b.yml", job("actions/setup-node@v7"))
        self.assertFails(".github/workflows/a.yml:5: actions/setup-node@v4 "
                         "(refs differ: @v4, @v7)",
                         ".github/workflows/b.yml:5: actions/setup-node@v7 "
                         "(refs differ: @v4, @v7)")

    def test_an_input_named_uses_is_not_an_action_use(self):
        self.workflow("check.yml", """\
            on: push
            jobs:
              build:
                uses: a/b/.github/workflows/x.yml@v1
                with:
                  uses: a/b@v9
                steps:
                  - uses: c/d@v1
                    with:
                      uses: c/d@v9
                  - name: e
                    uses: c/d@v1
                    with:
                      uses: c/d@v8
            """)
        self.assertPasses()

    def test_a_step_listed_level_with_steps_is_read(self):
        self.workflow("check.yml", """\
            on: push
            jobs:
              build:
                steps:
                - uses: c/d@v1
                - name: e
                  uses: c/d@v2
            """)
        self.assertFails(".github/workflows/check.yml:7: c/d@v2 (refs differ: @v1, @v2)")

    def test_an_expression_ref_is_skipped(self):
        for ref in ("${{ matrix.x }}", "${{matrix.x}}"):
            with self.subTest(ref):
                self.workflow("check.yml", job("actions/checkout@v4",
                                               f"actions/checkout@{ref}"))
                self.assertPasses()

    def test_docker_and_local_actions_are_ignored(self):
        self.workflow("check.yml", job("docker://alpine@sha256:aa", "./act@v1"))
        self.workflow("release.yml", job("docker://alpine@sha256:bb", "./act@v2"))
        self.assertPasses()

    def test_no_workflows_passes(self):
        self.write("README.md", "x\n")
        self.assertPasses()

    def test_it_reads_the_checkouts_workflows_from_a_subfolder(self):
        self.workflow("check.yml", job("actions/checkout@v4"))
        self.workflow("release.yml", job("actions/checkout@v3"))
        (self.root / "sub").mkdir()
        out = self.run_step(cwd=self.root / "sub")
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertIn(".github/workflows/release.yml:5:", out.stderr)

    def test_a_workflow_that_isnt_utf8_exits_2_naming_it(self):
        self.workflow("check.yml", job("actions/checkout@v4"))
        (self.root / ".github/workflows/bad.yml").write_bytes(b"on: push\n\xff\n")
        self.assertBroken("bad.yml", "not UTF-8")


if __name__ == "__main__":
    unittest.main()
