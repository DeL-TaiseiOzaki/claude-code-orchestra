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

Exit codes of `.claude/skills/_shared/codex_consult.py` and how to read its
answer: `references/codex-prompts.md` § Calling the wrapper. Exit 2 or 3 does
not block the spike: do that analysis yourself and note that the consult did
not run.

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

Prompt and command: `references/codex-prompts.md` § Question decomposition.

### Step 3: Write the Spike Brief

Combine the agreed parameters and the decomposition into a Spike Brief following the template contract in `references/brief-template.md`. Write it to `{paths.brief}` (from Step 0) -- not only into this conversation -- then validate it:

```bash
python3 .claude/skills/_shared/validate_doc.py --contract spike-brief --file {paths.brief}
```

Fill any missing section before Phase 2; exit codes:
`references/gates.md` § Spike brief.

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

**Work log.** Each teammate writes its log to
`{paths.team_dir}{teammate-name}.md` per
`.claude/skills/_shared/work-log-format.md`, keeping all five core sections;
the role-specific sections for the example roles are in `references/team.md`.

### Optional Codex Consults

Use these when one of the conditions in "When Codex Adds Value" holds for the
thread at hand; otherwise the owner of the thread does the analysis itself.

Prompts and commands for the feasibility of one sub-question, architecture
compatibility, and risks against alternatives: `references/codex-prompts.md`
§ Feasibility, architecture compatibility, and risks.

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

Prompt and command: `references/codex-prompts.md` § Prototype.

**Acceptance checks after a Codex prototype run.** `ok: true` from the wrapper means only that `codex exec` exited 0. Run
`workspace.py --skill spike --slug {slug} --verify --require prototype_dir`
(a prototype exists), then `verify_delegation.py --base HEAD --forbid-outside
{paths.prototype_dir}` (nothing written outside it; revert any
`out_of_scope_files`). Commands and how to read them:
`references/prototype-checks.md`.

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

`{N}` is the number of teammates you spawned; resolve a non-zero exit before
continuing. Exit codes: `references/gates.md` § Team work logs.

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

Prompt and command: `references/codex-prompts.md` § Evaluation review.

### Step 3: Save the Report

Save the complete spike report to `{paths.report}` (from Phase 1 Step 0) following the template contract in `references/report-template.md`. Then validate it and gate Phase 3 before presenting to the user:

```bash
python3 .claude/skills/_shared/validate_doc.py --contract spike-report --file {paths.report}
python3 .claude/skills/_shared/workspace.py --skill spike --slug {slug} --verify
# PROTOTYPE mode only -- make the prototype itself a required artifact:
python3 .claude/skills/_shared/workspace.py --skill spike --slug {slug} --verify --require prototype_dir
```

`references/report-template.md` is the single source of truth for the report's
required sections. In PROTOTYPE mode the `--require prototype_dir` call is
what makes a missing prototype fail the gate. Resolve any gap before Step 4;
exit codes: `references/gates.md` § Spike report and artifact gate.

### Step 4: Present to User

Present the verdict, confidence, question, evidence and feasibility summaries,
risks, prototype result, the success-criteria table, reasoning, and next steps
in the format of `references/presentation.md`, then ask whether to proceed
with the recommended next step.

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
