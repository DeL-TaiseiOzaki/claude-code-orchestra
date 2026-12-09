"""Behavioral tests for the cross-CLI subagent wrapper.

Every test puts a fake `claude` / `agy` executable first on PATH, so the
wrapper's real argv, access mapping, and JSON contract are exercised without
any CLI installed. Plug-in callees are discovered under `--project-root`, so
every Antigravity test copies the real plug-in profile into its fixture root;
the fake `agy` answers `agy models` from the shared catalog fixture and print
mode with a JSON envelope. Every prompt reaches the callee composed with the
executor contract, so argv assertions compare against `composed(...)`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / ".claude" / "skills" / "_shared" / "cli_consult.py"
AGY_CATALOG = REPO_ROOT / "tests" / "fixtures" / "catalogs" / "agy_models.txt"
NOW = "2026-12-02T10:00:00+00:00"
EXECUTOR_CONTRACT = (
    REPO_ROOT / ".claude" / "skills" / "_shared" / "executor_contract.md"
).read_text(encoding="utf-8")
# What `--read-only` sends with --settings: the profile's session deny rules.
READ_ONLY_SETTINGS = json.dumps(
    {
        "permissions": {
            "deny": [
                "write_file(*)",
                "command(*)",
                "mcp(*)",
                "read_url(*)",
                "execute_url(*)",
            ]
        }
    },
    separators=(",", ":"),
)


# The wrapper's --timeout default, which it states to the callee.
DEFAULT_TIMEOUT_SEC = 900


def time_limit(timeout: int) -> str:
    """The time-limit section the wrapper adds after the contract. Spelled out
    here rather than taken from the module under test."""
    duration = f"{timeout} seconds"
    if timeout >= 60:
        duration += f" (about {round(timeout / 60)} minutes)"
    return (
        "## Time Limit\n\n"
        f"The wrapper stops this run after {duration} of wall-clock time; "
        "anything not reported by then is lost. Plan the work so you finish "
        "and report within that limit. If the task will not fit, stop early "
        "and report what is done, what remains, and how to continue."
    )


def composed(prompt: str, timeout: int = DEFAULT_TIMEOUT_SEC) -> str:
    """What the wrapper must send: the executor contract, the time limit, the
    delimiter, then the caller's prompt byte for byte. Built from the asset
    file directly, not from the module under test."""
    return (
        f"{EXECUTOR_CONTRACT.rstrip()}\n\n{time_limit(timeout)}\n\n"
        f"=== DELEGATED TASK ===\n\n{prompt}"
    )


# Linux MAX_ARG_STRLEN (131072) minus the NUL terminator.
MAX_ARG_BYTES = 131_071
# The limit applies to the composed prompt, so the contract counts against it.
CONTRACT_OVERHEAD = len(composed("").encode("utf-8"))


def install_profile(root: Path, plugin_dir: str) -> Path:
    """Copy the real plug-in profile `.claude/skills/<plugin_dir>/cli.json`."""
    target = root / ".claude" / "skills" / plugin_dir / "cli.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO_ROOT / ".claude" / "skills" / plugin_dir / "cli.json", target)
    return target


def install_custom_profile(
    root: Path,
    plugin_dir: str,
    *,
    cli: str,
    headless: dict[str, object],
    without: tuple[str, ...] = (),
) -> Path:
    """Install a variant of the antigravity profile under another `cli` id,
    with *headless* merged into its ``headless`` section and the optional
    headless keys named in *without* removed."""
    raw = json.loads(
        (REPO_ROOT / ".claude/skills/antigravity-system/cli.json").read_text(
            encoding="utf-8"
        )
    )
    merged = {**raw["headless"], **headless}
    kept = {key: value for key, value in merged.items() if key not in without}
    profile = {**raw, "cli": cli, "headless": kept}
    target = root / ".claude" / "skills" / plugin_dir / "cli.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(profile), encoding="utf-8")
    return target


def agy_envelope(
    response: str,
    *,
    status: str | None = "SUCCESS",
    conversation_id: str = "conv-1",
    denied_actions: list[object] | None = None,
) -> str:
    envelope: dict[str, object] = {
        "conversation_id": conversation_id,
        "response": response,
        "duration_seconds": 1.5,
        "num_turns": 1,
        "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
    }
    if status is not None:
        envelope["status"] = status
    if denied_actions is not None:
        envelope["denied_actions"] = denied_actions
    return json.dumps(envelope)


def write_fake_agy(
    bin_dir: Path,
    *,
    stdout: str | None = None,
    stderr: str = "",
    exit_code: int = 0,
    argv_log: Path | None = None,
    models_log: Path | None = None,
    catalog_exit: int = 0,
    append_to: Path | None = None,
    env_log: Path | None = None,
) -> Path:
    """Write a fake `agy`: `agy models` prints the catalog fixture (or fails
    with *catalog_exit*); any other call is print mode and prints *stdout*
    (default: a SUCCESS envelope), optionally appending a line to
    *append_to* first to simulate an edit."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    body = agy_envelope("Antigravity answer") if stdout is None else stdout
    catalog = AGY_CATALOG.read_text(encoding="utf-8")
    lines = [
        "#!/usr/bin/env python3",
        "import json",
        "import sys",
        "if sys.argv[1:2] == ['models']:",
        f"    models_log = {json.dumps(str(models_log) if models_log else '')}",
        "    if models_log:",
        "        with open(models_log, 'a', encoding='utf-8') as f:",
        "            f.write('models\\n')",
        f"    if {catalog_exit!r}:",
        "        sys.stderr.write('catalog unavailable\\n')",
        f"        sys.exit({catalog_exit!r})",
        f"    sys.stdout.write({catalog!r})",
        "    sys.exit(0)",
        f"argv_log = {json.dumps(str(argv_log) if argv_log else '')}",
        "if argv_log:",
        "    with open(argv_log, 'w', encoding='utf-8') as f:",
        "        json.dump(sys.argv, f)",
        f"env_log = {json.dumps(str(env_log) if env_log else '')}",
        "if env_log:",
        "    import os",
        "    with open(env_log, 'w', encoding='utf-8') as f:",
        "        json.dump({'ORCHESTRA_ROLE': os.environ.get('ORCHESTRA_ROLE')}, f)",
        f"append_to = {json.dumps(str(append_to) if append_to else '')}",
        "if append_to:",
        "    with open(append_to, 'a', encoding='utf-8') as f:",
        "        f.write('edited by the callee\\n')",
        f"sys.stdout.write({body!r})",
        f"sys.stderr.write({stderr!r})",
        f"sys.exit({exit_code!r})",
        "",
    ]
    script = bin_dir / "agy"
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(0o755)
    return script


def seed_agy_cache(root: Path, fetched_at: datetime, model_ids: list[str]) -> Path:
    """Write a model-cache entry for antigravity as model_resolver stores it."""
    cache = root / ".claude" / "logs" / "model-cache" / "antigravity.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(
        json.dumps(
            {
                "format": 1,
                "cli": "antigravity",
                "source": "live",
                "fetched_at": fetched_at.isoformat(),
                "models": [{"id": model_id, "efforts": []} for model_id in model_ids],
            }
        ),
        encoding="utf-8",
    )
    return cache


def init_git_repo(root: Path) -> None:
    """Make *root* a git repository with one committed file, `tracked.txt`."""
    (root / "tracked.txt").write_text("original\n", encoding="utf-8")
    for command in (
        ["git", "init", "-q", "."],
        ["git", "add", "tracked.txt"],
        [
            "git",
            "-c",
            "user.email=t@example.com",
            "-c",
            "user.name=t",
            "commit",
            "-qm",
            "init",
        ],
    ):
        subprocess.run(command, cwd=root, check=True, capture_output=True, timeout=60)


