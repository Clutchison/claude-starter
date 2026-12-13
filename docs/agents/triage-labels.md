# Triage labels

The skills speak of five triage roles; this tracker uses the role names as its label strings, unchanged. With the GitHub tracker they are issue labels; with the local tracker they are the value of an issue file's `Status:` line.

| Label             | Meaning                                         |
| ----------------- | ----------------------------------------------- |
| `needs-triage`    | The maintainer has to evaluate it               |
| `needs-info`      | Waiting on the reporter for more information    |
| `ready-for-agent` | Fully specified; an agent can build it unattended |
| `ready-for-human` | Needs a human to do it                          |
| `wontfix`         | Will not be actioned                            |

One more label, outside the triage roles:

| Label  | Meaning                                                                                                      |
| ------ | ------------------------------------------------------------------------------------------------------------ |
| `spec` | A parent issue written by `/to-spec`; its sub-issues are its tickets. Specs sit side by side, never nested. |

With the GitHub tracker, every label in a table above must exist on GitHub: `scripts/apply-ruleset --yes` creates them all (read from this file), and `scripts/squash-ticket` refuses while one is missing. A label added to a table is created on the next `apply-ruleset` run.

Not a label of this repo: **`lesson`**, a rule learned in a real project that would help every project. Filed on the claude-starter repo, not this one, by `/retro` or by a ticket of a `/retro-for-spec` spec; claude-starter turns each into a change to the template.
