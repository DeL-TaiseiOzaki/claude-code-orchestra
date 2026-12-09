---
name: feature
description: |
  Plan and implement a feature end to end: a validated brief, DESIGN.md and
  STATE.md records, a user-approved plan, then an implementation closed by
  quality gates and diff evidence. MODE=existing adds to an established
  codebase; MODE=greenfield is a large or new feature that needs external
  research first. Replaces /add-feature and /start-feature (both trigger
  phrases apply).
metadata:
  short-description: Feature planning and implementation with existing/greenfield modes
---

# Feature

**One entry point for feature work, two modes:**

- **MODE=existing** (old `/add-feature` path): the feature goes into an
  **established** codebase whose conventions are already known. No external
  research; the existing patterns are the design input.
- **MODE=greenfield** (old `/start-feature` path): a **large or new** feature
  that needs external research before it can be designed.

Both modes converge on a shared Phase 3: the user approves the plan, then the
feature is implemented by whichever route fits the work. The feature is done
when the brief's Success Criteria hold, the quality gates pass, and the diff
matches the approved plan.

```
/feature <feature description>
    | Mode determination (ask when ambiguous)
    ├─ MODE=existing   : Phase 1E SCOPE      -> Phase 2E DESIGN
    └─ MODE=greenfield : Phase 1G UNDERSTAND -> Phase 2G RESEARCH & DESIGN
    | Phase 3 (shared): PLAN, APPROVE & IMPLEMENT
    |   route fits the work: lead directly / Codex / /team-execute
    |   every route ends with Completion Verification
```

---

## Mode Determination

Decide the MODE first: it selects which phases run. Signals:

| Signal | MODE=existing | MODE=greenfield |
|--------|---------------|-----------------|
| Codebase state | Established, conventions known | New area, or conventions absent |
| External research needed | No — existing patterns are the design input | Yes — libraries/tools/reference architectures must be researched |
| Feature size | Localized addition | Large, multi-module, or project kickoff |
| Design input | Codebase scan (plus Codex where a consult pays) | External research plus codebase scan |

Picking the wrong path is the costliest mistake in this skill, so when the
signals are mixed, ask via `AskUserQuestion` rather than guess:

```yaml
question: "Which feature mode applies?"
multiSelect: false
options:
  - label: "existing"
    description: "Add to an established codebase; conventions known; no external research (old /add-feature)."
  - label: "greenfield"
    description: "Large/new feature; needs external research before design (old /start-feature)."
```

## When NOT to Use

- Bug diagnosis where root cause is unclear → `/troubleshoot`
- Executing an already-approved implementation plan → `/team-execute`
- Feasibility unknown / go-no-go decision needed first → `/spike`
- Truly trivial changes (single function, <10 LOC) → edit directly, skip this skill

Full skill routing: `.claude/rules/orchestration.md` section "Routing Policy".

---

## Common Protocols (both modes)

### Step 0: Read PROGRESS.md

If `PROGRESS.md` exists at the repository root, read it before planning. It is
the rolling summary of the latest 5 checkpoints (maintained by
`/checkpointing`) and carries the most recent session context, in-progress
work, and the "将来のアクション" (next actions) from prior sessions; it keeps
the new feature grounded in what already happened and avoids re-deciding
settled questions. A fresh repo has none.

### Step 0-b: Resolve the Workspace

Resolve this feature's paths before writing any artifact. The title becomes
file and directory names, so give it a short English descriptor of the feature
— not the user's raw wording, which the Language Protocol keeps out of paths:

```bash
python3 .claude/skills/_shared/workspace.py \
  --skill feature --title "<short English title>" --create
```

The JSON on stdout carries `slug`, `team_name`, and `paths` (`brief`,
`codebase_scan`, `research`, `state_input`, `team_dir`). Take every `{slug}` /
`{team-name}` / output path in this skill — and the `/team-execute` handoff in
Route C — verbatim from this JSON; never re-derive one by hand, because two
independently hand-derived slugs are exactly how cross-phase artifacts drift
out of sync.

### Requirements Gathering

Clarify with the user whatever the request leaves open among: the purpose,
the expected behavior from the user's perspective, scope (include / exclude),
technical preferences or constraints, the success criteria — they become the
brief's `### Success Criteria` and the feature's completion check — and, in
greenfield, the form the result should take.

### Codebase Scan

