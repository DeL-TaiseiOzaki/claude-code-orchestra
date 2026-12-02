---
name: antigravity-system
description: |
  Delegate to the Antigravity CLI (agy) as a Tier-1 peer executor through the
  shared wrapper `cli_consult.py --cli antigravity`. Use it when the user asks
  for Antigravity or Gemini, wants an independent second opinion next to
  Codex or a Claude subagent, or a task suits a Gemini model. Covers the
  model policy, access modes, result reading, and known limits.
metadata:
  short-description: Antigravity CLI plug-in — peer executor via cli_consult.py
---

# Antigravity System — CLI Plug-in

This directory is the Antigravity plug-in: `SKILL.md` for callers plus the
`cli.json` profile that the shared wrapper `.claude/skills/_shared/cli_consult.py`
reads. Every call goes through the wrapper; it closes stdin, sets a deadline,
captures stdout/stderr under `.claude/logs/antigravity/`, records the files the
run edited, and reports one JSON object.

## Role & When to Use

Antigravity is a Tier-1 peer CLI executor (`.claude/rules/tiers.md`). Use it
when the user asks for Antigravity or Gemini, for an independent second opinion
alongside Codex or a Claude subagent, or when Codex is unavailable. Codex stays
the Tier-2 delegate for design, planning, and complex implementation
(`.claude/skills/codex-system/SKILL.md`). The Prompt Contract and the
verification rules are the same as for any delegated run: root `AGENTS.md`.

## Prerequisites

- `agy` on PATH (`agy --version`), logged in once interactively; headless runs
  reuse the cached credentials and fail with `authentication required`
  otherwise. Do not install or log in on the user's behalf: report it.
- Missing `agy` → the wrapper exits `2` with an install hint.

## What the CLI Loads From This Repo

- Root `AGENTS.md`, auto-loaded as an always-on rule **[verified]**: it is the
  callee's contract (response structure, guardrails).
- It does not load `.claude/`; it reads `.claude/rules/` or `.claude/docs/`
  only when the contract or the prompt tells it to.

## Model Policy

Models are never pinned. `.claude/skills/antigravity-system/cli.json` declares a
version-free policy and `.claude/skills/_shared/model_resolver.py` resolves it
to the newest catalog id (from `agy models`) on every call, with a cache under
`.claude/logs/model-cache/antigravity.json`. The cache is refetched when the `agy`
executable changes (for example after `agy update`). There is no outdated-CLI
warning: `agy` has no verified non-interactive latest-version query, so keep it
current yourself.

| Item | Value |
|------|-------|
| Default family | `neon` |
| Default effort | `high` |
| Top family | `carbon`, selected with `--top` or `--family carbon` |
| Effort | embedded in the id (`<prefix>-<version>-<family>-<effort>`); `--effort E` picks the id with that effort, clamped to what the family offers |
| Per-call override | `--model ID` only, as an explicit exception (skips the catalog; cannot be combined with `--family`, `--top` or `--effort`) |

See the current pick without running Antigravity:

```bash
python3 .claude/skills/_shared/model_resolver.py --cli antigravity          # newest neon at high
python3 .claude/skills/_shared/model_resolver.py --cli antigravity --top    # newest carbon
```

Fallbacks, all reported in the payload's `warnings`:

- `agy models` fails: a stale cache is used when one exists
  (`catalog_source: "stale-cache"`); otherwise no `--model` is sent and the CLI
  runs its own default model (`model_source: "cli-default"`, `effort: null`).
- `--top` when `carbon` is absent from the catalog: `neon` is used.
- An explicit `--family` that cannot be resolved fails the call (exit `3`, no run).

## Access Modes

| Wrapper call | Sent to `agy` | Meaning |
|--------------|---------------|---------|
| default (no flag) | no `--mode` flag | The CLI's own default mode, the same as running `agy` by hand: it can edit files and run commands |
| `--read-only` | `--mode plan` | Plan mode. It is a **policy, not a sandbox**: the agent declines edits by policy. If the run still records an edit, the wrapper fails the call (`ok: false`, exit `3`) |

Caveats:

- Plan mode is enforced by the agent's policy, not by a sandbox. The wrapper
  checks the edit set afterwards; outside a git repository it cannot, and adds
  the warning `read-only run not verified: ...`.
- Do not pass `--mode auto` (the wrapper refuses `--mode` via `--cli-arg`
  anyway). On some accounts it is unavailable and silently falls back to a
  mode that edits files and runs commands.
- A refused action still exits `0` with `"status": "SUCCESS"`; the wrapper
  reports it in `denied_actions` and a warning, and does not fail the call.
