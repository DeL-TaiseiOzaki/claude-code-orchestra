---
name: scoped-refactor
description: Refactor the given files for readability without changing behaviour or widening scope. simplify_gate.py records a gate baseline and the declared scope before any edit, then reports regressions and out-of-scope changes after. Produces the refactor and a report of what changed and how it was verified. Use when the user asks to simplify or refactor specific code.
disable-model-invocation: true
---

# Scoped Refactor

Simplify and refactor $ARGUMENTS.

This skill edits source code while promising not to change behaviour and not to
widen its own scope. Both promises are checked rather than asserted: Step 0
records a gate baseline and the declared target set, and Step 2 compares against
it. A refactor whose baseline was never recorded cannot be reported as verified.

## Declared Scope

Resolve `$ARGUMENTS` into a concrete list of files and/or directories **before
editing anything**, and pass each one as a `--scope` entry in Step 0. That list
is the answer to "was this a refactor or a rewrite" — anything else that changes
is reported as `out_of_scope_files` and fails Step 2.

## What Simpler Means Here

- One responsibility per function; shallow nesting through early return; names
  clear enough to need no comment; type hints on every function (the project's
  coding principles, `.claude/rules/coding-principles.md`).
- "Under 20 lines" and "depth ≤ 2" are guidance, not thresholds to enforce
  mechanically. No bundled script measures them, deliberately: a rule that split
  every 20-line function would produce worse code than it found. Judge each
  hotspot on whether the extraction has a name worth having.
- Preserve library behaviour and constraints. Check `.claude/docs/libraries/`
  for every library the target uses, and search the web only for what those
  notes do not answer.
- Refactor only: no new features, API changes, or dependency changes, and no
  test modified, skipped, or weakened.

## Step 0: Record the Baseline (before any edit)

```bash
python3 .claude/skills/scoped-refactor/simplify_gate.py --phase before \
  --scope {target file or dir} [--scope {another}] [--base main]
```

It runs `_shared/verify.sh` and `_shared/gather_diff.py` and writes
`.claude/logs/simplify-baseline.json`: the gate status of every tool **as it is
now**, the current HEAD, the declared scope, and any file that was already
modified before you started. This has to come first: without it, a gate that
was red the whole time is indistinguishable from a regression this refactor
introduced, and `--phase after` refuses to run.

Read the JSON:

- `overall_before` — `pass` / `fail` / `no_gates`. On `fail`, note which tools
  are in the baseline as failing; Step 2 will report them as
  `pre_existing_failures` rather than blaming your refactor.
- `pre_existing_changes[]` — dirty files you did not touch, excluded from the
  scope check later.
- `baseline_file`, `artifacts[]`.

Exit codes: `0` baseline recorded · `1` bad arguments, or `--scope` missing —
without a declared target set "no scope creep" cannot be checked · `2` **no gate
could run at all**, so the refactor would be unverifiable · `3` verify.sh /
gather_diff.py failed, or the baseline could not be written.

`--baseline PATH` moves the record elsewhere (default
`.claude/logs/simplify-baseline.json`); pass the same value to both phases when
two refactors are in flight. `--project-root DIR` relocates the repository root.

On exit `2`, stop. Either configure the project's gates, or agree with the user
on the exact commands that will verify this refactor, run them, record each
command with its exit code, and re-run with `--allow-no-gates` so the payload
carries `allow_no_gates: true`. Do not edit code first and decide how to verify
it afterwards.

## Step 1: Refactor

Read the targets, find the hotspots worth changing, and apply the edits within
the declared scope.

The lead may do this itself. Delegation pays when the scope has several
independent entries (one delegate per entry, launched together) or when the
target is large enough that reading it would crowd the lead's context. Use
`general-purpose-sonnet`, or `general-purpose-opus` when the code carries
security, concurrency, or data-integrity risk. The brief names the `--scope`
entries from Step 0 as the only editable paths, the refactor-only limits above,
and `bash .claude/skills/_shared/verify.sh` as the check to run before
returning; ask for the hotspots found, the changes applied and why each reads
better, library constraints that shaped or blocked a change, and anything
deliberately left alone — as a summary, not diffs or file bodies.

Step 0, Step 2, and the judgment of whether the result is actually simpler stay
with the lead.

## Step 2: Verify Against the Baseline

```bash
python3 .claude/skills/scoped-refactor/simplify_gate.py --phase after
```

The scope and base ref are read back from the baseline, so they cannot drift
between the two phases; `--scope` may be repeated here to narrow them further.
It re-runs the gates, re-collects the changed files, and attributes every
failure:

- `regressions[]` — a gate that passed (or was skipped) before and fails now.
  **This is the only list your refactor is responsible for.** Fix it.
- `pre_existing_failures[]` — red before, red after. Report, do not fix here.
- `fixed[]` — red before, green now.
- `gates` — `{tool: {before, after}}` for every gate; quote it rather than
  re-typing statuses, so `skipped` is never reported as `pass`.
- `changed_files[]` / `in_scope_files[]` / `out_of_scope_files[]` — the diff this
  run produced. `out_of_scope_files` is non-empty only when a file outside
  `--scope` changed and was not already dirty at baseline.
- `verify_log`, `diff_file` — full gate output and the full patch, for reading
  rather than for context.
- `warnings[]` — includes "no file changed" and "HEAD moved between the two
  phases".

Exit codes: `0` no regression and no scope creep · `1` no readable baseline (run
`--phase before` first) · `2` a gate regressed, a file outside `--scope` changed,
or no gate could run · `3` verify.sh / gather_diff.py failed.

`--phase after` is idempotent, so re-run it after fixing a regression.

Then read `diff_file` yourself: the gate proves the tests still pass and the
scope held, not that the result is *simpler*. That judgment is yours. Report
what became clearer, the `gates` object, and any `pre_existing_failures`.
