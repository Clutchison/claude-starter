"""pytest's default test files and the test titles in them, read as text, for
test-file scans. Imported (not run) by scripts/removed-tests.

A title is each `def test*` (with or without `async`) at any indentation, so a
module function, a method of a `Test*` class and a method of a
`unittest.TestCase` subclass of any name are all read, and each `class Test*`.
The prefixes are pytest's defaults (python_functions `test`, python_classes
`Test`), so `def testing_x` and `class Testable` are read, as pytest collects
them; `def helper` is not.

Limits: a `def test_*` or `class Test*` line inside a triple-quoted string reads
as a test; a test made another way (a `python_functions` setting, a generated
function) isn't read."""
import re

# pytest's default python_files: test_*.py and *_test.py, by file name.
TEST_FILE = re.compile(r"(?:^|/)(?:test_[^/]*|[^/]*_test)\.py$")
TITLE = re.compile(r"^[ \t]*(?:(?:async[ \t]+)?def[ \t]+(test\w*)|class[ \t]+(Test\w*))",
                   re.MULTILINE)


def titles(text):
    """Each test title in text, in source order."""
    return [m.group(1) or m.group(2) for m in TITLE.finditer(text)]
