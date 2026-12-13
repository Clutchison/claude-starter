# The Spec log is an issue comment, not a file on the branch

A spec run's orchestrator keeps its state in the **Spec log**: one comment on the spec issue, found by a hidden marker and replaced in place after every step and squash. The article this came from (`docs/research/long-running-harnesses.md`) keeps the equivalent as `claude-progress.txt` in the repo, and a reader who knows it will expect a file. We chose the comment because the issue is already where our durable state lives (hand-backs, the coverage map, the squash order, deferrals), every session and the Spec reviewer read it, and updating it needs no commit. Decided in spec #54.

## Considered Options

- **A file on the spec branch** (the article's `claude-progress.txt`): versioned and next to the code, but every update is a commit on the spec branch, ticket branches would each merge or conflict on it, and it is squashed into `main` where it means nothing once the spec is done.
- **A new comment per update**: simplest to write, but a resuming session has to find the newest among hand-backs and user comments, and old states read as current.
- **The spec issue's body**: the Spec reviewer reviews against the body, so run state there would blur the spec with its progress.
