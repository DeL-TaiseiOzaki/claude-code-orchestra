# Debug Patterns Reference

Patterns for diagnosis and fix planning in `/troubleshoot`. Use the project's
own runtime and test runner in place of the `uv run` examples.

## Diagnosis Strategy

### 1. Reproduce First

Confirm the error before diagnosing it. Capture it with
`.claude/skills/troubleshoot/repro.py` (Phase 1 Step 2) rather than an ad-hoc
`tee`, so the failure log is keyed by label and survives the fix-verification
run.

If the error does not reproduce, compare environments (versions, OS, config),
look for timing or race conditions, and check for data-dependent behavior --
and keep what you observed apart from what you suspect.

### 2. Narrow the Scope

Bisect to find the introducing commit once a repeatable check can tell good
revisions from bad. `repro.py --bisect-good <ref>` lists the candidate commits
and prints the command to start; driving it is manual:

```bash
git bisect start
git bisect bad HEAD
git bisect good <known-good-commit>
# Test at each step, then:
git bisect reset
```

Bisect in a separate worktree (`git worktree add`) when checking out old
revisions would disturb uncommitted work. For a minimal reproduction, start
from the failing test and remove dependencies one at a time.

### 3. Hypothesize, Then Verify

For each hypothesis, state the prediction it makes ("if X causes Y, changing A
should produce B"), run the experiment that would distinguish it from the
others, and record whether it was confirmed or eliminated. A failed experiment
narrows the search; it is evidence, not a setback to retry.

## Fix Task Categories

### 1. Test First

Write a test that fails for the bug's actual reason before fixing it:

```python
def test_parse_config_missing_key_raises_error():
    """Regression test for bug: parse_config returns None on missing key."""
    config = {"other_key": "value"}

    with pytest.raises(KeyError):
        parse_config(config, "missing_key")
```

### 2. Root Cause Fix

Fix the underlying defect, not the symptom:

```python
# Bad: Suppress the symptom
def process(value):
    try:
        return transform(value)
    except TypeError:
        return None  # Hides the real problem

# Good: Fix the root cause
def process(value):
    if value is None:
        raise ValueError("value must not be None")
    return transform(value)
```

### 3. Blast Radius Fix

Address collateral damage from the root cause:

```
1. [Root cause] Fix parse_config() to raise KeyError
2. [Blast radius] Update caller_a() error handling
3. [Blast radius] Update caller_b() error handling
4. [Regression] Run full test suite
```

### 4. Regression Guard

Run the quality gates (`.claude/skills/_shared/verify.sh`, Phase 3 Step 2) or
the project's equivalents, for example:

```bash
uv run pytest -v
uv run pytest --cov=src --cov-report=term-missing
uv run ty check src/
```

## Fix Task Granularity

One task per independently verifiable change -- not one task for the whole
bug, and not one per line.

### Too Coarse (Bad)
```
- Fix the authentication bug
```

### Too Fine (Bad)
```
- Add None check on line 42
- Change return type on line 43
- Update docstring on line 40
```

### Just Right (Good)
```
- Write failing test for auth token expiry edge case
- Fix token validation to handle expired tokens gracefully
- Update token refresh logic to prevent race condition
- Run auth test suite and verify all tests pass
```

## Common Bug Categories

| Category | Symptom | Diagnosis | Fix pattern |
|----------|---------|-----------|-------------|
| State mutation | Intermittent or order-dependent failures | Track the state's ownership and mutation through the flow | Immutable data, explicit state transitions |
| Boundary / edge case | Fails on specific inputs (None, empty, max values) | Reduce the input; test boundary values | Input validation, early returns |
| Concurrency | Races, deadlocks, intermittent failures | Analyze shared-state access and timing | Locks, queues, immutable shared state |
| Dependency / integration | Works locally, fails in CI or production | Compare versions, configuration, API changes | Pin versions, add integration tests |
| Type / contract | TypeError, AttributeError, unexpected None | Trace the type through the call chain | Type hints, runtime validation, strict contracts |

## Severity Classification

| Severity | Criteria | Response |
|----------|----------|----------|
| **Critical** | Data loss, security breach, system down | Fix immediately |
| **High** | Core feature broken, no workaround | Fix before next release |
| **Medium** | Feature degraded, workaround exists | Schedule fix |
| **Low** | Minor annoyance, cosmetic issue | Fix when convenient |

## When to Get More Input

Re-analyze, or bring in another perspective (a Codex consult, or parallel
teammates on competing hypotheses -- see the skill's "When Codex Adds Value"
and "Who Diagnoses"), when:

1. **Several hypotheses survive** -- the evidence does not separate them.
2. **The fix introduces new failures** -- the change has side effects nobody
   predicted.
3. **The scope expands** -- the bug is deeper or wider than the bug report
   assumed.
4. **The root cause is in a dependency** -- check upstream issues and fixes
   before patching around it.
