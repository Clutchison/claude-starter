"""This repo's own check steps in a docs-only run of scripts/check (#150): a template
doc edit runs 83-self-hosted-in-sync, which declares `# reads: docs`; 80-starter-tests
doesn't declare, so its failures from such an edit are left to CI."""
import sys
import unittest
from pathlib import Path

STARTER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(STARTER / "template/code/.claude/hooks/tests"))
from gitsandbox import GitSandbox, leading_comments  # noqa: E402  (installs from template/code)


def stub(name):
    """Step name's real leading comment block under #!/bin/sh, then a line saying it
    ran."""
    block = leading_comments(STARTER / "scripts/check.d" / name)
    return "\n".join(["#!/bin/sh", *block, f"echo {name} ran", "exit 0", ""])


class SelfHostedSteps(unittest.TestCase):
    def test_83_runs_in_a_docs_only_run(self):
        sb = GitSandbox()
        self.addCleanup(sb.close)
        sb.install("scripts/check", extra={
            f"scripts/check.d/{name}": stub(name)
            for name in ("80-starter-tests", "83-self-hosted-in-sync")})
        sb.commit("doc edit", {"template/code/docs/agents/notes.md": "notes\n"})
        out = sb.run([sb.repo / "scripts/check"], env={"CI": ""})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("83-self-hosted-in-sync ran", out.stdout)
        self.assertIn("==> 80-starter-tests: skipped (docs-only change)", out.stdout)
        self.assertNotIn("80-starter-tests ran", out.stdout)


if __name__ == "__main__":
    unittest.main()
