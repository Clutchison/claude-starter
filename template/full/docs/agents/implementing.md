# Implementing, reviewing and retros

The rules for writing a spec's tickets, building them, squashing them in, reviewing the spec and running its retro. The order of the steps is [`spec-workflow.md`](spec-workflow.md). **These rules override the vendored skills** (`to-tickets`, `implement-spec`, `implement`, `tdd`, `code-review`, `retro`) wherever they disagree.

## Writing tickets

Tickets are sub-issues of the spec. These rules bind a triage Agent Brief too.

- **A ticket names the existing modules, types and test helpers the work should use**, by path, not only prior art to copy. The implementer has the least room to go looking, and one not told about an existing helper rebuilds it. A pattern already written once is named as a helper to extract, so the second use is the extraction rather than a second copy. A ticket that says "as X does" about a file-local helper or a class-private mechanism names it as the helper to extract and the module it moves to; "as X does" alone reads as prior art to copy.
- **Each acceptance criterion states the invariant its mechanism serves**, so the implementer can tell when the mechanism falls short. A copied mechanism without its reason lets a partial build pass.
- **A ticket names every other path that could break its invariant**, beyond the one it builds: other callers, other entry points, other keys or commands that reach the same state. When the work wraps an existing function's errors, each of its error branches is a path; name one input per branch.
  - **A ticket that adds state the page saves in the background lists its lifecycle events as paths**: the tab closing, the component destroyed, the value edited elsewhere (another tab), what it refers to deleted, a list it depends on not loaded yet. Each gets its own criterion, and the ticket names the prior-art module for every path that module already handles, not only for the part being copied.
  - **A ticket that adds a state (a mode, a status, a new enum value) gets one criterion per surface that reacts to state**: rendering, input handling, persistence, timers, menus. Each criterion names the ticket that owns that surface. The state's own ticket covers where it is entered; the other surfaces don't know it exists.
  - **A ticket that adds or changes an async call lists what can arrive while that call is waiting**: a later user action, another answer to the same kind of request, an import or a replace that resets state, a restart. Each arrival is a path with its own criterion. The usual answer: tag each request with what it could overwrite, and act on its answer only if nothing newer happened; a newer request of the same kind wins; a reset voids earlier requests. The test holds the answer, takes the newer action, then releases the answer.
  - **Each path it names, and each surface its "What to build" lists, gets its own acceptance criterion**, with the evidence that proves the invariant there. An invariant holds only on the paths its criteria test; untested paths are where review later finds the gaps.
- **A ticket that reverses behaviour an existing test pins names that test and how it changes; that is the authorisation.** A ticket that moves earlier tests behind a new interface names each one and where its assertions go, the same way. A test's inputs are part of its assertion, so dropping a case from them is a change the ticket names. A test the ticket doesn't name, the implementer may not change (**Building a ticket**).
- **A ticket that widens what a check fails on lists every new failure, found by running the widened rule as a throwaway patch over the current tree and the step's own tests, not by counting.** Each failure gets a planned fix: repoint, allow-list, or the test that changes. A counted list misses failures, and each one missed surfaces mid-build.
- **A criterion that names a command as its evidence names one that runs the changed code.** Read what the command runs before naming it; a check that never reaches the change passes whatever the change does.
- **Each criterion's evidence is something an agent can produce.** Evidence only the user can produce goes in the spec's `ready-for-human` ticket.
  - **Before filing a criterion whose evidence needs a credential, a service or an OS, confirm the agent's machine has it** by running the read-only command that would use it. When it doesn't, the step goes in the `ready-for-human` ticket; otherwise the criterion is skipped, faked, or found impossible at review.
  - **A criterion about behaviour a user sees, in a project with a UI or a CLI, names as its evidence a run that drives the real app the way a user would**: browser automation for a web UI, the real binary for a CLI, with the app started as the `## Run` section of the project's `CLAUDE.md` says. Unit tests and `curl` against a server only support it: features have passed both and failed end to end. The Starter installs no browser tool, so the ticket names the one the project has, confirmed on the agent's machine as the bullet above says. What the user must judge by eye stays a `ready-for-human` step (next bullet).
  - **A check left to the user's eye (colours, layout, wording on screen) is a `ready-for-human` step**, whose steps start the built page on a seeded throwaway database so the user sees the real thing in a minute. Agent screenshots only support it; they never stand in for it.
  - **When a ticket parses input only the user can supply** (an export, a dump, a file from their device), **the spec's first `ready-for-human` step is getting one real sample.** Agents count its record shapes without reading its content out, and the ticket's made-up fixture copies those shapes; a fixture written from a guess passes while the real input breaks.
