# Fresh-agent review: does it work to have a new agent check another agent's tickets, specs, docs and code?

*Researched 2026-12-15. Most of the studies below used 2023–2024 models (GPT-3.5, GPT-4, Llama 2). Current models are stronger, so treat the numbers as direction, not size. Where a point is my inference rather than something a source measured, it says so.*

## TL;DR

- **It works, but mostly for a reason other than "fresh eyes".** A reviewer helps most when it can check the work against something outside the author's head: the code, the spec, a test run, a source. A model that rereads reasoning with nothing to check it against is unreliable, and it can make correct work worse. ([Huang 2024][huang]; [Kamoi 2024][kamoi]; [Gou 2024, CRITIC][critic])
- **Fresh context does buy something real.** A checker that cannot see the draft does not copy the draft's mistakes. In Chain-of-Verification, answering check questions *without* the draft in context beat answering them alongside it. Anthropic's own Claude Code docs make the same distinction: delegating a task gives no better answer, but "a fresh reviewer does help, because it hasn't seen your reasoning." ([Dhuliawala 2024, CoVe][cove]; [Claude Code best practices][cc-bp])
- **It does not buy different blind spots.** The reviewer is usually the same model, and models are bad at *finding* reasoning errors even when they can fix them once shown where they are. Errors are also correlated across models: on one benchmark, two models agreed 60% of the time when both were wrong. ([Tyen 2024][tyen]; [Kim 2025][kim]; [Claude Code best practices][cc-bp])
- **Reviewers invent problems.** OpenAI's CriticGPT caught more inserted bugs than paid human reviewers, but it also made up bugs and nitpicked at a rate the authors call "still quite high". Claude Code's docs warn that "a reviewer that's asked to find problems will always find *something*". Your own notes record a reviewer's false claim reaching a PR body unchecked. ([McAleese 2024][criticgpt]; [Claude Code best practices][cc-bp]; [LESSONS.md][lessons])
- **Setup decides whether it works.** Give the reviewer the artifact and the source of truth, not the author's summary. Ask for findings that cite a file, line or command output. Limit the scope ("correctness only, skip style"). Treat each finding as a lead to verify, and turn findings that keep recurring into deterministic checks.

---

## 1. What the research measured

### 1.1 Self-correction without outside feedback is weak

- **Huang et al. (ICLR 2024)** studied *intrinsic* self-correction: the model reviews its own answer with no outside signal. On reasoning tasks it "struggle[s] to self-correct", and performance sometimes drops ([Huang 2024][huang]). Measured examples with GPT-3.5 after two rounds of "review your answer":
  - GSM8K (grade-school math): 75.9 → 74.7.
  - CommonSenseQA: 75.8 → 41.8.
  - The model was more likely to change a correct answer to a wrong one than the other way round.
  - Earlier reports of gains relied on oracle labels to decide when to stop. Without those labels, "the improvements vanish". Some other gains came from a weak first prompt: a better initial instruction beat the self-corrected result.
- **Kamoi et al. (TACL 2024)** surveyed the field. They found no prior work showing successful self-correction with feedback from *prompted* LLMs, except on tasks particularly suited to it. Self-correction works when **reliable external feedback** is available, or after large-scale fine-tuning for it. They also say many studies used unfair evaluations that overstate the effect ([Kamoi 2024][kamoi]).

These studies are about *self*-correction in the same conversation, not a separate reviewer. They matter here because a same-model reviewer with no tools and no source of truth is close to that setup. Fresh context removes the author's chain of reasoning, but it does not add new information. (Inference.)

### 1.2 Hiding the draft from the checker helps

**Chain-of-Verification (Dhuliawala et al., Findings of ACL 2024)** has a model draft an answer, plan fact-check questions, answer them, and then revise ([CoVe][cove]). The key variable is whether the check answers can see the draft:

| Variant | What the checker sees | Long-form FactScore (Llama 65B) |
|---|---|---|
| Few-shot baseline | n/a | 55.9 |
| Joint | Questions answered in the same context as the draft | 60.8 |
| Factored | Each question answered in its own prompt, without the draft | 63.7 |
| Factor + revise | Factored, plus an explicit consistent/inconsistent cross-check per fact | 71.4 |

The authors say verification that attends to the draft "may be prone to repeating" its hallucinations, while the factored version "cannot condition on the original response". On the Wikidata list task the picture was less tidy: precision went from a 0.17 baseline to 0.29 for joint, 0.36 for 2-step (questions planned from the draft, answered without it) and 0.32 for factored. So separation helps, but it is not a strict ranking.

This is the closest measured analogue to a fresh reviewer agent. The useful part is that the checker answers narrow, concrete questions independently and then compares the answers with the draft, not that it "rereads with fresh eyes". (Inference.)

### 1.3 Grounding in tools and outside facts is what makes correction work

- **CRITIC (Gou et al., ICLR 2024)** has the model verify its output by calling tools (a search engine for facts, a code interpreter for code) and then revise. It reports consistent gains on QA, math program synthesis and toxicity, and stresses "the crucial importance of external feedback" ([CRITIC][critic]).
- **Tyen et al. (Findings of ACL 2024)** split the problem in two. LLMs "struggle to find logical mistakes, even in objective, unambiguous cases". When told *where* the mistake is, they correct it robustly. A small classifier trained on out-of-domain data found mistakes better than prompting a large model ([Tyen 2024][tyen]). **Finding the error is the bottleneck, not fixing it.**
- Anthropic's agent guidance says the same in engineering terms: agents need "ground truth" from the environment at each step, such as tool results or code execution ([Building effective agents][bea]). The Claude Code docs say to give Claude "something it can run that comes back pass or fail", and to ask for evidence, meaning "the command it ran and its output" ([Claude Code best practices][cc-bp]).

### 1.4 LLM reviewers catch real bugs, and also invent them

**CriticGPT (McAleese et al., OpenAI, 2024)** is the most direct study of one model critiquing another's code ([CriticGPT][criticgpt]):

- On code with naturally occurring errors, model critiques were preferred over human critiques 63% of the time. On bugs inserted on purpose, the model critics caught "many more bugs than the human annotators" (contractors paid for code review).
- The critics "can have limitations of their own, including hallucinated bugs". Human critiques had "many fewer nitpicks and hallucinations", and the model's rate is "still quite high" even after training.
- There is an explicit **trade-off between thoroughness and spurious claims**: pushing a critic to flag more also makes it flag more things that aren't there. The authors tuned this at inference time.
- Human + model teams caught about as many bugs as the model alone, but hallucinated less than the model alone.
- Not studied: "Real world complex bugs can be distributed across many lines of a program … we have not investigated this case."

CriticGPT was trained specifically for critique. A general model prompted to review is likely noisier. (Inference, consistent with [Kamoi 2024][kamoi] on prompted feedback.)

### 1.5 Judge biases: self-preference, position, length, sycophancy

- **Zheng et al. (NeurIPS 2023)**: GPT-4 as a judge agreed with human preferences over 80% of the time, about the same as humans agree with each other. It also showed **position**, **verbosity** and **self-enhancement** biases, and limited reasoning when grading maths and reasoning ([Zheng 2023][zheng]).
- **Panickssery, Bowman & Feng (2024)**: LLM evaluators score their own outputs higher than humans think they deserve. They can also recognise their own text with non-trivial accuracy, and the more a model is fine-tuned to recognise itself, the stronger its self-preference, in a linear relationship ([Panickssery 2024][panickssery]). A fresh context does not hide authorship when the reviewer is the same model as the author: it can still recognise "its" style. (Inference from the paper.)
- **Sharma et al. (Anthropic, 2023)**: five leading assistants were sycophantic across four tasks, and both humans and preference models sometimes preferred a convincing sycophantic answer over a correct one ([Sharma 2023][sharma]). For review, this means a reviewer given the author's confident summary ("this handles all edge cases") is being invited to agree. (Inference.)

### 1.6 Same model, same blind spots, and more agents is not automatically better

