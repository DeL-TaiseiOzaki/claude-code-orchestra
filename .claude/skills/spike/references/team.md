# Spike: Agent Team setup and work logs

Read by `/spike` (`../SKILL.md`) when an Agent Team investigates. `{paths.*}`, `{slug}`, and `{team_name}` come from Phase 1 Step 0.

## Team setup

Divide the team by the context each thread needs. One common split, as an
example rather than a fixed roster:

| Teammate | Owns | Writes |
|----------|------|--------|
| Researcher | External evidence (WebSearch/WebFetch) | `{paths.research}`; log `{paths.team_dir}researcher.md` |
| Feasibility Analyst | Codebase compatibility, risks, the prototype | `{paths.feasibility}`; log `{paths.team_dir}feasibility-analyst.md` |

Create an agent team named `{team_name}` and give each teammate:

- the slug, the brief at `{paths.brief}`, the sub-questions it owns, and its
  output file and log path;
- the deadline from the brief, and to write up what it has -- open questions
  marked UNKNOWN -- when the deadline arrives rather than run past it;
- which teammate to message when a finding changes that teammate's scope
  (e.g. research finds a database allows a single writer: a blocker the
  feasibility analysis must address, which sends research after
  write-queuing support);
- the pointer to "When Codex Adds Value" in `.claude/skills/spike/SKILL.md`,
  and the work log requirement (§ Work log below).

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