def write_fake_cli(
    bin_dir: Path,
    name: str,
    *,
    exit_code: int = 0,
    stdout: str = "",
    stderr: str = "",
    sleep: float = 0.0,
    argv_log: Path | None = None,
    env_log: Path | None = None,
    append_to: Path | None = None,
) -> Path:
    """Write a fake CLI executable named *name* into *bin_dir*.

    Uses ``repr()``/``json.dumps`` to embed arguments as literals so content
    with quotes, braces, or newlines round-trips into the generated script.
    *append_to*, when given, gets one line appended to simulate an edit.
    """
    script = bin_dir / name
    lines = [
        "#!/usr/bin/env python3",
        "import json",
        "import sys",
        "import time",
        f"argv_log = {json.dumps(str(argv_log) if argv_log else '')}",
        "if argv_log:",
        "    with open(argv_log, 'w', encoding='utf-8') as f:",
        "        json.dump(sys.argv, f)",
        f"env_log = {json.dumps(str(env_log) if env_log else '')}",
        "if env_log:",
        "    import os",
        "    with open(env_log, 'w', encoding='utf-8') as f:",
        "        json.dump({'ORCHESTRA_ROLE': os.environ.get('ORCHESTRA_ROLE')}, f)",
        f"append_to = {json.dumps(str(append_to) if append_to else '')}",
        "if append_to:",
        "    with open(append_to, 'a', encoding='utf-8') as f:",
        "        f.write('edited by the callee\\n')",
        f"time.sleep({sleep!r})",
        f"sys.stdout.write({stdout!r})",
        f"sys.stderr.write({stderr!r})",
        f"sys.exit({exit_code!r})",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(0o755)
    return script


def run_cli_consult(
    tmp_path: Path,
    args: list[str],
    *,
    path_prefix: Path | None = None,
    empty_path: bool = False,
    exact_path: str | None = None,
    stdin_input: str | None = None,
    env_overrides: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, **(env_overrides or {})}
    if exact_path is not None:
        env["PATH"] = exact_path
    elif empty_path:
        empty_bin = tmp_path / "empty_bin"
        empty_bin.mkdir(exist_ok=True)
        env["PATH"] = str(empty_bin)
    elif path_prefix is not None:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--project-root", str(tmp_path), *args],
        input=stdin_input,
        stdin=subprocess.DEVNULL if stdin_input is None else None,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )


def write_prompt(tmp_path: Path, text: str) -> Path:
    prompt_file = tmp_path / "prompt.txt"
    prompt_file.write_text(text, encoding="utf-8")
    return prompt_file


def claude_envelope(result: str, *, session_id: str = "sess-1", is_error: bool = False):
    return json.dumps(
        {
            "type": "result",
            "result": result,
            "session_id": session_id,
            "is_error": is_error,
        }
    )


# --- Claude Code callee -----------------------------------------------------


def test_claude_success_reports_result_and_session_id(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.json"
    write_fake_cli(
        bin_dir,
        "claude",
        stdout=claude_envelope("The answer body", session_id="abc-123"),
        argv_log=argv_log,
    )
    prompt_file = write_prompt(tmp_path, "Objective: review the design")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file), "--label", "unit-test"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["cli"] == "claude"
    assert payload["session_id"] == "abc-123"
    assert payload["write_access"] is True
    assert payload["error"] is None
    # The envelope's `result` is the response, not the transport wrapper.
    assert payload["response_head"] == "The answer body"
    assert payload["response_chars"] == len("The answer body")

    response_file = payload["response_file"]
    assert not Path(response_file).is_absolute()
    assert (tmp_path / response_file).read_text(encoding="utf-8") == "The answer body"
    assert response_file.startswith(".claude/logs/claude/")

    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[1:4] == ["-p", "--output-format", "json"]
    # Unrestricted by default, and the prompt is the final argv element.
    assert "--permission-mode" in argv and argv[
        argv.index("--permission-mode") + 1
    ] == ("bypassPermissions")
    assert argv[-1] == composed("Objective: review the design")


def test_claude_read_only_switches_permission_mode(tmp_path: Path) -> None:
    """--read-only is the opt-in now; it must reach the callee's own flag."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.json"
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("done"), argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Review the design")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file), "--read-only"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["write_access"] is False
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[argv.index("--permission-mode") + 1] == "plan"


def test_claude_read_only_run_that_edits_fails(tmp_path: Path) -> None:
    """Claude's plan mode is a policy too: a recorded edit fails the call,
    exactly as it does for a plug-in, instead of returning ok: true."""
    init_git_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(
        bin_dir,
        "claude",
        stdout=claude_envelope("done"),
        append_to=tmp_path / "tracked.txt",
    )
    prompt_file = write_prompt(tmp_path, "Review the design")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file), "--read-only"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["edits"]["changed_files"] == ["tracked.txt"]
    assert payload["error"] == (
        "read-only run recorded edits to 1 file(s); "
        "plan mode is a policy, not a sandbox"
    )


def test_claude_read_only_outside_git_is_flagged_unverified(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("done"))
    prompt_file = write_prompt(tmp_path, "Review the design")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file), "--read-only"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["edits"]["tracked"] is False
    assert [
        w for w in payload["warnings"] if w.startswith("read-only run not verified")
    ]


def test_claude_write_run_reports_its_edits_without_failing(tmp_path: Path) -> None:
    init_git_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(
        bin_dir,
        "claude",
        stdout=claude_envelope("done"),
        append_to=tmp_path / "tracked.txt",
    )
    prompt_file = write_prompt(tmp_path, "Edit the file")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["edits"]["changed_files"] == ["tracked.txt"]


def test_claude_is_error_envelope_fails_even_on_exit_zero(tmp_path: Path) -> None:
    """A callee that exits 0 while reporting an error must not read as success."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(
        bin_dir,
        "claude",
        stdout=claude_envelope("hit the turn limit", is_error=True),
        exit_code=0,
    )
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["exit_code"] == 0
    assert "error" in payload["error"]


def test_claude_unparseable_stdout_is_kept_verbatim(tmp_path: Path) -> None:
    """A changed output shape must never be reported as an empty answer."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(bin_dir, "claude", stdout="not json at all\n")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["response_head"] == "not json at all\n"
    assert payload["session_id"] is None


# --- Antigravity callee (plug-in profile) -------------------------------------


def test_antigravity_default_argv_resolves_newest_neon_and_parses_envelope(
    tmp_path: Path,
) -> None:
    """The prompt is the value of `-p` (defect D-A2: it used to be sent last,
    after `--model`, so `-p` swallowed the first flag), and the model is the
    newest `neon` id at `high` from the catalog, never a pinned version."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(
        bin_dir,
        stdout=agy_envelope("Antigravity answer", conversation_id="conv-42"),
        argv_log=argv_log,
    )
    prompt_file = write_prompt(tmp_path, "Objective: research")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file), "--now", NOW],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["cli"] == "antigravity"
    assert payload["model"] == "gemini-4-neon-high"
    assert payload["family"] == "neon"
    assert payload["effort"] == "high"
    assert payload["model_source"] == "resolved"
    assert payload["catalog_source"] == "live"
    assert payload["session_id"] == "conv-42"
    assert payload["status"] == "SUCCESS"
    assert payload["denied_actions"] == []
    assert payload["warnings"] == []
    # The envelope's `response` is the answer, not the transport wrapper.
    assert payload["response_head"] == "Antigravity answer"
    assert payload["response_file"].startswith(".claude/logs/antigravity/")
    assert (tmp_path / payload["response_file"]).read_text(
        encoding="utf-8"
    ) == "Antigravity answer"
    assert payload["write_access"] is True
    assert payload["access_mode"] == "write"
    # The catalog cache this call wrote is reported as an artifact.
    assert payload["artifacts"][-1] == ".claude/logs/model-cache/antigravity.json"
    assert (tmp_path / payload["artifacts"][-1]).is_file()

    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    # Write access is the CLI's own default: no --mode and no permission flag.
    for access_flag in ("--mode", "--settings", "--dangerously-skip-permissions"):
        assert access_flag not in argv, access_flag
    assert argv[1:] == [
        "-p",
        composed("Objective: research"),
        "--output-format",
        "json",
        "--print-timeout",
        "885s",
        "--model",
        "gemini-4-neon-high",
    ]


def test_antigravity_explicit_model_overrides_resolution(tmp_path: Path) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    models_log = tmp_path / "models.log"
    write_fake_agy(bin_dir, argv_log=argv_log, models_log=models_log)
    prompt_file = write_prompt(tmp_path, "Objective: research")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file), "--model", "fast"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["model"] == "fast"
    assert payload["model_source"] == "flag"
    assert payload["catalog_source"] is None
    # An explicit override never consults the catalog.
    assert not models_log.exists()
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[1:3] == ["-p", composed("Objective: research")]
    assert argv[argv.index("--model") + 1] == "fast"
    # Flags only: the prompt (argv[2]) is the executor contract plus the task.
    assert not [arg for arg in argv[3:] if "approval" in arg or "permission" in arg]