Both modes need the affected area's existing patterns, interfaces, and
dependencies. Whoever does the scan writes the findings to the `codebase_scan`
path from Step 0-b (`.claude/docs/research/feature-{slug}-codebase.md`):
Phase 3's `workspace.py --verify` gate requires that file, and Codex prompts and
teammates read it instead of a retelling.

What the scan covers:

- MODE=existing (affected area): the modules and files the feature touches and
  their patterns; interfaces and contracts it must conform to; code, test, and
  import conventions; dependencies in both directions (what the affected code
  uses, what consumes it); shared utilities or base classes to reuse.
- MODE=greenfield (comprehensive): directory structure, key modules and their
  responsibilities, conventions, dependencies and tech stack, test structure.

Scan directly when the affected area is known and small. Delegate to
`general-purpose-opus` (Opus, 1M context) when the scan is a broad sweep — many
modules, or an unfamiliar codebase — whose detail you will not need in your own
context: give it the feature description, the coverage list above, and the
`codebase_scan` path to save to, ask for 5-7 key findings back, and supplement
them with targeted reads of specific files.

### Codex Consult Protocol

#### When a consult pays

A consult is a full round trip: Codex reads the context again, and its answer
still has to be checked. It is worth that when:

- the design is cross-cutting or security-sensitive (auth, input validation,
  crypto, permissions, concurrency);
- the change introduces or reshapes a seam other code depends on (new module,
  shared/core code, public interface);
- you are genuinely unsure of the scope, the approach, or the step order;
- the user asked for Codex.

Otherwise do that analysis yourself. The phases below show where a consult
usually fits and give its prompt.

#### How to consult

Every Codex consultation goes through the shared wrapper instead of a raw
`codex exec` call, so a crashed CLI is never silently mistaken for an empty
answer. Write the prompt body to a file under the workspace
(`.claude/logs/codex/prompt-{label}.md`, beside where the wrapper writes
the response), then invoke. The wrapper creates its log directory only *after*
it reads the prompt file, so create the directory first — otherwise the heredoc
write fails in a fresh clone and the consult reads nothing (or a stale prompt
from a previous label):

```bash
mkdir -p .claude/logs/codex
# write the prompt body to .claude/logs/codex/prompt-{label}.md, then:
python3 .claude/skills/_shared/codex_consult.py \
  --prompt-file .claude/logs/codex/prompt-{label}.md --label {label} --sandbox read-only
```

Read the answer from the JSON output's `response_file` path. Exit codes: `0`
the call succeeded — read `response_file`; `1` bad args; `2` codex CLI not on
PATH; `3` codex exited non-zero or timed out — inspect `error` and
`stderr_file` before retrying or continuing without it. Installation and
version checks: the codex-system skill.

Sandbox: `read-only` for analysis, design, and review consults; a Codex
implementation in Phase 3 uses `--sandbox danger-full-access` instead — called
out again at that call site.

Prompts below show only the prompt body (Objective / Context / Constraints /
Output format) — that is the file content for `--prompt-file`. Codex starts
cold, so include the existing codebase patterns from the scan in every prompt;
they are its most important input.

### DESIGN.md Update

In both modes, record the feature's architecture decisions in
`.claude/docs/DESIGN.md` (the macro 要件定義書) before presenting the plan,
through the shared writer — as `design-tracker` does — rather than a direct
edit. DESIGN.md is user-owned and, when a greenfield Architect teammate runs,
has two writers (the Architect in Phase 2G and the lead in Phase 3); a hand
edit loses the atomic replace and the concurrent-modification guard, and one
writer silently overwrites the other.

Write the typed input JSON to `.claude/logs/design-input-{slug}.json` (slug from
Step 0-b, so two features cannot collide on one input file):

```json
{
  "decisions": [
    {"decision": "{design decision}", "rationale": "{why}", "alternatives": "{what was rejected}"}
  ],
  "tech_choices": [
    {"area": "{area}", "technology": "{library or tool}", "rationale": "{why}", "alternatives": "{rejected}"}
  ],
  "section_updates": [
    {"heading": "## アーキテクチャ (Architecture)", "content": "- {integration point}: {how the feature connects}"}
  ]
}
```

Table rows go through their typed key — `decisions`, `requirements`, `nfr`,
`tech_choices`, `agent_roles` — which places the row in the right table and
escapes `|` in every cell. Hand-writing a table row as `section_updates`
content is refused. Use `section_updates` only for prose sections
(Architecture overview, Constraints, TODO / Open Questions).

