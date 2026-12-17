"""Helpers the Python check steps share. Imported, never run: it lives outside
check.d because scripts/check runs every file there.

A step imports it by a path from its own file, so the same import works under
template/code/scripts/ and in a project's scripts/:

    sys.dont_write_bytecode = True  # no __pycache__ beside scripts/lib/*.py
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "..", "lib"))
    from check_step import git_top, read_settings  # noqa: E402

A step's settings are the project's own file .claude/checks/<step>.json at the
top of the checkout: one JSON object, each key a setting. The step names every
key and its default; the file overrides any of them, and Settings.given
names the keys it set.

The helpers, each documented where it is defined:

- the checkout and its files: git_top, git_paths, tracked, python_files,
  python_target, python_file, managed (the Starter manifest's managed list),
  added_lines (the lines added since a ref);
- reading: read_text, read_json_object, numbered_lines (a text's lines
  numbered as git numbers them), fenced (each line with the fence it is in),
  prose (those lines outside fenced code blocks), unclosed_fence (a fence
  that never closes), the compiled Markdown patterns QUOTED (a line's blockquote
  markers), CODE_SPAN and ATX_HEADING, and LIST_MARKER, a pattern string
  for a step to start its own regex with;
- settings: read_settings (returning Settings), fail_settings, json_kind,
  fits, allowed, squeeze.

A helper a step needs and this module lacks is added here, public, and to this
list."""
import json
import os
import re
import subprocess
import sys

SETTINGS = os.path.join(".claude", "checks")
MANIFEST = ".claude/starter.json"
# A first line that runs python: `#!/usr/bin/env python3`, `#!/usr/bin/python`.
PYTHON_SHEBANG = re.compile(rb"#!.*\bpython")
# A blockquote's markers, left off a line before a fence is looked for.
QUOTED = re.compile(r"(?: {0,3}> ?)+")
# A fence's opening (CommonMark): 3+ backticks (none after them on the line)
# or 3+ tildes, indented 0-3 spaces.
FENCE_OPEN = re.compile(r" {0,3}(`{3,}(?!.*`)|~{3,})")
# Markdown a step reads by line. An inline code span: group 2 is its text,
# between runs of the same number of backticks.
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
# An ATX heading line, whole: group 1 its #s (the level is their count), group
# 2 its text (None for a bare `##`), a closing run of #s left out.
ATX_HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*")
# A list item's marker (`- `, `* `, `+ `, `1. `, `1) `), at any indent: a
# pattern to start a step's own regex with, the item's text after it.
LIST_MARKER = r"\s*(?:[-*+]|\d{1,9}[.)])\s+"


def git_top():
    """The top of the git checkout the step runs in, or None (having said why
    on stderr) outside one."""
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, encoding="utf-8")
    if top.returncode != 0:
        print(top.stderr, end="", file=sys.stderr)
        return None
    return top.stdout.strip()


def git_paths(root, command, *args):
    """The NUL-separated fields of `git -C root <command> -z <args>`: each path
    byte-for-byte as git stores it, decoded with surrogateescape (never quoted,
    never split on a space), so os functions given one reach the same file.
    Exits 2, saying why, when git fails."""
    listed = subprocess.run(["git", "-C", str(root), command, "-z", *args],
                            capture_output=True)
    if listed.returncode != 0:
        print(f"git {command} failed: "
              + listed.stderr.decode("utf-8", "replace").strip(), file=sys.stderr)
        sys.exit(2)
    return [p for p in listed.stdout.decode("utf-8", "surrogateescape").split("\0") if p]


def tracked(root, *pathspec, untracked=False):
    """The files git tracks under root (limited to `pathspec` when given), as
    paths from root (git_paths); with `untracked`, the untracked files that
    aren't ignored too. Exits 2, saying why, when git ls-files fails."""
    others = ["--others", "--exclude-standard"] if untracked else []
    return git_paths(root, "ls-files", "--cached", *others, "--", *pathspec)


