---
name: spike
description: |
  Answer a technical feasibility question or design uncertainty within a time budget the user agrees to, and produce a decision document: GO / NO-GO / INCONCLUSIVE, scored against stated success criteria, from research alone or a throwaway prototype. Use before /feature when feasibility or a material trade-off is unresolved; it does not produce an implementation plan.
metadata:
  short-description: Time-boxed feasibility investigation that ends in a go/no-go decision document
---

# Spike

A spike answers one decision question with evidence, inside an agreed time
budget, and ends in a **decision document** -- not an implementation plan.
After a GO, the user continues with `/feature` (existing or greenfield mode).

```
/spike <question or hypothesis>    <- This skill (investigation & decision)
    | After GO decision
/feature                            <- Implementation planning
    | After approval
/team-execute                      <- Parallel implementation + review
```

Use it while feasibility or a material trade-off is still open: adopting a
library or protocol, an architecture choice, a performance hypothesis, the cost
of a migration, whether an external API fits the use case. Use something else
for:

- Bug diagnosis → `/troubleshoot`
- A known feature to implement → `/feature`
- A simple library lookup → research it directly
- Code review → `/team-execute --review-only`

Full skill routing: `.claude/rules/orchestration.md` section "Routing Policy".

| Mode | What it means | Fits |
|------|---------------|------|
| **RESEARCH-ONLY** | No code. Analysis from docs, examples, and the codebase. | Library evaluation, architecture questions, migration risk |
| **PROTOTYPE** | Small throwaway code that tests one technical question. Not production code. | Performance hypothesis, API integration, compatibility testing |

## Done When

- `{paths.report}` follows `references/report-template.md` and passes the
  Phase 3 validation and `--verify` gate.
- Every success criterion from the brief has evidence, or is marked unmet, and
  the verdict follows from that evaluation. INCONCLUSIVE with the missing
  evidence named is a valid result; a GO the evidence does not support is not.
- The user has seen the verdict and the recommended next step.

Stop investigating when the evidence settles the verdict or the time budget
runs out, whichever comes first. A hard blocker found early settles the
question: go straight to Phase 3 rather than finishing the other sub-questions.

## When Codex Adds Value

The lead (or the teammate that owns a thread) does the framing, analysis, and
evaluation itself. A Codex consult is a full round trip -- Codex re-reads the
context and its answer still has to be checked -- so it pays only when an
independent model is likely to catch what you would miss:

- the verdict hinges on a technical judgment you cannot settle from the code
  and sources in hand;
- an architecture question has lasting consequences (a new seam, shared core
  code, a data model) and an independent review is worth the wait;
- a wrong GO would be expensive -- an irreversible adoption, a migration, a
  large build;
- the user asked for Codex, or for a comparison of alternatives.

Write the prompt to a file, then invoke the wrapper. Analysis consults pass
`--sandbox read-only`; only the Phase 2 prototype run writes.

`.claude/skills/_shared/codex_consult.py` exits 0 when Codex answered normally, 2 if the Codex CLI is not installed, 3 if Codex failed or timed out -- check the JSON `ok` field and read `response_file` for the answer (`error`/`stderr_file` explain a failure). Every Codex consultation in this skill follows this same write-prompt-then-invoke pattern. Exit 2 or 3 does not block the spike: do that analysis yourself and note that the consult did not run. Flags, sandbox modes, and the CLI version note are in the codex-system skill.

---

## Phase 1: Frame

### Step 0: Resolve Workspace

Resolve this spike's deterministic workspace once. The title becomes file and directory names, so give it a short English descriptor of the question -- not the user's raw wording, which the Language Protocol keeps out of paths:

```bash
python3 .claude/skills/_shared/workspace.py --skill spike --title "{short English title}" --create
```

