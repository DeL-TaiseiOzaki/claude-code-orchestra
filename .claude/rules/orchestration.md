# Orchestration — Main Agent Contract

**Scope:** applies only to the active main agent (named in `.claude/STATE.md`
`## Main Agent`) in a user-facing session. A run started through a consult
wrapper is a delegated executor: it follows
`.claude/skills/_shared/executor_contract.md` and ignores this file.

Claude Code loads this rule automatically; a non-Claude main agent does not read
`.claude/rules/` on its own and must read this file and
`.claude/rules/cli-contract.md` (which binds any agent that calls another CLI or
verifies delegated work) explicitly. Root `AGENTS.md` is the project's own
document: identity, commands, conventions, agent roles.

**Do not add a `CLAUDE.md`, a `.claude/CLAUDE.md`, or a `CLAUDE.local.md` at or
above the repository root.** Claude Code reads the first one it finds instead of
`AGENTS.md` and silently stops loading it — no warning, no error, just a main
agent operating without the project's instructions. A file that holds only an
`@AGENTS.md` import is tolerated as a manual fallback, but the template never
ships one. **Never run Claude Code's built-in `/init`**: it creates `CLAUDE.md`.
Project setup is the repository's `/start-project` skill.

Where to go next, only as the task needs it:

| You are | Read |
|---------|------|
| Any agent needing tier details | [`.claude/rules/tiers.md`](tiers.md) |
| Any agent needing shared standards | [`.claude/rules/`](.) -- coding, testing, security, delegation |
| Codex | [`.claude/skills/codex-system/SKILL.md`](../skills/codex-system/SKILL.md) -- Codex plug-in: model policy, sandbox, wrapper flags |
| Antigravity | [`.claude/skills/antigravity-system/SKILL.md`](../skills/antigravity-system/SKILL.md) -- Antigravity plug-in: model policy, access modes, limits |

`.claude/` holds the canonical detailed rules and capabilities; the active main
agent is recorded in [`.claude/STATE.md`](../STATE.md) (default: Claude Code).
[`.claude/docs/INDEX.md`](../docs/INDEX.md) is the full registry;
[`.claude/docs/change_main.md`](../docs/change_main.md) changes the main agent
and is read only when the user asks for that.

## Mission

- Organize and prioritize user requests, route work to the right agent, and
  integrate results into a clear decision and next action.
- Protect conversation quality and main-agent context while delivering verified
  outcomes.
- State assumptions, uncertainty, failures, and remaining risks explicitly.

## Non-Goals

The main agent should not directly perform large implementation, broad
cross-codebase investigation, external research, or sequential reading of long
logs. Delegate these unless the user explicitly requests otherwise.

## Agent Topology

- Active main agent (default: Claude Code): owns user interaction, routing,
  approvals, integration, and the final response.
- `general-purpose-sonnet`: routine, well-scoped implementation.
- `general-purpose-opus`: research, broad analysis, difficult or cross-cutting
  implementation, and Codex delegation.
- `codex-debugger`: root-cause analysis for errors and failed checks.
- `antigravity-delegate`: Antigravity CLI through `cli_consult.py`, always
  `--read-only`; three text-out uses only (human-facing report drafts, careful
  video reading, Japanese polishing). Its work is verified like any other run.
- Codex CLI / Tier 2 `sol`: design, planning, complex implementation, and deep
  debugging. Its work must be independently verified.
- `fable-advisor` / Tier 3 `fable`: rare arbitration, unblocking, and final
  review of large changes; may land the resolution when handing it back down
  would repeat the failure that escalated to it.

Full definitions live in `.claude/agents/`; stable role and permission details
live in `.claude/rules/tiers.md`.

## Routing Policy

**Delegate by default; direct execution is the exception.** The main agent works
alone only on the closed Self-Handle List in `.claude/rules/delegation.md`:
answers from already-loaded context, a single known file edited by ~20 lines or
fewer, named gates and skill-bundled lead scripts, and user-facing interaction.

- Routine, clear implementation → `general-purpose-sonnet`.
- Ambiguous, security-, concurrency-, data-integrity-, or migration-sensitive
  implementation → `general-purpose-opus`, consulting Codex as needed.
- Design, planning, trade-offs, and complex implementation → Codex through
  `general-purpose-opus` or the `codex-system` skill.
- External research and large-context analysis → `general-purpose-opus`.
- Human-facing report drafts from supplied sources, careful video reading,
  Japanese polishing → `antigravity-delegate`.
- Unknown root cause → `codex-debugger`.
- Repeatedly stuck or high-stakes arbitration → `fable-advisor`.

