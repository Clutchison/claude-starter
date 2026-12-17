"""shell_commands, called directly (#188): commands(), one record per simple command
with the directories it may run in, and heredocs(), each heredoc's body paired with
the words of the command that reads it."""
import sys
import time
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import shell_commands  # noqa: E402

START = "/start"


def records(command):
    return list(shell_commands.commands(command, START))


def only(command):
    """The one record command yields."""
    found = records(command)
    if len(found) != 1:
        raise AssertionError(f"{command!r} gave {len(found)} records: {found}")
    return found[0]


def where(command, first):
    """The dirs of the record whose argv starts with first."""
    return next(r.dirs for r in records(command) if r.argv[:2] == first)


GROWTH = 8.0


def tick():
    """The process clock's step: the first change it shows (about 15.6 ms on Windows,
    a microsecond or less on Linux)."""
    start = time.process_time()
    while (now := time.process_time()) == start:
        pass
    return now - start


def growth(read, make, n, runs=5):
    """How many times longer read(make(4 * n)) takes than read(make(n)), each timed
    as the best of runs in this process's CPU time. A linear reader gives about 4 and
    a quadratic one about 16; tests assert it is under GROWTH, their geometric middle,
    so noise of up to 2x either way can't reach it (#208). A mild quadratic stays
    under it: the ratio (4L + 16Q) / (L + Q) reaches 8 only when the quadratic part
    Q at size n is half the linear part L.
    It is a ratio, not an absolute time, because a loaded or slower machine slows
    both sizes alike. The runs of the two sizes interleave, so a slow phase on a
    shared machine hits both sizes, and the best of runs sheds a run that a
    collection or a context switch slowed. A small run that reads under two clock
    ticks doubles n and measures again, rather than dividing by zero or one tick.
    Choose n so that read(make(n)) takes tens of milliseconds."""
    floor = 2 * tick()
    while True:
        small, large = make(n), make(4 * n)
        smalls, larges = [], []
        for _ in range(runs):
            for text, times in ((small, smalls), (large, larges)):
                start = time.process_time()
                read(text)
                times.append(time.process_time() - start)
        if min(smalls) >= floor:
            return min(larges) / min(smalls)
        n *= 2


class Growth(unittest.TestCase):
    def test_a_small_run_under_two_ticks_grows_n(self):
        sizes = []

        def read(size):
            """Takes no time below size 8, then 2 ms of CPU time per unit of size."""
            sizes.append(size)
            if size >= 8:
                end = time.process_time() + size / 500
                while time.process_time() < end:
                    pass
        self.assertLess(growth(read, lambda n: n, 1), GROWTH)
        self.assertLessEqual({1, 2, 4, 8, 32}, set(sizes))


class Directories(unittest.TestCase):
    def test_cd_and_carries_to_the_next_command(self):
        self.assertEqual(where("cd a && git status", ["git", "status"]), {"/start/a"})

    def test_cd_or_leaves_both_directories(self):
        self.assertEqual(where("cd a || git status", ["git", "status"]),
                         {"/start", "/start/a"})

    def test_a_cd_ends_with_its_subshell(self):
        command = "(cd a; git x); git y"
        self.assertEqual(where(command, ["git", "x"]), {"/start/a"})
        self.assertEqual(where(command, ["git", "y"]), {"/start"})


class Assignments(unittest.TestCase):
    def test_leading_assignments_are_not_argv(self):
        record = only("FOO=1 BAR=2 git x")
        self.assertEqual(record.argv, ["git", "x"])


