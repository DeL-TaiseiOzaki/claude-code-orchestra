# Delegation Rule

This rule is tool-neutral. It says when handing work to another agent pays and
how to hand it over. `.claude/rules/codex-delegation.md` covers when Codex
specifically adds value; `.claude/rules/tiers.md` defines the tiers.

## When Delegation Pays

The main agent decides whether to delegate, and may investigate and implement
directly. A delegate starts cold: it re-reads what it needs and returns a
summary that loses detail, so a hand-off pays only when it buys something the
main agent cannot get as cheaply itself:

- **Independent pieces that can run in parallel** — separate modules with clean
  interfaces, research paths that do not depend on each other, implementation
  next to test authoring.
- **Reading whose detail the main agent will not need** — a codebase-wide
  sweep, external research, long logs. The delegate keeps that reading out of
  the main conversation and returns the finding plus a path to the full output.
- **An independent perspective** — a second model's review of a risky design,
  or a fresh look at a diagnosis that has stalled.
- **A capability the main agent lacks** — media it cannot read, a peer CLI the
  user asked for.

Work directly when the task is small or sequential, when the context is already
loaded, or when writing the brief would take longer than the work. Size each
delegated piece so it repays the delegate's start-up reading, and divide work by
the context each piece needs, not by a fixed roster of roles.

## Route Selection

Routes available when a hand-off pays:

| Work | Route |
|------|-------|
| Well-scoped implementation with clear acceptance criteria | `general-purpose-sonnet` |
| Ambiguous, cross-cutting, security / concurrency / data-integrity / migration-sensitive implementation | `general-purpose-opus` |
| Codebase-wide investigation, large-context analysis, external research | `general-purpose-opus` |
| A failure whose root cause resists direct investigation | `codex-debugger` |
| An independent design, plan, or code review; complex algorithms | Codex (`codex-system` skill / `.claude/skills/_shared/codex_consult.py`) |
| Human-facing report drafts from supplied sources, careful reading of video files (media Claude cannot read), Japanese prose polishing / proofreading | `antigravity-delegate` (Antigravity CLI, read-only via `cli_consult.py --cli antigravity --read-only`) |
| Repeated failure, conflicting proposals, final review of a large change | `fable-advisor` (rare) |

When a delegated result comes back wrong because the task was harder than the
route assumed, send it to a stronger route with the failure evidence rather
than repeating the same prompt on the same tier.

### Antigravity boundaries

Antigravity is a Tier 1 peer-CLI executor with exactly three routed uses and
no others. Every routed call is read-only: plan mode plus session deny rules
that block file writes, shell commands, MCP, and URL fetch or execution. The
deliverable comes back as text and the caller applies it.

- Antigravity drafts human-facing reports from a source set the caller
  supplies, reads supplied video files, and polishes existing Japanese prose.
  It does not research missing facts, design software, review code, or write
  the final reply to the user.
- Research, source discovery, and large-context synthesis remain
  `general-purpose-opus` work; Antigravity drafts a report only after the
  source set is supplied.
- Any code, architecture, planning, debugging, or review aspect routes to
  Codex even when the subject is a report, Japanese text, or a video.
- The main agent verifies and integrates Antigravity output and alone writes
  the final Japanese reply.
- Images and PDFs are read by Claude directly.

## Parallel Work

Independent delegated units can be launched in one message so they run
concurrently; units that depend on an earlier result wait for it.

## Subagent Prompt Contract

A delegate knows only what the brief tells it. Give it:

1. **Objective** — one sentence, the decision or change the result must enable.
2. **Scope** — what is in, what is out, what must not be touched.
3. **Inputs** — file paths (not quoted contents), plus the rules it should load.
4. **Completion criteria** — the commands or observable results that show the
   work is done.
5. **Output shape** — the sections the reply should have.
6. **Long output** — where to write long logs or findings (`.claude/docs/…` or
   `.claude/logs/…`), returning the path and a short summary.

## Checking Delegated Results

Delegation transfers the work, not the accountability. Before reporting a
delegated result as done, run its completion criteria yourself and read the
diff for out-of-scope edits, deletions, and placeholders
(`.claude/skills/_shared/verify_delegation.py` collects that evidence). Weakened
or skipped tests, swallowed exceptions, and hardcoded return values are
rejections, not completions (`.claude/rules/cli-contract.md` section
"Guardrails (Completion Verification)"). Send a specific failure back once; if
the retry also fails, stop and ask the user.

Do not delegate a decision that is the user's to make.
