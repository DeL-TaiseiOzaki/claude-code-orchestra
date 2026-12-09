#!/usr/bin/env python3
"""Invoke a peer CLI agent (Claude Code or a CLI plug-in) as a subagent.

This is the cross-CLI counterpart of ``codex_consult.py``: whichever runtime is
the active main agent, it drives the others through their headless mode with
one hardened contract instead of a hand-written shell-out. A raw headless call
has the same four failure modes the Codex wrapper removes: an open stdin can
block on EOF in a non-TTY shell, stderr redirected away makes a crashed CLI
indistinguishable from an empty answer, a prompt with nested quotes breaks the
shell command, and a stalled call has no deadline. Here the prompt is a single
argv element (no shell), stdin is closed, stdout and stderr are captured to
timestamped files under ``.claude/logs/<cli>/``, and every outcome is reported
as a single JSON object.

Callees. ``claude`` is built in. Every other callee is a plug-in: a profile
``.claude/skills/<dir>/cli.json`` under ``--project-root`` whose ``wrapper`` is
``cli_consult.py`` (Antigravity ships as ``antigravity-system``). The profile
declares the headless argv shape (prompt flag, output format, print timeout,
access arguments, model flag) and a version-free model policy that
``model_resolver.py`` turns into the newest model id of the family on every
call. Deleting the plug-in directory removes the callee. Codex is NOT accepted
here: its sandbox modes and ``--config`` overrides need dedicated validation,
so it keeps its own wrapper and there is exactly one implementation per callee.

Access is unrestricted unless ``--read-only`` is passed, mapped onto each
CLI's native flag (claude ``--permission-mode plan``, a plug-in's
``read_only_args`` plus, when the profile declares them, session deny rules
sent through its ``settings_flag``; Antigravity ``--mode plan --settings
<json>``), so the granted access is visible in the call. A plug-in without
``read_only_args`` refuses the flag. A read-only mode is a policy rather than
a sandbox, so a read-only run of any callee that recorded edits fails the
call. ``--add-dir DIR`` (repeatable) adds an existing directory, such as
media outside the repository, to the callee's workspace as an absolute path.
``--cli-arg`` passthrough is screened by ``cli_args.py`` (an allowlist for
claude, a denylist of access, loading, and wrapper-owned flags for plug-ins).

Because the default is unrestricted, every run is bracketed by an
``edit_provenance`` snapshot and the resulting ``edits`` object names the
files the callee actually created, changed, or deleted, including files it
committed. With ``caller`` and ``label`` alongside it, a change in the tree
can be traced back to the subagent that asked for it.

Every prompt is sent as a delegated-executor prompt: ``executor_contract.py``
puts ``executor_contract.md`` before the caller's prompt and sets
``ORCHESTRA_ROLE=executor`` in the callee's environment; the payload names the
contract's ``executor_contract_sha``. The composed prompt that was actually
sent is always persisted next to the response (``{stem}.prompt.md``), so a
consult stays diagnosable; one over Linux's single-argument limit (128 KiB) is
refused before anything runs.

A JSON envelope is parsed for its answer (``agy_envelope.py``): a plug-in
whose envelope is not JSON, reports a status other than ``SUCCESS``, or
carries an empty answer fails the call with the raw stdout saved, and actions
the callee refused are reported as ``denied_actions`` plus a warning (a
refusal alone does not fail the call).

Usage:
    python3 cli_consult.py --cli claude --prompt-file p.txt --label design-review
    echo "Objective: ..." | python3 cli_consult.py --cli antigravity --prompt-stdin
    python3 cli_consult.py --cli antigravity --prompt-file p.txt --read-only \
        --add-dir /abs/path/to/media
    python3 cli_consult.py --cli antigravity --prompt-file p.txt --top
    python3 cli_consult.py --cli claude --prompt-file p.txt --caller feature-lead
    python3 cli_consult.py --cli claude --prompt-file p.txt \
        --cli-arg=--max-turns --cli-arg 8

Exit codes:
    0  the callee CLI exited 0, did not report an error, and its output was
       saved and verified
    1  bad args (missing/both prompt sources, unreadable prompt file, bad --cwd
       or --add-dir, unparseable --now, rejected passthrough argument, unknown
       --cli, flag unsupported by the chosen CLI, conflicting model flags, a
       composed prompt over the single-argv limit)
    2  the callee CLI is not on PATH, or its plug-in profile is invalid
    3  the callee CLI could not be started, failed, reported an error, a
       non-SUCCESS status or an empty response, timed out, violated
       --read-only, an explicit --family could not be resolved, the executor
       contract is unreadable, or a log file could not be written, created,
       or verified
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import NoReturn

import agy_envelope
import cli_args
import edit_provenance
import executor_contract
import model_resolver

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent

DEFAULT_TIMEOUT = 900
LABEL_RE = re.compile(r"^[a-z0-9-]+$")
BUILTIN_CLI = "claude"
AGY_JSON_PARSER = "agy-json"
MIN_PRINT_TIMEOUT_SEC = 1

# The built-in callee. `read_only` / `write` are the native permission flags
# this wrapper maps its access choice onto; `install_hint` is what a caller
# sees when the CLI is missing. Every other callee is described by its
# plug-in profile (`.claude/skills/*/cli.json`, see model_resolver.py).
CLI_SPECS: dict[str, dict] = {
    "claude": {
        "base": ["claude", "-p", "--output-format", "json"],
        "read_only": ["--permission-mode", "plan"],
        "write": ["--permission-mode", "bypassPermissions"],
        "model_flag": "--model",
        "resume_flag": "--resume",
        "add_dir_flag": "--add-dir",
        "install_hint": "install with `npm install -g @anthropic-ai/claude-code`",
    },
}

EXIT_OK = 0
EXIT_BAD_ARGS = 1
EXIT_NOT_FOUND = 2
EXIT_FAILED = 3

# Second-granularity timestamps collide: two consults started in the same second
# with the same --label (and `consult` is the default) used to write the same
# response file, so the second run silently destroyed the first run's answer.
# The repository now runs several agents in parallel, so the log stem is
# *reserved* with O_EXCL and a numeric suffix is appended on collision.
MAX_LOG_ATTEMPTS = 100


def _emit(obj: dict) -> None:
    """Print a single JSON object to stdout."""
    print(json.dumps(obj, ensure_ascii=False))


class JsonArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that reports usage errors through this tool's own
    JSON-on-stdout / exit-1 contract instead of argparse's default stderr
    text + exit(2) — so even an argparse-level failure stays machine-readable
    and never masquerades as this tool's exit code 2."""

    def error(self, message: str) -> NoReturn:
        _emit({"ok": False, "error": message})
        sys.exit(EXIT_BAD_ARGS)


