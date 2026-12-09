---
name: troubleshoot
description: |
  Diagnose a non-obvious error or bug and plan its fix: reproduce it with repro.py, trace the root cause and blast radius, and produce a checked fix plan for user approval. Use when the root cause is unclear; fix obvious one-file bugs directly. Implementing the approved plan is a separate step (/team-execute).
metadata:
  short-description: Reproduce, diagnose, and plan the fix for a non-obvious bug (diagnosis phase)
---

# Troubleshoot

Turns a failure whose cause is not obvious into an evidenced root cause and a
fix plan the user approves. Fix implementation and its review run afterwards
through `/team-execute`. For an obvious single-file bug, skip this skill and fix
it directly.

```
/troubleshoot <error description>   <- This skill (diagnosis & fix planning)
    | After approval
/team-execute                       <- Parallel fix implementation (Phase 1)
    | After completion
    Phase 2 REVIEW                  <- Parallel review (regression check)
```

## Done When

- The failure was reproduced with `repro.py`, or the diagnosis says why it
  could not be and keeps supported findings apart from hypotheses.
- The root cause -- defect, location, trigger condition -- is supported by
  evidence, not inferred from the symptom. If it could not be proven, the
  surviving hypotheses are narrowed and the next decisive check is named.
- The fix plan passed the Phase 3 plan check, `{paths.diagnosis}` passed its
  structural validation, the bug context is in `.claude/STATE.md`, and the user
  has approved or redirected the plan.

## When Codex Adds Value

The lead (or the teammate that owns a thread) does the tracing, hypothesis
testing, and fix design itself. A Codex consult is a full round trip -- Codex
re-reads the context and its answer still has to be checked -- so it pays when
an independent model is likely to catch what you would miss:

- the root cause resists your own investigation: hypotheses survive the
  tracing, or the evidence conflicts;
- the failure is non-local -- concurrency, async ordering, state shared across
  modules -- where a second line of reasoning catches what one misses;
- the fix carries regression risk you cannot bound: many callers, implicit
  contracts, persisted data;
- the user asked for Codex.

Write the prompt to a file, then invoke the wrapper with `--sandbox read-only`:
every consult in this skill is analysis; the fix is implemented later.

`.claude/skills/_shared/codex_consult.py` exits 0 when Codex answered normally, 2 if the Codex CLI is not installed, 3 if Codex failed or timed out -- check the JSON `ok` field and read `response_file` for the answer (`error`/`stderr_file` explain a failure). Every Codex consultation in this skill follows this same write-prompt-then-invoke pattern. Exit 2 or 3 does not block the diagnosis: do that analysis yourself and note that the consult did not run. Flags, sandbox modes, and the CLI version note are in the codex-system skill.

---

## Phase 1: Reproduce & Understand

### Step 0: Resolve Workspace

Resolve this bug's deterministic workspace once. The title becomes file and directory names, so give it a short English descriptor of the bug -- not the user's raw wording, which the Language Protocol keeps out of paths:

```bash
python3 .claude/skills/_shared/workspace.py --skill troubleshoot --title "{short English title}" --create
```

This prints one JSON object: `slug`, `team_name`, and `paths` (`bug_report`, `context`, `root_cause`, `impact`, `diagnosis`, `state_input`, `team_dir`). Exit 0 resolved/created; 1 bad args; 2 applies only to `--verify` (used later in Phase 3); 3 the workspace directories could not be created. Use `{slug}`, `{team_name}`, and every `paths.*` value from this JSON verbatim for the rest of this skill -- do not re-derive them by hand in a later phase.

### Step 1: Gather Error Details from User

Ask the user for whatever the request does not already give: the full error
message or stack trace, reproduction steps, expected versus actual behavior,
the environment (OS, runtime and dependency versions), and recent changes
before the error appeared, if known.

### Step 2: Reproduce & Capture Context (repro.py)

First run the bundled script for the **mechanical** capture — it runs the failing
command under a deadline, records stdout/stderr/exit code + extracted traceback
to a log file keyed by `--label`, and gathers recent git history (plus optional
last-commit context for a stack-trace file):