This prints one JSON object: `slug`, `team_name`, and `paths` (`brief`, `research`, `feasibility`, `report`, `prototype_dir`, `team_dir`). Exit 0 resolved/created; 1 bad args; 2 applies only to `--verify` (used later in Phase 3); 3 the workspace directories could not be created. Use `{slug}`, `{team_name}`, and every `paths.*` value from this JSON verbatim for the rest of this skill -- do not re-derive them by hand in a later phase.

### Step 1: Agree the Parameters with the User

Ask for whatever the request does not already give:

1. **Question / hypothesis** -- the decision this spike resolves (e.g. "Can we use SQLite for multi-tenant data isolation?").
2. **Time budget** -- an actual duration (e.g. 30 minutes, 2 hours). If the
   user names none, propose one sized to the question and confirm it. It goes
   into the brief with a start time and deadline, because whoever does the
   work -- you after a compaction, or a teammate -- can only respect a limit
   it was told.
3. **Investigation mode** -- RESEARCH-ONLY or PROTOTYPE.
4. **Success criteria** -- the evidence that would make this a GO, and what would make it a NO-GO (e.g. "library supports X, performance meets Y threshold").
5. **Context** -- why the question matters now and which decision depends on it.

### Step 2: Decompose the Question

Break the question into the sub-questions the decision needs, each with the
evidence that would confirm or deny it, ranked by how decisive it is. Name the
critical path: the sub-question whose answer could settle the spike on its own
is investigated first. Keep the plan achievable within the time budget.

Optional Codex consult -- when the question is far from what the codebase and
your own knowledge can frame, or a missed sub-question would be costly (see
"When Codex Adds Value"):

```text
Objective: Decompose this spike question into a structured investigation plan.
Context:
- Spike question: {question/hypothesis from user}
- Investigation mode: {RESEARCH-ONLY or PROTOTYPE}
- Time budget: {time budget}
- Success criteria: {user's success criteria}
- Project context: {why this matters, what decision depends on it}
Constraints:
- Break the question into concrete sub-questions that can be independently investigated
- For each sub-question, specify what evidence would confirm or deny it
- Identify the critical path (which sub-question is most decisive)
- Suggest the investigation approach for each sub-question
- Keep the plan achievable within the time budget
Output format:
## Question Decomposition
## Sub-questions (ranked by decisiveness)
## Evidence Needed (per sub-question)
## Investigation Approach
## Critical Path (which finding would short-circuit the spike)
## Risk of Inconclusive Result
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-spike-decomposition.md --label spike-decomposition --sandbox read-only
```

### Step 3: Write the Spike Brief

Combine the agreed parameters and the decomposition into a Spike Brief following the template contract in `references/brief-template.md`. Write it to `{paths.brief}` (from Step 0) -- not only into this conversation -- then validate it:

```bash
python3 .claude/skills/_shared/validate_doc.py --contract spike-brief --file {paths.brief}
```

`references/brief-template.md` is the single source of truth for the required
sections; the `spike-brief` contract is pinned to that template by
`tests/test_validate_doc.py`. Exit 0 means every required section is present;
exit 2 means one is missing and the JSON `sections_missing` names it; exit 1
means the file does not exist. Fill the gap before Phase 2.

The brief carries the time budget, the success criteria, and the sub-questions
that Phase 3 scores the evidence against, and `{paths.brief}` is in
`REQUIRED_KEYS`, so the Phase 3 `--verify` gate fails without it. A brief that
lives only in the Lead's context does not survive compaction or a session
break -- which is why it is a file here, and why anyone investigating is
pointed at the path instead of a pasted copy.

---

## Phase 2: Investigate

Phase 2 produces two files whoever does the work, because the Phase 3
`--verify` gate requires both:

- `{paths.research}` -- external evidence per sub-question: official docs, API
  specs and feature matrices, benchmarks, known issues and breaking changes,
  maintenance activity and license, comparable implementations and
  alternatives. Record evidence for and against, with sources, and weigh
  official docs above blog posts above forum answers.
