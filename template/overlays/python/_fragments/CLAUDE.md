## Python

- Dependencies and tools through uv: `uv add <pkg>` (`uv add --dev` for tooling), run with `uv run <tool>`; commit `uv.lock` with the change.
- Green for Python is ruff lint, `ruff format --check` and pytest (`scripts/check.d/5*`); config in `pyproject.toml`.
