# Team Execute: gate exit codes

Read by `/team-execute` (`../SKILL.md`) when a gate returns non-zero. `{slug}`, `{team_name}`, and `{paths.*}` come from the workspace JSON of Step 1-1 (or Step 2-1 on `--review-only`).

## Work log validation (Step 1-4)

`--expect-files` is what makes "no teammate wrote a log at all" visible: Step
1-1's `--create` already made the directory, so without it an **empty** team
directory returns `ok: true, files_checked: 0, files_failed: 0` and exit 0 —
indistinguishable from every log being valid.

Exit codes: `0` every log satisfies the contract · `1` bad arguments or the
directory does not exist · `2` a required section is missing **or** the file
count differs from `--expect-files` (`error: "expected N files, found M"`).
On `2`, inspect `results` for the failing file and `error` for a shortfall, and
have that teammate fix its log before proceeding. Use `{paths.team_dir}` from
Step 1-1.

## Quality gates (Step 1-4)

Exit codes: `0` `overall: "pass"` · `1` bad arguments · **`2` a gate failed, or
no gate could run at all** · `3` the log file could not be written. On `2` read
`overall`: `fail` means inspect `log_file`; `no_gates` means nothing was
verified — supply the project's own commands, run them, and record each command
with its exit code in the report below. Only then re-run with
`--allow-no-gates` to record the state deliberately.

## Reviewer work log validation (Step 2-3)

`{N}` is every log that should be in the directory: the reviewers you
dispatched plus any Phase 1 logs still there. Exit `0` all valid · `1` bad
arguments or missing directory · `2` a required section is missing or the count
differs from `--expect-files`. On `2`, inspect `results` and `error`, and ask
that reviewer to fix its log before proceeding — a reviewer that produced no log
has not demonstrably reviewed anything.

## Gates before review (Step 2-1)

Exit `0` pass · `1` bad arguments · **`2` a gate failed or no gate ran** ·
`3` write failure. On `2`, do not start the review: report `overall`, the
failing tools and `log_file` to the user and stop, unless the user explicitly
chooses to review a red tree. On the `--review-only` path this is the only
executable check — the implementer was a Codex run or a human, and "all tests
pass" is otherwise an unverified claim.

## Workspace artifact check (Step 2-3)

Pass one `--require` for each dimension you dispatched a reviewer for
(`review_security`, `review_quality`, `review_tests`); with none, nothing is
checked. `ok: true` means every required report exists and is non-empty. An
entry in `missing` or `empty` is a reviewer that did not deliver; resolve it
before synthesizing.
