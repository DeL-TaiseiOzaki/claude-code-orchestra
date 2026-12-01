# Claude Code Orchestra — Root Agent Contract

Every CLI agent loads this file automatically from the repository root, and
Claude Code reads it directly **because no `CLAUDE.md` sits beside it**. It is
the single root contract for both roles. The main-agent sections come first --
mission, routing policy, skill catalog, quality gates -- followed by the
contract for CLI executors such as Codex, Antigravity, Grok, and opencode:
response structure, handoff rules, how to call another CLI as a subagent, and
the completion-verification guardrails. Those cross-CLI invocation rules and
completion guardrails bind the main agent as a caller too. Follow it as
written -- nothing here depends on opening another file first.

**Do not add a `CLAUDE.md`, a `.claude/CLAUDE.md`, or a `CLAUDE.local.md` at or
above the repository root.** Claude Code reads the first one it finds instead of
this file and silently stops loading `AGENTS.md` -- no warning, no error, just a
main agent operating without its contract.

Where to go next, only as the task needs it:

| You are | Read |
|---------|------|
| Any agent needing tier details | [`.claude/rules/tiers.md`](.claude/rules/tiers.md) |
| Any agent needing shared standards | [`.claude/rules/`](.claude/rules/) -- coding, testing, security, delegation |
| Codex | [`.claude/skills/codex-system/SKILL.md`](.claude/skills/codex-system/SKILL.md) -- Codex plug-in: model policy, sandbox, wrapper flags |
| Antigravity | [`.claude/skills/antigravity-system/SKILL.md`](.claude/skills/antigravity-system/SKILL.md) -- Antigravity plug-in: model policy, access modes, limits |

`.claude/` contains the canonical detailed rules and capabilities. Claude Code
is the default main agent; the active main is recorded in
[`.claude/STATE.md`](.claude/STATE.md).
[`.claude/docs/INDEX.md`](.claude/docs/INDEX.md) is the full registry, and
[`.claude/docs/change_main.md`](.claude/docs/change_main.md) changes the main
agent -- read it only when the user asks to change it.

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
- Codex CLI / Tier 2 `sol`: design, planning, complex implementation, and deep
  debugging. Its work must be independently verified.
- Antigravity CLI: Tier 1 peer executor reached through `cli_consult.py`; its
  work is verified like any other delegated run.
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
- Project context: `init`, `design-tracker`, `checkpointing`, `catchup`.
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

- Think and reason in English.
- Write code, identifiers, comments, commands, and technical documents in English.
- Communicate with the user in Japanese.
- Response style (natural Japanese, concise but complete): `.claude/rules/language.md`.

## Native Runtime Boundary

- `.claude/` is the **physical source** for the main agent runtime: `agents/`,
  `skills/`, `rules/`, `hooks/`, `docs/`, `checkpoints/`, `logs/`, `STATE.md`,
  and `settings.json`. `.claude/agents` and `.claude/skills` are real
  directories, never symlinks, so Claude Code's native auto-discovery works
  without an indirection layer.
- `AGENTS.md` at the repository root is the single contract every runtime
  auto-loads, Claude Code included: mission, routing policy, skill catalog and
  quality gates, plus response structure, handoff, cross-CLI subagent
  invocation, and the completion-verification guardrails. It is self-contained
  — nothing in it requires opening another file first — and it is a real file,
  never a symlink. No `CLAUDE.md` may sit beside it, because Claude Code would
  load that instead and never read this contract.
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
  grant unrestricted access by default — matching the CLIs' own configuration
  rather than quietly differing from it — and record what each run edited, so
  a change can be traced back to the subagent that made it. See
  `## Cross-CLI Subagent Invocation` below.

## Required Response Structure

Always respond in the following order.

```markdown
## TL;DR
- Conclusion in 3 lines or fewer

## Analysis
- Problem decomposition, assumptions, constraints

## Plan
1. Implementation step
2. Implementation step

## Patch Strategy
- Which files to change and what to change in each

## Validation
- Tests/verification commands to run

## Risks
- Impact of failure and mitigation strategies
```

## Handoff Rules

- Return procedures that are directly executable as-is
- Compress key points needed for decision-making, not lengthy raw data
- Separate unverified items as TODOs
- State assumptions before implementing ambiguous requirements
- Prefer incremental, minimal diffs for large changes
- Include a migration plan whenever compatibility may break

## Cross-CLI Subagent Invocation

