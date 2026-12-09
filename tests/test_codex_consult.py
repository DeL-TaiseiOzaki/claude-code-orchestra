from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / ".claude" / "skills" / "_shared" / "codex_consult.py"
RESOLVER = REPO_ROOT / ".claude" / "skills" / "_shared" / "model_resolver.py"
PROFILE = REPO_ROOT / ".claude" / "skills" / "codex-system" / "cli.json"
EXECUTOR_CONTRACT_FILE = (
    REPO_ROOT / ".claude" / "skills" / "_shared" / "executor_contract.md"
)
EXECUTOR_CONTRACT = EXECUTOR_CONTRACT_FILE.read_text(encoding="utf-8")
CATALOGS = REPO_ROOT / "tests" / "fixtures" / "catalogs"
CATALOG = CATALOGS / "codex_models.json"
CATALOG_NO_ASTRA = CATALOGS / "codex_models_no_astra.json"
PINNED_NOW = "2026-07-25T10:00:00+00:00"
# Ids below come from the sample catalogs; no real model is contacted.
SOL_ID = "gpt-6.2-sol"
ASTRA_ID = "gpt-6.2-astra"


# The wrapper's --timeout default, which it states to the callee.
DEFAULT_TIMEOUT_SEC = 600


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


# The prompt `run_resolving` writes, as the wrapper sends it.
RESOLVE_PROMPT = composed("Objective: resolve")
SOL_ARGV_TAIL = [
    "--sandbox",
    "danger-full-access",
    "--config",
    "model_reasoning_effort=xhigh",
    "--config",
    "model_reasoning_summary=detailed",
    "--config",
    "web_search=live",
]


def install_codex_profile(root: Path) -> None:
    """Copy the shipped Codex plug-in profile into the fixture project root."""
    target = root / ".claude" / "skills" / "codex-system" / "cli.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PROFILE, target)


def seed_cache(
    root: Path,
    fixture: Path = CATALOG,
    fetched_at: datetime | None = None,
    source: str = "live",
) -> None:
    """Write the model-catalog cache the resolver would have written.

    Seeding it keeps tests that do not exercise resolution from running any
    catalog subprocess. Hidden and malformed catalog entries are left out, as
    the resolver does when it parses a catalog.
    """
    moment = fetched_at if fetched_at is not None else datetime.now(timezone.utc)
    entries = json.loads(fixture.read_text(encoding="utf-8"))["models"]
    models = [
        {
            "id": entry["slug"],
            "efforts": [
                level["effort"] for level in entry["supported_reasoning_levels"]
            ],
        }
        for entry in entries
        if isinstance(entry, dict)
        and entry.get("visibility", "list") == "list"
        and isinstance(entry.get("slug"), str)
        and isinstance(entry.get("supported_reasoning_levels"), list)
    ]
    cache = root / ".claude" / "logs" / "model-cache" / "codex.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(
        json.dumps(
            {
                "format": 1,
                "cli": "codex",
                "source": source,
                "fetched_at": moment.isoformat(),
                "models": models,
            }
        ),
        encoding="utf-8",
    )


