---
name: antigravity-system
description: |
  Delegate to the Antigravity CLI (agy) as a Tier-1 peer executor through the
  shared wrapper `cli_consult.py --cli antigravity`. Routed work goes through
  the `antigravity-delegate` agent and is limited to three read-only uses:
  human-facing report drafts from supplied sources, careful video reading, and
  Japanese prose polishing. Call the wrapper directly only when the user
  explicitly asks for Antigravity or Gemini. Covers the model policy, access
  modes, result reading, and known limits.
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

Antigravity is a Tier-1 peer CLI executor (`.claude/rules/tiers.md`) with
exactly three routed uses, all read-only and all text-out, reached through the
`antigravity-delegate` agent (`.claude/agents/antigravity-delegate.md`):

- **R**: a human-facing report draft from a source set the caller supplies.
- **V**: careful reading of supplied video files (images and PDFs are read by
  Claude directly).
- **J**: Japanese prose polishing and proofreading.

It does not research missing facts, design software, review code, or write the
final reply to the user; any code, design, debugging, or review aspect stays
with Codex (`.claude/skills/codex-system/SKILL.md`). Call the wrapper directly
only when the **user** explicitly asks for Antigravity or Gemini. The Prompt
Contract and the verification rules are the same as for any delegated run:
`.claude/rules/cli-contract.md`.

## Prerequisites

- `agy` on PATH (`agy --version`), logged in once interactively; headless runs
  reuse the cached credentials and fail with `authentication required`
  otherwise. Do not install or log in on the user's behalf: report it.
- Missing `agy` → the wrapper exits `2` with an install hint.

## What the CLI Loads From This Repo

- Root `AGENTS.md`, auto-loaded as an always-on rule **[verified]**. It is the
  project's own document (identity, conventions, agent roles), not the
  callee's contract.
- The wrapper prepends `.claude/skills/_shared/executor_contract.md` to every
  prompt and sets `ORCHESTRA_ROLE=executor`; that contract (response structure,
  handoff rules, no further delegation) is what the callee follows.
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
| default (no flag) | no `--mode`, no `--settings` | The CLI's own default mode, the same as running `agy` by hand: it can edit files and run commands |
| `--read-only` | `--mode plan --settings <json>` | Plan mode **and** session deny rules for `write_file(*)`, `command(*)`, `mcp(*)`, `read_url(*)`, `execute_url(*)` (`cli.json`, see Profile Keys below). Any edit the wrapper still records fails the call (`ok: false`, exit `3`) |

Why both layers: plan mode is a **policy, not a sandbox** (the agent declines
edits by policy, and may write a plan artifact to its per-user data directory
outside the workspace); the deny rules are the hard block for writes, shell,
MCP, and URL fetch or execution (agy 1.5.14), and they keep a read-only run to
the supplied sources. Neither is a network boundary: `agy` has no deny action
for `search_web`, so web search stays available and a query can carry prompt
text off the machine. Never put secrets or credentials in a routed prompt.

Caveats:

- The combination `--mode plan --settings <json>` has not been run against a
  live `agy` yet (**unverified**). If a newer `agy` rejects `--settings`, the
  call fails closed (non-zero exit, wrapper exit `3`), not open. Roll back by
  removing `settings_flag` and `read_only_deny_rules` from `cli.json`.
- The edit check needs a git repository; outside one the wrapper cannot verify
  a read-only run and adds the warning `read-only run not verified: ...`.
- Do not pass `--mode auto` (the wrapper refuses `--mode` via `--cli-arg`
  anyway). On some accounts it is unavailable and silently falls back to a
  mode that edits files and runs commands.
- A refused action still exits `0` with `"status": "SUCCESS"`; the wrapper
  reports it in `denied_actions` and `warnings`, and does not fail the call by
  itself. A run that produced no answer at all does fail (below).
- `--add-dir DIR` (repeatable) declares an extra directory for the run, for
  media outside the repository. Each value must be an existing directory
  (otherwise exit `1`, `--add-dir is not a directory: <DIR>`); it is resolved
  to an absolute path, sent as `--add-dir=<dir>`, and reported as `add_dirs`.
  It is **not** a read boundary: `agy` 1.5.14 read `/tmp` without it.
