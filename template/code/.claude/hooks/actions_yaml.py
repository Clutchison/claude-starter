"""GitHub Actions workflow files, read by line and indentation (stdlib only, no YAML
library): what the check steps that read .github/workflows share.

Not a hook: no setting runs it. scripts/check.d/22-workflow-permissions (code layer),
51-package-manager and 53-pnpm-only (TypeScript overlay) import it from this
directory, as the scripts import workflow.py.

It reads the block style GitHub's own examples use: one key per line, nesting by
indentation, steps as `- ` sequence items. Comments (`#` at a line's start or after
whitespace) are dropped first.
"""

import re
import sys
from pathlib import Path

WORKFLOWS = Path(".github") / "workflows"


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
    """A regex matching a step's `uses: <action>[@ref]` line. Group 1 is the line's
    indent, group 2 its `- ` if the step starts on this line."""
    return re.compile(rf"(\s*)(-\s+)?uses\s*:\s*['\"]?{re.escape(action)}(@|['\"]?\s*$)")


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
            if d and d.end() == k:
                start = j
                break
            if indent(lines[j]) < k:
                break
    end = i + 1
    while end < len(lines) and (not lines[end].strip() or indent(lines[end]) >= k):
        end += 1
    return lines[start:end]


def steps_using(lines, action):
    """(i, step's lines) for each step whose `uses:` (line i) names action."""
    rx = uses(action)
    return [(i, step_lines(lines, i, m)) for i, line in enumerate(lines)
            if (m := rx.match(line))]
