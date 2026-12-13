# ADRs

The base format, the bar for writing one, and how to replace one are in the `domain-modeling` skill's `ADR-FORMAT.md`. This file adds only what differs here.

## Shape

```md
# {The decision, stated as a sentence}

{Context and decision: what forced a choice, what was chosen, why. Cite the issue that decided it.}

## Considered Options

- **{Option}**: what it offered, and why it lost.
```

- About a page, one decision per ADR. Considered Options when an alternative is worth remembering; Consequences only for an effect a reader wouldn't guess.
- Use `GLOSSARY.md` terms; link a definition rather than restating it.
- Name code (a type, an endpoint) only when the name is the decision. Otherwise state the principle and let the code comment that cites the ADR carry the names, because names drift and the ADR goes stale with them.
- Rollout notes and ticket housekeeping go on the ticket.

## When the ADRs change

In the same branch as the change that calls for it:

- **Your work contradicts an ADR**: stop and ask the user (**ADR conflicts** in `domain.md`). If they agree, write the replacing ADR.
- **Your change makes a detail in an ADR untrue** (a name it quotes, a path): fix it in place; git holds the history.

## Numbering

Parallel branches write ADRs at once, so take the next number above the highest on `origin/main` and in every open PR:

```sh
git fetch -q && git ls-tree --name-only origin/main docs/adr/
gh pr list --state open --json number,files --jq '.[] | {number, adr: [.files[].path | select(startswith("docs/adr/"))]} | select(.adr | length > 0)'
```

If another PR merges the same number first, renumber yours and fix every link to it before merging.
