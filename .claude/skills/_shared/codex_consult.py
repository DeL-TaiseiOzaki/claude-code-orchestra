#!/usr/bin/env python3
"""Safely invoke the Codex CLI and capture its output deterministically.

Skills consult Codex through this wrapper instead of shelling out to
``codex exec`` directly. A hand-written invocation has three failure modes
this removes: redirecting stderr away makes a crashed CLI indistinguishable
from an empty answer, prompts containing nested quotes break the shell
command, and an open stdin makes ``codex exec`` wait for EOF forever. Here
the prompt is a single argv element (no shell), stdin is closed, stdout and
stderr are captured to timestamped files under ``.claude/logs/codex/``, and
every outcome is reported as a single JSON object.

Every prompt is sent as a delegated-executor prompt: ``executor_contract.md``
comes first, then the caller's prompt unchanged, and ``ORCHESTRA_ROLE=executor``
is set in Codex's environment (see ``executor_contract.py``); the payload names
the contract's ``executor_contract_sha``. The composed prompt that was actually
sent is always persisted next to the response (``{stem}.prompt.md``), including
on the ``--prompt-stdin`` path, so a consult stays diagnosable after the fact.
A composed prompt over Linux's single-argument limit (128 KiB) is refused
before Codex is started. With neither ``--prompt-file`` nor
``--prompt-stdin``, the prompt is read from the label's conventional path,
``.claude/logs/codex/prompt-{label}.md``.

Model and effort come from the Codex plug-in profile
``.claude/skills/codex-system/cli.json``, resolved per call by
``model_resolver.py``: the newest model of the profile's family (``--top``
selects the profile's top family, ``--family`` names one explicitly) and the
profile's reasoning effort, clamped to what that model offers. No model
version is pinned anywhere. Per-call flags beat the ``CODEX_MODEL`` pin, which
beats the profile (``--model`` > ``--family``/``--top`` > ``CODEX_MODEL`` >
profile family). The payload reports how the model was chosen
(``model_source``, ``catalog_source``, ``warnings``).

``--sandbox`` defaults to the profile's ``codex.default_sandbox``. The flag is
sent explicitly on every call, so what was granted is readable in the command
rather than inherited from a config file, and ``--sandbox read-only`` remains
the right choice for planning and review consultations.

Because the default is unrestricted, every run is bracketed by an
``edit_provenance`` snapshot and the resulting ``edits`` object names the
files Codex actually created, changed, or deleted — including files it
committed. Together with ``caller`` and ``label`` that turns "some agent
rewrote this" into an answerable question.

Usage:
    python3 codex_consult.py --prompt-file prompt.txt --label design-review
    python3 codex_consult.py --label design-review   # reads prompt-design-review.md
    echo "Objective: ..." | python3 codex_consult.py --prompt-stdin
    python3 codex_consult.py --prompt-file p.txt --effort low
    python3 codex_consult.py --prompt-file p.txt --top   # the top-tier family
    python3 codex_consult.py --prompt-file p.txt --sandbox read-only  # review call
    python3 codex_consult.py --prompt-file p.txt --caller general-purpose-opus

Exit codes:
    0  codex exec exited 0 and its output was saved and verified
    1  bad args (both prompt sources, unreadable prompt file, bad --cwd,
       unparseable --now, --model with --family/--top, --family with --top,
       --effort with a --config effort override, an invalid --model, --family,
       --effort or $CODEX_MODEL, a composed prompt over the single-argv limit)
    2  codex CLI not found on PATH, or the codex plug-in profile
       (.claude/skills/codex-system/cli.json) is missing or invalid
    3  codex exec exited non-zero or timed out, a log file could not be
       written, created, or verified, an explicit --family could not be
       resolved, or the executor contract is unreadable
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import NoReturn

import edit_provenance
import executor_contract
import model_resolver

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent

DEFAULT_TIMEOUT = 600
SANDBOX_CHOICES = ["read-only", "workspace-write", "danger-full-access"]
CODEX_CLI_ID = "codex"
MODEL_SOURCE_FLAG = "flag"
MODEL_SOURCE_ENV = "env"
LABEL_RE = re.compile(r"^[a-z0-9-]+$")

# --config KEY=VALUE overrides forwarded to codex. Keys are constrained to the
# dotted-identifier shape codex itself uses, and the two keys that decide what
# Codex is allowed to touch are refused: the caller's --sandbox must stay the
# single visible statement of write access, not something a config override can
# quietly contradict.
CONFIG_KEY_RE = re.compile(r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")
CONFIG_KEY_DENYLIST = ("sandbox", "approval")

# Second-granularity timestamps collide: two consults started in the same second
# with the same --label (and `consult` is the default) used to write the same
# response file, so the second run silently destroyed the first run's answer.
# The repository now runs several agents in parallel, so the log stem is
# *reserved* with O_EXCL and a numeric suffix is appended on collision.
MAX_LOG_ATTEMPTS = 100

EXIT_OK = 0
EXIT_BAD_ARGS = 1
EXIT_NOT_FOUND = 2
EXIT_FAILED = 3


@dataclass(frozen=True)
class ModelChoice:
    """How this call's model and effort were chosen, ready for the payload."""

    model: str | None  # None => no --model flag is sent
    family: str | None
    effort: str | None
    model_source: str  # "flag" | "env" | "resolved" | "cli-default"
    catalog_source: str | None  # None when the catalog was not consulted
    warnings: tuple[str, ...]
    cache_file: str | None
    error: str | None


