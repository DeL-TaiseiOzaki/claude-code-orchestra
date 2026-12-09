---
name: tdd
description: Implement a feature test-first through Red-Green-Refactor cycles, with every Red and Green confirmed by run_tests.py and the finished work checked by verify.sh and an optional coverage threshold. Produces the tests, the implementation, and a report of the cycles and gates. Use when the user asks for TDD or test-first implementation.
disable-model-invocation: true
---

# Test-Driven Development

Implement $ARGUMENTS test-first.

Which test cases matter, and when to refactor, is judgment. Whether a run came
out the way you expected is not: every test run in this skill goes through
`.claude/skills/_shared/run_tests.py`, which turns "confirm failure" /
"confirm success" into an exit code.

## The Red/Green Invariant

A case's production code is written only after its Red run exits `0`
(`observed: failed`). A test that already passes asserts nothing new and cannot
drive any code, and a test that is red because it does not import is red for
the wrong reason — production code written against either is untested.

```bash
python3 .claude/skills/_shared/run_tests.py \
  --target tests/test_{module}.py --expect fail --label red-1
```

`--expect fail|pass` (required) and `--target PATH` (repeatable, at least one)
are the whole interface; `--label` names the log file under `.claude/logs/`
(default `run-tests`). Give each run its own label (`red-{n}`, `green-{n}`,
`refactor-{n}`) so a later cycle does not overwrite an earlier log.

Read `observed` in the JSON — a non-zero exit is **not** all the same red:

| `observed` | pytest exit | What it actually means |
|-----------|-------------|------------------------|
| `failed` | 1 | The test ran and failed. This is the only valid Red. |
| `passed` | 0 | Nothing new is being asserted — the test cannot drive any code. |
| `collection_error` | 2 | The file did not import (syntax error, bad fixture, missing import): red for the wrong reason. Fix the test, not the production code. |
| `no_tests_collected` | 5 | Nothing was selected — the test was never written, or the name does not match the discovery pattern. |

Exit codes: `0` `observed` matches `--expect`; `1` bad arguments — including a
`--target` that does not exist (the mistyped path, caught before pytest runs)
and a pytest usage error (exit 4, e.g. an unknown `::node` id); `2` `observed`
does not match `--expect`, or coverage is below `--min-coverage`; `3` external
failure — no pytest runner available, a timeout (`--timeout`, default 600s), or
a pytest internal error. On `1` and `3` the payload's `observed` is `null`: the
script reports that it has no observation rather than guessing one.

Other payload fields: `expected`, `runner`, `command`, `exit_code`, `summary`,
`failed_tests` (node ids from the short summary), `coverage_percent`,
`min_coverage`, `log_file`, `artifacts`, `error`.

The runner is resolved, not hardcoded: `uv run pytest` when `uv` and a
`pyproject.toml` are present, otherwise `pytest` from PATH, otherwise
`python -m pytest` (probed for importability first). `--runner` pins one
explicitly. If none is available the result is exit `3`, never a silent pass.

## Cycles

1. **List the test cases** — inputs, outputs, boundaries, error cases. Record
   them with TodoWrite (one todo per case) so the remaining cases survive a
   context reset instead of living only in this conversation. Which cases and
   boundary values matter is domain reasoning; no script decides it.
2. **For each case:**
   - **Red** — write the test, then run
     `run_tests.py --target tests/test_{module}.py --expect fail --label red-{n}`.
     Go on only on exit `0`. On exit `2` read `observed` (table above); on
     `1`/`3` read `error` and `log_file`.
   - **Green** — write the least code that passes, then run
     `run_tests.py --target tests/test_{module}.py --expect pass --label green-{n}`.
     Exit `2` with `observed: failed` means the implementation is not there
     yet — read `failed_tests`.
   - **Refactor** — when it improves the code, refactor and confirm with
     `run_tests.py --target tests/test_{module}.py --expect pass --label refactor-{n}`.

Do not modify, skip, or weaken an existing test to reach Green. Where the
production code belongs follows the project's existing layout — a design
decision, not a derived path.

## Delegating Cycles

The lead may run the cycles itself. Delegate when it pays:

- **Independent modules** — one delegate per module, launched together. They
  share no test file, so nothing serializes them.
- **A long run of cycles** whose detail the lead will not need afterwards, so
  the lead's context stays clear for integration.

Use `general-purpose-sonnet` for well-specified cycles and
`general-purpose-opus` when they involve ambiguous design, cross-cutting
invariants, or security / concurrency / data-integrity risk. A Red that stays
red for the wrong reason, or a Green that will not go green, and whose cause is
not evident goes to `codex-debugger` with the `run_tests.py` payload.

The brief carries the case list (in order), the files the delegate may write
(`tests/test_{module}.py`, the module under test), the rule against changing
existing tests, and the Red/Green commands above as the completion criteria. Ask
it to return the cycles completed (case → red label → green label), the files
changed, any deviation from the case list and why, and anything that did not go
green — referencing run logs by label rather than pasting them.

The test-case list and the completion check below stay with the lead. A
reported cycle with no matching `run_tests.py` exit `0` did not happen; re-run
`--expect pass` yourself and read the diff before accepting delegated cycles.

## Completion Check

Run the full quality gates once the cycles are done:

```bash
bash .claude/skills/_shared/verify.sh
```

Read the JSON: `overall` is `pass` / `fail` / `no_gates`. Exit `0` means
`overall: pass`; exit `2` means a gate failed **or** no gate could run at all —
inspect `log_file` and `tools`. `no_gates` is a failure by default because a
code-editing session must not be able to declare done with zero checks
executed; if the project genuinely has no configured gates, re-run with
`--allow-no-gates` and verify manually with the project's own commands, and say
in the report that you did so. Exit `1` is bad arguments, `3` the log file could
not be written.

Then check coverage — with a threshold, so the answer is a gate and not a glance
at `term-missing` output:

```bash
python3 .claude/skills/_shared/run_tests.py \
  --target tests/test_{module}.py --expect pass \
  --cov {module} --min-coverage {N} --label coverage
```

`--cov MODULE` (repeatable) requires the `pytest-cov` plugin; without it pytest
reports a usage error and `run_tests.py` exits `1` pointing at `log_file`.
Coverage below `--min-coverage` is exit `2`; `--cov` with no coverage total in
the output is exit `3`, never a silent pass. `--min-coverage` requires `--cov`.
Choosing the threshold is a project decision.

## Report Format

```markdown
## TDD Complete: {Feature Name}

### Test Cases
- [x] {test1}: {description}
- [x] {test2}: {description}
...

### Coverage
- {coverage_percent}% (threshold {min_coverage}%) — from run_tests.py, label `coverage`

### Quality Gates
- verify.sh: {overall} — `{log_file}`

### Implementation Files
- `src/{module}.py`: {description}
- `tests/test_{module}.py`: {N} tests
```

Every `[x]` above corresponds to a `run_tests.py --expect pass` run that exited
`0`; mark nothing complete on the strength of having written it.
