"""The TypeScript overlay's pnpm steps against a throwaway repo:
check.d/51-package-manager (package.json names `packageManager` when a workflow's
pnpm/action-setup has no `version`) and check.d/53-pnpm-only (no npm or npx in
workflows or package.json scripts). Each test copies the step, and the code layer's
.claude/hooks/actions_yaml.py it imports, into the repo, as a project holds them."""
import json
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


class Repo(unittest.TestCase):
    step = ""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.root)
        subprocess.run(["git", "init", "-q", self.root], check=True)
        (self.root / ".github/workflows").mkdir(parents=True)
        for rel, src in ((f"scripts/check.d/{self.step}", STEPS / self.step),
                         (".claude/hooks/actions_yaml.py",
                          source(".claude/hooks/actions_yaml.py"))):
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, self.root / rel)

    def workflow(self, name, text):
        (self.root / ".github/workflows" / name).write_text(textwrap.dedent(text))

    def package(self, **fields):
        (self.root / "package.json").write_text(json.dumps({"name": "demo", **fields}))

    def run_step(self):
        return subprocess.run(command([self.root / "scripts/check.d" / self.step]),
                              cwd=self.root, capture_output=True, text=True)

    def assertPasses(self):
        out = self.run_step()
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def assertFails(self, *words):
        out = self.run_step()
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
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

    def test_no_workflow_uses_pnpm_action_setup_passes(self):
        self.workflow("check.yml", CHECK_YML.replace("pnpm/action-setup@v4",
                                                     "actions/cache@v4"))
        self.package()
        self.assertPasses()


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

    def test_no_package_json_and_no_workflows_passes(self):
        shutil.rmtree(self.root / ".github")
        self.assertPasses()


if __name__ == "__main__":
    unittest.main()
