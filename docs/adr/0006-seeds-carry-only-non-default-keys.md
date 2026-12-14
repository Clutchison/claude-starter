# A seeded settings file sets only the keys that differ from its step's defaults

A check step's settings live in the project's own `.claude/checks/<step>.json`, which the layer's `_seed/` writes once at `starter new` and `starter update` never touches again (ADR 0002: the file is owned). Every key the file sets overrides the step's built-in default. The seeds used to repeat every default, so a default changed upstream reached no project: each kept the old value its seed had frozen. So a seed sets only keys whose value differs from the default, and a seed with none is `{}`, kept so a project still finds where its settings go. The step's docstring lists every key, its meaning and its default. Decided in spec #116 (claude-starter#118).

## Considered Options

- **Seed every key with its default, for discoverability**: a project sees every setting in its file, but each seeded value then pins the default forever in that project, and the docstring already makes the keys discoverable.
