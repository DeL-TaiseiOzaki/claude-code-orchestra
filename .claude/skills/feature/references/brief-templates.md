# Feature / Project Brief Templates

Template contracts for the MODE=existing Feature Brief and MODE=greenfield Project Brief.
Every section of the active mode's template is required: `validate_doc.py
--contract feature-brief` checks them and auto-detects the variant from the
headings. The lead fills the `{placeholder}` tokens from the user's
requirements, the codebase scan, and the scope assessment.

---

## Feature Brief (MODE=existing)

```markdown
## Feature Brief: {feature}

### Current State
- Architecture: {existing architecture in affected area}
- Relevant files: {key files and modules}
- Patterns: {existing patterns to follow}

### Feature Goal
{User's desired outcome in 1-2 sentences}

### Scope
- Include: {list}
- Exclude: {list}

### Complexity Classification
- Classification: {SIMPLE / MODERATE / COMPLEX}
- Estimated files: {count}
- Estimated LOC: {range}
- Implementation route: {lead direct / Codex / team-execute}
- Extra review: {none / team-execute --review-only}

### Integration Points
- {Integration point 1}: {how the feature connects}
- {Integration point 2}: {how the feature connects}

### Risks
- {Risk 1}: {mitigation}
- {Risk 2}: {mitigation}

### Success Criteria
- {measurable criteria}
```

---

## Project Brief (MODE=greenfield)

```markdown
## Project Brief: {feature}

### Current State
- Architecture: {existing architecture summary}
- Relevant code: {key files and modules}
- Patterns: {existing patterns to follow}

### Goal
{User's desired outcome in 1-2 sentences}

### Scope
- Include: {list}
- Exclude: {list}

### Constraints
- {technical constraints}
- {library requirements}

### Success Criteria
- {measurable criteria}
```
