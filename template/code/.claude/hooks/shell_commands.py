"""A Bash command line read as the shell reads it, for the hooks that check Bash
calls. Not a hook: no setting runs it. git_guardrails.py and data_guardrails.py
import it, beside it in this folder. It holds two readers of a command line:
commands(), and scan() with heredocs() and simple_commands() built on it; two
readers of one command's words, read_options() and unwrapped(); and too_long(), the
size past which both hooks refuse a line.

too_long(command) is the refusal, naming the size, for a command line longer than
LONGEST characters, or None. Reading one takes time that grows faster than its
length (shlex is quadratic in a token's length), and a hook that runs out of time
lets the call through, so both hooks refuse such a line before reading it.

commands(command, directory) yields one Command per simple command, with:
- argv: its words as shlex gives them, less its leading NAME=value assignments
  (any x=y word not starting with `-`), redirections included;
- words: argv with every redirection removed. A redirection is one of the
  _REDIRECTIONS tokens, with a bare file-descriptor number token just before it and
  its target just after it; for `<<` the target is the delimiter, with a separate
  `-` token before it when present;
- dirs: the set of directories it may run in. That starts as {directory} and is
  moved by any `cd` the shell would still be in: a `cd` carries across `&&` and `;`,
  ends with its `( … )`, and doesn't carry across `|` or `&`. After `cd x || …`
  later commands run in both directories.
Before it is split, the command line loses the lines _HEREDOC finds to be heredoc
bodies; each newline left becomes `;`. A command of only assignments yields nothing,
and so does a command line whose quoting can't be parsed.

unwrapped(words) is a list of words (a Command's `words`, say) less the sudo, env,
exec or command before the program they run (_WRAPPERS), with those wrappers'
options, env's lone `-` and, after sudo and env, the leading assignments (read by
the rule argv's are: any x=y word not starting with `-`); [] for `command -v`/`-V`,
which runs nothing. It returns a new list and leaves the Command as it was.

read_options(words, options, permute) is (operands, [(option, value)]) of a
program's words after its name, read as getopt reads them from an Options table
(longs() builds its long part): a short-option cluster ends at a letter that takes
a value, which is the rest of the cluster or else the next word (or only the rest
of the cluster, for a letter whose value is optional); a long option is
`--name=value`, or `--name value` when it requires one, and with abbreviations any
unambiguous prefix names it; `--` ends the options. With permute (GNU) options may
follow operands; without, the first operand ends them. A long option that names no
option in the table, or more than one, is (None, its value after `=` or None); an
option that takes no value is (name, None) even when given `=value` (getopt
refuses that); and an option needing a value that is the last word is (letter, "")
for a short one and (name, None) for a long one.

scan(command) is one pass over the command line, in time linear in its length,
apart from commands(): a Scanned of the heredocs heredocs() yields and the simple
commands simple_commands() yields.

heredocs(command) yields (words, body) for each heredoc bash would open, in order:
words are those of the simple command whose `<<` opened it, and body is the text
bash feeds it. It follows bash's quoting: single and double quotes,
backslashes, `#` comments that start a word, `$( … )` and backticks (inside double
quotes too, so the body of `"$(cat <<'EOF' … EOF )"` goes to `cat`), `$(( … ))`
arithmetic, `$'…'` quoting (and `$$`, which starts none), `<<<` here-strings, the
`&` of a redirection (`2>&1`, `&>`, `0<&-`), which ends no command, and an unquoted
`${…}`, inside which quotes and substitutions nest. A substitution, subshell or
arithmetic is one word of the command holding it, shown as a placeholder (`$(…)`,
`` `…` ``, `$((…))`, `(…)`); a `$'…'` is the word it decodes to, as bash passes it;
a `${…}` is one word as written, or `${…}` when it holds another.
A leading reserved word (`{`, `if`) is not a word. A delimiter is the word after
`<<` or `<<-` unquoted (`<<\\EOF`, `<<'END SQL'`, `<< -x`). A `<<-` body loses its
leading tabs. A body with no closing delimiter runs to the end and is still
yielded, as bash feeds it to the command. When a command's words can't be lexed,
its words are its text split on whitespace, so its body is still yielded.

simple_commands(command) yields a SimpleCommand for each simple command that same
scan reads, nested ones too, each before the command holding it: words as
heredocs() gives them (none: not yielded); text, its own text as written, less
its heredoc bodies, with each substitution in it a placeholder and each `$'…'` its
decoded word, quoted; inside, the indices, in the order yielded, of the commands
inside its substitutions.

here_strings(text) is the word after each `<<<` in a SimpleCommand's text, as the
shell passes it (`<<< DROP\\ TABLE` gives `DROP TABLE`).

Forms not read:
- by commands(), what _HEREDOC misses: a delimiter not starting with a letter or `_`
  (`<<\\EOF`, `<<2X`, `<< -x`, `<<'END SQL'`) leaves its body lines read as
  commands; a `<<WORD` inside quotes (`echo "<<EOF"`) strips the lines after it up
  to WORD; a `#` comment runs to the end of the command line;
- by commands(), a number spaced off a redirection (`echo 2 > out`) reads as its
  file descriptor, though bash passes it as an argument;
- by commands(), process substitution (`diff <(a) <(b)`) is not a command of its
  own: `<(` stays a word and its `)` ends the command it is in;
- by heredocs(), `case` patterns, whose `)` is read as closing a `(`; a `${…}`
  inside double quotes, read as double-quoted text, so a `"` inside it ends the
  quotes; a `$'…'` holding `\\'` inside an unquoted `${…}`, read as `$` and a
  single quote; and a function definition (`f() { cat <<E`), whose
  name and `{` are read as words of the command in its body.
"""
import os
import re
import shlex
from typing import NamedTuple

