"""check.d/22-workflow-permissions against a throwaway repo: a workflow that grants any
write scope sets top-level `permissions: {}` and `persist-credentials: false` on every
actions/checkout; a workflow that only reads is left alone."""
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
from gitsandbox import command, remove_tree  # noqa: E402  (start/remove on any OS)

STEP = Path(__file__).resolve().parents[1] / "check.d" / "22-workflow-permissions"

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


class WorkflowPermissions(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)
        subprocess.run(["git", "init", "-q", self.root], check=True)
        (self.root / ".github/workflows").mkdir(parents=True)

    def workflow(self, name, text):
        (self.root / ".github/workflows" / name).write_text(textwrap.dedent(text))

    def check(self):
        return subprocess.run(command([STEP]), cwd=self.root, capture_output=True, text=True)

    def assertFails(self, *words):
        out = self.check()
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        for w in words:
            self.assertIn(w, out.stderr)

    def test_a_writing_workflow_in_the_documented_shape_passes(self):
        self.workflow("release.yml", GOOD)
        out = self.check()
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_no_workflows_passes(self):
        shutil.rmtree(self.root / ".github")
        self.assertEqual(self.check().returncode, 0)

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
        self.assertEqual(self.check().returncode, 0)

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
        out = self.check()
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
        out = self.check()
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
        out = self.check()
        self.assertEqual(out.returncode, 0, out.stderr)


if __name__ == "__main__":
    unittest.main()
