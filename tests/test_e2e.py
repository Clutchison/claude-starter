"""Build real projects from the real template and run their own scripts/check.

Overlays are left out here because their setup installs packages from the network;
run an overlay build by hand when an overlay changes (see CLAUDE.md, Working here).
"""
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from starter_build import (STARTER, new_project, project_env,  # noqa: E402  (the shared build)
                           run_starter_ok)
sys.path.insert(0, str(STARTER.parent.parent / "template/code/.claude/hooks"))
import actions_yaml  # noqa: E402  (the hooks' reader of workflow YAML)
BEGIN = "<!-- starter:begin -->"  # the CLAUDE.md managed block's opening marker


def split_claude(proj: Path) -> tuple[str, str]:
    """A project's CLAUDE.md as (project section, managed block and what follows)."""
    project, managed = (proj / "CLAUDE.md").read_text().split(BEGIN, 1)
    return project, managed


# The doc-reading steps' shared fixture (#91): the avoided word, and the ADR that
# holds a backticked path, for the planted failures below.
AVOIDED = "doohickey"
ADR = "docs/adr/0001-one-green-check.md"


def seed_doc_fixture(proj: Path) -> None:
    """Seed the docs the code layer's doc-reading steps (25-glossary-avoid,
    26-doc-pointers) read, so every one runs on one fixture in a real build and
    two steps that disagree on one file fail the build's check (#91)."""
    docs = {
        "GLOSSARY.md": "# Demo\n\n**Green check**:\nThe one command that says a change is done.\n"
                       f"_Avoid_: `{AVOIDED}`\n",
        ADR: "# One command defines green\n\n`scripts/check` runs every step; CI and the "
             "pre-commit hook run it too.\n",
        "docs/style.md": "# Style\n\nA script under `scripts/` is Python 3.10 stdlib "
                         "or POSIX sh.\n",
        # The link to a managed doc: its spans name what only some projects have,
        # so 26-doc-pointers leaves it to upstream (#98)
        "CODING_STANDARDS.md": "# Coding standards\n\nStyle is in [Style](docs/style.md); green is "
                               "**The loop** in [git-workflow](docs/agents/git-workflow.md).\n\n"
                               "- Run `scripts/check` before every push; `25-glossary-avoid` "
                               "is one of its steps.\n",
    }
    for name, text in docs.items():
        (proj / name).parent.mkdir(parents=True, exist_ok=True)
        (proj / name).write_text(text)