def _resolver() -> ModuleType:
    """The model_resolver module (shared with other test files if loaded)."""
    loaded = sys.modules.get("model_resolver")
    if loaded is not None:
        return loaded
    spec = importlib.util.spec_from_file_location("model_resolver", RESOLVER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["model_resolver"] = module
    spec.loader.exec_module(module)
    return module


def stamp_seeded_cache(root: Path, search_path: str) -> None:
    """Record which codex a seeded cache belongs to, right before a run.

    The resolver serves a cache record as fresh only when it was read from the
    executable now on PATH. seed_cache runs before the fake codex exists, so
    its record carries no identity yet; give it the one this run will see.
    A record that already names an executable is left alone.
    """
    cache = root / ".claude" / "logs" / "model-cache" / "codex.json"
    if not cache.is_file():
        return
    record = json.loads(cache.read_text(encoding="utf-8"))
    if "executable" in record:
        return
    resolver = _resolver()
    identity = resolver.executable_identity("codex", search_path)
    record["executable"] = resolver.identity_to_json(identity)
    cache.write_text(json.dumps(record), encoding="utf-8")


def prepare(root: Path, fetched_at: datetime | None = None) -> None:
    """Install the profile and seed a fresh cache: no catalog call will run."""
    install_codex_profile(root)
    seed_cache(root, fetched_at=fetched_at)


def pinned_now() -> datetime:
    return datetime.fromisoformat(PINNED_NOW)


def write_fake_codex(
    bin_dir: Path,
    *,
    exit_code: int = 0,
    stdout: str = "",
    stderr: str = "",
    sleep: float = 0.0,
    argv_log: Path | None = None,
    env_log: Path | None = None,
    catalog: Path | None = None,
    catalog_exit: int = 0,
    catalog_log: Path | None = None,
) -> Path:
    """Write a fake ``codex`` executable into *bin_dir* for test isolation.

    ``codex debug models`` (the model catalog) is answered from *catalog* and
    exits *catalog_exit*; it never sleeps, never touches *argv_log* and is
    recorded in *catalog_log*, so a test can tell the two kinds of call apart.
    With no *catalog* it fails, which a test that seeded a cache never sees.

    Uses ``repr()`` (not str.format) to embed the string arguments as Python
    literals, so stdout/stderr content containing quotes, braces, or newlines
    round-trips into the generated script safely.
    """
    script = bin_dir / "codex"
    catalog_text = catalog.read_text(encoding="utf-8") if catalog else ""
    lines = [
        "#!/usr/bin/env python3",
        "import json",
        "import sys",
        "import time",
        "if sys.argv[1:3] == ['debug', 'models']:",
        f"    catalog_log = {json.dumps(str(catalog_log) if catalog_log else '')}",
        "    if catalog_log:",
        "        with open(catalog_log, 'a', encoding='utf-8') as f:",
        "            f.write(' '.join(sys.argv[1:]) + '\\n')",
        f"    sys.stdout.write({catalog_text!r})",
        f"    sys.exit({(catalog_exit if catalog else 1)!r})",
        f"argv_log = {json.dumps(str(argv_log) if argv_log else '')}",
        "if argv_log:",
        "    with open(argv_log, 'w', encoding='utf-8') as f:",
        "        json.dump(sys.argv, f)",
        f"env_log = {json.dumps(str(env_log) if env_log else '')}",
        "if env_log:",
        "    import os",
        "    with open(env_log, 'w', encoding='utf-8') as f:",
        "        json.dump({'ORCHESTRA_ROLE': os.environ.get('ORCHESTRA_ROLE')}, f)",
        f"time.sleep({sleep!r})",
        f"sys.stdout.write({stdout!r})",
        f"sys.stderr.write({stderr!r})",
        f"sys.exit({exit_code!r})",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(0o755)
    return script


def run_codex_consult(
    tmp_path: Path,
    args: list[str],
    *,
    path_prefix: Path | None = None,
    no_codex: bool = False,
    env_overrides: dict[str, str] | None = None,
    stdin_input: str | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    # An inherited pin would silently turn every resolution test into an env
    # test; a test that wants one passes it through env_overrides.
    env.pop("CODEX_MODEL", None)
    if env_overrides:
        env.update(env_overrides)
    if no_codex:
        empty_bin = tmp_path / "empty_bin"
        empty_bin.mkdir(exist_ok=True)
        env["PATH"] = str(empty_bin)
    elif path_prefix is not None:
        env["PATH"] = f"{path_prefix}{os.pathsep}{env['PATH']}"
    stamp_seeded_cache(tmp_path, env["PATH"])
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--project-root", str(tmp_path), *args],
        input=stdin_input,
        stdin=subprocess.DEVNULL if stdin_input is None else None,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )


def write_prompt(tmp_path: Path, text: str, name: str = "prompt.txt") -> Path:
    prompt_file = tmp_path / name
    prompt_file.write_text(text, encoding="utf-8")
    return prompt_file


def test_success_writes_response_and_reports_head(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_fake_codex(bin_dir, stdout="Codex response body\n", exit_code=0)
    prompt_file = write_prompt(tmp_path, "Objective: do the thing")

    result = run_codex_consult(
        tmp_path,
        ["--prompt-file", str(prompt_file), "--label", "unit-test"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["exit_code"] == 0
    # The model is resolved from the catalog at call time, never pinned.
    assert payload["model"] == SOL_ID
    assert payload["family"] == "sol"
    assert payload["effort"] == "xhigh"
    assert payload["model_source"] == "resolved"
    assert payload["catalog_source"] == "cache"
    assert payload["warnings"] == []
    # The wrapper's default comes from the profile's codex.default_sandbox
    # rather than being quietly stricter than the CLI a caller would have run
    # by hand.
    assert payload["sandbox"] == "danger-full-access"
    assert payload["write_access"] is True
    assert payload["timed_out"] is False
    assert payload["error"] is None
    assert "Codex response body" in payload["response_head"]
    assert payload["response_chars"] == len("Codex response body\n")
    assert payload["stderr_file"] is None

    response_file = payload["response_file"]
    assert not Path(response_file).is_absolute()
    response_path = tmp_path / response_file
    assert response_path.is_file()
    assert response_path.read_text(encoding="utf-8") == "Codex response body\n"


def test_nonzero_exit_captures_stderr_and_fails(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_fake_codex(
        bin_dir, stdout="partial\n", stderr="boom: something broke\n", exit_code=1
    )
    prompt_file = write_prompt(tmp_path, "Objective: fail please")

    result = run_codex_consult(
        tmp_path,
        ["--prompt-file", str(prompt_file), "--label", "fail-case"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["exit_code"] == 1
    assert payload["timed_out"] is False
    assert payload["error"]
    assert "1" in payload["error"]

    assert payload["stderr_file"] is not None
    assert not Path(payload["stderr_file"]).is_absolute()
    stderr_path = tmp_path / payload["stderr_file"]
    assert stderr_path.is_file()
    assert "boom" in stderr_path.read_text(encoding="utf-8")


def test_timeout_reports_timed_out_and_persists_output(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_fake_codex(bin_dir, sleep=30.0, stdout="should never fully print")
    prompt_file = write_prompt(tmp_path, "Objective: hang forever")

    result = run_codex_consult(
        tmp_path,
        [
            "--prompt-file",
            str(prompt_file),
            "--label",
            "hang-case",
            "--timeout",
            "1",
        ],
        path_prefix=bin_dir,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["timed_out"] is True
    assert "timed out" in payload["error"]

    # Whatever was captured before the kill must still be persisted.
    response_path = tmp_path / payload["response_file"]
    assert response_path.is_file()


def test_codex_missing_from_path_reports_actionable_error(tmp_path: Path) -> None:
    prompt_file = write_prompt(tmp_path, "Objective: anything")
    prepare(tmp_path)

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file)], no_codex=True
    )

    assert result.returncode == 2, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "npm install -g @openai/codex@latest" in payload["error"]


def test_both_prompt_sources_is_bad_args(tmp_path: Path) -> None:
    prompt_file = write_prompt(tmp_path, "x")
    prepare(tmp_path)

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file), "--prompt-stdin"]
    )

    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "exactly one" in payload["error"]


def test_neither_prompt_source_falls_back_to_the_label_path(tmp_path: Path) -> None:
    """Five skills hand-typed `.claude/logs/codex/prompt-{label}.md` 23 times.
    With neither flag, the wrapper reads exactly that path itself."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    argv_log = tmp_path / "argv.json"
    write_fake_codex(bin_dir, stdout="ok\n", argv_log=argv_log)
    default_prompt = tmp_path / ".claude" / "logs" / "codex" / "prompt-design.md"
    default_prompt.parent.mkdir(parents=True)
    default_prompt.write_text("Objective: from the label path", encoding="utf-8")

    result = run_codex_consult(tmp_path, ["--label", "design"], path_prefix=bin_dir)

    assert result.returncode == 0, result.stdout
    assert json.loads(result.stdout)["ok"] is True
    recorded_argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert recorded_argv[-1] == composed("Objective: from the label path")


def test_neither_prompt_source_and_no_default_file_is_bad_args(tmp_path: Path) -> None:
    prepare(tmp_path)
    result = run_codex_consult(tmp_path, [])

    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    # The error names the path it looked for, so the caller can either create
    # it or pass a source explicitly.
    assert "prompt-consult.md" in payload["error"]
    assert "--prompt-stdin" in payload["error"]


def test_prompt_stdin_reads_prompt_from_stdin(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_fake_codex(bin_dir, stdout="ok from stdin prompt\n")

    result = run_codex_consult(
        tmp_path,
        ["--prompt-stdin"],
        path_prefix=bin_dir,
        stdin_input="Objective: via stdin",
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True


def test_prompt_with_nested_quotes_and_newline_round_trips_byte_identical(
    tmp_path: Path,
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    argv_log = tmp_path / "argv.json"
    tricky_prompt = (
        "Objective: handle \"double quotes\" and 'single quotes' together\n"
        "Second line with a trailing backslash \\ and a $variable and `backticks`"
    )
    write_fake_codex(bin_dir, stdout="ok\n", argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, tricky_prompt)

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file)], path_prefix=bin_dir
    )

    assert result.returncode == 0, result.stderr
    recorded_argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert recorded_argv[-1] == composed(tricky_prompt)
    assert recorded_argv[-1].endswith(tricky_prompt)


def test_codex_model_env_var_is_honoured_and_flag_overrides_it(
    tmp_path: Path,
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_fake_codex(bin_dir, stdout="ok\n")
    prompt_file = write_prompt(tmp_path, "Objective: model check")

    env_result = run_codex_consult(
        tmp_path,
        ["--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
        env_overrides={"CODEX_MODEL": "gpt-custom-env"},
    )
    assert env_result.returncode == 0, env_result.stderr
    env_payload = json.loads(env_result.stdout)
    assert env_payload["model"] == "gpt-custom-env"
    assert env_payload["model_source"] == "env"
    assert env_payload["catalog_source"] is None
    assert env_payload["family"] is None
    assert env_payload["warnings"] == [
        "model pinned by CODEX_MODEL=gpt-custom-env; unset it to use the newest sol"
    ]

    override_result = run_codex_consult(
        tmp_path,
        ["--prompt-file", str(prompt_file), "--model", "gpt-explicit"],
        path_prefix=bin_dir,
        env_overrides={"CODEX_MODEL": "gpt-custom-env"},
    )
    assert override_result.returncode == 0, override_result.stderr
    override_payload = json.loads(override_result.stdout)
    assert override_payload["model"] == "gpt-explicit"
    assert override_payload["model_source"] == "flag"
    assert override_payload["warnings"] == []


def test_skip_git_repo_check_is_forwarded_before_the_prompt(tmp_path: Path) -> None:
    """A non-git working directory is the one case that genuinely needs an
    extra codex flag, so the wrapper forwards it explicitly rather than
    forcing callers back to a raw `codex exec`."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    argv_log = tmp_path / "argv.json"
    write_fake_codex(bin_dir, stdout="ok\n", argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: anything")

    result = run_codex_consult(
        tmp_path,
        ["--prompt-file", str(prompt_file), "--skip-git-repo-check"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stderr
    recorded_argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert "--skip-git-repo-check" in recorded_argv
    # The prompt must stay the final element so it is never parsed as a flag.
    assert recorded_argv[-1] == composed("Objective: anything")


def test_skip_git_repo_check_is_absent_by_default(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    argv_log = tmp_path / "argv.json"
    write_fake_codex(bin_dir, stdout="ok\n", argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: anything")

    run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file)], path_prefix=bin_dir
    )

    recorded_argv = json.loads(argv_log.read_text(encoding="utf-8"))
    assert "--skip-git-repo-check" not in recorded_argv


def test_config_overrides_are_forwarded_in_order(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    argv_log = tmp_path / "argv.json"
    write_fake_codex(bin_dir, stdout="ok\n", argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: anything")

    result = run_codex_consult(
        tmp_path,
        [
            "--prompt-file",
            str(prompt_file),
            "--config",
            "model_reasoning_effort=low",
            "--config",
            "hide_agent_reasoning=true",
        ],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stderr
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    # The profile's config defaults come first and yield to the caller's
    # effort override, which is forwarded verbatim after them, in caller order.
    assert argv[1:] == [
        "exec",
        "--model",
        SOL_ID,
        "--sandbox",
        "danger-full-access",
        "--config",
        "model_reasoning_summary=detailed",
        "--config",
        "web_search=live",
        "--config",
        "model_reasoning_effort=low",
        "--config",
        "hide_agent_reasoning=true",
        composed("Objective: anything"),
    ]
    assert json.loads(result.stdout)["effort"] == "low"


def test_config_override_touching_sandbox_is_refused(tmp_path: Path) -> None:
    """--sandbox must remain the single visible statement of write access, so
    a --config override that could contradict it is rejected outright."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_fake_codex(bin_dir, stdout="ok\n")
    prompt_file = write_prompt(tmp_path, "Objective: anything")

    for denied in ("sandbox_mode=danger-full-access", "approval_policy=never"):
        result = run_codex_consult(
            tmp_path,
            ["--prompt-file", str(prompt_file), "--config", denied],
            path_prefix=bin_dir,
        )
        assert result.returncode == 1, result.stderr
        payload = json.loads(result.stdout)
        assert payload["ok"] is False
        assert "refused" in payload["error"]


def test_malformed_config_override_is_bad_args(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_fake_codex(bin_dir, stdout="ok\n")
    prompt_file = write_prompt(tmp_path, "Objective: anything")

    for bad in ("no-equals-sign", "=novalue", "key="):
        result = run_codex_consult(
            tmp_path,
            ["--prompt-file", str(prompt_file), "--config", bad],
            path_prefix=bin_dir,
        )
        assert result.returncode == 1, result.stderr
        assert json.loads(result.stdout)["ok"] is False


# --- prompt persistence, injectable clock, collisions, guarded writes --------


def test_prompt_is_persisted_next_to_the_response_even_from_stdin(
    tmp_path: Path,
) -> None:
    """codex-system/SKILL.md promises the prompt sits next to the response.
    On the --prompt-stdin path the prompt used to exist nowhere at all."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_fake_codex(bin_dir, stdout="an answer\n")

    result = run_codex_consult(
        tmp_path,
        ["--prompt-stdin", "--label", "stdin-case"],
        path_prefix=bin_dir,
        stdin_input="Objective: only ever on stdin",
    )

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    prompt_file = payload["prompt_file"]
    assert not Path(prompt_file).is_absolute()
    assert prompt_file.endswith(".prompt.md")
    # What is persisted is what was sent: the composed executor prompt.
    assert (tmp_path / prompt_file).read_text(encoding="utf-8") == composed(
        "Objective: only ever on stdin"
    )
    # The prompt and the response share one stem, so a reader finds the pair.
    assert prompt_file[: -len(".prompt.md")] == payload["response_file"][: -len(".md")]


def test_now_pins_the_log_filenames(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path, fetched_at=pinned_now())
    write_fake_codex(bin_dir, stdout="ok\n")
    prompt_file = write_prompt(tmp_path, "Objective: pinned clock")

    result = run_codex_consult(
        tmp_path,
        [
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
    assert payload["response_file"] == ".claude/logs/codex/20260725T100000Z-pinned.md"
    assert payload["prompt_file"] == (
        ".claude/logs/codex/20260725T100000Z-pinned.prompt.md"
    )


def test_unparseable_now_is_bad_args(tmp_path: Path) -> None:
    prompt_file = write_prompt(tmp_path, "Objective: bad clock")
    prepare(tmp_path)

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file), "--now", "yesterday"]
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
    prepare(tmp_path, fetched_at=pinned_now())
    prompt_file = write_prompt(tmp_path, "Objective: collide")
    same_second = ["--now", "2026-07-25T10:00:00+00:00"]

    write_fake_codex(bin_dir, stdout="first answer\n")
    first = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file), *same_second], path_prefix=bin_dir
    )
    write_fake_codex(bin_dir, stdout="second answer\n")
    second = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file), *same_second], path_prefix=bin_dir
    )

    assert first.returncode == 0, first.stdout
    assert second.returncode == 0, second.stdout
    first_file = json.loads(first.stdout)["response_file"]
    second_file = json.loads(second.stdout)["response_file"]
    assert first_file != second_file
    assert (tmp_path / first_file).read_text(encoding="utf-8") == "first answer\n"
    assert (tmp_path / second_file).read_text(encoding="utf-8") == "second answer\n"


def test_unwritable_log_directory_is_json_and_exit_3(tmp_path: Path) -> None:
    """`.claude/logs` as a regular file used to produce a bare
    NotADirectoryError traceback and exit 1, which the shared exit vocabulary
    reads as 'bad arguments'."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # A file where `.claude/logs` belongs also blocks the model-catalog cache,
    # so the catalog is fetched live and the failed cache write is a warning.
    install_codex_profile(tmp_path)
    write_fake_codex(bin_dir, stdout="ok\n", catalog=CATALOG)
    prompt_file = write_prompt(tmp_path, "Objective: unwritable logs")
    (tmp_path / ".claude" / "logs").write_text("not a directory", encoding="utf-8")

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file)], path_prefix=bin_dir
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
    prepare(tmp_path, fetched_at=pinned_now())
    write_fake_codex(bin_dir, stdout="ok\n")
    prompt_file = write_prompt(tmp_path, "Objective: unwritable prompt copy")
    # A directory sitting exactly where the prompt copy must go: the write
    # raises OSError, which must surface as JSON rather than a traceback.
    blocked = tmp_path / ".claude" / "logs" / "codex"
    blocked.mkdir(parents=True)
    (blocked / "20260725T100000Z-blocked.prompt.md").mkdir()

    result = run_codex_consult(
        tmp_path,
        [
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
    prepare(tmp_path)
    write_fake_codex(bin_dir, stdout="body\n", stderr="a warning\n")
    prompt_file = write_prompt(tmp_path, "Objective: artifacts")

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file)], path_prefix=bin_dir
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


# --- provenance: which subagent changed which files --------------------------


def init_git_repo(root: Path) -> None:
    subprocess.run(
        ["git", "init", "-q", "."],
        cwd=root,
        check=True,
        capture_output=True,
        timeout=60,
    )
    (root / "existing.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "-A"], cwd=root, check=True, capture_output=True, timeout=60
    )
    subprocess.run(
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
        cwd=root,
        check=True,
        capture_output=True,
        timeout=60,
    )


def write_editing_fake_codex(bin_dir: Path, target: Path) -> None:
    """A fake codex that edits a file, the way a real unrestricted run would."""
    script = bin_dir / "codex"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import pathlib\n"
        f"pathlib.Path({str(target)!r}).write_text('written by the callee\\n')\n"
        "print('TL;DR done')\n",
        encoding="utf-8",
    )
    script.chmod(0o755)


def test_the_files_the_callee_edited_are_reported(tmp_path: Path) -> None:
    """Unrestricted access is only acceptable because the edit is recorded."""
    init_git_repo(tmp_path)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_editing_fake_codex(bin_dir, tmp_path / "existing.py")
    prompt_file = write_prompt(tmp_path, "Objective: fix it")

    result = run_codex_consult(
        tmp_path,
        ["--prompt-file", str(prompt_file), "--caller", "general-purpose-opus"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["caller"] == "general-purpose-opus"
    assert payload["label"] == "consult"
    assert payload["edits"]["tracked"] is True
    assert payload["edits"]["changed_files"] == ["existing.py"]
    assert payload["edits"]["files_total"] == 1


def test_caller_falls_back_to_the_environment(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_fake_codex(bin_dir, stdout="ok\n")
    prompt_file = write_prompt(tmp_path, "Objective: x")

    result = run_codex_consult(
        tmp_path,
        ["--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
        env_overrides={"ORCHESTRA_CALLER": "feature-lead"},
    )

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["caller"] == "feature-lead"


def test_read_only_is_still_available_as_an_explicit_opt_in(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    argv_log = tmp_path / "argv.json"
    write_fake_codex(bin_dir, stdout="ok\n", argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: review")

    result = run_codex_consult(
        tmp_path,
        ["--prompt-file", str(prompt_file), "--sandbox", "read-only"],
        path_prefix=bin_dir,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["sandbox"] == "read-only"
    assert payload["write_access"] is False
    argv = json.loads(argv_log.read_text(encoding="utf-8"))
    # Always sent explicitly, whichever value is in force.
    assert argv[argv.index("--sandbox") + 1] == "read-only"


# --- model resolution: the model is never pinned -----------------------------

CACHE_FILE = ".claude/logs/model-cache/codex.json"


def run_resolving(
    tmp_path: Path,
    extra_args: list[str],
    *,
    catalog: Path | None = CATALOG,
    catalog_exit: int = 0,
    seed: Path | None = CATALOG,
    fetched_at: datetime | None = None,
    env_overrides: dict[str, str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[str] | None, list[str]]:
    """Run the wrapper with a profile, an optional seeded cache and a fake codex.

    Returns ``(result, exec_argv, catalog_calls)``: ``exec_argv`` is None when
    codex exec never ran, and ``catalog_calls`` lists the ``debug models``
    invocations the wrapper made.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    argv_log = tmp_path / "argv.json"
    catalog_log = tmp_path / "catalog-calls.log"
    if not (tmp_path / ".claude" / "skills" / "codex-system" / "cli.json").exists():
        install_codex_profile(tmp_path)
    if seed is not None:
        seed_cache(tmp_path, seed, fetched_at)
    write_fake_codex(
        bin_dir,
        stdout="ok\n",
        argv_log=argv_log,
        catalog=catalog,
        catalog_exit=catalog_exit,
        catalog_log=catalog_log,
    )
    prompt_file = write_prompt(tmp_path, "Objective: resolve")
    result = run_codex_consult(
        tmp_path,
        ["--prompt-file", str(prompt_file), *extra_args],
        path_prefix=bin_dir,
        env_overrides=env_overrides,
    )
    exec_argv = (
        json.loads(argv_log.read_text(encoding="utf-8")) if argv_log.exists() else None
    )
    catalog_calls = (
        catalog_log.read_text(encoding="utf-8").splitlines()
        if catalog_log.exists()
        else []
    )
    return result, exec_argv, catalog_calls


def test_default_run_resolves_the_newest_default_family_at_the_profile_effort(
    tmp_path: Path,
) -> None:
    result, argv, catalog_calls = run_resolving(tmp_path, [])

    assert result.returncode == 0, result.stdout
    # The hidden, newer gpt-9-sol in the catalog must not be picked.
    assert argv is not None
    assert argv[1:] == [
        "exec",
        "--model",
        SOL_ID,
        *SOL_ARGV_TAIL,
        RESOLVE_PROMPT,
    ]
    payload = json.loads(result.stdout)
    assert payload["model"] == SOL_ID
    assert payload["family"] == "sol"
    assert payload["effort"] == "xhigh"
    assert payload["model_source"] == "resolved"
    assert payload["catalog_source"] == "cache"
    assert payload["warnings"] == []
    assert catalog_calls == []


def test_a_cold_cache_fetches_the_live_catalog_and_reports_the_cache_file(
    tmp_path: Path,
) -> None:
    result, argv, catalog_calls = run_resolving(tmp_path, [], seed=None)

    assert result.returncode == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["model"] == SOL_ID
    assert payload["catalog_source"] == "live"
    assert catalog_calls == ["debug models"]
    assert payload["artifacts"][-1] == CACHE_FILE
    assert (tmp_path / CACHE_FILE).is_file()
    assert argv is not None


def test_top_selects_the_top_family(tmp_path: Path) -> None:
    result, argv, _ = run_resolving(tmp_path, ["--top"])

    assert result.returncode == 0, result.stdout
    assert argv is not None
    assert argv[1:] == [
        "exec",
        "--model",
        ASTRA_ID,
        *SOL_ARGV_TAIL,
        RESOLVE_PROMPT,
    ]
    payload = json.loads(result.stdout)
    assert payload["family"] == "astra"
    assert payload["effort"] == "xhigh"
    assert payload["warnings"] == []


def test_top_without_the_top_family_falls_back_to_the_default_with_a_warning(
    tmp_path: Path,
) -> None:
    result, argv, _ = run_resolving(tmp_path, ["--top"], seed=CATALOG_NO_ASTRA)

    assert result.returncode == 0, result.stdout
    assert argv is not None
    assert argv[1:] == [
        "exec",
        "--model",
        SOL_ID,
        *SOL_ARGV_TAIL,
        RESOLVE_PROMPT,
    ]
    payload = json.loads(result.stdout)
    assert payload["family"] == "sol"
    assert payload["model_source"] == "resolved"
    assert payload["warnings"] == [
        "top family 'astra' is not in the codex catalog; using 'sol'"
    ]


def test_family_selects_that_family_and_clamps_the_effort_to_what_it_offers(
    tmp_path: Path,
) -> None:
    # The catalog's terra model offers only low and medium.
    result, argv, _ = run_resolving(tmp_path, ["--family", "terra"])

    assert result.returncode == 0, result.stdout
    assert argv is not None
    assert argv[argv.index("--model") + 1] == "gpt-6.2-terra"
    assert "model_reasoning_effort=medium" in argv
    assert "model_reasoning_effort=xhigh" not in argv
    payload = json.loads(result.stdout)
    assert payload["family"] == "terra"
    assert payload["effort"] == "medium"
    assert payload["warnings"] == [
        "effort 'xhigh' not offered by gpt-6.2-terra; using 'medium'"
    ]


def test_effort_flag_overrides_the_profile_effort(tmp_path: Path) -> None:
    result, argv, _ = run_resolving(tmp_path, ["--effort", "low"])

    assert result.returncode == 0, result.stdout
    assert argv is not None
    assert argv.count("model_reasoning_effort=low") == 1
    assert "model_reasoning_effort=xhigh" not in argv
    payload = json.loads(result.stdout)
    assert payload["effort"] == "low"
    assert payload["warnings"] == []


def test_a_caller_effort_config_is_forwarded_once_and_never_duplicated(
    tmp_path: Path,
) -> None:
    result, argv, _ = run_resolving(
        tmp_path, ["--config", "model_reasoning_effort=low"]
    )

    assert result.returncode == 0, result.stdout
    assert argv is not None
    assert argv[1:] == [
        "exec",
        "--model",
        SOL_ID,
        "--sandbox",
        "danger-full-access",
        "--config",
        "model_reasoning_summary=detailed",
        "--config",
        "web_search=live",
        "--config",
        "model_reasoning_effort=low",
        RESOLVE_PROMPT,
    ]
    assert sum(item.startswith("model_reasoning_effort=") for item in argv) == 1
    assert json.loads(result.stdout)["effort"] == "low"


def test_a_caller_config_replaces_the_profile_default_for_the_same_key(
    tmp_path: Path,
) -> None:
    result, argv, _ = run_resolving(tmp_path, ["--config", "web_search=cached"])

    assert result.returncode == 0, result.stdout
    assert argv is not None
    assert "web_search=live" not in argv
    assert argv[-2:] == ["web_search=cached", RESOLVE_PROMPT]
    assert argv.count("model_reasoning_summary=detailed") == 1


def test_codex_model_env_pin_skips_the_catalog_and_warns(tmp_path: Path) -> None:
    result, argv, catalog_calls = run_resolving(
        tmp_path,
        [],
        catalog=None,
        seed=None,
        env_overrides={"CODEX_MODEL": "gpt-custom-env"},
    )

    assert result.returncode == 0, result.stdout
    assert argv is not None
    assert argv[1:] == [
        "exec",
        "--model",
        "gpt-custom-env",
        *SOL_ARGV_TAIL,
        RESOLVE_PROMPT,
    ]
    payload = json.loads(result.stdout)
    assert payload["model_source"] == "env"
    assert payload["catalog_source"] is None
    assert payload["warnings"] == [
        "model pinned by CODEX_MODEL=gpt-custom-env; unset it to use the newest sol"
    ]
    assert catalog_calls == []
    assert not (tmp_path / CACHE_FILE).exists()


def test_per_call_family_flags_beat_the_env_pin(tmp_path: Path) -> None:
    pin = {"CODEX_MODEL": "gpt-custom-env"}

    top_result, top_argv, _ = run_resolving(tmp_path, ["--top"], env_overrides=pin)
    family_result, family_argv, _ = run_resolving(
        tmp_path, ["--family", "terra"], env_overrides=pin
    )

    assert top_result.returncode == 0, top_result.stdout
    assert top_argv is not None
    assert top_argv[top_argv.index("--model") + 1] == ASTRA_ID
    top_payload = json.loads(top_result.stdout)
    assert top_payload["model_source"] == "resolved"
    assert top_payload["warnings"] == []
    assert family_result.returncode == 0, family_result.stdout
    assert family_argv is not None
    assert family_argv[family_argv.index("--model") + 1] == "gpt-6.2-terra"
    assert json.loads(family_result.stdout)["model_source"] == "resolved"


def test_invalid_codex_model_env_is_bad_args_unless_a_flag_overrides_it(
    tmp_path: Path,
) -> None:
    bad_pin = {"CODEX_MODEL": "gpt;rm -rf"}

    rejected, argv, _ = run_resolving(tmp_path, [], env_overrides=bad_pin)
    overridden, override_argv, _ = run_resolving(
        tmp_path, ["--model", "gpt-explicit"], env_overrides=bad_pin
    )

    assert rejected.returncode == 1, rejected.stdout
    assert json.loads(rejected.stdout)["ok"] is False
    assert "CODEX_MODEL" in json.loads(rejected.stdout)["error"]
    assert argv is None
    assert overridden.returncode == 0, overridden.stdout
    assert override_argv is not None
    assert override_argv[override_argv.index("--model") + 1] == "gpt-explicit"


def test_an_explicit_unknown_family_fails_with_exit_3_and_runs_nothing(
    tmp_path: Path,
) -> None:
    result, argv, _ = run_resolving(tmp_path, ["--family", "nope"])

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["model"] is None
    assert payload["family"] == "nope"
    assert payload["model_source"] == "cli-default"
    assert "family 'nope' not found in the codex model catalog" in payload["error"]
    assert payload["warnings"] == []
    assert argv is None


def test_catalog_unavailable_without_a_cache_runs_on_the_cli_default_model(
    tmp_path: Path,
) -> None:
    result, argv, catalog_calls = run_resolving(tmp_path, [], seed=None, catalog_exit=1)

    assert result.returncode == 0, result.stdout
    assert argv is not None
    assert argv[1:] == ["exec", *SOL_ARGV_TAIL, RESOLVE_PROMPT]
    payload = json.loads(result.stdout)
    assert payload["model"] is None
    assert payload["model_source"] == "cli-default"
    assert payload["catalog_source"] == "none"
    assert payload["effort"] == "xhigh"
    assert len(payload["warnings"]) == 1
    assert payload["warnings"][0].startswith("model catalog unavailable (")
    assert payload["warnings"][0].endswith("running with the codex CLI's default model")
    # Both the live and the bundled catalog were tried.
    assert catalog_calls == ["debug models", "debug models --bundled"]
    assert not (tmp_path / CACHE_FILE).exists()


def test_catalog_unavailable_falls_back_to_a_stale_cache(tmp_path: Path) -> None:
    two_days_ago = datetime.now(timezone.utc) - timedelta(days=2)

    result, argv, catalog_calls = run_resolving(
        tmp_path, [], catalog_exit=1, fetched_at=two_days_ago
    )

    assert result.returncode == 0, result.stdout
    assert argv is not None
    assert argv[argv.index("--model") + 1] == SOL_ID
    payload = json.loads(result.stdout)
    assert payload["model_source"] == "resolved"
    assert payload["catalog_source"] == "stale-cache"
    assert len(payload["warnings"]) == 1
    assert "using cached catalog from" in payload["warnings"][0]
    assert catalog_calls  # it did try the live catalog first


def test_now_decides_whether_the_cache_is_fresh(tmp_path: Path) -> None:
    fetched = pinned_now()
    fresh_now = (fetched + timedelta(hours=1)).isoformat()
    expired_now = (fetched + timedelta(hours=13)).isoformat()

    fresh, _, fresh_calls = run_resolving(
        tmp_path, ["--now", fresh_now], fetched_at=fetched
    )
    expired, _, expired_calls = run_resolving(
        tmp_path, ["--now", expired_now], fetched_at=fetched
    )

    assert fresh.returncode == 0, fresh.stdout
    assert json.loads(fresh.stdout)["catalog_source"] == "cache"
    assert fresh_calls == []
    assert expired.returncode == 0, expired.stdout
    expired_payload = json.loads(expired.stdout)
    assert expired_payload["catalog_source"] == "live"
    assert expired_calls == ["debug models"]
    assert expired_payload["artifacts"][-1] == CACHE_FILE


def test_the_cache_it_writes_is_not_reported_as_an_edit(tmp_path: Path) -> None:
    init_git_repo(tmp_path)

    result, _, catalog_calls = run_resolving(tmp_path, [], seed=None)

    assert result.returncode == 0, result.stdout
    assert catalog_calls == ["debug models"]
    payload = json.loads(result.stdout)
    assert payload["edits"]["tracked"] is True
    # Only the fake codex's own bookkeeping files may appear, never the cache.
    reported = [
        path
        for bucket in ("changed_files", "created_files", "deleted_files")
        for path in payload["edits"][bucket]
    ]
    assert not [path for path in reported if path.startswith(".claude/")], reported


def test_a_missing_profile_is_exit_2_and_names_the_fix(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_codex(bin_dir, stdout="ok\n")
    prompt_file = write_prompt(tmp_path, "Objective: no profile")

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file)], path_prefix=bin_dir
    )

    assert result.returncode == 2, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"].startswith("codex plug-in not installed")
    assert ".claude/skills/codex-system/" in payload["error"]
    assert "claude-only edition" in payload["error"]


def test_an_invalid_profile_is_exit_2(tmp_path: Path) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    write_fake_codex(bin_dir, stdout="ok\n")
    prompt_file = write_prompt(tmp_path, "Objective: broken profile")
    install_codex_profile(tmp_path)
    profile = tmp_path / ".claude" / "skills" / "codex-system" / "cli.json"
    broken = json.loads(profile.read_text(encoding="utf-8"))
    broken["unknown_key"] = True
    profile.write_text(json.dumps(broken), encoding="utf-8")

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file)], path_prefix=bin_dir
    )

    assert result.returncode == 2, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"].startswith("codex plug-in profile invalid: ")


