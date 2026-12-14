# Feature: plan presentation (approval gate)

Read by `/feature` (`../SKILL.md`) for Phase 3 Step 4.

## Template

```markdown
## Feature Plan: {feature}

### Mode
{existing / greenfield} — {1-line rationale}

### Codebase / Scope Analysis
{Key findings from Phase 1 — 3-5 bullet points}

### Research Findings (greenfield)
{Key findings — 3-5 bullet points; library constraints and recommendations}

### Complexity
- Classification: {SIMPLE / MODERATE / COMPLEX}
- Implementation route: {lead direct / Codex / team-execute}
- Extra review: {none / team-execute --review-only}

### Architecture Design
{Architecture overview}
{Key design decisions with rationale}

### Implementation Plan ({N} steps) — Codex review: {PASS / not run}
1. {Step 1}: {description}
2. {Step 2}: {description}
...

### File Changes Summary
| File | Change Type | Description |
|------|------------|-------------|
| {file} | {new/modify} | {what changes} |

### Test Plan
- {Test 1}: {what it verifies}

### Risks and Mitigations
- {Risk}: {mitigation}

---
Shall we proceed with this plan?
```
