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

The format (`{"owners": {"<teammate>": ["<glob>", ...]}}`) and an example:
`references/ownership.md` § Assignment JSON.

```bash
python3 .claude/skills/team-execute/check_ownership.py \
  --assignment .claude/logs/ownership-{team_name}.json --mode preflight
```

Exit `2` means an overlap: `overlaps[]` names the path and the owners claiming
it — reassign before spawning. Pattern rules, the other exit codes, and the
unmatched-glob warnings: `references/ownership.md` § Preflight. Feed the same
JSON into each teammate's `Your file ownership` block in Step 1-2, so the map
that was checked is the map that was handed out.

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

Spawn one teammate per owner in the preflighted assignment, as
`general-purpose-sonnet` by default and `general-purpose-opus` only when the
Model Routing criteria are met. The spawn prompt — context files, assigned
tasks, the ownership entry, the edit boundary, a `verify.sh` run before
reporting complete, measured (never estimated) coverage for test owners —
and the work log block every teammate ends with are in
`references/prompts.md` § Implementer spawn prompt and work log block.

---

## Step 1-3: Coordinate

Act when a condition in `references/coordination.md` shows up in the task list
or a teammate's messages: a stalled teammate, an edit outside its ownership, a
test failure in another owner's code, a Sonnet teammate hitting an escalation
condition (reassign to `general-purpose-opus`), or a failure whose root cause
the team cannot establish.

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

Without `--expect-files`, an empty team directory passes. On exit `2`, have
the teammate whose log failed fix it before proceeding; exit codes:
`references/gates.md` § Work log validation.

### Ownership Reconcile

Compare the assignment against what git says actually changed:

```bash
python3 .claude/skills/team-execute/check_ownership.py \
  --assignment .claude/logs/ownership-{team_name}.json \
  --mode reconcile --base main
```

Exit `2` means a changed file two owners claim (`overlaps[]`) or nobody was
assigned (`unowned_changes[]`); `idle_owners[]` names teammates that changed
nothing. Add `--allow-path PATTERN` for files the lead maintains outside the
map. Details: `references/ownership.md` § Reconcile.

### Quality Gates

```bash
bash .claude/skills/_shared/verify.sh
```

Exit `0` (`overall: "pass"`) is the only pass; on `2` (a gate failed, or
no gate ran) follow `references/gates.md` § Quality gates.

### Integration Report

Report the completed tasks, the quality checks, and the reconcile result in the
format of `references/reports.md` § Integration report. Paste the `tools`
object from the `verify.sh` JSON verbatim rather than re-typing statuses: it
distinguishes `pass` / `fail` / `skipped`, and a hand-written `PASS` erases the
difference between a gate that passed and one that never ran.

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

On a `--review-only` entry, first resolve the workspace with the same
`workspace.py --skill team-execute --slug {slug} --create` call as Step 1-1
(it is idempotent).

### 1. Run the gates before reviewing

```bash
bash .claude/skills/_shared/verify.sh
```

On exit `2` (a gate failed or no gate ran), do not start the review: report
`overall`, the failing tools, and `log_file` to the user and stop, unless the
user chooses to review a red tree. Exit codes and why this matters on
`--review-only`: `references/gates.md` § Gates before review.

### 2. Collect the Guardrail evidence for a delegated implementation

On the `--review-only` path, also run:

```bash
python3 .claude/skills/_shared/verify_delegation.py --base main
```

Its `verdict` is always `needs-review`; pass its findings to the review as
known risk areas.

### 3. Gather the diff

```bash
python3 .claude/skills/_shared/gather_diff.py --base main --out {paths.diff_file}
```

Always pass `--out {paths.diff_file}` (slug-keyed, so concurrent reviews do not
collide; see `references/gather-diff.md`).

Uncommitted work is **in scope by default** because Phase 1 never commits.
The script writes the full patch to `diff_file` and prints `changed_files[]`
(the review scope), `scope_empty` (**gate on it**: `true` means nothing to
review), `ruff`, and `coverage`. Fields and exit codes:
`references/gather-diff.md`.

---

## Step 2-2: Choose Review Dimensions & Review

Start only when Step 2-1's `verify.sh` did not exit `2` (or the user overrode
it) and `gather_diff.py` reported `scope_empty: false`. A review of an empty
`changed_files` list is a clean review of nothing.

### Which dimensions

Review the dimensions the change warrants, not all of them by default:

| Dimension | Review it when the change… | Report key |
|-----------|----------------------------|------------|
| Security | touches authentication or authorization, external input handling, secrets or credentials, permissions, crypto, or builds SQL / shell / HTML from data | `review_security` |
| Quality | adds or reshapes non-trivial logic, a module boundary, or a public interface | `review_quality` |
| Test coverage | changes behaviour: new or modified code paths, a fixed bug | `review_tests` |

Each dimension's focus, references, and severity scale:
`references/review-dimensions.md`.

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

One reviewer per chosen dimension, named `{dimension}-reviewer`, saving its
report to `{paths.<report key>}`. The prompt and each dimension's additions
(the Quality reviewer's optional Codex read, the Test reviewer's coverage
rules: measured, never estimated) are in `references/prompts.md` § Reviewer
prompt and per-dimension additions.

### Competing hypotheses (debugging)

For a bug investigation rather than a change review: `references/prompts.md`
§ Competing hypotheses.

---

## Step 2-3: Synthesize Findings

Skip the two checks below when the lead reviewed alone and wrote no report files.

### Reviewer Work Log Validation

```bash
python3 .claude/skills/_shared/validate_doc.py --contract work-log \
  --dir {paths.team_dir} --expect-files {N}
```

`{N}` is every log that should be in the directory: the reviewers you
dispatched plus any Phase 1 logs. A reviewer that produced no log has not
demonstrably reviewed anything; exit codes: `references/gates.md` § Reviewer
work log validation.

### Workspace Artifact Check

```bash
python3 .claude/skills/_shared/workspace.py --skill team-execute --slug {slug} --verify \
  --require review_security --require review_tests   # the dimensions you reviewed
```

Pass one `--require` per dimension you dispatched a reviewer for; a report in
`missing` or `empty` is a reviewer that did not deliver — resolve it before
synthesizing (`references/gates.md` § Workspace artifact check).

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

Report the summary per dimension (and which were not reviewed, and why),
Critical / High findings with file, issue, and fix, recommended actions, and
the Medium / Low list in the format of `references/reports.md` § Review report,
then ask whether to proceed with fixes.

Omit the Summary line of a dimension that was not reviewed. The review reports
stay in `.claude/docs/research/` for reference during fixes.

### Cleanup

```
Clean up the team
```