def added_lines(root, ref, *pathspec):
    """The lines added since `ref`: {path: [(line, text), ...]} for each
    tracked file under root (limited to `pathspec` when given) whose
    working-tree copy differs from the merge-base of `ref` and HEAD, `line`
    counted from 1 in the working-tree copy and `text` without its line ending
    (a symlink's one line is its target). A renamed file gives only the lines
    its rename changed (a file renamed from a path `pathspec` leaves out counts
    as all new); a deleted file or a submodule, none. Paths are from root, as
    tracked() gives them, read with -z (git_paths), never from the patch's
    headers. None, printing nothing, when `ref` or its merge-base with HEAD
    doesn't resolve (a shallow clone, no commit yet), so the caller says what
    that means for it; exits 2, saying why, when a later git command fails."""
    base = subprocess.run(["git", "-C", str(root), "merge-base", ref, "HEAD"],
                          capture_output=True)
    if base.returncode != 0:
        return None
    # Both commands list the same files in the same order; a deletion has no
    # added line, so it is left out of both, and so is a submodule, which
    # diff.submodule=log would print with no `diff ` header.
    options = ["--relative", "-M", "--diff-filter=d", "--ignore-submodules=all",
               base.stdout.decode("ascii").strip(), "--", *pathspec]
    fields = git_paths(root, "diff", "--name-status", *options)
    files = []  # (path, patches): a type change (file to symlink) prints two
    while fields:
        status, count = fields[0], 2 if fields[0].startswith("R") else 1
        files.append((fields[count], 2 if status == "T" else 1))
        fields = fields[count + 1:]
    diff = subprocess.run(["git", "-C", str(root), "diff", "--no-color", "--no-ext-diff",
                           "--no-textconv", "-U0", *options], capture_output=True)
    if diff.returncode != 0:
        print("git diff failed: " + diff.stderr.decode("utf-8", "replace").strip(),
              file=sys.stderr)
        sys.exit(2)
    patches = _patches(diff.stdout)
    if len(patches) != sum(n for _, n in files):
        print(f"git diff printed {len(patches)} patches for {len(files)} files",
              file=sys.stderr)
        sys.exit(2)
    found = {}
    for path, count in files:
        lines = [added for patch in patches[:count] for added in _added_in(patch)]
        patches = patches[count:]
        if lines:
            found[path] = lines
    return found


def _patches(diff):
    """The patches in `git diff` output (bytes), each a list of its lines,
    split where a line starts with `diff `."""
    patches = [[]]
    for line in diff.split(b"\n"):
        if line.startswith(b"diff "):
            patches.append([])
        patches[-1].append(line)
    return patches[1:]


def _added_in(patch):
    """(line, text) of each line one -U0 patch adds, `line` counted from its
    hunk's @@ header; the file headers before the first hunk are not lines."""
    n = None
    for line in patch:
        if line.startswith(b"@@ "):
            n = int(re.match(rb"@@ -\S+ \+(\d+)", line).group(1))
        elif n is not None and line.startswith(b"+"):
            yield n, line[1:].rstrip(b"\r").decode("utf-8", "replace")
            n += 1


def python_file(path):
    """Whether the file at path is Python: it ends in .py, or its first line
    (read as bytes, so a binary file is never decoded) is a `#!` naming python.
    False for a file that isn't on disk or can't be opened."""
    if not os.path.isfile(path):
        return False
    if path.endswith(".py"):
        return True
    try:
        with open(path, "rb") as f:
            return bool(PYTHON_SHEBANG.match(f.readline(256)))
    except OSError:
        return False


def python_files(root, folders, exclude=()):
    """The tracked files under `folders` (paths from root) that python_target
    takes, as paths from root: those that end in .py or whose first line is a
    `#!` naming python, under no folder named in `exclude` (".agents"). The
    first line is read as bytes, so a binary file is never decoded; a file
    that isn't on disk or can't be opened (deleted and not yet staged, a
    symlink to a folder) is left out."""
    return [path for path in tracked(root, *folders)
            if python_target(root, path, exclude)]


