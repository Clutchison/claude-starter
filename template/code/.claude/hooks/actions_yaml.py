"""GitHub Actions workflow files, read by line and indentation (stdlib only, no YAML
library): what the check steps that read .github/workflows share.

Not a hook: no setting runs it. scripts/check.d/22-workflow-permissions and
24-action-refs (code layer), 51-package-manager and 53-pnpm-only (TypeScript overlay)
import it from this directory, as the scripts import workflow.py.

It reads the block style GitHub's own examples use: one key per line, nesting by
indentation, steps as `- ` sequence items. Comments (`#` at a line's start or after
whitespace) are dropped first.
"""

import re
import sys
from pathlib import Path

WORKFLOWS = Path(".github") / "workflows"
# A `uses:` line up to its value, and the value's opening quote if any (a
# closing quote must match it): group 1 is the line's indent, group 2 its `- `
# if a step starts on this line, group 3 the quote. uses() and USES_PINNED
# both start with it, so `uses:` is read one way.
USES_KEY = r"""(\s*)(-\s+)?uses\s*:\s*(['"]?)"""
# A `uses: <action>@<ref>` line, quoted or not: groups "action" and "ref" (and
# USES_KEY's). Any such line matches, an input named `uses` under `with:`
# included; pinned_uses() and steps_using() read only a step's or a job's own
# (own_uses). A `uses:` with no `@ref` (a local `./` action) isn't read.
USES_PINNED = re.compile(USES_KEY + r"""(?P<action>[^'"\s]+)@(?P<ref>[^'"\s]+)\3$""")
# A line that opens a block scalar (`run: |`, `script: >-`, `"run": &a !!str |`,
# a keyless `- |`). Its text is every line deeper than the key, or than the `-`
# when there is no key: groups 1 and 2 are the indent and the `- `.
BLOCK_SCALAR = re.compile(
    r"""(\s*)(-\s+)?(?P<key>(?:[\w.-][^:]*?|"[^"]*"|'[^']*')\s*:\s*)?"""
    r"(?:[&!]\S*\s+)*[|>][-+0-9]*$")
# A `- ` sequence item alone on its line (`-`, trailing space stripped): its keys
# start on the lines below.
BARE_ITEM = re.compile(r"\s*-$")


def files():
    """Every workflow file under .github/workflows (cwd), in name order."""
    return sorted(WORKFLOWS.glob("*.y*ml"))


def strip_comment(line):
    """line without its `#` comment or trailing whitespace."""
    return re.sub(r"(^|\s)#.*", "", line).rstrip()


def read(path):
    """path's lines, comments stripped; line numbers stay as in the file. Decoded
    as scripts/lib/check_step.read_text does (UTF-8, a byte-order mark dropped),
    which a hooks module can't import: a file that can't be read or isn't UTF-8
    exits 2, naming it."""
    try:
        text = Path(path).read_bytes().decode("utf-8-sig")
    except OSError as error:
        print(f"{path}: can't be read: {error.strerror or error}", file=sys.stderr)
        sys.exit(2)
    except UnicodeDecodeError as error:
        print(f"{path}: not UTF-8 ({error.reason} at byte {error.start})", file=sys.stderr)
        sys.exit(2)
    return [strip_comment(line) for line in text.splitlines()]


def indent(line):
    return len(line) - len(line.lstrip())


def lines_outside_scalars(lines):
    """(line number from 1, line) for each of lines outside a block scalar's
    text: a `uses:` line inside a `run: |` script is text, not a step."""
    scalar_column = None
    for number, line in enumerate(lines, 1):
        if scalar_column is not None:
            if not line.strip() or indent(line) > scalar_column:
                continue
            scalar_column = None
        m = BLOCK_SCALAR.match(line)
        if m and m.group("key"):
            scalar_column = len(m.group(1)) + len(m.group(2) or "")
        elif m and m.group(2):
            scalar_column = len(m.group(1))
        yield number, line


def children(lines, i):
    """Lines i+1.. that sit deeper than line i (a mapping key's children)."""
    out = []
    for line in lines[i + 1:]:
        if line.strip() and indent(line) <= indent(lines[i]):
            break
        out.append(line)
    return out


