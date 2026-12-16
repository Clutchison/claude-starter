"""scripts/lib/pytest_scan.py's leaves(), called directly: each leaf test with its
full title and its source, decorators included, for scripts/squash-ticket's check of
changed tests. Expected titles are pytest's node-id parts (`Class::name`)."""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from pytest_scan import leaves  # noqa: E402

SOURCE = '''import pytest


def helper():
    return 1


@pytest.mark.parametrize("n", [
    1,
    2,
])
def test_numbers(n):
    """A docstring
with a line at column 0."""
    assert n

# a comment between tests is no test's


class Refusals(unittest.TestCase):
    def test_one(self):
        def test_nested():
            pass
        assert True

    async def test_two(self): assert True

    class Inner:
        def test_deep(self):
            pass


def test_last():
    x = """
def test_in_a_string():
"""
'''


class Leaves(unittest.TestCase):
    def test_each_leaf_comes_with_its_full_title(self):
        self.assertEqual([title for title, _ in leaves(SOURCE)],
                         ["test_numbers", "Refusals::test_one", "Refusals::test_two",
                          "Refusals::Inner::test_deep", "test_last"])

    def test_a_body_runs_from_its_first_decorator_to_its_last_statement(self):
        self.assertEqual(dict(leaves(SOURCE))["test_numbers"],
                         '@pytest.mark.parametrize("n", [\n    1,\n    2,\n])\n'
                         'def test_numbers(n):\n    """A docstring\n'
                         'with a line at column 0."""\n    assert n')

    def test_a_method_is_dedented_and_a_one_line_test_is_one_line(self):
        found = dict(leaves(SOURCE))
        self.assertEqual(found["Refusals::test_one"],
                         "def test_one(self):\n    def test_nested():\n        pass\n"
                         "    assert True")
        self.assertEqual(found["Refusals::test_two"],
                         "async def test_two(self): assert True")

    def test_trailing_whitespace_and_reindenting_do_not_change_a_body(self):
        plain = "class A:\n    def test_x(self):\n        assert 1\n"
        moved = "class A:\n        def test_x(self):   \n            assert 1\n"
        self.assertEqual(leaves(plain), leaves(moved))

    def test_a_repeated_title_is_kept_twice(self):
        self.assertEqual([t for t, _ in leaves("def test_a():\n    pass\n\n\n"
                                               "def test_a():\n    pass\n")],
                         ["test_a", "test_a"])

    def test_source_it_cannot_tokenize_is_a_value_error(self):
        with self.assertRaises(ValueError):
            leaves('def test_a():\n    x = """\n')


if __name__ == "__main__":
    unittest.main()