def _repo_relative(path: Path, project_root: Path) -> str:
    """Render *path* as a repo-relative POSIX string when possible."""
    try:
        return path.relative_to(project_root).as_posix()
    except ValueError:
        return path.as_posix()


def _as_text(value: bytes | str | None) -> str:
    """Normalize subprocess-captured output that may be str, bytes, or None.

    ``subprocess.TimeoutExpired.stdout``/``.stderr`` hold whatever was
    captured before the timeout fired; they are not guaranteed to already be
    decoded even though the call requested ``text=True``.
    """
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def parse_now(value: str | None) -> tuple[datetime | None, str | None]:
    """Resolve the run's single clock reading, honouring ``--now``.

    The clock is read exactly once per run so every filename and field in one
    payload agrees, and so a test can pin the log names it then inspects.
    """
    if value is None:
        return datetime.now(tz=timezone.utc), None
    # Python 3.10's fromisoformat rejects the "Z" designator that 3.11 accepts.
    normalized = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        return datetime.fromisoformat(normalized), None
    except ValueError:
        return None, f"--now must be an ISO 8601 timestamp, got {value!r}"


def _guarded_mkdir(path: Path) -> str | None:
    """Create *path* and its parents; return an error message, never raise."""
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return f"cannot create log directory {path}: {exc}"
    return None


def _guarded_write(path: Path, text: str) -> str | None:
    """Write *text* to *path*; return an error message, never raise.

    An unwritable log directory used to surface as a bare ``OSError``
    traceback with no JSON at all, which a caller reading the exit code alone
    could not distinguish from a bad argument.
    """
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        return f"cannot write {path}: {exc}"
    return None


