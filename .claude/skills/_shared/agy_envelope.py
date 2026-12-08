#!/usr/bin/env python3
"""Parse Antigravity (``agy``) JSON envelopes and collect its refusal signals.

``agy -p ... --output-format json`` exits 0 with ``"status": "SUCCESS"`` even
after it refused work, so an exit code alone proves nothing. This module is
the parsing half of that check, imported by ``cli_consult.py`` for every
plug-in whose profile declares the ``agy-json`` output parser:

* ``extract_agy_result`` splits an envelope into the answer, the session id,
  the status, and the refused actions, and says whether it parsed at all;
* ``envelope_error`` fails the run closed: stdout that is not a JSON object, a
  status other than ``SUCCESS``, or an empty answer (a turn that ended at a
  refused action still reports ``SUCCESS``);
* ``antigravity_warnings`` collects the refusals that do not fail the run:
  ``denied_actions``, soft denials on stderr, and deny rules quoted in the
  answer;
* ``read_agy_run`` combines the three. An unusable envelope keeps the raw
  stdout as the text to save, so the evidence is never lost.

The command line re-checks a saved run offline against the same logic.

Usage:
    python3 agy_envelope.py --stdout-file response.json
    python3 agy_envelope.py --stdout-file response.json --stderr-file stderr.txt

Exit codes:
    0  the envelope is a usable SUCCESS answer (warnings may still be listed)
    1  bad arguments, or an input file that cannot be read
    3  the envelope is unusable: not JSON, a non-SUCCESS status, or empty
"""

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import NoReturn

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent

EXIT_OK = 0
EXIT_BAD_ARGS = 1
EXIT_FAILED = 3

DEFAULT_CLI = "antigravity"
SUCCESS_STATUS = "SUCCESS"
MAX_DENIED_ACTIONS = 100
# agy prints these on stderr when a tool needed a permission that headless
# mode cannot prompt for; the run still exits 0.
SOFT_DENY_MARKERS = ("auto-denied", "no output produced")
# A hard deny (a session or user deny rule) appears only in the answer prose.
DENY_RULE_MARKER = "Matches user-configured deny rule"
STDERR_EXCERPT_CHARS = 240


@dataclass(frozen=True)
class AgyRun:
    """One print-mode run, read: ``response`` is the text to save."""

    response: str
    session_id: str | None
    status: str | None
    denied_actions: list[dict[str, str]]
    error: str | None
    warnings: list[str]


def extract_agy_result(
    stdout_text: str,
) -> tuple[str, str | None, str | None, list[dict[str, str]], bool]:
    """Split an ``agy -p ... --output-format json`` envelope into usable parts.

    Returns ``(response_text, session_id, status, denied_actions, parsed)``.
    ``response`` is the answer (empty when the envelope carries none, e.g. a
    turn that ended at a refused action), ``conversation_id`` the session id,
    and ``denied_actions`` the actions the CLI refused. Stdout that is not a
    JSON object is returned verbatim with ``parsed=False`` so the caller can
    fail the run instead of reporting an empty answer.
    """
    try:
        payload = json.loads(stdout_text)
    except (json.JSONDecodeError, RecursionError):
        return stdout_text, None, None, [], False
    if not isinstance(payload, dict):
        return stdout_text, None, None, [], False
    response = payload.get("response")
    session_id = payload.get("conversation_id")
    status = payload.get("status")
    raw_denied = payload.get("denied_actions") or []
    if not isinstance(raw_denied, list):
        raw_denied = []
    denied = [
        {
            "action": str(item.get("action", "")),
            "display_name": str(item.get("display_name", "")),
        }
        for item in raw_denied
        if isinstance(item, dict)
    ][:MAX_DENIED_ACTIONS]
    return (
        response if isinstance(response, str) else "",
        session_id if isinstance(session_id, str) else None,
        status if isinstance(status, str) else None,
        denied,
        True,
    )


