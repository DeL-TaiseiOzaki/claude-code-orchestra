---
name: plan-doc
description: Write an implementation plan for a feature or task to .claude/docs/plans/{slug}.md, checked against the plan-doc contract and approved by the user, ready to hand to /team-execute. Use when the user wants only a written plan before coding; /feature produces its own plan as part of scoping, design, and implementation.
disable-model-invocation: true
---

# Create Implementation Plan

Create an implementation plan for $ARGUMENTS.

**A plan is a file, not a transcript.** A plan that lives only in the
conversation cannot be handed to `/team-execute`, cannot survive a
`/checkpointing` compaction, and cannot be re-read next session. The plan is
done when it is written to its resolved path, passes the gates in step 5, and
the user has approved it.

## Planning Process

### 0. Resolve the Workspace

Resolve this plan's slug and output path before writing anything. The title
becomes the file name, so give it a short English descriptor — not the user's
raw wording, which the Language Protocol keeps out of paths:

```bash
python3 .claude/skills/_shared/workspace.py \
  --skill plan-doc --title "<short English title>" --create
```

The JSON on stdout carries `slug` and `paths.plan_doc`
(`.claude/docs/plans/{slug}.md`). Take every `{slug}` and output path below —
and the `/team-execute` handoff in step 6 — verbatim from this JSON; never
re-derive one by hand, because two hand-derived slugs are how a plan and its
executor's work logs drift apart. Exit codes: `0` resolved (and created); `1`
bad arguments.

If `.claude/docs/plans/{slug}.md` already exists, the plan is a revision of that
document — read it first and say so, rather than silently overwriting it.

### 1. Requirements

Establish the purpose, the scope (in and out), and the constraints (technical,
time, dependencies). Ask the user about what the request leaves genuinely open
rather than assuming; an item that stays unresolved belongs in
`### Open Questions`, not in a guessed step.

### 2. Current State Investigation

The plan's `### Scope` and `### Risks & Considerations` come from the code as
it is: related existing code, the files that will change and why, patterns to
reuse, test coverage of the affected area, and invariants the change must not
break. A Scope that names no concrete file paths is a plan written without
reading the code.

Read the code directly when the affected area is known and small. Delegate to
`general-purpose-opus` when the investigation is a broad sweep whose detail the
plan will not need, or splits into independent areas that can be read in
parallel. Give it the purpose and the five points above, ask for file:line
evidence for every claim and for the file paths themselves rather than a
summary of them, and tell it to read only — no implementation.

### 3. Break Down Implementation Steps

Decompose the change into steps ordered by dependency, each independently
testable with a named verification, high-risk and high-uncertainty steps first.
Keep steps small and do not over-detail work that will be re-decided during
implementation.

A Codex consult is worth the round trip when the design is cross-cutting or
security-sensitive, the change reshapes a seam other code depends on (module
boundary, shared/core code, public interface), you are genuinely unsure of the
approach or the order, or the user asked for Codex. Otherwise decompose the
steps yourself.

When you consult, write the prompt body to a file, then invoke the shared
wrapper (the wrapper does not create its log directory before it reads the
prompt, so create it first):

```bash
mkdir -p .claude/logs/codex
# write the prompt body to .claude/logs/codex/prompt-plan-{slug}-steps.md, then:
python3 .claude/skills/_shared/codex_consult.py \
  --prompt-file .claude/logs/codex/prompt-plan-{slug}-steps.md \
  --label plan-{slug}-steps --sandbox read-only
```

Prompt body:

```
Objective: Decompose this change into an ordered, independently testable implementation plan.
Context:
- Purpose: {purpose from step 1}
- Scope in / out: {from step 1}
- Constraints: {from step 1}
- Current state: {findings from step 2, with file paths}
Constraints:
- Order steps by dependency (what must exist before what)
- Each step is independently testable; name its verification
- Put high-risk and high-uncertainty steps first
- Keep steps small; do not over-detail work that will be re-decided during implementation
Output format:
## Implementation Steps (ordered by dependency)
## Verification per Step
## Risks and Mitigations
## Open Questions
```

