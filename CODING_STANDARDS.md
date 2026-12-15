# Coding standards

Judgement calls about this project's code: implementers follow them, the reviewer enforces them. `scripts/check` enforces the rest; anything it already fails on stays out of this file.

Each rule: the rule, _Hard._ or _Judgement._, why, an optional BAD/GOOD pair, and its origin.

## Where else standards live

- Names: `GLOSSARY.md` terms, never those under _Avoid_.
- Decisions: the ADRs in `docs/adr/`.
- Check steps and scripts: the Layer contract in `docs/agents/layer-contract.md` (exit codes, shared helpers, git paths with `-z`; `85-script-idioms` fails the mechanical part).

## Tests

### Take a test's expected value from the spec, a cited document or a literal, never from the code under test

_Hard._ Never call the function under test, or a helper it shares, to compute what it should return. Show each new invariant test red once by breaking the code it guards, and name that break in the hand-back. Why: an expected value computed by the code under test passes by construction, and a test never seen red may test nothing. Origin: Clutchison/claude-starter#34.

### Build test state from the test side; a test-only option on production code throws on input it cannot honour exactly

_Judgement._ Why: an option that silently does nothing, or half-does it, lets a test pass against the wrong state, and on a function that opens production data the trap is live in production too. Origin: Clutchison/claude-starter#21.

### Pin a list that a later ticket will extend exactly in one test; every other test asserts membership

_Judgement._ Why: when many tests pin the whole list, each ticket that adds an entry must loosen tests it doesn't own; with one exact test, adding an entry is one edit there. Origin: Clutchison/bean-gpt#84.

### A refusal that names its fix has a test that applies the fix as worded and then succeeds

_Judgement._ The test follows the refusal's own words, step by step, and asserts the command that refused now passes. Why: a test that only asserts the wording keeps a hint that names a fix which doesn't work. Origin: Clutchison/claude-starter#104, the review of #105 (the regenerable hint).

### A shared test base takes a new option as an argument of the call it changes, never as class state

_Judgement._ `CheckDCase.run_step()` is the model: a step's arguments go in the call. Why: an option held on the class is set in one place and read in another, so a test that forgets to reset it passes on another test's value. Origin: Clutchison/claude-starter#104, whole-spec review item 11.

## Scripts

### A caller of a rule's one home takes every part of the answer from its return value

_Judgement._ When the caller needs a second fact the home already decides, the home returns it too; the caller never re-derives it beside the call. `ci_workflow()` is the model: its docstring says what it answers. Why: a caller that re-derives part of the rule keeps a second copy that drifts from the home. Origin: Clutchison/claude-starter#104, whole-spec review item 7.

### A step that hand-parses a standard format lists every form it doesn't read, and a test pins each

_Judgement._ The docstring names each form left out (a submodule in a diff, a block scalar in YAML), and a test feeds each one and asserts what the step does with it. Why: a hand-written parser of git's or YAML's output misses forms the format allows, and #104's reviews found such misses in more than one round. Origin: Clutchison/claude-starter#104, whole-spec review item 1.

### Resolve and validate a setting only on the path that uses it

_Judgement._ Why: a setting validated up front refuses a run that never reads it, so a bad value blocks a path it can't affect. Origin: Clutchison/claude-starter#104, whole-spec review item 3.

## Outside services

### A write whose answer was lost is maybe made: look before saying it failed, and before writing it again

_Hard._ A timeout or an unreadable reply after the request was sent leaves the write maybe made: read the service's state before reporting a failure or sending the write again. When the script can't look, its failure says the write may have been made and what to look at. `scripts/spec-log`'s create is the model: after a failed comment it lists the comments before its one retry. Why: a maybe-made write treated as failed duplicates the record when it is sent again, or loses it when the caller undoes what it thinks never happened. Origin: Clutchison/bean-gpt#84.

### Every call to an outside service has a deadline in a named constant, answered with a fixed reason

_Hard._ Every `gh` call passes a timeout. Outside a wait it is `workflow.gh_timeout(workflow.GH_READ)` (or `GH_WRITE`, or `GH_MERGE` for `scripts/merge-pr`'s merge and update calls), and with `gh_out` its timeout raises `workflow.GhTimeout`, naming the call and the deadline. Inside a wait a call never outlasts the wait's `workflow.Deadline`: `scripts/merge-pr`'s wait gives each call the smaller of its `gh_timeout()` bound and what is left (`Merger.bound()`; a call it cuts short fails as itself, never as still waiting), and `look_up()` and `scripts/ci-run` give it what is left. A test sets `workflow.GH_TIMEOUT_SETTING` (`STARTER_GH_TIMEOUT`) to 1 with a fake `gh` that never answers in time (`gitsandbox.py`'s `hang`, or `slow` where the script kills only `gh` and not its children) and shows the script's refusal, not a traceback. `85-script-idioms` fails a `gh` call with no timeout. Why: a call with no deadline hangs whatever waits on it, for as long as the service stays silent. Origin: Clutchison/bean-gpt#84; Clutchison/claude-starter#116, whose `gh` calls missed the deadline in every round of #121.

### A wait retries only a failure that can pass on a second try (an HTTP 5xx, a 429 or rate limit, a network error); any other failure ends the wait at once, naming the service's message

_Hard._ `scripts/ci-run`'s `can_pass` is the model. Why: a wait that retried every failure turned a permanent one (an auth error, an unknown workflow) into an endless "still waiting". Origin: Clutchison/claude-starter#116, whole-spec item 2 and its regression 2a.

## Docs

### A doc says what the code does at that commit; it names an interface's options by purpose, never by count; after a rename, search docs and comments for every renamed name

_Judgement._ This covers docs, comments, docstrings and hand-backs. Why: a sentence that says more than the code does, a count that one more option makes false, or an old name left behind reads as true to the next agent, and only review catches it. Origin: Clutchison/swantisserie#999.
