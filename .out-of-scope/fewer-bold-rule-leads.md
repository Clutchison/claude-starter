# Fewer bold rule leads in agent docs

The Starter keeps bold leads on rules in the docs agents read, though `docs/research/process-patterns-evidence.md` suggested dropping them to lower emphasis.

## Why this is out of scope

The evidence is about emphasis words such as "IMPORTANT" and "YOU MUST", which Claude Code's best practices say to tune down; it says nothing measured about bold leads. Bold leads are also anchors: a **Doc pointer** can name a bold lead in another doc, and the doc-pointer check resolves them, so stripping bold would break pointers across every doc for little gain.

## Prior requests

- Process-patterns research, recommendation 10: considered and declined while grilling the spec on what agents read (2026-12-15).