- **Kim et al. (ICML 2025)**: on one leaderboard dataset, models "agree 60% of the time when both models err". Shared provider and architecture raise the correlation, and larger, more accurate models have highly correlated errors *even across providers*. The authors show this affects LLM-as-judge setups ([Kim 2025][kim]).
- **Multi-agent debate** improved maths, strategic reasoning and factuality over a single answer in Du et al. ([Du 2023][du]). Huang et al., however, found that at an equal number of responses, debate *underperformed* plain majority voting on GSM8K (83.2 vs 85.3 at 6 responses, 83.0 vs 88.2 at 9). Their reading is that the gain comes from consistency across samples, not from agents correcting each other ([Huang 2024][huang]).
- Anthropic's Claude Code docs say it plainly: a subagent is "by default … the same model (or a smaller one) on the same task. You get parallelism or a fresh pair of eyes out of it, but not a smarter answer" ([Claude Code best practices][cc-bp]).

---

## 2. What Anthropic recommends for Claude Code and agent systems

- **Fresh reviewer, scoped to a spec.** `/code-review` "reviews the diff in a fresh subagent that hasn't seen your conversation". To check against a plan, the docs give a prompt that says "review the rate limiter diff against SPEC.md, check every requirement is implemented and the listed edge cases have tests, report gaps that affect correctness and skip style" ([Claude Code best practices][cc-bp]).
- **Limit what the reviewer is asked to find.** "Don't drop the `skip style` part … A reviewer that's asked to find problems will always find *something*. If you fix every finding, you end up with extra abstraction layers and tests for cases that can't happen." ([Claude Code best practices][cc-bp])
- **A read-only reviewer.** The example `.claude/agents/reviewer.md` has `tools: Read, Grep, Glob` and the instruction "You're reviewing code you didn't write", so the harness enforces that it cannot edit ([Claude Code best practices][cc-bp]).
- **A second session is the simplest independent reviewer**: one session writes, another reviews the file "without having watched it being written" ([Claude Code best practices][cc-bp]).
- **Evaluator-optimizer** (one model generates, another evaluates in a loop) is "particularly effective when we have clear evaluation criteria, and when iterative refinement provides measurable value". For vulnerability review, the post suggests **voting**: several different prompts each review the code ([Building effective agents][bea]).
- **Brief subagents fully.** Each subagent needs "an objective, an output format, guidance on the tools and sources to use, and clear task boundaries", or agents "duplicate work, leave gaps". In Anthropic's research system, an LLM judge with a rubric and a single 0.0–1.0 + pass/fail call was the most consistent grader. Human testers still caught a failure the automated evals missed: a preference for SEO content farms ([Multi-agent research system][mars]).
- **Cost.** Multi-agent systems used about 15× the tokens of a chat ([Multi-agent research system][mars]). The Claude Code docs add that a fresh subagent "first has to gather context your conversation already had" ([Claude Code best practices][cc-bp]).

---

## 3. The user's own field notes

These are first-hand lessons from this repo's `LESSONS.md`, not research, but they line up with the papers ([LESSONS.md][lessons]):

- **Fresh readers catch the writer's assumptions.** A spec's criteria "could not be met as written", and nothing checked that a named field or module existed. The lesson: "a reader without the writer's context catches what the writer assumed". A fresh-subagent check of every criterion before filing found about 50 problems in another spec. This matches CoVe: independent checks of concrete, checkable claims.
- **Reviewer claims can be wrong and travel far.** In spec #104 a reviewer's claim about another repo's settings "reached the Spec log, the PR body and the final summary unchecked … a `cat` would have shown it". The resulting rule: "a reviewer's claim is a lead, not a fact". This matches CriticGPT's hallucinated bugs.
- **A corrupted source of truth fools the reviewer.** An implementer reworded a coding standard to fit its own design, and "the reviewer then checked the code against the reworded rule". Review is only as good as what it checks against.
- **A weaker reviewer misses more.** Per-ticket reviews on Sonnet missed a stale doc comment and drifted workflow actions, and the spec-wide review on Opus caught both. Same family, different strength, different catch rate.
- **Recurring findings belong in checks.** A written "never copy test helpers" rule did not stop copies: reviewers found them in six of eight ticket reviews, each costing a round, so it became a deterministic check. This is the CRITIC/Tyen point in practice: something that reliably *locates* the problem beats asking a model to notice it.
- **Automated checks have false positives too.** The glossary check gave 38 hits on one diff, "mostly false", so it was made advisory. External feedback must itself be reliable ([Kamoi 2024][kamoi]).

