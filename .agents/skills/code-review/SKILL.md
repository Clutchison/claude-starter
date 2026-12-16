---
name: code-review
description: "Review the changes since a fixed point (commit, branch, tag, or merge-base) along three axes: Standards (does the code follow this repo's documented coding standards, and does it reimplement something the codebase already has?), Spec (does the code match what the originating issue/spec asked for?) and Correctness (under what input or state does it break?). Runs the axes the caller names (all three by default) in parallel sub-agents and reports them side by side. Use when the user wants to review a branch, a PR, work-in-progress changes, or asks to \"review since X\"."
---

Three-axis review of the changes since a fixed point the user supplies:

- **Standards**: does the code conform to this repo's documented coding standards?
- **Spec**: does the code faithfully implement the originating issue / spec?
- **Correctness**: does the code actually work? Logic errors, unhandled edge cases, ignored errors, absent-value handling, races, resource leaks.

The axes run (all three, unless the caller names fewer) as **parallel sub-agents** so they don't pollute each other's context, then this skill aggregates their findings. Start every sub-agent with a fresh context window.

The issue tracker should have been provided to you. If not, tell the user to run `/setup-matt-pocock-skills`.

## Process

### 1. Pin the fixed point

Whatever the user said is the fixed point (a commit SHA, branch name, tag, `main`, `HEAD~5`, etc.). If they didn't specify one, ask for it.

When the caller also names a ref to review (a branch such as `origin/<PREFIX>-<ticket>`), review by ref from where you are, and use these instead of the commands below: the diff is `git diff <fixed-point>...<ref>`, with no untracked files, since a ref has none; list the commits with `git log <fixed-point>..<ref> --oneline`; confirm both refs resolve (`git rev-parse <fixed-point>` and `git rev-parse <ref>`). Read every file with `git show <ref>:<path>`, not from the working tree. Never check the ref out, and never run anything in the reviewed branch's worktree: its implementer may still be working there. In step 4, pass these by-ref commands and the `git show` rule to every sub-agent, in place of the commands below.

The diff is `git diff --merge-base <fixed-point>` plus the untracked files (`git ls-files --others --exclude-standard`). List the commits with `git log <fixed-point>..HEAD --oneline`.

Before going further, confirm the fixed point resolves (`git rev-parse <fixed-point>`) and the diff is non-empty. A bad ref or empty diff should fail here, not inside three parallel sub-agents.

### 2. Identify the spec source

Look for the originating spec, in this order:

1. Issue references in the commit messages (`#123`, `Closes #45`, GitLab `!67`, etc.), fetched via the workflow in the tracker doc.
2. A path the user passed as an argument.
3. A spec file under `docs/`, `specs/`, or `.scratch/` matching the branch name or feature.
4. If nothing is found, ask the user where the spec is. If they say there isn't one, the **Spec** sub-agent will skip and report "no spec available".

### 3. Identify the standards sources

Search the repo for every file that documents how code should be written. When `CODING_STANDARDS.md` or `CONTRIBUTING.md` exists, it must be on the list.

When the project has `scripts/removed-tests`, run `scripts/removed-tests <fixed-point> <ref>` (leave `<ref>` out when reviewing `HEAD`) and give its output to the **Standards** sub-agent. Each `<file>: <title>` line is a test the change removed; the sub-agent accounts for every one by its inputs: the mapping names the surviving test that feeds the same input and expects the same value. A successor with a different input, or one matched only by the rule's name, means the case is lost: a finding. A line saying it read no test files means it had nothing to compare, not that nothing was removed.

Give the **Standards** sub-agent these two checks as well, pasted in full beside the smell baseline. Each reads the code at the reviewed tip (through the ref, when you were given one):

- **Doc sentences against the tip.** Check every sentence the diff adds to a doc or a code comment, and to the ticket's hand-back when you have it (pass it along), against the code at the tip. A sentence the tip doesn't bear out is a hard finding: a doc says what the code does at that commit, never more.
- **A shared module's whole interface.** When the diff adds an option, parameter or field to a module other code uses, read that module's whole interface at the tip, not only the hunk, and flag each option only one caller uses (a judgement call).

On top of whatever the repo documents, the Standards axis always carries the **smell baseline** below: a fixed set of Fowler code smells (_Refactoring_, ch.3) that applies even when a repo documents nothing. Two rules bind it:

- **The repo overrides.** A documented repo standard always wins; where it endorses something the baseline would flag, suppress the smell.
- **Always a judgement call.** Each smell is a labelled heuristic ("possible Feature Envy"), never a hard violation. Like any standard here, skip anything tooling already enforces.

Each smell reads *what it is* → *how to fix*; match it against the diff:

