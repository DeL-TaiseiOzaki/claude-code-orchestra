# Diagnosis Report Template

Template contract for the Phase 3 user-facing diagnosis presentation.
Fill every section; there are no OPTIONAL sections.
`{placeholder}` tokens are filled by the Lead from the Phase 2 root-cause and impact files and the Phase 3 plan check.

---

```markdown
## Diagnosis Report: {issue}

### Error Reproduction
{Reproduction result -- confirmed / partially confirmed / could not reproduce}

### Root Cause
- **Defect**: {description of the underlying defect}
- **Location**: `{file}:{line}`
- **Trigger**: {conditions under which the error occurs}
- **Evidence**: {key evidence supporting this conclusion}
- **Confidence**: {how certain the root cause is, and what would change it}

### Impact Assessment
- **Blast radius**: {affected code paths and features}
- **Introducing commit**: {hash and description, if identified}
- **External context**: {known issues, upstream fixes if any}
- **Regression risk**: {what could break during fix, and how well it is bounded}

### Fix Plan ({N} tasks) -- Plan check: {PASS / NEEDS_REVISION} ({Lead / Lead + Codex review})
1. Write failing test to reproduce the bug
2. {Fix task -- the core fix}
3. {Additional fix tasks from blast radius}
4. {Additional test cases from the plan check}
5. Run full test suite for regression check

### Alternative Approaches Considered
- **Approach A**: {description} -- {why chosen / not chosen}
- **Approach B**: {description} -- {why chosen / not chosen}

### Next Steps
1. Shall we proceed with this fix plan?
2. After approval, start fix implementation and regression review with `/team-execute`

---
Shall we proceed with this fix plan?
```