def test_the_profile_supplies_the_default_sandbox_and_config_defaults(
    tmp_path: Path,
) -> None:
    install_codex_profile(tmp_path)
    profile = tmp_path / ".claude" / "skills" / "codex-system" / "cli.json"
    custom = json.loads(profile.read_text(encoding="utf-8"))
    custom["codex"]["default_sandbox"] = "workspace-write"
    custom["codex"]["config_defaults"] = {"hide_agent_reasoning": "true"}
    profile.write_text(json.dumps(custom), encoding="utf-8")

    result, argv, _ = run_resolving(tmp_path, [])
    explicit, explicit_argv, _ = run_resolving(tmp_path, ["--sandbox", "read-only"])

    assert result.returncode == 0, result.stdout
    assert argv is not None
    assert argv[1:] == [
        "exec",
        "--model",
        SOL_ID,
        "--sandbox",
        "workspace-write",
        "--config",
        "model_reasoning_effort=xhigh",
        "--config",
        "hide_agent_reasoning=true",
        RESOLVE_PROMPT,
    ]
    assert json.loads(result.stdout)["sandbox"] == "workspace-write"
    assert explicit.returncode == 0, explicit.stdout
    assert explicit_argv is not None
    assert explicit_argv[explicit_argv.index("--sandbox") + 1] == "read-only"
    assert json.loads(explicit.stdout)["write_access"] is False