def test_antigravity_read_only_maps_to_plan_mode_and_verifies_no_edits(
    tmp_path: Path,
) -> None:
    """--read-only reaches the CLI as `--mode plan` plus the session deny
    rules; provenance confirms it."""
    init_git_repo(tmp_path)
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    prompt_file = write_prompt(tmp_path, "Objective: review")
    # Outside the repository, so the fake's own log is not an edit.
    argv_log = tmp_path.parent / f"{tmp_path.name}-argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "antigravity",
            "--prompt-file",
            str(prompt_file),
            "--read-only",
            "--timeout",
            "100",
        ],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["write_access"] is False
    assert payload["access_mode"] == "read-only"
    assert payload["edits"]["tracked"] is True
    assert payload["edits"]["files_total"] == 0
    assert payload["warnings"] == []
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[1:] == [
        "-p",
        composed("Objective: review", timeout=100),
        "--output-format",
        "json",
        "--print-timeout",
        "85s",
        "--mode",
        "plan",
        "--settings",
        READ_ONLY_SETTINGS,
        "--model",
        "gemini-4-neon-high",
    ]


def test_antigravity_read_only_run_that_edits_fails(tmp_path: Path) -> None:
    """Plan mode is a policy, not a sandbox: a recorded edit is a violation."""
    init_git_repo(tmp_path)
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    write_fake_agy(bin_dir, append_to=tmp_path / "tracked.txt")
    prompt_file = write_prompt(tmp_path, "Objective: review")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file), "--read-only"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["exit_code"] == 0
    assert payload["status"] == "SUCCESS"
    assert payload["edits"]["changed_files"] == ["tracked.txt"]
    assert payload["edits"]["files_total"] == 1
    assert payload["error"] == (
        "read-only run recorded edits to 1 file(s); "
        "plan mode is a policy, not a sandbox"
    )
    # The answer is still saved and verified for diagnosis.
    assert payload["response_verified"] is True


def test_antigravity_write_run_reports_its_edits_without_failing(
    tmp_path: Path,
) -> None:
    init_git_repo(tmp_path)
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    write_fake_agy(bin_dir, append_to=tmp_path / "tracked.txt")
    prompt_file = write_prompt(tmp_path, "Objective: edit")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["edits"]["changed_files"] == ["tracked.txt"]
    # The model cache is written before the snapshot, so it is never an edit.
    assert payload["edits"]["files_total"] == 1


def test_antigravity_read_only_outside_git_is_flagged_unverified(
    tmp_path: Path,
) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    write_fake_agy(bin_dir)
    prompt_file = write_prompt(tmp_path, "Objective: review")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file), "--read-only"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["edits"]["tracked"] is False
    assert [
        w for w in payload["warnings"] if w.startswith("read-only run not verified")
    ]


def test_antigravity_denied_actions_are_surfaced_as_a_warning(tmp_path: Path) -> None:
    """A refused action still exits 0 with SUCCESS and may leave no response.
    The empty answer fails the call (it used to read as `ok: true`), and the
    refusals are still reported."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    denied = [
        {"action": "run_command", "display_name": "Run command"},
        {"action": "write_file", "display_name": ""},
        "not-a-dict",
    ]
    raw = agy_envelope("", denied_actions=denied)
    write_fake_agy(bin_dir, stdout=raw)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["exit_code"] == 0
    assert payload["status"] == "SUCCESS"
    assert payload["error"] == "antigravity returned an empty response"
    assert payload["denied_actions"] == [
        {"action": "run_command", "display_name": "Run command"},
        {"action": "write_file", "display_name": ""},
    ]
    assert (
        "antigravity refused 2 action(s): Run command, write_file"
        in (payload["warnings"])
    )
    # The raw envelope is the evidence, not an empty file.
    assert (tmp_path / payload["response_file"]).read_text(encoding="utf-8") == raw


def test_antigravity_non_success_status_fails(tmp_path: Path) -> None:
    """The raw envelope is saved, so the status and every other field stay
    available for diagnosis."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for status, expected in (("ERROR", "ERROR"), (None, "missing")):
        raw = agy_envelope("partial", status=status)
        write_fake_agy(bin_dir, stdout=raw)
        result = run_cli_consult(
            tmp_path,
            ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
            path_prefix=bin_dir,
        )

        assert result.returncode == 3, result.stdout
        payload = json.loads(result.stdout)
        assert payload["ok"] is False
        assert payload["exit_code"] == 0
        assert payload["error"] == f"antigravity reported status {expected}"
        assert payload["status"] == status
        saved = (tmp_path / payload["response_file"]).read_text(encoding="utf-8")
        assert saved == raw


def test_antigravity_non_json_output_fails_and_is_kept_verbatim(
    tmp_path: Path,
) -> None:
    """Exit 0 with a changed output shape must fail closed without losing it."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for raw in ("plain text, no envelope\n", "[1, 2]", ""):
        write_fake_agy(bin_dir, stdout=raw)
        result = run_cli_consult(
            tmp_path,
            ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
            path_prefix=bin_dir,
        )

        assert result.returncode == 3, raw
        payload = json.loads(result.stdout)
        assert payload["ok"] is False, raw
        assert payload["error"] == "antigravity did not return a JSON envelope", raw
        assert payload["status"] is None, raw
        assert payload["response_verified"] is True, raw
        saved = (tmp_path / payload["response_file"]).read_text(encoding="utf-8")
        assert saved == raw


def test_antigravity_argv_order_with_every_option(tmp_path: Path) -> None:
    """Main's order holds with every option: the prompt is the value of `-p`,
    access flags follow the print timeout, then workspace dirs, the model and
    the passthrough."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)
    media = tmp_path / "media"
    media.mkdir()
    extra = tmp_path / "extra"
    extra.mkdir()
    prompt_file = write_prompt(tmp_path, "Describe the clip")

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "antigravity",
            "--prompt-file",
            str(prompt_file),
            "--read-only",
            "--model",
            "fast",
            "--add-dir",
            str(media),
            "--add-dir",
            str(extra),
            "--cli-arg=--effort",
            "--cli-arg",
            "high",
        ],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["add_dirs"] == [str(media.resolve()), str(extra.resolve())]
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[1:] == [
        "-p",
        composed("Describe the clip"),
        "--output-format",
        "json",
        "--print-timeout",
        "885s",
        "--mode",
        "plan",
        "--settings",
        READ_ONLY_SETTINGS,
        f"--add-dir={media.resolve()}",
        f"--add-dir={extra.resolve()}",
        "--model",
        "fast",
        "--effort",
        "high",
    ]


def test_antigravity_read_only_sends_session_deny_rules(tmp_path: Path) -> None:
    """--read-only is plan mode *and* session deny rules: plan mode is a
    policy, and the deny rules are the hard block for writes, shell, MCP, and
    URL fetches."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file), "--read-only"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    assert json.loads(result.stdout)["write_access"] is False
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[argv.index("--mode") + 1] == "plan"
    settings = json.loads(argv[argv.index("--settings") + 1])
    assert settings == {
        "permissions": {
            "deny": [
                "write_file(*)",
                "command(*)",
                "mcp(*)",
                # Reads reach outside the workspace, so URL fetches stay closed.
                "read_url(*)",
                "execute_url(*)",
            ]
        }
    }
    assert "--dangerously-skip-permissions" not in argv


def test_antigravity_prompt_is_the_value_after_dash_p(tmp_path: Path) -> None:
    """A prompt that looks like a flag is still `-p`'s value: the composed
    prompt always starts with the executor contract's title."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "--not-a-flag\n- item one")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    sent = argv[argv.index("-p") + 1]
    assert sent == composed("--not-a-flag\n- item one")
    assert sent.startswith("# Executor Contract")


