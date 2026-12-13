#!/usr/bin/env python3
"""PreToolUse hook. On Bash it enforces the Branch rules in
docs/agents/issue-tracker.md; on Write and Edit it blocks only the doubled worktree
path, a separate rule.

A Write or Edit is blocked (exit 2, the reason on stderr) when its file_path holds
`.claude/worktrees/` twice, with `/` or `\\` as the separator, whatever the names
after each: every worktree lives directly under the main checkout's
.claude/worktrees/, so that path makes a stray folder inside a worktree. Any other
Write or Edit passes.

A Bash command is blocked (exit 2, the reason on stderr) for:
- commit-creating git commands while the target checkout is on main: commit, merge,
  pull, cherry-pick, revert and am. A merge or pull whose last of --ff, --no-ff and
  --ff-only is --ff-only only fast-forwards, so it passes (git obeys the last one);
  so does any of them with --abort;
- force-pushes (--force, -f, --force-with-lease, or a +refspec);
- a rebase that would rewrite commits already on a remote: `git rebase` whose
  rewritten range (<upstream>..<branch>, or the whole branch with --root) holds a
  commit some remote-tracking ref has, and `git pull --rebase <remote> <branch>` the
  same way; --abort, --continue and the like pass;
- a commit that skips the pre-commit scripts/check: `git commit` with --no-verify or
  -n (also bundled, like -an) unless a later --verify undoes it, or with
  `-c core.hooksPath=...`. `git push --no-verify` passes;
- a push to a finished <PREFIX>-* branch (workflow.assess()), which would re-create a
  branch whose commits never reach main. The branches a push sends are its refspecs'
  destinations, every local branch for --all/--branches/--mirror, or the current
  branch for a push with no refspec. Their `gh` lookups run at once, sharing
  GH_TIMEOUT seconds; one the decision needs that fails lets the push through with
  a note;
- `gh pr merge` on a PR whose base is main (read with `gh pr view --json
  baseRefName`; when that can't be read, it blocks too), and `gh api --method PUT
  .../pulls/<n>/merge`: scripts/merge-pr is the only way into main (ADR 0003).
  `gh pr merge --disable-auto` passes.

The target checkout of each command is the Bash call's cwd, moved by any `cd` the
shell would still be in: a `cd` carries across `&&` and `;`, ends with its `( … )`,
and doesn't carry across `|` or `&`. After `cd x || …` later commands are checked
against both directories. Heredoc bodies are text, not commands.

Notes on an allowed call go out as a JSON systemMessage on stdout.
"""
import json
import os
import re
import shlex
import sys

sys.dont_write_bytecode = True
import workflow  # noqa: E402  (this directory, beside the hook)
from workflow import MAIN, RULES  # noqa: E402

