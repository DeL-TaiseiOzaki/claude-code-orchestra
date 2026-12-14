# claude-code-orchestra

![Claude Code Orchestra](./summary.png)

Multi-Agent AI Development Environment

```
Claude Code (Orchestrator) ─┬─ Sonnet Subagents (Routine Implementation)
                             ├─ Opus Subagents (Research, Analysis, Difficult Implementation)
                             ├─ Codex CLI (Planning & Complex Code)
                             └─ Antigravity CLI (Reports, Video Reading, Japanese Polishing; optional)
```

## Quick Start

Confirm that Claude Code and Codex CLI are installed and authenticated first
(Antigravity is optional, see Prerequisites):

```bash
claude --version && codex --version
agy --version   # optional: only the three Antigravity-routed uses need it
```

The wrappers, hooks, and scripts run under `python3` and need **Python >= 3.10**
(see [Python](#python)).

### New Project

Create a repository with GitHub's **Use this template** button, clone it, then run:

```bash
claude
```

Run `/start-project` inside Claude Code. It detects the project stack, converts
root `AGENTS.md` into the project's own instructions, and populates the design
document (see [`/start-project`](#start-project--project-setup)). Do **not** run
Claude Code's built-in `/init`: it creates `CLAUDE.md`, which stops Claude Code
from loading `AGENTS.md`.

### Existing Project

Run this from the root of an existing Git repository:

```bash
template_dir="$(mktemp -d)"
git clone --depth 1 https://github.com/DeL-TaiseiOzaki/claude-code-orchestra.git "$template_dir"
bash "$template_dir/scripts/install.sh" . && rm -rf "$template_dir"
```

The installer preserves project-owned files such as `README.md` and `VERSION`,
and installs the root `AGENTS.md` skeleton. Existing `CLAUDE.md`,
`CLAUDE.local.md`, and `.claude/CLAUDE.md` files are copied to
`.orchestra-backup-instructions-<timestamp>-<pid>/` and removed, because any of
them stops Claude Code from loading `AGENTS.md`. An existing `AGENTS.md` is
replaced while it is a version the template shipped, kept once `/start-project`
has converted it, and otherwise backed up the same way before the skeleton
replaces it. Each backup is printed and recorded under
`## Pending Instruction Merge` in `.claude/STATE.md` with a label such as
`template copy, no merge needed`, `legacy symlink to AGENTS.md, no merge
needed`, or `project instructions, review for merge into AGENTS.md`;
`/start-project` offers to merge the reviewed content into `AGENTS.md`. Template-owned path
conflicts stop the install before changes are made. After reviewing the reported
paths, `--force` can be used to back them up under `.orchestra-backup-*/` and
replace them.

An existing `.claude/settings.json` is never overwritten. When a manual merge is
needed, the installer writes `.claude/settings.orchestra.json`; merge the required
settings and delete the candidate before starting Claude Code.

Then start Claude Code and run `/start-project` inside it:

```bash
claude
```

### AGENTS.md Loading

Root `AGENTS.md` is the only always-loaded instruction file, and it belongs to
the project; the template ships no `CLAUDE.md`. Claude Code reads `AGENTS.md`
only when no `CLAUDE.md`, `CLAUDE.local.md`, or `.claude/CLAUDE.md` exists in the
working directory or any of its parents. `install.sh` and `update.sh` back up and
remove such files inside the project, and warn about ones in parent
directories; `scripts/check.sh` and `/start-project` fail while the project has
one.

Manual fallback, only where `AGENTS.md` loading is unavailable (an older Claude
Code, or a setup where the loader is disabled): create a root `CLAUDE.md` whose
only line is `@AGENTS.md`. It imports `AGENTS.md` instead of shadowing it, so the
installer, the updater, and `check.sh` leave it in place. The same file under
`.claude/` does not work: its import would resolve to `.claude/AGENTS.md`.

### Claude Code–only Edition

The [`claude-only`](https://github.com/DeL-TaiseiOzaki/claude-code-orchestra/tree/claude-only)
branch is a variant that does not use Codex CLI or Antigravity: Codex's planning,
design, review, and debugging roles are handled by Claude Opus subagents, so only
`claude` needs to be installed. Install it into an existing Git repository with:

```bash
template_dir="$(mktemp -d)" && git clone --depth 1 --branch claude-only https://github.com/DeL-TaiseiOzaki/claude-code-orchestra.git "$template_dir" && bash "$template_dir/scripts/install.sh" . && rm -rf "$template_dir"
```

For a new project, run the same command in a freshly initialized repository
(`git init`), then start `claude` and run `/init`. That branch keeps its own
`/init` skill and does not include the project-owned `AGENTS.md` described
here.

## Prerequisites

### Claude Code

```bash
npm install -g @anthropic-ai/claude-code
claude login
```

### Codex CLI

```bash
npm install -g @openai/codex
codex login
```

### Antigravity CLI (Optional)

Antigravity is a second peer executor with exactly three routed uses: drafting a
human-facing report from a source set you supply, careful reading of video
files, and Japanese prose polishing. The main agent reaches it through the
`antigravity-delegate` agent, which always calls
`.claude/skills/_shared/cli_consult.py --cli antigravity --read-only`. Install
the CLI so that `agy` is on `PATH`, and run `agy` once interactively to sign in.
Without it the template works as before; only those three uses are unavailable.

### Python

The shared wrappers (`.claude/skills/_shared/`), hooks, and scripts run under
`python3` and need **Python >= 3.10**. If the system `python3` is older, put a
newer interpreter first on `PATH` (for example one from `uv python install`).
Python 3.10 has no built-in TOML parser: install `tomli` there, or use a newer
Python, so stack detection, the repository catch-up scan, and the library
inventory can read `pyproject.toml`. Without either, those features report a
warning and continue without the TOML data.

### System Tools

The installer and updater require `git` and standard Unix shell tools; the
wrappers and helper scripts require `python3`. `rsync` is not required.

### Codex Plugin for Claude Code (Optional)

A plugin that lets you use Codex directly from Claude Code. Simplifies code review and task delegation.

```bash
# Run inside Claude Code
/plugin marketplace add openai/codex-plugin-cc
/plugin install codex@openai-codex
/reload-plugins
/codex:setup
```

**Available commands:**
- `/codex:review` — Code review
- `/codex:adversarial-review` — Design challenge review
- `/codex:rescue` — Task delegation
- `/codex:status` / `/codex:result` / `/codex:cancel` — Job management

### Keeping AI CLIs Up to Date

Claude Code and Codex CLI both release frequently — model names, flags, and sandbox semantics drift between minor versions. **Update both before each working session.**

```bash
# Claude Code (built-in self-update)
claude update

# Codex CLI
npm install -g @openai/codex@latest
```

Keep `agy` current as well when you use Antigravity: the wrapper cannot check
its latest version for you.

Confirm versions afterward:

```bash
claude --version && codex --version
```

### Models

No model version is pinned anywhere in this repository. Each external CLI
declares a version-free policy (a model family and a reasoning effort) in its
plug-in profile, and the wrappers resolve the newest model of that family from
the CLI's own model catalog on every call, so a new model release needs no edit
here.

| CLI | Default family | Default effort | Top family (`--top`) |
|-----|----------------|----------------|----------------------|
| Codex (`codex_consult.py`) | `sol` | `xhigh` | `astra` |
| Antigravity (`cli_consult.py --cli antigravity`) | `neon` | `high` | `carbon` |

The effort is clamped to what the resolved model offers. Antigravity model ids
embed the effort, so the wrapper picks the id with the requested effort.

See what a call would use, without running the CLI:

```bash
python3 .claude/skills/_shared/model_resolver.py --cli codex
python3 .claude/skills/_shared/model_resolver.py --cli antigravity --top
```

The JSON shows `model`, `family`, `effort`, where the catalog came from
(`catalog_source`), and any `warnings`. The catalog is cached for a few hours
under `.claude/logs/model-cache/` (git-ignored); `model_resolver.py --refresh`
forces a fetch.

The catalog comes from the installed CLI, and an old CLI does not list newer
models. Keep the CLIs current. The cache is refetched automatically when the CLI
executable changes, for example after an upgrade. For Codex, every call also warns
while the installed CLI is older than the latest npm release, and the resolver
JSON shows `cli_version` and `latest_cli_version`. The warning names the update
command; nothing is updated automatically.

Per-call overrides on both wrappers, in order of precedence:

1. `--model ID` uses exactly that id and skips the catalog.
2. `--family F` or `--top` selects a family (`--top` is the profile's top
   family). They cannot be combined with `--model` or with each other.
3. `--effort E` overrides the effort. For Codex it cannot be combined with a
   caller `--config model_reasoning_effort=...`; for Antigravity it cannot be
   combined with `--model`.

Codex additionally honors the `CODEX_MODEL` environment variable below the
per-call flags and above the profile family. If the catalog cannot be reached,
a stale cache is used; with no cache the model flag is omitted and the CLI runs
its own default model, with a warning in the result. An explicit `--family`
that cannot be resolved fails the call instead.

Older installations carry `env.CODEX_MODEL` in `.claude/settings.json`. It
still works: Codex runs on that exact model, and every call reports a warning
that the model is pinned. Remove the key to follow the newest `sol` again.
`install.sh` and `update.sh` print the same warning and never edit
`.claude/settings.json`.

Interactive `codex` in this repository no longer receives project defaults
(effort, reasoning summary, web search); the wrapper sends them on every call.
Set your own defaults in `~/.codex/config.toml` if you want them interactively.

Claude subagent routing is explicit in `.claude/agents/`: `general-purpose-sonnet`
and `general-purpose-opus` pin their own model aliases in frontmatter. Unspecified
subagents default to Sonnet through `.claude/settings.json`
(`env.CLAUDE_CODE_SUBAGENT_MODEL`).

Peer CLI agents are reached through `.claude/skills/_shared/cli_consult.py`,
which supports Claude Code (`--cli claude`) and Antigravity (`--cli
antigravity`, headless `agy -p <prompt> --output-format json`). Gemini CLI
support was removed. The main agent routes only the three Antigravity uses to
it, through `antigravity-delegate` and always read-only; see
`.claude/rules/delegation.md`.

### CLI Plug-ins

Each external CLI is a self-contained plug-in directory under
`.claude/skills/<cli>-system/`:

```
.claude/skills/codex-system/          SKILL.md  cli.json
.claude/skills/antigravity-system/    SKILL.md  cli.json
```

`SKILL.md` tells callers how to use the CLI; `cli.json` is the machine-readable
profile the wrappers and `model_resolver.py` read (executable name, wrapper,
model family and effort, top family, and per-CLI flags). The template ships no
`.agents/`, `.codex/`, or `.gemini/` directory; a project may still keep its own
files in those native folders.

- **Add a CLI**: create `.claude/skills/<cli>-system/` with a `SKILL.md` and a
  `cli.json` that uses the headless wrapper `cli_consult.py` (the `headless`
  section describes how to call it), then run
  `python3 .claude/skills/_shared/model_resolver.py --check-profiles` to
  validate every profile. Unknown keys are errors, so typos fail loudly.
- **Remove a CLI**: delete its `<cli>-system/` directory. For Codex,
  `codex_consult.py` then exits with code 2 and a message that the plug-in is not
  installed; no other skill changes.
- **Known limits**: `scripts/update.sh` replaces the template's own skill
  directories wholesale, so it restores a shipped plug-in you deleted. A plug-in
  you added yourself (a directory under `.claude/skills/` that the template does
  not ship and that contains a `cli.json`) is carried over unchanged and listed
  in the update summary; other project-added skill directories are not
  preserved. Antigravity `--read-only` sends `--mode plan`, which is enforced by
  policy rather than a sandbox, plus session deny rules for writes, shell
  commands, MCP, and URL fetches (`--settings`); the wrapper also fails a
  read-only call that recorded any edit. The combination has not been run
  against a live `agy` yet; if `agy` rejects it, the call fails rather than
  running unrestricted. Web search cannot be denied, so never put secrets in a
  routed prompt.

## Architecture

The normative orchestration policy and the complete agent/skill overview live in
`.claude/rules/orchestration.md` (main agent only). Root `AGENTS.md` is the
project's own thin bootstrap that every runtime auto-loads,
`.claude/rules/cli-contract.md` holds the cross-CLI and completion-guardrail
rules, and `.claude/rules/tiers.md` carries the stable tier details.
Claude Code is the initial main agent. If the user asks to promote Codex,
Antigravity, or another runtime, follow `.claude/docs/change_main.md`. The diagram
below is a non-normative overview of the default setup.

```
┌─────────────────────────────────────────────────────────────┐
│       Claude Code (Orchestrator — Opus, 1M context)         │
│       → Context conservation is top priority                │
│       → Handles user interaction, coordination, concise edits│
│                          │                                  │
│  ┌───────────────────────┼──────────────────────────────┐   │
│  │  Tier 1 — Default     │                              │   │
│  │  ┌────────────────────┴─────────────────────────┐    │   │
│  │  │ general-purpose-sonnet: routine impl.        │    │   │
│  │  │ general-purpose-opus: research / hard impl.  │    │   │
│  │  │ codex-debugger: error analysis               │    │   │
│  │  │ antigravity-delegate: reports / video / JA   │    │   │
│  │  └──────────────────────────────────────────────┘    │   │
│  │                       │                              │   │
│  │  ┌────────────────────┴─────────────────────────┐    │   │
│  │  │ Tier 2 — Sol                                 │    │   │
│  │  │ Codex CLI  (newest sol, effort xhigh)       │    │   │
│  │  │ → Design, planning, complex code, debugging  │    │   │
│  │  └──────────────────────────────────────────────┘    │   │
│  │                       │                              │   │
│  │  ┌────────────────────┴─────────────────────────┐    │   │
│  │  │ Tier 3 — Fable  (rare escalation authority)  │    │   │
│  │  │ → Arbitration, stuck problems, final review  │    │   │
│  │  │ → May land the resolution; notes to reviews/ │    │   │
│  │  └──────────────────────────────────────────────┘    │   │
│  └──────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

### Context Management (Important)

Use the routing policy and execution patterns in `.claude/rules/orchestration.md`.
Product-specific delegation mechanics remain in `.claude/rules/` and the
corresponding canonical agent or skill definitions.

The main agent decides whether to delegate and may investigate and implement
directly. `.claude/rules/delegation.md` says when a hand-off pays (parallel
independent pieces, reading whose detail the main agent will not need, an
independent perspective, a missing capability), gives the route table and the
subagent prompt contract, and says how to check what comes back. Delegating
moves the work, not the accountability — the caller still runs the acceptance
checks and inspects the diff.

## Directory Structure

`.claude/` is the physical source for the agent runtime: rules, skills, agent
definitions, hooks, project documents, and state. The template ships no
`.agents/`, `.codex/`, or `.gemini/` directory: each external CLI is a plug-in
under `.claude/skills/<cli>-system/`. Every shared document lives under
`.claude/` and is referenced by path, never copied. Nothing in the layout is
reached through a symlink.

```
.
├── AGENTS.md                    # Project-owned bootstrap every runtime auto-loads; converted once by /start-project
├── README.md
├── PROGRESS.md                  # Generated by the first /checkpointing run; latest 5 summaries
├── LICENSE
├── pyproject.toml               # Python project configuration
├── uv.lock                      # Dependency lock file
├── VERSION                      # Version of this template repository; downstream projects may replace it
│
├── .claude/                     # Main agent runtime (physical source)
│   ├── settings.json            # Claude Code settings; hooks point to .claude/hooks/
│   ├── orchestra-version        # Installed Orchestra version in downstream projects
│   ├── STATE.md                 # Main agent, repository identity, and working state
│   ├── agents/                  # Subagent definitions, auto-discovered by Claude Code
│   ├── skills/                  # Workflow skills and deterministic helpers
│   │   ├── _shared/             # Bundled runtime: wrappers, model_resolver.py, and helpers every skill may depend on
│   │   ├── codex-system/        # Codex plug-in: SKILL.md + cli.json profile
│   │   └── antigravity-system/  # Antigravity plug-in: SKILL.md + cli.json profile
│   ├── hooks/                   # Hook implementations
│   ├── rules/                   # Policy: orchestration (main agent), CLI contract, delegation, tiers, coding, testing, security, state
│   ├── docs/                    # INDEX.md registry, change_main.md runbook, design, research, reviews
│   ├── logs/                    # Runtime logs (git-ignored)
│   └── checkpoints/             # Session checkpoints (git-ignored)
│
├── tests/                      # Contract tests for the template's own scripts and docs
│
└── scripts/
    ├── check.sh                # Contract, bootstrap, version-free model policy, plug-in profile, tier coherence, SKILL.md size (< 16384 bytes), and frontmatter checker
    ├── install.sh              # Conflict-aware installer for existing projects
    └── update.sh               # Template update script
```

Every CLI runtime auto-loads root `AGENTS.md`: the project's identity, commands,
and conventions, plus a short `## Agent Roles` block and pointers into
`.claude/`. The main agent follows `.claude/rules/orchestration.md` (Claude Code
loads `.claude/rules/` natively; another main agent reads it explicitly). A
delegated run does not depend on a pointer: both consult wrappers place
`.claude/skills/_shared/executor_contract.md` (role, response structure, handoff
rules) before every prompt and set `ORCHESTRA_ROLE=executor`, so a Codex,
Antigravity, or headless Claude Code executor never acts as the main agent. What
is specific to one CLI lives in its plug-in (`.claude/skills/<cli>-system/`). No
`CLAUDE.md` exists: Claude Code loads `AGENTS.md` only when none is found.

### Stabilizing Codex Integration

- Use templates from `@.claude/docs/CODEX_HANDOFF_PLAYBOOK.md` to standardize requests to Codex
- `.claude/rules/codex-delegation.md` says when a Codex consultation is worth its round trip and when to work without it
- `codex exec` runs with `approval_policy` `never` (its default), so it never blocks in non-interactive flows, and the wrapper sends `--sandbox danger-full-access` for unrestricted execution unless the caller opts into `--sandbox read-only`
- The shared wrappers default to the same unrestricted access rather than being quietly stricter than the CLI they wrap, so what an agent may touch does not depend on which path reached it. `--sandbox read-only` (Codex) and `--read-only` (`cli_consult.py`) remain explicit opt-ins for planning and review calls
- Since nothing confines a delegated run, every wrapper call is bracketed by `.claude/skills/_shared/edit_provenance.py` and records the files it created, changed, or deleted — with `caller` and `label` — to `.claude/logs/cli-tools.jsonl`. That log is how you answer "which subagent changed this?"

## Workflow

The main workflow executes two skills in sequence.

```
/feature <feature>   Planning: mode determination → understanding → research & design → plan
    ↓ After user approval (when the plan splits by file ownership)
/team-execute        Phase 1: Parallel implementation → Phase 2: Completion review
```

1. **Mode determination**: existing (an established codebase) or greenfield (a large or new feature that needs external research first)
2. **Claude** gathers requirements with the user and scans the codebase, handing a broad sweep to an Opus subagent when that keeps long reading out of the conversation
3. Existing mode: the lead designs and plans, consulting **Codex** when an independent second model is worth the round trip (cross-cutting or security-sensitive design, a new seam, or the user asks). Greenfield mode: research and design run as an Agent Team, a research subagent, or the lead alone, depending on how the work splits
4. **Claude** checks the plan against the brief and presents it to the user
5. After approval, the lead implements directly, hands a large well-specified change to Codex, or runs `/team-execute` when the plan splits into independent pieces; every route closes with the same quality gates, diff evidence, and Success Criteria check

## Skills

Each skill is a `SKILL.md` procedure that an agent follows. Steps with exactly
one correct output for a given input — deriving artifact paths, validating
document structure, invoking the Codex CLI, running quality gates — are
delegated to bundled scripts instead of being described in prose, so they cannot
drift between phases or fail silently. Judgment steps stay in markdown. The
boundary and the shared script contract (one JSON object on stdout, a common
exit-code vocabulary, errors never swallowed) are documented in
`.claude/skills/_shared/README.md`.

### Core Workflow

#### `/feature` — Feature Planning & Implementation (unified)

One entry point for feature work, with two modes (merger of the old `/add-feature` and `/start-feature`).

```
/feature user profile editing feature
```

**Modes:**
- **existing** (formerly `/add-feature`) — addition to an established codebase: scope, design, and plan, with Codex consulted where an independent analysis pays
- **greenfield** (formerly `/start-feature`) — large/new feature requiring external research: research and design by an Agent Team (example roles: Researcher, Architect), a research subagent, or the lead

**Typical implementation routes** (the complexity class describes the work; it does not require delegation):
- SIMPLE (1-3 files, <50 LOC) → the lead implements directly
- MODERATE (3-5 files) → the lead or Codex implements; add `/team-execute --review-only` when the change is risky enough to want independent review
- COMPLEX (5+ files) → `/team-execute` when the plan splits by file ownership; otherwise the lead or Codex implements in dependency order

#### `/team-execute` — Parallel Implementation + Review (unified)

Two-phase Agent Teams execution (merger of the old `/team-implement` and `/team-review`). Executes based on the plan approved in `/feature` or `/plan-doc`. The team is sized to how the work splits by file ownership; a team of one is fine.

```
/team-execute                 # Phase 1 IMPLEMENT → Phase 2 REVIEW
/team-execute --review-only   # Skip Phase 1; review existing changes
```

**Phase 1 IMPLEMENT:**
- Launches teammates per independent workstream with separated file ownership (checked before spawning, reconciled against git afterwards)
- Manages dependencies via a shared task list; the lead may take a workstream itself
- Each teammate records a work log to `.claude/logs/agent-teams/`; the lead runs the quality gates once on the integrated tree

**Phase 2 REVIEW:**
- One completion review of the integrated change, along the dimensions it warrants: security (auth, input handling, secrets, injection surfaces), quality, test coverage
- The lead may review a small change alone; a Codex consultation for the quality review is optional

#### `/spike` — Technical Investigation & Feasibility Study

A time-boxed technical investigation within a time budget the user agrees to. Produces a **decision document** (GO / NO-GO / INCONCLUSIVE, scored against stated success criteria). Provides decision-making material, not an implementation plan.

```
/spike Should we adopt WebSocket or SSE?
```

**Workflow:**
1. **Frame** → the question, constraints, success criteria, and time budget, agreed with the user
2. **Investigate** → the lead directly, or a team when the work splits into independent threads (for example external research next to feasibility analysis), with an optional throwaway prototype; Codex is consulted where an independent analysis pays
3. **Decide** → score the findings against the success criteria and write the decision document

> After a GO decision, proceed to implementation with `/feature`

### Development

#### `/plan-doc` — Implementation Plan

Breaks down requirements into concrete steps.

Named `plan-doc` (formerly `plan`) so that Claude Code's built-in `/plan`, which enters plan mode, stays available.

```
/plan-doc Add API endpoint
```

**Output:**
- Implementation steps (files, changes, verification methods)
- Dependencies & risks
- Validation criteria

#### `/tdd` — Test-Driven Development

Implements using the Red-Green-Refactor cycle.

```
/tdd user registration feature
```

**Workflow:**
1. Design test cases
2. Write failing tests (Red)
3. Minimal implementation (Green)
4. Refactoring (Refactor)

#### `/scoped-refactor` — Code Refactoring

Refactors the files you name for readability without changing behaviour:
`simplify_gate.py` records a gate baseline and the declared scope before any
edit, then reports regressions and out-of-scope changes. Renamed from
`/simplify`, which replaced Claude Code's bundled `/simplify` skill.

```
/scoped-refactor src/parser.py
```

#### `/troubleshoot` — Error Diagnosis & Fix Planning

Diagnoses a non-obvious error or bug and plans its fix: reproduce it with `repro.py`, trace the root cause and blast radius, and produce a checked fix plan for user approval. Fix obvious one-file bugs directly instead.

```
/troubleshoot TypeError: cannot unpack non-iterable NoneType object
```

**Workflow:**
1. **Reproduce** → a reproducible failure and the context around it (an Opus subagent only when the trace covers many files or large logs)
2. **Diagnose** → root cause and impact, by the lead or by parallel investigators testing competing hypotheses; Codex is consulted when the cause stays unproven
3. **Plan** → a fix plan checked against the diagnosis, then user approval; implementation is a separate step (`/team-execute`)

### Agent Delegation

#### `/codex-system` — Codex CLI Integration

How to consult Codex through the shared wrapper: prompt contract, sandbox modes, model policy, and how to verify what comes back. Worth its round trip for a design decision with lasting consequences, a security-sensitive or concurrent change, a diagnosis that has stalled, a large well-specified implementation that can run in parallel, or when the user asks for Codex (`.claude/rules/codex-delegation.md`).

### Documentation

#### `/design-tracker` — Design Decision Tracking

Detects design decisions during conversation and structurally updates the relevant section of `.claude/docs/DESIGN.md` (機能要件 / 非機能要件 / アーキテクチャ / 技術選定 / 制約 / Key Decisions). Reached through explicit requests ("record this", "update DESIGN", `/design-tracker`) or the runtime's description-based skill selection; nothing activates it automatically, so a decision not recorded in the moment is recorded at the next checkpoint.

#### `/research-lib` — Library Research

Investigates a library and generates comprehensive documentation in `.claude/docs/libraries/`.

```
/research-lib httpx
```

#### `/update-lib-docs` — Update Library Documentation

Updates existing documentation in `.claude/docs/libraries/` with the latest information.

### Session Management

#### `/checkpointing` — Session Persistence

Records session activity into `.claude/checkpoints/`, regenerates the rolling
`PROGRESS.md`, and compacts stale working blocks in `.claude/STATE.md` while
preserving the main-agent selection, repository identity, and progress link.

```bash
/checkpointing                    # Full recording + pattern discovery
/checkpointing --since "2026-02-08"  # Only since a specific date
/checkpointing --compact-only    # Run only the Compact Phase (old /context-refresh)
```

#### `/start-project` — Project Setup

Run once after installing Orchestra (user-triggered only; agents never invoke it
on their own). It collects stack evidence, then **rewrites root `AGENTS.md` for
the project**: the shipped skeleton becomes the project's own instructions
(identity, layout, declared commands, conventions) through a typed writer with a
dry-run preview, while the `## Agent Roles` and `## Orchestra References`
sections are carried forward. It offers to merge any instruction file the
installer or updater backed up (`## Pending Instruction Merge`), populates
`.claude/docs/DESIGN.md`, and points `## Repository Identity` in
`.claude/STATE.md` at `AGENTS.md`. An `AGENTS.md` without those two sections (a
customized older contract the updater kept) is adopted only on request:
`write_agents_md.py --adopt-unrecognized` backs it up, records it for the merge,
and converts from the reference skeleton. After the conversion the project owns
`AGENTS.md`: template updates never rewrite it, and template policy keeps
arriving through `.claude/rules/` and the consult wrappers.

It is named `/start-project`, not `/init`, so it never collides with Claude
Code's built-in `/init`, which creates `CLAUDE.md` and thereby disables
`AGENTS.md` loading.

#### `/catchup` — Onboarding Guide

Scans the repository (git history, AGENTS.md, project rules, skill catalog, DESIGN.md, research & library notes, checkpoints, agent-team logs) and writes a `GUIDE.md` at the repository root so new or returning contributors can understand past work and resume quickly.

```bash
/catchup
```

#### `/context-loader` — Task Context Lookup

Finds the project context a task depends on (working state, recent checkpoints, design decisions, library notes) and reports what exists and what is missing, so only what the task needs gets read. It writes nothing; `/catchup` builds the whole-project guide and `/checkpointing` records the session.

```bash
/context-loader
```

## Development

### Template Update

Safely applies template updates to your local project.

```bash
# Update to the latest version
./scripts/update.sh

# Update to a specific version
./scripts/update.sh v0.2.0

# Skip confirmation prompt
./scripts/update.sh --yes
```

When upgrading an installation that still uses an updater from v0.3.0 or earlier,
replace the updater itself before the first run. This prevents the old process from
writing its template version to a project-owned root `VERSION`:

```bash
template_dir="$(mktemp -d)"
git clone --depth 1 https://github.com/DeL-TaiseiOzaki/claude-code-orchestra.git "$template_dir"
cp "$template_dir/scripts/install.sh" "$template_dir/scripts/update.sh" scripts/
chmod +x scripts/install.sh scripts/update.sh
rm -rf "$template_dir"
./scripts/update.sh
```

**How it works:**
- Root `AGENTS.md` is project-owned. It is replaced by the skeleton, without a
  backup, only while it is byte-identical to a version the template shipped
  (an older full contract or skeleton). A file converted by `/start-project` is
  never rewritten. A missing file gets the skeleton; a symlink or a legacy zoned
  file is backed up and replaced.
- Any other `AGENTS.md`, such as an older shipped contract you edited, is kept
  with a warning, listed under `Kept legacy paths (review manually):`, and
  recorded once under `## Pending Instruction Merge`. `scripts/check.sh` then
  fails "Bootstrap references" until you adopt the skeleton with
  `/start-project` (`write_agents_md.py --adopt-unrecognized`), which backs the
  file up and records it for the merge.
- `CLAUDE.md`, `CLAUDE.local.md`, and `.claude/CLAUDE.md` (pre-2.0 symlinks
  included) are copied to `.orchestra-backup-instructions-<timestamp>-<pid>/`,
  removed, and recorded under `## Pending Instruction Merge` in
  `.claude/STATE.md` with the same labels as the installer; a root file whose
  only line is `@AGENTS.md` is kept. A `CLAUDE.md.pre-agents-md.bak` left by an
  earlier release stays where it is and is recorded once for review.
- `.claude/STATE.md`, project design/research, logs, and checkpoints are
  preserved. Legacy 2/3-zone `AGENTS.md` or `CLAUDE.md` state is migrated into
  `.claude/STATE.md` before those files are backed up and replaced or removed.
- Template-owned content lives under `.claude/`; only the template-owned
  runtime subdirectories are atomically synced.
- `ORCHESTRA_TEMPLATE_REPO=/path/to/template ./scripts/update.sh` updates from
  another clone or fork instead of the default repository.
- Real legacy `.agents/{docs,logs,checkpoints}` data and `.agents/STATE.md` are
  moved to `.claude/`; collisions are backed up before missing files are merged.
- Files that earlier template versions shipped under `.agent/`, `.agents/`,
  `.codex/`, and `.gemini/` are removed one file at a time, and only when their
  content is byte-identical to a version the template shipped (a symlink only
  when its target matches); emptied directories are pruned. Anything you edited
  or created yourself in those folders is kept, with a warning and an entry in
  the summary under `Kept legacy paths (review manually):`. Nothing is deleted
  recursively.
- An edited `.codex/config.toml` is kept. The template no longer manages it:
  Codex applies it only to trusted projects, and keys earlier templates shipped
  (`verbosity`, `[features] skills`, `[[skills.config]]`) are invalid, so check
  it with `codex exec --strict-config`.
- Known legacy `.agents/hooks/` and `.agents/logs/` references in Claude
  settings are migrated to `.claude/`; other settings differences still require
  manual review.
- `.claude/settings.json` is never overwritten or edited; the update only shows a
  diff (manual merge required). If it still sets `env.CODEX_MODEL`, the update
  prints a warning that Codex stays pinned to that model until you remove it.
- The installed template version is stored in `.claude/orchestra-version`; a downstream project's root `VERSION` is never modified
- If the update modifies `scripts/update.sh` itself (e.g. a new version adds
  template directories such as `.claude/rules/`), **run `./scripts/update.sh` a second
  time** — the first run still uses the old script's sync list. Newer scripts
  print a reminder when this applies (updating from v0.2.0 does not, so run
  twice when upgrading to v0.3.0)

**Upgrading to the project-owned `AGENTS.md`:** commit your work first, then
replace `scripts/update.sh` with the template's current version before the
first run, for example:

```bash
curl -fsSL https://raw.githubusercontent.com/DeL-TaiseiOzaki/claude-code-orchestra/main/scripts/update.sh -o scripts/update.sh
./scripts/update.sh
```

An older updater overwrites `AGENTS.md` with the template's copy before it
replaces itself, so an edited contract disappears from the working tree, and
uncommitted edits to it are lost. Committed text is still recoverable: when the
new updater finds template content in the working tree, it looks through the
last 10 commits that touched `AGENTS.md` for the newest version no template
shipped, saves it to `.orchestra-backup-instructions-*/AGENTS.md.committed`,
and records it under `## Pending Instruction Merge` (a legacy zoned file ends
the search: its zones were already migrated). This also works if you
committed the old updater's result before running the new one.

**Upgrading from v1.0.0 or earlier:** the first `./scripts/update.sh` run still
executes your old updater, which deletes `.gemini/` (and, in v1.0.0, also
`.agents/{workflows,rules,skills,agents,hooks}/` and `.codex/skills/`) wholesale
before it replaces itself. If you keep your own files there, commit them first,
or download the new `scripts/update.sh` from `main` over the old one before
running it. Run the updater a second time when it says it updated itself: that
run removes only the `.agents/`, `.codex/` and `.gemini/` files the template
shipped and you left unchanged, and lists everything it kept.

### Tech Stack

| Tool | Purpose |
|--------|------|
| **uv** | Package management (pip is prohibited) |
| **ruff** | Linting & formatting |
| **ty** | Type checking |
| **pytest** | Testing |
| **poethepoet** | Task runner |

### Commands

```bash
# Dependencies
uv add <package>           # Add package
uv add --dev <package>     # Add dev dependency
uv sync                    # Sync dependencies

# Quality checks
poe lint                   # ruff check + format
poe typecheck              # ty
poe test                   # pytest
poe all                    # Run all checks

# Direct execution
uv run pytest -v
uv run ruff check .
```

## Hooks

Hooks do deterministic work only: logging and formatting. None of them tells
the agent whom to delegate to or when to ask for a review; that is the main
agent's judgment (`.claude/rules/delegation.md`).

| Hook | Trigger | Action |
|--------|----------|------|
| `lint-on-save.py` | File save | Auto-runs lint |
| `post-bash-check.py` | Any Bash tool call | Records peer-CLI wrapper and `codex exec` calls through `log-cli-tools.py` |
| `log-cli-tools.py` | Codex execution | Records I/O logs (invoked in-process by `post-bash-check.py`; also runs standalone on `TaskCompleted`) |

`agent-router.py`, `check-codex-before-write.py`, `check-codex-after-plan.py`,
`post-implementation-review.py`, `error-to-codex.py`, and
`post-test-analysis.py` used to inject routing and review reminders on
keywords, file counts, and error patterns. They are retired and ship as no-op
stubs only so that a project whose `.claude/settings.json` still names them
keeps working; `scripts/update.sh` lists any it finds. Remove those entries
from your settings, and the stubs can then be deleted.

## Language Rules

- **Code, thinking, and reasoning**: English
- **Responses to users**: Japanese
- **Technical documentation**: English
- **README, etc.**: Japanese permitted

Normative definitions: root `AGENTS.md` `## Conventions` for which language
goes where (the project may change it when `/start-project` converts the file),
`.claude/rules/language.md` `## Response Style` for how the user-facing reply
reads and how long it runs.