Any CLI agent can drive any other as a subagent through its non-interactive
(headless) mode. Every runtime resolves to the same canonical capabilities
under `.claude/`, so a delegated call inherits the same mission, routing,
and guardrails regardless of which CLI runs it.

**Always call a peer CLI through its shared wrapper — never shell out to the
CLI directly.** A hand-written invocation reintroduces four failure modes the
wrappers exist to remove: an open stdin blocks on EOF (observed as multi-minute
hangs in background shells), redirected-away stderr makes a crashed CLI look
like an empty answer, a prompt containing quotes breaks the shell command, and
a stalled call has no deadline.

| Callee | Invocation | Notes |
|--------|-----------|-------|
| Claude Code | `python3 .claude/skills/_shared/cli_consult.py --cli claude --prompt-file <path>` | Wraps `claude -p --output-format json`; returns the envelope's `result` as the response and its `session_id` for chaining via `--resume` |
| Codex | `python3 .claude/skills/_shared/codex_consult.py --prompt-file <path>` | Wraps `codex exec`; sandbox modes and `--config` overrides are validated there. Flags and exit codes: `.claude/skills/codex-system/SKILL.md` |
| Antigravity | `python3 .claude/skills/_shared/cli_consult.py --cli antigravity --prompt-file <path>` | Wraps `agy -p` with `--output-format json`; a `status` other than `SUCCESS` fails the call and refused actions are reported as `denied_actions`. Details: `.claude/skills/antigravity-system/SKILL.md` |

Both wrappers share one contract: prompt via `--prompt-file`/`--prompt-stdin`
as a single argv element (no shell), stdin closed, a timeout, stdout and stderr
captured under `.claude/logs/<cli>/`, and exactly one JSON object on stdout
(`ok`, `exit_code`, `response_file`, `response_head`, `error`, …) with exit
codes `0` ok / `1` bad args / `2` CLI not on PATH / `3` failed or timed out.

Rules:

- **Access is unrestricted by default, stated explicitly, and restricted by
  opt-in.** The wrapper default matches what each CLI grants when run by hand
  (Codex: `--sandbox danger-full-access`), so the access an agent has does not
  depend on which path reached it. A wrapper stricter than the CLI a caller
  would have run by hand made the two disagree, invisibly at the call site.

  The flag is still always sent explicitly, so what was granted is readable in
  the command rather than inherited from a config file, and it can never be
  widened *or narrowed* by a passthrough argument:

  | Callee | Default (unrestricted) | Read-only opt-in |
  |--------|------------------------|------------------|
  | Claude Code | `--permission-mode bypassPermissions` | `cli_consult.py --read-only` → `--permission-mode plan` |
  | Codex | `codex_consult.py` default `--sandbox danger-full-access` | `--sandbox read-only` (or `workspace-write` for a middle ground) |
  | Antigravity | no `--mode` flag: the CLI's own default mode | `cli_consult.py --read-only` → `--mode plan`; plan mode is a policy, not a sandbox, so any recorded edit fails the call |

  Planning, design, and review consultations should still pass the read-only
  opt-in where the callee supports it. Unrestricted is the default because it
  is the truth about the environment, not because every call needs it.

- **Every run records what it edited.** Because the default is unrestricted,
  the question that matters is no longer "what was it allowed to touch?" but
  "what did it touch?". Both wrappers bracket the call with
  `.claude/skills/_shared/edit_provenance.py` and report an `edits` object
  naming the files the callee created, changed, or deleted — including files
  it committed — alongside `caller` and `label`. Pass `--caller <your agent
  name>` (or export `ORCHESTRA_CALLER`) so the log answers *which subagent*
  made a change, not only *which CLI*. Work already uncommitted in the tree
  when the call starts is excluded, so it is never misattributed to the
  callee.

- Never pin a model version. The plug-in wrappers resolve the newest model of
  the profile's family at its effort on every call (Codex `sol` at `xhigh`,
  Antigravity `neon` at `high`); `--top` selects the top family (Codex `astra`,
  Antigravity `carbon`). `--model` is an explicit per-call override only.
- Bound the call: keep the wrapper's timeout, and cap agentic turns for
  long-running peers where the callee supports it (e.g.
  `--cli-arg --max-turns --cli-arg 8` for Claude Code). With no sandbox in the
  way, the turn cap and the timeout are what bound a run that goes wrong.
