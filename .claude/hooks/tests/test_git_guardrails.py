"""git_guardrails.py, run as Claude Code runs it: Bash tool-call JSON on stdin.

The sandbox's main checkout `repo` is on main, with local branches XX-1, XX-2 and
other at main's root commit (prefix XX from .claude/starter.json)."""
import contextlib
import io
import json
import os
import sys
import time
import unittest
from unittest import mock

from gitsandbox import HERE, GitSandbox, HookCase

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import git_guardrails  # noqa: E402

HOOK = HERE.parent / "git_guardrails.py"


class Guardrails(HookCase):
    HOOK = HOOK

    def setUp(self):
        self.s = GitSandbox()
        self.addCleanup(self.s.close)
        for b in ("XX-1", "XX-2", "other"):
            self.s.branch(b)

    def on(self, branch):
        self.s.git("checkout", "--quiet", branch)


class CommitsOnMain(Guardrails):
    def test_commit_makers_on_main_are_blocked(self):
        for command in ("git commit -m x", "git merge other", "git pull",
                        "git cherry-pick abc", "git revert HEAD", "git am x.patch",
                        "git -C . commit -m x", "FOO=1 git commit -m x",
                        "echo hi && git commit -m x"):
            with self.subTest(command):
                self.blocked(command, "while on main")

    def test_off_main_they_go_through(self):
        self.on("XX-1")
        for command in ("git commit -m x", "git merge other", "git pull"):
            with self.subTest(command):
                self.allowed(command)

    def test_a_cd_into_a_worktree_moves_the_commit_off_main(self):
        wt = self.s.worktree("XX-2")
        self.allowed(f"cd {wt} && git commit -m x")
        self.blocked(f"(cd {wt}) && git commit -m x", "while on main")
        self.blocked(f"cd {wt} | true; git commit -m x", "while on main")
        self.blocked(f"cd {wt} || true; git commit -m x", "while on main")

    def test_from_a_worktree_dash_c_the_main_checkout_is_blocked(self):
        wt = self.s.worktree("XX-2")
        # as_posix: in a shell command a Windows path's backslashes are escapes
        self.blocked(f"git -C {self.s.repo.as_posix()} commit -m x", "while on main",
                     cwd=wt)

    def test_ff_only_passes_only_when_it_is_the_last_ff_flag(self):
        for command in ("git merge --ff-only origin/main", "git pull --ff-only",
                        "git merge --no-ff --ff-only origin/main",
                        "git pull --ff --ff-only origin main", "git merge --abort"):
            with self.subTest(command):
                self.allowed(command)
        for command in ("git merge --ff-only --no-ff origin/main",
                        "git pull --ff-only --ff", "git merge --ff origin/main",
                        "git merge origin/main -- --ff-only"):
            with self.subTest(command):
                self.blocked(command, "while on main")

    def test_a_heredoc_body_is_text_not_a_command(self):
        self.allowed("cat <<'EOF' > notes.txt\ngit commit -m x\ngit push --force\nEOF")
        self.blocked("cat <<EOF\nhi\nEOF\ngit commit -m x", "while on main")


class RootCommit(Guardrails):
    def test_the_root_commit_of_a_new_repo_goes_through(self):
        fresh = self.s.root / "fresh"
        fresh.mkdir()
        self.s.git("init", "--quiet", "-b", "main", cwd=fresh)
        self.allowed("git commit -m start", cwd=fresh)
        self.blocked("git merge other", "while on main", cwd=fresh)


class ForcePush(Guardrails):
    def test_force_pushes_are_blocked(self):
        self.on("other")
        for command in ("git push --force", "git push -f origin other",
                        "git push --force-with-lease", "git push origin +other",
                        "git push --force-with-lease=other origin other",
                        "git push -uf origin other"):
            with self.subTest(command):
                self.blocked(command, "never force-push")

    def test_a_plain_push_goes_through(self):
        self.on("other")
        self.allowed("git push -u origin other")


class SkippingTheCheck(Guardrails):
    def setUp(self):
        super().setUp()
        self.on("XX-1")

    def test_no_verify_is_blocked_on_any_branch(self):
        for command in ("git commit --no-verify -m x", "git commit -n -m x",
                        "git commit -anm x", "git commit --no-veri -m x",
                        "git -c core.hooksPath=/dev/null commit -m x",
                        "git commit --verify --no-verify -m x"):
            with self.subTest(command):
                self.blocked(command, "skips the pre-commit")

    def test_unrelated_n_or_a_later_verify_goes_through(self):
        for command in ("git commit -m -n", "git commit -m x -- -n",
                        "git commit --no-verify --verify -m x", "git push --no-verify",
                        "git commit -m 'skip --no-verify'"):
            with self.subTest(command):
                self.allowed(command)


