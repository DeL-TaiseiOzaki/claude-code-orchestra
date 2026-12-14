# Spike: teammate work logs

Read by `/spike` (`../SKILL.md`) when an Agent Team investigates. `{paths.*}`, `{slug}`, and `{team_name}` come from Phase 1 Step 0.

## Work log

**Work log.** Each teammate writes its log once its tasks are complete, to
`{paths.team_dir}{teammate-name}.md`, per the shared format
`.claude/skills/_shared/work-log-format.md`. Keep all five core sections,
`## Tasks Completed` included -- the Lead validates the logs with
`validate_doc.py --contract work-log`, which rejects a log that drops one, and
`/checkpointing` embeds them. Role-specific sections go between
`## Tasks Completed` and `## Communication with Teammates`, in this order for
the example roles (another split picks sections that fit its thread):

- `researcher.md`: `## Sources Consulted` (source: what was found),
  `## Evidence Collected (per sub-question)` (FOR / AGAINST),
  `## Key Findings` (finding: relevance to the spike question).
- `feasibility-analyst.md`: `## Sub-question Assessments` (verdict and key
  reasoning), `## Codex Consultations` (question: key insight, or `None`),
  `## Architecture Compatibility`, `## Risks Identified` (likelihood x impact,
  mitigation), and `## Prototype Results (if applicable)` -- what was tested,
  the result, and both acceptance-check outcomes
  (`workspace --require prototype_dir` exit code; `verify_delegation`
  `out_of_scope_files`, or none).
