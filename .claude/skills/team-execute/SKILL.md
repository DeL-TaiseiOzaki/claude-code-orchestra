---
name: team-execute
description: |
  Run an approved plan as an Agent Team, then give the finished change one
  completion review. Phase 1 IMPLEMENT splits the work by file ownership
  (checked before spawning and reconciled against git with check_ownership.py)
  and runs the quality gates once on the integrated tree. Phase 2 REVIEW reviews
  the integrated change along the dimensions it warrants (security, quality,
  test coverage) and reports prioritized findings. Use after /feature or /plan
  approval; pass --review-only to review an existing change (manual or Codex
  implementation). Replaces /team-implement and /team-review.
metadata:
  short-description: Ownership-split team implementation + one completion review
---

# Team Execute

Runs the plan the user approved in `/feature` or `/plan` with an Agent Team, then
reviews the finished change once. Every teammate is an independent Claude
instance that re-reads its context and spends a full session of tokens, so the
team is sized to how the work actually splits by file ownership. A team of one
is fine.

## Arguments

- (no arguments) — Phase 1 IMPLEMENT, then Phase 2 REVIEW.
- `--review-only` — Phase 2 only, for a change implemented manually or by Codex
  (the `/feature` direct/MODERATE path).

## Prerequisites

- Phase 1: `/feature` or `/plan` is complete and the user has approved the plan;
  the architecture is in `.claude/docs/DESIGN.md` and a task list exists.
- Phase 2: implementation is complete. "All tests pass" is not taken on trust:
  Step 2-1 runs `verify.sh` and collects diff evidence before anyone reviews.
  On `--review-only` the implementer worked outside this skill, which is when
  the Guardrails in `.claude/rules/cli-contract.md` apply.

### Inputs

Read these before planning the team, so execution follows the plan:

- **`.claude/STATE.md`** — current project context and decisions
- **`.claude/docs/DESIGN.md`** — architecture and design decisions
- **`.claude/docs/research/`** — research findings and library constraints
- **`PROGRESS.md`** (repo root) — rolling summary of recent sessions and next actions
- **`.claude/docs/plans/{slug}.md`** — the approved implementation plan, when the
  plan came from `/plan` (validated there with `validate_doc.py --contract
  plan-doc`; `/plan` hands over the slug as `Next: /team-execute with slug {slug}`)

Reuse the `slug` that `/feature` or `/plan` resolved, so work logs
(`.claude/logs/agent-teams/{team-name}/`) and research/design files line up
across phases. Step 1-1 resolves the workspace for a full run; Step 2-1
re-resolves it for a `--review-only` entry.

## Workflow

The order matters where a step guards the next one: ownership is checked before
anyone edits, and the tree is verified before anyone reviews it.

```
Phase 1: IMPLEMENT                        (skipped with --review-only)
  Step 1-1: Plan the Team (workspace.py, check_ownership.py --mode preflight)
  Step 1-2: Spawn the Team
  Step 1-3: Coordinate
  Step 1-4: Integrate & Verify (validate_doc.py, check_ownership.py --mode
            reconcile, verify.sh)
    ↓
Phase 2: REVIEW
  Step 2-1: Verify & Gather Diff (verify.sh, verify_delegation.py, gather_diff.py)
  Step 2-2: Choose Review Dimensions & Review
  Step 2-3: Synthesize Findings
  Step 2-4: Report to User
```

---

# Phase 1: IMPLEMENT

## Step 1-1: Plan the Team

### Resolve the Workspace

```bash
python3 .claude/skills/_shared/workspace.py \
  --skill team-execute --slug {slug} --create
```

The JSON carries `team_name` and `paths` (`review_security`, `review_quality`,
`review_tests`, `diff_file`, `team_dir`). Adding `--teammate NAME` returns a
`work_log` path inside `team_dir` for that teammate. Take every `{team-name}`
and output path below verbatim from this JSON; never re-derive one by hand,
because the validators, `/checkpointing`, and later phases find the files by
exactly these slug-keyed paths.

### Size the Team

