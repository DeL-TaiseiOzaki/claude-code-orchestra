# Feature: MODE=greenfield phases

Read by `/feature` (`../SKILL.md`) when MODE=greenfield. "Common protocol", "Step 0-b", and "When a consult pays" are sections of `../SKILL.md`; other `references/` paths are relative to the skill directory.

## MODE=greenfield — Phase 1G: UNDERSTAND

Run the codebase scan (common protocol, MODE=greenfield list) and gather
requirements from the user (common protocol).

### Create Project Brief

Combine codebase understanding + requirements into a Project Brief following the
MODE=greenfield template in `references/brief-templates.md`, and **write it to
the `brief` path from Step 0-b** (`.claude/docs/research/feature-{slug}-brief.md`).

Validate it before research or design starts — work that begins from a
truncated brief researches the wrong thing, and nothing downstream would notice:

```bash
python3 .claude/skills/_shared/validate_doc.py \
  --contract feature-brief --file .claude/docs/research/feature-{slug}-brief.md
```

Do not start research or design on a non-zero exit. Exit codes:
`references/gates.md` § Project brief.

Anyone who works from the brief — a research subagent or teammates — receives
its **path** and reads the file, so everyone works from the same bytes.

---

## MODE=greenfield — Phase 2G: RESEARCH & DESIGN

**Goal:** the external facts the design depends on (library usage, constraints,
pitfalls, reference architectures) and an architecture plus implementation plan
built on them.

These outputs are required whoever produces them:

- research findings → the `research` path from Step 0-b
  (`.claude/docs/research/{slug}.md`); Phase 3's verify gate requires it;
- library docs → `.claude/docs/libraries/{library}.md`, validated in Phase 3;
- design decisions → DESIGN.md through `update_design.py` (common protocol).

### Staffing the phase

- Research and design both substantial, and able to inform each other while
  they run (findings change the design; the design raises new research
  questions) → an Agent Team with bidirectional communication, set up below.
- Research broad but the design straightforward → delegate the research to
  `general-purpose-opus` with the brief path, and design yourself.
- Both small → do both yourself.

A team pays because teammates talk to each other directly (a Researcher's
finding about a connection-pool limit changes the Architect's design, whose new
question goes straight back to the Researcher); without that, every "the design
needs one more fact" is a full round trip through the lead.

### Team Setup (example roles)

Researcher and Architect below are example roles that fit the common case.
Divide the team by the context each part needs; whatever the roles, give every
teammate the brief path and the work-log requirement, and give any teammate
that writes DESIGN.md the writer instructions.

The spawn prompts for a Researcher + Architect team, including the Architect's
DESIGN.md writer instructions and both work-log requirements, are in
`references/team-setup.md`. Wait for both teammates to complete their tasks.

### Verify the Team Run (before Phase 3, when a team ran)

Each teammate was told to write a work log; a teammate that died mid-task, or
wrote a log missing `Issues Encountered`, is otherwise indistinguishable from
success — and Phase 3 would then synthesize from an incomplete run:

```bash
python3 .claude/skills/_shared/validate_doc.py \
  --contract work-log --dir .claude/logs/agent-teams/{team-name}/ --expect-files 2
```

`--expect-files` is the number of teammates spawned. Gate on
`files_failed == 0`; on a non-zero exit, find out what the missing teammate
did before proceeding. Exit codes: `references/gates.md` § Team work logs.

---

## Codebase scan coverage

- MODE=greenfield (comprehensive): directory structure, key modules and their
  responsibilities, conventions, dependencies and tech stack, test structure.

## Phase 3 library-doc check

In MODE=greenfield, validate each library doc the research says it wrote (a
Researcher's work log lists them), before its constraints are built into the
plan:

```bash
python3 .claude/skills/_shared/validate_doc.py \
  --contract lib-doc --file .claude/docs/libraries/{library}.md
```

Validate one file per doc, not the whole directory. Research that recorded
library constraints in prose only, with no doc, is a finding to report. Exit
codes: `references/gates.md` § Library docs.

## DESIGN.md write order

Ordering when a greenfield Architect teammate runs: it writes its design
decisions during Phase 2G through this same script; the lead writes only after
**all** teammates have finished (Phase 3 Step 3), and records only what the
Architect did not.

## Phase 3 artifact gate

MODE=greenfield consumes the `research` artifact as well, and that key is not
required by default — so name it explicitly, otherwise the gate verifies the
scan and stays blind to the file Step 1 just read:

```bash
python3 .claude/skills/_shared/workspace.py --skill feature --slug {slug} \
  --verify --require research
```