- **When an input takes two forms, the ticket names the inputs both forms read and which form wins**, and checks each criterion against it.
- **Check each criterion against the research the ticket cites, the spec's rules for every ticket, the ticket's other criteria, every other ticket's criteria that touch the same state (a table, an API route, a UI control) and `CODING_STANDARDS.md`**, and reword it until they agree. A criterion that contradicts any of them can't pass. Settle a clash between tickets with the user before filing; found at review, it costs a round or ships as a bug.
- **Run every example input and every claim about a tool's behaviour through the tool before filing.** An unrun claim becomes a criterion that can't pass, or sends the implementer to the wrong code.
- **A ticket that wraps an external tool lists the tool's default limits that drop input silently** (size caps, ignore files, binary detection), each with its own criterion whose evidence is a test case for that limit. A file the tool skips is a silent green.
- **A ticket adding a check step that reads files another step reads gets a criterion that runs both on one fixture.** Two steps reading one file can contradict each other, and only a shared fixture shows it.
- **Before tickets are filed, a fresh subagent checks every criterion**, and the same check runs on a triage Agent Brief before it is posted. It confirms that each criterion's evidence can be produced with the tools the project has, and that every field, type, module and command the spec or ticket names as existing really exists. A criterion that fails goes back to the ticket writer; once reworded, it goes to a fresh subagent for a recheck, neither the one that found the failure nor the writer. The writer checks its own work, so a reader without the writer's context catches what the writer assumed.
- **A field, helper or call that two tickets need has one owner ticket**; the other is blocked by it or names it. Otherwise both build it.
  - **Each shared piece of code the spec needs** (logging, persisted-file read and write, handlers or guards, error formatting, fakes, test temp folders) **has its owner ticket first in the squash order**, ahead of the touches-least rule under **Starting a spec**, and every other ticket that uses it names its path. Tickets that run in parallel each build their own copy of whatever nobody owns.
  - **When drafting agents split the tickets, the orchestrator first writes a shared-contract table and gives it to every drafter**: each helper, constant, settings key and fixture two tickets use, with its name, signature and owner ticket. The table is posted on the spec issue, as the coverage map is, so reviewers can find it. Drafters working apart name each shared piece their own way, and their tickets contradict each other.
- **A ticket cites research by path**, so the implementer can open it.
- **A ticket names an edit site by its heading or bold lead, not a line number, when another ticket of the spec edits the same file.** The other ticket's squash can move the lines, so a number goes stale before the ticket is built.
- **After slicing, map every Solution bullet and every user story to the criterion that proves it**, and post the map on the spec issue for the Spec reviewer.
  - A bullet or story with no criterion gets one.
  - A criterion mapped to a story carries the story's demand, not a weaker paraphrase: when the story says what the user sees, the criterion pins that text.
  - Where the spec's Solution and its Implementation Decisions disagree, settle it with the user before filing.

## Planning a spec

