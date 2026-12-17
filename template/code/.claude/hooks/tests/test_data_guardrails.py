"""data_guardrails.py, run as Claude Code runs it: tool-call JSON on stdin.

The sandbox's main checkout `repo` is on main, with a worktree `SW-12` at
repo/.claude/worktrees/SW-12."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from gitsandbox import HERE, GitSandbox

sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent))
import data_guardrails  # noqa: E402

HOOK = HERE.parent / "data_guardrails.py"
CONFIG = ".claude/data-guardrails.json"


class DataGuardrails(unittest.TestCase):
    def setUp(self):
        self.s = GitSandbox()
        self.addCleanup(self.s.close)

    def worktree(self):
        return self.s.worktree("SW-12", start="main")

    def hook(self, command=None, cwd=None, tool="Bash", tool_input=None, env=None):
        payload = json.dumps({"tool_name": tool,
                              "tool_input": tool_input or {"command": command},
                              "cwd": str(cwd or self.s.repo)})
        return self.s.run([HOOK], input=payload, timeout=20, env=env)

    def blocked(self, command, *words, cwd=None, tool="Bash", tool_input=None, env=None):
        out = self.hook(command, cwd, tool, tool_input, env)
        call = tool_input or command
        self.assertEqual(out.returncode, 2, f"{call!r} was allowed: {out.stdout}")
        self.assertTrue(out.stderr.startswith("BLOCKED"), out.stderr)
        for word in words:
            self.assertIn(word, out.stderr)
        return out

    def allowed(self, command, cwd=None, tool="Bash", tool_input=None, env=None):
        out = self.hook(command, cwd, tool, tool_input, env)
        call = tool_input or command
        self.assertEqual(out.returncode, 0, f"{call!r} was blocked: {out.stderr}")
        return out


class CopiesIntoAWorktree(DataGuardrails):
    def test_a_copy_of_the_main_checkouts_env_is_blocked_naming_the_fix(self):
        wt = self.worktree()
        self.blocked("cp ../../../.env .env", "local-only", "scripts/setup", cwd=wt)

    def test_the_refusals_fix_as_worded_passes(self):
        """The refusal says: run scripts/setup in the worktree, which writes the env."""
        wt = self.worktree()
        self.allowed("scripts/setup", cwd=wt)

    def test_a_link_is_blocked(self):
        wt = self.worktree()
        for command in ("ln -s ../../../.env .env", "ln ../../../.env .env",
                        "ln -s ../../../.env"):
            with self.subTest(command):
                self.blocked(command, "local-only", cwd=wt)

    def test_from_the_main_checkout_with_no_cd(self):
        self.worktree()
        for command in ("cp .env .claude/worktrees/SW-12/.env",
                        "cp .env .claude/worktrees/SW-12/",
                        "cp .env .claude/worktrees/SW-12"):
            with self.subTest(command):
                self.blocked(command, "SW-12")

    def test_a_cd_cannot_hide_it(self):
        self.worktree()
        self.blocked("cd .claude/worktrees/SW-12 && cp ../../../.env .env", "SW-12")

    def test_redirections_are_not_the_destination(self):
        wt = self.worktree()
        self.blocked("cp ../../../.env .env 2>/dev/null", "local-only", cwd=wt)
        self.allowed("cp ../../../README.md x 2>/dev/null", cwd=wt)

    def test_each_copying_program_is_read(self):
        wt = self.worktree()
        for command in ("mv ../../../.env .env", "install -m 600 ../../../.env .env",
                        "rsync -a ../../../.env .env", "cp -t . ../../../.env",
                        "cp --target-directory=. ../../../.env.local",
                        "cp -- ../../../.env .env", "cp a ../../../.env.prod dir/"):
            with self.subTest(command):
                self.blocked(command, "local-only", cwd=wt)

    def test_every_gnu_spelling_of_the_target_directory_is_read(self):
        """#189 fix 1: GNU cp, mv, ln and install take -t in a cluster, its value
        attached or next, and any unambiguous prefix of --target-directory."""
        wt = self.worktree()
        for program in ("cp", "mv", "ln", "install"):
            for target in ("-vt .", "-t.", "-vt.", "--target .", "--t .", "--targ=.",
                           "--target-directory .", "--target-directory=."):
                command = f"{program} {target} ../../../.env"
                with self.subTest(command):
                    self.blocked(command, "local-only", cwd=wt)

    def test_a_short_options_value_is_not_a_path(self):
        """S takes a value in each, and g, m, o in install (their --help); a value
        attached in the cluster takes the rest of it, so its t is no target."""
        wt = self.worktree()
        # suffix "t", so x is a source and ../../../.env the destination, not -t x
        self.allowed("cp -St x ../../../.env", cwd=wt)
        self.allowed("install -mt x ../../../.env", cwd=wt)
        self.blocked("cp -S .bak ../../../.env .env", "local-only", cwd=wt)
        self.blocked("install -m 600 -o me -g us ../../../.env .env", "local-only", cwd=wt)
        self.blocked("install -vm600 ../../../.env .env", "local-only", cwd=wt)
        self.blocked("cp --suf .bak ../../../.env .env", "local-only", cwd=wt)
        self.blocked("cp --backup ../../../.env .env", "local-only", cwd=wt)

    def test_a_wrapper_does_not_hide_the_copy(self):
        wt = self.worktree()
        for command in ("sudo cp ../../../.env .", "sudo -u root -- cp ../../../.env .",
                        "command cp ../../../.env .", "env cp ../../../.env .",
                        "env -u X A=1 cp ../../../.env .", "exec cp ../../../.env .",
                        "exec -a name cp ../../../.env .", "sudo env command cp ../../../.env ."):
            with self.subTest(command):
                self.blocked(command, "local-only", cwd=wt)

    def test_a_value_taking_option_after_the_destination_does_not_move_it(self):
        """#189 fix 2: GNU programs and rsync read options after operands too."""
        self.worktree()
        for command in ("rsync -av .env .claude/worktrees/SW-12/ --timeout 30",
                        "rsync .env .claude/worktrees/SW-12/ --bwlimit 1m --port 9",
                        "rsync .env .claude/worktrees/SW-12/ -B 1024",
                        "cp .env .claude/worktrees/SW-12/ -S .bak",
                        "cp .env .claude/worktrees/SW-12/ --suffix .bak",
                        "mv .env .claude/worktrees/SW-12/ --suffix .bak",
                        "ln .env .claude/worktrees/SW-12/ -S .bak",
                        "install .env .claude/worktrees/SW-12/ -m 600 --owner me"):
            with self.subTest(command):
                self.blocked(command, "SW-12")

    def test_rsyncs_aliases_and_newer_options_take_their_value(self):
        """#189 fix 3: the `aka` aliases, and options newer rsyncs add (3.4.2
        --compress-threads, 3.5.2 --nice, upstream's man page)."""
        self.worktree()
        for option in ("--zc zstd", "--zl 3", "--cc xxh64", "--zt 2",
                       "--compress-threads 2", "--nice 19", "--skip-dir-with x",
                       "--stream-size 9"):
            command = f"rsync -a .env .claude/worktrees/SW-12/ {option}"
            with self.subTest(command):
                self.blocked(command, "SW-12")

    def test_envrc_and_an_env_folder_are_env_files(self):
        wt = self.worktree()
        self.blocked("cp ../../../.envrc .envrc", "local-only", cwd=wt)
        self.blocked("cp -r ../../../.env.d .", "local-only", cwd=wt)

    def test_the_wrapper_forms_it_does_not_read_pass(self):
        """Its docstring's "What it can't see": other wrappers and env -S."""
        wt = self.worktree()
        for command in ("nice cp ../../../.env .", "env -S 'cp ../../../.env .'"):
            with self.subTest(command):
                self.allowed(command, cwd=wt)

    def test_a_source_whose_place_cant_be_told_is_outside(self):
        wt = self.worktree()
        self.blocked('cp "$MAIN/.env" .env', "local-only", cwd=wt)

    def test_an_env_file_inside_the_same_worktree_passes(self):
        wt = self.worktree()
        self.allowed("cp .env .env.bak", cwd=wt)
        self.allowed("cp .env.bak .env", cwd=wt)

    def test_another_worktrees_env_is_outside(self):
        wt = self.worktree()
        self.s.worktree("SW-13", start="main")
        self.blocked("cp ../SW-13/.env .env", "SW-12", cwd=wt)


