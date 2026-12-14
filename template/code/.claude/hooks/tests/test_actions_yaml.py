"""actions_yaml's generic readers, called directly (#78): lines_outside_scalars,
which skips the text of every block scalar however it opens; USES_PINNED, which
reads a `uses: <action>@<ref>` line, quotes paired as uses() pairs them; and
pinned_uses, which reads only a step's or a job's own; steps_using, which skips a
block scalar's text too (#97) and reads only a step's own (#102)."""
import sys
import textwrap
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import actions_yaml as yml  # noqa: E402


def outside(text):
    """The (line number, line) pairs lines_outside_scalars gives for text."""
    return list(yml.lines_outside_scalars(textwrap.dedent(text).splitlines()))


class LinesOutsideScalars(unittest.TestCase):
    def test_a_run_scripts_text_is_skipped_and_the_next_step_is_not(self):
        self.assertEqual(outside("""\
            steps:
              - run: |
                  uses: a/b@v1
                  echo hi
              - uses: c/d@v2
            """), [(1, "steps:"), (2, "  - run: |"), (5, "  - uses: c/d@v2")])

    def test_every_way_a_block_scalar_opens_skips_its_text(self):
        for opening in ("- run: >-", "- run: &s |", "- run: !!str |",
                        '- "run": |', "- 'run': |", "- |"):
            with self.subTest(opening):
                self.assertEqual(outside(f"""\
                    steps:
                      {opening}
                          uses: a/b@v1
                      - uses: c/d@v2
                    """), [(1, "steps:"), (2, f"  {opening}"), (4, "  - uses: c/d@v2")])

    def test_a_key_with_a_space_opens_a_scalar(self):
        self.assertEqual(outside("""\
            - my key: |
                uses: a/b@v1
            - uses: c/d@v2
            """), [(1, "- my key: |"), (3, "- uses: c/d@v2")])

    def test_a_keys_scalar_ends_at_a_line_level_with_the_key(self):
        self.assertEqual(outside("""\
            - run: |
                echo hi

              uses: c/d@v2
            """), [(1, "- run: |"), (4, "  uses: c/d@v2")])

    def test_a_key_with_a_plain_value_opens_no_scalar(self):
        lines = ["- run: echo |", "  uses: c/d@v2"]
        self.assertEqual(list(yml.lines_outside_scalars(lines)),
                         [(1, lines[0]), (2, lines[1])])


class UsesPinned(unittest.TestCase):
    def read(self, line):
        """(action, ref) USES_PINNED reads from line, or None."""
        m = yml.USES_PINNED.match(line)
        return m and (m.group("action"), m.group("ref"))

    def test_a_steps_uses_line_gives_its_action_and_ref(self):
        self.assertEqual(self.read("      - uses: actions/checkout@v4"),
                         ("actions/checkout", "v4"))

    def test_a_uses_key_under_a_step_or_a_job_is_read_too(self):
        self.assertEqual(self.read("    uses: o/r/.github/workflows/x.yml@main"),
                         ("o/r/.github/workflows/x.yml", "main"))

    def test_a_quoted_value_is_read_through_its_quotes(self):
        for line in ('- uses: "a/b@v1"', "- uses: 'a/b@v1'"):
            with self.subTest(line):
                self.assertEqual(self.read(line), ("a/b", "v1"))

    def test_a_uses_line_without_a_ref_is_not_read(self):
        self.assertIsNone(self.read("- uses: ./local-action"))

    def test_mismatched_quotes_are_not_read(self):
        self.assertIsNone(self.read("""- uses: "a/b@v1'"""))

    def test_uses_reads_quotes_as_uses_pinned_does(self):
        rx = yml.uses("a/b")
        for line in ('- uses: "a/b"', "- uses: a/b", '- uses: "a/b@v1"'):
            with self.subTest(line):
                self.assertTrue(rx.match(line))
        for line in ("""- uses: "a/b'""", """- uses: "a/b@v1'"""):
            with self.subTest(line):
                self.assertIsNone(rx.match(line))


class PinnedUses(unittest.TestCase):
    def test_only_a_steps_or_a_jobs_own_uses_is_read(self):
        lines = textwrap.dedent("""\
            jobs:
              call:
                uses: o/r/.github/workflows/x.yml@v1
                with:
                  uses: a/b@v9
              build:
                steps:
                  - uses: c/d@v2
                    with:
                      uses: a/b@v8
                  - name: e
                    uses: c/d@v3
                  - run: |
                      uses: a/b@v7
            """).splitlines()
        self.assertEqual(list(yml.pinned_uses(lines)),
                         [(3, "o/r/.github/workflows/x.yml", "v1"), (8, "c/d", "v2"),
                          (12, "c/d", "v3")])

    def test_an_item_of_a_list_other_than_steps_is_not_a_step(self):
        lines = textwrap.dedent("""\
            jobs:
              build:
                steps:
                  - uses: c/d@v2
                    with:
                      items:
                        - uses: a/b@v6
            """).splitlines()
        self.assertEqual(list(yml.pinned_uses(lines)), [(4, "c/d", "v2")])

    def test_an_input_is_not_read_as_an_earlier_steps_key(self):
        # the input sits at the column of the step above's keys, but under a
        # shallower `with:` of another job
        lines = textwrap.dedent("""\
            jobs:
              build:
                steps:
                  - uses: c/d@v2
              other:
                with:
                    uses: a/b@v5
            """).splitlines()
        self.assertEqual(list(yml.pinned_uses(lines)), [(4, "c/d", "v2")])


class StepsUsing(unittest.TestCase):
    def test_a_uses_line_inside_a_run_script_is_not_a_step(self):
        lines = textwrap.dedent("""\
            steps:
              - run: |
                  - uses: a/b@v1
              - uses: a/b@v2
                with:
                  x: 1
            """).splitlines()
        self.assertEqual(yml.steps_using(lines, "a/b"),
                         [(3, ["  - uses: a/b@v2", "    with:", "      x: 1"])])

    def test_an_input_named_uses_under_with_is_not_a_step(self):
        # #102: only a `steps:` item's own `uses:` is a step (own_uses)
        lines = textwrap.dedent("""\
            steps:
              - uses: a/b@v1
                with:
                  uses: a/b
            """).splitlines()
        self.assertEqual(yml.steps_using(lines, "a/b"),
                         [(1, ["  - uses: a/b@v1", "    with:", "      uses: a/b"])])

    def test_a_steps_key_with_an_anchor_or_tag_still_holds_steps(self):
        # #102 review: own_uses must not drop these, or 22 misses a real checkout
        for key in ("steps: &s", "steps: !!seq"):
            with self.subTest(key=key):
                lines = [key, "  - uses: a/b@v1"]
                self.assertEqual(yml.steps_using(lines, "a/b"), [(1, ["  - uses: a/b@v1"])])
                self.assertEqual(list(yml.pinned_uses(lines)), [(2, "a/b", "v1")])

    def test_a_bare_dash_opens_the_step_whose_keys_follow(self):
        # #102 review: `-` alone on its line (trailing space stripped), keys below
        lines = ["steps:", "  -", "    with:", "      x: 1", "    uses: a/b@v1"]
        self.assertEqual(yml.steps_using(lines, "a/b"), [(4, lines[1:])])
        self.assertEqual(list(yml.pinned_uses(lines)), [(5, "a/b", "v1")])


if __name__ == "__main__":
    unittest.main()