def test_antigravity_empty_response_fails(tmp_path: Path) -> None:
    """A refused task still reports SUCCESS; an empty answer is the tell."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for empty in ("", "  \n"):
        raw = agy_envelope(empty)
        write_fake_agy(bin_dir, stdout=raw)
        result = run_cli_consult(
            tmp_path,
            ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
            path_prefix=bin_dir,
        )

        assert result.returncode == 3, repr(empty)
        payload = json.loads(result.stdout)
        assert payload["ok"] is False
        assert payload["status"] == "SUCCESS"
        assert payload["error"] == "antigravity returned an empty response"
        saved = (tmp_path / payload["response_file"]).read_text(encoding="utf-8")
        assert saved == raw


def test_antigravity_denied_actions_become_warnings_not_failure(
    tmp_path: Path,
) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    denied = [{"action": "command", "display_name": "Bash"}]
    write_fake_agy(
        bin_dir,
        stdout=agy_envelope("Deliverable text", denied_actions=denied),
        stderr=(
            "jetski: no output produced \u2014 a tool required the "
            '"command" permission that headless mode cannot prompt for, '
            "so it was auto-denied\n"
        ),
    )
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file), "--read-only"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["denied_actions"] == denied
    warnings = payload["warnings"]
    assert "antigravity refused 1 action(s): Bash" in warnings, warnings
    assert any("soft denial" in warning for warning in warnings), warnings
    assert payload["response_head"] == "Deliverable text"


def test_antigravity_deny_rule_message_becomes_a_warning(tmp_path: Path) -> None:
    """Hard denies appear only in the response prose, never in denied_actions."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    write_fake_agy(
        bin_dir,
        stdout=agy_envelope(
            "Permission denied for write_file(/x/probe.txt). "
            "Matches user-configured deny rule."
        ),
    )
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file), "--read-only"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert any("deny rule" in warning for warning in payload["warnings"])


def test_add_dir_must_exist(tmp_path: Path) -> None:
    install_profile(tmp_path, "antigravity-system")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "antigravity",
            "--prompt-file",
            str(prompt_file),
            "--add-dir",
            str(tmp_path / "missing"),
        ],
    )

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"].startswith("--add-dir is not a directory: ")


@pytest.mark.parametrize("cli", ["claude", "antigravity"])
def test_add_dir_uses_the_attached_form(tmp_path: Path, cli: str) -> None:
    """Claude's --add-dir is variadic: a separate value would let it swallow
    the positional prompt as one more directory. agy gets the same form."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.json"
    if cli == "claude":
        write_fake_cli(
            bin_dir, "claude", stdout=claude_envelope("ok"), argv_log=argv_log
        )
    else:
        write_fake_agy(bin_dir, argv_log=argv_log)
    media = tmp_path / "media"
    media.mkdir()
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", cli, "--prompt-file", str(prompt_file), "--add-dir", str(media)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    assert json.loads(result.stdout)["add_dirs"] == [str(media.resolve())]
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert f"--add-dir={media.resolve()}" in argv
    assert "--add-dir" not in argv
    if cli == "claude":
        assert argv[-1] == composed("Objective: x")


def test_plugin_without_add_dir_flag_refuses_add_dir(tmp_path: Path) -> None:
    install_custom_profile(
        tmp_path, "plain-system", cli="plain", headless={}, without=("add_dir_flag",)
    )
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "plain", "--prompt-file", str(prompt_file)]
        + ["--add-dir", str(tmp_path)],
    )

    assert result.returncode == 1, result.stdout
    assert json.loads(result.stdout)["error"] == (
        "--add-dir is not supported for --cli plain"
    )


def test_antigravity_top_and_family_carbon_select_the_newest_carbon(
    tmp_path: Path,
) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: hard problem")

    for selector in (["--top"], ["--family", "carbon"]):
        result = run_cli_consult(
            tmp_path,
            ["--cli", "antigravity", "--prompt-file", str(prompt_file), *selector],
            path_prefix=bin_dir,
        )

        assert result.returncode == 0, result.stdout
        payload = json.loads(result.stdout)
        assert payload["model"] == "gemini-4-carbon-high", selector
        assert payload["family"] == "carbon", selector
        assert payload["effort"] == "high", selector
        argv = json.loads(argv_log.read_text(encoding="utf-8"))
        assert argv[-2:] == ["--model", "gemini-4-carbon-high"], selector


def test_antigravity_effort_selects_the_id_with_that_effort(tmp_path: Path) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    write_fake_agy(bin_dir)
    prompt_file = write_prompt(tmp_path, "Objective: quick")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)]
        + ["--effort", "medium"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["model"] == "gemini-4-neon-medium"
    assert payload["effort"] == "medium"


def test_antigravity_unknown_family_is_exit_3_without_running(tmp_path: Path) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)]
        + ["--family", "nope"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["model"] is None
    assert "family 'nope' not found" in payload["error"]
    assert not argv_log.exists()
    assert not (tmp_path / ".claude" / "logs" / "antigravity").exists()


def test_antigravity_unavailable_catalog_uses_a_stale_cache(tmp_path: Path) -> None:
    install_profile(tmp_path, "antigravity-system")
    seed_agy_cache(
        tmp_path,
        datetime(2026, 12, 2, 10, tzinfo=timezone.utc) - timedelta(days=3),
        ["gemini-3-neon-high", "gemini-3-neon-low"],
    )
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log, catalog_exit=1)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file), "--now", NOW],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["model"] == "gemini-3-neon-high"
    assert payload["model_source"] == "resolved"
    assert payload["catalog_source"] == "stale-cache"
    assert [w for w in payload["warnings"] if "using cached catalog" in w]
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[-2:] == ["--model", "gemini-3-neon-high"]


def test_antigravity_unavailable_catalog_without_cache_omits_the_model_flag(
    tmp_path: Path,
) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log, catalog_exit=1)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["model"] is None
    assert payload["effort"] is None
    assert payload["model_source"] == "cli-default"
    assert payload["catalog_source"] == "none"
    assert [
        w
        for w in payload["warnings"]
        if "running with the antigravity CLI's default model" in w
    ]
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert "--model" not in argv
    assert argv[1:3] == ["-p", composed("Objective: x")]


def test_antigravity_print_timeout_never_drops_below_one_second(
    tmp_path: Path,
) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)]
        + ["--timeout", "10"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[argv.index("--print-timeout") + 1] == "1s"


def test_antigravity_rejects_resume(tmp_path: Path) -> None:
    """A flag the callee has no equivalent for is an argument error, not a run."""
    install_profile(tmp_path, "antigravity-system")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file), "--resume", "abc"],
    )

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "--resume" in payload["error"]


def test_antigravity_refuses_wrapper_owned_passthrough_flags(tmp_path: Path) -> None:
    install_profile(tmp_path, "antigravity-system")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for smuggled, hint in (
        ("--mode", "--read-only"),
        ("--mode=accept-edits", "--read-only"),
        ("--output-format=text", "output format"),
        ("--model", "--model"),
        ("--dangerously-skip-permissions", "--read-only"),
        ("--sandbox", "--read-only"),
    ):
        result = run_cli_consult(
            tmp_path,
            [
                "--cli",
                "antigravity",
                "--prompt-file",
                str(prompt_file),
                f"--cli-arg={smuggled}",
            ],
        )
        assert result.returncode == 1, smuggled
        payload = json.loads(result.stdout)
        assert "is refused" in payload["error"], smuggled
        assert hint in payload["error"], smuggled


def test_model_flag_conflicts_are_bad_args(tmp_path: Path) -> None:
    install_profile(tmp_path, "antigravity-system")
    prompt_file = write_prompt(tmp_path, "Objective: x")
    base = ["--cli", "antigravity", "--prompt-file", str(prompt_file)]

    for extra, fragment in (
        (["--family", "neon", "--top"], "mutually exclusive"),
        (["--model", "m-1", "--top"], "--model cannot be combined"),
        (["--model", "m-1", "--family", "neon"], "--model cannot be combined"),
        (["--model", "m-1", "--effort", "low"], "the model id embeds the effort"),
        (["--family", "Bad_Family"], "--family must match"),
        (["--effort", "HIGH"], "--effort must match"),
        (["--model", "bad model"], "--model must be a model id"),
    ):
        result = run_cli_consult(tmp_path, [*base, *extra])
        assert result.returncode == 1, extra
        payload = json.loads(result.stdout)
        assert payload["ok"] is False, extra
        assert fragment in payload["error"], extra


def test_claude_refuses_plugin_model_selection_flags(tmp_path: Path) -> None:
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for extra in (["--family", "neon"], ["--top"], ["--effort", "high"]):
        result = run_cli_consult(
            tmp_path, ["--cli", "claude", "--prompt-file", str(prompt_file), *extra]
        )
        assert result.returncode == 1, extra
        assert json.loads(result.stdout)["error"] == (
            "--family/--top/--effort are not supported for --cli claude"
        )


def test_claude_payload_carries_the_model_fields(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("ok"))
    prompt_file = write_prompt(tmp_path, "Objective: x")

    plain = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )
    pinned = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file), "--model", "opus"],
        path_prefix=bin_dir,
    )

    plain_payload = json.loads(plain.stdout)
    assert plain_payload["model_source"] == "cli-default"
    for key in ("model", "family", "effort", "catalog_source", "status"):
        assert plain_payload[key] is None, key
    assert plain_payload["denied_actions"] == []
    assert plain_payload["access_mode"] == "write"
    assert plain_payload["warnings"] == []
    pinned_payload = json.loads(pinned.stdout)
    assert pinned_payload["model"] == "opus"
    assert pinned_payload["model_source"] == "flag"


# --- Plug-in discovery --------------------------------------------------------


def test_missing_plugin_is_rejected_listing_installed_clis(tmp_path: Path) -> None:
    """Deleting `.claude/skills/antigravity-system/` removes the callee."""
    prompt_file = write_prompt(tmp_path, "Objective: x")
    install_custom_profile(tmp_path, "other-system", cli="other", headless={})

    result = run_cli_consult(
        tmp_path, ["--cli", "antigravity", "--prompt-file", str(prompt_file)]
    )

    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"] == "unknown --cli 'antigravity'; installed: claude, other"


def test_plugin_is_looked_up_under_project_root_only(tmp_path: Path) -> None:
    """The real repository ships the plug-in; a root without it must not
    silently fall back to the script's own checkout."""
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path, ["--cli", "antigravity", "--prompt-file", str(prompt_file)]
    )

    assert result.returncode == 1, result.stdout
    assert json.loads(result.stdout)["error"] == (
        "unknown --cli 'antigravity'; installed: claude"
    )