COMMITTING = {"commit", "merge", "pull", "cherry-pick", "revert", "am"}
FAST_FORWARDING = {"merge", "pull"}
FF_OPTIONS = {"--ff", "--no-ff", "--ff-only"}
# `<<EOF`, `<<-EOF`, `<< 'EOF'`, `<<"EOF"`, but not a `<<<` here-string
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)\s*(['\"]?)([A-Za-z_][\w.-]*)\2")
# .claude/worktrees/ twice in one path, either separator (Windows passes backslashes)
DOUBLED_WORKTREE = re.compile(r"\.claude[/\\]worktrees[/\\].*\.claude[/\\]worktrees[/\\]")
GLOBAL_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
PUSH_WITH_VALUE = {"--repo", "-o", "--push-option", "--receive-pack", "--exec"}
ALL_BRANCHES = {"--all", "--branches", "--mirror"}
GH_TIMEOUT = 4  # seconds, for all of one command's gh lookups together
COMMIT_SHORT_WITH_VALUE = set("mFCct")
COMMIT_SHORT_ATTACHED = set("Su")
COMMIT_WITH_VALUE = {
    "--message", "--file", "--reuse-message", "--reedit-message", "--fixup", "--squash",
    "--author", "--date", "--template", "--cleanup", "--trailer", "--pathspec-from-file",
}
REBASE_CONTROL = {"--abort", "--continue", "--skip", "--quit", "--edit-todo",
                  "--show-current-patch"}
REBASE_WITH_VALUE = {"--onto", "-s", "--strategy", "-X", "--strategy-option", "-x",
                     "--exec"}
PULL_WITH_VALUE = {"-s", "--strategy", "-X", "--strategy-option", "--depth",
                   "--deepen", "--shallow-since", "--shallow-exclude", "-j", "--jobs",
                   "--upload-pack", "-o", "--server-option"}
GH_MERGE_WITH_VALUE = {"-b", "--body", "-F", "--body-file", "-t", "--subject", "-A",
                       "--author-email", "--match-head-commit"}


def block(reason):
    print(f"BLOCKED ({RULES}): {reason}", file=sys.stderr)
    sys.exit(2)


# --- parsing the command ---------------------------------------------------------

def strip_heredocs(command):
    """command without the bodies of its heredocs."""
    kept, waiting = [], []
    for line in command.split("\n"):
        if waiting:
            tabs, delimiter = waiting[0]
            if (line.lstrip("\t") if tabs else line) == delimiter:
                waiting.pop(0)
            continue
        kept.append(line)
        waiting.extend((m.group(1) == "-", m.group(3)) for m in HEREDOC.finditer(line))
    return "\n".join(kept)


def operators(token):
    i = 0
    while i < len(token):
        if token[i:i + 2] in ("&&", "||"):
            yield token[i:i + 2]
            i += 2
        else:
            yield token[i]
            i += 1


def parse(command):
    """The command as argvs and operators, or [] when its quoting can't be parsed."""
    lexer = shlex.shlex(strip_heredocs(command).replace("\n", " ; "), posix=True,
                        punctuation_chars=True)
    lexer.whitespace_split = True
    items, current = [], []
    try:
        for token in lexer:
            if set(token) <= set("&|;()"):
                if current:
                    items.append(current)
                current = []
                items.extend(operators(token))
            else:
                current.append(token)
    except ValueError:
        return []  # unparseable quoting; let it through
    if current:
        items.append(current)
    return items


# --- push ------------------------------------------------------------------------

def is_force_push(args):
    for arg in args:
        if arg in ("--force", "--force-with-lease") or arg.startswith("--force-with-lease="):
            return True
        if arg.startswith("-") and not arg.startswith("--") and "f" in arg[1:]:
            return True
        if arg.startswith("+") and len(arg) > 1:
            return True
    return False


def local_branches(directory):
    code, out, _ = workflow.git(directory, "for-each-ref", "--format=%(refname:short)",
                                "refs/heads/", timeout=5)
    return out.split() if code == 0 else []


def pushed_branches(args, directory):
    """The branch names a `git push` with these arguments sends."""
    options = args[:args.index("--")] if "--" in args else args
    if "--delete" in options or "-d" in options:
        return []  # deleting remote branches can't re-create one
    tags_only = "--tags" in options
    positional = []
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            positional.extend(args[i + 1:])
            break
        if arg in ALL_BRANCHES:
            return local_branches(directory)
        if arg.startswith("-"):
            i += 2 if arg in PUSH_WITH_VALUE else 1
            continue
        positional.append(arg)
        i += 1
    refspecs = positional[1:]
    if not refspecs and tags_only:
        return []
    if not refspecs:
        current = workflow.branch_of(directory)
        return [current] if current else []
    branches = []
    for spec in refspecs:
        src, _, dst = spec.lstrip("+").partition(":")
        name = dst or src
        if not name:
            continue
        if name == "HEAD":
            name = workflow.branch_of(directory)
        branches.append(name[len("refs/heads/"):] if name.startswith("refs/heads/") else name)
    return branches


def block_reason(branch, why, reopen=None):
    return (f"{branch} is finished: {why}. A push would re-create a branch whose commits "
            f"would never reach {MAIN}. Open a new issue and cut a fresh branch for it "
            "instead" + (f" (or reopen #{reopen} if its work isn't done)" if reopen else "")
            + ".")


def check_push_targets(args, directory, notes):
    settings = workflow.config(directory)
    prefix = settings.get("prefix")
    issues = settings.get("tracker") != "local"
    guarded = [b for b in dict.fromkeys(pushed_branches(args, directory))
               if workflow.guarded(prefix, b)]
    if not guarded:
        return
    wanted = {(b, name): argv for b in guarded
              for name, argv in workflow.lookups(prefix, b, issues).items()}
    answers = workflow.look_up(directory, wanted, GH_TIMEOUT)
    unchecked, blocked = [], None
    for branch in guarded:
        mine = {name: a for (b, name), a in answers.items() if b == branch}
        try:
            done = workflow.assess(prefix, branch, mine)
        except workflow.Unknown:
            unchecked.append(branch)
            continue
        if isinstance(done, workflow.Finished):
            blocked = blocked or block_reason(branch, done.why, done.reopen)
    if blocked:
        block(blocked)
    if unchecked:
        notes.append(
            f"git_guardrails couldn't check whether {', '.join(unchecked)} "
            f"{'is' if len(unchecked) == 1 else 'are'} finished (gh failed or timed "
            "out); allowing the push.")


# --- commit / merge / rebase -----------------------------------------------------

def only_fast_forwards(sub, args):
    """Whether `git <sub> <args>` can only fast-forward: --ff-only is the last of
    --ff, --no-ff and --ff-only (git obeys the last one)."""
    if sub not in FAST_FORWARDING:
        return False
    options = args[:args.index("--")] if "--" in args else args
    chosen = [arg for arg in options if arg in FF_OPTIONS]
    return bool(chosen) and chosen[-1] == "--ff-only"


def abbreviates(arg, option, shortest):
    return len(arg) >= len(shortest) and option.startswith(arg)


def skips_hooks(args):
    """Whether `git commit <args>` skips the pre-commit hook: the last of -n, --no-verify
    and --verify, read as git reads them, is not --verify."""
    skips = False
    i = 0
    while i < len(args):
        arg = args[i]
        i += 1
        if arg == "--":
            break
        if arg.startswith("--"):
            if abbreviates(arg, "--no-verify", "--no-veri"):
                skips = True
            elif abbreviates(arg, "--verify", "--veri"):
                skips = False
            elif arg in COMMIT_WITH_VALUE:
                i += 1
            continue
        if not arg.startswith("-") or arg == "-":
            continue
        for j, flag in enumerate(arg[1:], start=1):
            if flag == "n":
                skips = True
            if flag in COMMIT_SHORT_ATTACHED:
                break
            if flag in COMMIT_SHORT_WITH_VALUE:
                if j == len(arg) - 1:
                    i += 1
                break
    return skips


def positionals(args, with_value):
    """args that aren't options or option values, up to --, plus those after it."""
    found, i = [], 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            found.extend(args[i + 1:])
            break
        if arg.startswith("-"):
            i += 2 if arg in with_value else 1
            continue
        found.append(arg)
        i += 1
    return found


def rewrites_pushed(directory, upstream, branch):
    """Whether rebasing branch onto upstream (None: --root) rewrites a commit that a
    remote-tracking ref holds. False when git can't tell (git will fail anyway)."""
    rng = [f"refs/heads/{branch}"] + ([f"^{upstream}"] if upstream else [])
    code, every, _ = workflow.git(directory, "rev-list", "--count", *rng, timeout=5)
    code2, unpushed, _ = workflow.git(directory, "rev-list", "--count", *rng,
                                      "--not", "--remotes", timeout=5)
    if code != 0 or code2 != 0:
        return False
    return every.strip() != unpushed.strip()


def check_rebase(args, directory):
    if REBASE_CONTROL & set(args):
        return
    root = "--root" in args
    found = positionals(args, REBASE_WITH_VALUE)
    branch = found[1] if len(found) > 1 else workflow.branch_of(directory)
    if not branch:
        return  # detached: nothing pushed is rewritten under a name
    upstream = None if root else (found[0] if found else f"{branch}@{{upstream}}")
    if rewrites_pushed(directory, upstream, branch):
        block(f"'git rebase' would rewrite commits of {branch} that are already pushed, "
              f"and only a force-push could publish them. Merge the newer tip into "
              f"{branch} instead.")


def pull_rebases(args):
    rebase = False
    for arg in args:
        if arg in ("--rebase", "-r") or (arg.startswith("--rebase=")
                                         and arg != "--rebase=false"):
            rebase = True
        elif arg in ("--no-rebase", "--rebase=false"):
            rebase = False
    return rebase


def check_pull_rebase(args, directory):
    if not pull_rebases(args):
        return
    found = positionals(args, PULL_WITH_VALUE)
    if len(found) < 2:
        return  # its own upstream: rewrites only unpushed commits
    remote, ref = found[0], found[1].partition(":")[0]
    branch = workflow.branch_of(directory)
    if not branch:
        return
    upstream = f"refs/remotes/{remote}/{ref}"
    if workflow.git(directory, "rev-parse", "--verify", "--quiet", upstream)[0] != 0:
        return
    if rewrites_pushed(directory, upstream, branch):
        block(f"'git pull --rebase {remote} {ref}' would rewrite commits of {branch} "
              f"that are already pushed. Use 'git pull --no-rebase {remote} {ref}' "
              "(a merge) instead.")


def check_git(argv, directory, notes):
    i = 1
    hooks_off = False
    while i < len(argv) and argv[i].startswith("-"):
        if argv[i] == "-C" and i + 1 < len(argv):
            directory = os.path.join(directory, os.path.expanduser(argv[i + 1]))
        if argv[i] == "-c" and i + 1 < len(argv) and \
                argv[i + 1].lower().startswith("core.hookspath"):
            hooks_off = True
        i += 2 if argv[i] in GLOBAL_WITH_VALUE else 1
    if i >= len(argv):
        return
    sub, args = argv[i], argv[i + 1:]

    if sub == "push":
        if is_force_push(args):
            block("never force-push; merge the newer tip into your branch instead.")
        check_push_targets(args, directory, notes)
    if (sub in COMMITTING and "--abort" not in args
            and not only_fast_forwards(sub, args)
            and workflow.branch_of(directory) == MAIN
            and not (sub == "commit" and unborn(directory))):
        block(f"'git {sub}' while on {MAIN}. Nothing is committed directly to {MAIN}; "
              "work on a <PREFIX>-<issue#> branch in .claude/worktrees/<branch>, and "
              f"bring {MAIN} up to date with 'git merge --ff-only' or scripts/merge-pr.")
    if sub == "commit" and (skips_hooks(args) or hooks_off):
        block("this commit skips the pre-commit scripts/check (--no-verify, -n or "
              "core.hooksPath). Run scripts/check, fix what it reports, and commit "
              "without it.")
    if sub == "rebase":
        check_rebase(args, directory)
    if sub == "pull":
        check_pull_rebase(args, directory)


# --- gh --------------------------------------------------------------------------

def check_gh(argv, directory):
    repo, rest = None, []
    args = argv[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg in ("-R", "--repo") and i + 1 < len(args):
            repo = args[i + 1]
            i += 2
            continue
        if arg.startswith("--repo="):
            repo = arg.split("=", 1)[1]
        else:
            rest.append(arg)
        i += 1
    if rest[:1] == ["api"]:
        method = next((rest[k + 1] for k, a in enumerate(rest[:-1])
                       if a in ("-X", "--method")), "")
        method = method or next((a.split("=", 1)[1] for a in rest
                                 if a.startswith("--method=")), "")
        if method.upper() == "PUT" and any(re.search(r"pulls/[^/\s]+/merge\b", a)
                                           for a in rest[1:]):
            block(f"'gh api' merging a PR goes around scripts/merge-pr, the only way into "
                  f"{MAIN} (docs/adr/0003).")
        return
    if rest[:2] != ["pr", "merge"]:
        return
    args = rest[2:]
    if "--disable-auto" in args:
        return
    found = positionals(args, GH_MERGE_WITH_VALUE)
    view = ["pr", "view", *found[:1], *(["-R", repo] if repo else []),
            "--json", "number,baseRefName"]
    answer = workflow.look_up(directory, {"pr": view}, GH_TIMEOUT)["pr"]
    if isinstance(answer, workflow.Failed):
        block(f"'gh pr merge' can't be checked: reading the PR's base branch "
              f"{answer.why}. Into {MAIN}, merge only with scripts/merge-pr <pr#> "
              "(docs/adr/0003).")
    if answer.get("baseRefName") == MAIN:
        n = answer.get("number")
        block(f"'gh pr merge' on PR #{n}, which targets {MAIN}. scripts/merge-pr {n} is "
              f"the only way into {MAIN} (docs/adr/0003), and only the user authorises "
              "a merge into it.")


# --- driver ----------------------------------------------------------------------

def check_command(command, directory, notes):
    items = parse(command)
    dirs = {directory}
    groups = []
    for i, item in enumerate(items):
        if item == "(":
            groups.append(dirs)
        elif item == ")":
            if groups:
                dirs = groups.pop()
        elif isinstance(item, list):
            argv = item
            while argv and "=" in argv[0] and not argv[0].startswith("-"):
                argv = argv[1:]  # leading env assignments, like FOO=bar git ...
            if not argv:
                continue
            if argv[0] == "cd" and len(argv) > 1:
                moved = {os.path.join(d, os.path.expanduser(argv[1])) for d in dirs}
                after = items[i + 1] if i + 1 < len(items) else None
                if after in (None, "&&", ";", ")"):
                    dirs = moved
                elif after == "||":
                    dirs = dirs | moved
            elif os.path.basename(argv[0]) == "git":
                for d in sorted(dirs):
                    check_git(argv, d, notes)
            elif os.path.basename(argv[0]) == "gh":
                for d in sorted(dirs):
                    check_gh(argv, d)


def unborn(directory):
    """True before the root commit: main has no commit yet, so no PR can carry the first one."""
    code, _, _ = workflow.git(directory, "rev-parse", "--verify", "--quiet", "HEAD")
    return code not in (0, None)


def check_file_path(path):
    if DOUBLED_WORKTREE.search(path):
        block(f"{path} is inside a worktree's own .claude/worktrees/; every worktree "
              "lives directly under the main checkout's .claude/worktrees/, so write to "
              "the single path")


def main():
    data = json.load(sys.stdin)
    if data.get("tool_name") in ("Write", "Edit"):
        check_file_path((data.get("tool_input") or {}).get("file_path") or "")
        return
    command = (data.get("tool_input") or {}).get("command") or ""
    notes = []
    check_command(command, data.get("cwd") or os.getcwd(), notes)
    if notes:
        print(json.dumps({"systemMessage": " ".join(dict.fromkeys(notes))}))


if __name__ == "__main__":
    main()