class Words(unittest.TestCase):
    def test_a_heredoc_body_is_not_a_command(self):
        record = only("cat <<EOF\ngit push\nEOF")
        self.assertEqual(record.argv, ["cat", "<<", "EOF"])
        self.assertEqual(record.words, ["cat"])

    def test_redirections_leave_words(self):
        for command, words in (("cp a b 2>/dev/null", ["cp", "a", "b"]),
                               ("cmd 2>&1", ["cmd"]),
                               ("cmd &>log x", ["cmd", "x"]),
                               ("cmd >|out <in x >>log", ["cmd", "x"]),
                               ("cmd <<<'text' 0<&3 &>>log", ["cmd"]),
                               ("psql <<- SQL\n\tq\n\tSQL", ["psql"]),
                               ("psql <<-SQL\n\tq\n\tSQL", ["psql"])):
            with self.subTest(command):
                self.assertEqual(only(command).words, words)

    def test_a_spaced_fd_number_reads_as_the_redirections_fd(self):
        # a form not read: bash passes `2` as an argument here
        self.assertEqual(only("echo 2 > out").words, ["echo"])

    def test_process_substitution_is_not_a_command(self):
        # a form not read: `<(` stays a word, and its `)` ends the command
        self.assertEqual([r.argv for r in records("diff <(git a) x")],
                         [["diff", "<(", "git", "a"], ["x"]])

    def test_a_leading_redirection_keeps_a_last_number_word(self):
        self.assertEqual(only(">out 2").words, ["2"])

    def test_unparseable_quoting_yields_nothing(self):
        self.assertEqual(records("git commit -m 'oops"), [])


