# Team Execute: coordination

Read by `/team-execute` (`../SKILL.md`) when sizing the team (Step 1-1) and during Step 1-3.

## Conditions (Step 1-3)

Act when one of these conditions shows up in the task list or a teammate's
messages:

| Condition | Response |
|-----------|----------|
| A teammate has made no task progress and sent no message for a long stretch | Message it; re-scope or re-instruct if it is blocked |
| A teammate needs to edit a file it does not own | Reassign ownership in the assignment JSON, re-run the preflight, and tell both owners |
| A teammate's tests fail in code another teammate owns | Route the failure to that owner instead of letting it edit across the boundary |
| A Sonnet teammate exposes ambiguous or high-risk complexity | Stop that workstream and reassign it to `general-purpose-opus` with the evidence collected so far |
| A failure whose root cause the team cannot establish from the evidence in hand | `codex-debugger`, or Codex through `general-purpose-opus` for a design question |

## Sizing (Step 1-1)

Parallel teammates pay when the plan has parts with disjoint files and
interfaces the plan already fixes, and each part is large enough to repay a
teammate reading its context from scratch. Use fewer owners, down to the lead
alone, when parts share files or a still-moving interface, when the change is
small, or when coordination messages would outnumber the edits. Tests usually
belong to the owner of the code they exercise; a separate test owner pays when
the test work is large and written against an interface the plan fixes.