def test_codex_profile_points_at_its_own_wrapper(tmp_path: Path) -> None:
    install_profile(tmp_path, "codex-system")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path, ["--cli", "codex", "--prompt-file", str(prompt_file)]
    )

    assert result.returncode == 1, result.stdout
    assert json.loads(result.stdout)["error"] == (
        "--cli codex has its own wrapper: use .claude/skills/_shared/codex_consult.py"
    )


def test_invalid_plugin_profile_is_exit_2(tmp_path: Path) -> None:
    profile = install_profile(tmp_path, "antigravity-system")
    raw = json.loads(profile.read_text(encoding="utf-8"))
    profile.write_text(json.dumps({**raw, "typo_key": 1}), encoding="utf-8")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path, ["--cli", "antigravity", "--prompt-file", str(prompt_file)]
    )

    assert result.returncode == 2, result.stdout
    assert json.loads(result.stdout)["error"].startswith(
        "antigravity plug-in profile invalid: "
    )


def test_plugin_without_read_only_mapping_refuses_read_only(tmp_path: Path) -> None:
    """Accepting the flag and running unrestricted anyway would be the lie."""
    install_custom_profile(
        tmp_path,
        "plain-system",
        cli="plain",
        headless={"read_only_args": None},
        without=("settings_flag", "read_only_deny_rules"),
    )
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path, ["--cli", "plain", "--prompt-file", str(prompt_file), "--read-only"]
    )

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "--read-only is not supported for --cli plain" in payload["error"]


def test_text_plugin_without_model_flag_runs_verbatim(tmp_path: Path) -> None:
    """A plug-in with a text parser and no model flag: stdout is the answer,
    no model is resolved into argv, and model flags are refused."""
    install_custom_profile(
        tmp_path,
        "plain-system",
        cli="plain",
        headless={
            "output_args": [],
            "output_parser": "text",
            "timeout_flag": None,
            "model_flag": None,
        },
    )
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, stdout="plain answer\n", argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    refused = run_cli_consult(
        tmp_path,
        ["--cli", "plain", "--prompt-file", str(prompt_file), "--model", "m-1"],
        path_prefix=bin_dir,
    )
    result = run_cli_consult(
        tmp_path,
        ["--cli", "plain", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert refused.returncode == 1
    assert "not supported for --cli plain" in json.loads(refused.stdout)["error"]
    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["response_head"] == "plain answer\n"
    assert payload["status"] is None
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[1:] == ["-p", composed("Objective: x")]


# --- Failure paths ----------------------------------------------------------


def test_nonzero_exit_captures_stderr_file(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    install_profile(tmp_path, "antigravity-system")
    write_fake_agy(bin_dir, stdout="partial", stderr="boom\n", exit_code=4)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["exit_code"] == 4
    assert "exited with code 4" in payload["error"]
    assert (tmp_path / payload["stderr_file"]).read_text(encoding="utf-8") == "boom\n"


@pytest.mark.parametrize(
    ("cli", "binary"), [("claude", "claude"), ("antigravity", "agy")]
)
def test_timeout_is_reported_not_hung(tmp_path: Path, cli: str, binary: str) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(bin_dir, binary, stdout="late", sleep=5.0)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", cli, "--prompt-file", str(prompt_file), "--timeout", "1"]
        # An explicit model keeps the slow fake out of the catalog query.
        + ["--model", "fast"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3
    payload = json.loads(result.stdout)
    assert payload["timed_out"] is True
    assert f"{cli} timed out after 1s" in payload["error"]
    # A list on every path, so callers can iterate it without a None check.
    assert payload["denied_actions"] == []


def test_missing_cli_is_exit_2_with_install_hint(tmp_path: Path) -> None:
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file)],
        empty_path=True,
    )

    assert result.returncode == 2
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "not found on PATH" in payload["error"]
    assert "npm install" in payload["error"]


def test_codex_is_not_accepted_here(tmp_path: Path) -> None:
    """Codex keeps its own wrapper, so there is one implementation per callee."""
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path, ["--cli", "codex", "--prompt-file", str(prompt_file)]
    )

    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "codex" in payload["error"]


def test_prompt_stdin_is_accepted(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.json"
    install_profile(tmp_path, "antigravity-system")
    write_fake_agy(bin_dir, argv_log=argv_log)

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-stdin"],
        path_prefix=bin_dir,
        stdin_input="Objective: piped prompt",
    )

    assert result.returncode == 0, result.stdout
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    # The prompt is the value of the prompt flag, not the last element.
    assert argv[1:3] == ["-p", composed("Objective: piped prompt")]
    assert argv.count(composed("Objective: piped prompt")) == 1


def test_both_prompt_sources_is_an_argument_error(tmp_path: Path) -> None:
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "claude",
            "--prompt-file",
            str(prompt_file),
            "--prompt-stdin",
        ],
    )

    assert result.returncode == 1
    assert json.loads(result.stdout)["ok"] is False


def test_bad_label_is_rejected_before_running(tmp_path: Path) -> None:
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "claude",
            "--prompt-file",
            str(prompt_file),
            "--label",
            "../escape",
        ],
    )

    assert result.returncode == 1
    assert "--label" in json.loads(result.stdout)["error"]


@pytest.mark.parametrize("cli", ["claude", "antigravity"])
def test_permission_flags_cannot_be_smuggled_through_cli_arg(
    tmp_path: Path, cli: str
) -> None:
    """The wrapper's own flag must stay the single statement of access;
    `--settings` can rewrite claude's permissions as well as agy's rules."""
    install_profile(tmp_path, "antigravity-system")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for smuggled in (
        "--permission-mode",
        "--yolo",
        "--approval-mode=yolo",
        "--dangerously-skip-permissions",
        "--sandbox",
        "--mode=plan",
        "--mode",
        "--settings",
        "--settings={}",
        "--allowedTools=Bash",
    ):
        result = run_cli_consult(
            tmp_path,
            ["--cli", cli, "--prompt-file", str(prompt_file), f"--cli-arg={smuggled}"],
        )
        assert result.returncode == 1, smuggled
        payload = json.loads(result.stdout)
        assert "--read-only" in payload["error"], smuggled


