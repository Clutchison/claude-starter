# Coding standards

Judgement calls about this project's code: implementers follow them, the reviewer enforces them. `scripts/check` enforces the rest; anything it already fails on stays out of this file.

Each rule: the rule, _Hard._ or _Judgement._, why, an optional BAD/GOOD pair, and its origin.

## Where else standards live

- Names: `GLOSSARY.md` terms, never those under _Avoid_; a new term and a rename: `docs/agents/domain.md` › Writing.
- One fact, one home: `docs/agents/domain.md` › Writing.
- Decisions: the ADRs in `docs/adr/`.
- Check steps and scripts: the Layer contract in `docs/agents/layer-contract.md` (exit codes, shared helpers, git paths with `-z`; `85-script-idioms` fails the mechanical part).

## Tests

### Take a test's expected value from the spec, a cited document or a literal, never from the code under test

_Hard._ Never call the function under test, or a helper it shares, to compute what it should return. Show each new invariant test red once by breaking the code it guards, and name that break in the hand-back. Why: an expected value computed by the code under test passes by construction, and a test never seen red may test nothing. Origin: Clutchison/claude-starter#34.

### Test a rule over every input of a kind over the kind, never over named examples alone

_Hard._ The test feeds generated values, runs differentially against the old code, or walks the source's own list (a tool's `--help`, a grammar); which one the ticket names (**Writing tickets** in `docs/agents/writing-tickets.md`). Why: named examples pass while the kind fails; all three of #172's third review rounds came from such a rule tested only on the inputs a reviewer had named. Origin: Clutchison/claude-starter#172, its retro (spec #199).

### Build test state from the test side; a test-only option on production code throws on input it cannot honour exactly

_Judgement._ A timing setting tests shorten has a floor, and the code exits 2 naming the setting below it; a test of timing code injects its intervals and clock, and at most one test runs the real interval. Why: an option that silently does nothing, or half-does it, lets a test pass against the wrong state, and on a function that opens production data the trap is live in production too; a timing setting with no floor accepts a value the code can't honour, and a suite that sleeps the real intervals runs for minutes. Origin: Clutchison/claude-starter#21; Clutchison/claude-starter#116, from #121 (`CI_RUN_DISPATCH_GRACE=0` dispatched twice; the suite slept 111 s for 3.5 s of CPU).

### Pin a list that a later ticket will extend exactly in one test; every other test asserts membership

_Judgement._ Why: when many tests pin the whole list, each ticket that adds an entry must loosen tests it doesn't own; with one exact test, adding an entry is one edit there. Origin: Clutchison/bean-gpt#84.

### A refusal that names its fix has a test that applies the fix as worded and then succeeds

_Judgement._ The test follows the refusal's own words, step by step, and asserts the command that refused now passes. Why: a test that only asserts the wording keeps a hint that names a fix which doesn't work. Origin: Clutchison/claude-starter#104, the review of #105 (the regenerable hint).

### A shared test base takes a new option as an argument of the call it changes, never as class state

_Judgement._ `CheckDCase.run_step()` is the model: a step's arguments go in the call. Why: an option held on the class is set in one place and read in another, so a test that forgets to reset it passes on another test's value. Origin: Clutchison/claude-starter#104, whole-spec review item 11.

## Scripts

### Before writing a helper in a script or test, search the shared modules; a second copy moves there

_Hard._ Search `.claude/hooks/workflow.py`, `scripts/lib/check_step.py`, `.claude/hooks/tests/gitsandbox.py` and `scripts/tests/check_d_case.py` first; a helper that already exists elsewhere moves to one of them, and both callers use it. Why: in #116 shared helpers were rewritten instead of used, and a copy drifts from the helper it copies. Origin: Clutchison/claude-starter#116, its retro.

### A caller of a rule's one home takes every part of the answer from its return value

_Judgement._ When the caller needs a second fact the home already decides, the home returns it too; the caller never re-derives it beside the call. `ci_workflow()` is the model: its docstring says what it answers. Why: a caller that re-derives part of the rule keeps a second copy that drifts from the home. Origin: Clutchison/claude-starter#104, whole-spec review item 7.

### A step that hand-parses a standard format lists every form it doesn't read, and a test pins each