- `{paths.feasibility}` -- the technical assessment per sub-question
  (FEASIBLE / PARTIALLY_FEASIBLE / NOT_FEASIBLE / UNKNOWN), hard blockers
  versus soft challenges, architecture compatibility
  (COMPATIBLE / REQUIRES_CHANGES / INCOMPATIBLE) and migration complexity,
  risks with likelihood × impact and mitigations, effort if GO, and the
  prototype result in PROTOTYPE mode.

Both map onto the report template's sections, so writing them in that shape
saves rework in Phase 3. Keep what was measured or read apart from what is
inferred.

Watch the deadline in the brief. When it arrives, stop and write up what you
have, with open sub-questions marked UNKNOWN; Phase 3 turns that into an honest
verdict.

### Who Investigates

Investigate directly by default: a spike question is usually narrow, and the
evidence has to reach you for the verdict anyway. Split the work when it falls
into independent threads that each need their own context -- typically
external research next to codebase and feasibility analysis, sometimes a
prototype alongside both -- and the budget is long enough to repay each
teammate's start-up reading. Hand off a thread only if you will use its
findings rather than repeat its lookups. A single external lookup is a
subagent task (`general-purpose-opus` has WebSearch/WebFetch), not a team.

### Agent Team Option

Divide the team by the context each thread needs. One common split, as an
example rather than a fixed roster:

| Teammate | Owns | Writes |
|----------|------|--------|
| Researcher | External evidence (WebSearch/WebFetch) | `{paths.research}`; log `{paths.team_dir}researcher.md` |
| Feasibility Analyst | Codebase compatibility, risks, the prototype | `{paths.feasibility}`; log `{paths.team_dir}feasibility-analyst.md` |

Create an agent team named `{team_name}` and give each teammate:

- the slug, the brief at `{paths.brief}`, the sub-questions it owns, and its
  output file and log path;
- the deadline from the brief, and to write up what it has -- open questions
  marked UNKNOWN -- when the deadline arrives rather than run past it;
- which teammate to message when a finding changes that teammate's scope
  (e.g. research finds a database allows a single writer: a blocker the
  feasibility analysis must address, which sends research after
  write-queuing support);
- the pointer to "When Codex Adds Value" in `.claude/skills/spike/SKILL.md`,
  and the work log requirement below.

**Work log.** Each teammate writes its log once its tasks are complete, to
`{paths.team_dir}{teammate-name}.md`, per the shared format
`.claude/skills/_shared/work-log-format.md`. Keep all five core sections,
`## Tasks Completed` included -- the Lead validates the logs with
`validate_doc.py --contract work-log`, which rejects a log that drops one, and
`/checkpointing` embeds them. Role-specific sections go between
`## Tasks Completed` and `## Communication with Teammates`, in this order for
the example roles (another split picks sections that fit its thread):

- `researcher.md`: `## Sources Consulted` (source: what was found),
  `## Evidence Collected (per sub-question)` (FOR / AGAINST),
  `## Key Findings` (finding: relevance to the spike question).
- `feasibility-analyst.md`: `## Sub-question Assessments` (verdict and key
  reasoning), `## Codex Consultations` (question: key insight, or `None`),
  `## Architecture Compatibility`, `## Risks Identified` (likelihood x impact,
  mitigation), and `## Prototype Results (if applicable)` -- what was tested,
  the result, and both acceptance-check outcomes
  (`workspace --require prototype_dir` exit code; `verify_delegation`
  `out_of_scope_files`, or none).

### Optional Codex Consults

Use these when one of the conditions in "When Codex Adds Value" holds for the
thread at hand; otherwise the owner of the thread does the analysis itself.

**Feasibility of one sub-question:**

