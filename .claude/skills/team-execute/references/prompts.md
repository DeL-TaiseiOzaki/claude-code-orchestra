# Team Execute: teammate prompts

Read by `/team-execute` (`../SKILL.md`) when spawning implementers (Step 1-2) or reviewers (Step 2-2). `{slug}`, `{team_name}`, and `{paths.*}` come from the workspace JSON of Step 1-1 (or Step 2-1 on `--review-only`).

## Implementer spawn prompt and work log block

```
Create an agent team for implementing: {feature}

Spawn one teammate per owner in the preflighted assignment.
Agent: `general-purpose-sonnet` by default; `general-purpose-opus` only when the
Model Routing criteria in `../SKILL.md` are met.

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

## Reviewer prompt and per-dimension additions

```
Prompt: "You are the {Dimension} Reviewer for: {feature}.

Changed files: {changed_files from Step 2-1}
Full patch: {paths.diff_file}
Intent: .claude/docs/DESIGN.md {and the plan file, when there is one}
Known risk areas: {verify_delegation.py findings, on --review-only}

Focus: {the dimension's focus from references/review-dimensions.md}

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

## Competing hypotheses

For a bug investigation rather than a change review, spawn 3-5 teammates with
different hypotheses about the cause and have them try to disprove each other's
theories; independent investigators avoid anchoring on the first plausible
explanation.

## Workspace JSON

The JSON carries `team_name` and `paths` (`review_security`, `review_quality`,
`review_tests`, `diff_file`, `team_dir`). Adding `--teammate NAME` returns a
`work_log` path inside `team_dir` for that teammate. Take every `{team-name}`
and output path below verbatim from this JSON; never re-derive one by hand,
because the validators, `/checkpointing`, and later phases find the files by
exactly these slug-keyed paths.
