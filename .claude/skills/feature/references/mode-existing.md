# Feature: MODE=existing phases

Read by `/feature` (`../SKILL.md`) when MODE=existing. "Common protocol", "Step 0-b", and "When a consult pays" are sections of `../SKILL.md`; other `references/` paths are relative to the skill directory.

## MODE=existing — Phase 1E: SCOPE

**Goal:** know which files change, how the feature connects to existing code,
how large the change is, and what could break — recorded in a validated Feature
Brief.

Run the codebase scan (common protocol, MODE=existing list) and clarify
requirements with the user (common protocol). Then assess the scope along the
constraints of the Scope & Impact Analysis prompt in `references/codex-prompts.md` — files and LOC, complexity class, integration
points, risks.

### Codex Scope & Impact Analysis (when a consult pays)

Consult when the scope itself is uncertain or the integration is cross-cutting.
Via the Codex consult protocol:

Prompt: `references/codex-prompts.md` § Scope & Impact Analysis.

### Create Feature Brief

Combine user requirements + codebase scan + scope assessment into a Feature
Brief following the MODE=existing template in `references/brief-templates.md`,
and **write it to the `brief` path from Step 0-b**
(`.claude/docs/research/feature-{slug}-brief.md`).

The brief is the primary cross-phase artifact: it feeds the Phase 2E design and
any Codex prompts, Phase 3, a Route A implementation prompt, and the
`/team-execute` handoff. Every downstream step reads the file, because
interpolating it from conversation context is how a half-filled brief reaches
later prompts undetected.

Validate it before leaving this phase:

```bash
python3 .claude/skills/_shared/validate_doc.py \
  --contract feature-brief --file .claude/docs/research/feature-{slug}-brief.md
```

Do not continue to Phase 2E on a non-zero exit. Exit codes:
`references/gates.md` § Feature brief.

The `### Complexity Classification` section is where the decided classification
is **recorded once**. Phase 3's presentation and route selection read it from
this file rather than re-typing it, so a MODERATE assessment cannot be presented
and then routed as SIMPLE. The scope assessment (yours, or Codex's when
consulted) decides the classification; only its propagation is mechanical.

---

## MODE=existing — Phase 2E: DESIGN

**Goal:** an architecture that fits the existing codebase and an implementation
plan ordered by dependency, checked once against the brief before Phase 3.

For a localized change in a well-understood area, design and plan yourself, to
the constraints the prompts in `references/codex-prompts.md` give Codex. Consult Codex for the
architecture, the plan, or both when "When a consult pays" applies.

### Codex Architecture Design (when a consult pays)

Prompt: `references/codex-prompts.md` § Architecture Design.

### Codex Implementation Plan (when a consult pays)

Prompt: `references/codex-prompts.md` § Implementation Plan.

### Plan Check (once, before Phase 3)

Check the finished design and plan against the brief, with the constraints of
the Plan Check prompt in `references/codex-prompts.md` as the checklist and the brief's Success Criteria as the
target. This one review replaces checks after each step. For a large or risky
change, offer it to Codex as an independent review:

Prompt: `references/codex-prompts.md` § Plan Check.

On NEEDS_REVISION, fix the specific findings in the plan. Consult again only if
a fix changed the design; findings you can confirm yourself do not need another
round trip.

Then update DESIGN.md (common protocol) and continue to Phase 3.

---

## Codebase scan coverage

- MODE=existing (affected area): the modules and files the feature touches and
  their patterns; interfaces and contracts it must conform to; code, test, and
  import conventions; dependencies in both directions (what the affected code
  uses, what consumes it); shared utilities or base classes to reuse.
