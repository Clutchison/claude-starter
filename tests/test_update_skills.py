"""Tests for template/core/scripts/update-skills (ADR 0001)."""
from __future__ import annotations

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

STARTER = Path(__file__).resolve().parent.parent
CORE = STARTER / "template" / "core"
SCRIPT = CORE / "scripts" / "update-skills"
CHECK_STEP = STARTER / "template" / "code" / "scripts" / "check.d" / "20-skill-patches"

PATCH = """\
# Why: test mod.
# Origin: tests.

diff --git a/.agents/skills/demo/SKILL.md b/.agents/skills/demo/SKILL.md
--- a/.agents/skills/demo/SKILL.md
+++ b/.agents/skills/demo/SKILL.md
@@ -1,3 +1,4 @@
 ---
 name: demo
 ---
+Patched line.
"""


# The test vectors of the `skills` CLI 1.10.1 README, section "Lock File Content Hash"
# (package/README.md in https://registry.npmjs.org/skills/-/skills-1.10.1.tgz).
HASH_EMPTY = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"  # no files
# SKILL.md = "# hi\n"
HASH_HI = "93c36952d8843b33e68ae970ebabcc03e1687c9bb0dd1ecaf357060318952f55"
# SKILL.md = "a\n", docs/b.md = "b\n"
HASH_NESTED = "b22c4d22aa319d2924312fa18fcbfedc88fa89c74dbd8f298c683e1caf7b7f24"
NESTED = {"skills/demo/SKILL.md": "a\n", "skills/demo/docs/b.md": "b\n"}

B_PATCH = """\
# Why: test mod of a nested file.
# Origin: tests.

diff --git a/.agents/skills/demo/docs/b.md b/.agents/skills/demo/docs/b.md
--- a/.agents/skills/demo/docs/b.md
+++ b/.agents/skills/demo/docs/b.md
@@ -1 +1,2 @@
 b
+Patched b.
"""


