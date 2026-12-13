"""scripts/lib/check_step.py's read_settings, called directly: what it checks
holds for every step that reads its settings through it, whether or not the
step goes on to call allowed()."""
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from check_step import allowed, read_settings  # noqa: E402

DEFAULTS = {"names": ["x"], "allow": []}


class ReadSettings(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, self.root)

    def settings(self, values):
        folder = Path(self.root, ".claude/checks")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "made-up.json").write_text(json.dumps(values), encoding="utf-8")

    def read(self, defaults=DEFAULTS):
        return read_settings("made-up", defaults, root=self.root)

    def assertExits2(self, *where, defaults=DEFAULTS):
        err = StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as exited:
            self.read(defaults)
        self.assertEqual(exited.exception.code, 2)
        for w in [".claude/checks/made-up.json", *where]:
            self.assertIn(w, err.getvalue())

    # Review of #73, 10: no step can skip the allow-entry check.
    def test_a_bad_allow_entry_exits_2_without_allowed_being_called(self):
        for entry in ["name", {"value": "name"}, {"value": 1, "reason": "why"}]:
            with self.subTest(entry=entry):
                self.settings({"allow": [entry]})
                self.assertExits2('"allow"')

    def test_an_allow_entry_with_other_keys_is_read(self):
        self.settings({"allow": [{"value": " a  b ", "reason": "why", "until": "v2"}]})
        self.assertEqual(allowed(self.read()), {"a b"})

    # Review of #65, 5: a whole-number default takes only a whole number.
    def test_a_whole_number_default_rejects_a_fraction_and_true(self):
        for value in (22.5, True):
            with self.subTest(value=value):
                self.settings({"limit": value})
                self.assertExits2('"limit" must be a whole number', defaults={"limit": 22})

    def test_a_fractional_default_takes_any_number(self):
        for value in (1, 0.25):
            self.settings({"ratio": value})
            self.assertEqual(self.read({"ratio": 0.5})["ratio"], value)

    def test_an_absent_file_gives_the_defaults_and_its_path(self):
        settings = self.read()
        self.assertEqual(settings, DEFAULTS)
        self.assertEqual(settings.path, ".claude/checks/made-up.json")


if __name__ == "__main__":
    unittest.main()