- `--resume` is refused: `agy` accepts `--conversation` but does not restore
  history in print mode, so a multi-turn consultation re-sends its own context.
- `--cli-arg` refuses `--mode` and any other `...mode` flag, `--settings`,
  `--output-format`, `--model` (use the wrapper's `--model`, `--family` or
  `--top`), `--add-dir`, `--print-timeout`, `--log-file`, `--debug-file`,
  `--sandbox`, `--dangerously-*`, other permission, MCP, and settings flags,
  flags that load plug-ins, agents, or tools or detach the run, session flags
  (`--conversation`, `--resume`, `--continue`), remote flags, combined
  single-dash letters such as `-pc`, and a lone `--`. Use the wrapper's own
  flags; the rules live in `.claude/skills/_shared/cli_args.py`.
- A composed prompt over 128 KiB is refused with exit `1`; pass file paths
  instead of inlining large drafts.
- Each run leaves conversation and log artifacts under
  `~/.gemini/antigravity-cli/`.

## Invocation

Write the prompt to a file (Prompt Contract: objective, constraints, relevant
files, acceptance checks, output format) and call the wrapper from the
repository root. Pass `--caller <your agent name>` so the edit record names you.

Direct call the user asked for (read-only):

```bash
python3 .claude/skills/_shared/cli_consult.py --cli antigravity --read-only \
  --prompt-file /path/to/prompt.md --label user-request --caller <agent-name>
```

Implementation (default access):

```bash
python3 .claude/skills/_shared/cli_consult.py --cli antigravity \
  --prompt-file /path/to/prompt.md --label implement-x --caller <agent-name>
```

Top family (only when the user asks for it):

```bash
python3 .claude/skills/_shared/cli_consult.py --cli antigravity --top --read-only \
  --prompt-file /path/to/prompt.md --label top-family
```

Routed call (what `antigravity-delegate` runs), with media outside the repo:

```bash
python3 .claude/skills/_shared/cli_consult.py --cli antigravity --read-only \
  --prompt-file /path/to/prompt.md --label report-draft \
  --caller antigravity-delegate --add-dir /abs/media
```

The wrapper sends `agy -p <prompt> --output-format json --print-timeout <n>s
[--mode plan --settings <json>] [--add-dir=<dir>] --model <id>`: the prompt is
the value of `-p`, the CLI's own print timeout is 15 s below the wrapper's
`--timeout` (default 900 s, never below 1 s), and `<json>` is one compact argv
element, `{"permissions":{"deny":[...]}}`. If exec itself fails (for example
the resolved `agy` is not executable), the call fails with exit `3` and
`cannot start antigravity: <OS error>`.

Observed behaviour (agy 1.5.21, scratch git repository, one account):

| Wrapper call | File edit | Terminal command | Notes |
|--------------|-----------|------------------|-------|
| `--read-only` (`--mode plan`, agy 1.5.21, before deny rules were added) | not made | refused | Asked to create a file and run `ls`: no file, `denied_actions` listed the command, `ok: true` with a warning. The agent may write a plan artifact to its per-user data directory outside the workspace |
| session deny rules alone (agy 1.5.14) | refused | refused | The only hard block for writes; plan mode alone wrote into the agent's per-user data directory |
| `--read-only` as sent now (`--mode plan` plus `--settings`) | not observed | not observed | **Unverified** combination; see the caveat above |
| default (no `--mode`) | made | not observed through the wrapper | Asked to append one line: `edits.changed_files` named exactly that file |
| (`--mode accept-edits`, not exposed) | made | refused | Earlier direct observation; the wrapper has no flag for it |
| (`--mode auto`, refused) | made | ran | stderr: `--mode auto is not available for this account; continuing in the default mode` |

### Profile Keys

`cli.json` `headless` declares this argv. Three keys are optional and are
validated by `python3 .claude/skills/_shared/model_resolver.py --check-profiles`
(an invalid profile makes the wrapper exit `2`):

