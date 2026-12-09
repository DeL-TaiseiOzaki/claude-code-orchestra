# Spike Brief Template

Template contract for the Phase 1 Spike Brief artifact (written to `{paths.brief}`).
Fill every section: `validate_doc.py --contract spike-brief` checks the headings,
and everyone investigating reads the time budget and success criteria from here.
`{placeholder}` tokens are filled by the Lead from the agreed parameters and the question decomposition.

---

```markdown
## Spike Brief: {topic}

### Question
{The core question or hypothesis in one sentence}

### Parameters
- Time budget: {duration -- the actual limit, e.g. 1 hour}
- Investigation mode: {RESEARCH-ONLY / PROTOTYPE}
- Started: {timestamp}
- Deadline: {timestamp}

### Success Criteria
- GO if: {conditions that make this a GO}
- NO-GO if: {conditions that make this a NO-GO}
- INCONCLUSIVE if: {what would leave us uncertain}

### Sub-questions
1. {Sub-question A}: Evidence needed: {description}
2. {Sub-question B}: Evidence needed: {description}
3. {Sub-question C}: Evidence needed: {description}

### Critical Path
{Which sub-question is most decisive -- investigate this first}

### Investigation Plan
- Who investigates: {Lead directly / team -- which teammate owns which sub-questions}
- External research: {what to research externally}
- Technical analysis: {what to analyze in the codebase and architecture}
- Prototype (if applicable): {what to build and test, and who builds it}
```