class Rebase(Guardrails):
    def setUp(self):
        super().setUp()
        self.s.land_on_origin("upstream")
        self.s.git("fetch", "--quiet", "origin")
        self.wt = self.s.worktree("XX-3", start="main")
        self.s.commit("pushed work", {"a.txt": "a"}, cwd=self.wt)
        self.s.git("push", "--quiet", "-u", "origin", "XX-3", cwd=self.wt)

    def test_rebasing_pushed_commits_is_blocked(self):
        for command in ("git rebase origin/main", "git rebase -i HEAD~1",
                        "git rebase --root", "git rebase origin/main XX-3",
                        "git rebase --onto origin/main main"):
            with self.subTest(command):
                self.blocked(command, "already pushed", cwd=self.wt)

    def test_rebasing_only_unpushed_commits_goes_through(self):
        self.s.commit("local", {"b.txt": "b"}, cwd=self.wt)
        self.allowed("git rebase -i HEAD~1", cwd=self.wt)
        self.allowed("git rebase", cwd=self.wt)  # onto its own upstream

    def test_rebase_control_commands_go_through(self):
        for command in ("git rebase --abort", "git rebase --continue"):
            with self.subTest(command):
                self.allowed(command, cwd=self.wt)

    def test_pull_rebase_onto_another_branch_is_blocked(self):
        self.blocked("git pull --rebase origin main", "already pushed", cwd=self.wt)
        self.blocked("git pull -r origin main", "already pushed", cwd=self.wt)
        self.allowed("git pull --rebase --no-rebase origin main", cwd=self.wt)
        self.allowed("git pull --rebase", cwd=self.wt)
        self.allowed("git pull origin main", cwd=self.wt)


class FinishedBranches(Guardrails):
    def test_push_of_a_branch_whose_pr_merged_is_blocked(self):
        self.s.set_gh(prs=[self.s.pr(9, "XX-1", state="MERGED")])
        self.blocked("git push origin XX-1", "XX-1 is finished", "PR #9 has merged")
        self.on("XX-1")
        self.blocked("git push", "XX-1 is finished")
        self.blocked("git push origin HEAD", "XX-1 is finished")
        self.blocked("git push --all", "XX-1 is finished")

    def test_push_with_an_open_pr_or_none_goes_through(self):
        self.s.set_gh(prs=[self.s.pr(9, "XX-1")])
        self.assertEqual(self.allowed("git push origin XX-1 XX-2").stdout, "")

    def test_push_of_a_ticket_whose_issue_is_closed_is_blocked(self):
        self.s.set_gh(issues={"1": {"state": "CLOSED", "parent": 7}})
        self.blocked("git push origin XX-1", "issue #1 is closed", "reopen #1")

    def test_a_closed_issue_without_a_parent_leaves_the_pr_to_decide(self):
        self.s.set_gh(issues={"1": {"state": "CLOSED"}})
        self.allowed("git push origin XX-1")

    def test_push_of_a_review_branch_of_a_merged_spec_is_blocked(self):
        self.s.branch("XX-7-review")
        self.s.set_gh(prs=[self.s.pr(4, "XX-7", state="MERGED")])
        self.blocked("git push origin XX-7-review", "XX-7's PR #4 has merged")

    def test_other_branches_and_deletes_never_run_gh(self):
        self.allowed("git push origin other")
        self.allowed("git push origin --delete XX-1")
        self.allowed("git push --tags")
        self.assertEqual(self.s.gh_calls(), [])

    def test_a_failed_lookup_lets_the_push_through_with_a_note(self):
        self.s.set_gh(fail=["pr list"])
        out = self.allowed("git push origin XX-1")
        self.assertIn("couldn't check whether XX-1 is finished",
                      json.loads(out.stdout)["systemMessage"])

    def test_a_hanging_gh_is_cut_off_at_the_deadline(self):
        self.s.set_gh(hang=["pr list"])
        out = self.allowed("git push origin XX-1")
        self.assertLess(out.seconds, 10)
        self.assertIn("couldn't check", out.stdout)

    def test_a_local_tracker_never_looks_up_issues(self):
        settings = self.s.repo / ".claude" / "starter.json"
        settings.write_text(json.dumps({"prefix": "XX", "tracker": "local"}))
        self.allowed("git push origin XX-1")
        self.assertFalse(any(c[:2] == ["issue", "view"] for c in self.s.gh_calls()))


