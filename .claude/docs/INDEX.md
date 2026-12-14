# Agent Registry (non-normative index)

## Ownership Boundary

| Directory  | Owns                                                                          |
|------------|-------------------------------------------------------------------------------|
| `.claude/` | Main agent runtime: rules, skills, agents, hooks, docs, logs, checkpoints, state, settings |
| `.claude/skills/` (plug-ins) | Each external CLI as `<cli>-system/`: `SKILL.md` plus `cli.json` profile |

## Entries

| Item                          | Status                | Canonical File                                | Notes                              |
|-------------------------------|-----------------------|-----------------------------------------------|------------------------------------|
| Root bootstrap                | project-owned         | `AGENTS.md`                                   | Single always-loaded file: project facts, conventions, agent roles, pointers into `.claude/`; converted once by `/start-project` |
| Main-agent contract           | normative             | `.claude/rules/orchestration.md`              | Mission, routing, catalogs, execution, quality, language, ownership; main agent only |
| CLI contract (caller side)    | normative             | `.claude/rules/cli-contract.md`               | Cross-CLI invocation through the wrappers, completion guardrails |
| Executor contract (callee side) | normative           | `.claude/skills/_shared/executor_contract.md` | Prepended by both consult wrappers with `ORCHESTRA_ROLE=executor`: role, response structure, handoff |
| Project setup                 | normative             | `.claude/skills/start-project/`               | `/start-project`: converts `AGENTS.md` (`write_agents_md.py`), DESIGN.md, identity pointer |
| Tier definitions              | normative             | `.claude/rules/tiers.md`                            | 3-tier hierarchy (default/sol/fable) |
| Delegation policy             | normative             | `.claude/rules/delegation.md`                       | When delegation pays, route table, subagent prompt contract, checking results |
| Codex plug-in                 | normative             | `.claude/skills/`                             | `codex-system`: wrapper policy in `cli.json`, usage in `SKILL.md` |
| Antigravity plug-in           | normative             | `.claude/skills/`                             | `antigravity-system`: wrapper policy in `cli.json`, usage in `SKILL.md` |
| Shared rules                  | normative             | `.claude/rules/`                              | Coding, testing, security, routing, and state rules |
| Shared skills                 | normative             | `.claude/skills/`                             | Workflow and deterministic helper implementations |
| Agent definitions             | normative             | `.claude/agents/`                             | Model-specific executor definitions |
| Antigravity delegate          | normative             | `.claude/agents/antigravity-delegate.md`      | Sonnet agent for the three routed Antigravity uses, always `--read-only` |
| Shared hooks                  | normative             | `.claude/hooks/`                              | Called directly from `.claude/settings.json` |
| Mutable agent state           | project-owned         | `.claude/STATE.md`                            | Repository identity and cross-session working state |
| Main-agent change runbook     | normative             | `.claude/docs/change_main.md`                      | On-demand procedure for changing the main runtime |
| Project documentation        | project-owned         | `.claude/docs/`                               | Design, research, reviews, and library notes |
| Approved plans                | project-owned         | `.claude/docs/plans/`                         | `/plan-doc` output, consumed by `/team-execute` |
| Consistency checker           | tooling               | `scripts/check.sh`                            | Validates cross-file coherence     |

## Related Canonical Files (outside .claude/docs/)

- **Model configuration**: version-free policy in each plug-in's `cli.json` (`model_policy`), resolved per call by `.claude/skills/_shared/model_resolver.py`
- **Claude-to-Codex details**: `.claude/rules/codex-delegation.md`
- **Root bootstrap**: `AGENTS.md` is the only root instruction file and belongs to the project; there is no `CLAUDE.md` (a `CLAUDE.md` or `CLAUDE.local.md` at the root or above it, or a `CLAUDE.md` inside `.claude/`, makes Claude Code skip `AGENTS.md`); no symlinks are involved