class Heredocs(unittest.TestCase):
    def heredocs(self, command):
        return list(shell_commands.heredocs(command))

    def test_body_pairs_with_the_reading_commands_words(self):
        self.assertEqual(self.heredocs("psql \"$DATABASE_URL\" <<'SQL'\nDROP TABLE t;\nSQL"),
                         [(["psql", "$DATABASE_URL"], "DROP TABLE t;\n")])

    def test_dash_forms_end_at_a_tab_indented_delimiter(self):
        for command in ("psql <<-SQL\n\tDROP TABLE t;\n\tSQL\necho after",
                        "psql <<- SQL\n\tDROP TABLE t;\n\tSQL\necho after"):
            with self.subTest(command):
                self.assertEqual(self.heredocs(command), [(["psql"], "DROP TABLE t;\n")])

    def test_a_redirection_after_the_delimiter_is_not_a_word(self):
        self.assertEqual(self.heredocs("psql <<SQL >out.txt\nselect 1;\nSQL"),
                         [(["psql"], "select 1;\n")])

    def test_in_a_pipeline_the_body_goes_to_the_command_holding_the_heredoc(self):
        self.assertEqual(self.heredocs("cat <<EOF | psql x\nDROP TABLE t;\nEOF"),
                         [(["cat"], "DROP TABLE t;\n")])

    def test_bodies_pair_in_order(self):
        command = "psql a <<A; psql b <<B\none\nA\ntwo\nB"
        self.assertEqual(self.heredocs(command), [(["psql", "a"], "one\n"),
                                                  (["psql", "b"], "two\n")])

    def test_each_body_pairs_with_the_command_that_opened_it(self):
        for opening, delimiter in (("<<\\EOF", "EOF"), ("<<'END SQL'", "END SQL"),
                                   ("<<2X", "2X"), ('<<"E"', "E"), ("<< -x", "-x")):
            command = f"cat {opening}\nx y\n{delimiter}\npsql <<SQL\nDROP TABLE t;\nSQL"
            with self.subTest(command):
                self.assertEqual(self.heredocs(command), [(["cat"], "x y\n"),
                                                          (["psql"], "DROP TABLE t;\n")])

    def test_a_quoted_marker_opens_no_heredoc(self):
        for command in ('echo "<<EOF"; psql <<SQL\nDROP TABLE t;\nSQL',
                        "echo '<<' SQL; psql <<SQL\nDROP TABLE t;\nSQL",
                        'echo "a\n<<EOF b"; psql <<SQL\nDROP TABLE t;\nSQL'):
            with self.subTest(command):
                self.assertEqual(self.heredocs(command), [(["psql"], "DROP TABLE t;\n")])

    def test_a_heredoc_in_a_quoted_command_substitution_goes_to_its_command(self):
        for body in ('Say "hi\n', 'Fix "foo"\n', "it's\n"):
            command = f"""git commit -m "$(cat <<'EOF'\n{body}EOF\n)" && psql x"""
            with self.subTest(body):
                self.assertEqual(self.heredocs(command), [(["cat"], body)])
        self.assertEqual(self.heredocs("x=`psql <<SQL\nDROP TABLE t;\nSQL\n`"),
                         [(["psql"], "DROP TABLE t;\n")])

    def test_a_hash_inside_a_word_starts_no_comment(self):
        self.assertEqual(self.heredocs("curl http://x/#frag <<EOF\ngit status\nEOF"),
                         [(["curl", "http://x/#frag"], "git status\n")])
        self.assertEqual(self.heredocs("# psql <<SQL\necho hi"), [])

    def test_shifts_and_here_strings_open_no_heredoc(self):
        for command in ("echo $((1<<2))\nDROP TABLE t;", "((x <<= 1))\nDROP TABLE t;",
                        "cat <<<SQL\nDROP TABLE t;"):
            with self.subTest(command):
                self.assertEqual(self.heredocs(command), [])

    def test_a_backslash_newline_joins_the_lines(self):
        self.assertEqual(self.heredocs("psql \\\n  <<SQL\nDROP TABLE t;\nSQL"),
                         [(["psql"], "DROP TABLE t;\n")])

    def test_a_substitution_is_one_word_of_the_command_holding_it(self):
        for command, words in (
                ("psql $(heroku config:get DATABASE_URL) <<SQL", ["psql", "$(…)"]),
                ("psql <<SQL $(cat url)", ["psql", "$(…)"]),
                ("psql <<SQL `cat url`", ["psql", "`…`"]),
                ("cat <<SQL $((1+(2)))", ["cat", "$((…))"]),
                ("echo $((1<<2)) <<SQL", ["echo", "$((…))"]),
                ('psql "x$(cat url)y" <<SQL', ["psql", "x$(…)y"]),
                ("psql $(cat <<A\nurl\nA\n) <<SQL", ["psql", "$(…)"])):
            with self.subTest(command):
                self.assertEqual(self.heredocs(command + "\nDROP TABLE t;\nSQL")[-1],
                                 (words, "DROP TABLE t;\n"))

    def test_quoted_parens_and_parameters_are_words(self):
        for command, words in (('echo "$(echo ")" <<E\nb\nE\n)"', ["echo", ")"]),
                               ("echo ${x:-)} <<E\nb\nE", ["echo", "${x:-)}"]),
                               ("{ cat <<E; }\nb\nE", ["cat"]),
                               ("if psql <<E; then :; fi\nb\nE", ["psql"])):
            with self.subTest(command):
                self.assertEqual(self.heredocs(command), [(words, "b\n")])

    def test_a_function_definition_reads_its_name_as_a_word(self):
        # a form not read: bash runs `cat` alone
        self.assertEqual(self.heredocs("f() { cat <<E\nb\nE\n}"),
                         [(["f(…)", "{", "cat"], "b\n")])

    def test_ansi_c_quoting_hides_no_heredoc(self):
        self.assertEqual(self.heredocs("echo $'it\\'s'; psql <<SQL\nDROP TABLE t;\nSQL"),
                         [(["psql"], "DROP TABLE t;\n")])

    def test_two_heredocs_on_one_command_read_in_order(self):
        self.assertEqual(self.heredocs("cat <<A <<B\na\nA\nb\nB"),
                         [(["cat"], "a\n"), (["cat"], "b\n")])

    def test_an_unterminated_heredoc_feeds_the_rest_of_the_input(self):
        for command, body in (("psql <<SQL\nDROP TABLE t;", "DROP TABLE t;\n"),
                              ("psql <<SQL\nDROP TABLE t;\nSQL ", "DROP TABLE t;\nSQL \n")):
            with self.subTest(command):
                self.assertEqual(self.heredocs(command), [(["psql"], body)])

    def test_bodies_before_an_unclosed_quote_are_still_yielded(self):
        command = 'psql <<SQL\nDROP TABLE t;\nSQL\necho "open'
        self.assertEqual(records(command), [])
        self.assertEqual(self.heredocs(command), [(["psql"], "DROP TABLE t;\n")])

    def test_an_ampersand_in_a_redirection_separates_nothing(self):
        """#190: `2>&1`, `&>`, `>&2` and `0<&-` are redirections, not `&`."""
        for command in ('psql "$URL" 2>&1 <<SQL', 'psql "$URL" &>/dev/null <<SQL',
                        'psql "$URL" &>>log <<SQL', 'psql "$URL" >&2 <<SQL',
                        'psql "$URL" 0<&- <<SQL', 'psql "$URL" <<SQL 2>&1'):
            with self.subTest(command):
                self.assertEqual(self.heredocs(command + "\nDROP TABLE x;\nSQL"),
                                 [(["psql", "$URL"], "DROP TABLE x;\n")])

    def test_an_ampersand_alone_still_separates(self):
        self.assertEqual(self.heredocs("sleep 1 & psql <<SQL\nb\nSQL"),
                         [(["psql"], "b\n")])
        self.assertEqual(self.heredocs("true && psql <<SQL\nb\nSQL"),
                         [(["psql"], "b\n")])

    def test_a_heredoc_in_an_unquoted_parameter_default_is_yielded(self):
        """#190: an unquoted `${…}` nests a substitution, as bash reads it."""
        command = "echo ${x:-$(psql <<E\nDROP TABLE t;\nE\n)}"
        self.assertEqual(self.heredocs(command), [(["psql"], "DROP TABLE t;\n")])
        self.assertEqual(self.heredocs("echo ${x:-`psql <<E\nb\nE\n`} <<F\nc\nF")[0],
                         (["psql"], "b\n"))

    def test_parameter_forms_not_read(self):
        """The module docstring's #190 forms: a `${…}` in double quotes is read as
        double-quoted text (its inner `"` ends the quotes, so `<<E"}"` opens a heredoc
        ending at `}`), and `$'\\''` in an unquoted `${…}` as `$` and a quote."""
        self.assertEqual(self.heredocs('echo "${x:-"<<E"}"\nb\nE'),
                         [(["echo", "${x:-"], "b\nE\n")])  # bash opens none
        self.assertEqual(self.heredocs("echo ${x:-$'\\''} <<E\nb\nE\n'"), [])