```text
Objective: Assess technical feasibility of {sub-question}.
Context:
- Spike question: {main question}
- Sub-question: {specific sub-question}
- Known constraints: {from research findings and project context}
- Current architecture: {relevant architecture details}
Constraints:
- Evaluate against the success criteria defined in the Spike Brief
- Consider both theoretical feasibility and practical implementation
- Identify hard blockers vs soft challenges
Output format:
## Feasibility Verdict (FEASIBLE / PARTIALLY_FEASIBLE / NOT_FEASIBLE / UNKNOWN)
## Evidence and Reasoning
## Hard Blockers (if any)
## Soft Challenges
## Effort Estimate (if feasible)
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-spike-feasibility.md --label spike-feasibility --sandbox read-only
```

**Architecture compatibility:**

```text
Objective: Evaluate how {proposed approach} fits with the existing architecture.
Context:
- Proposed approach: {description}
- Current architecture: {relevant patterns, modules, conventions}
- Integration points: {where the new approach would connect}
Constraints:
- Assess alignment with existing patterns and conventions
- Identify necessary architectural changes
- Evaluate migration complexity
Output format:
## Compatibility Assessment (COMPATIBLE / REQUIRES_CHANGES / INCOMPATIBLE)
## Alignment with Existing Patterns
## Required Architectural Changes
## Migration Complexity (LOW / MEDIUM / HIGH)
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-spike-architecture.md --label spike-architecture --sandbox read-only
```

**Risks and trade-offs against alternatives:**

```text
Objective: Identify and evaluate risks of adopting {proposed approach}.
Context:
- Proposed approach: {description}
- Benefits identified: {list}
- Constraints identified: {list}
- Alternative approaches: {list}
Constraints:
- Categorize risks: technical, operational, maintenance, performance, security
- Assess likelihood and impact for each risk
- Compare against alternatives
Output format:
## Risks (categorized)
## Risk Matrix (likelihood x impact)
## Comparison with Alternatives
## Mitigation Strategies
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-spike-risk.md --label spike-risk --sandbox read-only
```

### Prototype (PROTOTYPE mode)

The prototype answers one question with something that runs. Keep it minimal,
place it in `{paths.prototype_dir}`, and record the commands, inputs, and
observed output that produced the result: a file's existence or a process exit
code alone does not validate the hypothesis. Stub or placeholder code
invalidates a VALIDATED result.

Write it yourself (or the owning teammate does), or hand it to Codex when it is
a self-contained build that can run while the rest of the investigation
continues. The Codex prototype run is the one call in this skill that writes,
so it passes `--sandbox danger-full-access` (the wrapper's default, stated
explicitly so the grant is readable in the command); every analysis consult
passes `--sandbox read-only`:

```text
Objective: Build a minimal prototype to validate {specific technical question}.
Context:
- Question to validate: {what the prototype tests}
- Expected behavior: {what success looks like}
- Scope: THROWAWAY code -- minimal, not production quality
Constraints:
- Keep it minimal and test ONE specific thing
- Document what was validated and the result
- Place prototype in {paths.prototype_dir} (from Phase 1 Step 0)
Output format:
## What Was Tested
## Prototype Code (with inline comments)
## Result (VALIDATED / INVALIDATED / INCONCLUSIVE)
## Evidence
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-spike-prototype.md --label spike-prototype --sandbox danger-full-access
```

**Acceptance checks after a Codex prototype run.** `ok: true` from the wrapper
means `codex exec` exited 0 -- nothing more. Per the Guardrails in
`.claude/rules/cli-contract.md`, the caller runs the acceptance checks; a
write-enabled delegated CLI is never trusted on its self-report, and nothing
else stops a stray edit from this run. Run both, in this order:

```bash
python3 .claude/skills/_shared/workspace.py --skill spike --slug {slug} --verify --require prototype_dir
python3 .claude/skills/_shared/verify_delegation.py --base HEAD --forbid-outside {paths.prototype_dir}
```