class SafeNames(DataGuardrails):
    def test_the_built_in_safe_names_pass_from_outside(self):
        wt = self.worktree()
        for name in (".env.example", ".env.sample", ".env.template"):
            with self.subTest(name):
                self.allowed(f"cp ../../../{name} .env", cwd=wt)

    def test_a_name_the_project_lists_passes_and_only_then(self):
        command = "cp ../../../.env.test .env.test"
        wt = self.worktree()
        self.blocked(command, "local-only", cwd=wt)
        self.s.commit("config", {CONFIG: json.dumps({"safe_env_files": [".env.test"]})})
        self.s.git("merge", "--quiet", "main", cwd=wt)
        self.allowed(command, cwd=wt)

    def test_the_config_is_read_from_claude_project_dir_first(self):
        command = "cp ../../../.env.test .env.test"
        wt = self.worktree()
        (self.s.root / "project").mkdir()
        (self.s.root / "project" / ".claude").mkdir()
        (self.s.root / CONFIG.replace(".claude", "project/.claude")).write_text(
            json.dumps({"safe_env_files": [".env.test"]}))
        self.allowed(command, cwd=wt,
                     env={"CLAUDE_PROJECT_DIR": str(self.s.root / "project")})
        self.blocked(command, cwd=wt, env={"CLAUDE_PROJECT_DIR": str(self.s.root)})