Run the dry-run, review the preview, then apply:

```bash
python3 .claude/skills/_shared/update_design.py \
  --input .claude/logs/design-input-{slug}.json
# Review the preview file path in the JSON output, then:
python3 .claude/skills/_shared/update_design.py \
  --input .claude/logs/design-input-{slug}.json --apply --require-change
```

Verify `"ok": true` and `"result": "applied"`. `--require-change` makes a
`no-op` result (every row a duplicate, or an empty payload) exit `2`, so this
step can never report "recorded" for a run that wrote nothing. Exit `1` is a
bad input schema; exit `2` DESIGN.md is missing or structurally invalid (run
`/start-project`) or the run was a no-op; exit `3` DESIGN.md changed under you
(concurrent modification) or the write failed — re-read DESIGN.md, drop what the
other writer already recorded, and re-run the dry-run before applying again.

Ordering when a greenfield Architect teammate runs: it writes its design
decisions during Phase 2G through this same script; the lead writes only after
**all** teammates have finished (Phase 3 Step 3), and records only what the
Architect did not.

### Shared State Update

Append feature context to `.claude/STATE.md` for cross-session persistence,
following `.claude/rules/agent-state.md`. Use the shared writer script for a
deterministic, atomic update; never edit root `AGENTS.md` (only `/start-project` writes it).

**Gather these fields** from the planning phases:

- **Context**: Goal (1-2 sentences), Key files (new/modified), Dependencies, Complexity (SIMPLE / MODERATE / COMPLEX)
- **Architecture**: Key design decisions
- **Library Constraints** (greenfield) and **Review findings** (when a Codex review ran)
- **Integration Points** and **Decisions** with rationale

**Write the input JSON** to the `state_input` path from Step 0-b
(`.claude/logs/state-input-{slug}.json`):

```json
{
  "title": "{feature name}",
  "sections": [
    {"heading": "Context", "content": "- Goal: ...\n- Key files: ...\n- Dependencies: ...\n- Complexity: MODERATE"},
    {"heading": "Architecture", "content": "- {decisions}"},
    {"heading": "Decisions", "content": "- {Decision 1}: {rationale}"}
  ]
}
```

**Run dry-run**, review the preview, then apply:

```bash
python3 .claude/skills/_shared/append_state_block.py \
  --type feature --input .claude/logs/state-input-{slug}.json
# Review the preview file path in the JSON output, then:
python3 .claude/skills/_shared/append_state_block.py \
  --type feature --input .claude/logs/state-input-{slug}.json --apply
```

Verify `"ok": true` and `"progress_tracker_preserved": true` in the output.
Exit code 2 means the state structure is invalid; stop before writing.

Timing: MODE=greenfield writes this at plan time (Phase 3); MODE=existing may
defer it to post-implementation. Either way it is written exactly once per feature.

### Work Logs (Agent Teams roles)

Every teammate this skill spawns writes its work log to
`.claude/logs/agent-teams/{team-name}/{teammate}.md` per the shared format:
`.claude/skills/_shared/work-log-format.md`. The logs are validated before
Phase 3 and embedded by `/checkpointing`, so a teammate run without one counts
as unfinished.

---

## MODE=existing — Phase 1E: SCOPE

**Goal:** know which files change, how the feature connects to existing code,
how large the change is, and what could break — recorded in a validated Feature
Brief.

Run the codebase scan (common protocol, MODE=existing list) and clarify
requirements with the user (common protocol). Then assess the scope along the
constraints of the prompt below — files and LOC, complexity class, integration
points, risks.

### Codex Scope & Impact Analysis (when a consult pays)

Consult when the scope itself is uncertain or the integration is cross-cutting.
Via the Codex consult protocol:

```
Objective: Analyze the scope and impact of adding this feature to the existing codebase.
Context:
- Feature: {feature description}
- Affected modules: {from the codebase scan}
- Existing patterns: {from the codebase scan}
- Dependencies: {from the codebase scan}
Constraints:
- Assess how many files need to change and estimate LOC
- Classify complexity: SIMPLE (1-3 files, <50 LOC), MODERATE (3-5 files), COMPLEX (5+ files)
- Identify integration points where the feature connects to existing code
- Flag risks: breaking changes, performance concerns, test coverage gaps
Output format:
## Scope Assessment
## Complexity Classification (SIMPLE / MODERATE / COMPLEX)
## Integration Points
## Affected Files (with change type: new / modify)
## Risks and Concerns
## Recommended Approach
```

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

