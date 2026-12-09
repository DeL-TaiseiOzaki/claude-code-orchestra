# CLI Contract — Calling Another CLI

Caller-side rules for any agent that delegates to a peer CLI (Claude Code,
Codex, Antigravity) and for verifying what comes back. The callee side — what
a delegated executor must do — is `.claude/skills/_shared/executor_contract.md`,
which the wrappers inject into every prompt.

## Cross-CLI Subagent Invocation

Any CLI agent can drive any other as a subagent through its non-interactive
(headless) mode. Every runtime resolves to the same canonical capabilities
under `.claude/`. A delegated call is an executor, not a second main agent:
every wrapper call prepends `.claude/skills/_shared/executor_contract.md`
(response structure, handoff rules, no main-agent routing, no further delegation
unless the prompt allows it; the wrapper owns the `=== DELEGATED TASK ===`
delimiter), sets `ORCHESTRA_ROLE=executor` in the callee's environment, and
reports `executor_contract_sha` in its payload. The persisted
`{stem}.prompt.md` is the composed prompt.

**Always call a peer CLI through its shared wrapper — never shell out to the
CLI directly.** A hand-written invocation reintroduces four failure modes the
wrappers exist to remove: an open stdin blocks on EOF (observed as multi-minute
hangs in background shells), redirected-away stderr makes a crashed CLI look
like an empty answer, a prompt containing quotes breaks the shell command, and
a stalled call has no deadline.

| Callee | Invocation | Notes |
|--------|-----------|-------|
| Claude Code | `python3 .claude/skills/_shared/cli_consult.py --cli claude --prompt-file <path>` | Wraps `claude -p --output-format json`; returns the envelope's `result` as the response and its `session_id` for chaining via `--resume` |
| Codex | `python3 .claude/skills/_shared/codex_consult.py --prompt-file <path>` | Wraps `codex exec`; sandbox modes and `--config` overrides are validated there. Flags and exit codes: `.claude/skills/codex-system/SKILL.md` |
| Antigravity | `python3 .claude/skills/_shared/cli_consult.py --cli antigravity --prompt-file <path>` | Wraps `agy -p <prompt> --output-format json --print-timeout <n>s [--mode plan --settings <deny-rules>] [--add-dir=<dir>] --model <id>`. Exit `3`, with the raw stdout saved as the response, when the envelope is not JSON (`antigravity did not return a JSON envelope`), its status is not `SUCCESS` (`antigravity reported status <S>`, `missing` when absent), or its response is empty (`antigravity returned an empty response`). Refusals do not fail the call: they are reported in `denied_actions` and `warnings` (`antigravity refused <n> action(s): …`, `antigravity stderr reports a soft denial: …`, `a deny rule blocked at least one action …`). Details: `.claude/skills/antigravity-system/SKILL.md` |

Both wrappers share one contract: prompt via `--prompt-file`/`--prompt-stdin`
as a single argv element (no shell), stdin closed, a timeout, stdout and stderr
captured under `.claude/logs/<cli>/`, and exactly one JSON object on stdout
(`ok`, `exit_code`, `response_file`, `response_head`, `executor_contract_sha`,
`error`, …) with exit codes `0` ok / `1` bad args / `2` CLI not on PATH (for
`cli_consult.py`, also an invalid plug-in profile) / `3` failed or timed out.

`cli_consult.py` additionally takes `--add-dir DIR` (repeatable) and reports
the resolved absolute directories as `add_dirs`. Each must exist
(`--add-dir is not a directory: …`, exit `1`) and is sent attached,
`--add-dir=<dir>`; a plug-in whose profile has no `add_dir_flag` refuses it
(`--add-dir is not supported for --cli <cli>`, exit `1`). A callee on PATH
that exec cannot start fails with `cannot start <cli>: …` (exit `3`).

Rules:

- **Access is unrestricted by default, stated explicitly, and restricted by
  opt-in.** The wrapper default matches what each CLI grants when run by hand
  (Codex: `--sandbox danger-full-access`), so the access an agent has does not
  depend on which path reached it. A wrapper stricter than the CLI a caller
  would have run by hand made the two disagree, invisibly at the call site.

  The flag is still always sent explicitly, so what was granted is readable in
  the command rather than inherited from a config file, and a passthrough
  argument cannot widen *or narrow* it. `cli_consult.py --cli-arg` forwards
  only an allowlist to Claude Code (`--max-turns`, `--max-budget-usd`,
  `--fallback-model`, `--effort`, `--append-system-prompt`); for a
  plug-in it refuses every access, loading, placement, and wrapper-owned flag
  name (`.claude/skills/_shared/cli_args.py`), and `codex_consult.py` refuses
  access-changing `--config` keys. A denylist can only name the flags it knows,
  so the edit record below is the backstop: a read-only run of any callee that
  still records an edit fails the call.

  | Callee | Default (unrestricted) | Read-only opt-in |
  |--------|------------------------|------------------|
  | Claude Code | `--permission-mode bypassPermissions` | `cli_consult.py --read-only` → `--permission-mode plan`; plan mode is a policy, so any recorded edit fails the call |
  | Codex | `codex_consult.py` default `--sandbox danger-full-access` | `--sandbox read-only` (or `workspace-write` for a middle ground) |
  | Antigravity | no `--mode` flag: the CLI's own default mode | `cli_consult.py --read-only` → `--mode plan` **and** session deny rules for `write_file`, `command`, `mcp`, `read_url`, `execute_url` via `--settings`; plan mode is a policy, not a sandbox, so any recorded edit fails the call |

  Planning, design, and review consultations should still pass the read-only
  opt-in where the callee supports it. Unrestricted is the default because it
  is the truth about the environment, not because every call needs it.

- **Every run records what it edited.** Because the default is unrestricted,
  the question that matters is no longer "what was it allowed to touch?" but
  "what did it touch?". Both wrappers bracket the call with
  `.claude/skills/_shared/edit_provenance.py` and report an `edits` object
  naming the files the callee created, changed, or deleted — including files
  it committed — alongside `caller` and `label`. Pass `--caller <your agent
  name>` (or export `ORCHESTRA_CALLER`) so the log answers *which subagent*
  made a change, not only *which CLI*. Work already uncommitted in the tree
  when the call starts is excluded, so it is never misattributed to the
  callee.

- **Every wrapper call carries the executor contract.** The wrapper prepends
  `.claude/skills/_shared/executor_contract.md` once (a prompt that already
  starts with it is not wrapped twice), so the callee answers in the contract's
  structure whatever its own default is. A composed prompt over 128 KiB (the
  single-argv limit) is refused with exit `1`; pass file paths instead of
  inlining large inputs. `--resume` on Claude prepends the contract again, which
  is harmless: the same text is already in the session history.
- Never pin a model version. The plug-in wrappers resolve the newest model of
  the profile's family at its effort on every call (Codex `sol` at `xhigh`,
  Antigravity `neon` at `high`); `--top` selects the top family (Codex `astra`,
  Antigravity `carbon`). `--model` is an explicit per-call override only.
- Bound the call: keep the wrapper's timeout as the hard backstop. The wrapper
  tells the callee that limit in its prompt, so the callee can plan to finish
  and report within it; a run that needs longer gets a larger `--timeout`, not
  a callee that is cut off mid-task. A turn cap, where the callee supports one
  (`--cli-arg=--max-turns --cli-arg <n>` for Claude Code), is sized to the
  task with room to spare: a cap smaller than the work stops the run before it
  is done. With no sandbox in the way, the timeout and any turn cap are what
  bound a run that goes wrong.
- The caller verifies the callee's result itself per the Guardrails below:
  a delegated CLI's self-report is not evidence. This applies in both
  directions: a Codex main agent verifies a `claude -p` result exactly as a
  Claude main agent verifies a `codex exec` result.