- **Mysterious Name**: a function, variable, or type whose name doesn't reveal what it does or holds. → rename it; if no honest name comes, the design's murky.
- **Duplicated Code**: the same logic shape appears in more than one hunk or file in the change, or the change reimplements something the codebase already has (test helpers, fixtures and fakes included). → extract the shared shape, or call the existing one.
- **Feature Envy**: a method that reaches into another object's data more than its own. → move the method onto the data it envies.
- **Data Clumps**: the same few fields or params keep travelling together (a type wanting to be born). → bundle them into one type, pass that.
- **Primitive Obsession**: a primitive or string standing in for a domain concept that deserves its own type. → give the concept its own small type.
- **Repeated Switches**: the same `switch`/`if`-cascade on the same type recurs across the change. → replace with polymorphism, or one map both sites share.
- **Shotgun Surgery**: one logical change forces scattered edits across many files in the diff. → gather what changes together into one module.
- **Divergent Change**: one file or module is edited for several unrelated reasons. → split so each module changes for one reason.
- **Speculative Generality**: abstraction, parameters, or hooks added for needs the spec doesn't have. → delete it; inline back until a real need shows.
- **Message Chains**: long `a.b().c().d()` navigation the caller shouldn't depend on. → hide the walk behind one method on the first object.
- **Middle Man**: a class or function that mostly just delegates onward. → cut it, call the real target direct.
- **Refused Bequest**: a subclass or implementer that ignores or overrides most of what it inherits. → drop the inheritance, use composition.

### 4. Spawn the sub-agents in parallel

The caller may name the axes to run; with none named, run all three. It may name a model for an axis; an axis with no model named runs on the session's model. When the caller gives a projected cost, put the whole of it, as given, in every sub-agent's prompt on a line of its own: `Projected cost: N%`. The sub-agents start together, so the hook checks each against the same usage; a share would let the batch cross the gate. The usage gate's hook reads that line, where the user layer has one (`~/.claude/hooks/usage-gate`; its docstring says when); when it denies a sub-agent and the caller gave no cost, ask the caller for one and start the sub-agent again with that line. Add any further brief the caller gives for the reports, such as a label for each finding, to every prompt you start.

Issue the calls for every axis you run together, in the foreground, each on its axis's model, and aggregate the reports they return.

**Standards sub-agent prompt** should include:

- Both diff commands and the commit list.
- The list of standards-source files you found in step 3, **plus the smell baseline from step 3** pasted in full (the sub-agent has no other access to it).
- The brief: "Report, per file/hunk where relevant, (a) every place the diff violates a documented standard: cite the standard (file + the rule); (b) any baseline smell you spot: name it and quote the hunk; and (c) every new function, type, test helper, fixture or fake in the diff that reimplements something already in the codebase: search the repo (outside the diff) for an existing equivalent and report 'reimplements X at path:line'. Distinguish hard violations from judgement calls: documented-standard breaches can be hard, but baseline smells are always judgement calls, and a documented repo standard overrides the baseline. Skip anything tooling enforces. Under 500 words."

**Spec sub-agent prompt** should include:

- Both diff commands and the commit list.
- The path or fetched contents of the spec. For a spec issue, fetch its comments as well as its body and paste both.
- The brief: "The spec is its body together with its comments. A comment that moves work to another spec, changes scope, or records a deferral the developer agreed to is part of the spec; a hand-back or review report posted on the spec is not. Judge the diff against the scope as it now stands. Report: (a) requirements the spec asked for that are missing or partial; (b) behaviour in the diff that wasn't asked for (scope creep); (c) requirements that look implemented but where the implementation looks wrong. Quote the spec line for each finding. Under 400 words."

**Correctness sub-agent prompt** should include:

- Both diff commands and the commit list.
- The brief: "Find bugs in this diff: logic errors, off-by-ones, unhandled edge cases (empty or absent values, zero, duplicates, cycles, very large inputs), ignored or mis-wrapped errors, data races and unsynchronised shared state, resource leaks, and wrong assumptions about external data. Read surrounding code as needed to judge a hunk. Report only findings you can back with a concrete failure scenario: the input or state, and the wrong result or crash it leads to. Skip style and spec concerns, which other reviewers cover. Rank by severity. Under 400 words."

If the spec is missing, skip the Spec sub-agent and note this in the final report.

### 5. Aggregate

Present each report under its axis's heading, `## Standards`, `## Spec` or `## Correctness`, in that order, one heading per axis you ran, verbatim or lightly cleaned. Do **not** merge or rerank findings, because the axes are deliberately separate (see _Why separate axes_).

End with a one-line summary: total findings per axis, and the worst issue _within each axis_ (if any). Don't pick a single winner across axes: that's the reranking the separation exists to prevent.

## Why separate axes

A change can pass one axis and fail another:

- Code that follows every standard but implements the wrong thing → **Standards pass, Spec fail.**
- Code that does exactly what the issue asked but breaks the project's conventions → **Spec pass, Standards fail.**
- Code that is idiomatic and on-spec but crashes on an empty list → **Standards and Spec pass, Correctness fail.**

Reporting them separately stops one axis from masking the other.