Give each owner a set of files nobody else edits, and keep dependent work with
one owner or sequence it. Divide by the context each part needs — a module with
its tests, one feature across its layers — not by a fixed roster of roles.

Parallel teammates pay when the plan has parts with disjoint files and
interfaces the plan already fixes, and each part is large enough to repay a
teammate reading its context from scratch. Use fewer owners, down to the lead
alone, when parts share files or a still-moving interface, when the change is
small, or when coordination messages would outnumber the edits. Tests usually
belong to the owner of the code they exercise; a separate test owner pays when
the test work is large and written against an interface the plan fixes.

The lead may take a workstream itself; it still owns integration and the gates.

### Ownership Preflight (before spawning)

How to split the plan is judgment. Whether the resulting ownership sets
**overlap** has exactly one correct answer, so it is checked, not asserted.
Write the map the owners will actually receive to
`.claude/logs/ownership-{team_name}.json` (gitignored, so it is not itself a
change to reconcile later). Write it for a single owner too: Step 1-4 reconciles
against it.

```json
{
  "owners": {
    "implementer-api": ["src/api/**"],
    "implementer-core": ["src/core/**"],
    "tester": ["tests/**"]
  }
}
```

```bash
python3 .claude/skills/team-execute/check_ownership.py \
  --assignment .claude/logs/ownership-{team_name}.json --mode preflight
```

Patterns: `**` crosses directories, `*` and `?` do not, and a bare directory
covers its subtree. A pattern with no glob character is also matched as an exact
path, so two teammates told to create the *same new file* are caught before
either exists.

Exit codes: `0` disjoint · `1` bad arguments or a malformed assignment ·
`2` overlap. On `2`, `overlaps[]` names the exact path and the owners claiming
it — reassign before spawning. `patterns_matching_nothing` and `warnings` list
globs that match no existing file; confirm each is a file the plan creates
rather than a typo. Feed the same JSON into each teammate's `Your file
ownership` block in Step 1-2, so the map that was checked is the map that was
handed out.

### Model Routing

- Use `general-purpose-sonnet` for implementers and test owners by default.
- Assign `general-purpose-opus` before spawning when a workstream has ambiguous
  architecture, broad cross-system invariants, subtle security/concurrency/data
  integrity/performance risk, or a history of failed implementation attempts.
- Do not route by file count alone. Mechanical multi-file work stays on Sonnet when
  the plan and acceptance criteria are clear.
- If a Sonnet teammate discovers an escalation condition, have it report concrete
  evidence, stop that workstream, and reassign the remaining work to Opus.

---

## Step 1-2: Spawn the Team

```
Create an agent team for implementing: {feature}

Spawn one teammate per owner in the preflighted assignment.
Agent: `general-purpose-sonnet` by default; `general-purpose-opus` only when the
Model Routing criteria above are met.

Prompt: "You are {teammate-name}, implementing {workstream} for: {feature}.

Context: AGENTS.md, .claude/docs/DESIGN.md, .claude/docs/libraries/
{and the plan file, when there is one}.

Your assigned tasks:
{task list for this teammate}

Your file ownership:
{the owners entry for this teammate from the preflighted assignment JSON}

- Edit only files in your ownership set. Step 1-4 reconciles it against git,
  so an edit outside it surfaces as unowned. If you need a change in someone
  else's files or a shared interface, message that owner.
- Mark each task completed in the task list when it is done.
- Before reporting your work complete, run
  bash .claude/skills/_shared/verify.sh and quote `overall`; exit 2 means a
  gate failed or no gate ran. Nothing runs it for you.
- If you own tests: report the measured coverage of the code you changed, never
  an estimate, and meet the project's threshold if it sets one. If the project
  has no coverage tooling configured, say so instead of reporting a number.
- If the work reveals an Opus escalation condition, stop and report the evidence.