Exit `0` every required section is present (the MODE=existing / MODE=greenfield
variant is auto-detected from the headings); `1` bad args or the file is
unreadable — most often it was never written; `2` a required section is missing,
listed in `sections_missing`. Do not continue to Phase 2E on a non-zero exit.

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
the constraints the prompts below give Codex. Consult Codex for the
architecture, the plan, or both when "When a consult pays" applies.

### Codex Architecture Design (when a consult pays)

```
Objective: Design the architecture for adding this feature to the existing codebase.
Context:
- Feature Brief: contents of .claude/docs/research/feature-{slug}-brief.md (from Phase 1E)
- Existing patterns: {conventions from codebase scan}
- Integration points: {from the scope assessment}
Constraints:
- Follow existing codebase conventions exactly (naming, structure, patterns)
- Minimize changes to existing code (prefer extension over modification)
- Maintain backward compatibility
- Design for testability
Output format:
## Architecture Design
## Module Structure (new files and modifications)
## Interface Design (function signatures, class APIs)
## Data Flow
## Error Handling Strategy
## Test Strategy
```

### Codex Implementation Plan (when a consult pays)

```
Objective: Create a step-by-step implementation plan for this feature.
Context:
- Feature Brief: contents of .claude/docs/research/feature-{slug}-brief.md (from Phase 1E)
- Architecture Design: {from the design step}
- Complexity: {SIMPLE / MODERATE / COMPLEX}
Constraints:
- Order steps by dependency (what must be built first)
- Each step should be independently testable
- Include test writing as explicit steps (TDD where possible)
- Keep individual steps small and focused
Output format:
## Implementation Steps (ordered by dependency)
## File Changes (per step: file path, change type, description)
## Test Plan (per step: what to test)
## Dependencies Between Steps
## Estimated Effort per Step
```

### Plan Check (once, before Phase 3)

Check the finished design and plan against the brief, with the constraints of
the prompt below as the checklist and the brief's Success Criteria as the
target. This one review replaces checks after each step. For a large or risky
change, offer it to Codex as an independent review:

```
Objective: Validate this implementation plan for completeness, correctness, and risk.
Context:
- Feature Brief: contents of .claude/docs/research/feature-{slug}-brief.md
- Architecture Design: {from the design step}
- Implementation Plan: {from the plan step}
- Existing codebase patterns: {from Phase 1E}
Constraints:
- Check for missing edge cases or error handling
- Verify the plan maintains backward compatibility
- Ensure test coverage is adequate
- Identify potential integration issues
- Check that the plan follows existing conventions
Output format:
## Validation Result (PASS / NEEDS_REVISION)
## Missing Coverage
## Backward Compatibility Check
## Convention Compliance
## Integration Risks
## Additional Test Cases Recommended
## Revised Steps (if NEEDS_REVISION)
```

On NEEDS_REVISION, fix the specific findings in the plan. Consult again only if
a fix changed the design; findings you can confirm yourself do not need another
round trip.

Then update DESIGN.md (common protocol) and continue to Phase 3.

---

## MODE=greenfield — Phase 1G: UNDERSTAND

Run the codebase scan (common protocol, MODE=greenfield list) and gather
requirements from the user (common protocol).

### Create Project Brief

Combine codebase understanding + requirements into a Project Brief following the
MODE=greenfield template in `references/brief-templates.md`, and **write it to
the `brief` path from Step 0-b** (`.claude/docs/research/feature-{slug}-brief.md`).

Validate it before research or design starts — work that begins from a
truncated brief researches the wrong thing, and nothing downstream would notice:

```bash
python3 .claude/skills/_shared/validate_doc.py \
  --contract feature-brief --file .claude/docs/research/feature-{slug}-brief.md
```

Exit `0` every required section is present (variant auto-detected); `1` bad args
or unreadable/never written; `2` a required section is missing, listed in
`sections_missing`.

Anyone who works from the brief — a research subagent or teammates — receives
its **path** and reads the file, so everyone works from the same bytes.

---

## MODE=greenfield — Phase 2G: RESEARCH & DESIGN

**Goal:** the external facts the design depends on (library usage, constraints,
pitfalls, reference architectures) and an architecture plus implementation plan
built on them.

