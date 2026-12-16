# A JSON feature list with passes-only edits

The Starter does not keep a separate machine-readable list of features whose only editable field is "passes", as in Anthropic's long-running harness article (`docs/research/long-running-harnesses.md`).

## Why this is out of scope

The list exists to stop an agent declaring work done early and to stop it deleting or rewriting the tests it must pass. The full process already covers both in the tracker: **Writing tickets** in `docs/agents/writing-tickets.md`, **Building a ticket** in `docs/agents/building-a-ticket.md` and **Squashing into the spec branch** in `docs/agents/orchestrating.md`.

A second list beside the issues would be a second source of truth that drifts from the first, and it would need its own tooling to enforce the passes-only rule that JSON only makes less likely.

## Prior requests

- #54 (spec: long-running harness lessons): considered and declined during grilling.