{Work log block — implementer variant}"
```

**Work log block.** Every teammate, reviewers included, ends with a work log:
`validate_doc.py` (Step 1-4, Step 2-3) checks its headings and `/checkpointing`
embeds it. Append this to each prompt:

```
Work log: when all your assigned tasks are complete, write your work log to
{paths.work_log} — resolve it with
python3 .claude/skills/_shared/workspace.py --skill team-execute
  --slug {slug} --teammate {your-teammate-name}
and use the returned path verbatim — per the shared
format: .claude/skills/_shared/work-log-format.md
{role-specific sections, below}
```

Role-specific sections:

- **Implementer and test owner** (between Tasks Completed and Communication):
  ```
  ## Files Modified
  - `{file path}`: {what was changed and why}
  ## Key Decisions
  - {decision made during implementation and rationale}
  ```
- **Reviewer** (Step 2-2): the reviewer variant — `## Review Scope` +
  `## Findings` instead of `## Tasks Completed`. Extra sections per dimension
  are listed in Step 2-2.

---

## Step 1-3: Coordinate

Act when one of these conditions shows up in the task list or a teammate's
messages:

| Condition | Response |
|-----------|----------|
| A teammate has made no task progress and sent no message for a long stretch | Message it; re-scope or re-instruct if it is blocked |
| A teammate needs to edit a file it does not own | Reassign ownership in the assignment JSON, re-run the preflight, and tell both owners |
| A teammate's tests fail in code another teammate owns | Route the failure to that owner instead of letting it edit across the boundary |
| A Sonnet teammate exposes ambiguous or high-risk complexity | Stop that workstream and reassign it to `general-purpose-opus` with the evidence collected so far |
| A failure whose root cause the team cannot establish from the evidence in hand | `codex-debugger`, or Codex through `general-purpose-opus` for a design question |

Nothing runs the quality gates automatically. Each teammate runs `verify.sh`
before reporting its work complete; the lead runs it once on the integrated
tree in Step 1-4 and does not accept a teammate's self-report in its place
(`.claude/rules/cli-contract.md` Guardrails). Gate failure is exit `2`, so a
`verify.sh` call whose exit code was never checked is an unverified task.

---

## Step 1-4: Integrate & Verify

Run these on the integrated result once all tasks are complete.

### Work Log Validation

Validate every teammate's work log in the team directory with a single call.
`{N}` is the number of teammates you actually dispatched:

```bash
python3 .claude/skills/_shared/validate_doc.py --contract work-log \
  --dir {paths.team_dir} --expect-files {N}
```

`--expect-files` is what makes "no teammate wrote a log at all" visible: Step
1-1's `--create` already made the directory, so without it an **empty** team
directory returns `ok: true, files_checked: 0, files_failed: 0` and exit 0 —
indistinguishable from every log being valid.

Exit codes: `0` every log satisfies the contract · `1` bad arguments or the
directory does not exist · `2` a required section is missing **or** the file
count differs from `--expect-files` (`error: "expected N files, found M"`).
On `2`, inspect `results` for the failing file and `error` for a shortfall, and
have that teammate fix its log before proceeding. Use `{paths.team_dir}` from
Step 1-1.

### Ownership Reconcile

Compare the assignment against what git says actually changed:

```bash
python3 .claude/skills/team-execute/check_ownership.py \
  --assignment .claude/logs/ownership-{team_name}.json \
  --mode reconcile --base main
```

It derives the changed-file list through `_shared/gather_diff.py`, so
uncommitted teammate work counts. Exit `0` clean · `1` bad arguments ·
`2` a changed file that two owners claim (`overlaps[]`) or that nobody was
assigned (`unowned_changes[]`) · `3` git could not report the scope. Add
`--allow-path PATTERN` for files the lead legitimately maintains outside the
map (`PROGRESS.md`, a task list). `idle_owners[]` names teammates that changed
nothing — a workstream that silently did not run.

### Quality Gates

```bash
bash .claude/skills/_shared/verify.sh
```

Exit codes: `0` `overall: "pass"` · `1` bad arguments · **`2` a gate failed, or
no gate could run at all** · `3` the log file could not be written. On `2` read
`overall`: `fail` means inspect `log_file`; `no_gates` means nothing was
verified — supply the project's own commands, run them, and record each command
with its exit code in the report below. Only then re-run with
`--allow-no-gates` to record the state deliberately.