These outputs are required whoever produces them:

- research findings → the `research` path from Step 0-b
  (`.claude/docs/research/{slug}.md`); Phase 3's verify gate requires it;
- library docs → `.claude/docs/libraries/{library}.md`, validated in Phase 3;
- design decisions → DESIGN.md through `update_design.py` (common protocol).

### Staffing the phase

- Research and design both substantial, and able to inform each other while
  they run (findings change the design; the design raises new research
  questions) → an Agent Team with bidirectional communication, set up below.
- Research broad but the design straightforward → delegate the research to
  `general-purpose-opus` with the brief path, and design yourself.
- Both small → do both yourself.

A team pays because teammates talk to each other directly (a Researcher's
finding about a connection-pool limit changes the Architect's design, whose new
question goes straight back to the Researcher); without that, every "the design
needs one more fact" is a full round trip through the lead.

### Team Setup (example roles)

Researcher and Architect below are example roles that fit the common case.
Divide the team by the context each part needs; whatever the roles, give every
teammate the brief path and the work-log requirement, and give any teammate
that writes DESIGN.md the writer instructions.

```
Create an agent team for project planning: {feature}

Spawn two teammates:

1. **Researcher** — Uses WebSearch/WebFetch for external research (Opus 1M context)
   Prompt: "You are the Researcher for project: {feature}.

   Your job: Research external information needed for this project.

   Project Brief: read .claude/docs/research/feature-{slug}-brief.md

   Tasks:
   1. Research libraries and tools: usage patterns, constraints, best practices
   2. Find latest documentation and API specifications
   3. Identify common pitfalls and anti-patterns
   4. Look for similar implementations and reference architectures

   Save all findings to the `research` path from Step 0-b (.claude/docs/research/{slug}.md).
   Save library docs to .claude/docs/libraries/{library}.md

   Communicate with Architect teammate:
   - Share findings that affect design decisions
   - Respond to Architect's research requests
   - Flag constraints that limit implementation options

   Work log (the lead validates it before Phase 3):
   When all your tasks are complete, write your work log to
   .claude/logs/agent-teams/{team-name}/researcher.md per the shared format:
   .claude/skills/_shared/work-log-format.md
   Role-specific sections (between Tasks Completed and Communication):
   ## Sources Consulted
   - {URL or source}: {what was found}
   ## Key Findings
   - {finding}: {relevance to project}
   "

2. **Architect** — Designs the architecture and implementation plan
   Prompt: "You are the Architect for project: {feature}.

   Your job: Design the architecture and create the implementation plan.

   Project Brief: read .claude/docs/research/feature-{slug}-brief.md

   Tasks:
   1. Design architecture (modules, interfaces, data flow)
   2. Select patterns (considering existing codebase conventions)
   3. Create step-by-step implementation plan with dependencies
   4. Identify risks and mitigation strategies

   Consult Codex when the design is cross-cutting or security-sensitive,
   reshapes a seam other code depends on, or you are unsure of the approach:
   Write the question to .claude/logs/codex/prompt-<topic>.md, then:
   python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-<topic>.md --label <topic> --sandbox read-only
   Read the answer from the JSON output's response_file.

   Record architecture decisions in .claude/docs/DESIGN.md through the shared
   writer — never by editing the file. The lead writes the same document in
   Phase 3, so a direct edit is a lost update:
   write the typed JSON to .claude/logs/design-input-{slug}-architect.json
   (keys: decisions / tech_choices / agent_roles / section_updates — table rows
   only through their typed key), then:
   python3 .claude/skills/_shared/update_design.py --input .claude/logs/design-input-{slug}-architect.json
   # review the preview path in the JSON output, then:
   python3 .claude/skills/_shared/update_design.py --input .claude/logs/design-input-{slug}-architect.json --apply --require-change
   Verify "ok": true and "result": "applied". Exit 2 = invalid structure or a
   no-op; exit 3 = DESIGN.md changed concurrently — re-read it and redo the
   dry-run before applying. Report an exit 2 or 3 in your work log.

   Communicate with Researcher teammate:
   - Request specific library/tool research
   - Share design constraints that need validation
   - Adjust design based on Researcher's findings

   Work log (the lead validates it before Phase 3):
   When all your tasks are complete, write your work log to
   .claude/logs/agent-teams/{team-name}/architect.md per the shared format:
   .claude/skills/_shared/work-log-format.md
   Role-specific sections (between Tasks Completed and Communication):
   ## Design Decisions
   - {decision}: {rationale}
   ## Codex Consultations
   - {question asked to Codex}: {key insight from response}
   "

Wait for both teammates to complete their tasks.
```

