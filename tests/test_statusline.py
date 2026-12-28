"""user/statusline: the wrapper Claude Code runs (statusline-tee.sh) and the segments its
ccstatusline config calls (statusline-segment), each driven as in use: the status JSON on stdin,
its text on stdout. HOME is a temporary folder, never the real one, and a small script stands in
for ccstatusline, so no test needs it installed."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "user" / "statusline"
TEE = DIR / "statusline-tee.sh"
SEGMENT = DIR / "statusline-segment"
NOW = 1797313200
GREEN, YELLOW, RED = 114, 221, 203
SEGMENTS = {"ctx", "5h", "7d", "cold", "repo", "worktree", "session"}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)


class SegmentTest(Case):
    def segment(self, name, data):
        r = subprocess.run([str(SEGMENT), name], input=json.dumps(data), capture_output=True,
                           text=True, env={**os.environ, "HOME": str(self.tmp),
                                           "STATUSLINE_NOW": str(NOW)})
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def ctx(self, tokens, pct=10):
        return self.segment("ctx", {"context_window": {
            "used_percentage": pct, "current_usage": {
                "input_tokens": 0, "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": tokens}}})

    def window(self, name, pct, left=6000):
        key = {"5h": "five_hour", "7d": "seven_day"}[name]
        return self.segment(name, {"rate_limits": {
            key: {"used_percentage": pct, "resets_at": NOW + left}}})

    def assert_color(self, color, text):
        self.assertTrue(text.startswith(f"\x1b[38;5;{color}m"), repr(text))

    def test_context_color_goes_by_tokens(self):
        for tokens, color in ((0, GREEN), (149_999, GREEN), (150_000, YELLOW), (250_000, YELLOW),
                              (250_001, RED), (900_000, RED)):
            with self.subTest(tokens=tokens):
                self.assert_color(color, self.ctx(tokens))

    def test_context_text(self):
        self.assertIn("57k █░░░░ 12%", self.ctx(57_200, 12.9))

    def test_usage_colors(self):
        for name, pct, color in (("5h", 59, GREEN), ("5h", 60, YELLOW), ("5h", 79, YELLOW),
                                 ("5h", 80, RED), ("7d", 69, GREEN), ("7d", 70, YELLOW),
                                 ("7d", 89, YELLOW), ("7d", 90, RED)):
            with self.subTest(name=name, pct=pct):
                self.assert_color(color, self.window(name, pct))

    def test_five_hour_always_shows_its_reset(self):
        self.assertIn("5h ░░░░░ 1% 1h40m", self.window("5h", 1))

    def test_weekly_shows_its_reset_from_yellow(self):
        self.assertTrue(self.window("7d", 69, 190_000).endswith("69%\x1b[39m"))
        self.assertIn("70% 2d4h", self.window("7d", 70, 190_000))

    def test_window_that_has_reset_is_hidden(self):
        self.assertEqual(self.window("5h", 50, 0), "")

    def test_cold_only_once_the_cache_is_cold(self):
        cache = {"caching_observed": True, "warm": True, "expires_at": NOW + 60,
                 "recache_tokens_if_cold": 40_867}
        for change, text in (({}, ""), ({"warm": False}, "cache cold 41k"),
                             ({"expires_at": NOW - 1}, "cache cold 41k"),
                             ({"warm": False, "caching_observed": False}, "")):
            with self.subTest(change=change):
                self.assertEqual(self.segment("cold", {"prompt_cache": {**cache, **change}}), text)

    def test_session_name_is_shortened(self):
        self.assertEqual(self.segment("session", {"session_name": "short"}), "short")
        self.assertEqual(self.segment("session", {"session_name": "x" * 25}), "x" * 23 + "…")
        self.assertEqual(self.segment("session", {"session_name": "a\x1b[31m"}), "a[31m")

    def test_worktree_name(self):
        self.assertEqual(self.segment("worktree", {"worktree": {"name": "fix"}}), "fix")
        self.assertEqual(self.segment("worktree", {"workspace": {"git_worktree": "fix"}}), "fix")

    def test_repo_is_the_main_checkout_or_the_folder(self):
        repo, tree, plain = self.tmp / "proj", self.tmp / "fix", self.tmp / "plain"
        (repo / "sub").mkdir(parents=True)
        plain.mkdir()
        git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com"]
        for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "--no-verify", "-m", "x"],
                     ["worktree", "add", "-q", str(tree)]):
            subprocess.run([*git, *args], check=True, capture_output=True)
        for folder, name in ((repo, "proj"), (repo / "sub", "proj"), (tree, "proj"),
                             (plain, "plain"), (self.tmp, "~")):
            with self.subTest(folder=folder.name):
                self.assertEqual(
                    self.segment("repo", {"workspace": {"current_dir": str(folder)}}), name)

    def test_every_segment_prints_nothing_without_data(self):
        for name in SEGMENTS:
            for data in ({}, {"rate_limits": {}, "context_window": {"used_percentage": None}}):
                with self.subTest(name=name, data=data):
                    self.assertEqual(self.segment(name, data), "")

    def test_config_calls_only_known_segments(self):
        config = json.loads((DIR / "ccstatusline.json").read_text())
        called = {w["commandPath"] for line in config["lines"] for w in line
                  if w["type"] == "custom-command"}
        self.assertEqual(called, {f"~/.claude/bin/statusline-segment {s}" for s in SEGMENTS})


class TeeTest(Case):
    def setUp(self):
        super().setUp()
        self.saved = self.tmp / "statusline-input.json"
        self.now = int(time.time())

    def usage(self, pct, left=3600, **more):
        return {"five_hour": {"used_percentage": pct, "resets_at": self.now + left}, **more}

    def env(self, render):
        js = self.tmp / "render"
        js.write_text(render)
        return {**os.environ, "HOME": str(self.tmp), "USAGE_GATE_STATUS_FILE": str(self.saved),
                "STATUSLINE_NODE": "/bin/sh", "STATUSLINE_JS": str(js)}

    def tee(self, data, render="cat"):
        """What the wrapper prints; by default the stand-in echoes the JSON it is given."""
        text = data if isinstance(data, str) else json.dumps(data)
        r = subprocess.run([str(TEE)], input=text, capture_output=True, text=True,
                           env=self.env(render))
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def saved_pct(self):
        return json.loads(self.saved.read_text())["rate_limits"]["five_hour"]["used_percentage"]

    def test_saves_and_renders_its_input(self):
        data = {"session_id": "a", "rate_limits": self.usage(20)}
        self.assertEqual(json.loads(self.tee(data)), data)
        self.assertEqual(json.loads(self.saved.read_text()), data)

    def test_input_without_usage_keeps_the_saved_figures(self):
        self.tee({"rate_limits": self.usage(20)})
        for data in ({"session_id": "new"}, {"rate_limits": None}, {"rate_limits": {}}):
            with self.subTest(data=data):
                shown = json.loads(self.tee(data))
                self.assertEqual(shown["rate_limits"]["five_hour"]["used_percentage"], 20)
                self.assertEqual(self.saved_pct(), 20)

    def test_input_without_usage_is_not_saved_first(self):
        self.tee({"session_id": "new"})
        self.assertFalse(self.saved.exists())

    def test_newer_figures_win(self):
        for old, new, kept in ((self.usage(40), self.usage(30), 40),
                               (self.usage(40), self.usage(50), 50),
                               (self.usage(40), self.usage(30, 3601), 40),
                               (self.usage(90, 60), self.usage(2, 18_000), 2),
                               (self.usage(2, 18_000), self.usage(90, 60), 2)):
            with self.subTest(old=old, new=new):
                self.saved.unlink(missing_ok=True)
                self.tee({"rate_limits": old})
                self.tee({"rate_limits": new})
                self.assertEqual(self.saved_pct(), kept)

    def test_a_window_that_has_reset_stays_saved_but_is_not_shown(self):
        shown = json.loads(self.tee({"rate_limits": self.usage(95, -5)}))
        self.assertEqual(shown["rate_limits"], {})
        self.assertEqual(self.saved_pct(), 95)

    def test_a_corrupt_saved_file_is_replaced(self):
        self.saved.write_text('{"rate_lim')
        self.tee({"rate_limits": self.usage(20)})
        self.assertEqual(self.saved_pct(), 20)

    def test_a_failed_render_falls_back_after_saving(self):
        data = {"rate_limits": self.usage(20)}
        for render in ("exit 1", "exit 0", "echo partial; exit 3"):
            with self.subTest(render=render):
                self.saved.unlink(missing_ok=True)
                out = re.sub(r"\x1b\[[0-9;]*m", "", self.tee(data, render))
                self.assertRegex(out, r"^5h █░░░░ 20% \dh\d\dm  \(ccstatusline failed\)\n$")
                self.assertEqual(self.saved_pct(), 20)

    def test_a_hung_render_falls_back(self):
        start = time.monotonic()  # the one test that waits out the real RENDER_TIMEOUT, 5 s
        out = self.tee({"rate_limits": self.usage(20)}, "sleep 30")
        self.assertIn("(ccstatusline failed)", out)
        self.assertLess(time.monotonic() - start, 20)

    def test_input_that_is_not_json_never_fails_or_touches_the_saved_file(self):
        self.tee({"rate_limits": self.usage(20)})
        self.assertEqual(self.tee("nonsense", "exit 1"), "(ccstatusline failed)\n")
        self.assertEqual(self.saved_pct(), 20)

    def test_sessions_rendering_at_once_keep_the_highest_figure(self):
        env = self.env("cat")
        runs = [subprocess.Popen([str(TEE)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 env=env, text=True) for _ in range(12)]
        for pct, run in enumerate(runs, 30):
            run.stdin.write(json.dumps({"rate_limits": self.usage(pct)}))
            run.stdin.close()
        for run in runs:
            self.assertEqual(run.wait(timeout=30), 0)
        self.assertEqual(self.saved_pct(), 41)


if __name__ == "__main__":
    unittest.main()
