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
key and its default; the file overrides any of them."""
import json
import os
import subprocess
import sys

SETTINGS = os.path.join(".claude", "checks")


def git_top():
    """The top of the git checkout the step runs in, or None (having said why
    on stderr) outside one."""
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                         capture_output=True, text=True, encoding="utf-8")
    if top.returncode != 0:
        print(top.stderr, end="", file=sys.stderr)
        return None
    return top.stdout.strip()


def tracked(root, *pathspec, untracked=False):
    """The files git tracks under root (limited to `pathspec` when given), as
    paths from root; with `untracked`, the untracked files that aren't ignored
    too. Exits 2, saying why, when git ls-files fails."""
    others = ["--others", "--exclude-standard"] if untracked else []
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached",
                             *others, "--", *pathspec], capture_output=True)
    if listed.returncode != 0:
        print("git ls-files failed: "
              + listed.stderr.decode("utf-8", "replace").strip(), file=sys.stderr)
        sys.exit(2)
    return [p for p in listed.stdout.decode("utf-8", "replace").split("\0") if p]


class Settings(dict):
    """A step's settings, each key to its value; `path` is the file they came
    from, as it is named in a failure (.claude/checks/<step>.json)."""

    def __init__(self, values, path):
        super().__init__(values)
        self.path = path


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
    and each key's default when the file leaves it out.

    Exits 2, naming the file, when it isn't UTF-8 JSON holding one object, a
    key is not in `defaults`, a value's type differs from its default's (a
    whole-number default takes only a whole number), or a
    list's item differs in type from the first item of its default (a default
    empty list leaves its items to the step). When `defaults` has "allow",
    each of its entries must be an object with a string "value" and a string
    "reason" (allowed() reads the values)."""
    path = os.path.join(SETTINGS, f"{step}.json").replace(os.sep, "/")
    if root is None:
        root = git_top()
        if root is None:
            sys.exit(2)
    try:
        with open(os.path.join(root, path), encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        return Settings(defaults, path)
    except (OSError, UnicodeDecodeError) as error:
        fail_settings(path, f"can't be read: {error}")
    try:
        values = json.loads(text)
    except json.JSONDecodeError as error:
        fail_settings(path, f"not valid JSON: {error}")
    if not isinstance(values, dict):
        fail_settings(path, f"must be a JSON object, not {json_kind(values)}")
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
    return Settings({**defaults, **values}, path)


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