def envelope_error(
    cli: str, *, parsed: bool, status: str | None, response: str
) -> str | None:
    """Why the envelope is unusable, or ``None``; the first failure wins."""
    if not parsed:
        return f"{cli} did not return a JSON envelope"
    if status != SUCCESS_STATUS:
        return f"{cli} reported status {status or 'missing'}"
    if not response.strip():
        return f"{cli} returned an empty response"
    return None


def antigravity_warnings(
    denied_actions: list[dict[str, str]],
    stderr_text: str,
    response_text: str,
    *,
    cli: str = DEFAULT_CLI,
) -> list[str]:
    """Collect the refusal signals agy reports without failing the run.

    A refusal alone does not flip ``ok``: under ``--read-only`` a denied write
    or shell attempt is expected and the answer may still be complete.
    """
    warnings: list[str] = []
    if denied_actions:
        names = ", ".join(
            item["display_name"] or item["action"] for item in denied_actions
        )
        warnings.append(f"{cli} refused {len(denied_actions)} action(s): {names}")
    soft_denies = [
        line.strip()
        for line in stderr_text.splitlines()
        if any(marker in line for marker in SOFT_DENY_MARKERS)
    ]
    if soft_denies:
        excerpt = soft_denies[0][:STDERR_EXCERPT_CHARS]
        warnings.append(f"{cli} stderr reports a soft denial: {excerpt}")
    if DENY_RULE_MARKER in response_text:
        warnings.append(
            "a deny rule blocked at least one action (quoted in the response); "
            "check that the answer is complete"
        )
    return warnings


def read_agy_run(cli: str, stdout_text: str, stderr_text: str) -> AgyRun:
    """Parse, judge, and annotate one run's captured output."""
    response, session_id, status, denied, parsed = extract_agy_result(stdout_text)
    error = envelope_error(cli, parsed=parsed, status=status, response=response)
    return AgyRun(
        response=response if error is None else stdout_text,
        session_id=session_id,
        status=status,
        denied_actions=denied,
        error=error,
        warnings=antigravity_warnings(denied, stderr_text, response, cli=cli),
    )


def _emit(obj: dict) -> None:
    """Print a single JSON object to stdout."""
    print(json.dumps(obj, ensure_ascii=False))


class JsonArgumentParser(argparse.ArgumentParser):
    """Report usage errors as one JSON object on stdout with exit 1."""

    def error(self, message: str) -> NoReturn:
        _emit({"ok": False, "error": message})
        sys.exit(EXIT_BAD_ARGS)


def _read_text(path: Path, project_root: Path) -> tuple[str | None, str | None]:
    """Return ``(text, error)``; a relative *path* resolves under the root."""
    resolved = path if path.is_absolute() else project_root / path
    try:
        return resolved.read_text(encoding="utf-8", errors="replace"), None
    except OSError as exc:
        return None, f"cannot read {path}: {exc.strerror or exc}"


def main() -> int:
    parser = JsonArgumentParser(
        description="Check a saved `agy --output-format json` run.",
    )
    parser.add_argument(
        "--stdout-file",
        type=Path,
        required=True,
        help="File holding agy's stdout (the JSON envelope)",
    )
    parser.add_argument(
        "--stderr-file",
        type=Path,
        default=None,
        help="File holding agy's stderr, scanned for soft denials",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=PROJECT_ROOT,
        help="Repository root that relative file arguments resolve against "
        "(defaults to 4 levels above this script)",
    )
    args = parser.parse_args()

    stdout_text, error = _read_text(args.stdout_file, args.project_root)
    stderr_text: str | None = ""
    if error is None and args.stderr_file is not None:
        stderr_text, error = _read_text(args.stderr_file, args.project_root)
    if error is not None or stdout_text is None or stderr_text is None:
        _emit({"ok": False, "error": error or "input could not be read"})
        return EXIT_BAD_ARGS

    run = read_agy_run(DEFAULT_CLI, stdout_text, stderr_text)
    _emit(
        {
            "ok": run.error is None,
            "error": run.error,
            "status": run.status,
            "session_id": run.session_id,
            "denied_actions": run.denied_actions,
            "warnings": run.warnings,
        }
    )
    return EXIT_OK if run.error is None else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