def step_defaults(step: Path) -> dict:
    """A check step's built-in settings: its module-level DEFAULTS literal."""
    for node in ast.parse(step.read_text()).body:
        if isinstance(node, ast.Assign) and [getattr(t, "id", None)
                                             for t in node.targets] == ["DEFAULTS"]:
            return ast.literal_eval(node.value)
    raise AssertionError(f"{step} has no DEFAULTS")


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def new(self, *args):
        return new_project(self.tmp / "proj", *args)

    def test_full_process_project_passes_its_own_check(self):
        proj = self.new("--process", "full", "--tracker", "github")
        (self.tmp / "home").mkdir()
        env = project_env(self.tmp / "home")  # #182: 27-read-cap reads ~/.claude
        # Whole-spec review of #88, 1: /new-project step 3 runs the fresh build's
        # check before anything is tracked
        r = subprocess.run(["scripts/check"], cwd=proj, capture_output=True, text=True,
                           env=env, timeout=540)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        seed_doc_fixture(proj)
        # #75: `new` tracks nothing; staged, the heading rule of 26-doc-pointers
        # reads the project's own Markdown
        subprocess.run(["git", "add", "-A"], cwd=proj, env=env, check=True)
        r = subprocess.run(["scripts/check"], cwd=proj, capture_output=True, text=True,
                           env=env, timeout=540)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-2000:])
        for f in ("scripts/squash-ticket", "scripts/merge-pr", "docs/agents/spec-workflow.md",
                  ".claude/hooks/git_guardrails.py", ".github/workflows/check.yml",
                  "scripts/check.d/22-workflow-permissions", "scripts/removed-tests"):
            self.assertTrue((proj / f).exists(), f)
        settings = json.loads((proj / ".claude/settings.json").read_text())
        self.assertIn("SessionStart", settings["hooks"])
        # #74: the guardrail runs on Write and Edit too (a matcher is a regex)
        guarded = [e["matcher"] for e in settings["hooks"]["PreToolUse"]
                   if any(h["command"].endswith("/git_guardrails.py") for h in e["hooks"])]
        for tool in ("Bash", "Write", "Edit"):
            self.assertTrue(any(re.fullmatch(m, tool) for m in guarded), (tool, guarded))
        # #3: the project's own regenerable list is seeded (owned, so not managed)
        self.assertTrue((proj / ".claude/regenerable").is_file())
        manifest = json.loads((proj / ".claude/starter.json").read_text())
        self.assertNotIn(".claude/regenerable", manifest["managed"])
        # #73: 26-doc-pointers' settings file is seeded (owned, so not managed);
        # #118: empty, so every default, "prefixes" (#107) among them, stays the step's
        settings = json.loads((proj / ".claude/checks/doc-pointers.json").read_text())
        self.assertEqual(settings, {})
        self.assertNotIn(".claude/checks/doc-pointers.json", manifest["managed"])
        self.assertIn("==> 26-doc-pointers", r.stdout)
        self.assertIn("==> 24-action-refs", r.stdout)  # #78
        # #182: the read cap runs, and a fresh full-process build is under it
        self.assertIn("==> 27-read-cap", r.stdout)
        self.assertIn("Starter-owned total", r.stdout)
        self.assertNotIn("~/.claude/CLAUDE.md", r.stdout)  # HOME is the empty temp folder
        # #84: 16-python-style runs, with its owned settings seeded (#118: empty)
        self.assertIn("==> 16-python-style", r.stdout)
        settings = json.loads((proj / ".claude/checks/python-style.json").read_text())
        self.assertEqual(settings, {})
        self.assertNotIn(".claude/checks/python-style.json", manifest["managed"])
        # #91: the seeded docs reach both doc-reading steps; each planted failure,
        # in a copy of this one build, names the planted file
        self.assertIn("==> 25-glossary-avoid", r.stdout)
        # #106: 25-glossary-avoid's settings are seeded (#118: empty, so the full mode)
        settings = json.loads((proj / ".claude/checks/glossary-avoid.json").read_text())
        self.assertEqual(settings, {})
        self.assertNotIn(".claude/checks/glossary-avoid.json", manifest["managed"])
        with self.subTest("a dead path in the ADR fails 26-doc-pointers"):
            copy = self.copy_of(proj)
            with open(copy / ADR, "a") as f:
                f.write("\nThe old runner was `scripts/gone`.\n")
            self.assert_step_fails_naming(copy, env, "26-doc-pointers", ADR)
        with self.subTest("the avoided word in tracked code fails 25-glossary-avoid"):
            copy = self.copy_of(proj)
            (copy / "scripts/planted.py").write_text(f"{AVOIDED} = 1\n")
            subprocess.run(["git", "add", "scripts/planted.py"], cwd=copy, env=env, check=True)
            self.assert_step_fails_naming(copy, env, "25-glossary-avoid", "scripts/planted.py")
        with self.subTest("a dead step name in the standards fails 26-doc-pointers"):
            copy = self.copy_of(proj)
            with open(copy / "CODING_STANDARDS.md", "a") as f:
                f.write("\nThe browser tests are `99-gone`.\n")
            self.assert_step_fails_naming(copy, env, "26-doc-pointers", "CODING_STANDARDS.md")
        # #117: a test module that imports the shared base runs from the project's top
        # as scripts.tests.<module>, not only from its own folder or by discovery
        importers = sorted(p.stem for p in (proj / "scripts/tests").glob("test_*.py")
                           if re.search(r"^\s*(from|import) check_d_case\b", p.read_text(), re.M))
        self.assertIn("test_check_step", importers)
        quiet = {**env, "PYTHONDONTWRITEBYTECODE": "1"}
        for module in importers:
            with self.subTest(f"scripts.tests.{module} from the top"):
                r = subprocess.run([sys.executable, "-m", "unittest", f"scripts.tests.{module}"],
                                   cwd=proj, capture_output=True, text=True, env=quiet,
                                   timeout=300)
                self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-3000:])

    def copy_of(self, proj: Path) -> Path:
        """A copy of a built project, its git repo included, to plant a failure in."""
        copy = Path(tempfile.mkdtemp(dir=self.tmp)) / proj.name
        shutil.copytree(proj, copy, symlinks=True)
        return copy

    def assert_step_fails_naming(self, proj: Path, env: dict, step: str, planted: str):
        r = subprocess.run([f"scripts/check.d/{step}"], cwd=proj, capture_output=True,
                           text=True, env=env, timeout=120)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn(planted, r.stdout + r.stderr)

    def test_typescript_overlay_installs_its_pnpm_steps_and_pins_pnpm(self):
        # Built only: setup would install packages (see the module docstring).
        proj = self.new("--overlay", "typescript")
        for step in ("51-package-manager", "53-pnpm-only"):
            self.assertTrue(os.access(proj / "scripts/check.d" / step, os.X_OK), step)
        pkg = json.loads((proj / "package.json").read_text())
        self.assertRegex(pkg.get("packageManager", ""), r"^pnpm@\d+\.\d+\.\d+$")
        # #65: the test-copies step, jscpd, and its owned settings (#118: empty)
        self.assertTrue(os.access(proj / "scripts/check.d/59-test-copies", os.X_OK))
        self.assertIn("jscpd", pkg["devDependencies"])
        settings = json.loads((proj / ".claude/checks/test-copies.json").read_text())
        self.assertEqual(settings, {})
        manifest = json.loads((proj / ".claude/starter.json").read_text())
        self.assertNotIn(".claude/checks/test-copies.json", manifest["managed"])
        self.assertIn("scripts/check.d/59-test-copies", manifest["managed"])
        allow = json.loads((proj / ".claude/settings.json").read_text())["permissions"]["allow"]
        self.assertIn("Bash(pnpm exec jscpd:*)", allow)

    def test_no_seeded_settings_key_freezes_its_steps_default(self):
        # #118: a seed sets only keys that differ from the step's DEFAULTS, so a
        # changed default reaches every project whose file doesn't set that key.
        # One build per layer and overlay that can carry a seed; built only.
        builds = {"core": [], "code": ["--code"], "full": ["--process", "full"],
                  "python": ["--overlay", "python"], "typescript": ["--overlay", "typescript"]}
        code_seeds = {"doc-pointers.json", "glossary-avoid.json", "python-style.json"}
        found, frozen = {}, []
        for build, args in builds.items():
            proj = self.tmp / build
            new_project(proj, *args)
            found[build] = set()
            for seed in (proj / ".claude/checks").glob("*.json"):
                found[build].add(seed.name)
                step, = (proj / "scripts/check.d").glob(f"[0-9][0-9]-{seed.stem}")
                defaults = step_defaults(step)
                for key, value in json.loads(seed.read_text()).items():
                    if key in defaults and value == defaults[key]:
                        frozen.append((build, seed.name, key))
        self.assertEqual(found, {"core": set(), "code": code_seeds, "full": code_seeds,
                                 "python": code_seeds,
                                 "typescript": code_seeds | {"test-copies.json"}})
        self.assertEqual(sorted(frozen), [])

    def test_a_code_project_registers_the_data_guardrail_on_bash_write_and_edit(self):
        # #189: beside git_guardrails.py (a matcher is a regex)
        proj = self.new("--code")
        settings = json.loads((proj / ".claude/settings.json").read_text())
        guarded = [e["matcher"] for e in settings["hooks"]["PreToolUse"]
                   if any(h["command"].endswith("/data_guardrails.py") for h in e["hooks"])]
        for tool in ("Bash", "Write", "Edit"):
            self.assertTrue(any(re.fullmatch(m, tool) for m in guarded), (tool, guarded))
        self.assertTrue((proj / ".claude/hooks/data_guardrails.py").exists())

    def test_a_code_project_registers_the_style_hook_after_write_and_edit(self):
        # #201: a PostToolUse hook, so it reports a style slip after the edit
        proj = self.new("--code")
        settings = json.loads((proj / ".claude/settings.json").read_text())
        styled = [e["matcher"] for e in settings["hooks"]["PostToolUse"]
                  if any(h["command"].endswith("/python_style.py") for h in e["hooks"])]
        for tool in ("Write", "Edit"):
            self.assertTrue(any(re.fullmatch(m, tool) for m in styled), (tool, styled))
        self.assertTrue((proj / ".claude/hooks/python_style.py").exists())

    def test_core_only_project_is_docs_and_skills(self):
        proj = self.new()
        self.assertFalse((proj / "scripts/check").exists())
        self.assertIn(".scratch", (proj / "docs/agents/issue-tracker.md").read_text())
        r = subprocess.run(["scripts/update-skills", "--check"], cwd=proj,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    # #57: a code project's CLAUDE.md records how to start its app and one smoke test.
    RUN = "## Run\n"
    START, SMOKE = "- **Start**: ", "- **Smoke test**: "
    RULE = "when the project section has no `## Run`"

    def test_a_code_project_gets_a_run_section_above_the_managed_block(self):
        project, managed = split_claude(self.new("--code"))
        run = project[project.index(self.RUN):]
        self.assertIn(self.START, run)
        self.assertIn(self.SMOKE, run)
        self.assertIn(self.RULE, managed)

    def test_a_core_only_project_has_no_run_section_and_no_rule(self):
        claude = (self.new() / "CLAUDE.md").read_text()
        self.assertNotIn(self.RUN, claude)
        self.assertNotIn(self.RULE, claude)

    def test_update_leaves_an_edited_run_section_byte_for_byte(self):
        proj = self.new("--code")
        claude = proj / "CLAUDE.md"
        project, managed = split_claude(proj)
        start = project.index(self.RUN)
        edited = (project[:start] + "## Run\n\n- **Start**: `make serve`\n"
                  "- **Smoke test**: open /, see the home page\n\n")
        claude.write_text(edited + BEGIN + managed)
        run_starter_ok("update", "--root", str(proj))
        after, _ = split_claude(proj)
        self.assertEqual(after, edited)

    def test_upgrade_adding_the_code_layer_installs_the_rule_not_the_section(self):
        proj = self.new()
        before, _ = split_claude(proj)
        run_starter_ok("upgrade", "--root", str(proj), "--process", "full", "--tracker", "github")
        project, managed = split_claude(proj)
        self.assertEqual(project, before)
        self.assertNotIn(self.RUN, project)
        self.assertIn(self.RULE, managed)


def job(workflow: str, name: str) -> str:
    """The text of job `name` in a workflow: its `  name:` line up to the next job."""
    lines = workflow.splitlines()
    start = lines.index(f"  {name}:")
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].startswith("  ") and not lines[i].startswith("   ")
                and lines[i].strip()), len(lines))
    return "\n".join(lines[start:end])