class BrokenConfig(DataGuardrails):
    def test_a_malformed_config_is_reported_and_never_blocks(self):
        wt = self.worktree()
        for text in ("{not json", "[]", '{"safe_env_files": ".env.test"}'):
            with self.subTest(text):
                (wt / CONFIG).parent.mkdir(exist_ok=True)
                (wt / CONFIG).write_text(text)
                out = self.allowed("cp ../../../.env.example .env", cwd=wt)
                note = json.loads(out.stdout)["systemMessage"]
                self.assertIn("data-guardrails.json", note)

    def test_the_built_in_rule_still_holds_beside_a_malformed_config(self):
        wt = self.worktree()
        (wt / CONFIG).parent.mkdir(exist_ok=True)
        (wt / CONFIG).write_text("{not json")
        self.blocked("cp ../../../.env .env", "local-only", cwd=wt)


class Writes(DataGuardrails):
    def test_a_write_of_an_env_file_in_a_worktree_is_blocked(self):
        for tool in ("Write", "Edit"):
            with self.subTest(tool):
                path = f"{self.s.repo.as_posix()}/.claude/worktrees/SW-12/.env"
                self.blocked(None, "local-only", tool=tool,
                             tool_input={"file_path": path})

    def test_a_write_of_the_main_checkouts_env_passes(self):
        self.allowed(None, tool="Write", tool_input={"file_path": f"{self.s.repo}/.env"})

    def test_a_write_of_a_safe_name_in_a_worktree_passes(self):
        path = f"{self.s.repo.as_posix()}/.claude/worktrees/SW-12/.env.example"
        self.allowed(None, tool="Write", tool_input={"file_path": path})


class Unrelated(DataGuardrails):
    def test_unrelated_commands_pass(self):
        wt = self.worktree()
        for command in ("cp README.md /tmp/x", "cat .env", "cat ../../../.env",
                        "cp ../../../.env /tmp/x", "echo cp ../../../.env .env",
                        "git status", ""):
            with self.subTest(command):
                self.allowed(command, cwd=wt)

    def test_an_unrelated_call_never_reads_the_config(self):
        wt = self.worktree()
        (wt / CONFIG).parent.mkdir(exist_ok=True)
        (wt / CONFIG).write_text("{not json")
        self.assertEqual(self.allowed("cp README.md x", cwd=wt).stdout, "")


REMOTE = "postgres://u:p@db.prod.example.com/app"