def load_script():
    """update-skills as a module (no .py suffix, so through SourceFileLoader)."""
    loader = importlib.machinery.SourceFileLoader("update_skills", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def run(*args: str, cwd: Path | None = None,
        env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run([str(a) for a in args], cwd=cwd, env=env, capture_output=True, text=True)


class TempProject(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.pristine = self.tmp / "pristine"
        (self.pristine / "demo").mkdir(parents=True)
        (self.pristine / "demo" / "SKILL.md").write_text("---\nname: demo\n---\n")
        self.root = self.tmp / "proj"
        (self.root / "scripts").mkdir(parents=True)
        shutil.copy2(SCRIPT, self.root / "scripts" / "update-skills")
        (self.root / "skills-lock.json").write_text(json.dumps({"version": 1, "skills": {
            "demo": {"commit": "abc", "skillPath": "skills/demo/SKILL.md",
                     "source": "mattpocock/skills", "sourceType": "github"}}}))
        self.patches = self.root / ".claude" / "skill-patches"
        self.patches.mkdir(parents=True)

    def update(self, *extra: str) -> subprocess.CompletedProcess:
        return run(self.root / "scripts" / "update-skills", "--from", self.pristine, *extra)

    def check(self) -> subprocess.CompletedProcess:
        return run(self.root / "scripts" / "update-skills", "--check")

    def skill_text(self) -> str:
        return (self.root / ".agents/skills/demo/SKILL.md").read_text()


class FromDir(TempProject):
    def test_copies_skills_applies_patches_and_links(self) -> None:
        (self.patches / "0001-demo.patch").write_text(PATCH)
        r = self.update()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Patched line.", self.skill_text())
        link = self.root / ".claude/skills/demo"
        self.assertTrue(link.is_symlink())
        self.assertEqual(str(link.readlink()), "../../.agents/skills/demo")
        self.assertTrue((link / "SKILL.md").is_file())
        # the lock is untouched by --from
        lock = json.loads((self.root / "skills-lock.json").read_text())
        self.assertEqual(lock["skills"]["demo"]["commit"], "abc")

    def test_leaves_the_lock_byte_for_byte(self) -> None:
        lock = self.root / "skills-lock.json"
        before = lock.read_bytes()
        r = self.update()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(lock.read_bytes(), before)

    def test_local_patches_apply_after_managed(self) -> None:
        (self.patches / "0001-demo.patch").write_text(PATCH)
        local = self.root / ".claude" / "skill-patches.local"
        local.mkdir()
        (local / "0001-more.patch").write_text(PATCH.replace(
            " ---\n+Patched line.\n", " ---\n Patched line.\n+Local line.\n").replace(
            "@@ -1,3 +1,4 @@", "@@ -1,4 +1,5 @@"))
        r = self.update()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.skill_text().endswith("Patched line.\nLocal line.\n"))

    def test_rerun_replaces_patched_copy(self) -> None:
        (self.patches / "0001-demo.patch").write_text(PATCH)
        self.assertEqual(self.update().returncode, 0)
        r = self.update()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.skill_text().count("Patched line."), 1)

    def test_works_nested_inside_another_repo(self) -> None:
        run("git", "init", "-q", self.tmp)
        (self.patches / "0001-demo.patch").write_text(PATCH)
        r = self.update()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Patched line.", self.skill_text())

    def test_keeps_a_real_skill_dir(self) -> None:
        own = self.root / ".claude/skills/coding-standards"
        own.mkdir(parents=True)
        self.assertEqual(self.update().returncode, 0)
        self.assertFalse(own.is_symlink())


class FailingPatch(TempProject):
    def test_failing_patch_is_named_and_exits_1(self) -> None:
        (self.patches / "0001-demo.patch").write_text(PATCH)
        (self.patches / "0002-stale.patch").write_text(
            PATCH.replace(" name: demo\n", " name: gone\n"))
        r = self.update()
        self.assertEqual(r.returncode, 1)
        self.assertIn(".claude/skill-patches/0002-stale.patch", r.stderr)
        self.assertIn("Re-port", r.stderr)


class Check(TempProject):
    def test_check_passes_when_applied(self) -> None:
        (self.patches / "0001-demo.patch").write_text(PATCH)
        self.assertEqual(self.update().returncode, 0)
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_check_fails_naming_unapplied_patch(self) -> None:
        (self.patches / "0001-demo.patch").write_text(PATCH)
        self.assertEqual(self.update().returncode, 0)
        shutil.copytree(self.pristine / "demo", self.root / ".agents/skills/demo",
                        dirs_exist_ok=True)
        r = self.check()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("0001-demo.patch", r.stderr)

    def test_check_step_calls_update_skills(self) -> None:
        (self.patches / "0001-demo.patch").write_text(PATCH)
        step = self.root / "scripts" / "check.d" / "20-skill-patches"
        step.parent.mkdir()
        shutil.copy2(CHECK_STEP, step)
        self.assertNotEqual(run(step).returncode, 0)  # not applied yet
        self.assertEqual(self.update().returncode, 0)
        self.assertEqual(run(step, cwd=self.tmp).returncode, 0)


class FakeUpstream(TempProject):
    """A local git repo stands in for github.com/mattpocock/skills (url.insteadOf)."""

    def setUp(self) -> None:
        super().setUp()
        self.up = self.tmp / "upstream"
        self.up.mkdir()
        r = run("git", "-C", self.up, "init", "-q", "-b", "main")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.commit_upstream({"skills/demo/SKILL.md": "---\nname: demo\n---\nUpstream v2.\n"})
        self.env = dict(os.environ, GIT_CONFIG_COUNT="2",
                        GIT_CONFIG_KEY_0=f"url.{self.up}.insteadOf",
                        GIT_CONFIG_VALUE_0="https://github.com/mattpocock/skills.git",
                        GIT_CONFIG_KEY_1="core.autocrlf", GIT_CONFIG_VALUE_1="false")

    def commit_upstream(self, files: dict[str, str | bytes], drop: str | None = None) -> None:
        """Commit these upstream files (path -> content, written byte for byte) after removing
        the folder `drop`; set self.upstream_commit."""
        if drop:
            shutil.rmtree(self.up / drop)
        for rel, content in files.items():
            path = self.up / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode() if isinstance(content, str) else content)
        for cmd in (["add", "-A", "-f", "."],
                    ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "up"]):
            r = run("git", "-C", self.up, "-c", "core.autocrlf=false", *cmd)
            self.assertEqual(r.returncode, 0, r.stderr)
        self.upstream_commit = run("git", "-C", self.up, "rev-parse", "HEAD").stdout.strip()

    def lock_entry(self, name: str = "demo") -> dict:
        return json.loads((self.root / "skills-lock.json").read_text())["skills"][name]

    def pristine_update(self, *extra: str) -> subprocess.CompletedProcess:
        return run(self.root / "scripts" / "update-skills", "--pristine", *extra, env=self.env)