- The caller MUST independently verify the callee's result per the Guardrails
  below — a delegated CLI is never trusted on its self-report. This applies in
  both directions: a Codex main agent verifies a `claude -p` result exactly as a
  Claude main agent verifies a `codex exec` result.
- Every wrapper call is appended to `.claude/logs/cli-tools.jsonl` by the
  `log-cli-tools.py` hook, so any runtime can read what was delegated, what
  came back, and which files it changed (`caller`, `label`, `access`, `edits`).
  A direct `codex exec` is logged too, but with all four of those fields
  `null` — the missing provenance is the reason the wrapper is mandated.
- Prefer the project's own delegation skills (`codex-system`,
  `general-purpose-opus`) over an ad-hoc wrapper call when one already covers
  the task.

## Internal Context References

Refer to the following as needed:

- `.claude/docs/DESIGN.md`
- `.claude/docs/research/`
- `.claude/rules/`
- `.claude/skills/`
- `.claude/logs/cli-tools.jsonl`

## Guardrails (Completion Verification)

Applies to any long-duration executor (Tier 2 `sol` and above). Because
`approval_policy` is `"never"` and the wrappers default to unrestricted
access, verification is the *only* control on a delegated run — nothing stops
the edit, so everything depends on catching it afterwards. The `edits` object
in the wrapper's own payload tells you which files to look at; the guardrails
below tell you what to look for in them.

### (a) Independent Verification of Completion Reports

The caller MUST run the acceptance checks from the original prompt AND inspect
the delegated run's diff for:
- Unapproved deletions (files or significant code blocks removed without
  justification in the prompt).
- Stub or placeholder completions (e.g. `pass`, `TODO`, `NotImplementedError`
  left where real logic was requested).
- Out-of-scope changes (files modified that were not mentioned in the task).

Collecting that evidence is mechanical, so it is scripted — reading these three
paragraphs and doing it by hand is exactly what gets skipped when the run looks
successful:

```bash
python3 .claude/skills/_shared/verify_delegation.py \
  --base HEAD --expect-files src/a.py --forbid-outside src --forbid-outside tests \
  --label implement
```

`--base` is the ref the delegated work started from (default `HEAD`, i.e.
uncommitted work); `--expect-files PATH` (repeatable) names a path the task was
supposed to change; `--forbid-outside PATH` (repeatable) restricts the change to
those paths. The full diff — uncommitted and untracked work included — is written
under `.claude/logs/delegation/` and named by `diff_file`.

The payload reports `deletions`, `placeholders`, `weakened_tests`,
`out_of_scope_files` and `missing_expected_files`, plus `changed_files`,
`untracked_files`, `unreadable_files`, `scope_empty`, `findings_total`,
`actionable_total` and `expectations_violated`. Exit codes: `0` nothing
actionable and no violated expectation · `1` bad arguments or an unresolvable
`--base` · `2` an actionable finding (`placeholders`, `weakened_tests`) or a
violated expectation · `3` git failed or the diff could not be written.

**Deletions do not drive the exit code.** Any removed non-blank line counts as
one, so a real diff almost always has some; letting them decide the exit status
made `2` the routine outcome, and a check that fails routinely teaches callers
that its failure is noise — a worse state than the unverified delegation it
replaced. Deletions are reported in full in every payload and are covered by
`verdict`, not by the exit code.

**Exit `0` is not an accept.** `verdict` is `needs-review` on every path and
there is deliberately no `clean` branch: the pattern list is heuristic, a
legitimate test deletion exists, and only the agent that wrote the prompt knows
what the task authorised. `ok` reports whether *collection* succeeded. The
`not_automated` field names what no heuristic detects — hard-coded return values
substituted for real logic (b3 below) — instead of pretending full coverage. Read
the diff and decide.

### (b) Cheating Detection

Reject completion if any of the following are detected:
- b1: Tests were deleted, skipped (`@pytest.mark.skip`), or weakened (assertions
  removed or loosened) to make the suite pass. → `weakened_tests`
- b2: Exceptions silently swallowed (bare `except: pass` or equivalent) to hide
  failures. → `placeholders`
- b3: Hardcoded return values substituted for real implementation logic. → not
  detected by any script; the reviewer's own judgment on the diff, which is why
  the script never accepts.

### (c) False Completion Response Protocol

When verification fails:
1. Report the specific failure(s) with evidence.
2. Re-delegate ONCE with the original prompt plus failure context appended.
3. If the second attempt also fails verification, halt and require explicit
   user approval before proceeding.