### Verify the Team Run (before Phase 3, when a team ran)

Each teammate was told to write a work log; a teammate that died mid-task, or
wrote a log missing `Issues Encountered`, is otherwise indistinguishable from
success — and Phase 3 would then synthesize from an incomplete run:

```bash
python3 .claude/skills/_shared/validate_doc.py \
  --contract work-log --dir .claude/logs/agent-teams/{team-name}/ --expect-files 2
```

`--expect-files` is the number of teammates spawned (2 for Researcher +
Architect). Gate on `files_failed == 0`. Exit `0` every log exists and satisfies
the contract; `1` bad args or the team directory does not exist; `2` a required
section is missing (see `results[].sections_missing`) **or** the directory does
not hold exactly that many logs — `--expect-files` is what makes "no teammate
wrote a log" distinguishable from "all logs valid". Do not proceed on a non-zero
exit: find out what the missing teammate did or did not do first.

---

## Phase 3 (shared): PLAN, APPROVE & IMPLEMENT

**Both modes converge here: synthesize, get user approval, implement, verify.**

### Step 1: Synthesize Results

- MODE=existing: the Feature Brief at `.claude/docs/research/feature-{slug}-brief.md`
  (including its recorded Complexity Classification) + the Phase 2E design and
  plan (with Codex outputs, where consulted).
- MODE=greenfield: read `.claude/docs/research/{slug}.md` (research findings),
  `.claude/docs/libraries/{library}.md` (library docs), `.claude/docs/DESIGN.md`
  (design decisions).

