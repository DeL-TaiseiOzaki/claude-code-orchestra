# Feature: gate exit codes

Read by `/feature` (`../SKILL.md`) when a validation gate returns non-zero.

## Feature brief (Phase 1E)

Exit `0` every required section is present (the MODE=existing / MODE=greenfield
variant is auto-detected from the headings); `1` bad args or the file is
unreadable — most often it was never written; `2` a required section is missing,
listed in `sections_missing`. Do not continue to Phase 2E on a non-zero exit.

## Project brief (Phase 1G)

Exit `0` every required section is present (variant auto-detected); `1` bad args
or unreadable/never written; `2` a required section is missing, listed in
`sections_missing`.

## Team work logs (Phase 2G)

`--expect-files` is the number of teammates spawned (2 for Researcher +
Architect). Gate on `files_failed == 0`. Exit `0` every log exists and satisfies
the contract; `1` bad args or the team directory does not exist; `2` a required
section is missing (see `results[].sections_missing`) **or** the directory does
not hold exactly that many logs — `--expect-files` is what makes "no teammate
wrote a log" distinguishable from "all logs valid". Do not proceed on a non-zero
exit: find out what the missing teammate did or did not do first.

## Library docs (Phase 3 Step 1)

Exit `0` the doc has its sections and its `> **Last Updated**:` /
`> **Version Checked**:` metadata; `1` the file is missing — the research
claimed a doc it never wrote; `2` a required section or metadata line is missing
(`sections_missing` / `metadata_missing`). Validate one file per doc: running
`--dir .claude/docs/libraries/` also checks every pre-existing doc in the
repository, which is a different question from "did this feature's research
produce usable docs". Research that recorded external library constraints in
prose only, with no doc at all, is a finding — say so rather than silently
proceeding.

## Artifact gate (Phase 3 Step 3)

Exit 0 means every required artifact (`brief`, `codebase_scan`, plus each
`--require` key) exists and is non-empty; exit 1 is bad args or an unknown
`--require` key; exit 2 means one is missing or effectively empty — read
`verify.missing` in the JSON. Do not present a plan built on a brief or a scan
that was never written.