class SimpleCommands(unittest.TestCase):
    """#190 fix 1: simple_commands(), every simple command heredocs()' scan reads:
    its words, its own text (each substitution in it a placeholder) and the
    indices of the commands inside it."""

    def found(self, command):
        return [tuple(c) for c in shell_commands.simple_commands(command)]

    def test_a_substitution_is_a_placeholder_and_its_command_is_inside(self):
        self.assertEqual(
            self.found("psql $(heroku config:get DATABASE_URL) -c 'DROP TABLE t'"),
            [(["heroku", "config:get", "DATABASE_URL"],
              "heroku config:get DATABASE_URL", ()),
             (["psql", "$(…)", "-c", "DROP TABLE t"], "psql '$(…)' -c 'DROP TABLE t'",
              (0,))])

    def test_commands_inside_quotes_and_nesting_are_inside_the_outer_one(self):
        found = self.found('psql "$(a `b`)" $(c)')
        self.assertEqual([(w, i) for w, _, i in found],
                         [(["b"], ()), (["a", "`…`"], (0,)), (["c"], ()),
                          (["psql", "$(…)", "$(…)"], (1, 2))])

    def test_each_command_has_its_own_text(self):
        self.assertEqual(self.found("a 1 && b 2; c 3 | d 4"),
                         [(["a", "1"], "a 1 ", ()), (["b", "2"], " b 2", ()),
                          (["c", "3"], " c 3 ", ()), (["d", "4"], " d 4", ())])

    def test_a_reserved_word_is_not_a_word(self):
        self.assertIn((["psql", "-h", "prod"], " do psql -h prod", ()),
                      self.found("for t in a; do psql -h prod; done"))

    def test_a_heredoc_body_is_not_in_the_text_and_a_here_string_is(self):
        self.assertEqual(self.found("psql <<E; echo x\nbody\nE\nls <<< 'w'"),
                         [(["psql"], "psql <<E", ()), (["echo", "x"], " echo x", ()),
                          (["ls"], "ls <<< 'w'", ())])

    def test_an_assignments_substitution_is_inside_no_command(self):
        found = self.found("DB=$(grep x f); psql -c y")
        self.assertEqual([(w, i) for w, _, i in found],
                         [(["grep", "x", "f"], ()), (["psql", "-c", "y"], ())])

    def test_many_nested_commands_read_in_linear_time(self):
        self.assertEqual(len(self.found("psql -c x $(" * 20000 + ")" * 20000)), 20000)
        self.assertLess(growth(self.found, lambda n: "psql -c x $(" * n + ")" * n, 1250),
                        GROWTH)


