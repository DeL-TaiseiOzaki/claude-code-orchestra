# Team Execute: coordination

Read by `/team-execute` (`../SKILL.md`) during Step 1-3.

Act when one of these conditions shows up in the task list or a teammate's
messages:

| Condition | Response |
|-----------|----------|
| A teammate has made no task progress and sent no message for a long stretch | Message it; re-scope or re-instruct if it is blocked |
| A teammate needs to edit a file it does not own | Reassign ownership in the assignment JSON, re-run the preflight, and tell both owners |
| A teammate's tests fail in code another teammate owns | Route the failure to that owner instead of letting it edit across the boundary |
| A Sonnet teammate exposes ambiguous or high-risk complexity | Stop that workstream and reassign it to `general-purpose-opus` with the evidence collected so far |
| A failure whose root cause the team cannot establish from the evidence in hand | `codex-debugger`, or Codex through `general-purpose-opus` for a design question |