- **Every number and output line in a grilling question or a spec comes from running the code**, not memory. A wrong example in grilling becomes a wrong expected value in a ticket.
- **What grilling settles is committed to the spec branch as soon as the spec issue exists**: glossary terms, ADRs and research, in `.claude/worktrees/<PREFIX>-<spec>` cut from `origin/main`, then pushed. Written in the main checkout before the spec number is known, they move to that worktree and the main checkout is restored. Left uncommitted, they are lost or land on the wrong branch.
- **Work moved to another spec is struck from the old spec's body** by whoever moves it (`~~…~~` plus "(moved to #<n>)"). A comment alone leaves the body stating the old scope, and the Spec reviewer reviews against the body.
- **A decision that changes what the spec body says is edited into the body when it is made**, marked `(changed in #<n>: <why>)`, whether it was made while slicing or in a ticket's review. A decision that goes against a user story is settled with the user first. Reviewers and later implementers read the body, so a decision left only in a comment or a review has them working to the old text.
- **A change to behaviour the user sees is grilled on that behaviour before it is filed, as a spec (through `/to-spec`) or as tickets, even when it comes from `/improve-codebase-architecture`**: that skill's grilling loop covers the deepened module's design, not what the user sees. Left ungrilled, those decisions come up mid-build, each a pause for the user and rework. The grilling:
  - writes each rule the spec moves from advisory to enforced as its worst case with a real input (a real date, a real time zone, a real file), so a bad rule shows up on paper;
  - lists each pair of behaviour changes that touch the same state, and settles each pair.

## Starting a spec

- **When the spec branch already exists, build on it**, locally or on `origin`, merging in `origin/main` if it is behind; `implement-spec`'s "create the integration branch" would drop what grilling committed there.
- **When frontier tickets share files, set their squash order before any of them starts**: the ticket that touches least goes first. Post the order on the spec issue and fill each implementer's `<squash order>` slot. **A ticket's predecessor is the latest earlier ticket in the order that shares a file, fake or helper with it**; one that shares none has no predecessor and is squashed as soon as its CI is green. Without an order, implementers re-merge once per sibling squash. The owner ticket of a shared piece of code goes first whatever it touches (**Writing tickets**).
- **At the start of the spec, give the user each `ready-for-human` ticket's exact steps** (run the read-only ones first: **Steps for the user** in `git-workflow.md`). A step that runs the spec's new code runs it from the spec branch's worktree, because `main` lacks it until the PR merges, and ends by stopping what it started. Agent tickets go ahead meanwhile.
- **The orchestrator ticks a `ready-for-human` criterion only as the user confirms it**, and posts a hand-back on that ticket saying what the user confirmed and when. A ticket closed with an unconfirmed criterion ticked records a step that never happened, and the real step is lost.

## Building a ticket

- **The orchestrator points each implementer at [`implementer-brief.md`](implementer-brief.md)** with its slots filled, rather than writing a brief of its own.
  - **Before starting the next implementer, read the earlier hand-backs' notes for later tickets** and fill `<helpers>` with each new shared helper or constant, by path. A helper is reused only by an implementer told it exists. Name only importable helpers (a test-support module or a production module), never one inside a test file: it can be reused only by copying it or importing from the test, and pointing an implementer at it invites both.
- **Test seams come from the ticket.** Tests drive the real code through the seam the ticket names and assert what the outside sees.
  - **A test's expected value comes from the spec, a cited document or a literal, never from the code under test** (no calling the function to compute what it should return). A test whose expected value the code computes passes by construction.
  - **A new invariant test is shown red once** by breaking the code it guards, and the hand-back names that break. A test never seen red may test nothing.
  - **A script that proves behaviour is committed as a test that `scripts/check` runs.** Scratchpad proof is cleared with the session, and the next change reopens the bug with nothing failing.
  - **A "fails before the fix" proof runs the old code in its own worktree** (`git worktree add <dir> <old-sha>`, removed afterwards), never by checking old files out over your work, which risks losing it.
  - **Move or change an earlier ticket's test only when your ticket names it**, and how it changes: for a move, where each of its assertions goes. An earlier ticket's assertion is its evidence, and a test's inputs are part of its assertion. Any other change to one, including one that blocks your change, means stop and report the conflict in the hand-back; the orchestrator settles it with the spec. An old test stays beside its replacement only when it reaches something the new interface can't. The hand-back maps each title `scripts/removed-tests origin/<PREFIX>-<spec>` lists to the test that now carries its assertions, or says why it was dropped.