def test_cli_arg_passthrough_reaches_the_callee(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.json"
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("ok"), argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "claude",
            "--prompt-file",
            str(prompt_file),
            "--cli-arg=--max-turns",
            "--cli-arg",
            "8",
        ],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stderr
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[argv.index("--max-turns") + 1] == "8"


@pytest.mark.parametrize("cli", ["claude", "antigravity"])
def test_wrapper_owned_flags_are_refused(tmp_path: Path, cli: str) -> None:
    """Prompt placement, output format, workspace, session, and the callee's
    own timeout belong to the wrapper; a passthrough copy would contradict or
    break the call."""
    install_profile(tmp_path, "antigravity-system")
    prompt_file = write_prompt(tmp_path, "Objective: x")
    owned = [
        "--output-format=text",
        "--input-format",
        "-p",
        "--print",
        "--prompt=hi",
        "--add-dir=/tmp",
        "--conversation",
        "--continue",
        "-c",
        "--resume",
        "-r",
        "--prompt-interactive",
        "-i",
    ]
    if cli == "antigravity":
        # Emitted by the plug-in's own spec (`timeout_flag`), not hard-coded.
        owned += ["--print-timeout", "--print-timeout=60s"]

    for flag in owned:
        result = run_cli_consult(
            tmp_path,
            ["--cli", cli, "--prompt-file", str(prompt_file), f"--cli-arg={flag}"],
        )
        assert result.returncode == 1, flag
        payload = json.loads(result.stdout)
        assert "wrapper sets this flag" in payload["error"], flag


@pytest.mark.parametrize("cli", ["claude", "antigravity"])
def test_bare_option_terminator_is_refused(tmp_path: Path, cli: str) -> None:
    """A passthrough `--` would turn the flags the wrapper appends into stray
    positionals; refuse it before spawning."""
    install_profile(tmp_path, "antigravity-system")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for terminator in ("--", "-"):
        result = run_cli_consult(
            tmp_path,
            [
                "--cli",
                cli,
                "--prompt-file",
                str(prompt_file),
                f"--cli-arg={terminator}",
            ],
        )
        assert result.returncode == 1, terminator
        payload = json.loads(result.stdout)
        assert "end option parsing" in payload["error"], terminator


# Flags a denylist missed on Claude Code 2.1.339 (each loads code, agents or
# tools, detaches or moves the run, writes a caller-chosen file, or hides a
# refused short flag), plus flags that are simply not on the allowlist.
CLAUDE_REFUSED_PASSTHROUGH = (
    "--mcp-config=servers.json",
    "--strict-mcp-config",
    "--plugin-dir=/tmp/plugins",
    "--plugin-url=https://example.invalid/p",
    "--agents={}",
    "--agent=reviewer",
    "--debug-file=/tmp/debug.log",
    "--bg",
    "--setting-sources=user",
    "--permission-prompts",
    "--permission-prompt-tool=x",
    "--tools=Bash",
    "--bare",
    "--restricted",
    "--cloud",
    "--safe-mode",
    "-pc",
    "-pr",
    "--worktree",
    "--teleport",
    "--from-pr=1",
    "--session-id=abc",
    "--fork-session",
    "--system-prompt=x",
    "--json-schema={}",
    # Turns the `--output-format json` envelope into a message array.
    "--verbose",
)


@pytest.mark.parametrize("flag", CLAUDE_REFUSED_PASSTHROUGH)
def test_claude_passthrough_outside_the_allowlist_is_refused(
    tmp_path: Path, flag: str
) -> None:
    """Claude Code gains flags every release, so a denylist fails open; only
    the allowlist reaches it, under --read-only or not, and nothing spawns."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.json"
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("ok"), argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for extra in ([], ["--read-only"]):
        result = run_cli_consult(
            tmp_path,
            [
                "--cli",
                "claude",
                "--prompt-file",
                str(prompt_file),
                *extra,
                f"--cli-arg={flag}",
            ],
            path_prefix=bin_dir,
        )
        assert result.returncode == 1, (flag, result.stdout)
        assert "is refused" in json.loads(result.stdout)["error"], flag
    assert not argv_log.exists()


def test_claude_allowlisted_passthrough_reaches_the_callee(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.json"
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("ok"), argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")
    forwarded = [
        "--max-turns",
        "8",
        "--max-budget-usd=2",
        "--fallback-model",
        "slow",
        "--effort",
        "high",
        "--append-system-prompt",
        "be brief",
    ]

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "claude",
            "--prompt-file",
            str(prompt_file),
            "--read-only",
            *(f"--cli-arg={arg}" for arg in forwarded),
        ],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[-len(forwarded) - 1 : -1] == forwarded


@pytest.mark.parametrize(
    "flag",
    [
        "--safe-mode",
        "--plan-mode",
        "--mcp-config=x",
        "--setting-sources=x",
        "--permission-prompts",
        "--plugin-dir=x",
        "--agents={}",
        "--bg",
        "--cloud",
        "--debug-file=/tmp/x",
        "-pc",
        "-xyz=1",
    ],
)
def test_plugin_denylist_refuses_mode_loading_and_cluster_flags(
    tmp_path: Path, flag: str
) -> None:
    install_profile(tmp_path, "antigravity-system")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "antigravity",
            "--prompt-file",
            str(prompt_file),
            f"--cli-arg={flag}",
        ],
    )

    assert result.returncode == 1, result.stdout
    assert "is refused" in json.loads(result.stdout)["error"], flag


def test_exact_denylist_does_not_overmatch(tmp_path: Path) -> None:
    """`mode` is a substring of `--model`; exact entries must not catch
    `--fallback-model`, while `--model` itself keeps its own refusal."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")
    base = ["--cli", "antigravity", "--prompt-file", str(prompt_file)]

    result = run_cli_consult(
        tmp_path,
        [
            *base,
            "--cli-arg=--fallback-model",
            "--cli-arg",
            "slow",
            "--cli-arg=--effort",
            "--cli-arg",
            "high",
        ],
        path_prefix=bin_dir,
    )
    refused = run_cli_consult(
        tmp_path, [*base, "--cli-arg=--model=fast"], path_prefix=bin_dir
    )

    assert result.returncode == 0, result.stdout
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert argv[-4:] == ["--fallback-model", "slow", "--effort", "high"]
    assert refused.returncode == 1, refused.stdout
    assert json.loads(refused.stdout)["error"] == (
        "--cli-arg '--model=fast' is refused: use the wrapper's --model, "
        "--family or --top so the model choice is reported"
    )


@pytest.mark.parametrize("cli", ["claude", "antigravity"])
def test_remote_session_flags_are_refused(tmp_path: Path, cli: str) -> None:
    """--remote-agent / --remote-control move where the session runs, so the
    wrapper's own call can no longer be the visible statement of it."""
    install_profile(tmp_path, "antigravity-system")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for remote in (
        "--remote-agent",
        "--remote-agent=cloud",
        "--remote-control",
        "--remote-control=on",
    ):
        result = run_cli_consult(
            tmp_path,
            ["--cli", cli, "--prompt-file", str(prompt_file), f"--cli-arg={remote}"],
        )
        assert result.returncode == 1, remote
        payload = json.loads(result.stdout)
        assert "wrapper sets this flag" in payload["error"], remote