class AsBefore(unittest.TestCase):
    """commands() reads as the parser git_guardrails.py had before #188, which hides
    no git command it saw; the module docstring lists these forms as not read."""

    def argvs(self, command):
        return [r.argv for r in records(command)]

    def test_the_claude_commit_form_is_one_command(self):
        command = """git commit -m "$(cat <<'EOF'\nSay "hi\nEOF\n)\""""
        self.assertEqual(self.argvs(command), [["git", "commit", "-m", "$(cat <<'EOF' ; )"]])

    def test_a_body_heredoc_regex_misses_is_read_as_commands(self):
        for command in ("echo '<<' EOF\ngit push --force",
                        "cat << -x\nbody\n-x\ngit push --force",
                        "cat <<\\EOF\ngit push --force\nEOF"):
            with self.subTest(command):
                self.assertIn(["git", "push", "--force"], self.argvs(command))

    def test_a_quoted_heredoc_marker_strips_the_lines_after_it(self):
        self.assertEqual(self.argvs('echo "<<EOF"\ngit push\nEOF'), [["echo", "<<EOF"]])

    def test_a_comment_runs_to_the_end_of_the_command_line(self):
        self.assertEqual(self.argvs("# note\ngit push"), [])
        self.assertEqual(self.argvs("echo a#b <<EOF\ngit commit -m x\nEOF"), [["echo", "a"]])


class Speed(unittest.TestCase):
    """Each test asserts how the reader's time grows as its input quadruples, through
    growth(), not an absolute time: an absolute bound measures the machine (#206,
    #207, #208)."""

    @staticmethod
    def read(command):
        list(shell_commands.commands(command, START))
        list(shell_commands.heredocs(command))

    def test_a_long_command_line_reads_in_linear_time(self):
        for make, n in ((lambda n: "cat <<E\nx\nE\n" * n, 1250),
                        (lambda n: "echo \"$(cat <<'E'\nx \"\nE\n)\"\n" * n, 625),
                        (lambda n: "echo $(cat <<E " * n + "\nb\nE\n" * n + ")" * n, 1000)):
            with self.subTest(make(1)[:20]):
                self.assertLess(growth(self.read, make, n), GROWTH)

    def test_a_long_quoted_word_reads_within_a_cpu_bound(self):
        """Not growth-checked: one quoted word's time is quadratic in its length,
        because stdlib shlex builds a token with `token += nextchar` (about 2.8x per
        doubling at this size). too_long() caps a command line at LONGEST characters,
        and that cap is what bounds this time, so the bound here is a generous
        absolute one (#207)."""
        for command in ("python3 -c '" + "x = 1\n" * 5000 + "'",
                        'python3 -c "' + "x = 1\n" * 5000 + '"'):
            with self.subTest(command[:20]):
                start = time.process_time()
                self.read(command)
                self.assertLess(time.process_time() - start, 5.0)

    def test_nested_parameters_read_in_linear_time(self):
        """#190: each `${…}` nesting another is one placeholder, not its text again."""
        def make(depth):
            return "echo " + "${x:-" * depth + "$(psql <<E\nb\nE\n)" + "}" * depth
        self.assertEqual(list(shell_commands.heredocs(make(60000))), [(["psql"], "b\n")])
        self.assertLess(growth(lambda c: list(shell_commands.heredocs(c)), make, 7500),
                        GROWTH)