def test_conflicting_model_flags_are_bad_args_and_spawn_no_catalog_call(
    tmp_path: Path,
) -> None:
    conflicts = [
        ["--model", "gpt-explicit", "--family", "sol"],
        ["--model", "gpt-explicit", "--top"],
        ["--family", "sol", "--top"],
    ]
    for index, conflict in enumerate(conflicts):
        root = tmp_path / f"case-{index}"
        root.mkdir()
        result, argv, catalog_calls = run_resolving(root, conflict, seed=None)

        assert result.returncode == 1, (conflict, result.stdout)
        assert json.loads(result.stdout)["ok"] is False
        assert argv is None
        assert catalog_calls == []


def test_effort_flag_with_a_caller_effort_config_is_bad_args(tmp_path: Path) -> None:
    result, argv, catalog_calls = run_resolving(
        tmp_path,
        ["--effort", "low", "--config", "model_reasoning_effort=high"],
        seed=None,
    )

    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "--effort" in payload["error"]
    assert argv is None
    assert catalog_calls == []


def test_malformed_model_family_and_effort_values_are_bad_args(tmp_path: Path) -> None:
    for flag, value in (
        ("--model", "bad model;id"),
        ("--family", "Not-Lower"),
        ("--effort", "x1"),
    ):
        root = tmp_path / flag.lstrip("-")
        root.mkdir()
        result, argv, catalog_calls = run_resolving(root, [flag, value], seed=None)

        assert result.returncode == 1, (flag, result.stdout)
        assert json.loads(result.stdout)["ok"] is False
        assert argv is None
        assert catalog_calls == []