@pytest.mark.parametrize(
    "log_flag", ["--log-file", "--log-file=/tmp/agy.log", "--LOG-FILE=x"]
)
def test_log_file_flag_is_refused(tmp_path: Path, log_flag: str) -> None:
    """agy's --log-file makes the process itself write to any path; no deny
    rule covers that, so a --read-only run could still write outside the repo."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "antigravity",
            "--prompt-file",
            str(prompt_file),
            "--read-only",
            f"--cli-arg={log_flag}",
        ],
        path_prefix=bin_dir,
    )

    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert "write its own log" in payload["error"], log_flag
    assert not argv_log.exists()
    assert not (tmp_path / ".claude" / "logs").exists()


# --- prompt persistence, injectable clock, collisions, guarded writes --------


def test_prompt_is_persisted_next_to_the_response_even_from_stdin(
    tmp_path: Path,
) -> None:
    """A consult must stay diagnosable: on the --prompt-stdin path the prompt
    that was actually sent used to exist nowhere at all."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    install_profile(tmp_path, "antigravity-system")
    write_fake_agy(bin_dir, stdout=agy_envelope("an answer"))

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-stdin", "--label", "stdin-case"],
        path_prefix=bin_dir,
        stdin_input="Objective: only ever on stdin",
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    prompt_file = payload["prompt_file"]
    assert not Path(prompt_file).is_absolute()
    # What is persisted is what was sent: the composed executor prompt.
    assert (tmp_path / prompt_file).read_text(encoding="utf-8") == composed(
        "Objective: only ever on stdin"
    )
    assert prompt_file[: -len(".prompt.md")] == payload["response_file"][: -len(".md")]


def test_now_pins_the_log_filenames(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    install_profile(tmp_path, "antigravity-system")
    write_fake_agy(bin_dir)
    prompt_file = write_prompt(tmp_path, "Objective: pinned clock")

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "antigravity",
            "--prompt-file",
            str(prompt_file),
            "--label",
            "pinned",
            "--now",
            "2026-07-25T10:00:00+00:00",
        ],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert (
        payload["response_file"]
        == ".claude/logs/antigravity/20260725T100000Z-pinned.md"
    )
    assert payload["prompt_file"] == (
        ".claude/logs/antigravity/20260725T100000Z-pinned.prompt.md"
    )


def test_unparseable_now_is_bad_args(tmp_path: Path) -> None:
    prompt_file = write_prompt(tmp_path, "Objective: bad clock")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file), "--now", "yesterday"],
    )

    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "ISO 8601" in payload["error"]


def test_same_second_and_label_cannot_overwrite_an_earlier_response(
    tmp_path: Path,
) -> None:
    """Second-granularity names plus the default --label consult meant two
    parallel consults silently destroyed one another's answer."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prompt_file = write_prompt(tmp_path, "Objective: collide")
    same_second = ["--now", "2026-07-25T10:00:00+00:00"]
    base = ["--cli", "antigravity", "--prompt-file", str(prompt_file), *same_second]

    install_profile(tmp_path, "antigravity-system")
    write_fake_agy(bin_dir, stdout=agy_envelope("first answer"))
    first = run_cli_consult(tmp_path, base, path_prefix=bin_dir)
    write_fake_agy(bin_dir, stdout=agy_envelope("second answer"))
    second = run_cli_consult(tmp_path, base, path_prefix=bin_dir)

    assert first.returncode == 0, first.stdout
    assert second.returncode == 0, second.stdout
    first_file = json.loads(first.stdout)["response_file"]
    second_file = json.loads(second.stdout)["response_file"]
    assert first_file != second_file
    assert (tmp_path / first_file).read_text(encoding="utf-8") == "first answer"
    assert (tmp_path / second_file).read_text(encoding="utf-8") == "second answer"


def test_unwritable_log_directory_is_json_and_exit_3(tmp_path: Path) -> None:
    """`.claude/logs` as a regular file used to produce a bare
    NotADirectoryError traceback and exit 1, which the shared exit vocabulary
    reads as 'bad arguments'."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("hi"))
    prompt_file = write_prompt(tmp_path, "Objective: unwritable logs")
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "logs").write_text("not a directory", encoding="utf-8")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "cannot create log directory" in payload["error"]
    assert payload["artifacts"] == []
    assert result.stderr == ""


def test_unwritable_prompt_file_is_json_and_exit_3(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("hi"))
    prompt_file = write_prompt(tmp_path, "Objective: unwritable prompt copy")
    blocked = tmp_path / ".claude" / "logs" / "claude"
    blocked.mkdir(parents=True)
    (blocked / "20260725T100000Z-blocked.prompt.md").mkdir()

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "claude",
            "--prompt-file",
            str(prompt_file),
            "--label",
            "blocked",
            "--now",
            "2026-07-25T10:00:00+00:00",
        ],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "cannot write" in payload["error"]
    assert result.stderr == ""


def test_success_reports_artifacts_and_a_verified_response(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("body"), stderr="warn\n")
    prompt_file = write_prompt(tmp_path, "Objective: artifacts")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["response_verified"] is True
    assert payload["artifacts"] == [
        payload["prompt_file"],
        payload["response_file"],
        payload["stderr_file"],
    ]
    for relative in payload["artifacts"]:
        assert not Path(relative).is_absolute()
        assert (tmp_path / relative).is_file()


# --- argv-size guard, exec failures, Python 3.10 clock parsing ---------------