The first exits 2 when `{paths.prototype_dir}` holds no non-trivial file --
i.e. Codex reported success and wrote nothing. Read `verify.missing` /
`verify.empty` to see which key failed.
The second collects the diff evidence: `deletions`, `placeholders`,
`weakened_tests`, `out_of_scope_files`. Its `verdict` is always
`needs-review` -- it reports evidence and never accepts on your behalf. Read
the payload yourself: any path in `out_of_scope_files` means a throwaway
prototype wrote outside its directory, and must be reverted before the
evidence is used.

Record the outcome of both checks under `## Prototype Results` (in
`{paths.feasibility}`, and in the work log if a team is running), and treat the
prototype as INCONCLUSIVE if either check failed.

---

## Phase 3: Synthesize and Decide

### Step 1: Gather Investigation Results

If you ran a team, confirm every teammate actually finished **before** reading
anything -- a teammate reporting completion is a self-report, and a
half-finished investigation read as complete produces a confident verdict on
partial evidence:

```bash
python3 .claude/skills/_shared/validate_doc.py --contract work-log \
  --dir {paths.team_dir} --expect-files {N}
```

`{N}` is the number of teammates you spawned. Exit 0 means every log exists and
satisfies the work-log contract. Exit 2 means either a log is missing
(`error: "expected N files, found M"` -- without `--expect-files` an empty
directory would pass) or a log is malformed (`files_failed > 0`, with
`sections_missing` per file). Resolve it before continuing.

Then read the Phase 1-2 outputs (paths resolved in Phase 1 Step 0):
- `{paths.brief}` -- Spike Brief: the success criteria to score against
- `{paths.research}` -- external research findings
- `{paths.feasibility}` -- feasibility analysis
- `{paths.prototype_dir}` -- prototype code and results (if PROTOTYPE mode)

### Step 2: Evaluate the Evidence Against the Success Criteria

This is the spike's completion check. For each success criterion, quoted
verbatim from the `Success Criteria` section of `{paths.brief}`, state the
evidence and whether it is met (YES / NO / PARTIAL); a criterion without
evidence is not met. Then give the verdict, the confidence
(HIGH / MEDIUM / LOW), and the decisive factor, plus the constraints and risks
to carry forward (GO), the decisive blocker and alternatives (NO-GO), or the
missing evidence and a follow-up (INCONCLUSIVE). The verdict has to follow
from the criteria table.

A Codex review of this evaluation is optional. Offer or run it when a wrong GO
would be expensive, the evidence is thin or conflicting, or the user asked.
Give it the evidence rather than your verdict to confirm, and settle any
disagreement against the evidence before writing the report:

```text
Objective: Synthesize spike investigation findings and produce a go/no-go recommendation.
Context:
- Spike question: {original question}
- Success criteria: {quoted verbatim from the `Success Criteria` section of {paths.brief}}
- Research findings: {summary of key findings}
- Feasibility assessment: {summary of feasibility analysis per sub-question}
- Risks identified: {summary of risks}
- Prototype result (if any): {VALIDATED / INVALIDATED / INCONCLUSIVE}
Constraints:
- Evaluate each success criterion against the collected evidence
- Be explicit about confidence level (HIGH / MEDIUM / LOW)
- If GO, specify key constraints and risks to carry forward
- If NO-GO, explain the decisive blocker and suggest alternatives
- If INCONCLUSIVE, specify what additional investigation is needed
Output format (headings chosen to drop straight into `references/report-template.md`):
## Success Criteria Evaluation (per criterion, quoting the criterion verbatim)
## Verdict: GO / NO-GO / INCONCLUSIVE
## Confidence Level: HIGH / MEDIUM / LOW
## Decisive Factor
## If GO: Constraints and Risks to Carry Forward
## If GO: Recommended Next Skill (/feature — existing or greenfield mode)
## If NO-GO: Decisive Blocker and Alternatives
## If INCONCLUSIVE: What Additional Investigation Is Needed
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-spike-evaluation.md --label spike-evaluation --sandbox read-only
```

