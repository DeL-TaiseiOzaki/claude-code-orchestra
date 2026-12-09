# Coding Principles

Defaults for code where the project has not set its own convention. The
surrounding code and the project's own rules (root `AGENTS.md`, linters,
formatter settings) take precedence: a change that matches its neighbours is
easier to review than one that follows a generic rule. Examples are Python, the
template's default stack; apply the idea, not the syntax, elsewhere.

## Simplicity First

Prefer the plain version a reader understands at once over a clever or
abstract one. Add an abstraction when a second real use needs it, not in
anticipation: an unused layer is code someone has to read and maintain.

## Single Responsibility

Keep a function to one job and a module to one concern, so a change has one
obvious place to go. As a rough guide, files of 200-400 lines stay easy to
navigate; one far past 800 is usually doing several things.

## Early Return

Handle the exceptional cases first and return, so the main path is not buried
in nesting:

```python
def process(value: int | None) -> Result | None:
    if value is None or value <= 0:
        return None
    return do_something(value)
```

## Type Annotations

In a typed codebase, annotate function signatures: they document the
contract and let the type checker catch misuse at the boundary.

## Prefer New Values to Mutation

When data is shared, build a new value rather than mutating it in place
(`{**data, "new_key": value}`), so a caller holding the old one is not
surprised. Mutating a local you own is fine.

## Naming

Follow the language's convention (in Python: `snake_case` functions and
variables, `PascalCase` classes, `UPPER_SNAKE_CASE` constants) and name things
for what they mean (`user_count`, not `x`).

## Named Constants

Give a number with meaning a name (`MAX_RETRIES = 3`), so the reader learns why
it is 3 and every use changes together.