@pytest.mark.parametrize(
    ("cli", "prompt"),
    [
        ("antigravity", "x" * (MAX_ARG_BYTES - CONTRACT_OVERHEAD + 1)),
        ("claude", "x" * (MAX_ARG_BYTES - CONTRACT_OVERHEAD + 1)),
        # The limit is in bytes: ~43.7k Japanese characters already exceed it.
        ("antigravity", "\u3042" * (MAX_ARG_BYTES // 3)),
    ],
    ids=["antigravity-ascii", "claude-ascii", "antigravity-multibyte"],
)
def test_over_long_prompt_is_refused_before_spawning(
    tmp_path: Path, cli: str, prompt: str
) -> None:
    """E2BIG used to escape subprocess.run as a traceback with no JSON."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("ok"), argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, prompt)

    result = run_cli_consult(
        tmp_path,
        ["--cli", cli, "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"].startswith("prompt exceeds the single-argv limit")
    assert "absolute path" in payload["error"]
    assert result.stderr == ""
    assert not argv_log.exists()
    # Refused before the catalog query and before any log was written.
    assert not (tmp_path / ".claude" / "logs").exists()


def test_prompt_at_the_argv_limit_still_runs(tmp_path: Path) -> None:
    """The guard is exact: the largest element Linux accepts is not refused."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    argv_log = tmp_path / "argv.json"
    write_fake_agy(bin_dir, argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "x" * (MAX_ARG_BYTES - CONTRACT_OVERHEAD))

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert len(argv[argv.index("-p") + 1].encode("utf-8")) == MAX_ARG_BYTES


def test_callee_that_cannot_be_executed_is_json_and_exit_3(tmp_path: Path) -> None:
    """An exec failure (here ENOEXEC) is an external failure, not a traceback,
    and never falls through to a later `agy` on PATH."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    garbage = bin_dir / "agy"
    garbage.write_bytes(b"\x00\x01not an executable format\n")
    garbage.chmod(0o755)
    # A later, working `agy` that exec's own PATH walk would have started.
    fallback_dir = tmp_path / "fallback_bin"
    fallback_dir.mkdir()
    fallback_log = tmp_path / "fallback-ran.json"
    fallback = fallback_dir / "agy"
    fallback.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        f"open({str(fallback_log)!r}, 'w').write('ran')\n"
        f"sys.stdout.write({agy_envelope('ok')!r})\n",
        encoding="utf-8",
    )
    fallback.chmod(0o755)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        # An explicit model keeps the catalog query out of this test.
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)]
        + ["--model", "fast"],
        exact_path=f"{bin_dir}{os.pathsep}{fallback_dir}",
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["exit_code"] is None
    assert "cannot start antigravity" in payload["error"]
    assert payload["denied_actions"] == []
    assert result.stderr == ""
    assert not fallback_log.exists()
    assert (tmp_path / payload["prompt_file"]).is_file()


def test_now_accepts_a_zulu_suffix_on_python_310(tmp_path: Path) -> None:
    """3.10's fromisoformat rejects "Z"; the wrapper must not depend on 3.11."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("ok"))
    prompt_file = write_prompt(tmp_path, "Objective: zulu")

    result = run_cli_consult(
        tmp_path,
        [
            "--cli",
            "claude",
            "--prompt-file",
            str(prompt_file),
            "--label",
            "zulu",
            "--now",
            "2026-07-25T10:00:00Z",
        ],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["response_file"] == ".claude/logs/claude/20260725T100000Z-zulu.md"


# --- agy_envelope.py: the parsing half, also runnable offline ----------------

AGY_ENVELOPE_SCRIPT = SCRIPT.with_name("agy_envelope.py")


def run_agy_envelope(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(AGY_ENVELOPE_SCRIPT),
            "--project-root",
            str(tmp_path),
            *args,
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_agy_envelope_cli_accepts_a_success_envelope(tmp_path: Path) -> None:
    (tmp_path / "out.json").write_text(
        agy_envelope("Deliverable", conversation_id="conv-7"), encoding="utf-8"
    )

    result = run_agy_envelope(tmp_path, "--stdout-file", "out.json")

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["status"] == "SUCCESS"
    assert payload["session_id"] == "conv-7"
    assert payload["denied_actions"] == []
    assert payload["warnings"] == []


def test_agy_envelope_cli_reports_warnings_from_stderr_and_denials(
    tmp_path: Path,
) -> None:
    denied = [{"action": "command", "display_name": "Bash"}]
    (tmp_path / "out.json").write_text(
        agy_envelope("Deliverable", denied_actions=denied), encoding="utf-8"
    )
    (tmp_path / "err.txt").write_text("tool was auto-denied\n", encoding="utf-8")

    result = run_agy_envelope(
        tmp_path, "--stdout-file", "out.json", "--stderr-file", "err.txt"
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["denied_actions"] == denied
    warnings = payload["warnings"]
    assert "antigravity refused 1 action(s): Bash" in warnings, warnings
    assert any("soft denial" in warning for warning in warnings), warnings


def test_agy_envelope_cli_fails_closed_on_an_unusable_envelope(tmp_path: Path) -> None:
    for name, text, expected in (
        ("garbage.json", "not json", "did not return a JSON envelope"),
        ("empty.json", agy_envelope("  "), "returned an empty response"),
        ("bad.json", agy_envelope("x", status="ERROR"), "reported status ERROR"),
    ):
        (tmp_path / name).write_text(text, encoding="utf-8")

        result = run_agy_envelope(tmp_path, "--stdout-file", name)

        assert result.returncode == 3, name
        payload = json.loads(result.stdout)
        assert payload["ok"] is False, name
        assert expected in payload["error"], name


def test_agy_envelope_cli_missing_input_is_bad_args(tmp_path: Path) -> None:
    result = run_agy_envelope(tmp_path, "--stdout-file", "absent.json")

    assert result.returncode == 1
    assert json.loads(result.stdout)["ok"] is False


# --- cli_args.py: the passthrough rules, also runnable offline ---------------

CLI_ARGS_SCRIPT = SCRIPT.with_name("cli_args.py")


def run_cli_args(tmp_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI_ARGS_SCRIPT), "--project-root", str(tmp_path), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_cli_args_cli_accepts_forwardable_arguments(tmp_path: Path) -> None:
    result = run_cli_args(tmp_path, "--cli-arg=--max-turns", "--cli-arg", "8")

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["cli_args"] == ["--max-turns", "8"]
    assert payload["error"] is None


def test_cli_args_cli_applies_the_claude_allowlist(tmp_path: Path) -> None:
    allowed = run_cli_args(
        tmp_path, "--cli", "claude", "--cli-arg=--max-turns", "--cli-arg", "8"
    )
    refused = run_cli_args(tmp_path, "--cli", "claude", "--cli-arg=--worktree")
    plugin = run_cli_args(tmp_path, "--cli-arg=--worktree")

    assert allowed.returncode == 0, allowed.stdout
    assert refused.returncode == 1, refused.stdout
    assert "accepts only" in json.loads(refused.stdout)["error"]
    # Without --cli claude the plug-in denylist applies, which does not know it.
    assert plugin.returncode == 0, plugin.stdout


def test_claude_passthrough_allowlist_is_documented_where_callers_read(
    tmp_path: Path,
) -> None:
    """The allowlist is read from the refusal itself, so a flag added to
    cli_args.py without its documentation fails here."""
    refused = run_cli_args(tmp_path, "--cli", "claude", "--cli-arg=--worktree")
    listed = json.loads(refused.stdout)["error"].split("accepts only ", 1)[1]
    flags = listed.removesuffix(" as passthrough").split(", ")
    help_text = " ".join(
        subprocess.run(
            [sys.executable, str(SCRIPT), "--help"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
    )
    documents = {
        "cli_consult.py --help": help_text,
        "cli-contract.md": (REPO_ROOT / ".claude/rules/cli-contract.md").read_text(
            encoding="utf-8"
        ),
        "_shared/README.md": (REPO_ROOT / ".claude/skills/_shared/README.md").read_text(
            encoding="utf-8"
        ),
    }

    assert len(flags) >= 1 and all(flag.startswith("--") for flag in flags), flags
    missing = [
        f"{name}: {flag}"
        for name, text in documents.items()
        for flag in flags
        if flag not in text
    ]
    assert missing == []


def test_cli_args_cli_lets_a_negative_number_value_through(tmp_path: Path) -> None:
    """Only combined *letters* are a cluster; a value such as -10 is data."""
    result = run_cli_args(tmp_path, "--cli-arg=--offset", "--cli-arg=-10")

    assert result.returncode == 0, result.stdout


def test_cli_args_cli_refuses_access_and_owned_flags(tmp_path: Path) -> None:
    for args, fragment in (
        (["--cli-arg=--settings={}"], "--read-only"),
        (["--owned-flag=--print-timeout", "--cli-arg=--print-timeout=9s"], "wrapper"),
    ):
        result = run_cli_args(tmp_path, *args)

        assert result.returncode == 1, args
        payload = json.loads(result.stdout)
        assert payload["ok"] is False, args
        assert fragment in payload["error"], args


# --- executor contract -------------------------------------------------------


@pytest.mark.parametrize("cli", ["claude", "antigravity"])
def test_every_prompt_carries_the_executor_contract_and_the_executor_role(
    tmp_path: Path, cli: str
) -> None:
    """A delegated `claude -p` auto-loads AGENTS.md and `.claude/rules/`, the
    main-agent contract included; the injected contract and the environment
    are what make it an executor instead of a second main agent."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.json"
    env_log = tmp_path / "env.json"
    if cli == "claude":
        write_fake_cli(
            bin_dir,
            "claude",
            stdout=claude_envelope("ok"),
            argv_log=argv_log,
            env_log=env_log,
        )
    else:
        write_fake_agy(bin_dir, argv_log=argv_log, env_log=env_log)
    prompt_file = write_prompt(tmp_path, "Objective: role check")

    result = run_cli_consult(
        tmp_path,
        ["--cli", cli, "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
        env_overrides={"ORCHESTRA_ROLE": "main"},
    )

    assert result.returncode == 0, result.stdout
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    sent = argv[-1] if cli == "claude" else argv[argv.index("-p") + 1]
    assert sent.startswith(EXECUTOR_CONTRACT.rstrip())
    assert sent.count("=== DELEGATED TASK ===") == 1
    assert sent.count("## Handoff Rules") == 1
    assert sent.endswith("\n\nObjective: role check")
    assert json.loads(env_log.read_text(encoding="utf-8")) == {
        "ORCHESTRA_ROLE": "executor"
    }
    payload = json.loads(result.stdout)
    assert (
        payload["executor_contract_sha"]
        == hashlib.sha256(EXECUTOR_CONTRACT.encode("utf-8")).hexdigest()
    )


def test_an_already_composed_prompt_is_not_wrapped_twice(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.json"
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("ok"), argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, composed("Objective: once"))

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    assert json.loads(argv_log.read_text(encoding="utf-8"))[-1] == composed(
        "Objective: once"
    )


def test_missing_executor_contract_fails_before_spawning(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shutil.copytree(SCRIPT.parent, shared, ignore=shutil.ignore_patterns("__pycache__"))
    (shared / "executor_contract.md").write_text("  \n", encoding="utf-8")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    argv_log = tmp_path / "argv.json"
    write_fake_cli(bin_dir, "claude", stdout=claude_envelope("ok"), argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = subprocess.run(
        [
            sys.executable,
            str(shared / "cli_consult.py"),
            "--project-root",
            str(tmp_path),
            "--cli",
            "claude",
            "--prompt-file",
            str(prompt_file),
        ],
        stdin=subprocess.DEVNULL,
        env={**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"},
        capture_output=True,
        text=True,
        timeout=20,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "executor contract" in payload["error"]
    assert not argv_log.exists()