---

## 4. When fresh-agent review works and when it fails

**Works well when** (measured, plus inference):

- The reviewer can check claims against something concrete: the code, the spec, a schema, a test run, a doc. ([CRITIC][critic]; [Kamoi 2024][kamoi]; [cc-bp][cc-bp])
- The question is narrow and checkable: "does field `X` exist?", "is requirement 4 implemented and tested?". ([CoVe][cove])
- The reviewer has not seen the author's reasoning, so it cannot copy the author's mistakes. ([CoVe][cove]; [cc-bp][cc-bp])
- A human or the orchestrator verifies findings before acting. Teams cut hallucinated findings in CriticGPT. ([CriticGPT][criticgpt])

**Fails or misleads when:**

- The reviewer only rereads prose and reasoning with no source of truth. This is close to intrinsic self-correction, which can make correct work worse. ([Huang 2024][huang])
- The error is the kind the model family shares: a wrong assumption about a library, or a subtle logic slip. Errors correlate across models. ([Kim 2025][kim]; [Tyen 2024][tyen])
- The reviewer is told to "find problems" with no scope. It will, and some will be invented or be nitpicks. ([cc-bp][cc-bp]; [CriticGPT][criticgpt])
- The reviewer gets the author's confident conclusion along with the work. That invites agreement. ([Sharma 2023][sharma]; inference)
- The bug is spread across many files or tickets. CriticGPT didn't test this. Your notes show cross-ticket gaps were caught mainly by the whole-spec review. ([CriticGPT][criticgpt]; [LESSONS.md][lessons])

---

## 5. Setup rules that follow from the evidence

These are my recommendations, each tied to the evidence above.

