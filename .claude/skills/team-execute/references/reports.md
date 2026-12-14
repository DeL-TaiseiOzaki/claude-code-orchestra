# Team Execute: report templates

Read by `/team-execute` (`../SKILL.md`) for the Step 1-4 integration report and the Step 2-4 review report. `{slug}`, `{team_name}`, and `{paths.*}` come from the workspace JSON of Step 1-1 (or Step 2-1 on `--review-only`).

## Integration report (Step 1-4)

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

## Review report (Step 2-4)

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

## Prioritization (Step 2-3)

| Priority | Criteria | Action |
|----------|----------|--------|
| **Critical** | Security vulnerabilities, data loss risk | Fix before merge |
| **High** | Bugs, missing tests for changed behaviour, type errors | Fix before merge unless the user accepts the risk |
| **Medium** | Code quality, naming, patterns | Fix if time allows |
| **Low** | Style, minor improvements | Track for later |