def python_target(root, path, exclude=()):
    """Whether the file at path (from root, as git lists it) is one python_files
    checks once it is listed: under no folder named in `exclude`, and Python
    (python_file). The one per-path rule of python_files and of a step given
    paths of its own."""
    skip = {name.strip("/") for name in exclude}
    return (not skip.intersection(path.split("/")[:-1])
            and python_file(os.path.join(root, path)))


def read_text(path, skip_undecodable=False, name=None):
    """path's text, decoded as UTF-8 with any byte-order mark dropped. Exits 2,
    naming the file (as `name`, path when None: a step reading root / rel
    names it rel), when it can't be read or isn't UTF-8; with
    `skip_undecodable`, a file that isn't UTF-8 gives None instead."""
    name = path if name is None else name
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as error:
        print(f"{name}: can't be read: {error.strerror or error}", file=sys.stderr)
        sys.exit(2)
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        if skip_undecodable:
            return None
        print(f"{name}: not UTF-8 ({error.reason} at byte {error.start})", file=sys.stderr)
        sys.exit(2)


def read_json_object(path, name=None):
    """The JSON object in path, read with read_text. Exits 2, naming the file
    (as `name`, path when None, as read_text does), when it can't be read,
    isn't UTF-8, isn't valid JSON or holds something other than one object."""
    name = path if name is None else name
    try:
        value = json.loads(read_text(path, name=name))
    except ValueError as error:
        print(f"{name}: not valid JSON ({error})", file=sys.stderr)
        sys.exit(2)
    if not isinstance(value, dict):
        print(f"{name}: must be a JSON object, not {json_kind(value)}", file=sys.stderr)
        sys.exit(2)
    return value


def managed(root):
    """The paths the Starter manifest (.claude/starter.json under root) lists
    as managed: files the project can't edit, since `starter update`
    overwrites them, so a step leaves them to be checked upstream. None
    without a manifest or a "managed" list. A manifest that can't be read,
    isn't UTF-8 or isn't one JSON object exits 2, naming it (read_json_object)."""
    path = os.path.join(root, MANIFEST)
    if not os.path.exists(path):
        return set()
    listed = read_json_object(path, name=MANIFEST).get("managed")
    return set(listed) if isinstance(listed, list) else set()


class Settings(dict):
    """A step's settings, each key to its value; `path` is the file they came
    from, as it is named in a failure (.claude/checks/<step>.json), and
    `given` the frozenset of keys that file set (empty without one), so a step
    can tell a key the file set from its default, even one set to the
    default's own value."""

    def __init__(self, values, path, given=frozenset()):
        super().__init__(values)
        self.path = path
        self.given = frozenset(given)


def fail_settings(path, problem):
    """Exit 2, naming the settings file and what is wrong with it."""
    print(f"{path}: {problem}", file=sys.stderr)
    sys.exit(2)


def json_kind(value):
    """The JSON name of value's type, for a failure message."""
    if isinstance(value, bool):
        return "true or false"
    return {str: "a string", int: "a whole number", float: "a number", list: "a list",
            dict: "an object"}.get(type(value), "null")


def fits(value, want):
    """Whether value is of the JSON kind of the default want: the same kind, or
    any number where want is a fraction (a whole-number default takes only a
    whole number)."""
    kind = json_kind(value)
    return kind == json_kind(want) or kind == "a whole number" and isinstance(want, float)


