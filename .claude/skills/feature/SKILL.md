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

If `PROGRESS.md` exists at the repository root, read it before planning: it
is the rolling summary of the latest 5 checkpoints (`/checkpointing`), with
recent context, in-progress work, and the "将来のアクション" (next actions),
so settled questions are not re-decided. A fresh repo has none.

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

What the scan covers depends on the mode: § Codebase scan coverage in
`references/mode-existing.md` or `references/mode-greenfield.md`.

Scan directly when the affected area is known and small. Delegate to
`general-purpose-opus` (Opus, 1M context) when the scan is a broad sweep — many
modules, or an unfamiliar codebase — whose detail you will not need in your own
context: give it the feature description, the mode's coverage list, and the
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

Otherwise do that analysis yourself. The mode references show where a consult usually fits;
`references/codex-prompts.md` gives its prompt.

#### How to consult

Every consultation goes through `.claude/skills/_shared/codex_consult.py`,
never a raw `codex exec`. The call, its exit codes, and the sandbox choice
are in `references/codex-prompts.md` § How to consult; the prompts this skill
uses are in the same file. Codex starts cold, so include the scan's existing
codebase patterns in every prompt.

### DESIGN.md Update

In both modes, record the feature's architecture decisions in
`.claude/docs/DESIGN.md` before presenting the plan, through the shared writer
(as `design-tracker` does), never by a direct edit; why:
`references/records.md` § Why the shared writer.

Write the typed input JSON to `.claude/logs/design-input-{slug}.json` (slug
from Step 0-b), dry-run `update_design.py`, review the preview, then apply with
`--apply --require-change` and verify `"result": "applied"`. Input schema,
commands, and exit codes: `references/records.md` § DESIGN.md writer.

When a greenfield Architect teammate also writes DESIGN.md, follow the write
order in `references/mode-greenfield.md` § DESIGN.md write order.

### Shared State Update

Append feature context to `.claude/STATE.md` for cross-session persistence,
following `.claude/rules/agent-state.md`. Use the shared writer script for a
deterministic, atomic update; never edit root `AGENTS.md` (only `/start-project` writes it).

Gather Context, Architecture, Decisions (plus Library Constraints, Review
findings, and Integration Points where they exist) into the `state_input` JSON
from Step 0-b, dry-run `append_state_block.py --type feature`, then `--apply`.
Fields, schema, and commands: `references/records.md` § STATE.md writer.

Timing: MODE=greenfield writes this at plan time (Phase 3); MODE=existing may
defer it to post-implementation. Either way it is written exactly once per feature.

### Work Logs (Agent Teams roles)

Every teammate this skill spawns writes its work log to
`.claude/logs/agent-teams/{team-name}/{teammate}.md` per the shared format:
`.claude/skills/_shared/work-log-format.md`. The logs are validated before
Phase 3 and embedded by `/checkpointing`, so a teammate run without one counts
as unfinished.

---

## MODE=existing — Phase 1E SCOPE and Phase 2E DESIGN

Steps and prompts: `references/mode-existing.md`. Outline:

- **1E SCOPE** — run the codebase scan and requirements gathering (common
  protocols), assess the scope (files and LOC, complexity class, integration
  points, risks), then write the Feature Brief to the `brief` path from Step 0-b
  and validate it with `validate_doc.py --contract feature-brief`. The brief's
  `### Complexity Classification` records the class once; Phase 3 reads it
  from there.
- **2E DESIGN** — design an architecture that fits the existing conventions and
  an implementation plan ordered by dependency, check both once against the
  brief (Plan Check), then update DESIGN.md (common protocol).

---

## MODE=greenfield — Phase 1G UNDERSTAND and Phase 2G RESEARCH & DESIGN

Steps, staffing, and team prompts: `references/mode-greenfield.md`. Outline:

- **1G UNDERSTAND** — run the codebase scan and requirements gathering (common
  protocols), then write the Project Brief to the `brief` path and validate it
  with `validate_doc.py --contract feature-brief` before research starts.
- **2G RESEARCH & DESIGN** — produce research findings at the `research` path,
  library docs under `.claude/docs/libraries/`, and design decisions through
  `update_design.py`. Use an Agent Team when research and design inform each
  other, a `general-purpose-opus` research subagent when only the research is
  broad, or do both yourself when both are small. When a team ran, validate its
  work logs with `--contract work-log --expect-files {N}` before Phase 3.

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

In MODE=greenfield, also validate each library doc the research says it
wrote before building its constraints into the plan:
`references/mode-greenfield.md` § Phase 3 library-doc check.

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

Do not present a plan built on a brief or a scan that was never written.
Exit codes: `references/gates.md` § Artifact gate.

### Step 4: Present to User (approval gate)

Present the plan in the format of `references/plan-presentation.md`: mode,
scope analysis, research findings (greenfield), complexity and route,
architecture, implementation plan, file changes, test plan, risks.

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

**1. Quality gates:** `bash .claude/skills/_shared/verify.sh` must exit `0`
(`overall: pass`); `no_gates` is a failure unless the project truly has none.

**2. Diff evidence:** `python3 .claude/skills/_shared/verify_delegation.py
--base {ref} --expect-files {file} --forbid-outside {dir} --label
route-{direct|a|b|c}`. Its `verdict` is always `needs-review`: read the
reported hunks and decide.

Arguments, exit codes, and `gather_diff.py`: `references/completion-verification.md`.

**3. Success Criteria.** Check the result against the brief's
`### Success Criteria` and the plan's test plan.

On a failed check, fix it — or send the specific failure, with its evidence,
back to whoever implemented — and re-run the failing check. If the same failure
survives a second attempt, stop and ask the user.

#### Routes

Steps for each route: `references/implementation-routes.md`.

- **Lead directly** — follow the plan and conventions, write tests, verify with
  `--label route-direct`.
- **Route A (Codex)** — `codex_consult.py --sandbox danger-full-access` with the
  Route A prompt; its summary is input to verification, never its result.
- **Route B** — implement (directly or Route A), run Completion Verification,
  then `/team-execute --review-only` with the `slug`.
- **Route C** — `/team-execute` with the brief path, design, plan, and `slug`;
  close it with Completion Verification.

### Post-Implementation

If the `.claude/STATE.md` block was not written at plan time (existing mode), write
it now per the common protocol.

---

## Output Files

Every artifact this skill writes, its author, and the check that validates
it: `references/output-files.md`.

---

## Tips

- **When Codex adds value**: the cases in "When a consult pays". It is good at fitting new code into existing patterns and spotting integration risks, so give it the scan's patterns; for a localized change in a well-understood area, the round trip costs more than it finds
- **Teams and delegation**: worth it when the work splits into independent threads or needs broad reading you will not need in detail; otherwise one agent holding the whole context does better, and a 1-3 file change is implemented directly
- **Artifacts, not transcripts**: the brief, the scan, the research file and the work logs are files with contracts. If a phase cannot point at a validated file, the phase did not happen
- **Ctrl+T**: Toggle task list display
- **Shift+Up/Down**: Navigate between teammates (when using Agent Teams)