def key_path(lines, i):
    """The mapping keys from the top down to line i's own: ["jobs", "build",
    "permissions"] for a job's `permissions:`. A `- ` sequence item counts as one
    level, named by its first key."""
    keys, depth = [], None
    for j in range(i, -1, -1):
        line = lines[j]
        if not line.strip() or (depth is not None and indent(line) >= depth):
            continue
        m = re.match(r"\s*(?:-\s+)?['\"]?([^'\":]+?)['\"]?\s*:", line)
        keys.append(m.group(1) if m else line.strip())
        depth = indent(line)
        if depth == 0:
            break
    return keys[::-1]


def uses(action):
    """A regex matching a step's `uses: <action>[@ref]` line (USES_KEY: group 1 is
    the line's indent, group 2 its `- ` if the step starts on this line)."""
    return re.compile(USES_KEY + re.escape(action) + r"""(?:@[^'"\s]+)?\3$""")


def own_uses(lines, i):
    """Whether line i, a `uses:` line, is a step's own (`steps:` item) or a job's
    own (`jobs.<id>.uses`), not an input of that name under `with:`. It reads the
    lines above line i, so lines are as read() returns them: a comment left in
    can hide the `steps:` key."""
    path = key_path(lines, i)
    if len(path) == 3 and path[0] == "jobs":
        return True
    m = re.match(USES_KEY, lines[i])
    column = len(m.group(1)) + len(m.group(2) or "")
    for j in range(i, -1, -1):
        line = lines[j]
        if not line.strip():
            continue
        item = re.match(r"\s*-\s+", line)
        if (item and item.end() == column) or (
                BARE_ITEM.match(line) and indent(line) < column):
            return parent_key(lines, j) == "steps"
        if indent(line) < column:
            return False
    return False


def parent_key(lines, j):
    """The key whose value holds the `- ` sequence item on line j (a sequence may
    sit level with its key; the key may carry an anchor or a tag, `steps: &s`), or
    None."""
    dash = indent(lines[j])
    for line in reversed(lines[:j]):
        if not line.strip() or indent(line) > dash:
            continue
        if indent(line) == dash and re.match(r"\s*-(\s|$)", line):
            continue
        m = re.match(r"""\s*(?:-\s+)?['"]?([^'":]+?)['"]?\s*:(?:\s+[&!]\S*)*\s*$""",
                     line)
        return m.group(1) if m else None
    return None


def pinned_uses(lines):
    """(line number from 1, action, ref) for each step's or job's own pinned
    `uses:` line (USES_PINNED, own_uses) outside a block scalar's text; lines as
    read() returns them."""
    for number, line in lines_outside_scalars(lines):
        m = USES_PINNED.match(line)
        if m and own_uses(lines, number - 1):
            yield number, m.group("action"), m.group("ref")


def step_lines(lines, i, m):
    """The lines of the step whose `uses:` is line i (m: uses()'s match of it): from
    its `- ` to the next line that sits left of its keys."""
    k = len(m.group(1)) + len(m.group(2) or "")
    start = i
    if not m.group(2):
        for j in range(i - 1, -1, -1):
            if not lines[j].strip():
                continue
            d = re.match(r"\s*-\s+", lines[j])
            if (d and d.end() == k) or (BARE_ITEM.match(lines[j]) and indent(lines[j]) < k):
                start = j
                break
            if indent(lines[j]) < k:
                break
    end = i + 1
    while end < len(lines) and (not lines[end].strip() or indent(lines[end]) >= k):
        end += 1
    return lines[start:end]


def steps_using(lines, action):
    """(i, step's lines) for each step whose own `uses:` (line i, from 0; own_uses,
    so not an input named `uses` under `with:`) names action, outside a block
    scalar's text (lines_outside_scalars); lines as read() returns them."""
    rx = uses(action)
    return [(number - 1, step_lines(lines, number - 1, m))
            for number, line in lines_outside_scalars(lines)
            if (m := rx.match(line)) and own_uses(lines, number - 1)]
