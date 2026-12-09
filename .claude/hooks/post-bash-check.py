#!/usr/bin/env python3
"""
PostToolUse hook for the Bash matcher: records peer-CLI calls.

Reads the hook input once and hands it to log-cli-tools.py, which appends
wrapper and `codex exec` calls to `.claude/logs/cli-tools.jsonl` and returns a
one-line confirmation for the transcript.

This dispatcher used to run two more checks that injected "consult Codex" or
"use codex-debugger" hints whenever Bash output looked like a failure. Those
hints fired on every red test whether or not a hand-off was worth it, so they
were retired (`error-to-codex.py` and `post-test-analysis.py` are now no-op
stubs); the main agent decides when a failure needs another agent.
"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

# Sibling script, loaded by path since its filename is not a valid Python
# module identifier (hyphens).
HOOKS_DIR = Path(__file__).parent
LOG_CLI_TOOLS_PATH = HOOKS_DIR / "log-cli-tools.py"


def load_sibling_module(path: Path, module_name: str) -> ModuleType:
    """Load a sibling hook script as an importable module by file path.

    Hyphenated filenames (e.g. "log-cli-tools.py") cannot be imported by
    name, so this uses importlib.util.spec_from_file_location instead.
    The sibling script has an `if __name__ == "__main__":` guard, so
    loading it here has no side effects (no stdin read, no exit).
    """
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        # Malformed/empty stdin: fail open, no crash.
        sys.exit(0)

    try:
        log_cli_tools = load_sibling_module(LOG_CLI_TOOLS_PATH, "log_cli_tools")
        context = log_cli_tools.process_bash(data)
    except Exception:
        # Logging must never break the tool call it observes.
        context = None

    if context:
        output = {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "additionalContext": context,
            }
        }
        print(json.dumps(output))

    sys.exit(0)


if __name__ == "__main__":
    main()
