# Troubleshoot: teammate work logs

Read by `/troubleshoot` (`../SKILL.md`) when an Agent Team diagnoses. `{paths.*}`, `{slug}`, and `{team_name}` come from Phase 1 Step 0.

## Work log

**Work log.** Each teammate writes its log once its tasks are complete, to
`{paths.team_dir}{teammate-name}.md`, per the shared format
`.claude/skills/_shared/work-log-format.md`. Keep all five core sections,
`## Tasks Completed` included -- the Lead validates the logs with
`validate_doc.py --contract work-log`, which rejects a log that drops one, and
`/checkpointing` embeds them. Role-specific sections go between
`## Tasks Completed` and `## Communication with Teammates`, in this order for
the example roles (another split picks sections that fit its thread):

- `root-cause-analyst.md`: `## Hypotheses Evaluated` ([confirmed/eliminated]
  hypothesis: evidence), `## Root Cause` (defect, `file:line`, trigger
  condition), `## Proposed Fixes` (approaches with pros/cons, and the
  recommended one with why), `## Codex Consultations` (question: key insight,
  or `None`).
- `impact-investigator.md`: `## Git History` (introducing commit, related
  commits), `## Blast Radius` (affected code paths, features/users),
  `## External Research` (source: finding and relevance), `## Regression Risk`
  (existing coverage, what could break), `## Codex Consultations` (question:
  key insight, or `None`).
