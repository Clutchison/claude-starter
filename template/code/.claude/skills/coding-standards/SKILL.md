---
name: coding-standards
description: "Edit CODING_STANDARDS.md, mine a session for rules the reviewer should enforce, or audit the file."
disable-model-invocation: true
---

`CODING_STANDARDS.md` at the repo root holds the **judgement calls** about this project's code that no linter, type or test can fail on. Implementers read it before writing code (`CLAUDE.md` points there); `/code-review` finds it by name and hands it to its Standards reviewer. Keep it at that path, under that name, and **lean**: every implementer loads it whole, so each line costs on every ticket.

Pick the branch from what the user asked:

- **Edit**: they named a rule to add, change or remove. Run it through _The filter_, then _Writing a rule_.
- **Harvest**: they invoked this at the end of a session or a spec's retro, or asked what a session taught. Run _Harvest_.
- **Audit**: they asked to prune, tidy or check the file as a whole. Run _Audit_.

If the file is missing, create it first from _Skeleton_, then carry on with the branch.

## The filter

Every candidate goes through these in order and lands at the first rung that fits:

1. **Mechanical** (a fixed pattern, a banned API or import, a banned word, a file location, a module boundary): propose a check that fails, not a sentence. First read `scripts/check` and every step in `scripts/check.d/`, the linter config they run (`[tool.ruff]` in `pyproject.toml`, `.oxlintrc.json`, or the stack's equivalent), and any architecture tests. An existing check that is unwired or too narrow is the finding. A check can fail; a sentence can't. A new check is a project-owned step `scripts/check.d/80–99-<name>`, or an upstream change to claude-starter when it would help every project.
2. **Generic**: advice the model follows unprompted, or a Fowler smell `/code-review` already carries as its baseline ("clear names", "small functions"). Drop it.
3. **A term**: belongs in `GLOSSARY.md`, through the `domain-modeling` skill.
4. **A decision** with alternatives and a rationale: an ADR in `docs/adr/` (`docs/agents/adrs.md`). If one exists, the standards file points at it.
5. **Already documented** in `docs/agents/` or an ADR: add or sharpen a pointer, never a copy. One meaning, one source of truth.
6. **Needed up front**: the implementer must know it before writing the code (which seam a test goes through, which module owns a helper), so catching it in review means rework. Make it a _Hard._ rule (_Writing a rule_), worded for the implementer as much as the reviewer.
7. **A judgement call** a reviewer can check against a diff (where logic lives, which module owns a concept, how a change is verified): a rule. Go to _Writing a rule_.

## Writing a rule

- **Rule**: one imperative sentence as the `###` heading, specific enough that a reviewer can point at the hunk that breaks it. Use `GLOSSARY.md` terms.
- **Interface**: a rule about an interface (a function, a module, a component's props) points at the interface's own doc, its docstring or module, and names no option of it. Why: a rule that lists an interface's options goes stale the day the interface changes.
- **Weight**: _Hard._ (a breach blocks) or _Judgement._ (flag and discuss), opening the body. Default to judgement; mark hard when the user says so or the rule came from rung 6.
- **Why**: one sentence. The reason lets the reader judge a new case or spot a legitimate exception.
- **Example**: a `BAD` / `GOOD` pair in the project's language when the sentence alone isn't obvious, taken from real code in this repo.
- **Origin**: the issue where the reviewer missed it or the rule was decided (`Origin: #123`), so a later prune can tell whether it still bears on the code.
- **Place**: under the area heading it governs (`## Tests`, `## Module boundaries`, `## Verification`); make a new heading only when no area fits.

Before adding, read the whole file: when an existing rule covers the case, sharpen that rule instead. When a change makes a rule stale (a check now enforces it, the code it governs is gone, an ADR superseded it), remove the rule in the same edit. When a rule contradicts an ADR, say so to the user before writing it.

Keep the file under about 200 lines; past that, move an area to `docs/agents/` behind a one-line pointer.

## Harvest

Read the session the user names, from the start: a session log under `~/.claude/projects/` for an earlier or cleared session, the current conversation otherwise. For a spec's retro, also read the spec issue, its tickets' hand-backs and the review PR. List every **signal**:

- a correction from the user ("no, do it this way", a reverted approach);
- a `/code-review` finding, on any axis, that was acted on;
- a mistake found late, in tests, CI or review, that an earlier read of the right doc would have prevented;
- an existing rule the session showed to be wrong, vague or ignored.

Run each signal through _The filter_. The step is done when every signal has a landing: a new rule, a change to an existing rule, a removal, a check, a glossary entry, an ADR, a pointer, or _drop_ with a one-line reason. One-off slips no rule would generalise from land in _drop_. A landing that would help every project is also a `lesson` for claude-starter (`docs/agents/triage-labels.md`).

Present the list as a table (signal, landing, the proposed text or check), most consequential first. Write only what the user approves, then follow _Writing a rule_ for each approved rule.

## Audit

Read the whole file, then put every rule and pointer through these questions:

- **Live**: does the code it governs still exist? Search for it.
- **Mechanical now**: does a linter rule, test or `scripts/check.d/` step already fail on it?
- **Superseded**: does an ADR now decide it, or contradict it?
- **Duplicated**: does another rule, `docs/agents/` doc or `GLOSSARY.md` already say it?
- **Still a judgement call**: rerun it through _The filter_; a rule that lands above rung 6 moves there.
- **Pointer**: does the path, test name or heading it names still resolve?
- **Skeleton**: is each rule in _Skeleton_ that applies to this project in the file? A missing one gets the verdict _add_.

The step is done when every rule and pointer has a verdict: _keep_, _sharpen_ (with the new text), _move_ (and where), _remove_ (and why), or _add_. Present the verdicts as a table, removals and moves first. Apply only what the user approves.

## Skeleton

```markdown
# Coding standards

Judgement calls about this project's code: implementers follow them, the reviewer enforces them. `scripts/check` enforces the rest; anything it already fails on stays out of this file.

Each rule: the rule, _Hard._ or _Judgement._, why, an optional BAD/GOOD pair, and its origin.

## Where else standards live

- Names: `GLOSSARY.md` terms, never those under _Avoid_.
- Decisions: the ADRs in `docs/adr/`.

## Tests

### Take a test's expected value from the spec, a cited document or a literal, never from the code under test

_Hard._ Never call the function under test, or a helper it shares, to compute what it should return. Show each new invariant test red once by breaking the code it guards, and name that break in the hand-back. Why: an expected value computed by the code under test passes by construction, and a test never seen red may test nothing. Origin: Clutchison/claude-starter#34.

### Build test state from the test side; a test-only option on production code throws on input it cannot honour exactly

_Judgement._ A timing setting tests shorten has a floor, and the code exits 2 naming the setting below it; a test of timing code injects its intervals and clock, and at most one test runs the real interval. Why: an option that silently does nothing, or half-does it, lets a test pass against the wrong state, and on a function that opens production data the trap is live in production too; a timing setting with no floor accepts a value the code can't honour, and a suite that sleeps the real intervals runs for minutes. Origin: Clutchison/claude-starter#21; Clutchison/claude-starter#116.

### Pin a list that a later ticket will extend exactly in one test; every other test asserts membership

_Judgement._ Why: when many tests pin the whole list, each ticket that adds an entry must loosen tests it doesn't own; with one exact test, adding an entry is one edit there. Origin: Clutchison/bean-gpt#84.

### An end-to-end test across a restart waits until the saved state the restart reads can be seen before stopping the app, and polls for a state before reading it

_Judgement._ Wait on the saved state itself (the file, the row), never on a sleep or on what the screen shows. Why: the app saves in the background, so a test that stops it early, or reads once, races the app's own saves and fails at random. Origin: Clutchison/bean-gpt#84.

## Outside services

### A write whose answer was lost is maybe made: look before saying it failed, and before writing it again

_Judgement._ A timeout or an unreadable reply after the request was sent leaves the write maybe made: read the service's state before reporting a failure or sending the write again. A tool that writes a test record names that record in every failure after the write was sent. Why: a maybe-made write treated as failed duplicates the user's record when it is sent again, or loses it when the caller undoes what it thinks never happened; a test record the failure doesn't name is left behind in the user's data. Origin: Clutchison/bean-gpt#84.

### Every call to an outside service has a deadline in a named constant, answered with a fixed reason

_Judgement._ When the deadline passes, the caller gets the same fixed reason every time. A test with fake timers shows the call still waiting just before the deadline and answered with that reason at it. Why: a call with no deadline hangs whatever waits on it, for as long as the service stays silent; a deadline tested on one side only can be off by a tick. Origin: Clutchison/bean-gpt#84.

### A wait retries only a failure that can pass on a second try, and ends at once on any other, naming the service's message

_Judgement._ A failure that can pass is an HTTP 5xx, a 429 or rate limit, or a network error; an auth error, any other 4xx or a missing resource can't. Why: a wait that retries every failure turns a permanent one into an endless "still waiting", and the message that said what to fix is never shown. Origin: Clutchison/claude-starter#116.

## Docs

### A doc says what the code does at that commit; it names an interface's options by purpose, never by count; after a rename, search docs and comments for every renamed name

_Hard._ This covers docs, comments, docstrings and hand-backs. A claim that a rule is enforced names the test or step that fails, and only for the forms it reads. A sentence about an exit code or a timeout is checked by running that path. Why: a sentence that says more than the code does, a count that one more option makes false, or an old name left behind reads as true to the next agent, and only review catches it. Origin: Clutchison/swantisserie#999; Clutchison/claude-starter#116.

### A doc that mentions a script's behaviour (exits, file names, conditions) points at its docstring and never restates it

_Hard._ Why: a script's behaviour written in a doc as well as in its docstring drifts from it at the next change. Origin: Clutchison/claude-starter#116.

## UI state

### Hold a list the page loads as `null` until its first answer; `[]` means the server said it is empty

_Judgement._ An action that needs the list does nothing while it is `null`, and retries the load. Why: a list that starts as `[]` cannot tell "not loaded" from "empty", so an early click reads "no items" and can destroy data. Origin: Clutchison/claude-starter#18.
```

Check each pointer still resolves before writing the skeleton; drop any that doesn't. Drop _Outside services_ when the code calls none, and _UI state_ when the project has no UI.
