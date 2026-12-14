---
name: context-loader
description: Find the project context a task depends on (working state, recent checkpoints, design decisions, library notes) when starting unfamiliar work or resuming after a break. Reports what exists and what is missing, so only what the task needs gets read. It writes nothing: /catchup builds a whole-project GUIDE.md, and /checkpointing records the current session.
---

# Context Loader Skill

## When to Use

Use it when you start work in an unfamiliar part of the project or resume after
a break, and the task depends on project state, recent progress, or design
decisions. Skip it when that context is already in the conversation or the task
is self-contained, such as a typo or a one-file fix whose location is known.

Claude Code loads `.claude/rules/` automatically. A runtime that does not (for
example a non-Claude main agent) reads the rule files the task bears on.

## Step 1: Get the Inventory

```bash
python3 .claude/skills/context-loader/load_context.py [--task-libraries name,name]
```

Pass `--task-libraries` (comma-separated) when the task names specific
libraries; the script matches them against `.claude/docs/libraries/`.

The JSON reports `{ok, read_order, rules, state, design, progress, libraries,
missing, unreadable, warnings}`. `read_order` lists every context file that
exists, in a fixed order: the rule files, `.claude/STATE.md`, `PROGRESS.md`,
`.claude/docs/DESIGN.md`, then matched library docs. It is an inventory, not a
reading assignment.

## Step 2: Read What the Task Needs

| File | Read it when |
|------|--------------|
| `.claude/STATE.md` | Resuming, or the task touches work recorded in its working blocks. It also names the active main agent. |
| `PROGRESS.md` | Resuming: it holds the latest five checkpoints. |
| `.claude/docs/DESIGN.md` | The task touches requirements, architecture, constraints, or a recorded decision. |
| Matched library docs | The task uses that library. |
| Rule files | Your runtime did not load them. |

Then check the rest of the report, because each field changes what the work can
rely on:

- **`missing`**: canonical files that do not exist (for example
  `.claude/docs/DESIGN.md` or `PROGRESS.md`). Do not proceed as if they were
  empty.
- **`unreadable`**: files that exist but could not be read or decoded. That is a
  filesystem or encoding problem, not an un-bootstrapped repository, so
  `/start-project` is not the fix.
- **`warnings`**: `design.placeholder` is `true` when `DESIGN.md` is absent or
  still the uninitialised `/start-project` template, `false` when it holds real
  prose, and `null` when the marker heading is gone and the question cannot be
  answered. `progress.entries: 0` means `PROGRESS.md` exists but holds no
  checkpoint.
- **`libraries.matched`** vs **`libraries.files`**: `matched` is what the task
  named and was found; `files` is every library doc. A relevant library absent
  from `files` has no notes yet.

Exit code 2 means `.claude/rules/` or `.claude/STATE.md` is missing or
unreadable: the Orchestra runtime in this repository is incomplete, so report
that rather than working around it.

## Step 3: Continue With the Task

Apply what you read. Whether to do the work directly or hand part of it off is
covered by `.claude/rules/delegation.md` (`## When Delegation Pays`).

## Output

If `missing`, `unreadable`, or `warnings` is non-empty, tell the user and quote
the entries as the JSON reports them, since a gap can change what they expect
from the work. Otherwise there is nothing to report about loading context;
go on with the task.