class DestructiveOperations(DataGuardrails):
    """#190: a listed operation that could reach a database other than a local one."""

    def test_a_remote_reset_is_blocked_naming_the_operation_and_the_fix(self):
        out = self.blocked(f"DATABASE_URL={REMOTE} npx prisma migrate reset",
                           "prisma migrate reset", "own env var", "localhost")
        self.assertIn("Production data is untouchable", out.stderr)

    def test_the_refusals_fix_as_worded_passes(self):
        """The refusal says: its own env var, naming a database on a local host."""
        self.allowed("RESET_DATABASE_URL=postgres://u:p@localhost/app_test "
                     "npx prisma migrate reset")
        self.allowed('psql "$RESET_DATABASE_URL" -c "TRUNCATE users"')

    def test_database_url_alone_triggers_it(self):
        self.blocked('psql "$DATABASE_URL" -c "TRUNCATE users"', "TRUNCATE",
                     "DATABASE_URL")
        self.blocked("DATABASE_URL=postgres://localhost/app npx prisma migrate reset",
                     "DATABASE_URL")

    def test_each_way_of_naming_a_host(self):
        for command in ('psql -h db.prod.example.com -c "DROP TABLE t"',
                        'psql --host=db.prod.example.com -c "DROP TABLE t"',
                        'psql --host db.prod.example.com -c "DROP TABLE t"',
                        'psql -hdb.prod.example.com -c "DROP TABLE t"',
                        'psql "host=db.prod.example.com dbname=app" -c "DROP TABLE t"',
                        f'psql "{REMOTE}" -c "DROP TABLE t"',
                        'psql postgres://db.prod.example.com:5432/app -c "drop table t"',
                        'psql "host=localhost,db.prod.example.com" -c "DROP TABLE t"',
                        'sudo -u postgres psql -h db.prod.example.com -c "DROP TABLE t"'):
            with self.subTest(command):
                self.blocked(command, "db.prod.example.com")

    def test_a_host_that_cant_be_told_is_not_local(self):
        self.blocked('psql -h "$PGHOST_PROD" -c "DROP TABLE t"', "$PGHOST_PROD")

    def test_a_local_target_passes(self):
        for command in ('psql -h localhost -c "DROP TABLE t"',
                        "dropdb -h 127.0.0.1 test_db",
                        'psql -h /var/run/postgresql -c "DROP TABLE t"',
                        'psql -h ::1 -c "DROP TABLE t"',
                        'psql "postgres://u@[::1]:5432/app" -c "DROP TABLE t"',
                        'psql "postgres://u@localhost:5432/app" -c "DROP TABLE t"',
                        'psql "postgresql:///app?host=/var/run/postgresql" -c "DROP TABLE t"',
                        'psql "host=127.0.0.1 dbname=app" -c "DROP TABLE t"',
                        'psql -h localhost -c "DROP TABLE t; insert into l values (\'https://x.com\')"'):
            with self.subTest(command):
                self.allowed(command)

    def test_each_starting_operation_is_blocked(self):
        for command in ('psql -h db.prod.example.com -c "drop database app"',
                        'psql -h db.prod.example.com -c "DROP SCHEMA public CASCADE"',
                        'mysql -h db.prod.example.com -e "TRUNCATE users"',
                        'psql -h db.prod.example.com -c"truncate users"',
                        f"DATABASE_URL={REMOTE} npx prisma db push --force-reset",
                        f"DATABASE_URL={REMOTE} npx prisma db push --accept-data-loss "
                        "--force-reset",
                        f"DATABASE_URL={REMOTE} pnpm prisma --schema x.prisma migrate reset",
                        f"DATABASE_URL={REMOTE} bin/rails db:drop",
                        f"DATABASE_URL={REMOTE} bundle exec rails db:reset",
                        "dropdb -h db.prod.example.com app",
                        f"DATABASE_URL={REMOTE} alembic downgrade base",
                        f"DATABASE_URL={REMOTE} alembic -c alembic.ini downgrade base",
                        f"export DATABASE_URL={REMOTE} && npx prisma migrate reset",
                        f"env DATABASE_URL={REMOTE} npx prisma migrate reset"):
            with self.subTest(command):
                self.blocked(command, "could reach")

    def test_a_non_destructive_command_passes(self):
        for command in ('psql "$DATABASE_URL" -c "select 1"',
                        'psql "$DATABASE_URL" -c "DROP INDEX i; DROP VIEW v"',
                        f"DATABASE_URL={REMOTE} npx prisma migrate deploy",
                        f"DATABASE_URL={REMOTE} npx prisma db push",
                        f"DATABASE_URL={REMOTE} alembic downgrade -1",
                        f"DATABASE_URL={REMOTE} rails db:migrate",
                        'mysql -h db.prod.example.com -e "SELECT TRUNCATE(1.23, 1)"',
                        "psql -h db.prod.example.com -c \"select 'drop_table'\""):
            with self.subTest(command):
                self.allowed(command)


