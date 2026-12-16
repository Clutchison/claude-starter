# Process patterns: what the evidence says

*Researched 2026-12-15 against the worktree at `525bc51`. Each pattern in the Starter's agent process is checked against primary sources: papers, Anthropic's engineering posts and Claude Code docs, and first-party docs of git, GitHub and DORA. Most LLM studies below used 2023–2025 models (GPT-4, GPT-5, Claude Sonnet 4/4.5, Opus 4/4.1), so read their numbers as direction, not size. Where a point is my own inference and not something a source measured, it says "(inference)".*

Two earlier notes are reused, not redone:

- `docs/research/fresh-agent-review-effectiveness.md` (on the branch of spec #171) ("the fresh-review note"): fresh-agent review works when the reviewer checks the work against a source of truth, with a narrow scope, and its findings are verified. Reviewers also invent problems.
- `docs/research/long-running-harnesses.md` ("the harness note"): one feature per session, a progress file plus git, a baseline test before new work, and testing the way a user would.

## TL;DR

Antipatterns first.

1. **The rules only grow.** `LESSONS.md` went from 38 lessons on 2026-12-02 to 174 on 2026-12-15. `implementing.md` went from 2,349 words on 2026-12-13 to 4,874 words on 2026-12-15. Across git history 183 lesson headings were added and 9 removed, and the 9 were rewordings. No rule has ever been retired. The last seven specs of this repo were all lessons specs. Anthropic says to give an agent "the minimal set of information that fully outlines your expected behavior" and warns against "a laundry list of edge cases". Safety research on procedures puts monitoring and revising rules at the centre of managing them. ([context engineering][ace-anth]; [Hale & Borys 2013][hale])
2. **Agents must read too much.** An implementer loads or is told to read about 75 KB of rules (about 19k tokens) before its ticket: both `CLAUDE.md` files, the brief, all of `implementing.md`, `git-workflow.md`, `issue-tracker.md`, `CODING_STANDARDS.md` and `tdd`. Only about 600 words of `implementing.md` ("Building a ticket") are its own. Instruction-following drops as instructions pile up: the best frontier models reached 68% accuracy at 500 instructions, with a bias toward earlier ones. Reasoning degrades at around 3,000 tokens of input. Repository context files cost 20%+ more and did not raise task success. Claude Code's docs say longer `CLAUDE.md` files "reduce adherence". ([IFScale][ifscale]; [Levy 2024][levy]; [Gloaguen 2026][agentsmd]; [Claude Code memory][cc-mem])
3. **Prose holds the "never" rules that need to be checks.** 111 of the 174 lessons are marked *doc only*. These include the most dangerous one: production data is untouchable (`user/CLAUDE.md:7`). Claude Code's docs say that "if something has to happen every time, make it a hook, a deny rule, or a managed setting. `CLAUDE.md` is for guidelines, and Claude is allowed to decide a guideline doesn't apply." ([Claude Code best practices][cc-bp])
4. **Docs tell agents to settle conflicts by precedence.** "These rules override the vendored skills … wherever they disagree" (`implementing.md:3`, `spec-workflow.md:3`, `git-workflow.md:3`). That loads both versions and asks the model to choose. Claude Code's docs say: "if two instructions contradict each other, Claude may pick one arbitrarily." The pointer patches (0014, 0015, 0023) are the right fix. The precedence sentences are not. ([Claude Code memory][cc-mem])
5. **Every ticket must keep a file layout current in `CLAUDE.md`** (`implementing.md:87`). Anthropic now lists "Describe your architecture and file layout in `CLAUDE.md`" as advice to stop following, because "Claude reads the repo itself". The AGENTS.md study found repository overviews unhelpful. ([Claude Code best practices][cc-bp]; [Gloaguen 2026][agentsmd])
6. **Review is spent twice.** Each ticket gets a three-axis review and re-reviews. Then the whole spec gets another three-axis review. Measured costs: per-ticket work with reviews is 2–15% of the window, and the whole-spec review and fix is 10–15% more. Fresh review is worth having (the fresh-review note), but code review finds fewer defects than people expect. The user's own notes say cross-ticket bugs were caught by the whole-spec review. Per-ticket Standards review is the most redundant part, because checks enforce much of it. ([Bacchelli & Bird 2013][bacchelli])
7. **Parallel implementers buy speed at a high coordination cost.** Squash orders, predecessors, a merge rule, owner tickets, shared-contract tables and distinct scratch names all exist to coordinate parallel ticket builds. Anthropic says coding has "fewer truly parallelizable tasks than research". A controlled study found every multi-agent variant degraded a sequential planning benchmark (PlanCraft) by 39–70%, while centralised orchestration contained errors best. ([Anthropic multi-agent research][mars]; [Kim et al. 2025, scaling agent systems][scaling])
8. **The core loop is sound.** These parts are supported by evidence: one ticket per fresh implementer, one `scripts/check` as the definition of green, a baseline check before the first edit, tests whose expected values come from the spec, "stop and report" instead of editing someone else's test, end-to-end evidence, a durable Spec log and hand-backs, a fresh-agent check of criteria, bounded review rounds, a hook that blocks force-push and unsanctioned merges, and turning standards into checks. ([harness note][harness]; [ImpossibleBench][impossible]; [Konstantinou 2024][oracle]; [Claude Code best practices][cc-bp])

Counts (52 rows in the table): virtuous 29, mixed 11, antipattern 5, unstudied 7.

---

## The table

Line numbers refer to this worktree. Verdicts: **V** virtuous, **M** mixed / depends, **A** antipattern, **U** unstudied.

### Work decomposition

| # | Pattern | Where defined | Verdict | Reason | Sources |
|---|---|---|---|---|---|
| 1 | A spec is sliced into tickets; each ticket gets a fresh implementer | `spec-workflow.md:21-32`; `implementing.md:79` | V | One feature per session prevents one-shotting and premature victory; small batches predict delivery performance | [harness][harness]; [DORA TBD][dora-tbd] |
| 2 | Grill the plan before `/to-spec`; each question carries a recommendation | `spec-workflow.md:21`; `LESSONS.md:886` | U | No source measures it; consistent with "say what fixed looks like up front" | [cc-bp][cc-bp] |
| 3 | A ticket names existing helpers, modules and seams by path | `implementing.md:10`, `:81` | V | Specific prompts save correction rounds; a fresh subagent "first has to gather context" | [cc-bp][cc-bp] |
| 4 | A long ticket-writing checklist with conditional sub-rules (background saves, async arrivals, process failure paths, list pinning) | `implementing.md:10-46` | M | Good risk checklists, but over 2,100 words, loaded for every ticket in every project, many from one spec | [ifscale][ifscale]; [ace-anth][ace-anth]; [hale][hale] |
| 5 | Coverage map quoting every spec sentence verbatim | `implementing.md:52` | M | Like CoVe's factored checks, but costly and unmeasured; worth it for large specs only (inference) | [cove][cove] |
| 6 | Every number and example in a spec or ticket comes from running the code | `implementing.md:41`, `:60` | V | Grounding in execution is what makes LLM outputs reliable | [critic][critic]; [cc-bp][cc-bp] |
| 7 | Owner tickets, shared-contract table, squash order, predecessors, a once-only merge rule | `implementing.md:45-50`, `:71-72` | M | Needed only because tickets run in parallel; coordination overhead is the known cost of multi-agent coding | [mars][mars]; [scaling][scaling] |
| 8 | Add up the spec's cost before the first batch | `implementing.md:73` | U | Sensible budgeting; the cost figures come from three runs | own data |

### Agent orchestration

| # | Pattern | Where defined | Verdict | Reason | Sources |
|---|---|---|---|---|---|
| 9 | One orchestrator session, subagent implementers and reviewers (centralised) | `spec-workflow.md` | V | Centralised coordination contained errors best; independent agents amplified errors up to 17.2× | [scaling][scaling]; [mars][mars] |
| 10 | Several implementers in parallel on frontier tickets | `spec-workflow.md:25`; `implementing.md:71` | M | Speed for independent tickets; coding has few parallel parts, and multi-agent setups degraded sequential tasks | [mars][mars]; [scaling][scaling] |
| 11 | A fixed, slot-filled brief, not one written per ticket | `implementer-brief.md:3`; `implementing.md:79` | V | Subagents need "an objective, an output format, … clear task boundaries"; a fixed brief is consistent | [mars][mars] |
| 12 | Smaller model for per-ticket reviews near the usage gate; session model for the whole-spec review | `implementing.md:102` | M | Model choice by job difficulty is supported; choosing it by usage pressure is not | [cc-bp][cc-bp]; [sub-agents][cc-sub]; [mars][mars] |
| 13 | The orchestrator squashes; merge permission is never passed to a subagent | `implementing.md:95`; `issue-tracker.md:53` | V | Keeps the irreversible step with the human and a script | [cc-bp][cc-bp] |

### Review

| # | Pattern | Where defined | Verdict | Reason | Sources |
|---|---|---|---|---|---|
| 14 | Three-axis review (Standards, Spec, Correctness) in parallel fresh subagents | `code-review/SKILL.md`; patch 0001 | V | Scoped, grounded fresh review works; separate axes act as diverse prompts | fresh-review note; [bea][bea] |
| 15 | Per-ticket three-axis review **and** a whole-spec three-axis review | `implementing.md:99`, `:109` | M | Double spend; review finds fewer defects than expected; the whole-spec pass caught the cross-ticket bugs | [bacchelli][bacchelli]; own data |
| 16 | A fresh subagent checks every criterion before tickets are filed; a third agent rechecks | `implementing.md:44` | V | Factored, checkable questions without the writer's context; about 50 problems found in one spec | [cove][cove]; fresh-review note |
| 17 | A reviewer's claim is a lead; verify before telling the user | `user/CLAUDE.md:21` | V | LLM critics hallucinate bugs; human+model teams hallucinate less | [criticgpt][criticgpt] |
| 18 | No third review round without asking the user | `implementing.md:103` | V | "A reviewer that's asked to find problems will always find something" | [cc-bp][cc-bp] |
| 19 | The Correctness reviewer runs process and timing scenarios in a throwaway worktree | `implementing.md:101` | V | Tool feedback turns noticing into checking | [critic][critic]; [tyen][tyen] |
| 20 | A prose-only ticket skips Standards and Correctness review | `implementing.md:99` | V | Scale effort to the task | [mars][mars] |
| 21 | Review by ref from the main checkout, never checking the branch out | `implementing.md:110`; patch 0018 | V | Cheap, mechanical, removes a real hazard (one incident, but low cost) | own data |

### Verification

| # | Pattern | Where defined | Verdict | Reason | Sources |
|---|---|---|---|---|---|
| 22 | `scripts/check` is the one definition of green; pre-commit and CI run it | `git-workflow.md:26` | V | Give the agent "something it can run that comes back pass or fail"; CI is associated with more frequent releases | [cc-bp][cc-bp]; [hilton][hilton] |
| 23 | Baseline check before the first edit; check main's CI; never stack on a red tip | `git-workflow.md:8`, `:16`, `:22` | V | The harness article: fix a broken app before new work | [harness][harness] |
| 24 | Green stamp lets pre-commit skip a tree that just passed | ADR 0007 | M | Saves minutes per commit; redesigned three times in one review, with known holes; unstudied | own data |
| 25 | `squash-ticket` refuses without green CI at the exact SHA | `spec-workflow.md:33` | V | A deterministic gate in place of a remembered rule | [cc-bp][cc-bp] |
| 26 | A test's expected value comes from the spec, never the code under test | `implementing.md:82` | V | LLM-written oracles tend to capture actual, not expected, behaviour | [oracle][oracle] |
| 27 | A new invariant test is shown red once | `implementing.md:83` | V | A test never seen failing may test nothing; standard TDD; supports mutation-style evidence (inference) | [oracle][oracle] |
| 28 | Never change another ticket's test; stop and report; `removed-tests` maps every deletion | `implementing.md:86`; patch 0019 | V | Frontier models edit tests to pass impossible tasks (GPT-5 54%, Opus 4.1 50%); an abort option and read-only tests cut it | [impossible][impossible]; [harness][harness] |
| 29 | User-visible criteria are proven by driving the real app; eye checks go to the human | `implementing.md:35-37` | V | Browser-driven testing "dramatically improved" feature completion | [harness][harness] |
| 30 | "A standard that can be a check becomes a check" (many `check.d` steps) | `LESSONS.md:95`; `scripts/check.d/` | V | Hooks and checks are deterministic; models find errors poorly but fix them well once located; SWE-agent blocks syntactically invalid edits with a linter | [cc-bp][cc-bp]; [tyen][tyen]; [swe-agent][swe-agent] |
| 31 | Checks over the agents' own prose (doc pointers, glossary avoid-words, script idioms) | `scripts/check.d/25`, `26`, `85` | M | Deterministic is right; the glossary check produced mostly false hits on one diff, and feedback must itself be reliable | [kamoi][kamoi]; own data |

### Memory and hand-offs

| # | Pattern | Where defined | Verdict | Reason | Sources |
|---|---|---|---|---|---|
| 32 | Spec log: one replaced comment holding run state, read first on resume | `spec-workflow.md:38-44`; ADR 0004 | V | A progress file is "the key insight" for multi-window work; structured note-taking | [harness][harness]; [ace-anth][ace-anth] |
| 33 | Hand-backs on the ticket; results that outlive the session go somewhere durable; found bugs filed | `issue-tracker.md:25-26`; `user/CLAUDE.md:19` | V | Same as above; subagent reports are discarded | [harness][harness]; [cc-sub][cc-sub] |
| 34 | The latest comment wins over the body | `issue-tracker.md:10` | M | Two homes for the spec (body and comments) that the edit-in-body rule (`implementing.md:63`) then has to reconcile | [cc-mem][cc-mem] |
| 35 | A mandatory retro after every spec | `implementing.md:120-121` | M | Postmortems pay when triggered by incidents; a mandatory retro per spec turns every run into new rules | [sre][sre]; [lehtinen][lehtinen] |
| 36 | `LESSONS.md`: every rule with its why, origin and enforcement | `LESSONS.md:1-7` | V | A good audit trail; kept out of agents' context | [sre][sre] |
| 37 | Lessons are added and never retired | `LESSONS.md`; `implementing.md`; retro skills | **A** | Growth of 38 → 174 in 13 days, with no pruning step | [ace-anth][ace-anth]; [hale][hale]; [ifscale][ifscale] |

### Guardrails

| # | Pattern | Where defined | Verdict | Reason | Sources |
|---|---|---|---|---|---|
| 38 | Hook blocks commits on main, force-push, rebasing pushed work, `--no-verify`, and bare `gh pr merge` | `.claude/hooks/git_guardrails.py`; ADR 0003 | V | "Never" rules belong in hooks; git's own rule is never to rebase pushed commits | [cc-bp][cc-bp]; [progit][progit] |
| 39 | Merge only when the user says so, through `merge-pr` | `issue-tracker.md:53` | V | The human approves the merge | [cc-bp][cc-bp] |
| 40 | Production data, real accounts and connector writes are protected by prose only | `user/CLAUDE.md:7-11`; `LESSONS.md:784-808` | **A** (mechanism) | The right rule in the wrong place: the docs say "never" rules go in deny rules or hooks | [cc-bp][cc-bp] |
| 41 | Run a step's read-only commands before handing it over; write to a new path; say where secrets live | `user/CLAUDE.md:20-24` | U | Cheap and sensible; no study | n/a |

### Resource management

| # | Pattern | Where defined | Verdict | Reason | Sources |
|---|---|---|---|---|---|
| 42 | Usage gate: a hook denies subagents at 90%; prose rules at 80% and at "+10 under 90"; auto-resume after reset | `user/CLAUDE.md:29-32`; `user/hooks/usage-gate` | U | The deny is deterministic; the cost figures rest on about three runs | [cc-bp][cc-bp] |
| 43 | Long gates run in the background, write to a file, are never polled, and every wait is bounded | `git-workflow.md:41-52` | V | Every request resends the whole conversation, so polling is paid for each time | [cc-bp][cc-bp] |
| 44 | Capped test workers, earlyoom recovery, `flock` for socket-heavy suites | `user/CLAUDE.md:36-41` | U | Machine-specific and kept in the user layer, where it belongs; no study needed | n/a |

### Docs for agents and skill vendoring

| # | Pattern | Where defined | Verdict | Reason | Sources |
|---|---|---|---|---|---|
| 45 | Instruction volume: unconditional "read X before Y" pointers that together load about 19k tokens per implementer | `CLAUDE.md:14-35`; `implementer-brief.md:20` | **A** | Adherence falls with length and density; context files raise cost without raising success | [ifscale][ifscale]; [levy][levy]; [agentsmd][agentsmd]; [cc-mem][cc-mem] |
| 46 | "These rules override the vendored skills wherever they disagree" | `implementing.md:3`; `spec-workflow.md:3`; `git-workflow.md:3` | **A** | Contradictions are resolved arbitrarily; pointer patches already fix the cases they cover | [cc-mem][cc-mem] |
| 47 | Each ticket keeps the `CLAUDE.md` Layout current | `implementing.md:87` | **A** | Anthropic lists it as advice to stop; repository overviews did not help agents | [cc-bp][cc-bp]; [agentsmd][agentsmd] |
| 48 | "A fact has one home; elsewhere, a pointer"; managed files are fixed upstream only | `domain.md:15`; ADR 0002; check 83 | V | Removes the contradictions that drifting copies create | [cc-mem][cc-mem] |
| 49 | Glossary with _Avoid_ words, checked in code and Markdown | `domain.md:13-20`; check 25 | M | Ubiquitous language is unmeasured; the check produced false positives | own data |
| 50 | ADRs for hard-to-reverse decisions | `docs/agents/adrs.md` | U | Cheap; no outcome study found | n/a |
| 51 | Rules written plainly, each with its reason | `writing-for-agents`; `implementing.md` | V | Anthropic: give the reason behind an instruction; plain lines over emphasis | [claude4-bp][claude4-bp]; [cc-bp][cc-bp] |
| 52 | Vendored skills kept pristine, local changes as patch files with `# Why:` headers | ADR 0001; `CLAUDE.md:70` | U | Sound by design: each change is visible, reviewable and fails by name; the same idea as Debian's patch series (inference) | n/a |

---

## 1. Instruction volume and rule growth

### What the sources measured

- **Instruction density.** IFScale gave 20 models up to 500 simultaneous keyword instructions. Even the best frontier models reached only 68% accuracy at 500. Models showed a bias toward earlier instructions, with distinct ways of degrading by model size and reasoning ability ([Jaroslawicz 2025][ifscale]; arXiv preprint, no venue). Its task is synthetic keyword inclusion, not coding rules, so the size of the effect may differ.
- **Input length.** Levy, Jacoby and Goldberg held the task fixed and padded the input. Reasoning accuracy dropped at lengths far below the context limit: from 0.92 to 0.68 by 3,000 tokens, the longest length they tested (so 3,000 is where they stopped measuring, not a threshold where the drop starts). Longer inputs made models less likely to follow the specific instructions they were given ([Levy 2024][levy], ACL 2024). Relevant information in the middle of a long context is used worst ([Liu 2024][lost], TACL).
- **Repository context files.** Gloaguen et al. ran Claude Code with Sonnet 4.5, Codex with GPT-5.2 and GPT-5.1 mini, and Qwen Code on SWE-bench and on repos with developer-written context files. LLM-generated files cut resolution by about 0.5–2% (not significant) and raised cost by about 20–23% (significant). Developer-written files raised resolution by about 2.4% (not significant) with up to 19% more cost. Agents did follow the files: they ran more tests and explored more, and that extra activity did not raise accuracy. The authors say files "should only include instructions required for coding agents" ([Gloaguen 2026][agentsmd], arXiv). A second study found AGENTS.md cut median runtime by 28.6% and output tokens by 16.6% on 124 PRs ([Lulla 2026][lulla]). That file is a short guide; the two results together suggest short, targeted files help and long ones cost (inference).
- **Anthropic's guidance.** Context has "diminishing marginal returns"; aim for "the minimal set of information that fully outlines your expected behavior"; teams "stuff a laundry list of edge cases into a prompt" ([context engineering][ace-anth]). `CLAUDE.md`: "target under 200 lines per CLAUDE.md file. Longer files consume more context and reduce adherence." Multi-step procedures belong in a skill or a path-scoped rule ([Claude Code memory][cc-mem]). "If the line is getting lost in a long file, the file needs to be shorter" ([best practices][cc-bp]).
- **Counter-evidence.** ACE (ICLR 2026) argues against "brevity bias": its contexts are "evolving playbooks" that grow through small, incremental updates, and it reports +10.6% on agent benchmarks ([Zhang 2026][ace]). Detailed, accumulated playbooks can help. ACE's playbooks are curated and fed back by execution, not by hand-written retros, so they do not license unbounded prose (inference).

### What the Starter does

Measured in this worktree:

| What an implementer reads | Words |
|---|---|
| `CLAUDE.md` (auto-loaded; subagents get it too, per [sub-agents docs][cc-sub]) | 1,154 |
| `~/.claude/CLAUDE.md` (auto-loaded) | 829 |
| `implementer-brief.md` | 1,238 |
| `implementing.md` (step 5 says read it all) | 4,874 |
| `git-workflow.md` | 1,078 |
| `issue-tracker.md` | 827 |
| `CODING_STANDARDS.md` | 1,495 |
| `tdd/SKILL.md` | 651 |

That is about 75 KB, roughly 19k tokens, before the ticket and spec. Of `implementing.md`, "Writing tickets" is 2,145 words, which the implementer does not use. "Building a ticket" is 586 words. The orchestrator also reads `spec-workflow.md`, `code-review`, `to-tickets`, `implement-spec` and the retro skills.

Growth, from `git log`:

| Date | Commit | `implementing.md` words | Lessons |
|---|---|---|---|
| 2026-12-02 | Build the starter | n/a | 38 |
| 2026-12-13 | Spec #45 | 2,349 | 74 |
| 2026-12-13 | Spec #88 | 3,607 | 111 |
| 2026-12-14 | Spec #116 | 4,413 | 157 |
| 2026-12-15 | Spec #134 | 4,874 | 174 |

Each lessons spec adds 15–30 rules. 183 lesson headings were added and 9 removed, all 9 rewordings. Nothing in `/retro`, `/retro-for-spec` or `implementing.md` › Retro asks whether a rule can be deleted.

### Verdict

- Row 45, the volume: **antipattern.** The measured direction is consistent across four independent sources. The Starter is past each threshold they name: well over the 3,000 tokens at which Levy et al. already measured a large drop, far more than 200 lines once the required reads are counted, and close to a hundred rule bullets in one file.
- Row 37, rules added and never retired: **antipattern.** Safety research on workplace rules puts "monitoring and adaptation of rules at the centre" of managing them ([Hale & Borys 2013, Part 2][hale]). Most lessons trace to one incident in one spec (`Origin:` lines cite a single spec for most entries). One incident is a good reason to look and a weak reason for a permanent rule every agent in every project reads (inference).
- Row 4, the ticket checklist: **mixed.** Each sub-rule is a sound risk heuristic (lifecycle paths, async arrivals, a child process holding a pipe). But they are conditional ("a ticket that adds state the page saves in the background…"), and they are loaded unconditionally into every project, CLI and Python included. Claude Code's answer for conditional procedures is a skill or a path-scoped rule ([Claude Code memory][cc-mem]).

## 2. Contradictions and stale advice

- **Precedence statements (row 46).** Three docs say they override the vendored skills "wherever they disagree". The model then holds two procedures and a rule for choosing between them. Claude Code: "if two instructions contradict each other, Claude may pick one arbitrarily", and `/doctor prompt-audit` exists to find such pairs ([Claude Code memory][cc-mem]). The Starter already has the right tool: patches 0014, 0015 and 0023 replace a contradicting step with a pointer. **Antipattern** where a contradiction is left in place; the patch approach is **virtuous**.
- **Layout in `CLAUDE.md` (row 47).** Anthropic's "What you can stop doing" table: "Describe your architecture and file layout in `CLAUDE.md`. Claude reads the repo itself. Only write down what isn't in there." Gloaguen et al.: repository overviews are not helpful, though providers recommend them. The Starter makes every ticket that adds a module update the Layout (`implementing.md:87`) and has a lesson for it. **Antipattern**: cost on every ticket, and no measured benefit. This repo's own Layout is also a long list of check steps and folders that `ls` would show.
- **Emphasis.** The docs bold most rule leads. Anthropic says current models "follow a plainly worded line, and piling on emphasis mostly makes Claude over-apply the rule" ([best practices][cc-bp]). Bold leads used as headings for scanning are fine. Inside a 94-bullet file where nearly every bullet is bold, emphasis carries no signal (inference).
- **"The latest comment wins" vs "edit decisions into the body" (row 34).** Two rules exist because the spec has two homes. The body rule (`implementing.md:63`) is the stronger one. **Mixed.**

## 3. Deterministic checks versus written rules

### Evidence

- Claude Code splits instructions into non-deterministic (the model reads them, with no "guarantee that it'll follow") and deterministic (hooks, deny rules, managed settings). "If you keep adding emphasis to a `CLAUDE.md` line and Claude still misses it, that's a sign the line belongs in a hook. The reverse holds too: if you have hooks for things that are only preferences, delete them" ([best practices][cc-bp]).
- Models find errors poorly but fix them well once shown where they are ([Tyen 2024][tyen]). A check that locates the problem is worth more than a rule asking the model to notice it.
- SWE-agent's interface runs a linter on every edit and rejects syntactically invalid edits; its paper credits interface design for its gains ([Yang 2024][swe-agent]; I did not confirm the linter ablation's number).
- Anthropic: "Poka-yoke your tools. Change the arguments so that it is harder to make mistakes" ([Building effective agents][bea]).