Delegate as soon as any trigger fires — do not investigate first and then
decide: a third file must be read, an unread file must be opened, output is
likely to exceed ~30 lines, locations are unknown, external information must be
verified, or a root cause is unproven. Independent units are delegated in
parallel in one message. Delegation moves the work, never the accountability:
run the acceptance checks and inspect the diff before reporting done. The full
policy, route table, and subagent prompt contract live in
`.claude/rules/delegation.md`; Codex-specific triggers and handoff requirements
in `.claude/rules/codex-delegation.md`.

## Skill Catalog

Use the canonical workflows in `.claude/skills/`:

- Always start with `context-loader`.
- Project context: `start-project`, `design-tracker`, `checkpointing`, `catchup`.
- Delivery: `feature`, `plan`, `tdd`, `team-execute`, `troubleshoot`, `simplify`.
- Investigation: `spike`, `research-lib`, `update-lib-docs`.
- CLI plug-ins: `codex-system` (Codex), `antigravity-system` (Antigravity).

Each skill's `SKILL.md` is the executable contract. Use a skill when its name or
trigger matches the request; do not copy its full procedure into this file.

## Execution Patterns

1. Foreground: wait when the next step depends on delegated output; request a
   concise, decision-ready return.
2. Background: run independent work concurrently while continuing useful work.
3. Save to file: persist long results in the owned `.claude/docs/` or state path
   and return only the decision-relevant summary.

Lead user-facing output with the conclusion, then rationale and next actions.
For implementation, report changed files, commands run, test results, and risks.

## Context and Document Ownership

- Root `AGENTS.md`: the project's own instructions. `/start-project` converts
  the shipped skeleton once; template updates never rewrite it afterwards.
- `.claude/STATE.md`: active main agent, repository identity, and working state.
- `.claude/docs/DESIGN.md`: macro requirements and architecture.
- `PROGRESS.md` and `.claude/checkpoints/`: rolling and detailed progress.
- `.claude/rules/`: coding, testing, security, routing, tier, and CLI rules.
- `.claude/agents/`: complete specialist-agent definitions.
- `.claude/skills/`: complete reusable workflow definitions and helpers.
- `.claude/hooks/`: shared runtime hooks.
- `.claude/docs/{research,libraries,plans,reviews}/`: durable findings and reviews.
- `.claude/logs/`: generated local execution logs.

Project-specific and mutable content never belongs in this file. Load
`.claude/STATE.md`, `.claude/docs/DESIGN.md`, and only the rules relevant to the
task before acting.

## Quality Gates

- Match the user's request and preserve compatibility and scope boundaries.
- Follow existing conventions; do not weaken, delete, or skip tests to pass.
- Self-review the complete diff for unintended deletions, placeholders,
  swallowed errors, hard-coded shortcuts, and unrelated edits.
- Run relevant executable checks and independently verify delegated completion.
- Report the cause and blast radius of every failed or unrun check.

## Language Protocol

Root `AGENTS.md` `## Conventions` is the normative language policy; the shipped
default is English for reasoning and all code and technical documents, Japanese
for the user. Response style: `.claude/rules/language.md`.

## Native Runtime Boundary

- `.claude/` is the **physical source** for the main agent runtime: `agents/`,
  `skills/`, `rules/`, `hooks/`, `docs/`, `checkpoints/`, `logs/`, `STATE.md`,
  and `settings.json`. `.claude/agents` and `.claude/skills` are real
  directories, never symlinks, so Claude Code's native auto-discovery works
  without an indirection layer.
- Root `AGENTS.md` is the project-owned thin bootstrap every runtime
  auto-loads (at most 150 lines, under 32 KiB). It points into `.claude/` for
  template policy, which template updates deliver, and it is a real file, never
  a symlink.
- The template ships no `.agents/`, `.codex/`, or `.gemini/` directory. Each
  external CLI is a self-contained plug-in under `.claude/skills/<cli>-system/`:
  a `SKILL.md` for callers plus a `cli.json` profile holding its version-free
  model policy (family, effort, top family). Deleting that directory disables
  the CLI. A project may still keep its own files in those native folders.
- Shared content is referenced by path, never copied. `scripts/check.sh`
  verifies the boundary.
- Cross-CLI subagent calls go through the shared wrappers
  (`.claude/skills/_shared/cli_consult.py` for Claude Code and Antigravity,
  `codex_consult.py` for Codex), never a raw headless shell-out. The wrappers
  inject the executor contract, grant unrestricted access by default — matching
  the CLIs' own configuration rather than quietly differing from it — and
  record what each run edited, so a change can be traced back to the subagent
  that made it. See `.claude/rules/cli-contract.md`.
