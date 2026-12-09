# Agent Tier Definitions

Three stable tiers for multi-agent orchestration. Tier IDs are permanent
and referenced by skills, rules, and configuration.

## Tier 1 -- `default` (Main Agent and Default Executors)

- **Scope**: User interaction and integration by the active main agent, plus
  routine direct or delegated work.
- **Selection criteria**: Default for all tasks unless escalation is needed.
- **Permission boundary**: The active runtime's native permissions; changing
  the main agent must follow `.claude/docs/change_main.md`.
- **Inputs**: User prompt, `.claude/rules/orchestration.md`, root `AGENTS.md`,
  tier definitions, and relevant product-native rules.
- **Outputs**: Direct edits, user-facing responses, delegation calls to other tiers.
- **Default runtime**: Claude Code. The active runtime is recorded in
  `.claude/STATE.md`.
- **Default executor models**: Claude models configured through
  `.claude/settings.json`.
- **Peer CLI executor**: Antigravity (`.claude/skills/antigravity-system/`),
  newest `neon` model at `high`; `--top` selects `carbon`. It is reached
  through `antigravity-delegate` → `cli_consult.py --cli antigravity
  --read-only`, limited to human-facing report drafts, careful video reading,
  and Japanese prose polishing. It returns text; the caller verifies and
  integrates it, and the main agent alone writes the final reply. It never
  takes Tier 2 work (design, planning, debugging, review) or Tier 3
  arbitration.
- **Tier-1 norm**: Implementation-work subagents run on Sonnet; research and
  large-scale analysis subagents stay on Opus (1M context window).

## Tier 2 -- `sol` (Long-Duration Executor)

- **Scope**: Design, planning, complex implementation, long-running tasks.
- **Useful for**: Changes with lasting design impact, architecture
  decisions, complex algorithms, root-cause-unknown debugging.
- **Permission boundary**: Full filesystem and network access by default (no
  sandbox): `codex_consult.py` sends `--sandbox danger-full-access` unless the
  caller passes `--sandbox read-only`; `approval_policy` stays `"never"` (the
  `codex exec` default). Callers doing planning/review/analysis should still
  pass an explicit `--sandbox read-only`.
- **Inputs**: Shared orchestration context plus a structured prompt following
  the Prompt Contract
  (`.claude/rules/codex-delegation.md` section "Prompt Contract").
- **Outputs**: Structured response (TL;DR / Analysis / Plan / Patch Strategy /
  Validation / Risks); file patches; validation commands.
- **Model**: Newest model of the Codex plug-in's family `sol` at effort
  `xhigh`, resolved per call from `.claude/skills/codex-system/cli.json`;
  `--top` selects the top family `astra`.
- **Guardrails**: See `.claude/rules/cli-contract.md` section "Guardrails
  (Completion Verification)".

## Tier 3 -- `fable` (Rare Escalation / Final Authority)

- **Scope**: Design arbitration, unblocking stuck problems, final review of
  large changes -- and implementing the resolution when it is faster and safer
  to land the fix than to hand it back down a tier that already failed twice.
- **Selection criteria**: Escalation only -- used when lower tiers are stuck,
  conflicting, or a high-stakes decision requires independent judgment.
  Scarcity is what keeps the signal high; the widened permission does not
  widen the scope.
- **Permission boundary**: Full filesystem access, same as Tier 2. Review
  notes still belong in `.claude/docs/reviews/`, but that is now a convention
  about where judgment is recorded, not a restriction on what can be written.
  A read-only advisor could only ever describe a fix, which meant every
  escalation ended by delegating the resolution back to the tier that had
  already failed at it.
- **Inputs**: Context summary, competing proposals or stuck-state description.
- **Outputs**: Judgment, arbitration decision, review notes, and -- when it
  implements -- a diff subject to the same completion verification as any
  other tier.
- **Model**: Claude `fable-advisor` agent
  (`.claude/agents/fable-advisor.md`).
- **Guardrails**: See `.claude/rules/cli-contract.md` section "Guardrails
  (Completion Verification)". Fable's judgment is not self-certifying: a
  change it lands is verified like any other.

## Fable Differentiation

Multiple review mechanisms exist. Their scopes are distinct:

| Mechanism                        | Scope                                          | Trigger                          |
|----------------------------------|-------------------------------------------------|----------------------------------|
| team-execute Phase 2 review      | Completion review of a team-execute change, dimensions chosen per change | After a team-execute implementation, or `--review-only` |
| `/codex:adversarial-review`      | Code-level design challenge (external plugin)   | On-demand via codex-plugin-cc    |
| **Fable (Tier 3)**               | RARE escalation: arbitration, unblocking, large-change final judgment, and landing the resolution | Manual escalation when stuck or high-stakes |