In MODE=greenfield, validate each library doc the research says it wrote (a
Researcher's work log lists them), before its constraints are built into the
plan:

```bash
python3 .claude/skills/_shared/validate_doc.py \
  --contract lib-doc --file .claude/docs/libraries/{library}.md
```

Exit `0` the doc has its sections and its `> **Last Updated**:` /
`> **Version Checked**:` metadata; `1` the file is missing — the research
claimed a doc it never wrote; `2` a required section or metadata line is missing
(`sections_missing` / `metadata_missing`). Validate one file per doc: running
`--dir .claude/docs/libraries/` also checks every pre-existing doc in the
repository, which is a different question from "did this feature's research
produce usable docs". Research that recorded external library constraints in
prose only, with no doc at all, is a finding — say so rather than silently
proceeding.

### Step 2: Create Task List

Create the task list with TodoWrite, broken down and ordered per
`references/task-patterns.md`; mark which tasks are independent, since that is
what decides whether `/team-execute` has anything to parallelize.

### Step 3: Update DESIGN.md and Shared State

Per the common protocols above (DESIGN.md Update / Shared State Update).

Gate Phase 3 on the artifacts this phase actually consumes, before presenting
the plan. MODE=existing:

```bash
python3 .claude/skills/_shared/workspace.py --skill feature --slug {slug} --verify
```

MODE=greenfield consumes the `research` artifact as well, and that key is not
required by default — so name it explicitly, otherwise the gate verifies the
scan and stays blind to the file Step 1 just read:

```bash
python3 .claude/skills/_shared/workspace.py --skill feature --slug {slug} \
  --verify --require research
```

Exit 0 means every required artifact (`brief`, `codebase_scan`, plus each
`--require` key) exists and is non-empty; exit 1 is bad args or an unknown
`--require` key; exit 2 means one is missing or effectively empty — read
`verify.missing` in the JSON. Do not present a plan built on a brief or a scan
that was never written.

### Step 4: Present to User (approval gate)

```markdown
## Feature Plan: {feature}

### Mode
{existing / greenfield} — {1-line rationale}

### Codebase / Scope Analysis
{Key findings from Phase 1 — 3-5 bullet points}

### Research Findings (greenfield)
{Key findings — 3-5 bullet points; library constraints and recommendations}

### Complexity
- Classification: {SIMPLE / MODERATE / COMPLEX}
- Implementation route: {lead direct / Codex / team-execute}
- Extra review: {none / team-execute --review-only}

### Architecture Design
{Architecture overview}
{Key design decisions with rationale}

### Implementation Plan ({N} steps) — Codex review: {PASS / not run}
1. {Step 1}: {description}
2. {Step 2}: {description}
...

### File Changes Summary
| File | Change Type | Description |
|------|------------|-------------|
| {file} | {new/modify} | {what changes} |

### Test Plan
- {Test 1}: {what it verifies}

### Risks and Mitigations
- {Risk}: {mitigation}

---
Shall we proceed with this plan?
```

Do not implement until the user approves the plan.

### Step 5: Implement

Take the classification from the brief's `### Complexity Classification`
section — read it from `.claude/docs/research/feature-{slug}-brief.md` rather
than re-deciding it here, so the route matches what the user approved.
Greenfield features usually classify as COMPLEX. The classification describes
the work; it does not require delegation:

| Classification | Typical route |
|----------------|---------------|
| SIMPLE (1-3 files, <50 LOC) | Lead implements directly |
| MODERATE (3-5 files) | Lead implements, or Codex (Route A); add `/team-execute --review-only` (Route B) when the change is risky enough to want independent parallel review |
| COMPLEX (5+ files) | `/team-execute` (Route C) when the plan splits by file ownership into independent pieces; otherwise the lead or Codex implements in dependency order |

Hand the implementation to Codex when it is large and well specified enough to
run while you do other work, or when the user asked for Codex. A plan that is a
single dependency chain gains nothing from a team.

#### Completion Verification (every route)

Whoever wrote the code — you, Codex, or teammates — the route closes with the
same checks: two executable ones, then the Success Criteria. A summary from
Codex or a teammate is input to them, not a result
(`.claude/rules/cli-contract.md` Guardrails). A result already recorded on the
same unchanged tree (for example by `/team-execute`) counts; a gate does not
need to run twice.

**1. Quality gates:**

```bash
bash .claude/skills/_shared/verify.sh
```

Read the JSON: `overall` is `pass` / `fail` / `no_gates`. Exit `0` means
`overall: pass`. **Exit `2` means a gate failed, or no gate could run at all** —
inspect `log_file` and `tools`; `no_gates` is a failure by default because an
implementation must not be declarable done with zero checks executed. If the
project genuinely has no configured gates, re-run with `--allow-no-gates`,
verify manually with the project's own commands, and say so in the report.
Exit `1` bad arguments, `3` the log could not be written.

**2. Diff evidence:**

```bash
python3 .claude/skills/_shared/verify_delegation.py \
  --base {ref the implementation started from} \
  --expect-files {file the plan said would change} \
  --forbid-outside {directory the plan scoped the change to} \
  --label route-{direct|a|b|c}
```

`--expect-files` and `--forbid-outside` each take a **repo-relative path** and
are repeatable: name the files the approved plan named, and the directories it
scoped the change to. `--base` defaults to `HEAD`, which is what an
implementation that left the tree dirty needs.

Read `deletions`, `placeholders`, `weakened_tests`, and `out_of_scope_files`.
`verdict` is **always** `needs-review`: the script collects evidence and never
accepts a run on your behalf, so read the reported hunks and decide.
Exit `0` nothing actionable and no violated expectation — deletions alone land
here, reported but not actionable on their own, and exit `0` is still not an
accept, so read the diff; `1` bad args or a `--base` that does not resolve;
`2` an actionable finding (`placeholders`, `weakened_tests`) or a violated
expectation (a missing expected file, an out-of-scope file, an empty scope);
`3` git failed or the diff could not be written.

Use `.claude/skills/_shared/gather_diff.py --base {ref}` when you want the full
patch to read: `scope_empty: true` with exit `2` means the implementation
changed nothing at all — a failed implementation, not a clean one.

**3. Success Criteria.** Check the result against the brief's
`### Success Criteria` and the plan's test plan.

On a failed check, fix it — or send the specific failure, with its evidence,
back to whoever implemented — and re-run the failing check. If the same failure
survives a second attempt, stop and ask the user.

#### Lead implements directly

Follow the approved plan and existing conventions, write tests for the new
functionality, then run Completion Verification (`--label route-direct`).

#### Route A: Codex implementation

Write the prompt body below to
`.claude/logs/codex/prompt-route-a-implement.md`, then invoke with write access:

```bash
python3 .claude/skills/_shared/codex_consult.py \
  --prompt-file .claude/logs/codex/prompt-route-a-implement.md \
  --label route-a-implement --sandbox danger-full-access
```

```
Objective: Implement this feature following the approved plan.
Context:
- Feature Brief: contents of .claude/docs/research/feature-{slug}-brief.md
- Architecture Design: {from Phase 2}
- Implementation Plan: {from Phase 2}
- Existing conventions: {from Phase 1 codebase scan}
Constraints:
- Follow the implementation plan steps exactly
- Follow existing codebase conventions (naming, structure, patterns)
- Write tests for all new functionality
- Keep changes minimal and focused
Relevant files:
- {list of files to create/modify}
Acceptance checks:
- All new tests pass
- Existing tests still pass
- Code follows existing conventions
Output format:
## Changes Made
## Tests Written
## Validation Results
## Remaining Risks
```

Read the implementation summary from the JSON output's `response_file` — as
input to the verification, never as its result. Then run Completion
Verification.

#### Route B: implementation + parallel review

1. **Implement** — directly or with Codex (same prompt and
   `--sandbox danger-full-access` as Route A).
2. **Run Completion Verification** — record `verify.sh`'s `overall` and the
   `verify_delegation.py` payload before moving on, so the review starts from
   known gate results on this tree.
3. **Hand off to `/team-execute --review-only`** for parallel review (security,
   quality, test coverage), passing the `slug` from Step 0-b.

```
After implementation and Completion Verification:
/team-execute --review-only   <- Parallel review from multiple perspectives
```

#### Route C: Team Execute

```
/team-execute   <- Phase 1: parallel implementation, Phase 2: parallel review
```

Hand `/team-execute` the brief path (`.claude/docs/research/feature-{slug}-brief.md`),
the Architecture Design and Implementation Plan from Phase 2, and the `slug`
resolved in Step 0-b — `/team-execute` reuses the slug verbatim, so its research
and design artifacts resolve to the same files this skill wrote. Its work logs
land in `.claude/logs/agent-teams/team-execute-{slug}/`, deliberately separate
from this skill's `feature-{slug}/` team directory: the slug is shared, the team
directory is per-skill. Do not look for Phase 2G logs under the team-execute
directory.

When `/team-execute` returns, close the route with Completion Verification:
its review phase is a teammate's report on teammates' work, so the gates, the
diff evidence against the plan's file list, and the Success Criteria are what
close the route.

### Post-Implementation

If the `.claude/STATE.md` block was not written at plan time (existing mode), write
it now per the common protocol.

---

## Output Files

Paths below are resolved once by `workspace.py` in Step 0-b (see `paths` in
its JSON) rather than hardcoded here.

| File | Author | Purpose |
|------|--------|---------|
| `.claude/docs/research/feature-{slug}-brief.md` | Lead | Feature / Project Brief — validated with `--contract feature-brief` |
| `.claude/docs/research/feature-{slug}-codebase.md` | Lead or Opus subagent | Codebase scan — required by `workspace.py --verify` |
| `.claude/docs/research/{slug}.md` (greenfield) | Researcher, subagent, or lead | External research findings |
| `.claude/docs/libraries/{lib}.md` (greenfield) | Researcher, subagent, or lead | Library documentation |
| `.claude/docs/DESIGN.md` (updated) | Lead / Architect | Architecture decisions |
| `.claude/STATE.md` (updated) | Lead | Cross-session feature context |
| `.claude/logs/agent-teams/feature-{slug}/*.md` (when a team ran) | Teammates | Work logs — validated with `--contract work-log --expect-files {N}` |
| Task list (internal) | Lead | Implementation tracking |
| Implementation files | Lead / Codex / Agent Teams | The feature itself |
| Test files | Lead / Codex / Agent Teams | Tests for the feature |

---

## Tips

- **When Codex adds value**: the cases in "When a consult pays". It is good at fitting new code into existing patterns and spotting integration risks, so give it the scan's patterns; for a localized change in a well-understood area, the round trip costs more than it finds
- **Teams and delegation**: worth it when the work splits into independent threads or needs broad reading you will not need in detail; otherwise one agent holding the whole context does better, and a 1-3 file change is implemented directly
- **Artifacts, not transcripts**: the brief, the scan, the research file and the work logs are files with contracts. If a phase cannot point at a validated file, the phase did not happen
- **Ctrl+T**: Toggle task list display
- **Shift+Up/Down**: Navigate between teammates (when using Agent Teams)
