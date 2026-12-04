# Triage labels

The skills speak of five triage roles; this tracker uses the role names as its label strings, unchanged. With the GitHub tracker they are issue labels; with the local tracker they are the value of an issue file's `Status:` line.

| Label             | Meaning                                         |
| ----------------- | ----------------------------------------------- |
| `needs-triage`    | The maintainer has to evaluate it               |
| `needs-info`      | Waiting on the reporter for more information    |
| `ready-for-agent` | Fully specified; an agent can build it unattended |
| `ready-for-human` | Needs a human to do it                          |
| `wontfix`         | Will not be actioned                            |

Two more labels, outside the triage roles:

- **`spec`**: a parent issue written by `/to-spec`. Its sub-issues are its tickets. Specs sit side by side, never one inside another.
- **`lesson`**: a rule learned in a real project that would help every project. Filed on the claude-starter repo, not this one, by `/retro` or by a ticket of a `/retro-for-spec` spec; claude-starter turns each into a change to the template.
