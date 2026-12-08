#!/usr/bin/env python3
"""Validate the ``--cli-arg`` passthrough arguments of ``cli_consult.py``.

``cli_consult.py --cli-arg ARG`` forwards ARG verbatim to the callee CLI, so the
flags that would contradict what the wrapper itself states are refused before
anything is spawned:

* access flags (permission modes, tool allow/deny lists, sandboxes,
  ``--dangerously-*``, ``--mode``, ``--settings``): the wrapper's
  ``--read-only`` (or its absence) must stay the single visible statement of
  the access a callee was granted, in either direction;
* ``--model``: the wrapper's ``--model``/``--family``/``--top`` are what the
  payload reports, so a second model choice would make the report a lie;
* flags the wrapper sets or deliberately does not offer (prompt, output
  format, workspace directories, sessions, remote execution), plus every flag
  name the callee's own spec emits, such as Antigravity's ``--print-timeout``;
* ``--log-file``, which makes the callee process write its own log to a
  caller-chosen path that no read-only mechanism can block;
* a lone ``--`` (or ``-``), which would end option parsing before the flags
  and the prompt the wrapper appends.

Names are compared exactly (case-insensitive, ``=value`` stripped), except the
access substrings, so ``--fallback-model`` and ``--effort`` pass while
``--model`` does not. Non-flag entries are flag *values* and are never
screened: each is its own argv element and is never shell-expanded.

``cli_consult.py`` imports ``validate_cli_args`` and ``flag_names``; the
command line checks a passthrough list offline against the same rules.

Usage:
    python3 cli_args.py --cli-arg=--max-turns --cli-arg 8
    python3 cli_args.py --cli-arg=--settings={}
    python3 cli_args.py --owned-flag=--print-timeout --cli-arg=--print-timeout=60s

Exit codes:
    0  every passthrough argument would be forwarded (none given counts too)
    1  bad arguments, or a passthrough argument the wrapper refuses
"""

import argparse
import json
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import NoReturn

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent

EXIT_OK = 0
EXIT_BAD_ARGS = 1

# Any spelling that contains one of these names an access decision.
ACCESS_SUBSTRINGS = (
    "permission-mode",
    "approval-mode",
    "allowedtools",
    "allowed-tools",
    "disallowedtools",
    "disallowed-tools",
    "yolo",
    "sandbox",
    "dangerously",
)
# Exact only: `mode` is a substring of `--model` and `--fallback-model`.
ACCESS_EXACT = frozenset({"mode", "settings"})
MODEL_EXACT = "model"
# Flags the wrapper sets itself, or deliberately does not offer, on any callee.
WRAPPER_EXACT = frozenset(
    "add-dir conversation continue c resume r output-format input-format "
    "print prompt p prompt-interactive i remote-agent remote-control".split()
)
# Makes the callee process write a file to a caller-chosen path itself.
SIDE_EFFECT_EXACT = frozenset({"log-file"})
OUTPUT_FORMAT = "output-format"


def flag_name(raw: str) -> str:
    """``--Output-Format=text`` -> ``output-format``; a non-flag -> ``""``."""
    if not raw.startswith("-"):
        return ""
    return raw.lstrip("-").split("=", 1)[0].lower()


def flag_names(tokens: Iterable[str | None]) -> frozenset[str]:
    """Names of the flags among *tokens* (values and ``None`` are skipped)."""
    return frozenset(flag_name(token) for token in tokens if token and flag_name(token))


def validate_cli_args(
    cli_args: list[str | list], owned: frozenset[str] = frozenset()
) -> str | None:
    """Return why a passthrough list is refused, or ``None`` when it is fine.

    *owned* holds the flag names the callee's own argv spec emits. Python
    3.10's argparse strips a lone ``--`` from an option value and stores an
    empty list in its place, so a non-string entry is that terminator.
    """
    for entry in cli_args:
        raw = entry if isinstance(entry, str) else "--"
        if not raw.startswith("-"):
            continue
        name = flag_name(raw)
        if not name:
            return (
                f"--cli-arg {raw!r} is refused: it would end option parsing "
                "before the flags and prompt the wrapper appends"
            )
        if name in ACCESS_EXACT or any(part in name for part in ACCESS_SUBSTRINGS):
            return (
                f"--cli-arg {raw!r} is refused: use --read-only (or its "
                "absence) so the granted access stays visible in the call"
            )
        if name == MODEL_EXACT:
            return (
                f"--cli-arg {raw!r} is refused: use the wrapper's --model, "
                "--family or --top so the model choice is reported"
            )
        if name in SIDE_EFFECT_EXACT:
            return (
                f"--cli-arg {raw!r} is refused: it makes the callee write its "
                "own log to a caller-chosen path, which --read-only cannot block"
            )
        if name == OUTPUT_FORMAT:
            return (
                f"--cli-arg {raw!r} is refused: the wrapper sets this flag "
                "itself and owns the output format it parses"
            )
        if name in WRAPPER_EXACT or name in owned:
            return (
                f"--cli-arg {raw!r} is refused: the wrapper sets this flag "
                "itself; use its own option where one exists (--add-dir, "
                "--resume, --timeout)"
            )
    return None


def _emit(obj: dict) -> None:
    """Print a single JSON object to stdout."""
    print(json.dumps(obj, ensure_ascii=False))


class JsonArgumentParser(argparse.ArgumentParser):
    """Report usage errors as one JSON object on stdout with exit 1."""

    def error(self, message: str) -> NoReturn:
        _emit({"ok": False, "error": message})
        sys.exit(EXIT_BAD_ARGS)


def main() -> int:
    parser = JsonArgumentParser(
        description="Check cli_consult.py passthrough arguments offline.",
    )
    parser.add_argument(
        "--cli-arg",
        action="append",
        default=[],
        metavar="ARG",
        help="One passthrough argument (repeatable); a value starting with "
        "'-' must use the '=' form: --cli-arg=--max-turns --cli-arg 8",
    )
    parser.add_argument(
        "--owned-flag",
        action="append",
        default=[],
        metavar="FLAG",
        help="A flag the callee's spec emits itself (repeatable, '=' form), "
        "e.g. --owned-flag=--print-timeout",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=PROJECT_ROOT,
        help="Accepted for the shared contract; nothing is read from it "
        "(defaults to 4 levels above this script)",
    )
    args = parser.parse_args()

    error = validate_cli_args(args.cli_arg, flag_names(args.owned_flag))
    _emit(
        {
            "ok": error is None,
            "cli_args": [
                entry if isinstance(entry, str) else "--" for entry in args.cli_arg
            ],
            "error": error,
        }
    )
    return EXIT_OK if error is None else EXIT_BAD_ARGS


if __name__ == "__main__":
    sys.exit(main())
