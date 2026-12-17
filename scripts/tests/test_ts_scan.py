"""scripts/lib/ts_scan.py's titles_at, called directly: each test title with the
line it starts on, for checks that read only some lines of a file."""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from ts_scan import leaves, titles, titles_at  # noqa: E402

SOURCE = """// it("in a comment")
describe("rules", () => {
  /* it("in a block
     comment") */
  it.each([1, 2])("each %s", (n) => {});
  test.only(
    `spread`, () => {});
  fmt("it('in a string')");
});
"""


class TitlesAt(unittest.TestCase):
    def test_each_title_comes_with_the_line_its_string_starts_on(self):
        self.assertEqual(titles_at(SOURCE),
                         [(2, "rules"), (5, "each %s"), (7, "spread")])

    def test_titles_are_titles_at_without_the_lines(self):
        self.assertEqual(titles(SOURCE), ["rules", "each %s", "spread"])


NESTED = """describe("outer", () => {
  // it("in a comment", () => {});
  describe(`inner`, () => {
    it("leaf", () => {
      expect(1).toBe(1);
    });
  });
  it.each([1, 2])("each %s", (n) => {});
  it("leaf", () => {});
});
test("top", () => {});
"""


class Leaves(unittest.TestCase):
    def test_each_it_or_test_is_titled_under_its_describes(self):
        self.assertEqual([title for title, _ in leaves(NESTED)],
                         ["outer > inner > leaf", "outer > each %s", "outer > leaf",
                          "top"])

    def test_a_body_is_the_whole_call_dedented(self):
        self.assertEqual(leaves(NESTED)[0][1],
                         'it("leaf", () => {\n  expect(1).toBe(1);\n})')

    def test_reindenting_a_test_does_not_change_its_body(self):
        flat = 'it("x", () => {\n  a();\n});\n'
        nested = 'describe("d", () => {\n    it("x", () => {   \n      a();\n    });\n});\n'
        self.assertEqual(leaves(flat)[0][1], leaves(nested)[0][1])

    def test_every_describe_shaped_call_is_a_group(self):
        source = ('test.describe("a", () => {\n'
                  '  test.describe.serial("b", () => { test("one", () => {}); });\n'
                  '  describe.only("c", () => { it("two", () => {}); });\n'
                  '});\n')
        self.assertEqual([title for title, _ in leaves(source)],
                         ["a > b > one", "a > c > two"])


if __name__ == "__main__":
    unittest.main()