_Judgement._ The docstring names each form left out (a submodule in a diff, a block scalar in YAML), and a test feeds each one and asserts what the step does with it. Take the forms from the format's own reference (the command's option list), not from the tree; reuse a constant another module already keeps (`85-script-idioms` takes git's global options from `git_guardrails.GLOBAL_WITH_VALUE`). Why: a hand-written parser of git's or YAML's output misses forms the format allows, and #104's reviews found such misses in more than one round; in #116 the list of forms a parser doesn't read was never complete. Origin: Clutchison/claude-starter#104, whole-spec review item 1; Clutchison/claude-starter#116, its retro.

### A function that starts a process ends it on every path, and bounds its read by that process's exit

_Judgement._ On every path the process has ended before the function returns: it waits for the exit, and on an error or Ctrl-C kills the process tree and waits. It bounds its read by that process's exit plus a drain, never by the pipe's end of file alone, which a child the process left running holds open. `workflow.tee` is the model: its docstring says how long the drain is. Why: in #116 `tee` needed three fixes for the lifetime of the process it starts. Origin: Clutchison/claude-starter#116, its retro.

### Resolve and validate a setting only on the path that uses it

_Judgement._ Why: a setting validated up front refuses a run that never reads it, so a bad value blocks a path it can't affect. Origin: Clutchison/claude-starter#104, whole-spec review item 3.

## Outside services

### A write whose answer was lost is maybe made: look before saying it failed, and before writing it again

_Hard._ A timeout or an unreadable reply after the request was sent leaves the write maybe made: read the service's state before reporting a failure or sending the write again. When the script can't look, its failure says the write may have been made and what to look at. `scripts/spec-log`'s create is the model: after a failed comment it lists the comments before its one retry. Why: a maybe-made write treated as failed duplicates the record when it is sent again, or loses it when the caller undoes what it thinks never happened. Origin: Clutchison/bean-gpt#84.

### Every call to an outside service has a deadline in a named constant, answered with a fixed reason

_Hard._ Every `gh` call passes a timeout. Outside a wait it is `workflow.gh_timeout(workflow.GH_READ)` (or `GH_WRITE`, or `GH_MERGE` for `scripts/merge-pr`'s merge and update calls), and with `gh_out` its timeout raises `workflow.GhTimeout`, naming the call and the deadline. A call inside a wait gets what is left of its `workflow.Deadline` (`look_up()`, `scripts/ci-run`); `scripts/merge-pr`'s docstring says which calls in its wait are capped that way and which keep their own bound. A test sets `workflow.GH_TIMEOUT_SETTING` (`STARTER_GH_TIMEOUT`) to 1 with a fake `gh` that never answers in time (`gitsandbox.py`'s `hang`, or `slow` where the script kills only `gh` and not its children) and shows the script's refusal, not a traceback. `85-script-idioms` fails a `gh` call with no timeout. Why: a call with no deadline hangs whatever waits on it, for as long as the service stays silent. Origin: Clutchison/bean-gpt#84; Clutchison/claude-starter#116, whose `gh` calls missed the deadline in every round of #121.

### A wait retries only a failure that can pass on a second try (an HTTP 5xx, a 429 or rate limit, a network error); any other failure ends the wait at once, naming the service's message

_Hard._ `workflow.can_pass` is the model. Why: a wait that retried every failure turned a permanent one (an auth error, an unknown workflow) into an endless "still waiting". Origin: Clutchison/claude-starter#116, whole-spec item 2 and its regression 2a.

## Docs

### A doc says what the code does at that commit; it names an interface's options by purpose, never by count; after a rename, search docs and comments for every renamed name

_Hard._ This covers docs, comments, docstrings and hand-backs. An Enforced line names the test or step that fails, and only for the forms it reads. A sentence about an exit code or a timeout is checked by running that path. Why: a sentence that says more than the code does, a count that one more option makes false, or an old name left behind reads as true to the next agent, and only review catches it; in #116 such a sentence was a hard finding on nearly every ticket. Origin: Clutchison/swantisserie#999; Clutchison/claude-starter#116, its retro.

### A doc that mentions a script's behaviour (exits, file names, conditions) points at its docstring and never restates it

_Hard._ Why: a script's behaviour written in a doc as well as in its docstring drifts from it at the next change; in #116 such facts were written in up to four places. Origin: Clutchison/claude-starter#116, whole-spec items 7–10.