class DestructiveHeredocs(DataGuardrails):
    def test_a_heredoc_fed_to_a_client_is_scanned(self):
        self.blocked("psql \"$DATABASE_URL\" <<'SQL'\nDROP TABLE t;\nSQL", "DROP TABLE")
        self.blocked("psql -h db.prod.example.com <<SQL\nTRUNCATE users;\nSQL",
                     "db.prod.example.com")
        self.allowed("psql -h localhost <<SQL\nDROP TABLE t;\nSQL")
        self.allowed("psql \"$DATABASE_URL\" <<'SQL'\nselect 1;\nSQL")

    def test_a_commit_message_heredoc_passes(self):
        self.allowed("git commit -F - <<'EOF'\nStop DROP TABLE on DATABASE_URL\nEOF")
        self.allowed('git commit -m "$(cat <<\'EOF\'\nprisma migrate reset vs '
                     'DATABASE_URL\nEOF\n)"')

    def test_pairing_cant_hide_a_body(self):
        for command in ('psql "$DATABASE_URL" 2>&1 <<SQL',
                        'psql "$DATABASE_URL" &>/dev/null <<SQL',
                        'psql "$DATABASE_URL" $(echo -q) <<SQL',
                        'psql "$DATABASE_URL" -f - < /dev/null; cat <<SQL'):
            with self.subTest(command):
                self.blocked(command + "\nDROP TABLE x;\nSQL", "DROP TABLE")

    def test_a_body_piped_to_a_client_is_read(self):
        self.blocked('cat <<EOF | psql "$DATABASE_URL"\nDROP TABLE t;\nEOF', "DROP TABLE")
        # a gap the docstring names: the client is inside a wrapper not read
        self.allowed('cat <<EOF | bash -c "psql $DATABASE_URL"\nDROP TABLE t;\nEOF')

    def test_a_body_is_read_when_the_command_line_cant_be(self):
        self.blocked('psql "$DATABASE_URL" <<SQL\nDROP TABLE x;\nSQL\necho "open',
                     "DROP TABLE")


class DestructiveMessages(DataGuardrails):
    def test_messages_are_not_commands(self):
        for command in ('git commit -m "prisma migrate reset against DATABASE_URL"',
                        'gh issue comment 1 --body "DROP TABLE t on DATABASE_URL"',
                        f'gh pr create --body "TRUNCATE via {REMOTE}"',
                        'echo "DROP TABLE t" && echo $DATABASE_URL'):
            with self.subTest(command):
                self.allowed(command)


class ProjectOperations(DataGuardrails):
    def test_a_projects_own_operations_count(self):
        command = "DATABASE_URL=x scripts/reset-db"
        self.allowed(command)
        self.s.commit("config", {CONFIG: json.dumps(
            {"destructive_commands": ["scripts/reset-db"]})})
        self.blocked(command, "scripts/reset-db")
        self.blocked("DATABASE_URL=x ./scripts/reset-db --yes", "scripts/reset-db")
        self.allowed("scripts/reset-db")

    def test_a_bad_list_is_reported_and_ignored(self):
        self.s.commit("config", {CONFIG: json.dumps({"destructive_commands": "x"})})
        self.blocked("DATABASE_URL=x npx prisma migrate reset")
        out = self.allowed("DATABASE_URL=x scripts/reset-db")
        self.assertIn("destructive_commands", json.loads(out.stdout)["systemMessage"])

    def test_a_call_naming_no_target_never_reads_the_config(self):
        (self.s.repo / CONFIG).parent.mkdir(exist_ok=True)
        (self.s.repo / CONFIG).write_text("{not json")
        self.assertEqual(self.allowed("psql -c 'DROP TABLE t'").stdout, "")


class DestructiveSpeed(DataGuardrails):
    def test_a_long_command_line_reads_in_linear_time(self):
        """Each call reads the whole command line, so a long one stays fast. (A
        megabyte takes seconds in commands()' shlex, shared with git_guardrails.)"""
        big = 30000
        for command in ("psql -h localhost -c '" + "DROP " * big + "'",
                        "psql -h localhost <<SQL\n" + "x://" * big + "\nSQL",
                        "npx prisma " + "-x " * big + "migrate",
                        "psql " + "host=" * big):
            with self.subTest(command[:20]):
                start = time.monotonic()
                self.hook(command)
                self.assertLess(time.monotonic() - start, 3.0)


