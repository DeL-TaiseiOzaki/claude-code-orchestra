# Team Execute: gather_diff.py output

Read by `/team-execute` (`../SKILL.md`) for Step 2-1. `{slug}`, `{team_name}`, and `{paths.*}` come from the workspace JSON of Step 1-1 (or Step 2-1 on `--review-only`).

## Scope, JSON fields, and exit codes

Uncommitted work is **in scope by default** because Phase 1 never commits. A
committed-only diff of a team's work reports `changed_files: []` and exit 0,
and a review of that scope passes on nothing.

It writes the full patch to `diff_file` (kept out of context) and prints one
JSON object:

- `changed_files[]` — the review scope: committed, staged, unstaged and
  untracked, deduplicated. `committed_files[]`, `worktree_files[]` and
  `untracked_files[]` break it down; `diffstat` and `commits[]` summarise it.
- `scope_empty` — **gate on this.** `true` means nothing changed relative to
  `--base`; there is nothing to review.
- `diff_file`, `patch_bytes` — the full patch, to read as needed.
- `ruff` — `{status, reason?, exit_code?, issues?, files_linted?, scope}` over
  the changed `.py` files only. `status` is `pass` / `fail` / `skipped` /
  `error`, following `verify.sh`: an absent linter is `skipped`, never a lint
  failure.
- `coverage` — `{report, percent, mtime, stale_vs_scope}` parsed from an
  existing `coverage.json` / `coverage.xml`, else `null` with a warning.
  `stale_vs_scope: true` means the report predates the newest file in scope, so
  the percentage does not describe this change.
- `warnings[]`, `artifacts[]`.

Exit codes: `0` scope collected and non-empty · `1` bad arguments or `--out`
outside the project root · `2` not a git repository, base ref not found, or
`scope_empty` · `3` git failed or the patch could not be written.
`--no-include-uncommitted` restores the committed-only view;
`--base`/`--out` override the defaults (`main`, and a single fixed patch path
that this skill always overrides with the slug-keyed `diff_file`).

## Why always `--out {paths.diff_file}`

Always pass `--out {paths.diff_file}`. The script's own default is a single
fixed path, so two reviews running at once would overwrite each other's patch;
the resolved `diff_file` (`.claude/logs/review-diff-{slug}.patch`) is
slug-keyed and cannot collide.

## verify_delegation.py on `--review-only` (Step 2-1)

It reports `deletions`, `placeholders`, `weakened_tests` and
`out_of_scope_files`, and its `verdict` is always `needs-review` — it collects
evidence, it never accepts a delegated change on your behalf. Pass the findings
to the review as known risk areas.
