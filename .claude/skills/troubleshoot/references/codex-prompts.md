# Troubleshoot: Codex consult prompts

Read by `/troubleshoot` (`../SKILL.md`) when a Codex consult pays (its "When Codex Adds Value" section). Write the prompt body to the `--prompt-file` path, then run the command under it. `{paths.*}`, `{slug}`, and `{team_name}` come from Phase 1 Step 0.

## Calling the wrapper

`.claude/skills/_shared/codex_consult.py` exits 0 when Codex answered normally, 2 if the Codex CLI is not installed, 3 if Codex failed or timed out -- check the JSON `ok` field and read `response_file` for the answer (`error`/`stderr_file` explain a failure). Every Codex consultation in this skill follows this same write-prompt-then-invoke pattern. Exit 2 or 3 does not block the diagnosis: do that analysis yourself and note that the consult did not run. Flags, sandbox modes, and the CLI version note are in the codex-system skill.

## Initial hypotheses (Phase 1 Step 2.5)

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

## Phase 2 consults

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

## Fix plan validation (Phase 3 Step 3)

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
