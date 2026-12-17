"""pytest's default test files and the test titles in them, read as text, for
test-file scans: titles() for scripts/removed-tests, leaves() for
scripts/squash-ticket's check of changed tests. Imported (not run).

A title is each `def test*` (with or without `async`) at any indentation, so a
module function, a method of a `Test*` class and a method of a
`unittest.TestCase` subclass of any name are all read, and each `class Test*`.
The prefixes are pytest's defaults (python_functions `test`, python_classes
`Test`), so `def testing_x` and `class Testable` are read, as pytest collects
them; `def helper` is not.

Limits: a `def test_*` or `class Test*` line inside a triple-quoted string reads
as a test; a test made another way (a `python_functions` setting, a generated
function) isn't read.

leaves() reads the source through Python's tokenizer instead, so a `def` inside a
string is no test there: its limits are under leaves()."""
import io
import re
import textwrap
import tokenize

# pytest's default python_files: test_*.py and *_test.py, by file name.
TEST_FILE = re.compile(r"(?:^|/)(?:test_[^/]*|[^/]*_test)\.py$")
TITLE = re.compile(r"^[ \t]*(?:(?:async[ \t]+)?def[ \t]+(test\w*)|class[ \t]+(Test\w*))",
                   re.MULTILINE)


def titles(text):
    """Each test title in text, in source order."""
    return [m.group(1) or m.group(2) for m in TITLE.finditer(text)]


# tokens that are neither a statement's start nor its end
_SKIP = (tokenize.COMMENT, tokenize.NL)


def leaves(text):
    """(full title, body) for each leaf test in text, in source order: each
    `def test*` (with or without `async`) at module level or in a class, whatever
    the class is called, titled as pytest's node id names it (`Class::test_x`,
    `Outer::Inner::test_x`). A class is no leaf, and a `def test*` inside a function
    is not collected, so it is part of its function's body. The body runs from its
    first decorator to the end of its last statement (comments after that are
    left out), each line's trailing whitespace stripped and the common indentation
    removed (textwrap.dedent), so re-indenting a whole test changes nothing.

    Read with Python's tokenizer, so a `def` inside a string is no test, a test
    whose source is newer syntax than this Python's tokenizer still reads, and
    source it can't tokenize (an unclosed string or bracket, a bad dedent) is a
    ValueError. Limits: a test made another way (a `python_functions` setting, a
    generated function, `test_x = make()`) isn't read; nor are pytest's
    `python_classes` rules, so a method named test* in any class counts."""
    lines = text.split("\n")
    found, scopes, depth = [], [], 0
    decorated = None  # the line of the first decorator of the statement to come
    want_name = None  # (kind, start line) after `def` or `class`, before its name
    header = None  # (kind, name, start line), its body not yet opened
    awaiting = False  # header's line has ended: its body is an INDENT or nothing
    at_start = True

    def close(kind, name, start, end):
        if kind == "def" and name.startswith("test") and all(
                k == "class" for k, *_ in scopes):
            body = "\n".join(line.rstrip() for line in lines[start - 1:end])
            title = "::".join([*(n for _, n, *_ in scopes), name])
            found.append((title, textwrap.dedent(body)))

    try:
        last_end = 0
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            kind = tok.type
            if kind in _SKIP:
                continue
            if awaiting and kind != tokenize.INDENT:
                close(*header, last_end)  # a one-line body: `def test_x(): pass`
                header, awaiting = None, False
            if kind == tokenize.INDENT:
                depth += 1
                if awaiting:
                    scopes.append((header[0], header[1], depth, header[2]))
                    header, awaiting = None, False
            elif kind == tokenize.DEDENT:
                depth -= 1
                while scopes and scopes[-1][2] > depth:
                    scope_kind, name, _, start = scopes.pop()
                    close(scope_kind, name, start, last_end)
            elif kind == tokenize.NEWLINE:
                last_end = tok.end[0]
                awaiting = header is not None
                at_start = True
            elif kind == tokenize.ENDMARKER:
                break
            elif want_name:
                header, want_name = (want_name[0], tok.string, want_name[1]), None
            elif at_start:
                if tok.exact_type == tokenize.AT:
                    decorated = decorated or tok.start[0]
                elif tok.string in ("def", "class") and kind == tokenize.NAME:
                    want_name = (tok.string, decorated or tok.start[0])
                    decorated = None
                elif tok.string != "async":
                    decorated = None
                at_start = tok.string == "async"
    except (tokenize.TokenError, SyntaxError) as error:
        raise ValueError(f"can't tokenize: {error}") from None
    return found