class DestructiveFixRound1(DataGuardrails):
    """#190 fix round 1: forms the first build let through or blocked wrongly."""

    def test_a_substitution_in_a_clients_command_hides_nothing(self):
        for command in ("psql $(heroku config:get DATABASE_URL) <<SQL\nDROP TABLE t;\nSQL",
                        "psql $(heroku config:get DATABASE_URL) -c 'DROP TABLE t'",
                        "psql `heroku config:get DATABASE_URL` -c 'DROP TABLE t'",
                        "psql -h prod.example.com -U $(whoami) -c 'DROP TABLE t'",
                        "DATABASE_URL=$(heroku config:get DATABASE_URL -a prod) "
                        "npx prisma migrate reset --force"):
            with self.subTest(command):
                self.blocked(command, "could reach")

    def test_a_reserved_word_before_a_client_hides_nothing(self):
        for command in ('for t in a b; do psql -h prod -c "DROP TABLE $t"; done',
                        "if x; then psql -h prod -c 'DROP TABLE t'; fi",
                        "if x; then :; else psql -h prod -c 'DROP TABLE t'; fi",
                        "while x; do psql -h prod -c 'TRUNCATE t'; done",
                        "time psql -h prod -c 'DROP TABLE t'",
                        "! psql -h prod -c 'DROP TABLE t'",
                        "{ psql -h prod -c 'DROP TABLE t'; }",
                        "(psql -h prod -c 'DROP TABLE t')"):
            with self.subTest(command):
                self.blocked(command, "prod")

    def test_a_here_string_fed_to_a_client_is_read(self):
        for command in ("psql \"$DATABASE_URL\" <<< 'TRUNCATE t'",
                        'mysql -hprod app <<< "DROP TABLE t"'):
            with self.subTest(command):
                self.blocked(command, "could reach")
        self.allowed("psql -h localhost <<< 'TRUNCATE t'")

    def test_host_options_are_read_only_where_they_name_a_host(self):
        for command in ("sqlite3 -header dev.db 'DROP TABLE t'",
                        "sqlite3 -html dev.db 'DROP TABLE t'",
                        "npx prisma migrate reset -h",
                        "rails -h db:drop"):
            with self.subTest(command):
                self.allowed(command)
        for command in ("dropdb -h prod app", "mysql --host prod -e 'DROP TABLE t'",
                        "psql -hprod -c 'DROP TABLE t'"):
            with self.subTest(command):
                self.blocked(command, "prod")

    def test_many_clients_and_bodies_read_in_linear_time(self):
        for command in ("psql -h localhost <<E\nDROP TABLE t\nE\n" * 4000,
                        "export A=1;" * 4000 + "psql -h localhost -c 'DROP TABLE t';" * 4000):
            with self.subTest(command[:20]):
                start = time.monotonic()
                self.allowed(command)
                self.assertLess(time.monotonic() - start, 4.0)

    def test_a_runner_alone_does_not_open_bodies_to_the_scan(self):
        self.allowed("yarn build && git commit -F - <<EOF\nStop DROP TABLE on "
                     "DATABASE_URL\nEOF")
        self.blocked(f"DATABASE_URL={REMOTE} bundle exec rails db:reset", "db:reset")


class DestructiveFixRound2(DataGuardrails):
    """#190 fix round 2: operations as the shell passes them; `inside` per command."""

    def test_an_operation_is_read_in_the_words_as_the_shell_passes_them(self):
        for command in ("psql -h prod -c DROP\\ TABLE\\ t", "psql -h prod -c TRUNCATE\\ t",
                        "psql -hprod -cTRUNCATE\\ t",
                        "mysql -h prod -e DROP\\ DATABASE\\ app",
                        'psql -h prod -c "DROP"" TABLE t"'):
            with self.subTest(command):
                self.blocked(command, "prod")

    def test_an_assignments_substitution_is_not_inside_the_next_command(self):
        self.allowed("DB=$(grep DATABASE_URL .env.test); "
                     "psql -h localhost -c 'DROP TABLE t'")

    def test_a_url_read_into_another_variable_is_not_seen(self):
        # a gap the docstring names; the written rule covers it
        self.allowed("x=$(heroku config:get DATABASE_URL); psql $x -c 'DROP TABLE t'")


class DestructiveDocstring(unittest.TestCase):
    def test_it_names_the_operations_gaps(self):
        doc = HOOK.read_text()
        for gap in ("reads the host or the operation itself",
                    'cat <<EOF | psql "$DATABASE_URL"',
                    "an env var other than DATABASE_URL"):
            self.assertIn(gap, doc)