class ReadOptions(unittest.TestCase):
    """read_options(), as getopt reads a program's options (#189)."""
    CP = shell_commands.Options("St", {"suffix": "required", "backup": "optional",
                                       "target-directory": "required", "verbose": "none"})

    def read(self, words, permute=True, options=CP):
        return shell_commands.read_options(words.split(), options, permute)

    def test_a_cluster_ends_at_a_letter_that_takes_a_value(self):
        self.assertEqual(self.read("-vt . a"), (["a"], [("v", None), ("t", ".")]))
        self.assertEqual(self.read("-vt. a"), (["a"], [("v", None), ("t", ".")]))
        self.assertEqual(self.read("-St x a"), (["x", "a"], [("S", "t")]))

    def test_a_long_option_by_an_unambiguous_prefix(self):
        self.assertEqual(self.read("--targ . a"), (["a"], [("target-directory", ".")]))
        self.assertEqual(self.read("--targ=. a"), (["a"], [("target-directory", ".")]))
        self.assertEqual(self.read("--verb a"), (["a"], [("verbose", None)]))

    def test_an_optional_value_is_only_after_equals(self):
        self.assertEqual(self.read("--backup a b"), (["a", "b"], [("backup", None)]))
        self.assertEqual(self.read("--backup=t a"), (["a"], [("backup", "t")]))

    def test_without_abbreviations_a_prefix_names_nothing(self):
        exact = shell_commands.Options("", {"suffix": "required"}, abbreviations=False)
        self.assertEqual(self.read("--suf x a", options=exact),
                         (["x", "a"], [(None, None)]))

    def test_double_dash_ends_the_options(self):
        self.assertEqual(self.read("-v -- -t a"), (["-t", "a"], [("v", None)]))

    def test_permute_reads_options_after_operands_else_stops(self):
        self.assertEqual(self.read("a -S .bak b"), (["a", "b"], [("S", ".bak")]))
        self.assertEqual(self.read("a -S .bak b", permute=False),
                         (["a", "-S", ".bak", "b"], []))


class Unwrapped(unittest.TestCase):
    """unwrapped(words): the words of the command sudo, env, exec or command runs
    (#189)."""

    def test_each_wrapper_and_its_options_go(self):
        for words, expected in (
                ("sudo cp a b", "cp a b"),
                ("sudo -u root -- cp a b", "cp a b"),
                ("sudo -uroot cp a b", "cp a b"),
                ("sudo --user root cp a b", "cp a b"),
                ("env -u X A=1 B=2 psql -c x", "psql -c x"),
                ("sudo A=1 env command exec -a n cp a b", "cp a b"),
                ("/usr/bin/sudo cp a b", "cp a b"),
                ("cp a b", "cp a b")):
            with self.subTest(words):
                self.assertEqual(shell_commands.unwrapped(words.split()),
                                 expected.split())

    def test_command_v_runs_nothing(self):
        for words in ("command -v cp", "command -V cp", "sudo command -pv cp"):
            with self.subTest(words):
                self.assertEqual(shell_commands.unwrapped(words.split()), [])

    def test_an_assignment_is_what_commands_leaves_out_of_argv(self):
        """The same rule as a Command's argv: any leading x=y word not starting
        with -."""
        self.assertEqual(shell_commands.unwrapped("env a.b=1 cp x y".split()),
                         "cp x y".split())
        self.assertEqual(only("a.b=1 cp x y").argv, "cp x y".split())

    def test_commands_fields_are_unchanged_by_a_wrapper(self):
        record = only("sudo cp a b")
        self.assertEqual(record.words, ["sudo", "cp", "a", "b"])
        self.assertEqual(record.argv, ["sudo", "cp", "a", "b"])