| Key | Rule |
|-----|------|
| `settings_flag` + `read_only_deny_rules` | Both or neither. The rules are a list of 1–16 strings, each matching `[a-z_]{1,32}\(\*\)` (one tool, every argument), and need a non-null `read_only_args`. They are sent only on `--read-only`, after `read_only_args` |
| `add_dir_flag` | The flag each `--add-dir` value is attached to (`<flag>=<abs dir>`). Without it, `--add-dir` fails with exit `1`, `--add-dir is not supported for --cli <cli>` |

## Reading the Result

The CLI prints one JSON envelope; the wrapper parses it.

| Envelope field | Payload field / handling |
|----------------|--------------------------|
| `response` | saved to `response_file`; `response_head`, `response_chars`. An empty response fails the call (exit `3`, `antigravity returned an empty response`) |
| `status` | `status`; anything other than `SUCCESS` fails the call (exit `3`, `antigravity reported status <S>`, where `<S>` is `missing` when the envelope has none) |
| `conversation_id` | `session_id` |
| `denied_actions` (`[{action, display_name}]`, only when something was refused) | `denied_actions` (always a list), plus the warning `antigravity refused <n> action(s): ...` |
| soft-deny markers in stderr (`auto-denied`, `no output produced`) | the warning `antigravity stderr reports a soft denial: <first such line, up to 240 chars>` |
| the response marker `Matches user-configured deny rule` | the warning `a deny rule blocked at least one action (quoted in the response); check that the answer is complete` |
| `duration_seconds`, `num_turns`, `usage` | not copied; the wrapper reports its own `duration_sec` |

Stdout that is not a JSON object fails the call (exit `3`, `antigravity did
not return a JSON envelope`). On **any** envelope failure (not JSON, a
non-`SUCCESS` status, or an empty response) `response_file` holds the raw
stdout verbatim instead of the parsed answer, so the evidence is never lost.
The payload also carries `model`, `family`, `effort`, `model_source`,
`catalog_source`, `access_mode`, `add_dirs`, `executor_contract_sha`, `edits`,
`warnings`, and `error`. Read `warnings` and `denied_actions` before trusting
`ok: true`: a refusal is reported, not failed, and a refused read can leave the
answer incomplete even though a response came back.

Exit codes: `0` ok; `1` bad arguments (unknown `--cli`, conflicting or refused
flags, a missing `--add-dir` directory, a composed prompt over 128 KiB); `2`
`agy` not on PATH or the plug-in profile invalid; `3` `agy` could not be
started, failed, timed out, reported a non-`SUCCESS` status, returned an empty
or unparseable response, violated `--read-only`, an explicit `--family` was
unresolved, the executor contract was unreadable, or a log file could not be
written.

## Verify Before Trusting

Apply the completion-verification guardrails in
`.claude/rules/cli-contract.md` ("Guardrails (Completion Verification)"): run
every acceptance check yourself, inspect the files named in `edits` and
`git diff`, and reject deleted, skipped or weakened tests, swallowed
exceptions, or hardcoded results. Re-delegate at most once, then stop and ask
the user.

## Removing the plug-in

Delete `.claude/skills/antigravity-system/`. The profile goes with it, so
`cli_consult.py --cli antigravity` exits `1` with
`unknown --cli 'antigravity'; installed: claude, ...`. The
`antigravity-delegate` agent then fails with that exit `1` and reports it. No
other skill is rewritten. Known limit: `scripts/update.sh` restores the
directory, because `.claude/skills` is replaced wholesale by the template.

## Known Limits & Unverified Items

- Observations come from a handful of headless runs with agy 1.5.21 on one
  Google account; re-check after CLI updates.
- **Unverified**: the envelope shape of a failed (non-`SUCCESS`) run; whether a
  write-path run executes terminal commands without prompting (observed only
  through `--mode auto`'s fallback); behaviour on business or enterprise
  accounts; API-key authentication; `--conversation`/`--resume` in headless
  mode; the combined `--mode plan --settings` read-only invocation against a
  live `agy`; whether the callee follows the executor contract's response
  structure unprompted on long tasks.
- Print mode cannot ask for approval: anything the mode does not allow is
  refused rather than failing the run.

## Language Protocol

Ask in English, receive in English, report to the user per
`.claude/rules/language.md`.
