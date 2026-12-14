# Feature: output files

Read by `/feature` (`../SKILL.md`). Paths are resolved once by `workspace.py` in Step 0-b (see `paths` in its JSON) rather than hardcoded.

Paths below are resolved once by `workspace.py` in Step 0-b (see `paths` in
its JSON) rather than hardcoded here.

| File | Author | Purpose |
|------|--------|---------|
| `.claude/docs/research/feature-{slug}-brief.md` | Lead | Feature / Project Brief — validated with `--contract feature-brief` |
| `.claude/docs/research/feature-{slug}-codebase.md` | Lead or Opus subagent | Codebase scan — required by `workspace.py --verify` |
| `.claude/docs/research/{slug}.md` (greenfield) | Researcher, subagent, or lead | External research findings |
| `.claude/docs/libraries/{lib}.md` (greenfield) | Researcher, subagent, or lead | Library documentation |
| `.claude/docs/DESIGN.md` (updated) | Lead / Architect | Architecture decisions |
| `.claude/STATE.md` (updated) | Lead | Cross-session feature context |
| `.claude/logs/agent-teams/feature-{slug}/*.md` (when a team ran) | Teammates | Work logs — validated with `--contract work-log --expect-files {N}` |
| Task list (internal) | Lead | Implementation tracking |
| Implementation files | Lead / Codex / Agent Teams | The feature itself |
| Test files | Lead / Codex / Agent Teams | Tests for the feature |