class GhPrMerge(Guardrails):
    def test_merging_a_pr_into_main_is_blocked(self):
        self.s.set_gh(prs=[self.s.pr(12, "XX-1")])
        for command in ("gh pr merge 12 --squash", "gh pr merge --auto --squash 12",
                        "gh pr merge XX-1", "gh -R example/repo pr merge 12",
                        "GH_DEBUG=1 gh pr merge 12 -t subject"):
            with self.subTest(command):
                self.blocked(command, "scripts/merge-pr 12")

    def test_with_no_selector_it_reads_the_current_branch_pr(self):
        self.s.set_gh(prs=[self.s.pr(12, "XX-1")])
        self.on("XX-1")
        self.blocked("gh pr merge --squash", "scripts/merge-pr 12")

    def test_merging_into_another_branch_goes_through(self):
        self.s.set_gh(prs=[self.s.pr(12, "XX-1", base="XX-7")])
        self.allowed("gh pr merge 12 --squash")

    def test_when_gh_cannot_say_it_blocks(self):
        self.s.set_gh(fail=["pr view"])
        self.blocked("gh pr merge 12", "can't be checked")

    def test_disabling_auto_merge_and_other_gh_commands_go_through(self):
        self.s.set_gh(prs=[self.s.pr(12, "XX-1")])
        for command in ("gh pr merge 12 --disable-auto", "gh pr view 12",
                        "gh api repos/o/r/pulls/12/merge"):
            with self.subTest(command):
                self.allowed(command)

    def test_merging_through_gh_api_is_blocked(self):
        self.blocked("gh api --method PUT repos/o/r/pulls/12/merge", "scripts/merge-pr")
        self.blocked("gh api -X PUT repos/{owner}/{repo}/pulls/12/merge -f x=y",
                     "scripts/merge-pr")


class DoubledWorktreePath(Guardrails):
    """#74: every worktree lives directly under the main checkout's .claude/worktrees/,
    so a Write or Edit into a worktree's own .claude/worktrees/ makes a stray folder."""

    def edits(self, path):
        """The tool_input of a Write and of an Edit to path."""
        return (("Write", {"file_path": path, "content": "x"}),
                ("Edit", {"file_path": path, "old_string": "a", "new_string": "b"}))

    def test_a_doubled_worktree_path_is_blocked_whatever_the_names(self):
        for second in ("XX-1", "XX-2"):
            path = f"{self.s.repo}/.claude/worktrees/XX-1/.claude/worktrees/{second}/a.txt"
            for tool, tool_input in self.edits(path):
                with self.subTest(tool=tool, second=second):
                    self.blocked(None, path, tool=tool, tool_input=tool_input)

    def test_backslash_paths_are_matched_too(self):
        doubled = r"C:\repo\.claude\worktrees\XX-1\.claude\worktrees\XX-1\a.txt"
        single = r"C:\repo\.claude\worktrees\XX-1\a.txt"
        for tool, tool_input in self.edits(doubled):
            with self.subTest(tool):
                self.blocked(None, doubled, tool=tool, tool_input=tool_input)
        for tool, tool_input in self.edits(single):
            with self.subTest(tool):
                self.allowed(None, tool=tool, tool_input=tool_input)

    def test_a_single_worktree_path_or_none_goes_through(self):
        for path in (f"{self.s.repo}/.claude/worktrees/XX-1/a.txt", f"{self.s.repo}/a.txt"):
            for tool, tool_input in self.edits(path):
                with self.subTest(tool=tool, path=path):
                    self.allowed(None, tool=tool, tool_input=tool_input)


class HookInput(Guardrails):
    """#172 review items 2 and 3: a call the hook can't read in time is refused, a
    malformed one is nothing to check, and an error in the check is reported."""

    def test_a_command_line_over_the_limit_is_refused_fast_naming_the_fix(self):
        start = time.monotonic()
        out = self.blocked("gh issue comment 1 --body '" + "x" * 1000000 + "'",
                           "1,000,028 characters", "--body-file")
        self.assertLess(time.monotonic() - start, 5.0)
        self.assertNotIn("Traceback", out.stderr)

    def test_the_refusals_fix_as_worded_passes(self):
        self.allowed("gh issue comment 1 --body-file body.md")

    def test_malformed_input_is_nothing_to_check(self):
        for payload in ("not json", "[]",
                        '{"tool_name": "Bash", "tool_input": "git push --force"}',
                        '{"tool_name": "Bash", "tool_input": {"command": ["git"]}}',
                        '{"tool_name": "Write", "tool_input": {"file_path": 5}}'):
            with self.subTest(payload):
                out = self.s.run([HOOK], input=payload, timeout=20)
                self.assertEqual((out.returncode, out.stdout, out.stderr), (0, "", ""))

    def test_an_error_in_the_check_is_reported_and_lets_the_call_through(self):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"},
                              "cwd": str(self.s.repo)})
        stdout = io.StringIO()
        with mock.patch.object(git_guardrails, "check_command",
                               side_effect=RuntimeError("boom")), \
                mock.patch("sys.stdin", io.StringIO(payload)), \
                contextlib.redirect_stdout(stdout):
            git_guardrails.main()
        note = json.loads(stdout.getvalue())["systemMessage"]
        self.assertIn("git_guardrails", note)
        self.assertIn("RuntimeError: boom", note)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    unittest.main()