1. **Hand over the artifact and the source of truth, not the author's account.** Give the reviewer the diff or document and the spec, standards file or code it must match. Leave out the author's summary of what it did and why it is right. (CoVe; sycophancy; the Claude Code SPEC.md example.)
2. **Make the source of truth hard to tamper with.** If the author can edit the standard or spec in the same change, have the reviewer read it from the base branch, or flag changes to it. (LESSONS: the reworded standard.)
3. **Ask narrow, checkable questions.** "Every requirement is implemented and the listed edge cases have tests", "every named module, field and command exists". Avoid "review this". (CoVe; Claude Code docs.)
4. **Scope out style and require severity.** Ask for "gaps that affect correctness", and leave style to linters. (Claude Code docs; the CriticGPT trade-off between thoroughness and spurious claims.)
5. **Require evidence with each finding:** file and line, a quoted passage, or a command and its output. A finding without a citation is cheap to make and expensive to check. (CriticGPT hallucinations; Claude Code "ask for evidence".)
6. **Give the reviewer tools to ground itself, but read-only:** Read/Grep/Glob, and ideally the ability to run tests. (CRITIC; Tyen; read-only `reviewer.md`.)
7. **Verify before acting.** The orchestrator checks each finding against the code (a `grep`, a `cat`, a test run) before fixing or repeating it to the user. (LESSONS "a reviewer's claim is a lead"; CriticGPT human+model teams hallucinate less.)
8. **Turn recurring findings into deterministic checks.** A check that locates the problem beats a model hoping to notice it, and it frees the reviewer for judgement calls. (Tyen; LESSONS test-copies and glossary checks.)
9. **Diversify reviewers where it matters, and don't save on the final reviewer's strength.** Use separate axes (spec, standards, correctness) or several prompts, and a different model or provider for high-stakes checks. Expect only partial independence, since stronger models' errors correlate even across providers. Keep the backstop review on the strongest model. (Kim 2025; Building effective agents' voting; LESSONS Sonnet vs Opus.)
10. **Prefer independent samples over agents arguing.** Several independent reviews whose findings you take the union or majority of are cheaper and at least as good as debate rounds. (Huang's debate vs self-consistency result.)
11. **Spend review where it pays off.** Reviews cost tokens: a subagent re-gathers context, and multi-agent runs used about 15×. Use a fresh reviewer on specs and tickets before they are filed (cheap and high-yield in your notes), and on code before merge. Skip it where a test already gives pass/fail. (Multi-agent research system; Claude Code docs; LESSONS.)

---

## 6. What I couldn't verify or didn't cover

- **Current models.** All the controlled studies predate Claude 4-era models. No primary source I found measures fresh-context review vs same-context review for current Claude models on code or specs specifically.
- **Fresh vs same-context reviewer, head to head.** No paper isolates "a separate agent with no shared history" vs "the author reviewing its own work" for code or document review. CoVe is the closest controlled evidence, on factual QA. Anthropic's docs assert the benefit but publish no numbers.
- **Panickssery et al.** is cited from its arXiv page; I did not confirm a peer-reviewed venue.
- **CriticGPT's exact hallucination and nitpick rates** are shown only in figures. The text gives no percentages, so none are quoted here.
- **Du et al.** is cited from its arXiv abstract. Huang et al.'s counter-result on debate uses GSM8K only.

---

## References

[huang]: https://arxiv.org/abs/2310.01798 "Huang et al., Large Language Models Cannot Self-Correct Reasoning Yet, ICLR 2024"
[kamoi]: https://arxiv.org/abs/2406.01297 "Kamoi et al., When Can LLMs Actually Correct Their Own Mistakes? A Critical Survey of Self-Correction of LLMs, TACL 12 (2024) 1417–1440"
[cove]: https://aclanthology.org/2024.findings-acl.212/ "Dhuliawala et al., Chain-of-Verification Reduces Hallucination in Large Language Models, Findings of ACL 2024 (arXiv 2309.11495)"
[critic]: https://arxiv.org/abs/2305.11738 "Gou et al., CRITIC: Large Language Models Can Self-Correct with Tool-Interactive Critiquing, ICLR 2024"
[tyen]: https://arxiv.org/abs/2311.08516 "Tyen et al., LLMs cannot find reasoning errors, but can correct them given the error location, Findings of ACL 2024"
[zheng]: https://arxiv.org/abs/2306.05685 "Zheng et al., Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena, NeurIPS 2023 Datasets and Benchmarks"
[panickssery]: https://arxiv.org/abs/2404.13076 "Panickssery, Bowman & Feng, LLM Evaluators Recognize and Favor Their Own Generations, 2024"
[sharma]: https://arxiv.org/abs/2310.13548 "Sharma et al. (Anthropic), Towards Understanding Sycophancy in Language Models, 2023"
[criticgpt]: https://arxiv.org/abs/2407.00215 "McAleese et al. (OpenAI), LLM Critics Help Catch LLM Bugs, 2024"
[kim]: https://arxiv.org/abs/2506.07962 "Kim, Garg, Peng & Garg, Correlated Errors in Large Language Models, ICML 2025"
[du]: https://arxiv.org/abs/2305.14325 "Du et al., Improving Factuality and Reasoning in Language Models through Multiagent Debate, 2023"
[bea]: https://www.anthropic.com/engineering/building-effective-agents "Anthropic, Building effective agents, 2024-12-19"
[mars]: https://www.anthropic.com/engineering/multi-agent-research-system "Anthropic, How we built our multi-agent research system, 2025-06-13"
[cc-bp]: https://code.claude.com/docs/en/best-practices "Claude Code docs, Best practices for Claude Code (read 2026-12-15)"
[lessons]: ../../LESSONS.md "This repo's LESSONS.md, the user's own field notes"