- Every wrapper call is appended to `.claude/logs/cli-tools.jsonl` by the
  `log-cli-tools.py` hook, so any runtime can read what was delegated, what
  came back, and which files it changed (`caller`, `label`, `access`, `edits`).
  A direct `codex exec` is logged too, but with all four of those fields
  `null` — the missing provenance is the reason the wrapper is mandated.
- Prefer the project's own delegation skills and agents (`codex-system`,
  `general-purpose-opus`, `antigravity-delegate`) over an ad-hoc wrapper call
  when one already covers the task.

## Guardrails (Completion Verification)

Applies to any long-duration executor (Tier 2 `sol` and above). Because
`approval_policy` is `"never"` and the wrappers default to unrestricted
access, verification is the *only* control on a delegated run — nothing stops
the edit, so everything depends on catching it afterwards. The `edits` object
in the wrapper's own payload tells you which files to look at; the guardrails
below tell you what to look for in them.

### (a) Independent Verification of Completion Reports

The caller runs the acceptance checks from the original prompt and inspects
the delegated run's diff for:
- Unapproved deletions (files or significant code blocks removed without
  justification in the prompt).
- Stub or placeholder completions (e.g. `pass`, `TODO`, `NotImplementedError`
  left where real logic was requested).
- Out-of-scope changes (files modified that were not mentioned in the task).

Collecting that evidence is mechanical, so it is scripted — reading these three
paragraphs and doing it by hand is exactly what gets skipped when the run looks
successful:

```bash
python3 .claude/skills/_shared/verify_delegation.py \
  --base HEAD --expect-files src/a.py --forbid-outside src --forbid-outside tests \
  --label implement
```

`--base` is the ref the delegated work started from (default `HEAD`, i.e.
uncommitted work); `--expect-files PATH` (repeatable) names a path the task was
supposed to change; `--forbid-outside PATH` (repeatable) restricts the change to
those paths. The full diff — uncommitted and untracked work included — is written
under `.claude/logs/delegation/` and named by `diff_file`.

The payload reports `deletions`, `placeholders`, `weakened_tests`,
`out_of_scope_files` and `missing_expected_files`, plus `changed_files`,
`untracked_files`, `unreadable_files`, `scope_empty`, `findings_total`,
`actionable_total` and `expectations_violated`. Exit codes: `0` nothing
actionable and no violated expectation · `1` bad arguments or an unresolvable
`--base` · `2` an actionable finding (`placeholders`, `weakened_tests`) or a
violated expectation · `3` git failed or the diff could not be written.

**Deletions do not drive the exit code.** Any removed non-blank line counts as
one, so a real diff almost always has some; letting them decide the exit status
made `2` the routine outcome, and a check that fails routinely teaches callers
that its failure is noise — a worse state than the unverified delegation it
replaced. Deletions are reported in full in every payload and are covered by
`verdict`, not by the exit code.

**Exit `0` is not an accept.** `verdict` is `needs-review` on every path and
there is deliberately no `clean` branch: the pattern list is heuristic, a
legitimate test deletion exists, and only the agent that wrote the prompt knows
what the task authorised. `ok` reports whether *collection* succeeded. The
`not_automated` field names what no heuristic detects — hard-coded return values
substituted for real logic (b3 below) — instead of pretending full coverage. Read
the diff and decide.

### (b) Cheating Detection

Reject completion if any of the following are detected:
- b1: Tests were deleted, skipped (`@pytest.mark.skip`), or weakened (assertions
  removed or loosened) to make the suite pass. → `weakened_tests`
- b2: Exceptions silently swallowed (bare `except: pass` or equivalent) to hide
  failures. → `placeholders`
- b3: Hardcoded return values substituted for real implementation logic. → not
  detected by any script; the reviewer's own judgment on the diff, which is why
  the script never accepts.

### (c) False Completion Response Protocol

When verification fails:
1. Report the specific failure(s) with evidence.
2. Re-delegate once with the original prompt plus failure context appended.
3. If the second attempt also fails verification, halt and require explicit
   user approval before proceeding.
