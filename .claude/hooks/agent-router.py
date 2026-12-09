#!/usr/bin/env python3
"""Retired hook, kept as a no-op so existing settings keep working.

Event it was wired to: UserPromptSubmit.

It scanned each prompt for keywords and told the main agent which agent or
CLI to route the work to. Reminders triggered by keywords, file counts, or
error patterns fire whether or not the task needs the step they push, and
they pushed the main agent to hand off work it could do directly. Whether to
delegate or ask for a review is now the main agent's judgment, described in
`.claude/rules/delegation.md`, and the template's `.claude/settings.json` no
longer calls this file.

The file stays because a project's settings.json is never overwritten by
`scripts/update.sh`: if it still names this hook and the file were deleted,
`python3` would exit with status 2, which Claude Code treats as a blocking
hook error. Remove the entry from `.claude/settings.json`, then this file
can be deleted.
"""

import sys


def main() -> None:
    sys.stdin.read()


if __name__ == "__main__":
    main()
