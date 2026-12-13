"""bin/starter against a miniature template, so these tests pin the layer contract."""
import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
STARTER_BIN = HERE.parent / "bin" / "starter"
loader = importlib.machinery.SourceFileLoader("starter", str(HERE.parent / "bin" / "starter"))
spec = importlib.util.spec_from_loader("starter", loader)
starter = importlib.util.module_from_spec(spec)
loader.exec_module(starter)


def write(p: Path, text: str, mode: int | None = None) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    if mode:
        p.chmod(mode)


def make_source(root: Path) -> Path:
    t = root / "template"
    write(t / "core/_seed/CLAUDE.md", "# {{project}}\n\n<!-- starter:begin -->\n<!-- starter:end -->\n\n## Project\n")
    write(t / "core/_fragments/CLAUDE.md", "core rules for {{prefix}}")
    write(t / "core/_fragments/gitignore", ".env")
    write(t / "core/_fragments/gitattributes", "* text=auto eol=lf")
    write(t / "core/_fragments/settings.json", json.dumps({"permissions": {"allow": ["A"]}}))
    write(t / "core/docs/agents/domain.md", "domain")
    write(t / "core/_tracker/local/docs/agents/issue-tracker.md", "local\n## Branch rules\n")
    write(t / "core/_tracker/github/docs/agents/issue-tracker.md", "github\n## Branch rules\n")
    write(t / "core/.agents/skills/tdd/SKILL.md", "tdd")
    (t / "core/.claude/skills").mkdir(parents=True)
    os.symlink("../../.agents/skills/tdd", t / "core/.claude/skills/tdd")
    write(t / "code/scripts/check", "#!/bin/sh\n", 0o755)
    write(t / "code/.githooks/pre-commit", "#!/bin/sh\n", 0o755)
    write(t / "code/.github/workflows/check.yml", "name: check")
    write(t / "code/_fragments/CLAUDE.md", "code rules")
    write(t / "code/_fragments/settings.json", json.dumps({"permissions": {"allow": ["A", "B"]}, "hooks": {"x": 1}}))
    write(t / "full/docs/agents/spec-workflow.md", "spec")
    write(t / "overlays/python/_seed/pyproject.toml", 'name = "{{project}}"')
    write(t / "overlays/python/scripts/check.d/50-ruff", "#!/bin/sh\n", 0o755)
    write(t / "overlays/python/_fragments/gitignore", ".venv/")
    return root


class StarterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.src = make_source(self.tmp / "src")
        self.proj = self.tmp / "proj"

    def new(self, *extra):
        rc = starter.main(["new", str(self.proj), "--project", "demo", "--prefix", "DM",
                           "--source", str(self.src), *extra])
        self.assertEqual(rc, 0)
        return json.loads((self.proj / ".claude/starter.json").read_text())

    def test_core_only_project_gets_local_tracker_and_no_code_layer(self):
        cfg = self.new()
        self.assertEqual(cfg["layers"], ["core"])
        self.assertEqual(cfg["tracker"], "local")
        self.assertIn("local", (self.proj / "docs/agents/issue-tracker.md").read_text())
        self.assertFalse((self.proj / "scripts/check").exists())

    def test_code_project_composes_fragments_in_layer_order(self):
        self.new("--code", "--overlay", "python")
        claude = (self.proj / "CLAUDE.md").read_text()
        self.assertTrue(claude.startswith("# demo"))
        self.assertLess(claude.index("core rules for DM"), claude.index("code rules"))
        settings = json.loads((self.proj / ".claude/settings.json").read_text())
        self.assertEqual(settings["permissions"]["allow"], ["A", "B"])
        self.assertEqual(settings["hooks"], {"x": 1})
        gi = (self.proj / ".gitignore").read_text()
        self.assertIn(".env", gi)
        self.assertIn(".venv/", gi)
        self.assertEqual((self.proj / "pyproject.toml").read_text(), 'name = "demo"')
        self.assertTrue(os.access(self.proj / "scripts/check.d/50-ruff", os.X_OK))
        self.assertTrue((self.proj / ".claude/skills/tdd").is_symlink())
        self.assertEqual((self.proj / ".claude/skills/tdd/SKILL.md").read_text(), "tdd")
        hooks = subprocess.run(["git", "-C", str(self.proj), "config", "core.hooksPath"],
                               capture_output=True, text=True).stdout.strip()
        self.assertEqual(hooks, ".githooks")

    def test_update_overwrites_managed_keeps_owned_and_removes_stale(self):
        self.new("--code")
        (self.proj / "docs/agents/domain.md").write_text("edited in project")
        claude = self.proj / "CLAUDE.md"
        claude.write_text(claude.read_text() + "owned notes\n")
        stale = self.src / "template/code/scripts/old-tool"
        write(stale, "x")
        starter.main(["update", "--root", str(self.proj)])
        self.assertTrue((self.proj / "scripts/old-tool").exists())
        stale.unlink()
        write(self.src / "template/code/_fragments/CLAUDE.md", "code rules v2")
        self.assertEqual(starter.main(["update", "--root", str(self.proj)]), 0)
        self.assertEqual((self.proj / "docs/agents/domain.md").read_text(), "domain")
        text = claude.read_text()
        self.assertIn("code rules v2", text)
        self.assertNotIn("code rules\n", text)
        self.assertIn("owned notes", text)
        self.assertFalse((self.proj / "scripts/old-tool").exists())

    def test_update_does_not_resurrect_deleted_seed(self):
        self.new("--overlay", "python")
        (self.proj / "pyproject.toml").unlink()
        starter.main(["update", "--root", str(self.proj)])
        self.assertFalse((self.proj / "pyproject.toml").exists())

    def test_upgrade_to_full_adds_layer_and_seeds_only_absent(self):
        self.new()
        self.assertEqual(starter.main(["upgrade", "--root", str(self.proj), "--process", "full",
                                       "--tracker", "github"]), 0)
        cfg = json.loads((self.proj / ".claude/starter.json").read_text())
        self.assertEqual(cfg["layers"], ["core", "code"])
        self.assertEqual(cfg["process"], "full")
        self.assertTrue((self.proj / "docs/agents/spec-workflow.md").exists())
        self.assertIn("github", (self.proj / "docs/agents/issue-tracker.md").read_text())

    def test_full_process_requires_github_tracker(self):
        rc = starter.main(["new", str(self.proj), "--project", "d", "--prefix", "D",
                           "--process", "full", "--tracker", "local", "--source", str(self.src)])
        self.assertEqual(rc, 1)

    def test_new_refuses_non_empty_dir(self):
        write(self.proj / "x", "x")
        rc = starter.main(["new", str(self.proj), "--project", "d", "--prefix", "D",
                           "--source", str(self.src)])
        self.assertEqual(rc, 1)

    def set_manifest(self, **changes):
        m = self.proj / ".claude/starter.json"
        m.write_text(json.dumps(dict(json.loads(m.read_text()), **changes)))

    def test_ci_own_drops_the_starter_workflow_and_keeps_the_projects(self):
        self.new("--code")
        ci = self.proj / ".github/workflows/check.yml"
        self.assertTrue(ci.exists())
        self.set_manifest(ci="own")
        self.assertEqual(starter.main(["update", "--root", str(self.proj)]), 0)
        self.assertFalse(ci.exists())
        write(self.proj / ".github/workflows/ci.yml", "the project's own")
        self.assertEqual(starter.main(["update", "--root", str(self.proj)]), 0)
        self.assertFalse(ci.exists())
        self.assertTrue((self.proj / ".github/workflows/ci.yml").exists())
        cfg = json.loads((self.proj / ".claude/starter.json").read_text())
        self.assertEqual(cfg["ci"], "own")
        self.assertNotIn(".github/workflows/check.yml", cfg["managed"])

    def test_ci_os_is_kept_on_update(self):
        self.new("--code")
        self.set_manifest(ci_os=["ubuntu-latest", "windows-latest"])
        self.assertEqual(starter.main(["update", "--root", str(self.proj)]), 0)
        cfg = json.loads((self.proj / ".claude/starter.json").read_text())
        self.assertEqual(cfg["ci_os"], ["ubuntu-latest", "windows-latest"])

    def test_gitattributes_gets_a_managed_block_and_keeps_the_projects_lines(self):
        self.new()
        ga = self.proj / ".gitattributes"
        self.assertIn("# starter:begin\n* text=auto eol=lf\n# starter:end", ga.read_text())
        ga.write_text(ga.read_text() + "*.pack export-ignore\n")
        write(self.src / "template/core/_fragments/gitattributes", "* text=auto eol=lf\n*.sh text")
        self.assertEqual(starter.main(["update", "--root", str(self.proj)]), 0)
        text = ga.read_text()
        self.assertIn("* text=auto eol=lf\n*.sh text\n# starter:end", text)
        self.assertIn("*.pack export-ignore", text)

    def test_an_existing_gitattributes_keeps_its_lines_below_the_block(self):
        self.new()
        ga = self.proj / ".gitattributes"
        ga.write_text("*.pack export-ignore\n")  # as an adopted repo might have it
        self.assertEqual(starter.main(["update", "--root", str(self.proj)]), 0)
        self.assertEqual(ga.read_text(), "# starter:begin\n* text=auto eol=lf\n"
                                         "# starter:end\n*.pack export-ignore\n")

    def test_update_expands_a_tilde_in_the_manifest_source(self):
        self.new("--code")
        home = self.tmp / "home"
        home.mkdir()
        os.symlink(self.src, home / "starter")
        self.set_manifest(source="~/starter")
        old = os.environ.get("HOME")
        os.environ["HOME"] = str(home)
        try:
            self.assertEqual(starter.main(["update", "--root", str(self.proj)]), 0)
        finally:
            os.environ["HOME"] = old

    def test_bytecode_in_the_template_is_not_copied(self):
        write(self.src / "template/code/scripts/tests/__pycache__/t.cpython-310.pyc", "x")
        self.new("--code")
        self.assertFalse((self.proj / "scripts/tests/__pycache__").exists())


    def test_update_untracks_bytecode_an_older_template_shipped(self):
        # #10: older templates shipped .pyc as managed files; test runs rewrote them
        self.new("--code")
        git = ["git", "-C", str(self.proj), "-c", "user.name=t", "-c", "user.email=t@e"]
        pyc = ".claude/hooks/tests/__pycache__/gitsandbox.cpython-310.pyc"
        write(self.proj / pyc, "bytecode")
        write(self.proj / "keep.py", "x = 1\n")
        subprocess.run([*git, "add", "--all", "--force"], check=True)
        subprocess.run([*git, "commit", "-q", "-m", "old"], check=True)
        self.assertEqual(starter.main(["update", "--root", str(self.proj)]), 0)
        tracked = subprocess.run([*git, "ls-files"], capture_output=True, text=True,
                                 check=True).stdout.split()
        self.assertNotIn(pyc, tracked)
        self.assertIn("keep.py", tracked)
        self.assertTrue((self.proj / pyc).exists())  # untracked, not deleted

    def test_update_outside_git_still_works(self):
        self.new("--code")
        subprocess.run(["rm", "-rf", str(self.proj / ".git")], check=True)
        self.assertEqual(starter.main(["update", "--root", str(self.proj)]), 0)

    # ---------- self-hosted: a manifest source of "." ----------

    def run_starter(self, *args, cwd):
        return subprocess.run([sys.executable, str(STARTER_BIN), *args], cwd=cwd,
                              capture_output=True, text=True)

    def self_hosted(self):
        """A code project that carries its own template/ and names it with source '.'."""
        self.new("--code")
        shutil.copytree(self.src / "template", self.proj / "template", symlinks=True)
        write(self.proj / "template/core/docs/agents/domain.md", "domain from the root's own tree")
        self.set_manifest(source=".", version="stale")
        return self.proj

    def manifest(self, root=None):
        return json.loads(((root or self.proj) / ".claude/starter.json").read_text())

    def test_source_dot_installs_the_roots_own_template_from_another_cwd(self):
        self.self_hosted()
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()
        r = self.run_starter("update", "--root", str(self.proj), cwd=elsewhere)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.proj / "docs/agents/domain.md").read_text(),
                         "domain from the root's own tree")

    def test_source_dot_installs_uncommitted_template_edits(self):
        self.self_hosted()
        git = ["git", "-C", str(self.proj), "-c", "user.name=t", "-c", "user.email=t@e"]
        subprocess.run([*git, "add", "--all"], check=True)
        subprocess.run([*git, "commit", "-q", "-m", "base"], check=True)
        write(self.proj / "template/core/docs/agents/domain.md", "uncommitted edit")
        r = self.run_starter("update", "--root", str(self.proj), cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.proj / "docs/agents/domain.md").read_text(), "uncommitted edit")

    def test_source_dot_is_stored_as_dot_with_no_version_on_update(self):
        self.self_hosted()
        r = self.run_starter("update", "--root", str(self.proj), cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = self.manifest()
        self.assertEqual(cfg["source"], ".")
        self.assertNotIn("version", cfg)

    def test_source_dot_is_stored_as_dot_with_no_version_on_upgrade(self):
        self.self_hosted()
        r = self.run_starter("upgrade", "--root", str(self.proj), "--process", "full",
                             "--tracker", "github", cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = self.manifest()
        self.assertEqual(cfg["source"], ".")
        self.assertNotIn("version", cfg)
        self.assertEqual(cfg["process"], "full")

    def test_source_dot_manifest_is_byte_identical_across_updates_and_worktrees(self):
        self.self_hosted()
        manifest = ".claude/starter.json"
        self.assertEqual(self.run_starter("update", "--root", str(self.proj), cwd=self.tmp).returncode, 0)
        first = (self.proj / manifest).read_bytes()
        self.assertEqual(self.run_starter("update", "--root", str(self.proj), cwd=self.tmp).returncode, 0)
        self.assertEqual((self.proj / manifest).read_bytes(), first)
        other = self.tmp / "other-worktree"
        shutil.copytree(self.proj, other, symlinks=True)
        self.assertEqual(self.run_starter("update", "--root", str(other), cwd=self.tmp).returncode, 0)
        self.assertEqual((other / manifest).read_bytes(), first)

    def test_any_other_source_stores_the_absolute_path_and_a_version(self):
        self.new("--code")
        self.set_manifest(source=os.path.relpath(self.src, self.tmp))
        r = self.run_starter("update", "--root", str(self.proj), cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = self.manifest()
        self.assertEqual(cfg["source"], str(self.src.resolve()))
        self.assertIn("version", cfg)


if __name__ == "__main__":
    unittest.main()