# `-S, --suffix=SUFFIX` (GNU) or `--block-size=SIZE, -B` (rsync): a long option that
# takes a value (`[=X]`: an optional one), its short letter, and an `(aka --zc)` alias
HELP_OPTION = re.compile(r"^\s*(?:-(\S), )?--([a-z][a-z-]*)(\[?=)[^\s,]*(?:, -(\S))?"
                         r"(?:.*\(aka --([a-z-]+)\))?")
SNAPSHOTS = HERE / "help"  # <program>.txt: its --help, LC_ALL=C, from the version below
# the first line of `<program> --version` where each snapshot was taken (Ubuntu 22.04;
# its rsync is the distro's build 3.2.8-0ubuntu0.22.04.1: upstream has no 3.2.8)
SNAPSHOT_VERSION = {
    "cp": "cp (GNU coreutils) 8.32",
    "mv": "mv (GNU coreutils) 8.32",
    "ln": "ln (GNU coreutils) 8.32",
    "install": "install (GNU coreutils) 8.32",
    "rsync": "rsync  version 3.2.8  protocol version 31",
}


def help_options(text):
    """({long name: "required" or "optional"}, the short letters taking a value) of
    a --help text."""
    longs, shorts = {}, set()
    for line in text.split("\n"):
        found = HELP_OPTION.match(line)
        if found:
            kind = "optional" if found.group(3) == "[=" else "required"
            longs[found.group(2)] = kind
            if found.group(5):
                longs[found.group(5)] = kind
            shorts.update(c for c in (found.group(1), found.group(4)) if c)
    return longs, shorts


def live_help(program):
    """program's --help on this machine when its --version is the snapshot's, else
    None."""
    if not shutil.which(program):
        return None
    version = subprocess.run([program, "--version"], capture_output=True, text=True)
    lines = version.stdout.split("\n")
    if version.returncode != 0 or lines[0] != SNAPSHOT_VERSION[program]:
        return None
    return subprocess.run([program, "--help"], capture_output=True, text=True,
                          env={**os.environ, "LC_ALL": "C"}).stdout


class OptionTables(unittest.TestCase):
    """#189 fixes 2 and 3: each copier's table holds every option its --help says
    takes a value, so that value is never read as a path. Checked against the
    snapshot, so the result depends on the repo alone, and against the machine's own
    --help only when its version is the snapshot's."""

    def assert_covers(self, program, text):
        options = data_guardrails.COPIERS[program]
        longs, shorts = help_options(text)
        self.assertTrue(longs, f"no options read from {program}'s --help")
        for name, kind in longs.items():
            self.assertEqual(options.long.get(name), kind, f"{program} --{name}")
        self.assertLessEqual(shorts, set(options.short_value), program)

    def test_every_copier_has_a_snapshot(self):
        self.assertEqual(sorted(SNAPSHOT_VERSION), sorted(data_guardrails.COPIERS))

    def test_each_value_taking_option_in_the_snapshot_is_in_the_table(self):
        for program in SNAPSHOT_VERSION:
            with self.subTest(program):
                self.assert_covers(program, (SNAPSHOTS / f"{program}.txt").read_text())

    def test_another_version_on_the_machine_is_not_compared(self):
        """A newer rsync, with an option no table has, leaves the result alone."""
        with tempfile.TemporaryDirectory() as bin_dir:
            fake = Path(bin_dir) / "rsync"
            fake.write_text("#!/bin/sh\n"
                            "case $1 in --version) echo 'rsync  version 9.9.9';;\n"
                            "*) echo '--brand-new=X  an option no table has';; esac\n")
            fake.chmod(0o755)
            path = os.environ["PATH"]
            os.environ["PATH"] = f"{bin_dir}{os.pathsep}{path}"
            try:
                self.assertIsNone(live_help("rsync"))
            finally:
                os.environ["PATH"] = path

    def test_the_machines_help_matches_when_its_version_is_the_snapshots(self):
        for program in SNAPSHOT_VERSION:
            with self.subTest(program):
                text = live_help(program)
                if text is None:
                    self.skipTest(f"{program} here is not {SNAPSHOT_VERSION[program]!r}")
                self.assert_covers(program, text)


class ItsDocstring(unittest.TestCase):
    def test_it_names_what_it_cant_see(self):
        doc = HOOK.read_text()
        for gap in ("done by a script", "renamed after copying", "echo DATABASE_URL=… >"):
            self.assertIn(gap, doc)


if __name__ == "__main__":
    unittest.main()
