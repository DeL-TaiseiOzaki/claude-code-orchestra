# Agent Registry (non-normative index)

## Ownership Boundary

| Directory  | Owns                                                                          |
|------------|-------------------------------------------------------------------------------|
| `.claude/` | Main agent runtime: rules, skills, agents, hooks, docs, logs, checkpoints, state, settings |
| `.claude/skills/` (plug-ins) | Each external CLI as `<cli>-system/`: `SKILL.md` plus `cli.json` profile |

## Entries

| Item                          | Status                | Canonical File                                | Notes                              |
|-------------------------------|-----------------------|-----------------------------------------------|------------------------------------|
| Root agent contract           | normative             | `AGENTS.md`                                   | Mission, routing, catalogs, execution, quality, language, ownership |
| CLI agent contract            | normative             | `AGENTS.md`                                   | Same file, second half: response, handoff, cross-CLI invocation, guardrails |
| Tier definitions              | normative             | `.claude/rules/tiers.md`                            | 3-tier hierarchy (default/sol/fable) |
| Delegation-first policy       | normative             | `.claude/rules/delegation.md`                       | Self-handle list, mandatory triggers, route table, subagent prompt contract |
| Codex plug-in                 | normative             | `.claude/skills/`                             | `codex-system`: wrapper policy in `cli.json`, usage in `SKILL.md` |
| Antigravity plug-in           | normative             | `.claude/skills/`                             | `antigravity-system`: wrapper policy in `cli.json`, usage in `SKILL.md` |
| Shared rules                  | normative             | `.claude/rules/`                              | Coding, testing, security, routing, and state rules |
| Shared skills                 | normative             | `.claude/skills/`                             | Workflow and deterministic helper implementations |
| Agent definitions             | normative             | `.claude/agents/`                             | Model-specific executor definitions |
| Shared hooks                  | normative             | `.claude/hooks/`                              | Called directly from `.claude/settings.json` |
| Mutable agent state           | project-owned         | `.claude/STATE.md`                            | Repository identity and cross-session working state |
| Main-agent change runbook     | normative             | `.claude/docs/change_main.md`                      | On-demand procedure for changing the main runtime |
| Project documentation        | project-owned         | `.claude/docs/`                               | Design, research, reviews, and library notes |
| Approved plans                | project-owned         | `.claude/docs/plans/`                         | `/plan` output, consumed by `/team-execute` |
| Consistency checker           | tooling               | `scripts/check.sh`                            | Validates cross-file coherence     |

## Related Canonical Files (outside .claude/docs/)

- **Model configuration**: version-free policy in each plug-in's `cli.json` (`model_policy`), resolved per call by `.claude/skills/_shared/model_resolver.py`
- **Claude-to-Codex details**: `.claude/rules/codex-delegation.md`
- **Root bootstrap**: `AGENTS.md` is the single root contract for both the main agent and every CLI runtime; no `CLAUDE.md` and no symlinks are involved