_REDIRECTIONS = {"<", ">", ">>", ">|", "<&", ">&", "&>", "&>>", "<<", "<<<"}
# `<<EOF`, `<<-EOF`, `<< 'EOF'`, `<<"EOF"`, but not a `<<<` here-string
_HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)\s*(['\"]?)([A-Za-z_][\w.-]*)\2")
_SEPARATORS = set(";&|\n")
_WORD_END = set(" \t\n;&|<>()")
_COMMAND_FRAMES = {"cmd", "$(", "(", "`"}
_RESERVED = {"{", "!", "if", "then", "elif", "else", "do", "while", "until", "time"}
# The longest command line the hooks read, in characters: twice GitHub's
# 65,536-character body limit. Measured (#172's review-fix hand-back), the slowest
# line data_guardrails.py reads, one long quoted word beside `psql -h`, takes about
# 0.4 s at 128 KiB and 1.2 s at 256 KiB.
LONGEST = 128 * 1024


def too_long(command):
    """The refusal for a command line over LONGEST characters, or None (module
    docstring)."""
    if len(command) <= LONGEST:
        return None
    return (f"this command line is {len(command):,} characters, over the {LONGEST:,} "
            "the guardrails read in time. Put the long text in a file (the Write "
            "tool) and pass the file instead: `--body-file <file>`, `git commit -F "
            "<file>`, `psql -f <file>`.")


class Command(NamedTuple):
    argv: list
    words: list
    dirs: frozenset


class SimpleCommand(NamedTuple):
    words: list
    text: str
    inside: tuple


class Scanned(NamedTuple):
    heredocs: list  # (words, body) per heredoc, as heredocs() yields them
    commands: list  # SimpleCommand per simple command, as simple_commands() yields them


# --- commands() ------------------------------------------------------------------

def _strip_heredocs(command):
    """command without the bodies of the heredocs _HEREDOC finds."""
    kept, waiting = [], []
    for line in command.split("\n"):
        if waiting:
            tabs, delimiter = waiting[0]
            if (line.lstrip("\t") if tabs else line) == delimiter:
                waiting.pop(0)
            continue
        kept.append(line)
        waiting.extend((m.group(1) == "-", m.group(3)) for m in _HEREDOC.finditer(line))
    return "\n".join(kept)


def _operators(token):
    i = 0
    while i < len(token):
        if token[i:i + 2] in ("&&", "||"):
            yield token[i:i + 2]
            i += 2
        else:
            yield token[i]
            i += 1


def _lex(text):
    """text as argvs and operators. Raises ValueError when its quoting can't be
    parsed."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    items, current = [], []
    for token in lexer:
        if set(token) <= set("&|;()"):
            if current:
                items.append(current)
            current = []
            items.extend(_operators(token))
        else:
            current.append(token)
    if current:
        items.append(current)
    return items


def _parse(command):
    """The command as argvs and operators, or [] when its quoting can't be parsed."""
    try:
        return _lex(_strip_heredocs(command).replace("\n", " ; "))
    except ValueError:
        return []  # unparseable quoting; let it through


def _assignments(words):
    """How many of words' leading words are NAME=value assignments: any x=y word not
    starting with `-`."""
    n = 0
    while n < len(words) and "=" in words[n] and not words[n].startswith("-"):
        n += 1
    return n


def _without_assignments(words):
    return words[_assignments(words):]


def _without_redirections(argv):
    words, kept, i = [], -1, 0  # kept: argv index of the last word
    while i < len(argv):
        token = argv[i]
        if token not in _REDIRECTIONS:
            words.append(token)
            kept = i
            i += 1
            continue
        if 0 <= kept == i - 1 and argv[kept].isascii() and argv[kept].isdigit():
            words.pop()  # its file descriptor, like the 2 of 2>&1
        i += 1
        if token == "<<" and i < len(argv) and argv[i] == "-":
            i += 1
        i += 1  # its target
    return words


def commands(command, directory):
    """One Command per simple command in command, run from directory (module
    docstring)."""
    items = _parse(command)
    dirs = frozenset({directory})
    groups = []
    for i, item in enumerate(items):
        if item == "(":
            groups.append(dirs)
        elif item == ")":
            if groups:
                dirs = groups.pop()
        elif isinstance(item, list):
            argv = _without_assignments(item)
            if not argv:
                continue
            yield Command(argv, _without_redirections(argv), dirs)
            if argv[0] == "cd" and len(argv) > 1:
                target = os.path.expanduser(argv[1])
                moved = frozenset(os.path.join(d, target) for d in dirs)
                after = items[i + 1] if i + 1 < len(items) else None
                if after in (None, "&&", ";", ")"):
                    dirs = moved
                elif after == "||":
                    dirs = dirs | moved


# --- options and wrappers -------------------------------------------------------

class Options(NamedTuple):
    """How a program reads its options, for read_options()."""
    short_value: str  # the short letters that take a value: the cluster's rest or the next word
    long: dict  # each long option's name: "required", "optional" (only after =), "none"
    abbreviations: bool = True  # getopt_long: an unambiguous prefix names an option
    short_optional: str = ""  # the short letters whose value is only the cluster's rest


def longs(required=(), optional=(), none=()):
    """An Options.long table from the names of each kind."""
    return {**{n: "none" for n in none}, **{n: "optional" for n in optional},
            **{n: "required" for n in required}}


class _Wrapper(NamedTuple):
    """A command that runs the command after its options, for unwrapped()."""
    options: Options
    assignments: bool = False  # NAME=value words may come before the command
    lone_dash: bool = False  # a `-` after the options is an option (env's -i)
    runs_nothing: frozenset = frozenset()  # option letters with which it runs none


_WRAPPERS = {
    "sudo": _Wrapper(Options("CDgpRrTUut", longs(
        required=("chdir", "chroot", "close-from", "command-timeout", "group", "host",
                  "other-user", "prompt", "role", "type", "user"),
        optional=("preserve-env",),
        none=("askpass", "background", "bell", "edit", "help", "list", "login",
              "non-interactive", "preserve-groups", "remove-timestamp",
              "reset-timestamp", "set-home", "shell", "stdin", "validate", "version")),
        short_optional="h"), assignments=True),  # `-h` alone is --help
    "env": _Wrapper(Options("uCS", longs(
        required=("unset", "chdir", "split-string"),
        optional=("default-signal", "ignore-signal", "block-signal"),
        none=("ignore-environment", "null", "list-signal-handling", "debug", "help",
              "version"))), assignments=True, lone_dash=True),
    "exec": _Wrapper(Options("a", {}, abbreviations=False)),  # a bash builtin
    "command": _Wrapper(Options("", {}, abbreviations=False), runs_nothing=frozenset("vV")),
}


def _long_option(word, options):
    """(the option a `--name[=value]` word names, or None when it names none or more
    than one; its value after `=`, or None)."""
    given, equals, value = word[2:].partition("=")
    if given in options.long:
        name = given
    else:
        matches = [n for n in options.long if n.startswith(given)] \
            if options.abbreviations else []
        name = matches[0] if len(matches) == 1 else None
    return name, (value if equals else None)


def read_options(words, options, permute):
    """(the operands, [(option letter or long name, its value or None)]) of words,
    read as getopt does (module docstring)."""
    operands, found, i = [], [], 0
    while i < len(words):
        word = words[i]
        i += 1
        if word == "--":
            operands.extend(words[i:])
            break
        if word.startswith("--"):
            name, value = _long_option(word, options)
            kind = options.long.get(name)
            if kind == "required" and value is None and i < len(words):
                value = words[i]
                i += 1
            elif kind == "none":
                value = None
            found.append((name, value))
        elif word.startswith("-") and word != "-":
            for j, letter in enumerate(word[1:], start=2):
                if letter in options.short_optional:
                    found.append((letter, word[j:] or None))
                    break
                if letter not in options.short_value:
                    found.append((letter, None))
                    continue
                value = word[j:]
                if not value and i < len(words):
                    value = words[i]
                    i += 1
                found.append((letter, value))
                break
        elif permute:
            operands.append(word)
        else:
            operands.extend(words[i - 1:])
            break
    return operands, found


def unwrapped(words):
    """words without the _WRAPPERS before the command they run; [] when they run none
    (module docstring)."""
    while words and os.path.basename(words[0]) in _WRAPPERS:
        wrapper = _WRAPPERS[os.path.basename(words[0])]
        words, found = read_options(words[1:], wrapper.options, permute=False)
        if any(letter in wrapper.runs_nothing for letter, _ in found):
            return []
        if wrapper.lone_dash and words[:1] == ["-"]:
            words = words[1:]
        if wrapper.assignments:
            words = _without_assignments(words)
    return words


# --- scan(): heredocs() and simple_commands() -------------------------------------

def _words(segment):
    """The words of the simple command whose text is segment. _Scan has ended it at
    its separators and made each substitution one word, so every token is a word or
    a redirection, a quoted `)` too; a leading reserved word (`{`, `if`) is not."""
    lexer = shlex.shlex(segment, posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    try:
        argv = list(lexer)
    except ValueError:
        argv = segment.split()
    while argv and argv[0] in _RESERVED:
        argv = argv[1:]
    return _without_redirections(_without_assignments(argv))


def here_strings(text):
    """The word after each `<<<` in text, as the shell passes it (module docstring)."""
    if "<<<" not in text:
        return []
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    try:
        argv = list(lexer)
    except ValueError:
        return []
    return [argv[k + 1] for k, token in enumerate(argv[:-1]) if token == "<<<"]


# ANSI-C quoting's escapes (bash's manual, QUOTING)
_ESCAPES = {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n",
            "r": "\r", "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?"}
_ESCAPE = re.compile(r"\\(?:([0-7]{1,3})|x([0-9A-Fa-f]{1,2})|u([0-9A-Fa-f]{1,4})"
                     r"|U([0-9A-Fa-f]{1,8})|c(.)|(.))", re.S)


def _decoded(body):
    """The word a `$'…'` with body between its quotes gives, as bash decodes it."""
    def one(m):
        octal, hex2, u4, u8, control, other = m.groups()
        if octal or hex2:
            return chr(int(octal, 8) if octal else int(hex2, 16))
        if u4 or u8:
            code = int(u4 or u8, 16)
            return m.group(0) if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF \
                else chr(code)
        if control:
            return chr(ord(control.upper()) ^ 0x40)
        return _ESCAPES.get(other, m.group(0))
    return _ESCAPE.sub(one, body)


class _Heredoc:
    def __init__(self, tabs, delimiter):
        self.tabs, self.delimiter = tabs, delimiter
        self.words, self.body = [], None


class _Frame:
    """What _Scan keeps for each open frame: the command line itself, a quote, a
    substitution, a subshell, an arithmetic or a `${…}`."""
    __slots__ = ("kind", "start", "heredocs", "parens", "opened_at", "opener",
                 "nests", "inside", "ended")

    def __init__(self, kind, start, opened_at=0, opener=""):
        self.kind = kind  # "cmd", '"', "$(", "(", "`", "((" or "${"
        self.start = start  # the index in kept where its current simple command starts
        self.heredocs = []  # the heredocs that command opened
        self.parens = 0  # the depth of `(` open inside it (arithmetic only)
        self.opened_at = opened_at  # the index in kept where it opened
        self.opener = opener  # its opening text
        self.nests = False  # whether a frame opened inside it
        self.inside = []  # indices in simple of the commands inside its current command
        self.ended = []  # indices in simple of the commands it ended


class _Scan:
    """One pass over a command line, as bash reads its quoting (module docstring).

    kept is the text outside heredoc bodies, in pieces; stack holds a _Frame for
    each frame open. A frame other than a double quote leaves one placeholder piece
    in kept when it closes (a `${…}` that nests nothing leaves its text), so each
    command's own text is lexed once, whatever it nests."""

    def __init__(self, text):
        self.text, self.i, self.kept = text, 0, []
        self.stack = [_Frame("cmd", 0)]
        self.found, self.waiting, self.simple = [], [], []

    def take(self, n=1):
        self.kept.append(self.text[self.i:self.i + n])
        self.i += n

    def end_command(self):
        """The current command of the top frame ends here; the next starts after."""
        frame = self.stack[-1]
        listed = frame.kind in _COMMAND_FRAMES
        if frame.heredocs or listed:
            text = "".join(self.kept[frame.start:])
            words = _words(text)
            for heredoc in frame.heredocs:
                heredoc.words = words
            if listed and words:
                frame.ended.append(len(self.simple))
                self.simple.append(SimpleCommand(words, text, tuple(frame.inside)))
        if listed:
            frame.inside = []  # what an assignment held is inside no command
        frame.start, frame.heredocs = len(self.kept), []

    def read_bodies(self):
        """At the start of a line: the bodies of the heredocs waiting, in order."""
        text = self.text
        for heredoc in self.waiting:
            body = []
            while self.i < len(text):
                end = text.find("\n", self.i)
                end = len(text) if end < 0 else end
                line = text[self.i:end].lstrip("\t") if heredoc.tabs else text[self.i:end]
                self.i = end + 1
                if line == heredoc.delimiter:
                    break
                body.append(line + "\n")
            heredoc.body = "".join(body)
        self.waiting = []

    def heredoc(self, tabs):
        """After `<<` or `<<-`: its delimiter word."""
        while self.i < len(self.text) and self.text[self.i] in " \t":
            self.take()
        start, delimiter = self.i, []
        while self.i < len(self.text) and self.text[self.i] not in _WORD_END:
            c = self.text[self.i]
            if c in "'\"":
                end = self.text.find(c, self.i + 1)
                end = len(self.text) if end < 0 else end
                delimiter.append(self.text[self.i + 1:end])
                self.i = end + 1
            elif c == "\\":
                delimiter.append(self.text[self.i + 1:self.i + 2])
                self.i += 2
            else:
                delimiter.append(c)
                self.i += 1
        self.kept.append(self.text[start:self.i])
        if self.i > start:
            heredoc = _Heredoc(tabs, "".join(delimiter))
            self.stack[-1].heredocs.append(heredoc)
            self.found.append(heredoc)
            self.waiting.append(heredoc)

    def run(self):
        text = self.text
        while self.i < len(text):
            kind, c = self.stack[-1].kind, text[self.i]
            if text.startswith("\\\n", self.i):
                self.i += 2  # a line continuation, which bash removes
            elif c == "\\":
                self.take(2)
            elif kind == '"':
                self.in_double(c)
            elif kind == "((":
                self.in_arithmetic(c)
            elif kind == "${":
                self.in_parameter(c)
            else:
                self.in_command(c)
        while len(self.stack) > 1:
            self.pop()
        self.end_command()
        if self.waiting:
            self.read_bodies()
        return Scanned([(h.words, h.body or "") for h in self.found], self.simple)

    def pop(self):
        """End the top frame; the commands inside it are inside its parent's."""
        self.end_command()
        frame = self.stack.pop()
        self.stack[-1].inside.extend(frame.ended + frame.inside)
        return frame

    def open(self, kind, n):
        opened_at, opener = len(self.kept), self.text[self.i:self.i + n]
        self.take(n)
        self.stack[-1].nests = True
        self.stack.append(_Frame(kind, len(self.kept), opened_at, opener))

    def close(self, n=1):
        """The top frame ends with the next n characters: a substitution, subshell or
        arithmetic becomes one placeholder word in kept, like `$(…)`."""
        frame = self.pop()
        closer = self.text[self.i:self.i + n]
        self.take(n)
        if frame.kind == '"':
            return
        placeholder = f"{frame.opener}…{closer}"
        if frame.kind == "${" and not frame.nests:  # nesting nothing: as written
            placeholder = "".join(self.kept[frame.opened_at:])
        del self.kept[frame.opened_at:]
        if self.stack[-1].kind in ('"', "${"):
            self.kept.append(placeholder)
        else:
            self.kept.append(shlex.quote(placeholder) if frame.kind == "${"
                             else f"'{placeholder}'")

    def in_double(self, c):
        if c == '"':
            self.close()
        elif self.text.startswith("$((", self.i):
            self.open("((", 3)
        elif self.text.startswith("$(", self.i):
            self.open("$(", 2)
        elif c == "`":
            self.open("`", 1)
        else:
            self.take()

    def in_arithmetic(self, c):
        frame = self.stack[-1]
        if c == "(":
            frame.parens += 1
            self.take()
        elif c == ")" and frame.parens:
            frame.parens -= 1
            self.take()
        elif c == ")":
            self.close(2 if self.text.startswith("))", self.i) else 1)
        else:
            self.take()

    def in_parameter(self, c):
        """Inside an unquoted `${…}`: quotes and substitutions nest; `}` ends it."""
        if c == "}":
            self.close()
        elif c == "'":
            end = self.text.find("'", self.i + 1)
            self.take((len(self.text) if end < 0 else end + 1) - self.i)
        elif c == '"':
            self.open('"', 1)
        elif self.text.startswith("${", self.i):
            self.open("${", 2)
        else:
            self.in_double(c)

    def in_command(self, c):
        text, kind = self.text, self.stack[-1].kind
        at_word_start = self.i == 0 or text[self.i - 1] in " \t\n;&|()"
        if text.startswith("$$", self.i):
            self.take(2)  # the shell's process id, which starts no `$'…'`
        elif text.startswith("$'", self.i):
            end = self.i + 2  # ANSI-C quoting, where \' doesn't end it
            while end < len(text) and text[end] != "'":
                end += 2 if text[end] == "\\" else 1
            self.kept.append(shlex.quote(_decoded(text[self.i + 2:end])))
            self.i = end + 1
        elif text.startswith("${", self.i):
            self.open("${", 2)
        elif c == "'":
            end = text.find("'", self.i + 1)
            self.take((len(text) if end < 0 else end + 1) - self.i)
        elif c == '"':
            self.open('"', 1)
        elif c == "#" and at_word_start:
            end = text.find("\n", self.i)
            self.i = len(text) if end < 0 else end  # a comment, left out of kept
        elif text.startswith("$((", self.i) or (c == "(" and text.startswith("((", self.i)):
            self.open("((", 3 if c == "$" else 2)
        elif text.startswith("$(", self.i):
            self.open("$(", 2)
        elif c == "(":
            self.open("(", 1)
        elif c == ")" and kind in ("$(", "("):
            self.close()
        elif c == "`":
            if kind == "`":
                self.close()
            else:
                self.open("`", 1)
        elif text.startswith("<<<", self.i):
            self.take(3)
        elif text.startswith("<<", self.i):
            dash = text.startswith("<<-", self.i)
            self.take(3 if dash else 2)
            self.heredoc(dash)
        elif c == "&" and (text.startswith("&>", self.i) or
                           (self.i and text[self.i - 1] in "<>")):
            self.take()  # part of a redirection: `&>`, `2>&1`, `0<&-`
        elif c in _SEPARATORS:
            self.end_command()
            self.take()
            self.stack[-1].start = len(self.kept)  # the next command starts after it
            if c == "\n" and self.waiting:
                self.read_bodies()
        else:
            self.take()


def scan(command):
    """The heredocs and simple commands of one pass over command (module docstring)."""
    return _Scan(command).run()


def heredocs(command):
    """(words, body) for each heredoc in command (module docstring)."""
    yield from scan(command).heredocs


def simple_commands(command):
    """A SimpleCommand for each simple command scan() reads (module docstring)."""
    yield from scan(command).commands
