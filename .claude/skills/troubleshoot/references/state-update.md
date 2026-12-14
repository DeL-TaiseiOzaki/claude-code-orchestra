# Troubleshoot: STATE.md update

Read by `/troubleshoot` (`../SKILL.md`) for Phase 3 Step 4. `{paths.*}`, `{slug}`, and `{team_name}` come from Phase 1 Step 0.

## Fields, input JSON, and commands

**Gather these fields** from the diagnosis:

- **Context**: Error summary, Root cause, Affected files
- **Fix Approach**: The recommended approach
- **Plan Check**: Result + additional test cases
- **Regression Risks**: Key risks from the impact assessment
- **Decisions** with rationale

**Write the input JSON** to `{paths.state_input}` (from Phase 1 Step 0):

```json
{
  "title": "{slug}",
  "sections": [
    {"heading": "Context", "content": "- Error: ...\n- Root cause: ...\n- Affected files: ..."},
    {"heading": "Fix Approach", "content": "- {approach}"},
    {"heading": "Regression Risks", "content": "- {risks}"},
    {"heading": "Decisions", "content": "- {Decision 1}: {rationale}"}
  ]
}
```

**Run dry-run**, review the preview, then apply:

```bash
python3 .claude/skills/_shared/append_state_block.py \
  --type bug-fix --input {paths.state_input}
# Review the preview file path in the JSON output, then:
python3 .claude/skills/_shared/append_state_block.py \
  --type bug-fix --input {paths.state_input} --apply
```

Verify `"ok": true` and `"progress_tracker_preserved": true` in the output.
Exit code 2 means the state structure is invalid; stop before writing.
