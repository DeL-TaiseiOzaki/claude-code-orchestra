# Feature: implementation routes

Read by `/feature` (`../SKILL.md`) for Phase 3 Step 5, after choosing the route. "Common protocol", "Step 0-b", and "When a consult pays" are sections of `../SKILL.md`; other `references/` paths are relative to the skill directory.

## Lead implements directly

Follow the approved plan and existing conventions, write tests for the new
functionality, then run Completion Verification (`--label route-direct`).

## Route A: Codex implementation

Write the Route A prompt body to
`.claude/logs/codex/prompt-route-a-implement.md`, then invoke with write access:

```bash
python3 .claude/skills/_shared/codex_consult.py \
  --prompt-file .claude/logs/codex/prompt-route-a-implement.md \
  --label route-a-implement --sandbox danger-full-access
```

Prompt: `references/codex-prompts.md` § Route A implementation.

Read the implementation summary from the JSON output's `response_file` — as
input to the verification, never as its result. Then run Completion
Verification.

## Route B: implementation + parallel review

1. **Implement** — directly or with Codex (same prompt and
   `--sandbox danger-full-access` as Route A).
2. **Run Completion Verification** — record `verify.sh`'s `overall` and the
   `verify_delegation.py` payload before moving on, so the review starts from
   known gate results on this tree.
3. **Hand off to `/team-execute --review-only`** for parallel review (security,
   quality, test coverage), passing the `slug` from Step 0-b.

```
After implementation and Completion Verification:
/team-execute --review-only   <- Parallel review from multiple perspectives
```

## Route C: Team Execute

```
/team-execute   <- Phase 1: parallel implementation, Phase 2: parallel review
```

Hand `/team-execute` the brief path (`.claude/docs/research/feature-{slug}-brief.md`),
the Architecture Design and Implementation Plan from Phase 2, and the `slug`
resolved in Step 0-b — `/team-execute` reuses the slug verbatim, so its research
and design artifacts resolve to the same files this skill wrote. Its work logs
land in `.claude/logs/agent-teams/team-execute-{slug}/`, deliberately separate
from this skill's `feature-{slug}/` team directory: the slug is shared, the team
directory is per-skill. Do not look for Phase 2G logs under the team-execute
directory.

When `/team-execute` returns, close the route with Completion Verification:
its review phase is a teammate's report on teammates' work, so the gates, the
diff evidence against the plan's file list, and the Success Criteria are what
close the route.
