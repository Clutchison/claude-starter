"""check.d/22-workflow-permissions against a throwaway repo: a workflow that grants any
write scope sets top-level `permissions: {}` and `persist-credentials: false` on every
actions/checkout; a workflow that only reads is left alone."""
import shutil
import sys
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # check_d_case, from any cwd
from check_d_case import CheckDCase  # noqa: E402

# The shape the rule asks for (issue #38): no top-level scope, a read-only build job
# whose checkout drops its token, and a publish job that alone may write.
GOOD = """\
    name: release
    on:
      push:
        tags: ['v*']
    permissions: {}
    jobs:
      build:
        runs-on: ubuntu-latest
        permissions:
          contents: read
        steps:
          - uses: actions/checkout@v4
            with:
              persist-credentials: false
          - run: scripts/setup
      publish:
        needs: build
        runs-on: ubuntu-latest
        permissions:
          contents: write
        steps:
          - uses: actions/download-artifact@v4
          - run: gh release create "$GITHUB_REF_NAME" dist/*
"""


class WorkflowPermissions(CheckDCase, unittest.TestCase):
    step = "22-workflow-permissions"

    def setUp(self):
        super().setUp()
        (self.root / ".github/workflows").mkdir(parents=True)

    def workflow(self, name, text):
        self.write(f".github/workflows/{name}", textwrap.dedent(text), track=False)

    def test_a_writing_workflow_in_the_documented_shape_passes(self):
        self.workflow("release.yml", GOOD)
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_no_workflows_passes(self):
        shutil.rmtree(self.root / ".github")
        self.assertEqual(self.run_step().returncode, 0)

    def test_a_read_only_workflow_needs_neither_rule(self):
        self.workflow("check.yml", """\
            name: check
            on: [pull_request]
            permissions:
              contents: read
            jobs:
              check:
                runs-on: ubuntu-latest
                steps:
                  - uses: actions/checkout@v4
                  - run: scripts/check
            """)
        self.assertEqual(self.run_step().returncode, 0)

    def test_a_writing_workflow_without_top_level_permissions_fails(self):
        self.workflow("release.yml", GOOD.replace("    permissions: {}\n", ""))
        self.assertFails("release.yml", "permissions: {}")

    def test_a_writing_workflow_with_a_top_level_scope_fails(self):
        self.workflow("release.yml", GOOD.replace(
            "    permissions: {}\n", "    permissions:\n      contents: read\n"))
        self.assertFails("release.yml", "permissions: {}")

    def test_top_level_write_all_fails(self):
        self.workflow("release.yml", GOOD.replace("permissions: {}", "permissions: write-all"))
        self.assertFails("release.yml", "permissions: {}")

    def test_a_checkout_without_persist_credentials_fails(self):
        self.workflow("release.yml", GOOD.replace(
            "            with:\n              persist-credentials: false\n", ""))
        self.assertFails("release.yml:12", "persist-credentials: false")

    def test_persist_credentials_true_fails(self):
        self.workflow("release.yml", GOOD.replace("persist-credentials: false",
                                                  "persist-credentials: true"))
        self.assertFails("release.yml:12", "persist-credentials: false")

    def test_a_checkout_whose_with_block_lacks_the_key_fails(self):
        self.workflow("release.yml", GOOD.replace("persist-credentials: false",
                                                  "fetch-depth: 0"))
        self.assertFails("release.yml:12", "persist-credentials: false")

    def test_a_with_block_written_before_uses_counts(self):
        self.workflow("release.yml", GOOD.replace(
            "          - uses: actions/checkout@v4\n            with:\n"
            "              persist-credentials: false\n",
            "          - with:\n              persist-credentials: 'false'\n"
            "            uses: actions/checkout@v4\n"))
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_the_next_steps_persist_credentials_does_not_count(self):
        # The second checkout sets it; the first does not.
        self.workflow("release.yml", GOOD.replace(
            "          - uses: actions/checkout@v4\n            with:\n"
            "              persist-credentials: false\n",
            "          - uses: actions/checkout@v4\n"
            "          - uses: actions/checkout@v4\n            with:\n"
            "              persist-credentials: false\n"))
        self.assertFails("release.yml:12")

    def test_a_job_level_flow_mapping_write_counts_as_writing(self):
        self.workflow("comment.yaml", """\
            on: [pull_request]
            jobs:
              comment:
                runs-on: ubuntu-latest
                permissions: { pull-requests: write }
                steps:
                  - uses: actions/checkout@v4
            """)
        self.assertFails("comment.yaml", "permissions: {}", "persist-credentials: false")

    def test_a_step_input_named_permissions_is_not_a_grant(self):
        # Only a job's or the workflow's own `permissions:` grants scope (#41 review).
        self.workflow("check.yml", """\
            on: [pull_request]
            jobs:
              check:
                runs-on: ubuntu-latest
                steps:
                  - uses: actions/checkout@v4
                  - uses: example/make-token@v1
                    with:
                      permissions: write
                      scopes:
                        permissions:
                          contents: write
            """)
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_a_write_named_only_in_a_comment_is_not_a_grant(self):
        self.workflow("check.yml", """\
            on: [pull_request]
            permissions:
              contents: read  # never contents: write here
            jobs:
              check:
                runs-on: ubuntu-latest
                steps:
                  - uses: actions/checkout@v4
            """)
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)

    # #97: a block scalar's text is script, not steps or grants
    def test_a_checkout_only_inside_a_run_script_is_not_a_step(self):
        self.workflow("release.yml", GOOD.replace(
            "          - run: scripts/setup\n",
            "          - run: |\n"
            "              cat > example.yml <<'YAML'\n"
            "              - uses: actions/checkout@v4\n"
            "              YAML\n"))
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_a_permissions_line_inside_a_run_script_is_not_a_grant(self):
        # Passes without #97's fix: key_path puts a script line under its `run`
        # key, so grants() never matches it. This locks that in.
        self.workflow("check.yml", """\
            on: [pull_request]
            jobs:
              check:
                runs-on: ubuntu-latest
                steps:
                  - uses: actions/checkout@v4
                  - run: |
                      cat > example.yml <<'YAML'
                      permissions: write-all
                      YAML
            """)
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_an_input_named_uses_under_with_is_not_a_checkout_step(self):
        # #102: only a step's own `uses:` is a step
        self.workflow("release.yml", """\
            on: [push]
            permissions: {}
            jobs:
              publish:
                runs-on: ubuntu-latest
                permissions:
                  contents: write
                steps:
                  - uses: example/run-action@v1
                    with:
                      uses: actions/checkout
            """)
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_a_checkout_under_an_anchored_steps_key_or_a_bare_dash_still_fails(self):
        # #102 review: own_uses must still see these as steps
        for before, after in (("steps:\n", "steps: &steps\n"),
                              ("- uses: actions/checkout@v4\n",
                               "-\n            uses: actions/checkout@v4\n")):
            with self.subTest(after=after):
                self.workflow("release.yml", GOOD.replace(
                    "            with:\n              persist-credentials: false\n", ""
                ).replace(before, after, 1))
                self.assertFails("release.yml", "persist-credentials: false")

    # #89: actions_yaml.read exits 2 naming the file, never a traceback
    def test_a_workflow_that_is_not_utf_8_exits_2_naming_it(self):
        (self.root / ".github/workflows/latin.yml").write_bytes(b"name: caf\xe9\n")
        self.assertBroken("latin.yml", "not UTF-8")


if __name__ == "__main__":
    unittest.main()
