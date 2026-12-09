# Development Environment

The template's default toolchain for Python projects: uv, ruff, ty, pytest,
and marimo. It applies when the project is a Python project that uses it; a
project on another stack, or one whose root `AGENTS.md` names different
commands, follows those instead and can replace this file.

## Package Management: uv

Run Python tooling through uv rather than calling `pip` directly, so every
command uses the project's locked environment and dependency changes land in
`pyproject.toml` and `uv.lock`.

```bash
# Add packages
uv add <package>
uv add --dev <package>    # Dev dependency

# Sync dependencies
uv sync

# Run scripts
uv run <command>
uv run python script.py
uv run pytest
```

### pyproject.toml

Manage dependencies in `pyproject.toml`:

```toml
[project]
dependencies = [
    "httpx>=0.27",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "ruff>=0.8",
]
```

## Linting & Formatting: ruff

```bash
# Check
uv run ruff check .

# Auto-fix
uv run ruff check --fix .

# Format
uv run ruff format .
```

### ruff Configuration (pyproject.toml)

```toml
[tool.ruff]
target-version = "py311"
line-length = 88

[tool.ruff.lint]
select = [
    "E",      # pycodestyle errors
    "W",      # pycodestyle warnings
    "F",      # pyflakes
    "I",      # isort
    "B",      # flake8-bugbear
    "UP",     # pyupgrade
]
ignore = ["E501"]  # line too long (formatter handles)

[tool.ruff.format]
quote-style = "double"
```

## Type Checking: ty

> Note: `ty` is currently in beta (0.0.x); the API and behavior are unstable. See https://docs.astral.sh/ty/ for status.
>
> Install: `uv tool install ty` (global) or `uv add --dev ty` (project dev dep).

```bash
# Run type check
uv run ty check src/
```

### ty Features

- Fast Rust-based type checker (by Astral)
- Same ecosystem as ruff / uv
- mypy-compatible type annotations

## Notebooks: marimo

Interactive Python notebook environment.

```bash
# Create/edit notebook
uv run marimo edit notebook.py

# Run notebook (CLI)
uv run marimo run notebook.py

# Deploy as app
uv run marimo run notebook.py --host 0.0.0.0 --port 8080
```

### marimo Features

- **Pure Python files** (.py): Git-friendly
- **Reactive**: Auto-tracks cell dependencies
- **Reproducible**: No execution order dependency

### marimo Best Practices

```python
# Bad: Mutating global state
data = []
def add_item(item):
    data.append(item)  # Side effect

# Good: Pure function
def add_item(data: list, item) -> list:
    return [*data, item]
```

## Task Runner

Manage multiple tool executions in `pyproject.toml` scripts or poe:

```toml
[tool.poe.tasks]
lint = "ruff check . && ruff format --check ."
format = "ruff check --fix . && ruff format ."
typecheck = "ty check src/"
test = "pytest -v"
all = ["lint", "typecheck", "test"]
```

## Common Commands

```bash
# Initialize
uv init
uv venv
source .venv/bin/activate

# Install dev dependencies
uv sync --all-extras

# Quality check (all)
uv run ruff check . && uv run ruff format --check . && uv run ty check src/ && uv run pytest

# Or via poe
poe all
```

## Pre-commit Checklist

- [ ] `uv run ruff check .` passes
- [ ] `uv run ruff format --check .` passes
- [ ] `uv run ty check src/` passes
- [ ] `uv run pytest` passes
