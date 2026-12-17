"""A Bash command line read as the simple commands it runs. Not a hook: no setting
runs it. git_guardrails.py and data_guardrails.py import it, beside it in this
folder.

commands(command, directory) yields one Command per simple command, with:
- env: its leading NAME=value assignments, as a dict;
- argv: the rest, as shlex gives it, redirections included;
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

unwrapped(words) is a command's words less the sudo, env, exec or command
before the program they run, with those wrappers' options and, after sudo and env,
the leading assignments (read by the rule a Command's env is: any x=y word not
starting with `-`); [] for `command -v`/`-V`, which runs nothing. Its fields are
commands()' own, unchanged: a caller applies it to `words`.

read_options(words, options, permute) is (operands, [(option, value)]) of a
program's words after its name, read as getopt reads them from an Options table
(longs() builds its long part): a short-option cluster ends at a letter that takes
a value, which is the rest of the cluster or else the next word; a long option is
`--name=value`, or `--name value` when it requires one, and with abbreviations any
unambiguous prefix names it; `--` ends the options. With permute (GNU) options may
follow operands; without, the first operand ends them.

heredocs(command) yields (words, body) for each heredoc bash would open, in order:
words are those of the simple command whose `<<` opened it, and body is the text
bash feeds it. It is a scan of its own, apart from commands(), in time linear in
the command's length. It follows bash's quoting: single and double quotes,
backslashes, `#` comments that start a word, `$( … )` and backticks (inside double
quotes too, so the body of `"$(cat <<'EOF' … EOF )"` goes to `cat`), `$(( … ))`
arithmetic, `$'…'` quoting, `<<<` here-strings, the `&` of a redirection (`2>&1`,
`&>`, `0<&-`), which ends no command, and an unquoted `${…}`, inside which quotes
and substitutions nest. A substitution, subshell or arithmetic is one word of the
command holding it, shown as a placeholder (`$(…)`, `` `…` ``, `$((…))`, `(…)`),
and so is `$'…'`; a `${…}` is one word as written, or `${…}` when it holds another.
A leading reserved word (`{`, `if`) is not a word. A delimiter is the word after
`<<` or `<<-` unquoted (`<<\\EOF`, `<<'END SQL'`, `<< -x`). A `<<-` body loses its
leading tabs. A body with no closing delimiter runs to the end and is still
yielded, as bash feeds it to the command. When a command's words can't be lexed,
its words are its text split on whitespace, so its body is still yielded.

simple_commands(command) yields a SimpleCommand for each simple command that same
scan reads, nested ones too, each before the command holding it: words as
heredocs() gives them (none: not yielded); text, its own text as written, less
its heredoc bodies and with each substitution in it a placeholder; inside, the
indices, in the order yielded, of the commands inside its substitutions.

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


class Command(NamedTuple):
    env: dict
    argv: list
    words: list
    dirs: frozenset


class SimpleCommand(NamedTuple):
    words: list
    text: str
    inside: tuple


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


def _split_env(argv):
    """(its leading NAME=value assignments as a dict, the rest of argv)."""
    env = {}
    while argv and "=" in argv[0] and not argv[0].startswith("-"):
        name, _, value = argv[0].partition("=")
        env[name] = value
        argv = argv[1:]
    return env, argv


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
            env, argv = _split_env(item)
            if not argv:
                continue
            yield Command(env, argv, _without_redirections(argv), dirs)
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
    short_value: str  # the short option letters that take a value
    long: dict  # each long option's name: "required", "optional" (only after =), "none"
    abbreviations: bool = True  # getopt_long: an unambiguous prefix names an option


def longs(required=(), optional=(), none=()):
    """An Options.long table from the names of each kind."""
    return {**{n: "none" for n in none}, **{n: "optional" for n in optional},
            **{n: "required" for n in required}}


# Commands that run the command after their options: sudo and env (each also after
# NAME=value words), exec and command (bash builtins; `command -v`/`-V` runs nothing).
_WRAPPERS = {
    "sudo": Options("CDghpRrTUut", longs(
        required=("chdir", "chroot", "close-from", "command-timeout", "group", "host",
                  "other-user", "prompt", "role", "type", "user"),
        optional=("preserve-env",),
        none=("askpass", "background", "bell", "edit", "help", "list", "login",
              "non-interactive", "preserve-groups", "remove-timestamp",
              "reset-timestamp", "set-home", "shell", "stdin", "validate", "version"))),
    "env": Options("uCS", longs(
        required=("unset", "chdir", "split-string"),
        optional=("default-signal", "ignore-signal", "block-signal"),
        none=("ignore-environment", "null", "list-signal-handling", "debug", "help",
              "version"))),
    "exec": Options("a", {}, abbreviations=False),
    "command": Options("", {}, abbreviations=False),
}


def _long_option(word, options):
    """(the option a `--name[=value]` word names, or None when it names none or more
    than one; its value after `=`, or None)."""
    given, equals, value = word[2:].partition("=")
    if given in options.long:
        name = given
    else:
        found = [n for n in options.long if n.startswith(given)] \
            if options.abbreviations else []
        name = found[0] if len(found) == 1 else None
    return name, (value if equals else None)


def read_options(words, options, permute):
    """(the operands, [(option letter or long name, its value or None)]) of words,
    read as getopt does: a cluster of short options ends at a letter that takes a
    value, which is the rest of the cluster or else the next word; `--` ends the
    options. With permute (GNU) options may follow operands; else the first operand
    ends them."""
    operands, found, i = [], [], 0
    while i < len(words):
        word = words[i]
        i += 1
        if word == "--":
            operands.extend(words[i:])
            break
        if word.startswith("--"):
            name, value = _long_option(word, options)
            if options.long.get(name) == "required" and value is None and i < len(words):
                value = words[i]
                i += 1
            found.append((name, value))
        elif word.startswith("-") and word != "-":
            for j, letter in enumerate(word[1:], start=2):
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
    """words without the _WRAPPERS before the command they run; [] when they run none."""
    while words and os.path.basename(words[0]) in _WRAPPERS:
        name = os.path.basename(words[0])
        words, found = read_options(words[1:], _WRAPPERS[name], permute=False)
        if name == "command" and any(k in ("v", "V") for k, _ in found):
            return []
        if name in ("sudo", "env"):
            words = _split_env(words)[1]  # the rule a Command's env is read by
    return words


# --- heredocs() ------------------------------------------------------------------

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
    return _without_redirections(_split_env(argv)[1])


class _Heredoc:
    def __init__(self, tabs, delimiter):
        self.tabs, self.delimiter = tabs, delimiter
        self.words, self.body = [], None


class _Scan:
    """One pass over a command line, as bash reads its quoting (module docstring).

    kept is the text outside heredoc bodies, in pieces; each frame of stack is [kind,
    the index in kept where its current simple command starts, the heredocs that
    command opened, the depth of `(` open inside it (arithmetic only), the index in
    kept where it opened, its opening text, whether a frame opened inside it, the
    indices in simple of the commands inside its current command, and of the
    commands it ended]. A
    frame other than a double quote leaves one placeholder piece in kept when it
    closes (a `${…}` that nests nothing leaves its text), so each command's own text
    is lexed once, whatever it nests."""

    def __init__(self, text, every=False):
        self.text, self.i, self.kept = text, 0, []
        self.stack = [["cmd", 0, [], 0, 0, "", False, [], []]]
        self.found, self.waiting = [], []
        self.every, self.simple = every, []  # every: record each command in simple

    def take(self, n=1):
        self.kept.append(self.text[self.i:self.i + n])
        self.i += n

    def end_command(self):
        """The current command of the top frame ends here; the next starts after."""
        frame = self.stack[-1]
        listed = self.every and frame[0] in _COMMAND_FRAMES
        if frame[2] or listed:
            words = _words("".join(self.kept[frame[1]:]))
            for heredoc in frame[2]:
                heredoc.words = words
            if listed and words:
                frame[8].append(len(self.simple))
                self.simple.append(SimpleCommand(
                    words, "".join(self.kept[frame[1]:]), tuple(frame[7])))
        if listed:
            frame[7] = []  # what an assignment held is inside no command
        frame[1], frame[2] = len(self.kept), []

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
            self.stack[-1][2].append(heredoc)
            self.found.append(heredoc)
            self.waiting.append(heredoc)

    def run(self):
        text = self.text
        while self.i < len(text):
            kind, c = self.stack[-1][0], text[self.i]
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
        return [(h.words, h.body or "") for h in self.found]

    def pop(self):
        """End the top frame; the commands inside it are inside its parent's."""
        self.end_command()
        frame = self.stack.pop()
        self.stack[-1][7].extend(frame[8] + frame[7])
        return frame

    def open(self, kind, n):
        opened_at, opener = len(self.kept), self.text[self.i:self.i + n]
        self.take(n)
        self.stack[-1][6] = True
        self.stack.append([kind, len(self.kept), [], 0, opened_at, opener, False,
                           [], []])

    def close(self, n=1):
        """The top frame ends with the next n characters: a substitution, subshell or
        arithmetic becomes one placeholder word in kept, like `$(…)`."""
        frame = self.pop()
        closer = self.text[self.i:self.i + n]
        self.take(n)
        if frame[0] == '"':
            return
        placeholder = f"{frame[5]}…{closer}"
        if frame[0] == "${" and not frame[6]:  # nesting nothing: as written
            placeholder = "".join(self.kept[frame[4]:])
        del self.kept[frame[4]:]
        if self.stack[-1][0] in ('"', "${"):
            self.kept.append(placeholder)
        else:
            self.kept.append(shlex.quote(placeholder) if frame[0] == "${"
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
            frame[3] += 1
            self.take()
        elif c == ")" and frame[3]:
            frame[3] -= 1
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
        text, kind = self.text, self.stack[-1][0]
        at_word_start = self.i == 0 or text[self.i - 1] in " \t\n;&|()"
        if text.startswith("$'", self.i):
            end = self.i + 2  # ANSI-C quoting, where \' doesn't end it
            while end < len(text) and text[end] != "'":
                end += 2 if text[end] == "\\" else 1
            self.i = end + 1
            self.kept.append("\"$'…'\"")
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
            self.stack[-1][1] = len(self.kept)  # the next command starts after it
            if c == "\n" and self.waiting:
                self.read_bodies()
        else:
            self.take()


def heredocs(command):
    """(words, body) for each heredoc in command (module docstring)."""
    yield from _Scan(command).run()


def simple_commands(command):
    """A SimpleCommand for each simple command heredocs()' scan reads (module
    docstring)."""
    scan = _Scan(command, every=True)
    scan.run()
    yield from scan.simple
