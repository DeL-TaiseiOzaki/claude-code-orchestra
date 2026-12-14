# Spike: Codex consult prompts

Read by `/spike` (`../SKILL.md`) when a Codex consult pays (its "When Codex Adds Value" section). Write the prompt body to the `--prompt-file` path, then run the command under it. `{paths.*}`, `{slug}`, and `{team_name}` come from Phase 1 Step 0.

## Calling the wrapper

`.claude/skills/_shared/codex_consult.py` exits 0 when Codex answered normally, 2 if the Codex CLI is not installed, 3 if Codex failed or timed out -- check the JSON `ok` field and read `response_file` for the answer (`error`/`stderr_file` explain a failure). Every Codex consultation in this skill follows this same write-prompt-then-invoke pattern. Exit 2 or 3 does not block the spike: do that analysis yourself and note that the consult did not run. Flags, sandbox modes, and the CLI version note are in the codex-system skill.

## Question decomposition (Phase 1 Step 2)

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

## Feasibility, architecture compatibility, and risks (Phase 2)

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

## Prototype (Phase 2, write access)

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

## Evaluation review (Phase 3 Step 2)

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
