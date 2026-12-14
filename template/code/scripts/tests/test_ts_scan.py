"""scripts/lib/ts_scan.py's titles_at, called directly: each test title with the
line it starts on, for checks that read only some lines of a file."""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from ts_scan import titles, titles_at  # noqa: E402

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


if __name__ == "__main__":
    unittest.main()