Read the answer from the JSON output's `response_file`. Exit codes: `0` the call
succeeded — read `response_file`; `1` bad args; `2` codex CLI not on PATH; `3`
codex exited non-zero or timed out — inspect `error` and `stderr_file` before
retrying or continuing without it. Codex proposes a decomposition; deciding
which steps are the right steps stays yours.

### 4. Output Format

Write the plan to the `plan_doc` path from step 0 (`.claude/docs/plans/{slug}.md`)
using this shape. The five `###` sections are the `plan-doc` document contract —
renaming or dropping one is a validation failure in step 5:

```markdown
## Implementation Plan: {Title}

### Purpose
{1-2 sentences}

### Scope
- New files: {list}
- Modified files: {list}
- Dependencies: {list}

### Implementation Steps

#### Step 1: {Title}
- [ ] {Specific task}
- [ ] {Specific task}
**Verification**: {Completion criteria for this step}

#### Step 2: {Title}
...

### Risks & Considerations
- {Potential issues and mitigations}

### Open Questions
- {Items to clarify before implementation}
```

### 5. Completion Gates

The four gates check different things, and none substitutes for another: the
shape gate proves the document has its sections, never that the plan is good.

**Gate 1 — shape.** The document contract:

```bash
python3 .claude/skills/_shared/validate_doc.py \
  --contract plan-doc --file .claude/docs/plans/{slug}.md
```

Exit `0` the required sections are present; `1` bad args or the file is
unreadable; `2` a required section is missing — read `sections_missing` in the
JSON and add the section.

**Gate 2 — the artifact exists and is not empty:**

```bash
python3 .claude/skills/_shared/workspace.py --skill plan-doc --slug {slug} --verify
```

Exit `0` the plan document exists and is non-empty; exit `2` it is missing or
effectively empty — the plan was never written, so do not report a plan.

**Gate 3 — adequacy.** Read the finished plan against its purpose, with the
constraints of the prompt below as the checklist: do the steps achieve the
purpose inside the scope, and would each step's verification catch its failure?
For a large or risky plan, offer that review to Codex as an independent check:
write the body below to `.claude/logs/codex/prompt-plan-{slug}-validate.md` and
consult with `--sandbox read-only`:

```
Objective: Validate this implementation plan for completeness, correctness, and risk.
Context:
- Purpose and scope: {from step 1}
- Current state: {findings from step 2}
- Implementation plan: contents of .claude/docs/plans/{slug}.md
Constraints:
- Check for missing edge cases or error handling
- Verify the step order is actually dependency-correct
- Ensure each step's stated verification would really detect a failure
- Identify integration risks and convention violations
- Check that nothing in Open Questions is in fact a blocker disguised as a question
Output format:
## Validation Result (PASS / NEEDS_REVISION)
## Missing Coverage
## Ordering Problems
## Integration Risks
## Revised Steps (if NEEDS_REVISION)
```

On `NEEDS_REVISION`, revise the document for the specific findings and re-run
Gate 1. Consult again only if the revision changed the approach, not to
re-confirm fixes you can check yourself.

**Gate 4 — user approval.** Present the plan (path included) and ask before any
implementation starts. No script can decide that a plan is good enough to build.

### 6. Handoff

Report the resolved path so the next skill can consume it (append
`— Codex review: PASS` to the first line when a Codex review ran):

```text
Plan written to .claude/docs/plans/{slug}.md (slug: {slug})
Next: /team-execute with slug {slug}
```

`/team-execute` resolves its own workspace from that same `slug` and reads the
plan from `.claude/docs/plans/{slug}.md`. Hand over the path and the slug; do not
paste the plan back into the conversation as the source of truth, and do not
invoke another skill from here — this is a handoff the user makes.

## Notes

- Plan at actionable granularity and adjust details during implementation.
- Deciding the steps, the risks, and what belongs in Open Questions is
  judgment and stays prose; only the artifact's path, shape, and gates are
  mechanical.
