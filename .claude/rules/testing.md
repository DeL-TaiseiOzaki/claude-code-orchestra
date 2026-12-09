# Testing Rules

Defaults for tests where the project has not set its own convention. Follow the
existing suite's layout, naming, fixtures, and tools first: a test that looks
like its neighbours is one the next reader can maintain. Examples use pytest,
the template's default stack.

## What to Cover

A test exists to show that a behavior works and to catch it breaking later.
For a change, cover the behavior it adds or alters:

- the normal path;
- boundaries (empty, minimum, maximum) and the edge cases the code handles
  specially (`None`, special characters);
- error paths: invalid input and failing dependencies.

If the project sets a coverage threshold, that threshold is the gate. Without
one, judge coverage by whether the behavior above is exercised, not by a
percentage.

Writing the test first (TDD, the `/tdd` skill) helps when the expected behavior
is clear and the design is not, because the test fixes the interface before
the code exists.

## Keep Tests Independent and Fast

- No test depends on another test's side effects or on run order, so a failure
  points at one cause and the suite can run in any order or in parallel.
- Replace external services (network, paid APIs, clocks) with fakes or mocks,
  so tests are deterministic and cost nothing to run.
- Keep unit tests fast; a slow test belongs in a separately runnable group,
  because a suite people avoid running stops catching regressions.

## Structure

Arrange the inputs, act once, then assert, so each test reads as one claim:

```python
def test_create_user_with_valid_data_returns_user():
    user_data = {"name": "Alice", "email": "alice@example.com"}

    user = create_user(user_data)

    assert user.name == "Alice"
```

Name a test after the behavior and condition it checks
(`test_{target}_{condition}_{expected_result}`), so a failure explains itself.
Shared setup goes in fixtures (`tests/conftest.py` in pytest).

## Commands (pytest via uv)

```bash
uv run pytest -v                                   # all tests
uv run pytest tests/test_user.py::test_create_user  # one test
uv run pytest -x                                   # stop on first failure
uv run pytest --cov=src --cov-report=term-missing  # with coverage
```

Never delete, skip, or loosen a test to make a suite pass; fix the code or
report the failure.
