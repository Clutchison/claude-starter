"""bin/starter against a miniature template, so these tests pin the layer contract; and the
real template's python seed against the managed Python it must exclude from ruff."""
import importlib.machinery
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
STARTER_BIN = HERE.parent / "bin" / "starter"
loader = importlib.machinery.SourceFileLoader("starter", str(STARTER_BIN))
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
    write(t / "core/_seed/CLAUDE.md",
          "# {{project}}\n\n<!-- starter:begin -->\n<!-- starter:end -->\n\n## Project\n")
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
    write(t / "code/_fragments/settings.json",
          json.dumps({"permissions": {"allow": ["A", "B"]}, "hooks": {"x": 1}}))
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
        self.assertEqual(
            self.run_starter("update", "--root", str(self.proj), cwd=self.tmp).returncode, 0)
        first = (self.proj / manifest).read_bytes()
        self.assertEqual(
            self.run_starter("update", "--root", str(self.proj), cwd=self.tmp).returncode, 0)
        self.assertEqual((self.proj / manifest).read_bytes(), first)
        other = self.tmp / "other-worktree"
        shutil.copytree(self.proj, other, symlinks=True)
        self.assertEqual(
            self.run_starter("update", "--root", str(other), cwd=self.tmp).returncode, 0)
        self.assertEqual((other / manifest).read_bytes(), first)

    def test_any_other_source_stores_the_absolute_path_and_a_version(self):
        self.new("--code")
        self.set_manifest(source=os.path.relpath(self.src, self.tmp))
        r = self.run_starter("update", "--root", str(self.proj), cwd=self.tmp)
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = self.manifest()
        self.assertEqual(cfg["source"], str(self.src.resolve()))
        self.assertIn("version", cfg)

    # ---------- update --check: report drift, write nothing ----------

    def snapshot(self, root=None):
        """Every entry under the root but .git: kind, bytes or link target, mode, mtime."""
        root = root or self.proj
        out = {}
        for dirpath, dirnames, filenames in os.walk(root):
            if ".git" in dirnames:
                dirnames.remove(".git")
            for name in dirnames + filenames:
                p = Path(dirpath) / name
                st = p.lstat()
                if p.is_symlink():
                    out[str(p.relative_to(root))] = ("link", os.readlink(p))
                elif p.is_file():
                    out[str(p.relative_to(root))] = ("file", p.read_bytes(), st.st_mode,
                                                     st.st_mtime_ns)
                else:
                    out[str(p.relative_to(root))] = ("dir", st.st_mode)
        return out

    def check(self, *, root=None, source=None):
        """Run update --check and assert it left the root exactly as it was."""
        root = root or self.proj
        extra = ["--source", str(source)] if source else []
        before = self.snapshot(root)
        r = self.run_starter("update", "--check", "--root", str(root), *extra, cwd=self.tmp)
        self.assertEqual(self.snapshot(root), before, "update --check wrote into the root")
        return r

    def assert_drift(self, r, *paths):
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        for path in paths:
            self.assertIn(path, r.stdout)

    def test_check_passes_and_writes_nothing_on_a_tree_update_just_produced(self):
        self.new("--code")
        self.assertEqual(starter.main(["update", "--root", str(self.proj)]), 0)
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("would", r.stdout)

    def test_check_fails_and_names_a_hand_edited_managed_copy(self):
        self.new("--code")
        write(self.proj / "docs/agents/domain.md", "edited by hand")
        self.assert_drift(self.check(), "would change: docs/agents/domain.md")

    def test_check_fails_and_names_the_copy_a_changed_template_file_would_change(self):
        self.new("--code")
        write(self.src / "template/core/docs/agents/domain.md", "domain v2")
        self.assert_drift(self.check(), "would change: docs/agents/domain.md")

    def test_check_fails_and_names_a_file_the_template_would_add(self):
        self.new("--code")
        write(self.src / "template/code/scripts/new-tool", "#!/bin/sh\n", 0o755)
        self.assert_drift(self.check(), "would create: scripts/new-tool")

    def test_check_fails_and_names_a_managed_file_dropped_from_the_template(self):
        write(self.src / "template/code/scripts/old-tool", "x")
        self.new("--code")
        (self.src / "template/code/scripts/old-tool").unlink()
        self.assert_drift(self.check(), "would remove: scripts/old-tool")

    def test_check_fails_on_a_changed_exec_bit(self):
        self.new("--code")
        (self.proj / "scripts/check").chmod(0o644)
        self.assert_drift(self.check(), "would change: scripts/check")

    def test_check_fails_on_an_edit_inside_the_claude_md_block_and_passes_outside(self):
        self.new("--code")
        claude = self.proj / "CLAUDE.md"
        original = claude.read_text()
        claude.write_text(original + "owned notes\n")
        self.assertEqual(self.check().returncode, 0)
        claude.write_text(original.replace("code rules", "code rules, edited"))
        self.assert_drift(self.check(), "would change: CLAUDE.md")

    def test_check_fails_on_an_edit_inside_the_gitignore_block_and_passes_outside(self):
        self.new("--code")
        gi = self.proj / ".gitignore"
        original = gi.read_text()
        gi.write_text(original + "build/\n")
        self.assertEqual(self.check().returncode, 0)
        gi.write_text(original.replace(".env", ".env\n.cache"))
        self.assert_drift(self.check(), "would change: .gitignore")

    def test_check_fails_on_a_hand_edited_settings_json(self):
        self.new("--code")
        write(self.proj / ".claude/settings.json", "{}\n")
        self.assert_drift(self.check(), "would change: .claude/settings.json")

    def test_check_fails_on_a_hand_edit_to_a_patched_skill(self):
        # the project's own update-skills patches the pristine copy, as the real one does
        write(self.src / "template/core/scripts/update-skills",
              '#!/bin/sh\nprintf "\\npatched\\n" >> "$2/.agents/skills/tdd/SKILL.md"\n', 0o755)
        self.new("--code")
        skill = self.proj / ".agents/skills/tdd/SKILL.md"
        self.assertEqual(skill.read_text(), "tdd\npatched\n")
        self.assertEqual(self.check().returncode, 0)
        skill.write_text("tdd\npatched\nand a hand edit\n")
        self.assert_drift(self.check(), "would change: .agents/skills/tdd/SKILL.md")

    def test_check_ignores_what_gitignore_ignores(self):
        self.new("--code")
        write(self.proj / ".env", "SECRET=1")
        write(self.proj / ".claude/worktrees/w/docs/agents/domain.md", "another worktree")
        self.assertEqual(self.check().returncode, 0)

    def test_check_with_source_dot_reads_the_roots_own_template(self):
        self.self_hosted()
        self.assertEqual(
            self.run_starter("update", "--root", str(self.proj), cwd=self.tmp).returncode, 0)
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        write(self.proj / "template/core/docs/agents/domain.md", "uncommitted template edit")
        self.assert_drift(self.check(), "would change: docs/agents/domain.md")

    def test_check_with_a_source_path_given_on_the_command_line(self):
        self.new("--code")
        other = make_source(self.tmp / "other")
        write(other / "template/core/docs/agents/domain.md", "domain from the other source")
        self.assertEqual(self.check(source=self.src).returncode, 0)
        self.assert_drift(self.check(source=other), "would change: docs/agents/domain.md")

    def test_check_with_an_absolute_source_path_in_the_manifest(self):
        self.new("--code")
        self.assertEqual(self.manifest()["source"], str(self.src.resolve()))
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        write(self.src / "template/core/docs/agents/domain.md", "domain changed at the source")
        self.assert_drift(self.check(), "would change: docs/agents/domain.md")

    # #90 review, 1: status -z prints raw path bytes; a non-UTF-8 name must not crash.
    def test_source_version_marks_a_source_with_a_non_utf8_untracked_file_dirty(self):
        git = ["git", "-C", str(self.src), "-c", "user.name=t", "-c", "user.email=t@e"]
        subprocess.run([*git, "init", "-q"], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-q", "-m", "x"], check=True)
        self.assertNotIn("-dirty", starter.source_version(self.src))
        (self.src / os.fsdecode(b"caf\xe9")).write_text("x")
        self.assertTrue(starter.source_version(self.src).endswith("-dirty"))


# ---------- the real template: the python seed's ruff exclude covers managed Python ----------

PYPROJECT_SEED = starter.TEMPLATE / "overlays/python/_seed/pyproject.toml"
# Vendored upstream skills: no Python today, but any skill bump may bring some, and a project
# cannot edit them, so the entry stays without managed Python to justify it.
VENDORED_EXCLUDES = {".agents"}


def ruff_extend_exclude(toml: str) -> list[str]:
    """The `extend-exclude` list of the `[tool.ruff]` table, across lines, comments dropped.

    Raises ValueError when the table or the key is missing, so a parse miss never reads as [].
    """
    lines = [line.split("#", 1)[0] for line in toml.splitlines()]
    try:
        start = [line.strip() for line in lines].index("[tool.ruff]") + 1
    except ValueError:
        raise ValueError("no [tool.ruff] table") from None
    body = []
    for line in lines[start:]:
        if line.strip().startswith("["):
            break
        body.append(line)
    found = re.search(r"^\s*extend-exclude\s*=\s*\[(.*?)\]", "\n".join(body), re.S | re.M)
    if not found:
        raise ValueError("no extend-exclude in [tool.ruff]")
    return [double or single
            for double, single in re.findall(r'"([^"]*)"|\'([^\']*)\'', found.group(1))]


def managed_python_folders(template: Path) -> set[str]:
    """Each project folder holding a managed .py/.pyi from any layer, as `starter` installs
    it (every tracker); a file at the project root stands for itself."""
    layers = {"layers": ["core", "code"], "process": "full",
              "overlays": sorted(p.name for p in (template / "overlays").iterdir() if p.is_dir())}
    trackers = sorted(p.name for p in (template / "core/_tracker").iterdir() if p.is_dir())
    out = set()
    for layer in starter.layer_dirs(layers, template):
        for tracker in trackers:
            for _, rel in starter.plain_files(layer, template, tracker):
                if rel.suffix in (".py", ".pyi"):
                    out.add(rel.parent.as_posix() if rel.parent.parts else rel.as_posix())
    return out


def beneath(path: str, entry: str) -> bool:
    return path == entry or path.startswith(entry.rstrip("/") + "/")


class RuffExcludeTest(unittest.TestCase):
    def test_extend_exclude_is_read_across_lines_ignoring_comments(self):
        toml = ('[tool.ruff]\nline-length = 100\n# extend-exclude = ["nope"]\n'
                'extend-exclude = [\n  ".a",  # why\n  \'b/c\',\n]\n'
                '[tool.ruff.lint]\nextend-exclude = ["lint"]\n')
        self.assertEqual(ruff_extend_exclude(toml), [".a", "b/c"])

    def test_a_missing_key_or_table_raises_rather_than_reading_as_empty(self):
        for toml in ('[tool.ruff]\nline-length = 100\n[tool.ruff.lint]\nextend-exclude = ["x"]\n',
                     '[tool.ruff.lint]\nextend-exclude = ["x"]\n', ""):
            with self.subTest(toml=toml), self.assertRaises(ValueError):
                ruff_extend_exclude(toml)

    def test_managed_python_folders_skip_owned_composed_and_bytecode_and_strip_tracker(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d)
            for rel in ("core/_tracker/github/tools/t.py", "core/_tracker/local/docs/x.md",
                        "core/.agents/skills/s/run.py", "code/scripts/lib/a.py",
                        "code/top.py", "code/_seed/tests/s.py", "code/_fragments/f.py",
                        "full/x/__pycache__/c.py", "full/docs/readme.md",
                        "overlays/python/stubs/a.pyi"):
                write(t / rel, "")
            self.assertEqual(managed_python_folders(t),
                             {"tools", "scripts/lib", "top.py", "stubs"})

    def test_python_seed_excludes_every_managed_python_folder_and_nothing_more(self):
        excludes = ruff_extend_exclude(PYPROJECT_SEED.read_text())
        folders = managed_python_folders(starter.TEMPLATE)
        uncovered = sorted(f for f in folders if not any(beneath(f, e) for e in excludes))
        self.assertEqual(uncovered, [], f"managed Python folders missing from {PYPROJECT_SEED}'s"
                                        " [tool.ruff] extend-exclude")
        needless = sorted(e for e in excludes if e not in VENDORED_EXCLUDES
                          and not any(beneath(f, e) for f in folders))
        self.assertEqual(needless, [], f"extend-exclude entries in {PYPROJECT_SEED} holding no"
                                       " managed Python")


if __name__ == "__main__":
    unittest.main()