- `--resume` is refused (`--conversation` is unverified in headless mode).
- `--cli-arg` refuses `--mode`, `--output-format`, `--model`, `--sandbox`,
  `--dangerously-*` and permission flags; use the wrapper's own flags.

## Invocation

Write the prompt to a file (Prompt Contract: objective, constraints, relevant
files, acceptance checks, output format) and call the wrapper from the
repository root. Pass `--caller <your agent name>` so the edit record names you.

Analysis (read-only):

```bash
python3 .claude/skills/_shared/cli_consult.py --cli antigravity --read-only \
  --prompt-file /path/to/prompt.md --label design-review --caller <agent-name>
```

Implementation (default access):

```bash
python3 .claude/skills/_shared/cli_consult.py --cli antigravity \
  --prompt-file /path/to/prompt.md --label implement-x --caller <agent-name>
```

Escalation (rare; stuck problems or high-stakes reviews):

```bash
python3 .claude/skills/_shared/cli_consult.py --cli antigravity --top --read-only \
  --prompt-file /path/to/prompt.md --label hard-review
```

The wrapper sends `agy -p <prompt> --output-format json --print-timeout <n>s
[--mode plan] [--model <id>]`: the prompt is the value of `-p`, and the CLI's
own print timeout is 15 s below the wrapper's `--timeout` (default 900 s).

Observed behaviour (agy 1.5.21, scratch git repository, one account):

| Wrapper call | File edit | Terminal command | Notes |
|--------------|-----------|------------------|-------|
| `--read-only` (`--mode plan`) | not made | refused | Asked to create a file and run `ls`: no file, `denied_actions` listed the command, `ok: true` with a warning. The agent may write a plan artifact to its per-user data directory outside the workspace |
| default (no `--mode`) | made | not observed through the wrapper | Asked to append one line: `edits.changed_files` named exactly that file |
| (`--mode accept-edits`, not exposed) | made | refused | Earlier direct observation; the wrapper has no flag for it |
| (`--mode auto`, refused) | made | ran | stderr: `--mode auto is not available for this account; continuing in the default mode` |

## Reading the Result

The CLI prints one JSON envelope; the wrapper parses it.

| Envelope field | Payload field / handling |
|----------------|--------------------------|
| `response` | saved to `response_file`; `response_head`, `response_chars`. May be empty when the turn ended at a refused action |
| `status` | `status`; anything other than `SUCCESS` fails the call (exit `3`) |
| `conversation_id` | `session_id` |
| `denied_actions` (`[{action, display_name}]`, only when something was refused) | `denied_actions`, plus the warning `antigravity refused <n> action(s): ...` |
| `duration_seconds`, `num_turns`, `usage` | not copied; the wrapper reports its own `duration_sec` |

Stdout that is not a JSON envelope fails the call and is saved verbatim. The
payload also carries `model`, `family`, `effort`, `model_source`,
`catalog_source`, `access_mode`, `edits`, `warnings`, and `error`. Read
`warnings` and `denied_actions` before trusting `ok: true`: a run whose only
step was refused succeeds with an empty answer.

Exit codes: `0` ok; `1` bad arguments (unknown `--cli`, conflicting or refused
flags); `2` `agy` not on PATH or the plug-in profile invalid; `3` the run
failed, timed out, reported a non-`SUCCESS` status, violated `--read-only`, or
an explicit `--family` was unresolved.

## Verify Before Trusting

Apply the completion-verification guardrails in root `AGENTS.md`
("Guardrails (Completion Verification)"): run every acceptance check yourself,
inspect the files named in `edits` and `git diff`, and reject deleted, skipped
or weakened tests, swallowed exceptions, or hardcoded results. Re-delegate at
most once, then stop and ask the user.

## Removing the plug-in

Delete `.claude/skills/antigravity-system/`. The profile goes with it, so
`cli_consult.py --cli antigravity` exits `1` with
`unknown --cli 'antigravity'; installed: claude, ...`. No other skill is
rewritten. Known limit: `scripts/update.sh` restores the directory, because
`.claude/skills` is replaced wholesale by the template.

## Known Limits & Unverified Items

- Observations come from a handful of headless runs with agy 1.5.21 on one
  Google account; re-check after CLI updates.
- **Unverified**: the envelope shape of a failed (non-`SUCCESS`) run; whether a
  write-path run executes terminal commands without prompting (observed only
  through `--mode auto`'s fallback); behaviour on business or enterprise
  accounts; API-key authentication; `--conversation`/`--resume` in headless
  mode; whether the callee follows the `AGENTS.md` response structure
  unprompted on long tasks.
- Print mode cannot ask for approval: anything the mode does not allow is
  refused rather than failing the run.

## Language Protocol

Ask in English, receive in English, report to the user per
`.claude/rules/language.md`.