def run_block(job_text: str) -> str:
    """The script of the job's one `run: |` step, dedented."""
    lines = job_text.splitlines()
    i = next(i for i, line in enumerate(lines) if line.strip() == "run: |")
    indent = len(lines[i]) - len(lines[i].lstrip()) + 2
    body = []
    for line in lines[i + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        body.append(line[indent:])
    return "\n".join(body) + "\n"


class EveryOs(unittest.TestCase):
    """A code project's CI runs its check on every OS in ci_os (#31), and its
    checkout keeps LF line endings on Windows (#40)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.proj = cls.tmp / "proj"
        new_project(cls.proj, "--code")
        cls.workflow = (cls.proj / ".github/workflows/check.yml").read_text()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def sparse_paths(self):
        """The paths the `os` job's checkout takes: its `sparse-checkout: |` lines."""
        lines = job(self.workflow, "os").splitlines()
        i = next(i for i, line in enumerate(lines) if line.strip() == "sparse-checkout: |")
        indent = len(lines[i]) - len(lines[i].lstrip())
        paths = []
        for line in lines[i + 1:]:
            if len(line) - len(line.lstrip()) <= indent:
                break
            paths.append(line.strip())
        return paths

    def os_list(self, manifest_changes, manifest=True):
        """Run check.yml's `os` job script in a folder holding only what its sparse
        checkout takes from the project, the manifest with manifest_changes (none when
        manifest is false); return (exit code, the `list` it wrote to GITHUB_OUTPUT)."""
        work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        for path in self.sparse_paths():
            (work / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(self.proj / path, work / path)
        cfg = json.loads((self.proj / ".claude/starter.json").read_text())
        cfg.update(manifest_changes)
        if manifest:
            (work / ".claude/starter.json").write_text(json.dumps(cfg))
        else:
            (work / ".claude/starter.json").unlink()
        # a root module named like the stdlib, as a checkout could hold, never runs
        (work / "json.py").write_text("raise SystemExit('shadowed')\n")
        out = work / "github-output"
        out.touch()
        r = subprocess.run(["bash", "-e", "-c", run_block(job(self.workflow, "os"))],
                           cwd=work, capture_output=True, text=True,
                           env={**os.environ, "GITHUB_OUTPUT": str(out)})
        written = dict(line.split("=", 1) for line in out.read_text().splitlines())
        return r.returncode, json.loads(written["list"]) if "list" in written else None, r

    def test_without_ci_os_ci_runs_on_ubuntu_alone(self):
        code, oses, r = self.os_list({})
        self.assertEqual((code, oses), (0, ["ubuntu-latest"]), r.stderr)

    def test_ci_os_lists_the_oses_the_check_runs_on(self):
        code, oses, r = self.os_list({"ci_os": ["ubuntu-latest", "windows-latest"]})
        self.assertEqual((code, oses), (0, ["ubuntu-latest", "windows-latest"]), r.stderr)

    def test_a_malformed_ci_os_fails_and_says_why(self):
        for bad in ([], "windows-latest", [""], [1]):
            with self.subTest(bad):
                code, _, r = self.os_list({"ci_os": bad})
                self.assertNotEqual(code, 0)
                self.assertIn("ci_os", r.stdout + r.stderr)

    def test_without_a_manifest_the_os_job_fails_and_says_why(self):
        code, oses, r = self.os_list({}, manifest=False)
        self.assertNotEqual(code, 0)
        self.assertIsNone(oses)
        self.assertIn("no .claude/starter.json", r.stderr)

    def test_the_os_job_takes_the_rule_from_workflow_py(self):
        # #171 review, 2: the parse rule has one home, which the job's checkout fetches
        self.assertEqual(self.sparse_paths(),
                         [".claude/starter.json", ".claude/hooks/workflow.py"])
        self.assertIn("workflow.ci_os(", run_block(job(self.workflow, "os")))

    def test_the_check_job_fans_out_over_the_os_list(self):
        checks = job(self.workflow, "checks")
        self.assertIn("needs: os", checks)
        self.assertIn("os: ${{ fromJSON(needs.os.outputs.list) }}", checks)
        self.assertIn("runs-on: ${{ matrix.os }}", checks)
        self.assertIn("fail-fast: false", checks)

    def test_the_required_check_job_passes_only_when_every_os_passed(self):
        check = job(self.workflow, "check")
        self.assertIn("name: check\n", check + "\n")
        self.assertIn("needs: [os, checks]", check)
        self.assertIn("if: always()", check)
        script = run_block(check)
        for os_result, checks, want in (("success", "success", 0),
                                        ("success", "failure", 1),
                                        ("success", "cancelled", 1),
                                        ("failure", "skipped", 1)):
            with self.subTest(os=os_result, checks=checks):
                r = subprocess.run(["bash", "-e", "-c", script], capture_output=True,
                                   text=True, env={**os.environ, "OS_RESULT": os_result,
                                                   "CHECKS_RESULT": checks})
                self.assertEqual(r.returncode != 0, bool(want), r.stdout + r.stderr)

    def test_the_workflow_cannot_write_and_keeps_no_credentials(self):
        self.assertIn("\npermissions: {}\n", self.workflow)
        checkouts = self.workflow.count("uses: actions/checkout@")
        self.assertGreater(checkouts, 0)
        self.assertEqual(self.workflow.count("persist-credentials: false"), checkouts)

    def test_every_project_gets_uv_so_the_pinned_tools_run(self):
        # #84: 16-python-style runs ruff through uvx only (15-shellcheck falls back to it)
        # Read by actions_yaml.read, as the check steps read it: comments stripped
        workflow = "\n".join(actions_yaml.read(self.proj / ".github/workflows/check.yml"))
        [(_, step)] = actions_yaml.steps_using(job(workflow, "checks").splitlines(),
                                               "astral-sh/setup-uv")
        self.assertFalse(any(re.match(r"\s*(-\s+)?if\s*:", line) for line in step), step)

    def test_a_checkout_keeps_lf_line_endings(self):
        attributes = (self.proj / ".gitattributes").read_text().splitlines()
        self.assertIn("* text=auto eol=lf", attributes)


if __name__ == "__main__":
    unittest.main()