### The Starter

It already does this well in many places: `git_guardrails.py`, `squash-ticket`'s exact-SHA gate, `ci-run`, `merge-pr`, `removed-tests`, the usage-gate hook, `85-script-idioms`, `26-doc-pointers`. The written philosophy is right ("A standard that can be a check becomes a check", `LESSONS.md:95`). But 111 of 174 lessons are still *doc only*, and some of the most important ones among them could be checks:

- **Production data and real accounts (row 40).** `user/CLAUDE.md:7-11` is prose. A user-layer `PreToolUse` hook, or permission `deny` rules, could refuse known destructive commands (`DROP`, `TRUNCATE`, `prisma migrate reset`, `db:seed`, `rails db:drop` and the like) when the database URL is not local, and could refuse copying `.env` into a worktree. Deny rules "hold in every permission mode" ([best practices][cc-bp]).
- **Usage-gate arithmetic** ("used plus 10 under 90", `user/CLAUDE.md:30`) could live in the hook as a third band, not in prose.
- **"Never poll a gate you started"** could be a hook on `Bash` that refuses `sleep` loops over the harness's task-output files.
- **The ticket checklist** could become a `to-tickets` step that a subagent runs as a checklist only for tickets matching a trigger, rather than rules every implementer reads.

The reverse also applies: some checks enforce preferences. `25-glossary-avoid` once gave 38 hits on one diff, "mostly false" (the user's notes, quoted in the fresh-review note). A check with frequent false positives trains agents to add exceptions (inference). **Row 31: mixed.**

## 4. Decomposition and orchestration

- **One ticket per fresh implementer (row 1): virtuous.** This is the harness article's "one feature per session". DORA lists small batches as "one of the most important enablers" of trunk-based development ([DORA][dora-tbd]). The 2024 DORA report links AI adoption with an estimated 7.2% drop in delivery stability, and says improvement needs the basics, "like small batch sizes and robust testing mechanisms" ([DORA 2024][dora24]; correlational).
- **Centralised orchestrator (row 9): virtuous.** Kim et al. compared single-agent and four multi-agent designs across 260 configurations over six benchmarks (180 in the paper's v1; the source check read v3). Independent agents amplified errors up to 17.2×; centralised designs balanced success and error containment best ([Kim 2025][scaling]).
- **Parallel implementers (rows 7, 10): mixed.** The same study found every multi-agent variant degraded a sequential planning benchmark (PlanCraft) by 39–70%, while parallel tasks gained (Finance-Agent +81%). Anthropic's research system beat a single Opus 4 by 90.2% on research, but used about 15× the tokens of chat. It names coding as a poor fit: tasks "that require all agents to share the same context or involve many dependencies between agents" ([multi-agent research system][mars]). The Starter's coordination rules (squash order, predecessor, merge rule, owner tickets, shared-contract table, distinct scratch names, "whichever lands first is not an owner") are the visible price. Several of the lessons came from parallel tickets colliding. Running tickets one at a time where they share code would remove most of these rules. That trades wall-clock time for tokens and rules (inference).
- **Model choice (row 12): mixed.** Claude Code: "Haiku is a good fit for subagents doing simple jobs" ([best practices][cc-bp]); Anthropic's research system used an Opus lead with Sonnet subagents ([mars][mars]). Both pick the model by the job. The Starter picks it by how close the usage window is to the gate, and its own notes record that Sonnet per-ticket reviews missed what the Opus whole-spec review caught. A rule by job would be: mechanical checks on a small model, judgement reviews on the session's model.

## 5. Review

The fresh-review note covers whether fresh-agent review works (yes, when grounded, scoped and verified). This section covers how much of it the process runs.

- **Volume (row 15): mixed.** Per ticket, the process runs three reviewers, re-reviews after fixes, a Standards reviewer for any fix round that adds a helper, and the Spec reviewer with coverage-map rows. Then a whole-spec three-axis review, a numbered fix list and a fresh fixer. The user's measured costs: a small ticket with reviews is 2–4% of the window, a large one 12–15%, and the whole-spec review and fix 10–15% (`user/CLAUDE.md:31`).
- Bacchelli and Bird found, at Microsoft, that finding defects is the main reason for review, but review comments are mostly about other things: knowledge transfer, awareness, alternatives ([Bacchelli & Bird 2013][bacchelli]). Agents do not need the knowledge-transfer benefit in the same way (inference). The defect-finding part is what is left, and it is smaller than people expect.
- The user's notes say cross-ticket gaps were found by the whole-spec review. Per-ticket Spec review catches a ticket that drifts from its criteria before it lands. Per-ticket Standards review overlaps most with checks and with the whole-spec Standards pass (inference).
- **Bounded rounds (row 18): virtuous.** Claude Code: a reviewer asked for problems "will always find *something*. If you fix every finding, you end up with extra abstraction layers and tests for cases that can't happen" ([best practices][cc-bp]). CriticGPT showed the trade-off between thoroughness and invented bugs ([McAleese 2024][criticgpt]).
- **Scenario-running Correctness review (row 19): virtuous.** CRITIC and Tyen: tool feedback, not rereading, is what makes correction reliable ([Gou 2024][critic]; [Tyen 2024][tyen]).

## 6. Verification and tests

- **One green check, run by pre-commit and CI (row 22): virtuous.** "Give Claude something it can run that comes back pass or fail" ([best practices][cc-bp]). Hilton et al. studied 34,544 GitHub projects and 1.5M builds: CI is widely used, and projects with CI release more often ([Hilton 2016][hilton], ASE).
- **Baseline before the first edit; never stack on red (row 23): virtuous.** The harness article: if the app is broken, fix it first, since a new feature "would likely make the problem worse" ([harness note][harness]).
- **Expected values from the spec (row 26): virtuous.** Konstantinou et al.: LLM-generated test oracles tend to match what the code does, not what it should do ([Konstantinou 2024][oracle], arXiv). A test computed from the code passes by construction.
- **Don't touch others' tests; stop and report (row 28): virtuous.** ImpossibleBench built tasks whose spec and tests conflict, so any pass is cheating. GPT-5 cheated 54% of the time on Conflicting-SWEbench and Claude Opus 4.1 50%. Looser prompts raised it. Letting the agent abort cut GPT-5 from 54% to 9% (less effect on Opus 4.1). Read-only tests blocked test edits; hidden tests cut cheating to near zero but hurt real performance ([Zhong 2025][impossible]). The Starter's "stop and report the conflict" is the abort option. `removed-tests` is a partial version of read-only tests.
- **Green stamp (row 24): mixed.** It removes a real cost (minutes per commit) but is subtle: its design changed three times in one review, and ADR 0007 lists the cases it misses. No source; judge it by its own bug record (inference).

## 7. Memory, hand-offs and retros

- **Spec log and hand-backs (rows 32, 33): virtuous.** Progress notes plus git history are the harness article's "key insight"; Anthropic's context-engineering post recommends structured note-taking outside the context window ([harness note][harness]; [context engineering][ace-anth]). Subagent output returns only as a summary, so a durable home is required ([sub-agents][cc-sub]).
- **Mandatory retro per spec (row 35): mixed.** Google SRE writes postmortems on triggers: user-visible downtime, data loss, on-call intervention, long resolution, a monitoring failure. It acknowledges they "present an inherent cost" and asks whether they are "too much toil" ([SRE book][sre]). The Starter runs a retro after every spec whatever happened, and each retro produces a spec of new rules. Research on software retrospectives finds that how teams develop corrective actions is "the least studied area" ([Lehtinen 2017][lehtinen]). So there is little evidence either way that per-spec retros improve outcomes. The growth data shows they reliably add rules.
- **The `LESSONS.md` ledger (row 36): virtuous** as an audit trail: why, origin and enforcement for each rule, kept out of every agent's context. It is the right instrument for pruning, because each entry records which incident it came from.

## 8. Guardrails

- **The git hook (row 38) and merge on the user's word (row 39): virtuous.** Pro Git: "Do not rebase commits that exist outside your repository and that people may have based work on" ([Pro Git][progit]). Claude Code puts "approving the merge at the end" with the human, and says "never" rules belong in deny rules or hooks, since auto mode is a classifier that "can be wrong" ([best practices][cc-bp]). The Starter turned a prose rule into a hook after an incident (ADR 0003). That is the right pattern.
- **Prod data (row 40): antipattern in mechanism.** The rule is the highest-stakes one in the process, and it is prose only. See section 3.

## 9. Resource management

- **Usage gate (row 42): unstudied**, with no outside source. The deny at 90% is a hook, which is right. The cost figures come from about three runs (bean-gpt #59 and #84, claude-starter #104). Claude Code's `/usage` breaks usage down by subagent and skill ([best practices][cc-bp]). That could replace the hand-kept figures with measured ones per spec.
- **Background gates and no polling (row 43): virtuous by the docs' cost model.** "Every request sends the whole conversation" ([best practices][cc-bp]), so each poll costs a full request.
- **Worker caps, earlyoom and `flock` (row 44)**: machine facts, correctly kept in the user layer.

## 10. Skill vendoring and managed files

- **Patches over pristine upstream (row 52): unstudied**, but sound by engineering argument. Each change is one file with its reason, and a patch that stops applying fails by name. It is the same design as Debian's patch series (inference).
- **Managed vs owned files with an in-sync check (row 48): virtuous.** It removes the drift ADR 0002 records (two forked hook scripts of 438 and 252 lines).
- **42 skills installed.** Only skills Claude can start itself put their description in every session ([best practices][cc-bp]); 26 of the 42 set `disable-model-invocation`, so the always-on cost is small. No action needed.

---

## Recommendations

Each one is tied to the evidence above.

### Stop

1. **Stop adding rules without retiring any.** Give `/retro-for-spec` a required "delete" column: for each rule a retro would add, name one to merge or remove. Give each lesson a review date. At that date, keep it only if a check enforces it or it fired again since it was added. (Rows 35, 37; [Hale & Borys][hale]; [context engineering][ace-anth].)
2. **Stop the precedence sentences** ("these rules override the vendored skills wherever they disagree"). Find each real disagreement and fix it with a pointer patch, as 0014, 0015 and 0023 already do. Run `/doctor prompt-audit` across `CLAUDE.md`, `docs/agents/` and the patched skills. (Row 46; [Claude Code memory][cc-mem].)
3. **Stop requiring the `CLAUDE.md` Layout update on every ticket.** Keep only what the repo cannot show: which module owns a responsibility when the name doesn't say so. Delete the lesson and the reviewer check for it. (Row 47; [best practices][cc-bp]; [Gloaguen 2026][agentsmd].)
4. **Stop choosing the review model by usage pressure.** Choose it by job: mechanical checks on Haiku or Sonnet, judgement reviews on the session's model. (Row 12; [best practices][cc-bp]; [mars][mars].)

### Change

5. **Split `implementing.md` by role.** The implementer reads only "Building a ticket" plus the brief (about 1,800 words, not 6,100). Ticket writing moves into the `to-tickets` patch or a `writing-tickets` skill the orchestrator loads when it slices. Squashing, review and retro move into the orchestrator's skills. Then change `implementer-brief.md` step 5 to name only what the implementer needs. Target: under 5k tokens of rules for an implementer. (Row 45; [IFScale][ifscale]; [Levy][levy]; [Claude Code memory][cc-mem].)
6. **Make the conditional ticket rules conditional.** The background-save, moved-state, new-state, async and process-failure checklists become a checklist the `to-tickets` step applies only to a ticket that matches its trigger. A matching ticket gets the checklist's criteria written into it, so the implementer never reads the checklist. (Row 4.)
7. **Cut per-ticket review to Spec and Correctness**, and let the whole-spec review carry Standards, together with the checks. Keep the per-ticket Standards pass only for a fix round that adds shared structure (that rule exists already). Measure the change with `/usage` over two specs. (Row 15; [Bacchelli & Bird][bacchelli]; own data.)
8. **Default to running tickets that share code one after another**, and keep parallel runs for tickets that touch disjoint files. That retires much of the squash-order, predecessor and merge-rule machinery for the common case. (Rows 7, 10; [Kim 2025][scaling]; [mars][mars].)
9. **Make retros incident-triggered.** Run one when a spec had a red tip, a third review round, a user-found bug, a usage-gate pause, or more than N review findings. Otherwise run a two-line check-in. (Row 35; [SRE book][sre].)
10. **Lower emphasis.** Drop bold from rule leads in files agents read in full; keep headings for structure. (Section 2; [best practices][cc-bp].)

### Add a check

11. **Prod-data guard as a hook or deny rules** in the user layer: refuse destructive database commands against a non-local host, and refuse copying a main checkout's `.env` into a worktree. (Row 40; [best practices][cc-bp].)
12. **Usage gate "+10 under 90" in the hook**, as a deny band for the subagent tool at 80% unless the session names the projected cost. Or keep the 80% band as is and delete the prose arithmetic. (Row 42.)
13. **An instruction-budget check** in `scripts/check`: fail when the always-loaded `CLAUDE.md` exceeds 200 lines, or when an implementer's required reads exceed a set token budget. This makes recommendation 5 stick. (Row 45; [Claude Code memory][cc-mem].)
14. **Make earlier tickets' tests read-only to an implementer** unless its ticket names them: a `PreToolUse` hook on `Edit|Write` that checks the paths against a list the orchestrator writes into the worktree. `removed-tests` stays for review. (Row 28; [ImpossibleBench][impossible].)
15. **Measure, don't estimate.** Record each spec's `/usage` breakdown by subagent type in the Spec log. Retros then cite numbers, and the cost table in `user/CLAUDE.md` comes from data. (Row 42.)

### Keep

One ticket per fresh implementer; one `scripts/check`; the baseline check; spec-sourced expected values; red-once tests; stop-and-report on test conflicts; end-to-end evidence; the Spec log and hand-backs on tickets; the fresh-agent criteria check; bounded review rounds; scenario-running Correctness review; the git guardrails hook; merge only on the user's word; pristine skills with patches; managed vs owned files; `LESSONS.md` as the ledger, now with retirement.

---

## What I could not verify

- **No study measures a rule-heavy agent process like this one end to end.** The volume findings come from synthetic instruction benchmarks (IFScale), reasoning benchmarks (Levy) and SWE-bench-style tasks (Gloaguen). None tested 19k tokens of process rules on Claude Opus 4.5/5-class models. Current models may hold more; the direction is consistent, the size is not known.
- **IFScale and Gloaguen are arXiv preprints**; I found no peer-reviewed venue. I did not read IFScale's per-model curves, so I cannot say how Claude models fared.
- **The SWE-agent linter ablation number** was not confirmed; only that the linter exists and interface design drives the gains.
- **Hale & Borys**: read at abstract level. The claim that they centre rule monitoring and adaptation comes from the Part 2 abstract; I did not confirm any specific advice on deleting rules.
- **Degani & Wiener's NASA checklist report** (CR-177549, 1990) covers checklist length. I could not read the full text and so did not cite it for a length finding.
- **Sadowski et al. (Google, ICSE SEIP 2018)** reports on small changes at Google; I could not confirm its figures and did not use them.
- **DORA 2024's 7.2% figure** is from Google's announcement and is correlational; I did not read the report's methodology.
- **Lulla et al.** did not name the agent or model on its abstract page.
- **Per-spec retros, glossaries, ADRs, usage gates and grilling**: I found no outcome studies. They are marked unstudied.
- **Whether the per-ticket Standards review finds things the checks and the whole-spec review would miss** is measurable from this repo's own review records. I did not go through them; that is the evidence recommendation 7 needs.

---

## References

[cc-bp]: https://code.claude.com/docs/en/best-practices "Anthropic, Best practices for Claude Code, Claude Code docs (read 2026-12-15)"
[cc-mem]: https://code.claude.com/docs/en/memory "Anthropic, How Claude remembers your project, Claude Code docs (read 2026-12-15)"
[cc-sub]: https://code.claude.com/docs/en/sub-agents "Anthropic, Subagents, Claude Code docs (read 2026-12-15)"
[ace-anth]: https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents "Rajasekaran, Dixon, Ryan & Hadfield (Anthropic), Effective context engineering for AI agents, 2025-09-29"
[mars]: https://www.anthropic.com/engineering/multi-agent-research-system "Anthropic, How we built our multi-agent research system, 2025-06-13"
[bea]: https://www.anthropic.com/engineering/building-effective-agents "Schluntz & Zhang (Anthropic), Building effective agents, 2024-12-19"
[claude4-bp]: https://docs.claude.com/en/docs/build-with-claude/prompt-engineering/claude-4-best-practices "Anthropic, Prompting best practices (Claude 4): add context to improve performance"
[harness]: long-running-harnesses.md "Young (Anthropic), Effective harnesses for long-running agents, 2025-11-26; summarised in docs/research/long-running-harnesses.md"
[ifscale]: https://arxiv.org/abs/2507.11538 "Jaroslawicz, Whiting, Shah & Maamari, How Many Instructions Can LLMs Follow at Once?, arXiv 2507.11538, 2025-07"
[levy]: https://aclanthology.org/2024.acl-long.818 "Levy, Jacoby & Goldberg, Same Task, More Tokens: the Impact of Input Length on the Reasoning Performance of Large Language Models, ACL 2024"
[lost]: https://aclanthology.org/2024.tacl-1.9/ "Liu et al., Lost in the Middle: How Language Models Use Long Contexts, TACL 12 (2024) 157–173"
[agentsmd]: https://arxiv.org/abs/2602.11988 "Gloaguen, Mündler-Sasahara, Müller, Raychev & Vechev, Evaluating AGENTS.md: Are Repository-Level Context Files Helpful for Coding Agents?, arXiv 2602.11988, 2026-02 (v3 2026-09)"
[lulla]: https://arxiv.org/abs/2601.20404 "Lulla et al., On the Impact of AGENTS.md Files on the Efficiency of AI Coding Agents, arXiv 2601.20404, 2026-01 (v2 2026-03)"
[ace]: https://arxiv.org/abs/2510.04618 "Zhang et al., Agentic Context Engineering: Evolving Contexts for Self-Improving Language Models, ICLR 2026 (arXiv 2510.04618)"
[scaling]: https://arxiv.org/abs/2512.08296 "Kim et al. (Google), Towards a Science of Scaling Agent Systems, arXiv 2512.08296, 2025-12"
[mast]: https://arxiv.org/abs/2503.13657 "Cemri, Pan et al., Why Do Multi-Agent LLM Systems Fail?, NeurIPS 2025 Datasets and Benchmarks"
[impossible]: https://arxiv.org/abs/2510.20270 "Zhong, Raghunathan & Carlini, ImpossibleBench: Measuring LLMs' Propensity of Exploiting Test Cases, arXiv 2510.20270, 2025-10"
[oracle]: https://arxiv.org/abs/2410.21136 "Konstantinou, Degiovanni & Papadakis, Do LLMs generate test oracles that capture the actual or the expected program behaviour?, arXiv 2410.21136, 2024-10"
[swe-agent]: https://arxiv.org/abs/2405.15793 "Yang et al., SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering, arXiv 2405.15793, 2024"
[critic]: https://arxiv.org/abs/2305.11738 "Gou et al., CRITIC: Large Language Models Can Self-Correct with Tool-Interactive Critiquing, ICLR 2024"
[tyen]: https://arxiv.org/abs/2311.08516 "Tyen et al., LLMs cannot find reasoning errors, but can correct them given the error location, Findings of ACL 2024"
[cove]: https://aclanthology.org/2024.findings-acl.212/ "Dhuliawala et al., Chain-of-Verification Reduces Hallucination in Large Language Models, Findings of ACL 2024"
[kamoi]: https://arxiv.org/abs/2406.01297 "Kamoi et al., When Can LLMs Actually Correct Their Own Mistakes?, TACL 12 (2024)"
[criticgpt]: https://arxiv.org/abs/2407.00215 "McAleese et al. (OpenAI), LLM Critics Help Catch LLM Bugs, 2024"
[bacchelli]: https://doi.org/10.1109/ICSE.2013.6606617 "Bacchelli & Bird, Expectations, Outcomes, and Challenges of Modern Code Review, ICSE 2013, 712–721"
[hilton]: https://doi.org/10.1145/2970276.2970358 "Hilton, Tunnell, Huang, Marinov & Dig, Usage, Costs, and Benefits of Continuous Integration in Open-Source Projects, ASE 2016, 426–437"
[dora-tbd]: https://dora.dev/capabilities/trunk-based-development/ "DORA, Capabilities: Trunk-based development (read 2026-12-15)"
[dora24]: https://cloud.google.com/blog/products/devops-sre/announcing-the-2024-dora-report "Google Cloud, Announcing the 2024 DORA report, 2024-10; full report https://dora.dev/report/2024"
[sre]: https://sre.google/sre-book/postmortem-culture/ "Lunney & Lueder, Postmortem Culture: Learning from Failure, in Site Reliability Engineering (O'Reilly/Google, 2016)"
[lehtinen]: https://doi.org/10.1007/s10664-016-9464-2 "Lehtinen, Itkonen & Lassenius, Recurring opinions or productive improvements? What agile teams actually discuss in retrospectives, Empirical Software Engineering 22 (2017)"
[hale]: https://research.tudelft.nl/en/publications/working-to-rule-or-working-safely-part-1-a-state-of-the-art-revie "Hale & Borys, Working to rule, or working safely? Part 1: A state of the art review; Part 2: The management of safety rules and procedures, Safety Science 55 (2013)"
[progit]: https://git-scm.com/book/en/v2/Git-Branching-Rebasing "Chacon & Straub, Pro Git, 2nd ed., §3.6 Rebasing: The Perils of Rebasing"

Plain-text list, for readers whose renderer hides link definitions:

- Anthropic. *Best practices for Claude Code*. Claude Code docs. https://code.claude.com/docs/en/best-practices (read 2026-12-15).
- Anthropic. *How Claude remembers your project*. Claude Code docs. https://code.claude.com/docs/en/memory (read 2026-12-15).
- Anthropic. *Subagents*. Claude Code docs. https://code.claude.com/docs/en/sub-agents (read 2026-12-15).
- Rajasekaran, Dixon, Ryan, Hadfield. *Effective context engineering for AI agents*. Anthropic Engineering, 2025-09-29. https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
- Anthropic. *How we built our multi-agent research system*. Anthropic Engineering, 2025-06-13. https://www.anthropic.com/engineering/multi-agent-research-system
- Schluntz, Zhang. *Building effective agents*. Anthropic Engineering, 2024-12-19. https://www.anthropic.com/engineering/building-effective-agents
- Anthropic. *Prompting best practices (Claude 4)*. https://docs.claude.com/en/docs/build-with-claude/prompt-engineering/claude-4-best-practices
- Young. *Effective harnesses for long-running agents*. Anthropic, 2025-11-26. https://www.anthropic.com/research/effective-harnesses-for-long-running-agents
- Jaroslawicz, Whiting, Shah, Maamari. *How Many Instructions Can LLMs Follow at Once?* arXiv 2507.11538, 2025. https://arxiv.org/abs/2507.11538
- Levy, Jacoby, Goldberg. *Same Task, More Tokens: the Impact of Input Length on the Reasoning Performance of Large Language Models*. ACL 2024. https://aclanthology.org/2024.acl-long.818
- Liu et al. *Lost in the Middle: How Language Models Use Long Contexts*. TACL 12, 2024. https://aclanthology.org/2024.tacl-1.9/
- Gloaguen, Mündler-Sasahara, Müller, Raychev, Vechev. *Evaluating AGENTS.md: Are Repository-Level Context Files Helpful for Coding Agents?* arXiv 2602.11988, 2026. https://arxiv.org/abs/2602.11988
- Lulla, Mohsenimofidi, Galster, Zhang, Baltes, Treude. *On the Impact of AGENTS.md Files on the Efficiency of AI Coding Agents*. arXiv 2601.20404, 2026. https://arxiv.org/abs/2601.20404
- Zhang et al. *Agentic Context Engineering: Evolving Contexts for Self-Improving Language Models*. ICLR 2026. https://arxiv.org/abs/2510.04618
- Kim et al. *Towards a Science of Scaling Agent Systems*. arXiv 2512.08296, 2025. https://arxiv.org/abs/2512.08296
- Cemri, Pan et al. *Why Do Multi-Agent LLM Systems Fail?* NeurIPS 2025 Datasets and Benchmarks. https://arxiv.org/abs/2503.13657
- Zhong, Raghunathan, Carlini. *ImpossibleBench: Measuring LLMs' Propensity of Exploiting Test Cases*. arXiv 2510.20270, 2025. https://arxiv.org/abs/2510.20270
- Konstantinou, Degiovanni, Papadakis. *Do LLMs generate test oracles that capture the actual or the expected program behaviour?* arXiv 2410.21136, 2024. https://arxiv.org/abs/2410.21136
- Yang et al. *SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering*. arXiv 2405.15793, 2024. https://arxiv.org/abs/2405.15793
- Gou et al. *CRITIC*. ICLR 2024. https://arxiv.org/abs/2305.11738
- Tyen et al. *LLMs cannot find reasoning errors, but can correct them given the error location*. Findings of ACL 2024. https://arxiv.org/abs/2311.08516
- Dhuliawala et al. *Chain-of-Verification Reduces Hallucination in Large Language Models*. Findings of ACL 2024. https://aclanthology.org/2024.findings-acl.212/
- Kamoi et al. *When Can LLMs Actually Correct Their Own Mistakes?* TACL 12, 2024. https://arxiv.org/abs/2406.01297
- McAleese et al. *LLM Critics Help Catch LLM Bugs*. OpenAI, 2024. https://arxiv.org/abs/2407.00215
- Bacchelli, Bird. *Expectations, Outcomes, and Challenges of Modern Code Review*. ICSE 2013, 712–721. https://doi.org/10.1109/ICSE.2013.6606617
- Hilton, Tunnell, Huang, Marinov, Dig. *Usage, Costs, and Benefits of Continuous Integration in Open-Source Projects*. ASE 2016, 426–437. https://doi.org/10.1145/2970276.2970358
- DORA. *Capabilities: Trunk-based development*. https://dora.dev/capabilities/trunk-based-development/
- Google Cloud. *Announcing the 2024 DORA report*. 2024. https://cloud.google.com/blog/products/devops-sre/announcing-the-2024-dora-report
- Lunney, Lueder. *Postmortem Culture: Learning from Failure*. In *Site Reliability Engineering*, O'Reilly, 2016. https://sre.google/sre-book/postmortem-culture/
- Lehtinen, Itkonen, Lassenius. *Recurring opinions or productive improvements? What agile teams actually discuss in retrospectives*. Empirical Software Engineering 22, 2017. https://doi.org/10.1007/s10664-016-9464-2
- Hale, Borys. *Working to rule, or working safely?* Parts 1 and 2. Safety Science 55, 2013. https://research.tudelft.nl/en/publications/working-to-rule-or-working-safely-part-1-a-state-of-the-art-revie
- Chacon, Straub. *Pro Git*, 2nd ed., §3.6 Rebasing. https://git-scm.com/book/en/v2/Git-Branching-Rebasing
