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

Exit codes of `.claude/skills/_shared/codex_consult.py` and how to read its
answer: `references/codex-prompts.md` § Calling the wrapper. Exit 2 or 3 does
not block the diagnosis: do that analysis yourself and note that the consult
did not run.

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

A failing repro command is the expected case and still exits `0`; its result
is the JSON `exit_code`. On `timed_out: true` (exit 3) the capture has no
usable result. To scope a regression, add `--bisect-good <last-known-good-ref>`.
Exit codes, the JSON fields (and which `null`s not to over-read), and the
bisect output: `references/repro.md`.

Then analyze the captured context -- do not re-run the command or re-fetch git
history: read the files in the traceback, trace the execution flow to the
immediate cause (the line that fails), find the related tests and whether they
pass, and check whether the same pattern exists elsewhere. Save the analysis to
`{paths.context}` (from Step 0); the Phase 3 `--verify` gate requires it.

Hand this reading to `general-purpose-opus` when the trace crosses many files or
large logs whose detail you will not need afterwards: the subagent keeps that
reading out of the main conversation and returns the findings. For example:

Example prompt: `references/repro.md` § Context-analysis subagent prompt.

### Step 2.5: Initial Hypotheses

Rank candidate root causes by likelihood, each with the code area that would
confirm or eliminate it. `references/debug-patterns.md` lists the usual
categories (state mutation, boundary, concurrency, dependency, type/contract).

Optional Codex consult -- when the context analysis leaves no clear hypothesis,
or the failure looks non-local (see "When Codex Adds Value"):

Prompt and command: `references/codex-prompts.md` § Initial hypotheses.

If it ran, its analysis feeds the bug report's Initial Hypotheses and the
OPTIONAL Codex Pattern Recognition section.

### Step 3: Create Bug Report

Combine error details + codebase analysis + initial hypotheses into a Bug Report following the template contract in `references/bug-report-template.md`. Save it to `{paths.bug_report}` (from Step 0), then validate it:

```bash
python3 .claude/skills/_shared/validate_doc.py --contract bug-report --file {paths.bug_report}
```

`references/bug-report-template.md` is the single source of truth for the
required sections; fill any gap before proceeding. Exit codes:
`references/gates.md` § Bug report.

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

**Work log.** Each teammate writes its log to
`{paths.team_dir}{teammate-name}.md` per
`.claude/skills/_shared/work-log-format.md`, keeping all five core sections;
the role-specific sections for the example roles are in `references/team.md`.

### Optional Codex Consults

Use these when one of the conditions in "When Codex Adds Value" holds for the
thread at hand; otherwise the owner of the thread does the analysis itself.

Prompts and commands, each with when it pays: execution flow tracing,
hypothesis evaluation, fix approach design, and regression risk —
`references/codex-prompts.md` § Phase 2 consults.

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

   Exit `0` (`overall: pass`) is the only pass; `no_gates` is not a pass.
   Reading `overall`, `tools`, and `--allow-no-gates`: `references/gates.md`
   § Quality gates.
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

Prompt and command: `references/codex-prompts.md` § Fix plan validation.

If it returns NEEDS_REVISION, update the fix plan before presenting it.

### Step 4: Update Shared State

Add bug context to `.claude/STATE.md` for cross-session persistence using the
shared writer script and `.claude/rules/agent-state.md`.

Gather Context, Fix Approach, Plan Check, Regression Risks, and Decisions
into `{paths.state_input}`, dry-run `append_state_block.py --type bug-fix`,
review the preview, then `--apply`; verify `"ok": true` and
`"progress_tracker_preserved": true`. Fields, schema, and commands:
`references/state-update.md`.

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

`references/diagnosis-template.md` is the section source of truth. Structure
is all this gate checks: whether the diagnosis is *correct* remains the plan
check in Step 3 plus the user's approval. Exit codes: `references/gates.md`
§ Diagnosis.

Implementation starts only after the user approves the plan, through
`/team-execute`.

---

## Output Files

Every artifact this skill writes, its author, and which gate checks it:
`references/output-files.md`.
