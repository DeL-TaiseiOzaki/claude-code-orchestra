"""Behavioral tests for the cross-CLI subagent wrapper.

Every test puts a fake `claude` / `agy` executable first on PATH, so the
wrapper's real argv, access mapping, and JSON contract are exercised without
any CLI installed. Plug-in callees are discovered under `--project-root`, so
every Antigravity test copies the real plug-in profile into its fixture root;
the fake `agy` answers `agy models` from the shared catalog fixture and print
mode with a JSON envelope.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / ".claude" / "skills" / "_shared" / "cli_consult.py"
AGY_CATALOG = REPO_ROOT / "tests" / "fixtures" / "catalogs" / "agy_models.txt"
NOW = "2026-12-02T10:00:00+00:00"


def install_profile(root: Path, plugin_dir: str) -> Path:
    """Copy the real plug-in profile `.claude/skills/<plugin_dir>/cli.json`."""
    target = root / ".claude" / "skills" / plugin_dir / "cli.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO_ROOT / ".claude" / "skills" / plugin_dir / "cli.json", target)
    return target


def install_custom_profile(
    root: Path, plugin_dir: str, *, cli: str, headless: dict[str, object]
) -> Path:
    """Install a variant of the antigravity profile under another `cli` id,
    with *headless* merged into its ``headless`` section."""
    raw = json.loads(
        (REPO_ROOT / ".claude/skills/antigravity-system/cli.json").read_text(
            encoding="utf-8"
        )
    )
    profile = {**raw, "cli": cli, "headless": {**raw["headless"], **headless}}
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
) -> Path:
    """Write a fake CLI executable named *name* into *bin_dir*.

    Uses ``repr()``/``json.dumps`` to embed arguments as literals so content
    with quotes, braces, or newlines round-trips into the generated script.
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
    stdin_input: str | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if empty_path:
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
    assert argv[-1] == "Objective: review the design"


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
    assert argv[1:] == [
        "-p",
        "Objective: research",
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
    assert argv[1:3] == ["-p", "Objective: research"]
    assert argv[argv.index("--model") + 1] == "fast"
    assert not [arg for arg in argv if "approval" in arg or "permission" in arg]


def test_antigravity_read_only_maps_to_plan_mode_and_verifies_no_edits(
    tmp_path: Path,
) -> None:
    """--read-only reaches the CLI as `--mode plan`; provenance confirms it."""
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
        "Objective: review",
        "--output-format",
        "json",
        "--print-timeout",
        "85s",
        "--mode",
        "plan",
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
    """A refused action still exits 0 with SUCCESS and may leave no response."""
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    denied = [
        {"action": "run_command", "display_name": "Run command"},
        {"action": "write_file", "display_name": ""},
        "not-a-dict",
    ]
    write_fake_agy(bin_dir, stdout=agy_envelope("", denied_actions=denied))
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["denied_actions"] == [
        {"action": "run_command", "display_name": "Run command"},
        {"action": "write_file", "display_name": ""},
    ]
    assert (
        "antigravity refused 2 action(s): Run command, write_file"
        in (payload["warnings"])
    )
    assert payload["response_chars"] == 0


def test_antigravity_non_success_status_fails(tmp_path: Path) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for status, expected in (("ERROR", "ERROR"), (None, "missing")):
        write_fake_agy(bin_dir, stdout=agy_envelope("partial", status=status))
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
        assert payload["response_head"] == "partial"


def test_antigravity_non_json_output_fails_and_is_kept_verbatim(
    tmp_path: Path,
) -> None:
    install_profile(tmp_path, "antigravity-system")
    bin_dir = tmp_path / "bin"
    write_fake_agy(bin_dir, stdout="plain text, no envelope\n")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "antigravity", "--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"] == "antigravity did not return a JSON envelope"
    assert payload["status"] is None
    assert (tmp_path / payload["response_file"]).read_text(
        encoding="utf-8"
    ) == "plain text, no envelope\n"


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
        datetime(2026, 12, 2, 10, tzinfo=UTC) - timedelta(days=3),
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
    assert argv[1:3] == ["-p", "Objective: x"]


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
        tmp_path, "plain-system", cli="plain", headless={"read_only_args": None}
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
    assert argv[1:] == ["-p", "Objective: x"]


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


def test_timeout_is_reported_not_hung(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_cli(bin_dir, "claude", stdout="late", sleep=5.0)
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_cli_consult(
        tmp_path,
        ["--cli", "claude", "--prompt-file", str(prompt_file), "--timeout", "1"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3
    payload = json.loads(result.stdout)
    assert payload["timed_out"] is True
    assert "timed out after 1s" in payload["error"]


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
    assert argv[1:3] == ["-p", "Objective: piped prompt"]
    assert argv.count("Objective: piped prompt") == 1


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


def test_permission_flags_cannot_be_smuggled_through_cli_arg(tmp_path: Path) -> None:
    """The wrapper's own flag must stay the single statement of access."""
    prompt_file = write_prompt(tmp_path, "Objective: x")

    for smuggled in ("--permission-mode", "--yolo", "--approval-mode=yolo"):
        result = run_cli_consult(
            tmp_path,
            [
                "--cli",
                "claude",
                "--prompt-file",
                str(prompt_file),
                f"--cli-arg={smuggled}",
            ],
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
    assert (tmp_path / prompt_file).read_text(
        encoding="utf-8"
    ) == "Objective: only ever on stdin"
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
