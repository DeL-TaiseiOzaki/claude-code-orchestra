"""Retired reminder hooks stay as no-op stubs and are no longer wired.

A downstream `.claude/settings.json` is project-owned and never overwritten by
`scripts/update.sh`, so it can keep naming these hooks after an update. The
files therefore have to exist and succeed silently on any input: a missing
script makes `python3` exit with status 2, which Claude Code treats as a
blocking hook error.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
HOOKS_DIR = REPO_ROOT / ".claude" / "hooks"
SETTINGS = REPO_ROOT / ".claude" / "settings.json"

RETIRED_HOOKS = (
    "agent-router.py",
    "check-codex-before-write.py",
    "check-codex-after-plan.py",
    "post-implementation-review.py",
    "error-to-codex.py",
    "post-test-analysis.py",
)

SAMPLE_INPUTS = (
    "",
    "not json",
    json.dumps({"prompt": "design the architecture and debug this error"}),
    json.dumps(
        {
            "tool_name": "Bash",
            "tool_input": {"command": "uv run pytest"},
            "tool_response": {"stdout": "Traceback (most recent call last):\n"},
        }
    ),
)


@pytest.mark.parametrize("hook", RETIRED_HOOKS)
@pytest.mark.parametrize("stdin_text", SAMPLE_INPUTS)
def test_retired_hook_is_a_silent_no_op(hook: str, stdin_text: str) -> None:
    result = subprocess.run(
        ["python3", str(HOOKS_DIR / hook)],
        input=stdin_text,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == ""
    assert result.stderr == ""


def test_settings_no_longer_wire_retired_hooks() -> None:
    settings = SETTINGS.read_text(encoding="utf-8")

    for hook in RETIRED_HOOKS:
        assert hook not in settings, f"settings.json still calls {hook}"


def test_settings_have_no_prompt_or_pre_write_hooks() -> None:
    hooks = json.loads(SETTINGS.read_text(encoding="utf-8"))["hooks"]

    assert "UserPromptSubmit" not in hooks
    assert "PreToolUse" not in hooks