### Step 3: Save the Report

Save the complete spike report to `{paths.report}` (from Phase 1 Step 0) following the template contract in `references/report-template.md`. Then validate it and gate Phase 3 before presenting to the user:

```bash
python3 .claude/skills/_shared/validate_doc.py --contract spike-report --file {paths.report}
python3 .claude/skills/_shared/workspace.py --skill spike --slug {slug} --verify
# PROTOTYPE mode only -- make the prototype itself a required artifact:
python3 .claude/skills/_shared/workspace.py --skill spike --slug {slug} --verify --require prototype_dir
```

`references/report-template.md` is the single source of truth for the report's
required sections; the `spike-report` contract is pinned to that template by
`tests/test_validate_doc.py`. Do not work from a section list retyped here.
Exit 0 means every required section is present; exit 2 means one is missing and
the JSON `sections_missing` names it -- the usual casualty is the section that
ties the verdict back to the Phase 1 success criteria, and a report without it
has an unsupported verdict.

The `--verify` call confirms `brief`, `research`, `feasibility`, and `report`
all exist and are non-trivial; exit 2 means one is missing or empty (read
`verify.missing` / `verify.empty`). In PROTOTYPE mode add
`--require prototype_dir`: `prototype_dir` is not required by default, so
without it a PROTOTYPE spike passes this gate with no prototype on disk. An
empty directory does not satisfy it. Resolve any gap before Step 4.

### Step 4: Present to User

Present the spike result to the user:

```markdown
## Spike Result: {slug}

### Verdict: {GO / NO-GO / INCONCLUSIVE}
**Confidence**: {HIGH / MEDIUM / LOW}

### Question
{The original spike question}

### Evidence Summary
{3-5 bullet points of key research findings}

### Feasibility Assessment
{3-5 bullet points of key feasibility analysis}

### Risks
{Top 2-3 risks with likelihood and impact}

### Prototype Result (if applicable)
{What was tested and what the result was}

### Success Criteria Check
| Criterion | Met? | Evidence |
|-----------|------|----------|
| {criterion} | {YES/NO/PARTIAL} | {brief evidence} |

### Reasoning
{Why the evidence leads to this verdict; the decisive factor}
{Codex review outcome, if one was run}

### Next Steps
**If GO:**
1. Proceed with `/feature` (existing or greenfield mode) for implementation
2. Key constraints to carry forward: {list}
3. Risks to monitor during implementation: {list}

**If NO-GO:**
1. Decisive blocker: {description}
2. Alternatives to consider: {list}

**If INCONCLUSIVE:**
1. Missing evidence: {what we still need}
2. Consider a follow-up spike with narrower scope

---
Full report saved to: `{paths.report}`

Shall we proceed with the recommended next step?
```

---

## Output Files

Paths resolved once in Phase 1 Step 0 (`.claude/skills/_shared/workspace.py --skill spike`):

| File | Author | Purpose |
|------|--------|---------|
| `{paths.brief}` | Lead | Spike Brief: time budget, success criteria, sub-questions (Phase 1) |
| `{paths.research}` | Lead or research teammate | External research findings |
| `{paths.feasibility}` | Lead or feasibility teammate | Technical feasibility analysis |
| `{paths.report}` | Lead | Final spike report (decision document) |
| `{paths.prototype_dir}` | Lead, teammate, or Codex | Prototype code (PROTOTYPE mode only) |
| `{paths.team_dir}*.md` | Teammates | Work logs (only when a team ran) |

## Notes

- After a GO, proceed to `/feature`; do not start implementation within the
  spike.
- Prototype code is throwaway. It lives in `{paths.prototype_dir}`, is not
  production code, and exists only to produce evidence for the decision.
- An INCONCLUSIVE result with documented unknowns is more useful than a false
  GO.
- Spike reports in `.claude/docs/research/` persist across sessions. Check for
  a prior spike on a similar topic before starting a new one.