def test_codex_missing_spawns_no_catalog_call_and_reports_the_profile_hint(
    tmp_path: Path,
) -> None:
    prompt_file = write_prompt(tmp_path, "Objective: anything")
    install_codex_profile(tmp_path)

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file), "--top"], no_codex=True
    )

    assert result.returncode == 2, result.stdout
    payload = json.loads(result.stdout)
    assert payload["model_source"] is None
    assert payload["warnings"] == []
    assert not (tmp_path / CACHE_FILE).exists()


# --- executor contract -------------------------------------------------------


def test_every_prompt_carries_the_executor_contract_and_the_executor_role(
    tmp_path: Path,
) -> None:
    """Codex auto-loads the project's root AGENTS.md; only the injected
    contract and the environment tell it that it is a delegated executor."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    argv_log = tmp_path / "argv.json"
    env_log = tmp_path / "env.json"
    write_fake_codex(bin_dir, stdout="ok\n", argv_log=argv_log, env_log=env_log)
    prompt_file = write_prompt(tmp_path, "Objective: role check")

    result = run_codex_consult(
        tmp_path,
        ["--prompt-file", str(prompt_file)],
        path_prefix=bin_dir,
        env_overrides={"ORCHESTRA_ROLE": "main"},
    )

    assert result.returncode == 0, result.stdout
    sent = json.loads(argv_log.read_text(encoding="utf-8"))[-1]
    assert sent.startswith(EXECUTOR_CONTRACT.rstrip())
    assert sent.count("=== DELEGATED TASK ===") == 1
    assert sent.count("## Required Response Structure") == 1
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
    prepare(tmp_path)
    argv_log = tmp_path / "argv.json"
    write_fake_codex(bin_dir, stdout="ok\n", argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, composed("Objective: once"))

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file)], path_prefix=bin_dir
    )

    assert result.returncode == 0, result.stdout
    assert json.loads(argv_log.read_text(encoding="utf-8"))[-1] == composed(
        "Objective: once"
    )


def test_missing_executor_contract_fails_before_calling_codex(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shutil.copytree(SCRIPT.parent, shared, ignore=shutil.ignore_patterns("__pycache__"))
    (shared / "executor_contract.md").unlink()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    argv_log = tmp_path / "argv.json"
    write_fake_codex(bin_dir, stdout="ok\n", argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "Objective: x")
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}

    result = subprocess.run(
        [
            sys.executable,
            str(shared / "codex_consult.py"),
            "--project-root",
            str(tmp_path),
            "--prompt-file",
            str(prompt_file),
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
    )

    assert result.returncode == 3, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "executor contract" in payload["error"]
    assert not argv_log.exists()


def test_a_prompt_that_only_the_contract_pushes_over_the_argv_limit_is_bad_args(
    tmp_path: Path,
) -> None:
    """The caller's prompt fits in one argv element; the composed one does not.
    That must be a bad-argument error, not an E2BIG traceback from exec."""
    max_arg_bytes = 131_071
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    argv_log = tmp_path / "argv.json"
    write_fake_codex(bin_dir, stdout="ok\n", argv_log=argv_log)
    prompt_file = write_prompt(tmp_path, "x" * (max_arg_bytes - 10))

    result = run_codex_consult(
        tmp_path, ["--prompt-file", str(prompt_file)], path_prefix=bin_dir
    )

    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"].startswith("prompt exceeds the single-argv limit")
    assert result.stderr == ""
    assert not argv_log.exists()


def test_now_accepts_a_zulu_suffix_on_python_310(tmp_path: Path) -> None:
    """3.10's fromisoformat rejects "Z"; the wrapper must not depend on 3.11."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    prepare(tmp_path)
    write_fake_codex(bin_dir, stdout="ok\n")
    prompt_file = write_prompt(tmp_path, "Objective: zulu")

    result = run_codex_consult(
        tmp_path,
        [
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
    assert payload["response_file"] == ".claude/logs/codex/20260725T100000Z-zulu.md"
