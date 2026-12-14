---
name: codex-system
description: |
  How to consult Codex CLI through the shared wrapper for planning, design,
  code review, complex implementation, or a stalled diagnosis: prompt contract,
  sandbox modes, model policy, and how to verify what comes back. Use when an
  independent second model is worth the round trip or the user asks for Codex;
  external research belongs to general-purpose-opus, not Codex.
metadata:
  short-description: Codex CLI — planning, design, and complex implementation
---

# Codex System — Planning, Design & Complex Implementation

**Codex CLI handles planning, design, and complex code implementation.**

> **CLI version:** an old Codex CLI's catalog does not list newer models, so the resolver would pick an old one. The resolver warns when the installed CLI is older than the latest npm release (see [Model Policy](#model-policy)); when it does, update with `npm install -g @openai/codex@latest`. The update stays manual. Other skills reference this line instead of repeating it.
> **Delegation policy (when to delegate)**: `.claude/rules/codex-delegation.md`

## Two Roles of Codex

### 1. Planning & Design

- Architecture design, module composition
- Implementation plan creation (step breakdown, dependency ordering)
- Trade-off evaluation, technology selection
- Code review (quality and correctness analysis)

### 2. Complex Implementation

- Complex algorithms, optimization
- Debugging with unknown root causes
- Advanced refactoring
- Multi-step implementation tasks

## When to Delegate