def _verify_written(path: Path, expected: str) -> str | None:
    """Confirm *path* holds exactly *expected*; return an error message.

    "The callee answered" and "we saved the answer" are two different claims.
    This makes the second one checked rather than assumed before ``ok: true``.
    """
    try:
        actual = path.read_text(encoding="utf-8")
    except OSError as exc:
        return f"cannot re-read {path} after writing it: {exc}"
    if actual != expected:
        return (
            f"{path} does not match the captured output "
            f"({len(actual)} chars on disk, {len(expected)} captured)"
        )
    return None


def reserve_log_stem(
    logs_dir: Path, timestamp: str, label: str
) -> tuple[str | None, str | None]:
    """Reserve a unique ``{timestamp}-{label}`` stem inside *logs_dir*.

    The response file is created with ``O_CREAT | O_EXCL`` so a concurrent run
    that picked the same second cannot take the same stem; the loser appends
    ``-2``, ``-3``, … instead of overwriting an existing answer. Returns
    ``(stem, error)`` with exactly one of the two set.
    """
    for attempt in range(1, MAX_LOG_ATTEMPTS + 1):
        stem = (
            f"{timestamp}-{label}" if attempt == 1 else f"{timestamp}-{label}-{attempt}"
        )
        try:
            fd = os.open(logs_dir / f"{stem}.md", os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            continue
        except OSError as exc:
            return None, f"cannot create response file for {stem!r}: {exc}"
        os.close(fd)
        return stem, None
    return (
        None,
        f"cannot find a free log name for {timestamp}-{label} "
        f"after {MAX_LOG_ATTEMPTS} attempts",
    )


def extract_claude_result(stdout_text: str) -> tuple[str, str | None, bool]:
    """Split ``claude -p --output-format json`` stdout into usable parts.

    Returns ``(response_text, session_id, reported_error)``. The envelope's
    ``result`` field is the answer itself, so callers get the clean response
    instead of a transport wrapper. Unparseable stdout is returned verbatim —
    a CLI that changed its output shape must not be reported as an empty
    answer.
    """
    try:
        payload = json.loads(stdout_text)
    except json.JSONDecodeError:
        return stdout_text, None, False
    if not isinstance(payload, dict):
        return stdout_text, None, False
    result = payload.get("result")
    text = result if isinstance(result, str) else stdout_text
    session_id = payload.get("session_id")
    return (
        text,
        session_id if isinstance(session_id, str) else None,
        bool(payload.get("is_error")),
    )


def _not_found_report(
    cli: str, install_hint: str, model: str | None, write_access: bool
) -> dict:
    """Build the JSON payload for the two ways a missing callee can surface."""
    return {
        "ok": False,
        "error": f"{cli} CLI not found on PATH; {install_hint}",
        "cli": cli,
        "model": model,
        "write_access": write_access,
    }


def _installed_clis(project_root: Path) -> list[str]:
    """Callees this wrapper accepts: the built-in one plus valid plug-ins."""
    profiles, _ = model_resolver.discover_profiles(project_root)
    plugins = sorted(
        profile.cli
        for profile in profiles
        if profile.wrapper == model_resolver.WRAPPER_HEADLESS
    )
    return [BUILTIN_CLI, *plugins]


def load_callee_profile(
    project_root: Path, cli: str
) -> tuple[model_resolver.Profile | None, int, str | None]:
    """Find the plug-in profile for a non-built-in ``--cli`` value.

    Returns ``(profile, exit_code, error)``; ``profile`` is set iff
    ``error`` is None. Profiles are looked up under *project_root* only.
    """
    try:
        if not model_resolver.CLI_ID_RE.fullmatch(cli):
            raise model_resolver.ProfileNotFoundError(cli)
        profile = model_resolver.find_profile(project_root, cli)
    except model_resolver.ProfileNotFoundError:
        installed = ", ".join(_installed_clis(project_root))
        return None, EXIT_BAD_ARGS, f"unknown --cli {cli!r}; installed: {installed}"
    except model_resolver.ProfileError as exc:
        return None, EXIT_NOT_FOUND, f"{cli} plug-in profile invalid: {exc}"
    if profile.wrapper != model_resolver.WRAPPER_HEADLESS or profile.headless is None:
        return (
            None,
            EXIT_BAD_ARGS,
            f"--cli {cli} has its own wrapper: use .claude/skills/_shared/"
            f"{profile.wrapper}",
        )
    return profile, EXIT_OK, None


def check_model_flags(
    args: argparse.Namespace, profile: model_resolver.Profile | None
) -> str | None:
    """Return an error message when the model-selection flags are unusable."""
    choosing = args.family is not None or args.top or args.effort is not None
    if profile is None:
        if choosing:
            return f"--family/--top/--effort are not supported for --cli {args.cli}"
        return None
    if profile.headless is None or profile.headless.model_flag is None:
        if choosing or args.model is not None:
            return (
                f"--model/--family/--top/--effort are not supported for "
                f"--cli {args.cli}"
            )
        return None
    if args.family is not None and args.top:
        return "--family and --top are mutually exclusive"
    if args.model is not None and (args.family is not None or args.top):
        return "--model cannot be combined with --family or --top"
    if args.model is not None and not model_resolver.MODEL_ID_RE.fullmatch(args.model):
        return f"--model must be a model id, got {args.model!r}"
    if args.family is not None and not model_resolver.FAMILY_RE.fullmatch(args.family):
        return f"--family must match [a-z0-9][a-z0-9-]*, got {args.family!r}"
    if args.effort is not None and not model_resolver.EFFORT_RE.fullmatch(args.effort):
        return f"--effort must match [a-z]+, got {args.effort!r}"
    if (
        args.effort is not None
        and args.model is not None
        and profile.model_policy.effort_in_id
    ):
        return (
            f"--effort cannot be combined with --model for --cli {args.cli}: "
            "the model id embeds the effort"
        )
    return None


def owned_flags(profile: model_resolver.Profile | None) -> frozenset[str]:
    """Flag names the callee's argv spec emits, refused as passthrough."""
    if profile is None:
        spec = CLI_SPECS[BUILTIN_CLI]
        tokens = [*spec["base"], *spec["read_only"], *spec["write"]]
        tokens += [spec["model_flag"], spec["resume_flag"], spec["add_dir_flag"]]
        return cli_args.flag_names(tokens)
    headless = profile.headless
    return cli_args.flag_names(headless.flag_tokens() if headless else ())


def build_claude_argv(
    prompt: str,
    *,
    read_only: bool,
    model: str | None,
    add_dirs: list[str],
    resume: str | None,
    passthrough: list[str],
) -> list[str]:
    """Argv for the built-in claude callee; the prompt is the final element."""
    spec = CLI_SPECS[BUILTIN_CLI]
    argv = [*spec["base"], *(spec["read_only"] if read_only else spec["write"])]
    if model is not None:
        argv.extend([spec["model_flag"], model])
    # Attached form: claude's --add-dir is variadic and would otherwise
    # swallow the positional prompt as one more directory.
    argv.extend(f"{spec['add_dir_flag']}={directory}" for directory in add_dirs)
    if resume is not None:
        argv.extend([spec["resume_flag"], resume])
    argv.extend(passthrough)
    argv.append(prompt)
    return argv


def build_headless_argv(
    profile: model_resolver.Profile,
    prompt: str,
    *,
    timeout: int,
    read_only: bool,
    model: str | None,
    add_dirs: list[str],
    passthrough: list[str],
) -> list[str]:
    """Argv for a plug-in callee, in the profile's headless shape.

    The prompt is the value of the prompt flag, so it comes immediately after
    it; every other flag follows. The CLI's own print timeout is set below the
    wrapper's deadline so the CLI can end the turn and still print its
    envelope before the wrapper kills it. A read-only run adds the profile's
    session deny rules as one JSON settings argument.
    """
    options = profile.headless
    if options is None:
        raise ValueError(f"{profile.cli} profile has no headless section")
    argv = [profile.executable, options.prompt_flag, prompt, *options.output_args]
    if options.timeout_flag is not None:
        print_timeout = max(MIN_PRINT_TIMEOUT_SEC, timeout - options.timeout_margin_sec)
        argv.extend([options.timeout_flag, f"{print_timeout}s"])
    argv.extend((options.read_only_args or ()) if read_only else options.write_args)
    if read_only and options.settings_flag is not None:
        deny = {"permissions": {"deny": list(options.read_only_deny_rules)}}
        argv.extend([options.settings_flag, json.dumps(deny, separators=(",", ":"))])
    argv.extend(f"{options.add_dir_flag}={directory}" for directory in add_dirs)
    if model is not None and options.model_flag is not None:
        argv.extend([options.model_flag, model])
    argv.extend(passthrough)
    return argv


def _read_only_violation(edits: dict) -> str | None:
    """Fail a read-only run (any callee) that recorded edits anyway."""
    if not edits.get("tracked") or edits.get("files_total", 0) <= 0:
        return None
    return (
        f"read-only run recorded edits to {edits['files_total']} file(s); "
        "plan mode is a policy, not a sandbox"
    )


def _build_parser() -> JsonArgumentParser:
    parser = JsonArgumentParser(
        description="Invoke a peer CLI agent as a subagent and capture its output.",
    )
    parser.add_argument(
        "--cli",
        required=True,
        help=(
            "Callee CLI: claude (built in) or the `cli` id of a plug-in "
            "profile under --project-root (.claude/skills/*/cli.json), e.g. "
            "antigravity. Codex has its own wrapper: codex_consult.py"
        ),
    )
    parser.add_argument("--prompt-file", type=Path, help="File containing the prompt")
    parser.add_argument(
        "--prompt-stdin",
        action="store_true",
        help="Read the prompt from stdin",
    )
    parser.add_argument(
        "--label",
        default="consult",
        help="[a-z0-9-] slug used in log filenames (default: consult)",
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        help=(
            "Deny the callee write access (default: unrestricted), mapped to "
            "its native flag (claude: --permission-mode plan; antigravity: "
            "--mode plan plus session deny rules for write_file, command, mcp, "
            "read_url and execute_url via --settings). A plug-in without a "
            "read-only mapping refuses the flag; any read-only run that "
            "records edits fails."
        ),
    )
    parser.add_argument(
        "--add-dir",
        action="append",
        default=[],
        type=Path,
        metavar="DIR",
        help=(
            "Add an existing directory to the callee's workspace for this run "
            "(repeatable), e.g. media outside the repository. Sent as an "
            "absolute path in the attached form --add-dir=<dir>."
        ),
    )
    parser.add_argument(
        "--caller",
        default=None,
        help=(
            "Name of the agent making this call (default: $ORCHESTRA_CALLER). "
            "Recorded with the edit set so a change can be traced back to the "
            "subagent that asked for it."
        ),
    )
    parser.add_argument(
        "--model",
        default=None,
        help=(
            "Explicit per-call model override (default: claude's own default; "
            "a plug-in resolves the newest model of its profile's family)"
        ),
    )
    parser.add_argument(
        "--family",
        default=None,
        help="Plug-ins only: resolve the newest model of this family instead",
    )
    parser.add_argument(
        "--top",
        action="store_true",
        help="Plug-ins only: resolve the profile's top family",
    )
    parser.add_argument(
        "--effort",
        default=None,
        help="Plug-ins only: reasoning effort instead of the profile's default",
    )
    parser.add_argument(
        "--resume",
        default=None,
        help="Continue a prior session by id (claude only)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help="Timeout in seconds (default: 900)",
    )
    parser.add_argument(
        "--cwd",
        type=Path,
        default=None,
        help="Working directory for the callee (default: --project-root)",
    )
    parser.add_argument(
        "--cli-arg",
        action="append",
        default=[],
        metavar="ARG",
        help=(
            "Forward one extra argument to the callee (repeatable). A value "
            "starting with '-' must use the '=' form, which argparse can "
            "read: --cli-arg=--max-turns --cli-arg 8. claude accepts only "
            "--max-turns, --max-budget-usd, --fallback-model, --effort and "
            "--append-system-prompt; a plug-in refuses access, loading and "
            "wrapper-owned flags (see cli_args.py)."
        ),
    )
    parser.add_argument(
        "--now",
        default=None,
        help="ISO 8601 timestamp to stamp instead of the real clock",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=PROJECT_ROOT,
        help="Repository root (defaults to 4 levels above this script)",
    )
    return parser


def main() -> int:  # noqa: C901 — single-function CLI entry point
    args = _build_parser().parse_args()
    project_root = args.project_root

    # --- Validate prompt source: exactly one of --prompt-file/--prompt-stdin ---
    if bool(args.prompt_file) == bool(args.prompt_stdin):
        _emit(
            {
                "ok": False,
                "error": "exactly one of --prompt-file or --prompt-stdin is required",
            }
        )
        return EXIT_BAD_ARGS

    # --- Validate label (used verbatim in log filenames) ---
    if not LABEL_RE.match(args.label):
        _emit(
            {"ok": False, "error": f"--label must match [a-z0-9-]+, got {args.label!r}"}
        )
        return EXIT_BAD_ARGS

    # --- Validate --cwd up front so a bad path is never misread as "CLI missing" ---
    if args.cwd is not None and not args.cwd.is_dir():
        _emit({"ok": False, "error": f"--cwd is not a directory: {args.cwd}"})
        return EXIT_BAD_ARGS

    # --- Validate --add-dir; absolute, so the callee's cwd cannot reinterpret it ---
    for directory in args.add_dir:
        if not directory.is_dir():
            _emit({"ok": False, "error": f"--add-dir is not a directory: {directory}"})
            return EXIT_BAD_ARGS
    add_dirs = [str(directory.resolve()) for directory in args.add_dir]

    # --- Resolve the run's single clock reading ---
    now, now_error = parse_now(args.now)
    if now is None:
        _emit({"ok": False, "error": now_error})
        return EXIT_BAD_ARGS

    # --- Load prompt ---
    if args.prompt_file is not None:
        try:
            prompt = args.prompt_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            _emit({"ok": False, "error": f"cannot read prompt file: {exc}"})
            return EXIT_BAD_ARGS
    else:
        prompt = sys.stdin.read()

    # --- The callee must know it is a delegated executor, not the main agent ---
    try:
        prompt, contract_sha = executor_contract.prepare_prompt(
            prompt, timeout_sec=args.timeout
        )
    except executor_contract.ContractError as exc:
        _emit({"ok": False, "cli": args.cli, "error": str(exc), "artifacts": []})
        return EXIT_FAILED
    # The prompt is its own argv element for every callee; exec would reject
    # it with E2BIG, so refuse it before anything is spent on it.
    oversized_error = executor_contract.oversized_argv_error([prompt])
    if oversized_error:
        _emit({"ok": False, "cli": args.cli, "error": oversized_error})
        return EXIT_BAD_ARGS

    # --- Resolve the callee: built-in claude or a plug-in profile ---
    profile: model_resolver.Profile | None = None
    if args.cli != BUILTIN_CLI:
        profile, profile_exit, profile_error = load_callee_profile(
            project_root, args.cli
        )
        if profile is None:
            _emit({"ok": False, "cli": args.cli, "error": profile_error})
            return profile_exit
    if profile is None:
        spec = CLI_SPECS[BUILTIN_CLI]
        executable, install_hint = spec["base"][0], spec["install_hint"]
        resume_supported, read_only_supported, add_dir_supported = True, True, True
    else:
        headless = profile.headless
        executable, install_hint = profile.executable, profile.install_hint
        resume_supported = headless is not None and headless.resume_flag is not None
        read_only_supported = (
            headless is not None and headless.read_only_args is not None
        )
        add_dir_supported = headless is not None and headless.add_dir_flag is not None

    # --- Validate passthrough arguments against what this callee's argv owns ---
    allowed = cli_args.CLAUDE_ALLOWED_FLAGS if profile is None else None
    cli_arg_error = cli_args.validate_cli_args(
        args.cli_arg, owned_flags(profile), allowed
    )
    if cli_arg_error:
        _emit({"ok": False, "cli": args.cli, "error": cli_arg_error})
        return EXIT_BAD_ARGS

    # --- Reject flags the chosen callee has no equivalent for ---
    for flag, used, supported in (
        ("--resume", args.resume is not None, resume_supported),
        ("--add-dir", bool(add_dirs), add_dir_supported),
    ):
        if used and not supported:
            _emit(
                {"ok": False, "error": f"{flag} is not supported for --cli {args.cli}"}
            )
            return EXIT_BAD_ARGS

    # Refusing is the honest answer: silently running unrestricted under a
    # flag that says read-only would make the call itself a lie about the
    # access it granted.
    if args.read_only and not read_only_supported:
        _emit(
            {
                "ok": False,
                "error": (
                    f"--read-only is not supported for --cli {args.cli}: its "
                    "headless mode auto-approves every tool call, so the "
                    "restriction cannot be enforced from the caller"
                ),
            }
        )
        return EXIT_BAD_ARGS

    model_flag_error = check_model_flags(args, profile)
    if model_flag_error:
        _emit({"ok": False, "cli": args.cli, "error": model_flag_error})
        return EXIT_BAD_ARGS

    write_access = not args.read_only
    access_mode = "write" if write_access else "read-only"
    caller = args.caller or os.environ.get("ORCHESTRA_CALLER") or None

    # --- the callee must be resolvable on PATH before we attempt to run it ---
    # The resolved path is what runs: exec's own PATH walk would skip an entry
    # it cannot execute and silently start a later same-named binary.
    resolved_executable = shutil.which(executable)
    if resolved_executable is None:
        _emit(_not_found_report(args.cli, install_hint, args.model, write_access))
        return EXIT_NOT_FOUND

    # --- Model selection: before the edit snapshot, so a cache write is
    # never reported as an edit ---
    model = args.model
    model_fields: dict = {
        "model": model,
        "family": None,
        "effort": None,
        "model_source": "flag" if model is not None else "cli-default",
        "catalog_source": None,
    }
    warnings: list[str] = []
    cache_artifacts: list[str] = []
    if profile is not None and model is None:
        resolution = model_resolver.resolve_model(
            profile,
            project_root,
            now,
            family=args.family,
            top=args.top,
            effort=args.effort,
        )
        model = resolution.model
        model_fields = {
            "model": model,
            "family": resolution.family,
            "effort": resolution.effort,
            "model_source": resolution.model_source,
            "catalog_source": resolution.catalog_source,
        }
        warnings.extend(resolution.warnings)
        if resolution.cache_file is not None:
            cache_artifacts.append(resolution.cache_file)
        if resolution.error is not None:
            _emit(
                {
                    "ok": False,
                    "cli": args.cli,
                    **model_fields,
                    "write_access": write_access,
                    "access_mode": access_mode,
                    "artifacts": cache_artifacts,
                    "warnings": warnings,
                    "error": resolution.error,
                }
            )
            return EXIT_FAILED

    # --- Reserve the log stem before spending a subagent call on it ---
    logs_dir = project_root / ".claude" / "logs" / args.cli
    mkdir_error = _guarded_mkdir(logs_dir)
    if mkdir_error:
        _emit({"ok": False, "cli": args.cli, "error": mkdir_error, "artifacts": []})
        return EXIT_FAILED
    timestamp = now.strftime("%Y%m%dT%H%M%SZ")
    stem, stem_error = reserve_log_stem(logs_dir, timestamp, args.label)
    if stem is None:
        _emit({"ok": False, "cli": args.cli, "error": stem_error, "artifacts": []})
        return EXIT_FAILED
    response_path = logs_dir / f"{stem}.md"
    stderr_path = logs_dir / f"{stem}.err.log"
    prompt_path = logs_dir / f"{stem}.prompt.md"

    # The prompt is persisted before the call, so a timeout or a crash still
    # leaves the exact text that was sent — including on the --prompt-stdin
    # path, where it previously existed nowhere.
    prompt_write_error = _guarded_write(prompt_path, prompt)
    if prompt_write_error:
        _emit(
            {
                "ok": False,
                "cli": args.cli,
                "error": prompt_write_error,
                "response_file": _repo_relative(response_path, project_root),
                "artifacts": [_repo_relative(response_path, project_root)],
            }
        )
        return EXIT_FAILED

    cwd = args.cwd if args.cwd is not None else project_root
    # The prompt is a single argv element and is never shell-expanded.
    if profile is None:
        argv = build_claude_argv(
            prompt,
            read_only=args.read_only,
            model=model,
            add_dirs=add_dirs,
            resume=args.resume,
            passthrough=args.cli_arg,
        )
    else:
        argv = build_headless_argv(
            profile,
            prompt,
            timeout=args.timeout,
            read_only=args.read_only,
            model=model,
            add_dirs=add_dirs,
            passthrough=args.cli_arg,
        )

    timed_out = False
    timeout_error: str | None = None
    start_error: str | None = None
    stdout_text = ""
    stderr_text = ""
    exit_code: int | None = None

    # Provenance brackets the call as tightly as possible: work already in the
    # tree when the snapshot is taken hashes identically afterwards and is not
    # attributed to this run.
    before_snapshot, _ = edit_provenance.take_snapshot(project_root)

    start = time.monotonic()
    try:
        result = subprocess.run(
            argv,
            executable=resolved_executable,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=args.timeout,
            cwd=cwd,
            env=executor_contract.executor_env(),
        )
        stdout_text = result.stdout
        stderr_text = result.stderr
        exit_code = result.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        stdout_text = _as_text(exc.stdout)
        stderr_text = _as_text(exc.stderr)
        timeout_error = f"{args.cli} timed out after {args.timeout}s"
    except FileNotFoundError:
        # Defensive fallback: PATH changed between the shutil.which check
        # above and this call, or the resolved entry was not executable.
        _emit(_not_found_report(args.cli, install_hint, model, write_access))
        return EXIT_NOT_FOUND
    except OSError as exc:
        # exec itself failed (not executable, exec format error, E2BIG from
        # the total argv + environment size): a JSON error, never a traceback.
        start_error = f"cannot start {args.cli}: {exc}"
    duration_sec = round(time.monotonic() - start, 3)
    edits = edit_provenance.edits_since(project_root, before_snapshot)

    session_id: str | None = None
    status: str | None = None
    denied_actions: list[dict[str, str]] = []
    claude_envelope_error: str | None = None
    envelope_error: str | None = None
    read_only_error: str | None = None
    response_text = stdout_text
    ran = not timed_out and start_error is None
    if profile is None and ran:
        response_text, session_id, reported_error = extract_claude_result(stdout_text)
        if reported_error:
            claude_envelope_error = (
                f"{args.cli} reported an error in its result envelope"
            )
    elif profile is not None and profile.headless is not None:
        if profile.headless.output_parser == AGY_JSON_PARSER and ran:
            agy_run = agy_envelope.read_agy_run(args.cli, stdout_text, stderr_text)
            response_text, session_id = agy_run.response, agy_run.session_id
            status, denied_actions = agy_run.status, agy_run.denied_actions
            envelope_error = agy_run.error
            warnings.extend(agy_run.warnings)
    if args.read_only:
        read_only_error = _read_only_violation(edits)
        if not edits.get("tracked"):
            warnings.append(
                "read-only run not verified: edit provenance unavailable "
                f"({edits.get('reason')})"
            )

    artifacts = [
        _repo_relative(prompt_path, project_root),
        _repo_relative(response_path, project_root),
    ]
    write_failure = _guarded_write(response_path, response_text)
    stderr_file: str | None = None
    if stderr_text and write_failure is None:
        write_failure = _guarded_write(stderr_path, stderr_text)
        if write_failure is None:
            stderr_file = _repo_relative(stderr_path, project_root)
            artifacts.append(stderr_file)
    artifacts.extend(cache_artifacts)
    # Saving the answer is verified, not assumed: a truncated or replaced
    # response file must not be reported as a successful consult.
    response_verified = False
    if write_failure is None:
        write_failure = _verify_written(response_path, response_text)
        response_verified = write_failure is None

    # First matching failure wins. Claude keeps its upstream precedence (an
    # error envelope is named even when the exit code is also non-zero).
    exit_error = (
        f"{args.cli} exited with code {exit_code}"
        if exit_code != 0 and not timed_out
        else None
    )
    error = next(
        (
            reason
            for reason in (
                timeout_error,
                start_error,
                claude_envelope_error,
                exit_error,
                envelope_error,
                read_only_error,
            )
            if reason is not None
        ),
        None,
    )
    ok = error is None
    if write_failure is not None:
        error = write_failure if error is None else f"{error}; and {write_failure}"
        ok = False

    _emit(
        {
            "ok": ok,
            "exit_code": exit_code,
            "cli": args.cli,
            **model_fields,
            "caller": caller,
            "label": args.label,
            "write_access": write_access,
            "access_mode": access_mode,
            "executor_contract_sha": contract_sha,
            "add_dirs": add_dirs,
            "edits": edits,
            "session_id": session_id,
            "status": status,
            "denied_actions": denied_actions,
            "timed_out": timed_out,
            "duration_sec": duration_sec,
            "prompt_file": _repo_relative(prompt_path, project_root),
            "response_file": _repo_relative(response_path, project_root),
            "response_verified": response_verified,
            "stderr_file": stderr_file,
            "response_chars": len(response_text),
            "response_head": response_text[:400],
            "artifacts": artifacts,
            "warnings": warnings,
            "error": error,
        }
    )
    return EXIT_OK if ok else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