def _emit(obj: dict) -> None:
    """Print a single JSON object to stdout."""
    print(json.dumps(obj, ensure_ascii=False))


class JsonArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that reports usage errors through this tool's own
    JSON-on-stdout / exit-1 contract instead of argparse's default stderr
    text + exit(2) — so even an argparse-level failure (an unknown flag, or a
    value that looks like an option) stays machine-readable and never
    masquerades as this tool's exit code 2."""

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

    "Codex answered" and "we saved the answer" are two different claims. This
    makes the second one checked rather than assumed before ``ok: true``.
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


def validate_config_overrides(overrides: list[str]) -> str | None:
    """Return an error message if any ``--config`` override is unusable."""
    for override in overrides:
        key, separator, value = override.partition("=")
        if not separator or not key or not value:
            return f"--config must be KEY=VALUE, got {override!r}"
        if not CONFIG_KEY_RE.match(key):
            return f"--config key must be a dotted identifier, got {key!r}"
        if any(denied in key for denied in CONFIG_KEY_DENYLIST):
            return (
                f"--config {key!r} is refused: pass --sandbox explicitly instead "
                "so the granted access stays visible in the call"
            )
    return None


def _matching(pattern: re.Pattern[str], what: str) -> Callable[[str], str]:
    """Build an argparse ``type=`` that accepts only strings fully matching."""

    def convert(value: str) -> str:
        if not pattern.fullmatch(value):
            raise argparse.ArgumentTypeError(
                f"{what} must match {pattern.pattern}, got {value!r}"
            )
        return value

    return convert


def _caller_config_value(overrides: list[str], key: str) -> str | None:
    """Return the value of the last ``--config KEY=...`` for *key*, if any."""
    found: str | None = None
    for override in overrides:
        name, _, value = override.partition("=")
        if name == key:
            found = value
    return found


def _not_found_report(
    choice: ModelChoice | None,
    sandbox: str,
    write_access: bool,
    detail: str,
    install_hint: str,
    warnings: tuple[str, ...] = (),
) -> dict:
    """Build the JSON payload for the two ways codex-missing can surface."""
    return {
        "ok": False,
        "error": f"{detail}; {install_hint}",
        "model": choice.model if choice else None,
        "family": choice.family if choice else None,
        "effort": choice.effort if choice else None,
        "model_source": choice.model_source if choice else None,
        "sandbox": sandbox,
        "write_access": write_access,
        "warnings": list(warnings),
    }


def choose_model(
    args: argparse.Namespace,
    profile: model_resolver.Profile,
    now: datetime,
    env_model: str | None,
    caller_effort: str | None,
) -> ModelChoice:
    """Apply the precedence ``--model`` > ``--family``/``--top`` > env > profile.

    Only the last two reach the catalog through ``model_resolver``; ``--model``
    and ``$CODEX_MODEL`` are used verbatim, without consulting it.
    """
    policy = profile.model_policy
    requested_effort = args.effort or policy.effort
    if args.model is not None:
        return ModelChoice(
            args.model, None, requested_effort, MODEL_SOURCE_FLAG, None, (), None, None
        )
    if env_model and args.family is None and not args.top:
        warning = (
            f"model pinned by CODEX_MODEL={env_model}; "
            f"unset it to use the newest {policy.family}"
        )
        return ModelChoice(
            env_model,
            None,
            requested_effort,
            MODEL_SOURCE_ENV,
            None,
            (warning,),
            None,
            None,
        )
    resolution = model_resolver.resolve_model(
        profile,
        args.project_root,
        now,
        family=args.family,
        top=args.top,
        effort=caller_effort or args.effort,
    )
    warnings = resolution.warnings
    if caller_effort is not None:
        # The caller's --config effort is forwarded verbatim, so a clamp
        # warning computed for the profile effort would describe a value that
        # is never sent.
        warnings = tuple(w for w in warnings if not w.startswith("effort '"))
    return ModelChoice(
        resolution.model,
        resolution.family,
        resolution.effort,
        resolution.model_source,
        resolution.catalog_source,
        warnings,
        resolution.cache_file,
        resolution.error,
    )