class Pristine(FakeUpstream):
    def test_fetches_records_commit_and_applies_no_patch_or_link(self) -> None:
        (self.patches / "0001-demo.patch").write_text(PATCH)
        r = self.pristine_update()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.skill_text(), "---\nname: demo\n---\nUpstream v2.\n")
        lock = json.loads((self.root / "skills-lock.json").read_text())
        self.assertEqual(lock["skills"]["demo"]["commit"], self.upstream_commit)
        self.assertFalse((self.root / ".claude" / "skills").exists())

    def test_refuses_from_and_check_naming_each_flag_given(self) -> None:
        for given in (["--from"], ["--check"], ["--from", "--check"]):
            with self.subTest(given=given):
                args = [a for flag in given
                        for a in ([flag, str(self.pristine)] if flag == "--from" else [flag])]
                r = self.pristine_update(*args)
                # not argparse's 2: the clash is named, not unknown
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn("--pristine", r.stderr)
                for flag in given:
                    self.assertIn(flag, r.stderr)
                self.assertFalse((self.root / ".agents").exists())

    def test_missing_upstream_skill_touches_nothing(self) -> None:
        lock_path = self.root / "skills-lock.json"
        lock = json.loads(lock_path.read_text())
        lock["skills"]["gone"] = {"commit": "abc", "skillPath": "skills/gone/SKILL.md",
                                  "source": "mattpocock/skills", "sourceType": "github"}
        lock_path.write_text(json.dumps(lock))
        before_lock = lock_path.read_text()
        for name in ("demo", "gone"):
            (self.root / ".agents/skills" / name).mkdir(parents=True)
            (self.root / ".agents/skills" / name / "SKILL.md").write_text(
                f"---\nname: {name}\n---\nOld.\n")
        r = self.pristine_update()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("gone", r.stderr)
        self.assertEqual(self.skill_text(), "---\nname: demo\n---\nOld.\n")
        self.assertEqual(lock_path.read_text(), before_lock)

    def test_refuses_an_installed_tree(self) -> None:
        # Installed = some patch is applied (template/core keeps .claude/skills links,
        # so links can't tell).
        (self.patches / "0001-demo.patch").write_text(PATCH)
        self.assertEqual(self.update().returncode, 0)
        r = self.pristine_update()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("0001-demo.patch", r.stderr)
        self.assertIn("--root template/core", r.stderr)
        self.assertIn("Patched line.", self.skill_text())