```bash
python3 .claude/skills/troubleshoot/repro.py "<repro-command>" \
  --label {slug}-initial [--file <path-from-stack-trace>] [--timeout 120]
```

Pass `--label {slug}-initial` here: the log path is
`.claude/logs/troubleshoot-repro-{label}.log` and an unlabelled run reuses one
shared file, so the Phase 3 fix-verification run (Phase 3 Step 2, task 3) would
otherwise overwrite the original failure evidence this whole diagnosis rests on.

Exit codes: `0` capture completed; `1` bad arguments (including an unusable
`--label` or `--bisect-good` ref, checked *before* the command runs); `2` the
observed exit code differs from `--expect-exit` (not used in Phase 1); `3` the
repro command timed out or the log could not be written. A failing repro command
is the expected case and is still exit `0` — its result is the JSON `exit_code`.

Read the JSON fields: `exit_code`, `timed_out`, `stdout_tail`, `stderr_tail`,
`traceback`, `traceback_format`, `git_available`, `git_error`, `recent_commits`,
`blame`, `blame_error`, `bisect`, `log_file`, `artifacts`. Two fields exist to
stop a null being over-read: `traceback` is only extracted for CPython
tracebacks (`traceback_format: "python"`), so `null` there means "no *Python*
traceback" — a Node/Go/pytest-assertion stack is in `stderr_tail`. And
`git_available: false` with a `git_error` means history could not be read at
all; that is not the same as "no relevant recent history".

On `timed_out: true` (exit 3) the command has no usable result: raise the
`--timeout`, narrow the repro command, or treat the hang itself as the bug —
do not proceed as if the capture succeeded.

To scope a regression, add `--bisect-good <last-known-good-ref>`. It reports the
`bisect` object (`candidate_commits`, `candidate_count`, `path_filter`,
`bisect_command`) — the commits an actual `git bisect` would search, plus the
command to start it. The script never checks out a commit itself, so driving the
bisect stays with whoever investigates history in Phase 2.

Then analyze the captured context -- do not re-run the command or re-fetch git
history: read the files in the traceback, trace the execution flow to the
immediate cause (the line that fails), find the related tests and whether they
pass, and check whether the same pattern exists elsewhere. Save the analysis to
`{paths.context}` (from Step 0); the Phase 3 `--verify` gate requires it.

Hand this reading to `general-purpose-opus` when the trace crosses many files or
large logs whose detail you will not need afterwards: the subagent keeps that
reading out of the main conversation and returns the findings. For example:

```
Task tool:
  subagent_type: "general-purpose-opus"
  prompt: |
    Analyze this reproduced error (already captured by repro.py):

    Error: {error message / stack trace}
    repro.py JSON: {exit_code, traceback, recent_commits, log_file}

    Tasks:
    1. Read all files mentioned in the traceback; trace the execution flow
       leading to the error and identify the immediate cause (what line fails).
    2. Look for related tests and whether they pass/fail.
    3. Check if similar patterns exist elsewhere in the codebase.

    Do not re-run the repro command or re-fetch git history.
    Save analysis to `{paths.context}` (from Phase 1 Step 0).
    Return concise summary (5-7 key findings).
```

### Step 2.5: Initial Hypotheses

Rank candidate root causes by likelihood, each with the code area that would
confirm or eliminate it. `references/debug-patterns.md` lists the usual
categories (state mutation, boundary, concurrency, dependency, type/contract).

Optional Codex consult -- when the context analysis leaves no clear hypothesis,
or the failure looks non-local (see "When Codex Adds Value"):

```text
Objective: Analyze this error and generate initial hypotheses for root cause.
Context:
- Error: {error message / stack trace}
- Failing location: {file:line from the context analysis}
- Execution flow: {call chain from the context analysis}
Constraints:
- Focus on root cause categories (state mutation, boundary, concurrency, dependency, type/contract)
- Rank hypotheses by likelihood
- Suggest specific code areas to investigate for each hypothesis
Output format:
## Error Pattern Recognition
## Hypotheses (ranked by likelihood)
## Investigation Plan (per hypothesis)
## Known Similar Patterns
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-troubleshoot-initial.md --label troubleshoot-initial --sandbox read-only
```