- **A ticket that adds a module the project's `CLAUDE.md` Layout should name, or gives a named module a new responsibility, updates the Layout** (outside the `starter:` markers) on the same branch. The Layout is how a fresh agent finds the owning module, and nobody else keeps it current.
- **An implementer edits `CODING_STANDARDS.md` only to repoint a path or name its own change moved.** Any other change it thinks a standard needs, it flags in the hand-back, and the orchestrator takes it through `/coding-standards`. The exception is a ticket whose acceptance criteria ask for the standards change. Otherwise the standards drift toward whatever the last ticket built, and the reviewer checks the code against the reworded rule.
- **A ticket lands by push, with no PR**: pushed only with `scripts/check` passing after merging the spec tip in, then CI on that push must pass. The spec's draft PR is its only PR.
- **A hand-back is done only when every path and surface the ticket names has its evidence.** One left uncovered means the ticket isn't done, whatever the hand-back says. Hand-back contents and filing found bugs: **Hand-backs and found bugs** in `docs/agents/issue-tracker.md`.
- **Parallel implementers use distinct scratch file names**, each containing the branch name, so none overwrites another's.

## Squashing into the spec branch

- **The orchestrator squashes each ticket itself** with `scripts/squash-ticket`, never through a merger subagent. A conflict it can't resolve, or a red check, goes back to the implementer, or to a fresh one on a fresh branch.
- **Before squashing, read the hand-back against every path and surface the ticket names**, and squash only when each has its evidence. A deviation from the spec's wording counts as a gap. A gap goes back to the same implementer, which still has the context. A gap is deferred only when the user agrees, recorded as a comment on both the ticket and the spec, where the Spec reviewer finds it.
- **Never stack a ticket on a red spec tip.** If the pushed tip's CI goes red, stop and fix it on a new branch before squashing or starting anything else from that tip.
- **Squash in the order set under Starting a spec.** After each squash, tell the implementer whose predecessor just landed, so it merges the new tip.

## Review before the PR to `main`

- **Run `/code-review` on the whole spec** before marking the PR ready, all three axes: Standards, Spec, Correctness. The Spec reviewer gets the spec issue's comments, so recorded decisions and deferrals count.
- **Review by ref, from the main checkout**: run `git fetch origin`, then give `/code-review` the fixed point `origin/main` and the ref `origin/<PREFIX>-<spec>`, so the diff, the commit list and every file read go through the ref (`git show origin/<PREFIX>-<spec>:<path>`). Never check the spec branch out, and never review in the spec worktree.
- **Post a numbered fix list on the spec issue** before starting the fixer: each finding with its axis, then a "Not to fix" section with the reason for each declined finding.
- **One fresh implementer fixes the whole list** on `<PREFIX>-<spec>-review`, via the brief's review-fix variant, and posts its hand-back on the spec issue citing one list item per fix.
- **A real finding outside the spec's scope is filed** (`--label needs-triage`) before the PR is marked ready, and linked from the PR body. A finding that is wrong is answered in the PR body, not fixed.
- **The PR body summarises the review**: findings per axis, what was fixed, what was declined and why, the issues filed. It ends `Closes #<spec>`.

## Retro

- **After the spec's PR merges, run `/retro-for-spec`** on the spec, its sessions, its hand-backs and the review. It runs `/retro` and the `/coding-standards` harvest together and writes nothing; the user strikes rows, then runs `/to-spec`, and that spec carries every accepted lesson.
- **A spec whose Further Notes say "Source: `/retro-for-spec`"** is a retro's own spec: ask the user whether to run its retro. Every other spec's retro is required.
- **Each lesson the user accepts lands in one place:**
  - a judgement call about code: `CODING_STANDARDS.md`, through `/coding-standards`;
  - a rule about writing tickets, building, squashing or reviewing in this project: a project-owned doc, or upstream when it is in a managed file;
  - a rule that would help every project: a `lesson` issue on claude-starter, filed by one ticket of the retro's spec;
  - a mechanical check, a tool or a fix: its own small ticket.
- **The retro's edits reach `main` like any change**, on their own branch and PR (**Branch rules**).
- **Every few specs, the retro adds a repo-wide sweep** for duplication and shallow modules (`/improve-codebase-architecture`), filed as tickets. A sweep ticket that changes what the user sees is grilled on that behaviour first (**Planning a spec**).