def read_settings(step, defaults, root=None):
    """The settings of `step` from .claude/checks/<step>.json under root (the
    top of the git checkout when None): `defaults` when the file is absent,
    and each key's default when the file leaves it out; `given` on the result
    names the keys the file set.

    Exits 2, naming the file by its path from root, when it can't be read
    as one JSON object (read_json_object), a key is not in `defaults`, a
    value's type differs from its default's (a whole-number default takes only
    a whole number), or a list's item differs in type from the first item of
    its default (a default empty list leaves its items to the step). When `defaults` has "allow",
    each of its entries must be an object with a string "value" and a string
    "reason" (allowed() reads the values)."""
    path = os.path.join(SETTINGS, f"{step}.json").replace(os.sep, "/")
    if root is None:
        root = git_top()
        if root is None:
            sys.exit(2)
    if not os.path.lexists(os.path.join(root, path)):
        return Settings(defaults, path)
    values = read_json_object(os.path.join(root, path), name=path)
    for key, value in values.items():
        if key not in defaults:
            fail_settings(path, f'unknown key "{key}"; the keys are '
                                + ", ".join(f'"{k}"' for k in defaults))
        want = defaults[key]
        if not fits(value, want):
            fail_settings(path, f'"{key}" must be {json_kind(want)},'
                                f" not {json_kind(value)}")
        if isinstance(want, list) and want:
            for item in value:
                if not fits(item, want[0]):
                    fail_settings(path, f'"{key}" must list only items like'
                                        f" {json.dumps(want[0])}, {json_kind(want[0])};"
                                        f" it holds {json.dumps(item)}, {json_kind(item)}")
    for entry in values.get("allow", []) if "allow" in defaults else []:
        if not (isinstance(entry, dict) and isinstance(entry.get("value"), str)
                and isinstance(entry.get("reason"), str)):
            fail_settings(path, '"allow" entries must be objects with a string'
                                ' "value" and a string "reason"; one is'
                                f" {json.dumps(entry)}")
    return Settings({**defaults, **values}, path, given=values)


def numbered_lines(text):
    """Each (number, line) of text, from 1. Lines are numbered as git and an
    editor number them, splitting only on "\\n"; the "\\r" of a "\\r\\n" (or
    a last line's trailing "\\r") is dropped from the line's text, which git
    keeps. Never number lines through str.splitlines(): it also
    splits on a form feed, a lone "\\r", "\\x0b", "\\x1c"-"\\x1e", "\\x85",
    U+2028 and U+2029, so every later line's number runs past git's (#115)."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    for number, line in enumerate(lines, 1):
        yield number, line[:-1] if line.endswith("\r") else line


def fenced(text):
    """Each (line number, line, opener) of text, numbered as numbered_lines numbers
    them: opener is the number of the line that opened the fenced code block the line
    is part of (its opening and closing lines included), else None. A fence in a
    blockquote counts (`> ```js`). A fence opens on FENCE_OPEN and closes with the same
    character as its opening, at least as many, and nothing else; an unclosed fence
    runs to the end of the text (unclosed_fence() names it)."""
    fence = opener = None
    for number, line in numbered_lines(text):
        bare = QUOTED.sub("", line, count=1) if QUOTED.match(line) else line
        if fence:
            yield number, line, opener
            if re.fullmatch(rf" {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}[ \t]*", bare):
                fence = opener = None
            continue
        opened = FENCE_OPEN.match(bare)
        if opened:
            fence, opener = opened.group(1), number
        yield number, line, opener


def prose(text):
    """Each (line number, line) of text outside fenced code blocks (fenced())."""
    for number, line, opener in fenced(text):
        if opener is None:
            yield number, line


def unclosed_fence(text):
    """The number of the line opening a fenced code block of text that never closes,
    or None: read by fenced() with one plain line after text, which is in a fence only
    when one is still open."""
    sentinel = text + ("" if text.endswith("\n") or not text else "\n") + "x\n"
    return list(fenced(sentinel))[-1][2]


def squeeze(text):
    """text with each run of whitespace one space and its ends trimmed, as an
    "allow" value and the text it is matched against are compared."""
    return " ".join(text.split())


def allowed(settings):
    """The `"allow"` entries' values, each with its whitespace runs squeezed to
    one space and its ends trimmed. read_settings has already checked each
    entry is an object with a string "value" and a string "reason" (other keys
    are kept but not read); the reason is never read."""
    return {squeeze(entry["value"]) for entry in settings.get("allow", [])}
