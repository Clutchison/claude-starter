"""Scanning TypeScript source for its code, apart from strings and comments, for
test-file scans: TEST_FILE, the one definition of a TypeScript test file's name,
titles(), the test titles in one (titles_at(), with the line of each), and
leaves(), its leaf tests with their bodies. Imported (not run) by
scripts/removed-tests, scripts/squash-ticket and check.d/25-glossary-avoid.

Every function but titles() and leaves() keeps the text's length and its newlines, so an index
or line number in what it returns is one in the text it was given.

Limits: a template literal holding a nested backtick (`${`x`}`) ends early; a
regular-expression literal holding a quote or `//` can confuse the scan; so can an
apostrophe outside a string (JSX text such as `Don't`), which reads as an opening
quote."""
import re
import textwrap

QUOTES = "'\"`"

# A TypeScript test file: *.test.* or *.spec.*, for .ts, .tsx, .mts and .cts.
TEST_FILE = re.compile(r"\.(?:test|spec)\.(?:tsx?|[cm]ts)$")


def skip_string(text, i):
    """text[i] opens a string; return the index just past its closing quote."""
    quote, i = text[i], i + 1
    while i < len(text) and text[i] != quote:
        i += 2 if text[i] == "\\" else 1
    return i + 1


def blank(part):
    """part with every character but a newline turned to a space."""
    return re.sub(r"[^\n]", " ", part)


def _scan(text, strings):
    """text with every // and /* */ comment turned to spaces, and, when
    `strings`, every string's contents too (its quotes kept)."""
    out, i = [], 0
    while i < len(text):
        c, pair = text[i], text[i:i + 2]
        if c in QUOTES:
            end = skip_string(text, i)
            part = text[i:end]
            if strings and len(part) >= 2:
                part = part[0] + blank(part[1:-1]) + part[-1]
            out.append(part)
        elif pair in ("//", "/*"):
            close = text.find("\n" if pair == "//" else "*/", i + 2)
            end = len(text) if close < 0 else close + (0 if pair == "//" else 2)
            out.append(blank(text[i:end]))
        else:
            end = i + 1
            out.append(c)
        i = end
    return "".join(out)[:len(text)]


def blank_comments(text):
    """text with every // and /* */ comment turned to spaces (newlines kept), so
    nothing in a comment reads as code or a quote; strings are kept as they are."""
    return _scan(text, strings=False)


def code_only(text):
    """text with comments and the contents of every string and template literal
    turned to spaces (quotes and newlines kept): what's left is code."""
    return _scan(text, strings=True)


def skip_parens(text, i):
    """text[i] is '('; return the index just past its matching ')'."""
    depth = 0
    while i < len(text):
        c = text[i]
        if c in QUOTES:
            i = skip_string(text, i)
            continue
        depth += {"(": 1, ")": -1}.get(c, 0)
        i += 1
        if depth == 0:
            return i
    return i


def test_call(names):
    """A pattern for a call to one of `names` (`it`, `describe`, `beforeEach`),
    not as a member of something else (`x.it(` isn't one), with its chain:
    the name, any `.word` parts after it but `.extend` (group `chain`: `.skip`,
    `.each`; `test.extend(...)` makes a fixture, not a test),
    then any type arguments (`<number>`, nested one level: `<Array<number>>`),
    then the `(` or the backtick of a tagged template that opens the call
    (group `open`)."""
    return re.compile(rf"(?<![\w.$])(?:{'|'.join(names)})"
                      r"(?P<chain>(?:\s*\.\s*(?!extend\b)\w+)*)"
                      r"(?:\s*<(?:[^<>()]|<[^<>()]*>)*>)?"
                      r"\s*(?P<open>[(`])")


FOLLOW = re.compile(r"\s*\(")


def skip_call(text, i):
    """text[i] opens a call's arguments, a `(` or a tagged template's backtick;
    return the index just past them."""
    return skip_string(text, i) if text[i] == "`" else skip_parens(text, i)


def call_end(text, m):
    """The index just past the call that `m`, a test_call() match in text, opens,
    with every call chained on it: `it.skipIf(c)(title, fn)`, `it.each([...])(…)`,
    `it.each`…`(…)`."""
    i = skip_call(text, m.start("open"))
    while follow := FOLLOW.match(text, i):
        i = skip_parens(text, follow.end() - 1)
    return i


CALL = test_call(["it", "test", "describe"])
TABLE = re.compile(r"\.\s*(?:each|for)$")


def titles(text):
    """Each title titles_at() finds in text, without its line."""
    return [title for _, title in titles_at(text)]


def titles_at(text):
    """(line, title) for each `it`, `test` and `describe` title in text, in
    source order, line counted from 1 where the title's string opens (with any
    `.each(...)`, `.skip`, `.only` and so on). Comments are ignored: a title inside
    one isn't a test, and one before a title or inside an `.each` table doesn't hide
    it. Nor is a call inside a string or template (`fmt("it('x')")`): calls are
    matched on code_only() text, and each title is taken from the original. A
    title passed as a variable (`it(name, ...)`) isn't read."""
    blanked, _, calls = _titled_calls(text)
    return [(blanked.count("\n", 0, at) + 1, title) for _, at, title in calls]


def _titled_calls(text):
    """titles_at()'s scan: (text with comments blanked, its code_only(), and
    (match, index, title) for each titled call, the match on the code and the index
    where the title's string opens)."""
    text = blank_comments(text)
    code = code_only(text)
    found = []
    for m in CALL.finditer(code):
        i = m.end()
        if TABLE.search(m.group("chain")):
            # .each([...])(title) or the tagged template .each`...`(title)
            i = skip_call(code, m.start("open"))
            follow = FOLLOW.match(code, i)
            if not follow:
                continue
            i = follow.end()
        elif m.group("open") != "(":
            continue
        while i < len(code) and code[i].isspace():
            i += 1
        if i < len(code) and code[i] in QUOTES:
            found.append((m, i, text[i + 1:skip_string(text, i) - 1]))
    return text, code, found


def leaves(text):
    """(full title, body) for each leaf test in text, in source order: each `it` or
    `test` call titles_at() reads, its title prefixed by the titles of the groups
    around it (`outer > inner > leaf`). A group is any call with `describe` in its
    name or chain (`describe.only`, Playwright's `test.describe.serial`), and is no
    leaf.
    The body is the whole call, with every call chained on it (call_end()), from the
    start of its first line, each line's trailing whitespace stripped and the common
    indentation removed (textwrap.dedent), so re-indenting a whole test changes
    nothing; a comment inside it is part of it. Limits: titles_at()'s, and a
    `describe` titled by a variable adds nothing to its leaves' titles."""
    _, code, calls = _titled_calls(text)
    groups, found = [], []  # groups: (end, title) of each describe still open
    for m, _, title in calls:
        start = m.start()
        while groups and groups[-1][0] <= start:
            groups.pop()
        end = call_end(code, m)
        if "describe" in re.findall(r"\w+", code[start:m.end("chain")]):
            groups.append((end, title))
            continue
        body = text[text.rfind("\n", 0, start) + 1:end]
        body = "\n".join(line.rstrip() for line in body.split("\n"))
        found.append((" > ".join([*(t for _, t in groups), title]), textwrap.dedent(body)))
    return found