def main() -> int:  # noqa: C901 — single-function CLI entry point
    parser = JsonArgumentParser(
        description="Safely invoke the Codex CLI and capture its output.",
    )
    parser.add_argument(
        "--prompt-file",
        type=Path,
        help=(
            "File containing the prompt (default: .claude/logs/codex/prompt-{label}.md)"
        ),
    )
    parser.add_argument(
        "--prompt-stdin",
        action="store_true",
        help="Read the prompt from stdin instead of a file",
    )
    parser.add_argument(
        "--label",
        default="consult",
        help="[a-z0-9-] slug used in log filenames (default: consult)",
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
        "--sandbox",
        choices=SANDBOX_CHOICES,
        default=None,
        help=(
            "Codex sandbox mode (default: the plug-in profile's "
            "codex.default_sandbox). Pass --sandbox read-only for planning and "
            "review calls."
        ),
    )
    parser.add_argument(
        "--model",
        type=_matching(model_resolver.MODEL_ID_RE, "--model"),
        default=None,
        help=(
            "Use exactly this model id for this call, skipping the catalog. "
            "Cannot be combined with --family or --top."
        ),
    )
    parser.add_argument(
        "--family",
        type=_matching(model_resolver.FAMILY_RE, "--family"),
        default=None,
        help=(
            "Resolve the newest model of this family instead of the profile's "
            "family. Fails (exit 3) when the catalog has no such family."
        ),
    )
    parser.add_argument(
        "--top",
        action="store_true",
        help=(
            "Resolve the newest model of the profile's top_family. Falls back "
            "to the profile family, with a warning, when the catalog lacks it."
        ),
    )
    parser.add_argument(
        "--effort",
        type=_matching(model_resolver.EFFORT_RE, "--effort"),
        default=None,
        help=(
            "Reasoning effort for this call (default: the profile's effort; "
            "clamped to what the resolved model offers). Cannot be combined "
            "with a --config override of the effort key."
        ),
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help="Timeout in seconds (default: 600)",
    )
    parser.add_argument(
        "--cwd",
        type=Path,
        default=None,
        help="Working directory for codex exec (default: --project-root)",
    )
    parser.add_argument(
        "--skip-git-repo-check",
        action="store_true",
        help="Forward codex exec's --skip-git-repo-check (non-git working dir)",
    )
    parser.add_argument(
        "--config",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help=(
            "Forward a codex --config override (repeatable), e.g. "
            "hide_agent_reasoning=true. Sandbox and approval keys are refused."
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
    args = parser.parse_args()
    project_root = args.project_root

    # --- Validate prompt source: at most one of --prompt-file/--prompt-stdin ---
    # Neither is allowed: the prompt then comes from the label's conventional
    # path, which is what five skills used to hand-type on every call.
    if args.prompt_file is not None and args.prompt_stdin:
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

    # --- Validate --cwd up front so a bad path is never misread as "codex missing" ---
    if args.cwd is not None and not args.cwd.is_dir():
        _emit({"ok": False, "error": f"--cwd is not a directory: {args.cwd}"})
        return EXIT_BAD_ARGS

    # --- Validate --config overrides ---
    config_error = validate_config_overrides(args.config)
    if config_error:
        _emit({"ok": False, "error": config_error})
        return EXIT_BAD_ARGS

    # --- Resolve the run's single clock reading ---
    now, now_error = parse_now(args.now)
    if now is None:
        _emit({"ok": False, "error": now_error})
        return EXIT_BAD_ARGS

    logs_dir = project_root / ".claude" / "logs" / "codex"

    # --- Load prompt ---
    prompt_source: Path | None = args.prompt_file
    if prompt_source is None and not args.prompt_stdin:
        prompt_source = logs_dir / f"prompt-{args.label}.md"
    if prompt_source is not None:
        try:
            prompt = prompt_source.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            hint = (
                ""
                if args.prompt_file is not None
                else " (the default path for --label; pass --prompt-file or "
                "--prompt-stdin to use another source)"
            )
            _emit({"ok": False, "error": f"cannot read prompt file: {exc}{hint}"})
            return EXIT_BAD_ARGS
    else:
        prompt = sys.stdin.read()

    # --- Codex must know it is a delegated executor, not the main agent ---
    try:
        prompt, contract_sha = executor_contract.prepare_prompt(
            prompt, timeout_sec=args.timeout
        )
    except executor_contract.ContractError as exc:
        _emit({"ok": False, "error": str(exc), "artifacts": []})
        return EXIT_FAILED
    # The composed prompt is one argv element; refuse it before exec would.
    oversized_error = executor_contract.oversized_argv_error([prompt])
    if oversized_error:
        _emit({"ok": False, "error": oversized_error})
        return EXIT_BAD_ARGS

    # --- Per-call model flags must not contradict each other ---
    if args.model is not None and (args.family is not None or args.top):
        _emit({"ok": False, "error": "--model cannot be combined with --family/--top"})
        return EXIT_BAD_ARGS
    if args.family is not None and args.top:
        _emit({"ok": False, "error": "--family cannot be combined with --top"})
        return EXIT_BAD_ARGS
    # An empty CODEX_MODEL is treated as unset: codex rejects an empty --model,
    # and an exported-but-blank variable is a common shell accident. Per-call
    # flags beat it, so it is only validated when it would actually be used.
    env_model = os.environ.get("CODEX_MODEL") or None
    per_call_model = args.model is not None or args.family is not None or args.top
    if (
        env_model is not None
        and not per_call_model
        and not model_resolver.MODEL_ID_RE.fullmatch(env_model)
    ):
        _emit(
            {
                "ok": False,
                "error": "CODEX_MODEL must match "
                f"{model_resolver.MODEL_ID_RE.pattern}, got {env_model!r}",
            }
        )
        return EXIT_BAD_ARGS

    # --- The codex plug-in profile decides sandbox, model policy and config ---
    try:
        profile = model_resolver.find_profile(project_root, CODEX_CLI_ID)
    except model_resolver.ProfileNotFoundError:
        _emit(
            {
                "ok": False,
                "error": (
                    'codex plug-in not installed: no .claude/skills/*/cli.json with "cli": '
                    f'"codex" under {project_root.as_posix()}; restore '
                    ".claude/skills/codex-system/ or use the claude-only edition"
                ),
            }
        )
        return EXIT_NOT_FOUND
    except model_resolver.ProfileError as exc:
        _emit({"ok": False, "error": f"codex plug-in profile invalid: {exc}"})
        return EXIT_NOT_FOUND
    codex_options = profile.codex
    if codex_options is None:
        _emit(
            {
                "ok": False,
                "error": "codex plug-in profile invalid: "
                f"{profile.path.as_posix()} has no codex section",
            }
        )
        return EXIT_NOT_FOUND
    caller_effort = _caller_config_value(args.config, codex_options.effort_config_key)
    if args.effort is not None and caller_effort is not None:
        _emit(
            {
                "ok": False,
                "error": f"--effort cannot be combined with --config "
                f"{codex_options.effort_config_key}=...; pass only one",
            }
        )
        return EXIT_BAD_ARGS

    sandbox = args.sandbox or codex_options.default_sandbox
    write_access = sandbox != "read-only"
    caller = args.caller or os.environ.get("ORCHESTRA_CALLER") or None

    # --- codex must be resolvable on PATH before we attempt to run it ---
    # This precedes model resolution so an invalid invocation never spawns a
    # catalog call.
    if shutil.which(profile.executable) is None:
        _emit(
            _not_found_report(
                None,
                sandbox,
                write_access,
                "codex CLI not found on PATH",
                profile.install_hint,
            )
        )
        return EXIT_NOT_FOUND

    # --- Choose the model and effort (may consult the catalog) ---
    # Done before the edit snapshot so the catalog cache it may write is never
    # attributed to Codex.
    choice = choose_model(args, profile, now, env_model, caller_effort)
    if choice.error is not None:
        _emit(
            {
                "ok": False,
                "exit_code": None,
                "model": choice.model,
                "family": choice.family,
                "effort": choice.effort,
                "model_source": choice.model_source,
                "catalog_source": choice.catalog_source,
                "caller": caller,
                "label": args.label,
                "sandbox": sandbox,
                "write_access": write_access,
                "artifacts": [choice.cache_file] if choice.cache_file else [],
                "warnings": list(choice.warnings),
                "error": choice.error,
            }
        )
        return EXIT_FAILED
    effective_effort = caller_effort if caller_effort is not None else choice.effort

    # --- Reserve the log stem before spending a Codex call on it ---
    mkdir_error = _guarded_mkdir(logs_dir)
    if mkdir_error:
        _emit({"ok": False, "error": mkdir_error, "artifacts": []})
        return EXIT_FAILED
    timestamp = now.strftime("%Y%m%dT%H%M%SZ")
    stem, stem_error = reserve_log_stem(logs_dir, timestamp, args.label)
    if stem is None:
        _emit({"ok": False, "error": stem_error, "artifacts": []})
        return EXIT_FAILED
    response_path = logs_dir / f"{stem}.md"
    stderr_path = logs_dir / f"{stem}.err.log"
    prompt_path = logs_dir / f"{stem}.prompt.md"

    # The prompt is persisted before the call, so a timeout or a crash still
    # leaves the exact text that was sent — including on the --prompt-stdin
    # path, where it previously existed nowhere.
    write_error = _guarded_write(prompt_path, prompt)
    if write_error:
        _emit(
            {
                "ok": False,
                "error": write_error,
                "response_file": _repo_relative(response_path, project_root),
                "artifacts": [_repo_relative(response_path, project_root)],
            }
        )
        return EXIT_FAILED

    cwd = args.cwd if args.cwd is not None else project_root
    argv = [profile.executable, "exec"]
    if choice.model is not None:
        argv.extend(["--model", choice.model])
    argv.extend(["--sandbox", sandbox])
    if args.skip_git_repo_check:
        argv.append("--skip-git-repo-check")
    # Profile config defaults yield to anything the caller passed for the key;
    # a caller's own effort override is forwarded verbatim, last.
    caller_keys = {override.partition("=")[0] for override in args.config}
    wrapper_config: list[tuple[str, str]] = []
    if caller_effort is None and effective_effort is not None:
        wrapper_config.append((codex_options.effort_config_key, effective_effort))
    wrapper_config.extend(
        (key, value)
        for key, value in codex_options.config_defaults
        if key not in caller_keys
    )
    for key, value in wrapper_config:
        argv.extend(["--config", f"{key}={value}"])
    for override in args.config:
        argv.extend(["--config", override])
    # The prompt is always the final argv element and is never shell-expanded.
    argv.append(prompt)

    timed_out = False
    error: str | None = None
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
        error = f"codex exec timed out after {args.timeout}s"
    except FileNotFoundError as exc:
        # Defensive fallback: PATH changed between the shutil.which check
        # above and this call, or the resolved entry was not executable.
        _emit(
            _not_found_report(
                choice,
                sandbox,
                write_access,
                f"codex CLI not found: {exc}",
                profile.install_hint,
                choice.warnings,
            )
        )
        return EXIT_NOT_FOUND
    duration_sec = round(time.monotonic() - start, 3)
    edits = edit_provenance.edits_since(project_root, before_snapshot)

    artifacts = [
        _repo_relative(prompt_path, project_root),
        _repo_relative(response_path, project_root),
    ]
    write_failure = _guarded_write(response_path, stdout_text)
    stderr_file: str | None = None
    if stderr_text and write_failure is None:
        write_failure = _guarded_write(stderr_path, stderr_text)
        if write_failure is None:
            stderr_file = _repo_relative(stderr_path, project_root)
            artifacts.append(stderr_file)
    if choice.cache_file is not None:
        artifacts.append(choice.cache_file)
    # Saving the answer is verified, not assumed: a truncated or replaced
    # response file must not be reported as a successful consult.
    response_verified = False
    if write_failure is None:
        write_failure = _verify_written(response_path, stdout_text)
        response_verified = write_failure is None

    ok = exit_code == 0 and not timed_out and write_failure is None
    if not ok and error is None:
        error = write_failure or f"codex exec exited with code {exit_code}"
    elif write_failure is not None:
        error = f"{error}; and {write_failure}"

    _emit(
        {
            "ok": ok,
            "exit_code": exit_code,
            "model": choice.model,
            "family": choice.family,
            "effort": effective_effort,
            "model_source": choice.model_source,
            "catalog_source": choice.catalog_source,
            "caller": caller,
            "label": args.label,
            "sandbox": sandbox,
            "write_access": write_access,
            "executor_contract_sha": contract_sha,
            "edits": edits,
            "timed_out": timed_out,
            "duration_sec": duration_sec,
            "prompt_file": _repo_relative(prompt_path, project_root),
            "response_file": _repo_relative(response_path, project_root),
            "response_verified": response_verified,
            "stderr_file": stderr_file,
            "response_chars": len(stdout_text),
            "response_head": stdout_text[:400],
            "artifacts": artifacts,
            "warnings": list(choice.warnings),
            "error": error,
        }
    )
    return EXIT_OK if ok else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