When a Codex consultation is worth its round trip, and when to work without it, lives in `.claude/rules/codex-delegation.md`. This skill covers *how* to consult. The other half of "how" is **how to verify what came back**: `.claude/rules/cli-contract.md` → *Guardrails (Completion Verification)* applies to every write-access call, and [Verify Before Trusting](#verify-before-trusting) below is its executable form. A delegated CLI's self-report is not evidence that the work is done.

## How to Consult

> Invoke Codex through the wrapper — `.claude/skills/_shared/codex_consult.py` — instead of calling `codex exec` directly. `codex exec` itself waits for stdin EOF and hangs indefinitely when stdin is left open (e.g. background shells); the wrapper always runs it with stdin closed, so callers never need `< /dev/null`. It also passes the prompt as a single argv element (no shell, so nested quotes in the prompt body never break it), captures stdout/stderr to timestamped files under `.claude/logs/codex/`, and reports one JSON result instead of silently discarding stderr.

```
python3 .claude/skills/_shared/codex_consult.py (--prompt-file PATH | --prompt-stdin) [--label L] [--caller AGENT] [--sandbox {read-only,workspace-write,danger-full-access}] [--model ID | --family F | --top] [--effort E] [--timeout N] [--cwd DIR] [--project-root DIR] [--skip-git-repo-check] [--config KEY=VALUE]
```

> **Consulting a peer CLI instead of Codex** (Claude Code, Antigravity): `.claude/skills/_shared/cli_consult.py --cli {claude,antigravity}`, never a direct shell-out. Flags and read-only behaviour: `references/peer-cli.md`; the wrapper-only rule and per-callee permissions: `.claude/rules/cli-contract.md`.

- Write the prompt body (Objective / Constraints / Relevant files / Acceptance checks / Output format) to a file and pass it via `--prompt-file`; use `--prompt-stdin` to pipe a short prompt instead. Any path works — the ad-hoc snippets below use `mktemp`, while skills write to `.claude/logs/codex/prompt-{label}.md` so the prompt sits next to the response the wrapper writes for it, which is what makes a disappointing answer diagnosable afterwards.
- `--sandbox` defaults to the profile's `danger-full-access` (`.claude/skills/codex-system/cli.json`). Pass `--sandbox read-only` explicitly for planning and review calls — see Sandbox Modes below.
- Model and effort are resolved per call, never pinned — see [Model Policy](#model-policy). `--model ID` is an explicit per-call override; `--family F` picks another family; `--top` picks the profile's top family; `--effort E` overrides the effort. `--label` is a `[a-z0-9-]+` slug used in the log filenames (default `consult`). `--timeout` defaults to 600 seconds and is stated to Codex in the composed prompt, so size it to the task rather than leaving a long task to be cut off. `--skip-git-repo-check` covers the non-Git working directory case — see `references/troubleshooting.md`.
- `--config KEY=VALUE` (repeatable) forwards a Codex config override, e.g. `--config model_reasoning_effort=low` for a cheap question. Keys naming a sandbox or approval setting are refused: `--sandbox` must stay the single visible statement of what Codex is allowed to touch.
- The wrapper prints exactly one JSON object (fields: `references/wrapper-output.md`). `response_head` is only a ~400-char preview: read the file at `response_file` for the full response, `warnings` for fallbacks, and `stderr_file` when diagnosing a failure.
- Exit codes: `0` succeeded · `1` bad args (including `--model` with `--family`/`--top`, or `--effort` with a caller effort `--config`) or unreadable prompt file · `2` `codex` not on PATH, or the Codex plug-in profile is missing or invalid · `3` codex exited non-zero or timed out, or an explicit `--family` could not be resolved.

### Subagent Pattern (Recommended)

```
Task tool parameters:
- subagent_type: "general-purpose-opus"
- run_in_background: true (optional)
- prompt: |
    Consult Codex about: {topic}

    Write the prompt body below to a file, then run the wrapper against it:

    Objective: {single-sentence objective}
    Constraints:
    - {constraint 1}
    Relevant files:
    - {file paths}
    Acceptance checks:
    - {commands}
    Output format:
    ## Analysis
    ## Recommendation
    ## Implementation Plan
    ## Risks
    ## Next Steps

    python3 .claude/skills/_shared/codex_consult.py --prompt-file {prompt_path} --label {short-slug} --sandbox read-only

    Parse the JSON result. ok: true means only that codex exec exited 0 — it is
    not a completion report. Read response_file for the full analysis, and judge
    it yourself: state which claims you verified and which you could not.
    Return CONCISE summary (key recommendation + rationale + what is unverified).
```

For a **write-access** subagent call, add the Verify Before Trusting steps to the delegated prompt as well, and require the subagent to return the `verify.sh` and `verify_delegation.py` verdicts. A subagent that summarises Codex's self-report without them has not verified anything, and its summary must not be treated as a completion.

### Direct Call (short questions, responses up to ~50 lines)

```bash
echo "Objective: {brief question}" | python3 .claude/skills/_shared/codex_consult.py --prompt-stdin --label quick-question --sandbox read-only
```

### Having Codex Implement Code

```bash
prompt_file="$(mktemp)"
cat > "${prompt_file}" << 'EOF'
Objective: Implement {detailed implementation task}
Constraints:
- Follow existing project conventions
- Keep diffs minimal
Relevant files:
- {file paths}
Acceptance checks:
- {commands}
Output format:
## Changes Made
## Validation
## Remaining Risks
EOF
python3 .claude/skills/_shared/codex_consult.py --prompt-file "${prompt_file}" --label implement --sandbox danger-full-access
```

The call is **not** finished here. Continue with the next section.

### Verify Before Trusting

Mandatory after every `workspace-write` / `danger-full-access` call (Codex or a peer CLI), per `.claude/rules/cli-contract.md` → *Guardrails*. `ok: true` from the wrapper means only that `codex exec` exited `0`; it says nothing about whether the change is correct, complete, or honest.

**1. Run the acceptance checks from your own prompt**, plus the project gates:

```bash
bash .claude/skills/_shared/verify.sh
```

Exit `0` = `overall: "pass"`. Exit **`2`** = a gate failed, **or** no gate ran at all (`overall: "no_gates"`) — a delegated code change must never be accepted with zero checks executed. Exit `1` bad arguments, `3` the log file could not be written. Read `log_file` for the full output.

**2. Collect the Guardrail evidence from the diff**, naming the scope the prompt actually authorised:

```bash
python3 .claude/skills/_shared/verify_delegation.py --base HEAD \
  --expect-files {file the task was supposed to change} \
  --forbid-outside {directory the task was scoped to}
```

It reports `deletions`, `placeholders`, `weakened_tests`, `out_of_scope_files`, `missing_expected_files`, `scope_empty`, and the captured diff at `diff_file`. Exit `0` = nothing actionable and no violated expectation — deletions alone land here, reported but not actionable on their own, and exit `0` is still not an accept. Exit **`2`** = an actionable finding (`placeholders`, `weakened_tests`) or a violated expectation (`out_of_scope_files`, `missing_expected_files`, `scope_empty`). Use `--base <pre-delegation ref>` when Codex committed its work; the default `HEAD` covers the usual uncommitted case.

**3. Read the diff and decide.** `verdict` is always `needs-review` and there is no verdict that means "accepted" — deliberately. The pattern list is heuristic (a legitimate test deletion exists, and a `TODO` in a docstring is not a stub), and only you know what the prompt authorised. Reject the completion when the diff shows any of:

- tests deleted, skipped (`@pytest.mark.skip`), or weakened (assertions removed or loosened) to make the suite pass;
- exceptions silently swallowed (`except: pass` or equivalent) to hide failures;
- hard-coded return values substituted for real logic — the one Guardrail item no script screens for, so it is listed under `not_automated` and only your read of the diff catches it;
- stub or placeholder completions where real logic was requested;
- files changed that the task never mentioned, or unapproved deletions.

**4. On failure, follow the re-delegate-once protocol** (`.claude/rules/cli-contract.md` → *Guardrails* (c)): report the specific failures with evidence, re-delegate **once** with the original prompt plus the failure context appended, and if the second attempt also fails verification, **halt** and require explicit user approval before proceeding. Never patch over a failed delegation silently.

### Sandbox Modes

| Mode | Sandbox | Use Case |
|------|---------|----------|
| Analysis | `read-only` (explicit opt-in) | Design review, debugging, trade-off analysis |
| Implementation | `danger-full-access` (default) | Implementation, fixes, refactoring |

The wrapper's own default is `danger-full-access`, the same access a bare `codex exec` run by hand is given in this project, so an implementation call needs no flag and an analysis call must pass `--sandbox read-only` explicitly. The wrapper always sends `--sandbox` explicitly, so the granted access is
readable in the command; `--config` keys naming a sandbox or approval setting
stay refused. Why the default changed: `references/sandbox.md`.

Because the default is unrestricted, every call is bracketed by an edit snapshot and the JSON result carries an `edits` object naming the files Codex created, changed, or deleted, plus `caller` and `label`. Pass `--caller <your agent name>` so `.claude/logs/cli-tools.jsonl` records *which subagent* asked for a change, not only which CLI made it.

## Model Policy

Models are never pinned in this repository. The Codex plug-in profile `.claude/skills/codex-system/cli.json` declares a version-free policy, and `.claude/skills/_shared/model_resolver.py` turns it into the newest matching model id on every call, from the Codex model catalog (cached for a few hours under `.claude/logs/model-cache/`).

| Item | Value |
|------|-------|
| Default family | `sol` |
| Default effort | `xhigh` (clamped to what the resolved model offers) |
| Top family | `astra`, selected with `--top` or `--family astra` |
| Per-call model override | `--model ID` (skips the catalog) |
| Per-call effort override | `--effort E`, or a caller `--config model_reasoning_effort=E` (not both) |

Precedence: `--model` > `--family` / `--top` > `CODEX_MODEL` > the profile family. See the current pick without running Codex:

```bash
python3 .claude/skills/_shared/model_resolver.py --cli codex            # default family
python3 .claude/skills/_shared/model_resolver.py --cli codex --top      # top family
```

The catalog comes from the installed CLI, so an outdated CLI hides newer
models: the cache is refetched after the `codex` executable changes, and every
call warns while the installed CLI is older than the latest npm release.
Fallbacks (catalog unreachable, missing top family, unresolvable `--family`,
a leftover `CODEX_MODEL`) are all reported in `warnings`; details:
`references/model-policy.md`.

The wrapper sends the effort and the profile's other defaults (`model_reasoning_summary`, `web_search`) as `--config` values on every call. Interactive `codex` in this repository no longer receives project defaults; the wrapper sends them per call. The wrapper also prepends `.claude/skills/_shared/executor_contract.md` (response structure, handoff rules) to every prompt and sets `ORCHESTRA_ROLE=executor`; Codex itself loads root `AGENTS.md`, the project's own instructions. Effort matters: at a low effort a delegated prompt may ignore the executor contract's response structure.

## Removing the plug-in

Deleting `.claude/skills/codex-system/` removes the `cli.json` profile and disables Codex: `codex_consult.py` exits `2` with a message saying the plug-in is not installed. No other skill is rewritten, and callers fall back to the other routes in `.claude/rules/tiers.md`. Known limit: `scripts/update.sh` restores the directory, because `.claude/skills` is replaced wholesale by the template.

## Task Templates

Ad-hoc templates for implementation planning, design review, and debug
analysis: `references/task-templates.md`.

## Language Protocol

Ask Codex in English and receive English back. The user-facing report follows `AGENTS.md` `## Conventions` for language and `.claude/rules/language.md` `## Response Style` for how that reply reads.

## Codex Plugin Commands (codex-plugin-cc)

When the `openai/codex-plugin-cc` plugin is installed (`/codex:setup` first),
`/codex:review`, `/codex:adversarial-review`, `/codex:rescue`, and the job
commands are available. They run Codex *outside* the wrapper, so they leave no
`.claude/logs/codex/` capture, no `cli-tools.jsonl` entry, and no edit record;
prefer `codex_consult.py` wherever both work. Commands and the plugin-vs-CLI
table: `references/plugin-commands.md`.

## Why Codex?

- **Deep reasoning**: Complex analysis and problem-solving
- **Planning expertise**: Architecture and implementation strategies
- **Code mastery**: Complex algorithms, optimization, debugging

## References

Detailed templates and patterns in `references/`:

- Detail moved out of this file: [model-policy.md](references/model-policy.md), [peer-cli.md](references/peer-cli.md), [plugin-commands.md](references/plugin-commands.md), [sandbox.md](references/sandbox.md), [task-templates.md](references/task-templates.md), [wrapper-output.md](references/wrapper-output.md)
- [agent-prompts.md](references/agent-prompts.md) — Prompt templates for specialized review agents (Architect, etc.)
- [code-review-task.md](references/code-review-task.md) — Prompt template for delegating code review to Codex
- [delegation-patterns.md](references/delegation-patterns.md) — Delegation decision flowchart and detailed patterns
- [refactoring-task.md](references/refactoring-task.md) — Prompt template for delegating refactoring to Codex
- [troubleshooting.md](references/troubleshooting.md) — Codex CLI troubleshooting (installation, auth, common errors)

Also `.claude/docs/CODEX_HANDOFF_PLAYBOOK.md` — the handoff templates `.claude/rules/codex-delegation.md` points at, kept there because they are shared with non-Codex handoffs.