If it ran, its analysis feeds the bug report's Initial Hypotheses and the
OPTIONAL Codex Pattern Recognition section.

### Step 3: Create Bug Report

Combine error details + codebase analysis + initial hypotheses into a Bug Report following the template contract in `references/bug-report-template.md`. Save it to `{paths.bug_report}` (from Step 0), then validate it:

```bash
python3 .claude/skills/_shared/validate_doc.py --contract bug-report --file {paths.bug_report}
```

`references/bug-report-template.md` is the single source of truth for the
required sections; the `bug-report` contract is pinned to that template by
`tests/test_validate_doc.py`. Do not work from a section list retyped here.
Exit 0 means every required section is present; exit 2 means one is missing,
and the JSON `sections_missing` names it. Fill the gap before proceeding; exit 1
means the file does not exist.

Phase 2 works from this file (you after a compaction, or teammates), and Phase
3's `--verify` gate requires it, so it must exist on disk, not only in this
conversation.

---

## Phase 2: Diagnose

Phase 2 produces two files whoever does the work, because the Phase 3
`--verify` gate requires both:

- `{paths.root_cause}` -- the execution flow from entry point to error and
  where an assumption is violated; each hypothesis from the bug report with
  evidence for and against and a verdict (confirmed / eliminated /
  inconclusive); the root cause -- the underlying defect, its location, the
  condition that triggers it, and why it surfaces as this error; and the fix
  approaches compared on correctness, invasiveness, maintainability,
  performance, and backward compatibility, with a recommendation. Compare at
  least two approaches where more than one is viable: the diagnosis template's
  Alternative Approaches Considered section reports them.
- `{paths.impact}` -- the introducing commit and whether that change was
  intentional (git log / blame / bisect); the blast radius: other callers,
  affected features and users, the same pattern elsewhere; external context:
  known issues in a dependency, upstream fixes or workarounds; and regression
  risk: tests covering the affected area, implicit contracts, downstream
  consumers.

`references/debug-patterns.md` covers hypothesis testing, bisecting, and fix
task granularity.

### Who Diagnoses

Diagnose directly by default. Split the work when it falls into independent
threads that each need their own context and enough work to repay a
teammate's start-up reading -- typically tracing the root cause through the
code while another thread works through history, callers, and upstream issues;
or several surviving hypotheses tested in parallel, one teammate per
hypothesis, each also trying to disprove the others, which settles a
deadlocked diagnosis faster than testing them in turn.

### Agent Team Option

