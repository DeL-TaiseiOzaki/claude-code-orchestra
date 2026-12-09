# Bug Report Template

Template contract for the Phase 1 Bug Report artifact.
Fill every section; the section marked OPTIONAL is included only when a Codex consult ran.
`{placeholder}` tokens are filled by the Lead from the error details, the context analysis, and the initial hypotheses.

---

```markdown
## Bug Report: {issue}

### Error
- Message: {error message}
- Location: {file:line}
- Stack trace: {key frames}

### Reproduction
- Steps: {numbered list}
- Reproducibility: {always / intermittent / environment-specific}

### Immediate Context
- Failing code: {file:line and surrounding logic}
- Call chain: {caller -> ... -> failing function}
- Recent changes: {relevant git commits}

### Affected Area
- Files involved: {list}
- Related tests: {list with pass/fail status}

### Initial Hypotheses
1. {Hypothesis A}: {brief reasoning; check that confirms or eliminates it} -- confidence: {high/medium/low}
2. {Hypothesis B}: {brief reasoning; check that confirms or eliminates it} -- confidence: {high/medium/low}

### Codex Pattern Recognition (OPTIONAL -- only if the Phase 1 Codex consult ran)
- Error pattern: {Codex's classification of the error type}
- Known similar patterns: {any patterns Codex identified}
- Recommended investigation priority: {Codex's suggested order}
```