class ComputedHash(FakeUpstream):
    """Every fetch records the README hash of the pristine folder it copied in."""

    def test_pristine_records_the_readme_hash(self) -> None:
        for files, want in (({"skills/demo/SKILL.md": "# hi\n"}, HASH_HI), (NESTED, HASH_NESTED)):
            with self.subTest(want=want):
                self.commit_upstream(files, drop="skills/demo")
                r = self.pristine_update()
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.lock_entry()["computedHash"], want)

    def test_default_fetch_hashes_the_pristine_folder_not_the_patched_one(self) -> None:
        self.commit_upstream(NESTED, drop="skills/demo")
        (self.patches / "0001-b.patch").write_text(B_PATCH)
        r = run(self.root / "scripts" / "update-skills", env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Patched b.", (self.root / ".agents/skills/demo/docs/b.md").read_text())
        self.assertEqual(self.lock_entry()["computedHash"], HASH_NESTED)

    def test_added_skill_gets_its_hash(self) -> None:
        self.commit_upstream({"skills/extra/two/SKILL.md": "# hi\n"})
        r = self.pristine_update("--add", "two")
        self.assertEqual(r.returncode, 0, r.stderr)
        entry = self.lock_entry("two")
        self.assertEqual(entry["computedHash"], HASH_HI)
        self.assertEqual(list(entry),
                         ["commit", "computedHash", "skillPath", "source", "sourceType"])

    def test_entry_keys_are_written_sorted(self) -> None:
        lock_path = self.root / "skills-lock.json"
        lock_path.write_text(json.dumps({"version": 1, "skills": {"demo": {
            "sourceType": "github", "source": "mattpocock/skills",
            "skillPath": "skills/demo/SKILL.md", "commit": "abc"}}}))
        r = self.pristine_update()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(list(self.lock_entry()),
                         ["commit", "computedHash", "skillPath", "source", "sourceType"])

    def test_skips_what_the_installer_skips_and_hashes_crlf_as_lf(self) -> None:
        self.commit_upstream({"skills/demo/SKILL.md": b"# hi\r\n",
                              "skills/demo/metadata.json": "{}\n",
                              "skills/demo/__pycache__/m.pyc": b"junk\0\n",
                              "skills/demo/docs/metadata.json/x.md":
                                  "a folder named metadata.json\n"},
                             drop="skills/demo")
        r = self.pristine_update()
        self.assertEqual(r.returncode, 0, r.stderr)
        # copied, not hashed
        self.assertTrue((self.root / ".agents/skills/demo/metadata.json").is_file())
        self.assertEqual(self.lock_entry()["computedHash"], HASH_HI)

    def test_file_with_a_nul_byte_keeps_its_crlf(self) -> None:
        self.commit_upstream({"skills/demo/SKILL.md": "# hi\n", "skills/demo/bin.dat": b"a\0b\r\n"},
                             drop="skills/demo")
        r = self.pristine_update()
        self.assertEqual(r.returncode, 0, r.stderr)
        # By hand: printf 'SKILL.md\0005\000# hi\nbin.dat\0005\000a\0b\r\n' | sha256sum
        self.assertEqual(self.lock_entry()["computedHash"],
                         "14de73b02aa27438e82af7823b4ed34c1e40285231c3672a16acfb812f603ec5")

    @unittest.skipIf(sys.platform in ("win32", "darwin"), "file names must be raw bytes")
    def test_a_file_name_that_is_not_utf8_hashes_its_raw_bytes(self) -> None:
        self.commit_upstream({"skills/demo/SKILL.md": "# hi\n"}, drop="skills/demo")
        (self.up / os.fsdecode(b"skills/demo/\xff.md")).write_text("z\n")
        self.commit_upstream({})
        r = self.pristine_update()
        self.assertEqual(r.returncode, 0, r.stderr)
        # By hand: printf 'SKILL.md\0005\000# hi\n\377.md\0002\000z\n' | sha256sum
        self.assertEqual(self.lock_entry()["computedHash"],
                         "5faa4c097738fc91fc9ced51cdb9677b336247fb667ebb71516f48e2b9493a49")

    def test_empty_folder_hashes_to_the_sha256_of_nothing(self) -> None:
        empty = self.tmp / "empty"
        empty.mkdir()
        self.assertEqual(load_script().skill_folder_hash(empty), HASH_EMPTY)


class RealTemplate(unittest.TestCase):
    """Every shipped patch applies cleanly to the shipped pristine copy."""

    def test_all_shipped_patches_apply(self) -> None:
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        proj = tmp / "proj"
        shutil.copytree(CORE, proj, symlinks=True)
        r = run(proj / "scripts" / "update-skills", "--from", CORE / ".agents" / "skills")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        r = run(proj / "scripts" / "update-skills", "--check")
        self.assertEqual(r.returncode, 0, r.stderr)
        lock = json.loads((CORE / "skills-lock.json").read_text())["skills"]
        for name in lock:
            self.assertTrue((CORE / ".agents/skills" / name / "SKILL.md").is_file(), name)
            link = CORE / ".claude/skills" / name
            self.assertTrue(link.is_symlink(), name)
            self.assertEqual(str(link.readlink()), f"../../.agents/skills/{name}")

    def test_shipped_patches_have_headers(self) -> None:
        for p in sorted((CORE / ".claude/skill-patches").glob("*.patch")):
            head = p.read_text().splitlines()[:2]
            self.assertTrue(head[0].startswith("# Why: "), p.name)
            self.assertTrue(head[1].startswith("# Origin: "), p.name)


if __name__ == "__main__":
    unittest.main()