class ReviewFixes(unittest.TestCase):
    """#172's review fixes (its fix list's items 2, 14, 16, 19 and 21)."""

    def test_a_command_line_over_the_limit_is_refused_naming_its_size(self):
        self.assertIsNone(shell_commands.too_long("x" * 131072))
        refusal = shell_commands.too_long("x" * 131073)
        self.assertIn("131,073 characters", refusal)
        self.assertIn("--body-file", refusal)

    def test_one_scan_gives_both_heredocs_and_simple_commands(self):
        found = shell_commands.scan("psql -h x <<E; ls\nb\nE")
        self.assertEqual(found.heredocs, [(["psql", "-h", "x"], "b\n")])
        self.assertEqual([c.words for c in found.commands], [["psql", "-h", "x"], ["ls"]])

    def test_an_ansi_c_quote_is_the_word_it_decodes_to(self):
        found = list(shell_commands.simple_commands(
            "psql -c $'DROP\\nTABLE \\'t\\'' $'\\x41\\101\\u00e9\\cA'"))
        self.assertEqual(found[0].words, ["psql", "-c", "DROP\nTABLE 't'", "AA\u00e9\x01"])

    def test_a_pid_parameter_starts_no_ansi_c_quote(self):
        """`$$'a\\'` is `$$` and the single-quoted `a\\`, so the heredoc after it opens."""
        self.assertEqual(list(shell_commands.heredocs("echo $$'a\\'; psql <<E\nb\nE")),
                         [(["psql"], "b\n")])

    def test_a_heredoc_in_a_backtick_assignment_has_its_commands_words(self):
        self.assertEqual(list(shell_commands.heredocs("x=`cat <<EOF`")), [(["cat"], "")])
        self.assertEqual(list(shell_commands.heredocs("x=`cat <<EOF\nb\nEOF\n`")),
                         [(["cat"], "b\n")])

    def test_a_here_string_is_read_as_the_shell_passes_it(self):
        self.assertEqual(shell_commands.here_strings("psql <<< DROP\\ TABLE\\ t -X"),
                         ["DROP TABLE t"])
        self.assertEqual(shell_commands.here_strings("psql <<<'a b' <<< \"c\""), ["a b", "c"])
        self.assertEqual(shell_commands.here_strings("psql -c x"), [])


class ReadOptionsEdges(unittest.TestCase):
    """read_options()' documented edges (#172 review, items 13, 14 and 19)."""
    OPTIONS = shell_commands.Options("t", {"verbose": "none", "backup": "optional",
                                           "suffix": "required"}, short_optional="p")

    def read(self, words):
        return shell_commands.read_options(words.split(), self.OPTIONS, permute=True)

    def test_an_option_that_takes_no_value_has_none_even_after_equals(self):
        self.assertEqual(self.read("--verbose=x a"), (["a"], [("verbose", None)]))

    def test_an_unknown_long_option_is_none_with_its_value(self):
        self.assertEqual(self.read("--nope=x --nope a"),
                         (["a"], [(None, "x"), (None, None)]))

    def test_a_value_wanted_by_the_last_word_is_empty_or_none(self):
        self.assertEqual(self.read("a -t"), (["a"], [("t", "")]))
        self.assertEqual(self.read("a --suffix"), (["a"], [("suffix", None)]))

    def test_an_optional_short_value_is_only_the_rest_of_its_cluster(self):
        self.assertEqual(self.read("-psecret a"), (["a"], [("p", "secret")]))
        self.assertEqual(self.read("-p a"), (["a"], [("p", None)]))


class UnwrappedEdges(unittest.TestCase):
    """#172 review item 19: env's lone dash, and sudo's -h, whose value is only
    attached."""

    def test_envs_lone_dash_is_an_option(self):
        for words in ("env - cp a b", "env -u X - A=1 cp a b"):
            with self.subTest(words):
                self.assertEqual(shell_commands.unwrapped(words.split()), ["cp", "a", "b"])

    def test_sudos_h_takes_only_an_attached_value(self):
        for words in ("sudo -h cp a b", "sudo -hother cp a b"):
            with self.subTest(words):
                self.assertEqual(shell_commands.unwrapped(words.split()), ["cp", "a", "b"])


if __name__ == "__main__":
    unittest.main()
