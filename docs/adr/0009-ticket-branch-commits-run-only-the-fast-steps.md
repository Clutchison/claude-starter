# A commit on a spec's ticket branch runs only the fast steps; the squash and CI are the gate

`scripts/check` is the one definition of green, and the pre-commit hook ran all of it on every commit. In this repo that is about 11½ minutes. On spec #172, each fix round's commit paid for a full check, and `squash-ticket` then ran the full check again on the squashed result before anything reached the spec branch: about 1½ hours of #172's fix rounds went to full checks the squash repeated (spec #199).

So a commit on a spec's ticket branch takes a **Ticket-branch run**: the hook passes `--ticket-branch` when the branch has a `branch.<branch>.starterSpec` git config key, which the orchestrator sets when it creates the ticket's or review's worktree. Only the steps that declare they are fast run (every managed step but the CI-only ones, overlays included), and those that read docs, so it never checks less than the docs-only run; the test steps run only the modules picked from the paths that differ from the spec branch. The squash's full check on the squashed result, and CI, stay the gate: nothing reaches the spec branch without them, and a squash whose full check fails goes back to the implementer as a **Blocking finding**. Every other commit (`main`, a spec branch, a branch without the key, CI) runs the full check as before. Decided in spec #199 (ticket #203).

Picking reads no imports. Tests reach the code they test through paths and subprocesses as often as through imports, so when every changed path is a test module (in any test folder) or a doc, each test folder runs just its own changed test modules, or none; any other changed path runs every test folder in full. The time saved comes mostly from leaving out the end-to-end build step.

## Considered Options

- **Keep the full check on every commit**: one rule, but each fix round waits about 11½ minutes for a check the squash runs again minutes later.
- **Pick test modules by a static scan of their imports**: narrower, but it misses tests that run a script or a step as a subprocess, which are most of this repo's, so a change could skip the only test that covers it.
- **Skip the local check on ticket branches entirely**: fastest, but style, lint and doc-pointer slips would surface only at the squash, a full check later, which is what spec #199 set out to stop.
