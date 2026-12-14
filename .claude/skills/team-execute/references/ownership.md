# Team Execute: ownership map and check_ownership.py

Read by `/team-execute` (`../SKILL.md`) for the Step 1-1 preflight and the Step 1-4 reconcile. `{slug}`, `{team_name}`, and `{paths.*}` come from the workspace JSON of Step 1-1 (or Step 2-1 on `--review-only`).

## Assignment JSON

```json
{
  "owners": {
    "implementer-api": ["src/api/**"],
    "implementer-core": ["src/core/**"],
    "tester": ["tests/**"]
  }
}
```

## Preflight: patterns and exit codes

Patterns: `**` crosses directories, `*` and `?` do not, and a bare directory
covers its subtree. A pattern with no glob character is also matched as an exact
path, so two teammates told to create the *same new file* are caught before
either exists.

Exit codes: `0` disjoint · `1` bad arguments or a malformed assignment ·
`2` overlap. On `2`, `overlaps[]` names the exact path and the owners claiming
it — reassign before spawning. `patterns_matching_nothing` and `warnings` list
globs that match no existing file; confirm each is a file the plan creates
rather than a typo. Feed the same JSON into each teammate's `Your file
ownership` block in Step 1-2, so the map that was checked is the map that was
handed out.

## Reconcile: exit codes and fields

It derives the changed-file list through `_shared/gather_diff.py`, so
uncommitted teammate work counts. Exit `0` clean · `1` bad arguments ·
`2` a changed file that two owners claim (`overlaps[]`) or that nobody was
assigned (`unowned_changes[]`) · `3` git could not report the scope. Add
`--allow-path PATTERN` for files the lead legitimately maintains outside the
map (`PROGRESS.md`, a task list). `idle_owners[]` names teammates that changed
nothing — a workstream that silently did not run.
