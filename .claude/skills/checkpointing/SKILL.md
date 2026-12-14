---
name: checkpointing
description: Save session activity, rebuild rolling PROGRESS.md, and compact stale working blocks in .claude/STATE.md. Use at the end of a session or before a break; it writes the records that context-loader and /catchup later read.
metadata:
  short-description: Full session checkpoint and shared-state compaction
---

# Checkpointing

Capture durable session context without growing the always-loaded root
`AGENTS.md`. Canonical state and artifacts live under `.claude/`.

## Owned Paths

- `.claude/checkpoints/`: full timestamped checkpoints; never deleted by the
  compact phase.
- `.claude/checkpoints/INDEX.md`: generated catalog of every checkpoint.
- `PROGRESS.md`: latest five checkpoint summaries.
- `.claude/STATE.md`: one Progress Tracker link and current working blocks.
- `.claude/logs/`: drafts, previews, work logs, and CLI activity.
- `.claude/docs/research/`: research notes; inactive notes may be archived only
  after user approval.

Both scripts write nothing without `--apply`. Every default run produces preview
files under `.claude/logs/` and leaves `PROGRESS.md` and `.claude/STATE.md`
untouched.

The exact shape of a checkpoint file, `PROGRESS.md`, and `INDEX.md` (required
headings, frontmatter fields, conditional sections) is in
`references/formats.md`. Read it when writing the summary or when a contract
check fails, not on every run.

## Full Checkpoint

1. Determine the time window from the newest checkpoint, or use all available
   history when none exists.
2. Gather the user requests and decisions from the current conversation, git
   changes, CLI logs, team work logs, and relevant design changes.
3. Write a Japanese five-part summary containing:
   `何をしたのか`, `どういうやり取りをユーザーと行ったのか`, `どうやったのか`,
   `途中でどういう課題が起こったのか`, and `将来のアクション`.
   This is the irreducible judgment in the skill and is never generated: a
   missing, empty, stale, or incomplete summary aborts the run with exit `2`.
4. Save the summary to `.claude/logs/pending-summary.md`, then preview:

   ```bash
   python3 .claude/skills/checkpointing/checkpoint.py \
     --summary-file .claude/logs/pending-summary.md
   ```

   Exit `0` reports `result: preview` and four preview files
   (`checkpoint-preview-*`, `index-preview-*`, `progress-preview-*`,
   `state-preview-*` under `.claude/logs/`). Exit `1` is a bad `--since` /
   `--now`; exit `2` is a summary or shared-state contract violation; exit `3`
   is a timestamp collision, a concurrent modification, or a write failure.

   Add `--label <slug>` when the session's commit messages would not name it
   well; the label becomes the checkpoint's slug in the frontmatter and the
   index.
5. Review the four previews, then write for real:

   ```bash
   python3 .claude/skills/checkpointing/checkpoint.py \
     --summary-file .claude/logs/pending-summary.md \
     --apply --consume-summary --json
   ```

   `--consume-summary` deletes the draft on success, so the next session cannot
   silently embed this session's summary. `--json` emits the single payload
   `{ok, result, checkpoint_path, prompt_path, index_path, slug, tags,
   progress_path, progress_entries, state_path, state_updated,
   summary_validated, summary_consumed, commits, files_changed,
   cli_consultations, agent_teams, work_logs, collector_errors,
   skipped_records, warnings, artifacts}`; without it the same facts are printed
   as prose. Quote `collector_errors` and `warnings` verbatim when reporting —
   a failed collector is not an empty session.
6. Confirm the shared-state invariant mechanically rather than by reading:

   ```bash
   python3 .claude/skills/checkpointing/refresh_guard.py --mode check
   ```

   Exit `0` means exactly one `# Agent State` and one `## Progress Tracker`
   heading; exit `2` means the structure is invalid.
7. Review whether durable architecture decisions belong in
   `.claude/docs/DESIGN.md`; use `/design-tracker` when warranted.
8. Run the Compact Phase below.

## Finding a Past Checkpoint

Three layers make retrieval cheap, so a past session is found without reading
the directory file by file:

1. **`.claude/checkpoints/INDEX.md`** — one table, newest first, with the
   branch, tags, counts, and headline for every checkpoint. Read this first and
   scan the tags and summary columns.
2. **YAML frontmatter** — each checkpoint opens with `id`, `timestamp`,
   `branch`, `slug`, `summary`, `tags`, and the session counts. Reading the
   first ~14 lines settles relevance without parsing the document.
3. **`PROGRESS.md`** — the five most recent summaries in full, for the common
   case of "what happened lately".

`INDEX.md` is regenerated from the checkpoints' frontmatter on every `--apply`,
so a deleted or hand-edited checkpoint is reflected on the next run rather than
advertised forever. Checkpoint filenames stay `YYYY-MM-DD-HHMMSS.md`: the slug
lives in the metadata, not the path, so `PROGRESS.md` links and
`collect_repo_state.py` keep working. Do not hand-edit `INDEX.md`.

## Compact Phase

The compact phase keeps only the newest `## Current Project`,
`## Current Feature`, and `## Current Bug Fix` block of each category. **Every
other section is preserved verbatim in document order** — `## Main Agent`,
`## Repository Identity`, `## Progress Tracker`, and any manual notes, which
`.claude/rules/agent-state.md` explicitly sanctions. A section that would still
be lost is reported in `sections_dropped` and aborts the run with exit `2`.

1. Inspect the state, the compaction preview, and the suggested archive moves:

   ```bash
   python3 .claude/skills/checkpointing/refresh_guard.py --mode plan
   ```

   Reports `blocks_pruned`, `sections_preserved`, `sections_dropped`,
   `research_notes`, and `move_plan`. `move_plan` entries carry
   `suggested: true`: they come from a stem-mention heuristic and are never a
   decision.

2. Write the candidate state to a draft:

   ```bash
   python3 .claude/skills/checkpointing/refresh_guard.py --mode compose
   ```

3. Review `.claude/logs/composed-state.md` and the reported move plan.
4. Ask for approval before replacing `.claude/STATE.md` or moving research
   notes. Never delete checkpoint files or regenerate `PROGRESS.md` here.
5. After approval, apply the compaction with the script — never by hand:

   ```bash
   python3 .claude/skills/checkpointing/refresh_guard.py --mode apply
   python3 .claude/skills/checkpointing/refresh_guard.py --mode apply --apply
   ```

   The first call previews to `.claude/logs/state-compaction-preview-*.md` and
   reports `state_hash_before`. The second writes atomically, refuses if
   `.claude/STATE.md` changed since it was read, and validates the composed
   bytes before replacing. Pass `--expect-hash <state_hash_before>` to pin the
   exact revision that was approved.

6. Confirm the compaction landed:

   ```bash
   python3 .claude/skills/checkpointing/refresh_guard.py --mode verify
   ```

   `verify` compares the on-disk state against a freshly composed candidate and
   reports `compaction_applied`. Exit `2` means redundant work blocks remain.

## Safety Gates

- Root `AGENTS.md` is never modified (only `/start-project` writes it).
- `INDEX.md` is generated, never hand-maintained; it is not a checkpoint and is
  never listed in `PROGRESS.md`.
- State structure must contain exactly one `# Agent State` heading and one
  `## Progress Tracker` heading.
- Archive destinations use `.claude/docs/research/archive/`; append when a
  destination already exists.
- All destructive moves require an explicit preview and user approval.
- Report the checkpoint path, state blocks pruned, sections preserved, research
  notes archived, validation result, and remaining risks, per
  `.claude/rules/language.md`.