Divide the team by the context each thread needs. One common split, as an
example rather than a fixed roster (in a split by hypothesis, the lead merges
the teammates' findings into the two Phase 2 files):

| Teammate | Owns | Writes |
|----------|------|--------|
| Root Cause Analyst | Execution flow, hypotheses, root cause, fix approaches | `{paths.root_cause}`; log `{paths.team_dir}root-cause-analyst.md` |
| Impact Investigator | Git history and bisect, blast radius, external issues (WebSearch), regression risk | `{paths.impact}`; log `{paths.team_dir}impact-investigator.md` |

Create an agent team named `{team_name}` and give each teammate:

- the slug, the bug report at `{paths.bug_report}`, what it owns, and its
  output file and log path;
- which teammate to message when a finding changes that teammate's scope
  (e.g. a root cause in `parse_config()` returning `None` sends the
  investigator to the other callers that do not handle `None`, and what it
  finds there decides whether the fix belongs in `parse_config()` or its
  callers);
- the pointer to "When Codex Adds Value" in `.claude/skills/troubleshoot/SKILL.md`,
  and the work log requirement below.

**Work log.** Each teammate writes its log once its tasks are complete, to
`{paths.team_dir}{teammate-name}.md`, per the shared format
`.claude/skills/_shared/work-log-format.md`. Keep all five core sections,
`## Tasks Completed` included -- the Lead validates the logs with
`validate_doc.py --contract work-log`, which rejects a log that drops one, and
`/checkpointing` embeds them. Role-specific sections go between
`## Tasks Completed` and `## Communication with Teammates`, in this order for
the example roles (another split picks sections that fit its thread):

- `root-cause-analyst.md`: `## Hypotheses Evaluated` ([confirmed/eliminated]
  hypothesis: evidence), `## Root Cause` (defect, `file:line`, trigger
  condition), `## Proposed Fixes` (approaches with pros/cons, and the
  recommended one with why), `## Codex Consultations` (question: key insight,
  or `None`).
- `impact-investigator.md`: `## Git History` (introducing commit, related
  commits), `## Blast Radius` (affected code paths, features/users),
  `## External Research` (source: finding and relevance), `## Regression Risk`
  (existing coverage, what could break), `## Codex Consultations` (question:
  key insight, or `None`).

### Optional Codex Consults

Use these when one of the conditions in "When Codex Adds Value" holds for the
thread at hand; otherwise the owner of the thread does the analysis itself.

**Execution flow tracing** -- for control flow you cannot follow with
confidence:

```text
Objective: Trace the execution flow from {entry point} to {error location}.
Context:
- Entry point: {file:function}
- Error location: {file:line}
- Key intermediate functions: {list}
Constraints:
- Track state transformations at each step
- Identify where assumptions are violated
Output format:
## Execution Flow (step by step)
## State Transformations
## Assumption Violations
## Critical Decision Points
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-troubleshoot-flow.md --label troubleshoot-flow --sandbox read-only
```

**Hypothesis evaluation** -- when evidence does not separate the surviving
hypotheses:

```text
Objective: Evaluate hypothesis "{hypothesis}" against collected evidence.
Context:
- Hypothesis: {description}
- Evidence FOR: {list}
- Evidence AGAINST: {list}
- Code context: {relevant code snippets}
Constraints:
- Apply logical reasoning, not pattern matching
- Consider alternative explanations for the evidence
Output format:
## Verdict (CONFIRMED / ELIMINATED / INCONCLUSIVE)
## Reasoning
## Remaining Unknowns
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-troubleshoot-hypothesis.md --label troubleshoot-hypothesis --sandbox read-only
```

**Fix approach design** -- when the trade-off between fixes is not clear-cut:

```text
Objective: Design and compare fix approaches for root cause: {root cause description}.
Context:
- Root cause: {description}
- Affected code: {file:line}
- Current behavior: {description}
- Desired behavior: {description}
Constraints:
- Propose at least 2 approaches
- Evaluate: correctness, minimal invasiveness, maintainability, performance
- Consider backward compatibility
Output format:
## Approach A: {name}
## Approach B: {name}
## Comparison Matrix
## Recommendation with Rationale
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-troubleshoot-fix-design.md --label troubleshoot-fix-design --sandbox read-only
```

**Regression risk** -- when the affected code has many callers or implicit
contracts you cannot enumerate:

```text
Objective: Evaluate regression risk if {proposed change} is applied to {file:line}.
Context:
- Current behavior: {description}
- Proposed change: {description}
- Callers of affected function: {list}
- Existing test coverage: {description}
Constraints:
- Consider all callers and downstream consumers
- Identify implicit contracts that may be violated
- Assess backward compatibility impact
Output format:
## Risk Assessment (HIGH / MEDIUM / LOW)
## Affected Code Paths
## Implicit Contracts at Risk
## Recommended Safeguards
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-troubleshoot-regression.md --label troubleshoot-regression --sandbox read-only
```

Checking the chosen fix for correctness and new failure modes happens once, on
the finished plan, in Phase 3 Step 3.

---

## Phase 3: Fix Plan & Approval

### Step 1: Gate on the Diagnosis Artifacts

Gate Phase 3 on the Phase 1/2 artifacts **before** reading anything, so a
diagnosis thread that stopped early cannot be mistaken for one that finished:

```bash
python3 .claude/skills/_shared/workspace.py --skill troubleshoot --slug {slug} --verify
```

It exits 0 when `bug_report`, `context`, `root_cause`, and `impact` are all present and non-trivial; exit 2 means one is missing or empty (read `verify.missing` / `verify.empty`).

If you ran a team, also check the teammate logs -- a teammate reporting
completion is a self-report, and this command is the check:

```bash
python3 .claude/skills/_shared/validate_doc.py --contract work-log \
  --dir {paths.team_dir} --expect-files {N}
```

`{N}` is the number of teammates you spawned. It exits 0 only when every log exists and satisfies the work-log contract; exit 2 means a log is missing (`error: "expected N files, found M"`) or malformed (`files_failed > 0`, with `sections_missing` per file). Resolve every gap before continuing.

Then read `{paths.root_cause}` and `{paths.impact}`.

### Step 2: Create Fix Plan

Create task list using TodoWrite:

```python
{
    "content": "Fix {specific task}",
    "activeForm": "Fixing {specific task}",
    "status": "pending"
}
```

Size the tasks as `references/debug-patterns.md` describes.

Typical fix task structure:
1. **Write failing test** -- Reproduce the bug as a test case
2. **Apply fix** -- Implement the root cause fix
3. **Verify fix** -- Re-run the original repro command with the expectation
   asserted by the script rather than read by eye, and with its own label so the
   Phase 1 failure log survives:

   ```bash
   python3 .claude/skills/troubleshoot/repro.py "<repro-command>" \
     --label {slug}-fix-verify --expect-exit 0
   ```

   Exit `0` is the verification. Exit `2` means the fix is **not** verified
   (`error: "expected exit 0, got N"`); exit `3` means it timed out and nothing
   was verified at all. Do not report a verified fix on any exit code but `0`.
4. **Check regressions** -- Run the quality gates:

   ```bash
   bash .claude/skills/_shared/verify.sh
   ```

   Read the JSON: `overall` is `pass` / `fail` / `no_gates`. Exit `0` is a pass; exit **`2`** is a gate failure *or* `no_gates` -- inspect `log_file` and the per-tool `tools` object. `no_gates` means zero gates actually ran, which is a contract violation, not a pass: fall back to the project's own verification commands and confirm manually, and pass `--allow-no-gates` only when you have done so deliberately. Quote the `tools` object rather than re-typing each status, so a `skipped` gate is never reported as a pass.
5. **Fix collateral damage** -- Address blast radius items (if any)

### Step 3: Check the Fix Plan

This is the diagnosis's completion check, run once on the finished plan before
the user sees it. The plan passes when:

- it fixes the root cause under every trigger condition in
  `{paths.root_cause}`, not only the reported symptom;
- its first task is a test that fails for the bug's actual reason;
- it verifies with `repro.py --expect-exit 0` and the quality gates (tasks 3-4);
- it covers the blast radius items in `{paths.impact}`;
- it introduces no failure mode you can name: new edge cases, thread safety,
  performance, side effects on callers.

Revise the plan until it passes. The diagnosis's Fix Plan heading records
whether it passed as drafted (PASS) or was revised (NEEDS_REVISION, with what
changed).

A Codex review of the plan is optional. Offer or run it when the fix touches
concurrent, security-sensitive, or persisted-data code, when its regression
risk is not bounded, or when the user asked:

```text
Objective: Validate this fix plan for completeness and correctness.
Context:
- Root cause: {from the root cause analysis}
- Proposed fix: {recommended approach}
- Blast radius: {from the impact assessment}
- Fix tasks: {task list}
Constraints:
- Verify the fix addresses the root cause (not just symptoms) under every trigger condition
- Check for missing edge cases
- Identify potential new issues the fix could introduce (side effects, thread safety, performance)
- Suggest additional test cases if needed
Output format:
## Validation Result (PASS / NEEDS_REVISION)
## Missing Coverage
## Potential New Issues
## Additional Test Cases Recommended
## Revised Task List (if needed)
```

```bash
python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-troubleshoot-plan-validation.md --label troubleshoot-plan-validation --sandbox read-only
```

If it returns NEEDS_REVISION, update the fix plan before presenting it.

### Step 4: Update Shared State

Add bug context to `.claude/STATE.md` for cross-session persistence using the
shared writer script and `.claude/rules/agent-state.md`.

**Gather these fields** from the diagnosis:

- **Context**: Error summary, Root cause, Affected files
- **Fix Approach**: The recommended approach
- **Plan Check**: Result + additional test cases
- **Regression Risks**: Key risks from the impact assessment
- **Decisions** with rationale

**Write the input JSON** to `{paths.state_input}` (from Phase 1 Step 0):

```json
{
  "title": "{slug}",
  "sections": [
    {"heading": "Context", "content": "- Error: ...\n- Root cause: ...\n- Affected files: ..."},
    {"heading": "Fix Approach", "content": "- {approach}"},
    {"heading": "Regression Risks", "content": "- {risks}"},
    {"heading": "Decisions", "content": "- {Decision 1}: {rationale}"}
  ]
}
```

**Run dry-run**, review the preview, then apply:

```bash
python3 .claude/skills/_shared/append_state_block.py \
  --type bug-fix --input {paths.state_input}
# Review the preview file path in the JSON output, then:
python3 .claude/skills/_shared/append_state_block.py \
  --type bug-fix --input {paths.state_input} --apply
```

Verify `"ok": true` and `"progress_tracker_preserved": true` in the output.
Exit code 2 means the state structure is invalid; stop before writing.

### Step 5: Present to User

Compose the diagnosis and fix plan following the template contract in
`references/diagnosis-template.md`. Write the composed presentation to
`{paths.diagnosis}` (resolved in Phase 1 Step 0, never hand-built) and validate
its structure before presenting it:

```bash
python3 .claude/skills/_shared/validate_doc.py --contract diagnosis \
  --file {paths.diagnosis}
python3 .claude/skills/_shared/workspace.py --skill troubleshoot \
  --slug {slug} --verify --require diagnosis
```

`references/diagnosis-template.md` is the section source of truth (the
`diagnosis` contract is pinned to it by `tests/test_validate_doc.py`). Exit 0
means every required section is present; exit 2 means one is missing and
`sections_missing` names it -- most often `Alternative Approaches Considered`,
the section a rushed presentation drops. Then present the validated document to
the user. Structure is all this gate checks: whether the diagnosis is *correct*
remains the plan check in Step 3 plus the user's approval.

Implementation starts only after the user approves the plan, through
`/team-execute`.

---

## Output Files

Paths resolved once in Phase 1 Step 0 (`.claude/skills/_shared/workspace.py --skill troubleshoot`):

| File | Author | Purpose |
|------|--------|---------|
| `{paths.bug_report}` | Lead | Bug Report (Phase 1 synthesis) |
| `{paths.context}` | Lead or `general-purpose-opus` | Initial error context analysis |
| `{paths.root_cause}` | Lead or root-cause teammate | Root cause analysis |
| `{paths.impact}` | Lead or impact teammate | Impact assessment |
| `{paths.team_dir}*.md` | Teammates | Work logs (only when a team ran) |
| `.claude/STATE.md` (updated) | Lead | Cross-session bug fix context |
| Task list (internal) | Lead | Fix implementation tracking |

Run artifacts under `.claude/logs/`, keyed by `{slug}` so successive runs do not
overwrite each other. The repro logs are not part of `--verify`; the diagnosis is
checkable on demand with `--require diagnosis` (it is not a default required key,
because in Phases 1-2 it does not exist yet):

| File | Author | Purpose |
|------|--------|---------|
| `.claude/logs/troubleshoot-repro-{slug}-initial.log` | `repro.py` | Phase 1 failure capture |
| `.claude/logs/troubleshoot-repro-{slug}-fix-verify.log` | `repro.py` | Phase 3 fix-verification capture |
| `{paths.diagnosis}` | Lead | Phase 3 presentation, validated with `--contract diagnosis` and `--require diagnosis` |
