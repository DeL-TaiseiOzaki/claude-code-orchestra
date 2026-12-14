# Troubleshoot: gate exit codes

Read by `/troubleshoot` (`../SKILL.md`) when a validation gate returns non-zero. `{paths.*}`, `{slug}`, and `{team_name}` come from Phase 1 Step 0.

## Bug report (Phase 1 Step 3)

`references/bug-report-template.md` is the single source of truth for the
required sections; the `bug-report` contract is pinned to that template by
`tests/test_validate_doc.py`. Do not work from a section list retyped here.
Exit 0 means every required section is present; exit 2 means one is missing,
and the JSON `sections_missing` names it. Fill the gap before proceeding; exit 1
means the file does not exist.

## Diagnosis (Phase 3 Step 5)

`references/diagnosis-template.md` is the section source of truth (the
`diagnosis` contract is pinned to it by `tests/test_validate_doc.py`). Exit 0
means every required section is present; exit 2 means one is missing and
`sections_missing` names it -- most often `Alternative Approaches Considered`,
the section a rushed presentation drops. Then present the validated document to
the user. Structure is all this gate checks: whether the diagnosis is *correct*
remains the plan check in Step 3 plus the user's approval.

## Quality gates (Phase 3 Step 2, task 4)

Read the JSON: `overall` is `pass` / `fail` / `no_gates`. Exit `0` is a pass; exit **`2`** is a gate failure *or* `no_gates` -- inspect `log_file` and the per-tool `tools` object. `no_gates` means zero gates actually ran, which is a contract violation, not a pass: fall back to the project's own verification commands and confirm manually, and pass `--allow-no-gates` only when you have done so deliberately. Quote the `tools` object rather than re-typing each status, so a `skipped` gate is never reported as a pass.