### Integration Report

Quote the `tools` object from the `verify.sh` JSON verbatim rather than
re-typing gate statuses: the payload distinguishes `pass` / `fail` / `skipped`,
and a hand-written `PASS` erases the difference between a gate that passed and
a gate that never ran.

```markdown
## Implementation Complete: {feature}

### Completed Tasks
- [x] {task 1}
- [x] {task 2}
...

### Quality Checks
overall: {overall}
{the tools object, pasted from the verify.sh JSON}

### Ownership Reconcile
- overlaps: {overlaps} · unowned: {unowned_changes} · idle: {idle_owners}

### Next Steps
Proceed to Phase 2: REVIEW
```

### Cleanup

```
Clean up the implementation team
```

Then continue to Phase 2.

---

# Phase 2: REVIEW

One review of the finished, integrated change — the entry point for
`--review-only`. It replaces per-step checking during implementation: the
deterministic gates already ran, so this review spends judgment only where the
change carries risk. Read the Inputs above (DESIGN.md, PROGRESS.md, the plan) so
the review is grounded in the original intent, not just the raw diff, and carry
the same `{feature}` name forward so it matches the design and work-log files.

## Step 2-1: Verify & Gather Diff

On a `--review-only` entry, resolve the workspace with the same call as Step
1-1 (it is idempotent):

```bash
python3 .claude/skills/_shared/workspace.py \
  --skill team-execute --slug {slug} --create
```

### 1. Run the gates before reviewing

```bash
bash .claude/skills/_shared/verify.sh
```

Exit `0` pass · `1` bad arguments · **`2` a gate failed or no gate ran** ·
`3` write failure. On `2`, do not start the review: report `overall`, the
failing tools and `log_file` to the user and stop, unless the user explicitly
chooses to review a red tree. On the `--review-only` path this is the only
executable check — the implementer was a Codex run or a human, and "all tests
pass" is otherwise an unverified claim.

### 2. Collect the Guardrail evidence for a delegated implementation

On the `--review-only` path, also run:

```bash
python3 .claude/skills/_shared/verify_delegation.py --base main
```

It reports `deletions`, `placeholders`, `weakened_tests` and
`out_of_scope_files`, and its `verdict` is always `needs-review` — it collects
evidence, it never accepts a delegated change on your behalf. Pass the findings
to the review as known risk areas.

### 3. Gather the diff

```bash
python3 .claude/skills/_shared/gather_diff.py --base main --out {paths.diff_file}
```

Always pass `--out {paths.diff_file}`. The script's own default is a single
fixed path, so two reviews running at once would overwrite each other's patch;
the resolved `diff_file` (`.claude/logs/review-diff-{slug}.patch`) is
slug-keyed and cannot collide.

Uncommitted work is **in scope by default** because Phase 1 never commits. A
committed-only diff of a team's work reports `changed_files: []` and exit 0,
and a review of that scope passes on nothing.

It writes the full patch to `diff_file` (kept out of context) and prints one
JSON object:

- `changed_files[]` — the review scope: committed, staged, unstaged and
  untracked, deduplicated. `committed_files[]`, `worktree_files[]` and
  `untracked_files[]` break it down; `diffstat` and `commits[]` summarise it.
- `scope_empty` — **gate on this.** `true` means nothing changed relative to
  `--base`; there is nothing to review.
- `diff_file`, `patch_bytes` — the full patch, to read as needed.
- `ruff` — `{status, reason?, exit_code?, issues?, files_linted?, scope}` over
  the changed `.py` files only. `status` is `pass` / `fail` / `skipped` /
  `error`, following `verify.sh`: an absent linter is `skipped`, never a lint
  failure.
- `coverage` — `{report, percent, mtime, stale_vs_scope}` parsed from an
  existing `coverage.json` / `coverage.xml`, else `null` with a warning.
  `stale_vs_scope: true` means the report predates the newest file in scope, so
  the percentage does not describe this change.
