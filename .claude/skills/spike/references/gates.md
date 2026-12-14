# Spike: gate exit codes

Read by `/spike` (`../SKILL.md`) when a validation gate returns non-zero. `{paths.*}`, `{slug}`, and `{team_name}` come from Phase 1 Step 0.

## Spike brief (Phase 1 Step 3)

`references/brief-template.md` is the single source of truth for the required
sections; the `spike-brief` contract is pinned to that template by
`tests/test_validate_doc.py`. Exit 0 means every required section is present;
exit 2 means one is missing and the JSON `sections_missing` names it; exit 1
means the file does not exist. Fill the gap before Phase 2.

## Team work logs (Phase 3 Step 1)

`{N}` is the number of teammates you spawned. Exit 0 means every log exists and
satisfies the work-log contract. Exit 2 means either a log is missing
(`error: "expected N files, found M"` -- without `--expect-files` an empty
directory would pass) or a log is malformed (`files_failed > 0`, with
`sections_missing` per file). Resolve it before continuing.

## Spike report and artifact gate (Phase 3 Step 3)

`references/report-template.md` is the single source of truth for the report's
required sections; the `spike-report` contract is pinned to that template by
`tests/test_validate_doc.py`. Do not work from a section list retyped here.
Exit 0 means every required section is present; exit 2 means one is missing and
the JSON `sections_missing` names it -- the usual casualty is the section that
ties the verdict back to the Phase 1 success criteria, and a report without it
has an unsupported verdict.

The `--verify` call confirms `brief`, `research`, `feasibility`, and `report`
all exist and are non-trivial; exit 2 means one is missing or empty (read
`verify.missing` / `verify.empty`). In PROTOTYPE mode add
`--require prototype_dir`: `prototype_dir` is not required by default, so
without it a PROTOTYPE spike passes this gate with no prototype on disk. An
empty directory does not satisfy it. Resolve any gap before Step 4.

## Workspace resolution (Phase 1 Step 0)

`workspace.py --create`: Exit 0 resolved/created; 1 bad args; 2 applies only to `--verify` (used later in Phase 3); 3 the workspace directories could not be created.
