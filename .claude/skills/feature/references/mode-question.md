# Feature: mode question

Read by `/feature` (`../SKILL.md`) when the Mode Determination signals are mixed. Ask it with `AskUserQuestion`:

```yaml
question: "Which feature mode applies?"
multiSelect: false
options:
  - label: "existing"
    description: "Add to an established codebase; conventions known; no external research (old /add-feature)."
  - label: "greenfield"
    description: "Large/new feature; needs external research before design (old /start-feature)."
```
