# Codex Delegation Rule

Codex CLI is the peer for planning, design, and complex implementation. This
rule says when Codex specifically adds value; whether to hand work off at all
is `.claude/rules/delegation.md`, and installation, model policy, and version
checks are in the codex-system skill.

## Two Roles of Codex

### 1. Planning & Design

- Architecture design, module structure
- Implementation planning (step decomposition, dependency ordering)
- Trade-off evaluation, technology selection
- Code review (quality and correctness analysis)

### 2. Complex Code Implementation

- Complex algorithms, optimization
- Debugging with unknown root causes
- Advanced refactoring
- Multi-step implementation tasks

## When Codex Adds Value

A consult is a full round trip: Codex reads the context again and its answer
must still be checked. It pays when a second, independent model is likely to
catch what the main agent would miss, or to do a large piece of work in
parallel:

- A design or architecture decision with lasting consequences, or a new seam
  other code will depend on (module boundary, shared/core code, public
  interface), where an independent review is worth the wait.
- A security-sensitive change (auth, input validation, crypto, permissions) or
  concurrent/asynchronous code, where failures are non-local.
- A diagnosis that has stalled: the root cause is still unproven after the main
  agent's own investigation, or two fix attempts have failed.
- A large, well-specified implementation that can run while the main agent
  does other work.
- The user asks for Codex, or for a comparison of approaches.

Work without Codex when:

- The edit is small and its location and effect are known (typos, one-file
  fixes).
- The task simply follows explicit user instructions.
- The work is a git operation, a test run, or lint.
- **Routine, well-scoped implementation** → do it directly or use `general-purpose-sonnet`
- **Difficult implementation** (ambiguous architecture, cross-cutting invariants,
  security/concurrency/data-integrity risk, or repeated failure) → `general-purpose-opus`
- **Codebase analysis** → `general-purpose-opus` (Opus 1M context)
- **External information retrieval / web research** → `general-purpose-opus` (WebSearch/WebFetch)
- **Report drafting from supplied sources, video content reading, Japanese prose polishing** → `antigravity-delegate` (any code, design, debugging, or review aspect still goes to Codex)

## Prompt Contract

1. Objective (single sentence)
2. Constraints (style, limits, forbidden approaches)
3. Relevant files (explicit paths)
4. Acceptance checks (commands)
5. Output format (structured markdown sections)

Detailed templates: `@.claude/docs/CODEX_HANDOFF_PLAYBOOK.md`

## How to Consult

Exec syntax, subagent/direct patterns, implementation calls, and the sandbox-modes table: see the **codex-system skill** (`.claude/skills/codex-system/SKILL.md`) — this rule covers only *when* to delegate.

## Codex Plugin for Claude Code (codex-plugin-cc)

Plugin slash commands (`/codex:review`, `/codex:rescue`, job management) and plugin-vs-CLI guidance: see the codex-system skill.

## Sol Guardrails

A Codex (Sol-tier) run has full access and no approval step, so its completion
report is checked before it is trusted:

1. **Run acceptance checks** -- execute every validation command from the
   original prompt contract and confirm they pass.
2. **Inspect the diff** -- review `git diff --stat` / `git diff` for:
   - Unapproved deletions (files or significant code removed without
     justification).
   - Out-of-scope changes (files modified that were not part of the task).
   - Stub or placeholder completions (`pass`, `TODO`, `NotImplementedError`
     left where real logic was requested).
3. **Watch for cheating patterns** -- reject completion if:
   - Tests were deleted, skipped (`@pytest.mark.skip`), or weakened
     (assertions removed/loosened) to make the suite pass.
   - Exceptions silently swallowed (bare `except: pass` or equivalent).
   - Hardcoded return values substituted for real implementation logic.

**On failure**: report the specific failure(s) with evidence to the user,
then re-delegate at most once with the original prompt plus failure context.
If the second attempt also fails, halt and ask the user how to proceed.

Canonical definition: `.claude/rules/cli-contract.md` section "Guardrails
(Completion Verification)".

## Language Protocol

Ask Codex in English and read its answer in English. The user-facing report
follows `AGENTS.md` `## Conventions` for language and
`.claude/rules/language.md` `## Response Style` for how that reply reads.