- `warnings[]`, `artifacts[]`.

Exit codes: `0` scope collected and non-empty · `1` bad arguments or `--out`
outside the project root · `2` not a git repository, base ref not found, or
`scope_empty` · `3` git failed or the patch could not be written.
`--no-include-uncommitted` restores the committed-only view;
`--base`/`--out` override the defaults (`main`, and a single fixed patch path
that this skill always overrides with the slug-keyed `diff_file`).

---

## Step 2-2: Choose Review Dimensions & Review

Start only when Step 2-1's `verify.sh` did not exit `2` (or the user overrode
it) and `gather_diff.py` reported `scope_empty: false`. A review of an empty
`changed_files` list is a clean review of nothing.

### Which dimensions

Review the dimensions the change warrants, not all of them by default:

| Dimension | Review it when the change… | Report key | Focus |
|-----------|----------------------------|------------|-------|
| Security | touches authentication or authorization, external input handling, secrets or credentials, permissions, crypto, or builds SQL / shell / HTML from data | `review_security` | Hardcoded secrets, injection, input validation gaps, authn/authz, sensitive data in logs or errors, dependency risk. Reference: `.claude/rules/security.md`. Severity Critical / High / Medium / Low |
| Quality | adds or reshapes non-trivial logic, a module boundary, or a public interface | `review_quality` | `.claude/rules/coding-principles.md`, library constraints (`.claude/docs/libraries/`), naming, structure, duplicated or dead code. Severity High / Medium / Low |
| Test coverage | changes behaviour: new or modified code paths, a fixed bug | `review_tests` | Untested happy paths, error cases, boundaries; weakened or order-dependent tests; unmocked external dependencies. Reference: `.claude/rules/testing.md`. Priority High / Medium / Low |

When the dominant risk is concurrency, data integrity, or performance, add it to
the focus of the closest dimension (usually Quality). Record which dimensions
you did not review and why; Step 2-4 reports it.

### Who reviews

The lead reviews a small change itself — a few files it has already read, one
dominant risk — along the chosen dimensions, and reports in Step 2-4 without
spawning anyone. Separate reviewers pay when the diff is too large for one
careful read, or when a risky dimension (security on an auth change) deserves a
reviewer that neither planned nor wrote the code. Reviewers report to the lead
and rarely need to talk to each other, so subagents serve as well as an Agent
Team.

Reviewers use `general-purpose-sonnet` by default; use `general-purpose-opus`
for a review whose dominant risk is subtle security, concurrency, data
integrity, performance, or cross-system behaviour.

One reviewer per chosen dimension:

```
Prompt: "You are the {Dimension} Reviewer for: {feature}.

Changed files: {changed_files from Step 2-1}
Full patch: {paths.diff_file}
Intent: .claude/docs/DESIGN.md {and the plan file, when there is one}
Known risk areas: {verify_delegation.py findings, on --review-only}

Focus: {the dimension's focus from the table above}

For each finding give the severity or priority, file and line, the issue, and
a recommended fix. Report only what you can point to in the diff; write
'no findings' when there are none.

Save the report to {paths.<report key>}, verbatim from the workspace JSON.

{Work log block — reviewer variant, teammate name {dimension}-reviewer,
 plus the extra sections listed for this dimension}"
```

Dimension-specific additions:

- **Security** — teammate name `security-reviewer`; `{paths.review_security}`
  resolves to `.claude/docs/research/review-security-{slug}.md`.
- **Quality** — teammate name `quality-reviewer`; `{paths.review_quality}`
  resolves to `.claude/docs/research/review-quality-{slug}.md`. For complex
  logic the reviewer may ask Codex for an independent read. Write the question to
  `.claude/logs/codex/prompt-quality-review.md`, then:
  ```bash
  python3 .claude/skills/_shared/codex_consult.py --prompt-file .claude/logs/codex/prompt-quality-review.md --label quality-review --sandbox read-only
  ```
  Read the answer from the JSON output's `response_file`. Exit codes: `0` ok
  (read `response_file`); `1` bad args; `2` codex CLI missing; `3` codex failed
  or timed out (inspect `error`/`stderr_file`). When Codex was consulted, add
  after Findings:
  ```
  ## Codex Consultations
  - {question asked to Codex}: {key insight from response}
  ```
- **Test coverage** — teammate name `test-reviewer`; `{paths.review_tests}`
  resolves to `.claude/docs/research/review-tests-{slug}.md`. Coverage comes
  from `coverage.percent` in Step 2-1's `gather_diff.py` JSON. If `coverage` is
  null or `stale_vs_scope` is true, that number does not describe this change:
  produce a fresh report with the pytest coverage command from
  `.claude/rules/testing.md` (quality-gate commands:
  `.claude/rules/dev-environment.md`), or report "coverage not measured".
  Never estimate a percentage. In Review Scope report `Coverage: {percentage}`;
  Findings use `[{priority}] {file/function}: {missing test case description}`.
  Add after Findings:
  ```
  ## Test Execution Results
  - Total: {N} tests, Passed: {N}, Failed: {N}
  - Coverage: {percentage}
  ```

### Competing hypotheses (debugging)

For a bug investigation rather than a change review, spawn 3-5 teammates with
different hypotheses about the cause and have them try to disprove each other's
theories; independent investigators avoid anchoring on the first plausible
explanation.

---

## Step 2-3: Synthesize Findings

Skip the two checks below when the lead reviewed alone and wrote no report files.

### Reviewer Work Log Validation

```bash
python3 .claude/skills/_shared/validate_doc.py --contract work-log \
  --dir {paths.team_dir} --expect-files {N}
```

`{N}` is every log that should be in the directory: the reviewers you
dispatched plus any Phase 1 logs still there. Exit `0` all valid · `1` bad
arguments or missing directory · `2` a required section is missing or the count
differs from `--expect-files`. On `2`, inspect `results` and `error`, and ask
that reviewer to fix its log before proceeding — a reviewer that produced no log
has not demonstrably reviewed anything.

### Workspace Artifact Check

```bash
python3 .claude/skills/_shared/workspace.py --skill team-execute --slug {slug} --verify \
  --require review_security --require review_tests   # the dimensions you reviewed
```

Pass one `--require` for each dimension you dispatched a reviewer for
(`review_security`, `review_quality`, `review_tests`); with none, nothing is
checked. `ok: true` means every required report exists and is non-empty. An
entry in `missing` or `empty` is a reviewer that did not deliver; resolve it
before synthesizing.

### Prioritization

Read the reports for the reviewed dimensions and merge duplicate findings.

| Priority | Criteria | Action |
|----------|----------|--------|
| **Critical** | Security vulnerabilities, data loss risk | Fix before merge |
| **High** | Bugs, missing tests for changed behaviour, type errors | Fix before merge unless the user accepts the risk |
| **Medium** | Code quality, naming, patterns | Fix if time allows |
| **Low** | Style, minor improvements | Track for later |

---

## Step 2-4: Report to User

```markdown
## Review Results: {feature}

### Summary
- Dimensions reviewed: {list}; not reviewed: {list and why}
- Security: {N} findings (Critical: {n}, High: {n}, Medium: {n})
- Code Quality: {N} findings (High: {n}, Medium: {n}, Low: {n})
- Test Coverage: {coverage.percent from Step 2-1, or "not measured"}
  ({above/below} the 80% target — omit the comparison when not measured)

### Critical / High Findings

#### [{Severity}] {Issue Title}
- **File**: `{file}:{line}`
- **Issue**: {description}
- **Recommended Fix**: {recommended fix}

...

### Recommended Actions
1. {Action 1 — Critical fix}
2. {Action 2 — High priority fix}
3. {Action 3 — Test gap to fill}

### Medium / Low Findings
{Brief list — details in review reports}

---
Shall we proceed with fixes?
```

Omit the Summary line of a dimension that was not reviewed. The review reports
stay in `.claude/docs/research/` for reference during fixes.

### Cleanup

```
Clean up the team
```
