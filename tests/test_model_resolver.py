"""Tests for .claude/skills/_shared/model_resolver.py.

Hermetic: no network and no real `codex`/`agy`. Catalog commands go through an
injected runner, or (for the CLI end-to-end cases) through a fake executable on
a private PATH. Sample catalogs live in tests/fixtures/catalogs/.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / ".claude" / "skills" / "_shared" / "model_resolver.py"
SKILLS_DIR = REPO_ROOT / ".claude" / "skills"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "catalogs"
CODEX_CATALOG = (FIXTURES / "codex_models.json").read_text(encoding="utf-8")
CODEX_NO_ASTRA = (FIXTURES / "codex_models_no_astra.json").read_text(encoding="utf-8")
AGY_CATALOG = (FIXTURES / "agy_models.txt").read_text(encoding="utf-8")
NOW = datetime(2026, 12, 2, 10, 0, 0, tzinfo=timezone.utc)
CODEX_LIVE = "codex debug models"
CODEX_BUNDLED = "codex debug models --bundled"
AGY_LIVE = "agy models"
VERSION_LITERAL = r"(^|[^A-Za-z0-9_])(gpt|gemini)-[0-9]"


def _load_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("model_resolver", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["model_resolver"] = module
    spec.loader.exec_module(module)
    return module


mr = _load_module()
# The real implementations, kept before the autouse fixture below stubs them.
REAL_EXECUTABLE_IDENTITY = mr.executable_identity
REAL_PROBE_CLI_VERSIONS = mr.probe_cli_versions
FIXED_IDENTITY = mr.ExecutableIdentity("/opt/fake/bin/codex", 100, 1, 2, 3)
OTHER_IDENTITY = mr.ExecutableIdentity("/opt/fake/bin/codex", 120, 5, 6, 7)


@pytest.fixture(autouse=True)
def hermetic_cli_lookups(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never stat the real CLI on PATH nor run its version check / ask npm.

    In-process tests inject the catalog runner; these two lookups default to the
    real machine, so they are pinned here. Subprocess tests use a private PATH.
    """
    monkeypatch.setattr(mr, "executable_identity", lambda _name: FIXED_IDENTITY)
    monkeypatch.setattr(mr, "probe_cli_versions", lambda _check: (None, None))


# --- helpers -----------------------------------------------------------------


def install_profile(root: Path, skill_dir: str) -> Path:
    """Copy a shipped profile into the fixture root and return its path."""
    target = root / ".claude" / "skills" / skill_dir / "cli.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SKILLS_DIR / skill_dir / "cli.json", target)
    return target


def profile_data(skill_dir: str) -> dict[str, Any]:
    return json.loads((SKILLS_DIR / skill_dir / "cli.json").read_text("utf-8"))


def write_profile(root: Path, skill_dir: str, data: object) -> Path:
    target = root / ".claude" / "skills" / skill_dir / "cli.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(data), encoding="utf-8")
    return target


def codex_profile(root: Path) -> Any:
    return mr.load_profile(install_profile(root, "codex-system"))


def agy_profile(root: Path) -> Any:
    return mr.load_profile(install_profile(root, "antigravity-system"))


def fake_runner(
    outputs: dict[str, str | Exception],
) -> tuple[Callable[[Sequence[str], int], str], list[str]]:
    """Runner returning canned output per command line; records every call."""
    calls: list[str] = []

    def runner(argv: Sequence[str], timeout_sec: int) -> str:
        key = " ".join(argv)
        calls.append(key)
        result = outputs.get(key, mr.CatalogError(f"{key} exited 1"))
        if isinstance(result, Exception):
            raise result
        return result

    return runner, calls


def codex_json(*entries: tuple[str, list[str]]) -> str:
    return json.dumps(
        {
            "models": [
                {
                    "slug": slug,
                    "visibility": "list",
                    "supported_reasoning_levels": [{"effort": e} for e in efforts],
                }
                for slug, efforts in entries
            ]
        }
    )


def run_cli(
    root: Path, *args: str, env: dict[str, str] | None = None
) -> tuple[int, dict[str, Any]]:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--project-root", str(root), *args],
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )
    assert "Traceback" not in result.stderr, result.stderr
    return result.returncode, json.loads(result.stdout)


def fake_cli_env(tmp_path: Path, name: str, output_file: Path) -> dict[str, str]:
    """A PATH holding only a fake *name* that prints *output_file* and counts calls."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    counter = tmp_path / f"{name}.calls"
    script = bin_dir / name
    script.write_text(
        f"#!{sys.executable}\n"
        "import sys\n"
        f"with open({str(counter)!r}, 'a') as h:\n"
        "    h.write(' '.join(sys.argv[1:]) + '\\n')\n"
        f"sys.stdout.write(open({str(output_file)!r}).read())\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return {**os.environ, "PATH": str(bin_dir)}


# --- shipped profiles ---------------------------------------------------------


@pytest.mark.parametrize(
    ("skill_dir", "cli", "family", "top", "effort"),
    [
        ("codex-system", "codex", "sol", "astra", "xhigh"),
        ("antigravity-system", "antigravity", "neon", "carbon", "high"),
    ],
)
def test_load_profile_with_shipped_profile_returns_policy(
    skill_dir: str, cli: str, family: str, top: str, effort: str
) -> None:
    # Act
    profile = mr.load_profile(SKILLS_DIR / skill_dir / "cli.json")

    # Assert
    assert profile.cli == cli
    assert profile.path.is_absolute()
    assert profile.model_policy.family == family
    assert profile.model_policy.top_family == top
    assert profile.model_policy.effort == effort


def test_load_profile_with_codex_profile_preserves_config_default_order() -> None:
    # Act
    profile = mr.load_profile(SKILLS_DIR / "codex-system" / "cli.json")

    # Assert
    assert profile.headless is None
    assert profile.codex.default_sandbox == "danger-full-access"
    assert profile.codex.config_defaults == (
        ("model_reasoning_summary", "detailed"),
        ("web_search", "live"),
    )
    assert [c.source for c in profile.model_policy.catalog_commands] == [
        "live",
        "bundled",
    ]


def test_load_profile_with_antigravity_profile_maps_read_only_to_plan_mode() -> None:
    # Act
    profile = mr.load_profile(SKILLS_DIR / "antigravity-system" / "cli.json")

    # Assert
    assert profile.codex is None
    assert profile.headless.read_only_args == ("--mode", "plan")
    assert profile.headless.settings_flag == "--settings"
    assert profile.headless.read_only_deny_rules == (
        "write_file(*)",
        "command(*)",
        "mcp(*)",
        "read_url(*)",
        "execute_url(*)",
    )
    assert profile.headless.add_dir_flag == "--add-dir"
    assert profile.headless.write_args == ()
    assert profile.headless.resume_flag is None
    assert profile.model_policy.effort_in_id is True


@pytest.mark.parametrize("skill_dir", ["codex-system", "antigravity-system"])
def test_shipped_profile_with_any_value_has_no_version_literal(skill_dir: str) -> None:
    # Arrange
    text = (SKILLS_DIR / skill_dir / "cli.json").read_text(encoding="utf-8")

    # Act / Assert
    assert re.search(VERSION_LITERAL, text) is None


def test_module_source_with_any_line_has_no_version_literal() -> None:
    # Arrange
    text = SCRIPT.read_text(encoding="utf-8")

    # Act / Assert
    assert re.search(VERSION_LITERAL, text, re.MULTILINE) is None


def test_check_profiles_with_repo_root_exits_zero() -> None:
    # Act
    code, payload = run_cli(REPO_ROOT, "--check-profiles")

    # Assert
    assert code == 0, payload
    assert payload["ok"] is True
    assert {p["cli"] for p in payload["profiles"]} >= {"codex", "antigravity"}
    assert payload["errors"] == []


# --- profile validation -------------------------------------------------------


def _mutate(data: dict[str, Any], path: Sequence[str], value: object) -> None:
    target = data
    for key in path[:-1]:
        target = target[key]
    if value is KeyError:
        del target[path[-1]]
    else:
        target[path[-1]] = value


@pytest.mark.parametrize(
    ("path", "value", "fragment"),
    [
        (("modle_policy",), {}, "'modle_policy' is not a known key"),
        (("model_policy", "effort_in_id"), KeyError, "model_policy.effort_in_id"),
        (("model_policy", "top_family"), "sol", "must differ"),
        (("schema",), 2, "'schema'"),
        (("schema",), True, "'schema'"),
        (("cli",), "claude", "must not be 'claude'"),
        (("cli",), "Codex", "'cli' must match"),
        (("executable",), "codex; rm", "'executable'"),
        (("wrapper",), "other.py", "'wrapper'"),
        (("headless",), {}, "'headless' is not allowed"),
        (("codex",), KeyError, "'codex' is required"),
        (("model_policy", "degraded_cache_ttl_sec"), 50000, "degraded_cache_ttl_sec"),
        (("model_policy", "cache_ttl_sec"), 59, "cache_ttl_sec"),
        (("model_policy", "catalog_kind"), "yaml", "catalog_kind"),
        (("model_policy", "catalog_commands"), [], "catalog_commands"),
        (("model_policy", "family"), "Sol!", "model_policy.family"),
        (("display_name",), "Codex gpt-5 CLI", "names a model version"),
        (("codex", "config_defaults", "sandbox_mode"), "x", "refused"),
        (("codex", "config_defaults", "approval_policy"), "x", "refused"),
        (("codex", "config_defaults", "model"), "a b", "value must match"),
        (("codex", "default_sandbox"), "yolo", "default_sandbox"),
    ],
)
def test_load_profile_with_invalid_value_raises_naming_file_and_key(
    tmp_path: Path, path: Sequence[str], value: object, fragment: str
) -> None:
    # Arrange
    data = profile_data("codex-system")
    _mutate(data, path, value)
    target = write_profile(tmp_path, "codex-system", data)

    # Act
    with pytest.raises(mr.ProfileError) as excinfo:
        mr.load_profile(target)

    # Assert
    assert target.as_posix() in str(excinfo.value)
    assert fragment in str(excinfo.value)


@pytest.mark.parametrize(
    ("command", "fragment"),
    [
        (
            {"source": "live", "argv": ["agy2", "models"], "timeout_sec": 5},
            "executable",
        ),
        ({"source": "live", "argv": ["codex", "a b"], "timeout_sec": 5}, "argv"),
        ({"source": "live", "argv": [], "timeout_sec": 5}, "must not be empty"),
        ({"source": "live", "argv": ["codex"], "timeout_sec": 121}, "timeout_sec"),
        ({"source": "cache", "argv": ["codex"], "timeout_sec": 5}, "source"),
        ({"source": "live", "argv": ["codex"], "timeout": 5}, "not a known key"),
    ],
)
def test_load_profile_with_bad_catalog_command_raises(
    tmp_path: Path, command: dict[str, Any], fragment: str
) -> None:
    # Arrange
    data = profile_data("codex-system")
    data["model_policy"]["catalog_commands"] = [command]
    target = write_profile(tmp_path, "codex-system", data)

    # Act / Assert
    with pytest.raises(mr.ProfileError, match=fragment):
        mr.load_profile(target)


def test_load_profile_with_duplicate_sources_raises(tmp_path: Path) -> None:
    # Arrange
    data = profile_data("codex-system")
    first = data["model_policy"]["catalog_commands"][0]
    data["model_policy"]["catalog_commands"] = [first, first]
    target = write_profile(tmp_path, "codex-system", data)

    # Act / Assert
    with pytest.raises(mr.ProfileError, match="unique"):
        mr.load_profile(target)


def test_load_profile_with_headless_flag_not_a_flag_raises(tmp_path: Path) -> None:
    # Arrange
    data = profile_data("antigravity-system")
    data["headless"]["model_flag"] = "model"
    target = write_profile(tmp_path, "antigravity-system", data)

    # Act / Assert
    with pytest.raises(mr.ProfileError, match="headless.model_flag"):
        mr.load_profile(target)


def test_load_profile_without_optional_headless_keys_disables_them(
    tmp_path: Path,
) -> None:
    # Arrange
    data = profile_data("antigravity-system")
    for key in ("settings_flag", "read_only_deny_rules", "add_dir_flag"):
        del data["headless"][key]
    target = write_profile(tmp_path, "antigravity-system", data)

    # Act
    profile = mr.load_profile(target)

    # Assert
    assert profile.headless.settings_flag is None
    assert profile.headless.read_only_deny_rules == ()
    assert profile.headless.add_dir_flag is None
    assert profile.headless.read_only_args == ("--mode", "plan")


@pytest.mark.parametrize(
    ("changes", "fragment"),
    [
        ({"settings_flag": KeyError}, "go together"),
        ({"read_only_deny_rules": KeyError}, "go together"),
        ({"settings_flag": None}, "go together"),
        ({"read_only_args": None}, "needs a non-null headless.read_only_args"),
        ({"read_only_deny_rules": []}, "must be a list of 1-16 rules"),
        ({"read_only_deny_rules": "write_file(*)"}, "must be a list"),
        ({"read_only_deny_rules": ["write_file"]}, "items must match"),
        ({"read_only_deny_rules": ["Write_File(*)"]}, "items must match"),
        ({"read_only_deny_rules": ["write_file(/etc/*)"]}, "items must match"),
        ({"read_only_deny_rules": [7]}, "items must match"),
        ({"settings_flag": "settings"}, "headless.settings_flag"),
        ({"add_dir_flag": "add-dir"}, "headless.add_dir_flag"),
    ],
)
def test_load_profile_with_invalid_optional_headless_keys_raises(
    tmp_path: Path, changes: dict[str, object], fragment: str
) -> None:
    # Arrange
    data = profile_data("antigravity-system")
    for key, value in changes.items():
        _mutate(data, ("headless", key), value)
    target = write_profile(tmp_path, "antigravity-system", data)

    # Act / Assert
    with pytest.raises(mr.ProfileError, match=re.escape(fragment)):
        mr.load_profile(target)


@pytest.mark.parametrize(
    "text", ["", "not json", "[]", '{"cli": "codex", "cli": "codex"}']
)
def test_load_profile_with_malformed_file_raises(tmp_path: Path, text: str) -> None:
    # Arrange
    target = tmp_path / "cli.json"
    target.write_text(text, encoding="utf-8")

    # Act / Assert
    with pytest.raises(mr.ProfileError):
        mr.load_profile(target)


# --- discovery -----------------------------------------------------------------


def test_discover_profiles_with_missing_skills_dir_returns_nothing(
    tmp_path: Path,
) -> None:
    # Act
    valid, errors = mr.discover_profiles(tmp_path)

    # Assert
    assert valid == []
    assert errors == []


def test_discover_profiles_with_claude_as_file_does_not_raise(tmp_path: Path) -> None:
    # Arrange
    (tmp_path / ".claude").write_text("not a directory", encoding="utf-8")

    # Act
    valid, _ = mr.discover_profiles(tmp_path)

    # Assert
    assert valid == []


def test_discover_profiles_with_duplicate_cli_id_rejects_both(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "codex-system")
    write_profile(tmp_path, "codex-copy", profile_data("codex-system"))
    install_profile(tmp_path, "antigravity-system")

    # Act
    valid, errors = mr.discover_profiles(tmp_path)

    # Assert
    assert [p.cli for p in valid] == ["antigravity"]
    assert len(errors) == 2
    assert all("more than one profile" in error for error in errors)


def test_find_profile_with_absent_cli_raises_not_found(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "antigravity-system")

    # Act / Assert
    with pytest.raises(mr.ProfileNotFoundError):
        mr.find_profile(tmp_path, "codex")


def test_find_profile_with_invalid_owned_profile_raises_profile_error(
    tmp_path: Path,
) -> None:
    # Arrange
    data = profile_data("codex-system")
    data["model_policy"]["effort"] = "X"
    write_profile(tmp_path, "codex-system", data)
    install_profile(tmp_path, "antigravity-system")

    # Act
    with pytest.raises(mr.ProfileError) as excinfo:
        mr.find_profile(tmp_path, "codex")

    # Assert
    assert not isinstance(excinfo.value, mr.ProfileNotFoundError)
    assert "model_policy.effort" in str(excinfo.value)
    assert mr.find_profile(tmp_path, "antigravity").cli == "antigravity"


def test_find_profile_with_unreadable_profile_raises_profile_error(
    tmp_path: Path,
) -> None:
    # Arrange
    target = tmp_path / ".claude" / "skills" / "codex-system" / "cli.json"
    target.parent.mkdir(parents=True)
    target.write_text("{broken", encoding="utf-8")

    # Act / Assert
    with pytest.raises(mr.ProfileError, match="unreadable profile"):
        mr.find_profile(tmp_path, "codex")


# --- id parsing ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("model_id", "effort_in_id", "expected"),
    [
        ("gpt-6.2-sol", False, ((6, 2), "sol", None)),
        ("gpt-4-5-sol", False, ((4, 5), "sol", None)),
        ("GPT-6.2-Sol", False, ((6, 2), "sol", None)),
        ("gpt-6-sol-mini", False, ((6,), "sol-mini", None)),
        ("gemini-4-neon-high", True, ((4,), "neon", "high")),
        ("gemini-4-neon-high", False, ((4,), "neon-high", None)),
        ("gemini-4-neon", True, ((4,), "neon", None)),
        ("gpt-6.2", False, None),
        ("codex-auto-review", False, None),
        ("gemini-pro-orchestrator-neon", True, None),
        ("claude-opus-5-5-high", True, None),
        ("gpt-6.2-sol;touch", False, None),
        ("-gpt-6-sol", False, None),
        ("a" * 129 + "-1-sol", False, None),
    ],
)
def test_parse_model_id_with_sample_ids_returns_expected(
    model_id: str, effort_in_id: bool, expected: object
) -> None:
    # Act / Assert
    assert mr.parse_model_id(model_id, effort_in_id) == expected


@pytest.mark.parametrize(
    ("older", "newer"),
    [("gpt-5.9-sol", "gpt-5.10-sol"), ("gpt-9.9-sol", "gpt-10-sol")],
)
def test_newest_in_family_with_multi_digit_versions_compares_numerically(
    older: str, newer: str
) -> None:
    # Arrange
    models = mr.parse_catalog(
        "codex-json", codex_json((older, ["high"]), (newer, ["high"])), False
    )

    # Act
    newest = mr.newest_in_family(models, "sol")

    # Assert
    assert [m.model_id for m in newest] == [newer]


# --- catalog parsing -------------------------------------------------------------


def test_parse_catalog_with_codex_fixture_skips_hidden_and_malformed() -> None:
    # Act
    models = mr.parse_catalog("codex-json", CODEX_CATALOG, False)

    # Assert
    assert [m.model_id for m in models] == [
        "gpt-6.1-sol",
        "gpt-6.2-sol",
        "gpt-6.2-astra",
        "gpt-6.2-terra",
    ]
    assert models[1].efforts == ("low", "medium", "high", "xhigh")


def test_parse_catalog_with_agy_fixture_embeds_effort_and_drops_others() -> None:
    # Act
    models = mr.parse_catalog("agy-lines", AGY_CATALOG, True)

    # Assert
    assert {m.family for m in models} == {"neon", "carbon", "hydrogen"}
    assert not any(m.model_id.startswith("claude") for m in models)
    high = next(m for m in models if m.model_id == "gemini-4-neon-high")
    assert high.efforts == ("high",)
    assert high.version == (4,)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "not json",
        "[]",
        json.dumps({"models": "oops"}),
        json.dumps({"models": [1, None, {"slug": 5}, {"visibility": "list"}]}),
    ],
)
def test_parse_catalog_with_malformed_codex_text_returns_empty(text: str) -> None:
    # Act / Assert
    assert mr.parse_catalog("codex-json", text, False) == ()


@pytest.mark.parametrize(
    "hostile",
    ["gpt-6.2-sol;touch pwned", "gpt-6.2-sol$(id)", "gpt-6.2-sol`id`", "../6-sol"],
)
def test_parse_catalog_with_hostile_id_rejects_entry(hostile: str) -> None:
    # Act
    codex_models = mr.parse_catalog(
        "codex-json", codex_json((hostile, ["high"])), False
    )
    agy_models = mr.parse_catalog("agy-lines", f"{hostile}\tlabel\n", True)

    # Assert
    assert codex_models == ()
    assert agy_models == ()


def test_parse_catalog_with_bad_efforts_keeps_only_valid_ones() -> None:
    # Arrange
    text = json.dumps(
        {
            "models": [
                {
                    "slug": "gpt-6-sol",
                    "supported_reasoning_levels": [
                        {"effort": "high"},
                        {"effort": "X; rm"},
                        {"effort": 3},
                        "low",
                        {"effort": "high"},
                    ],
                }
            ]
        }
    )

    # Act
    models = mr.parse_catalog("codex-json", text, False)

    # Assert
    assert models[0].efforts == ("high",)


def test_parse_catalog_with_more_than_500_entries_reads_only_the_first_500() -> None:
    # Arrange
    lines = [f"gemini-{i}-neon-high\tlabel" for i in range(1, 601)]

    # Act
    models = mr.parse_catalog("agy-lines", "\n".join(lines), True)

    # Assert
    assert len(models) == 500
    assert mr.newest_in_family(models, "neon")[0].version == (500,)


def test_parse_catalog_with_unknown_kind_raises_catalog_error() -> None:
    # Act / Assert
    with pytest.raises(mr.CatalogError):
        mr.parse_catalog("yaml", "", False)


# --- selection -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("requested", "supported", "expected"),
    [
        ("xhigh", ("low", "medium", "xhigh"), "xhigh"),
        ("xhigh", ("low", "medium", "high"), "high"),
        ("medium", ("low", "high"), "low"),
        ("low", ("high", "xhigh"), "high"),
        ("unknown", ("low", "max"), "max"),
        ("high", (), "high"),
        ("high", ("turbo", "eco"), "turbo"),
        ("ultra", ("low", "turbo", "max"), "max"),
    ],
)
def test_clamp_effort_with_unsupported_request_follows_rule(
    requested: str, supported: tuple[str, ...], expected: str
) -> None:
    # Act / Assert
    assert mr.clamp_effort(requested, supported) == expected


def test_select_model_with_codex_catalog_clamps_effort_of_first_candidate() -> None:
    # Arrange
    models = mr.parse_catalog(
        "codex-json", codex_json(("gpt-7-astra", ["low", "medium", "high"])), False
    )

    # Act
    selected = mr.select_model(models, "astra", "xhigh", False)

    # Assert
    assert selected is not None
    assert (selected[0].model_id, selected[1]) == ("gpt-7-astra", "high")


def test_select_model_with_agy_catalog_picks_the_effort_variant() -> None:
    # Arrange
    models = mr.parse_catalog("agy-lines", AGY_CATALOG, True)

    # Act
    neon = mr.select_model(models, "neon", "high", True)
    carbon = mr.select_model(models, "carbon", "xhigh", True)

    # Assert
    assert neon is not None and carbon is not None
    assert (neon[0].model_id, neon[1]) == ("gemini-4-neon-high", "high")
    assert (carbon[0].model_id, carbon[1]) == ("gemini-4-carbon-high", "high")


def test_select_model_with_newer_version_prefers_version_over_effort_match() -> None:
    # Arrange
    models = mr.parse_catalog(
        "agy-lines", "gemini-4-neon-high\nfoo-5-neon-medium\nfoo-5-neon-xhigh\n", True
    )

    # Act
    selected = mr.select_model(models, "neon", "high", True)

    # Assert
    assert selected is not None
    assert (selected[0].model_id, selected[1]) == ("foo-5-neon-medium", "medium")


def test_select_model_with_absent_family_returns_none() -> None:
    # Arrange
    models = mr.parse_catalog("codex-json", CODEX_NO_ASTRA, False)

    # Act / Assert
    assert mr.select_model(models, "astra", "xhigh", False) is None


# --- run_catalog_command -----------------------------------------------------------


def test_run_catalog_command_with_missing_executable_raises_cli_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setattr(mr.shutil, "which", lambda _name: None)

    # Act / Assert
    with pytest.raises(mr.CliMissingError, match="codex not installed"):
        mr.run_catalog_command(["codex", "debug", "models"], 1)


def test_run_catalog_command_with_successful_command_returns_stdout() -> None:
    # Act
    output = mr.run_catalog_command([sys.executable, "-c", "print('ok')"], 10)

    # Assert
    assert output == "ok\n"


def test_run_catalog_command_with_nonzero_exit_raises_catalog_error() -> None:
    # Act / Assert
    with pytest.raises(mr.CatalogError, match="exited 4"):
        mr.run_catalog_command([sys.executable, "-c", "raise SystemExit(4)"], 10)


def test_run_catalog_command_with_timeout_raises_catalog_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    def time_out(*args: object, **kwargs: object) -> None:
        raise subprocess.TimeoutExpired(cmd="x", timeout=1)

    monkeypatch.setattr(mr.subprocess, "run", time_out)

    # Act / Assert
    with pytest.raises(mr.CatalogError, match="timed out"):
        mr.run_catalog_command([sys.executable, "-c", "pass"], 1)


def test_run_catalog_command_with_closed_stdin_does_not_wait_for_input() -> None:
    # Act
    output = mr.run_catalog_command(
        [sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))"], 10
    )

    # Assert
    assert output == "''\n"


# --- load_catalog and the cache ------------------------------------------------------


def test_load_catalog_with_live_success_writes_cache(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})

    # Act
    catalog, cache_file = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert catalog.source == "live"
    assert catalog.fetched_at == NOW
    assert catalog.error is None
    assert cache_file == ".claude/logs/model-cache/codex.json"
    cached = json.loads((tmp_path / cache_file).read_text(encoding="utf-8"))
    assert cached["format"] == 1
    assert cached["source"] == "live"
    assert cached["fetched_at"] == NOW.isoformat()
    assert calls == [CODEX_LIVE]


def test_load_catalog_with_fresh_cache_does_not_run_a_command(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Act
    catalog, cache_file = mr.load_catalog(
        profile, tmp_path, NOW + timedelta(hours=11), runner=runner
    )

    # Assert
    assert catalog.source == "cache"
    assert catalog.fetched_at == NOW
    assert cache_file is None
    assert calls == [CODEX_LIVE]


def test_load_catalog_with_expired_cache_refetches(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Act
    catalog, _ = mr.load_catalog(
        profile, tmp_path, NOW + timedelta(seconds=43200), runner=runner
    )

    # Assert
    assert catalog.source == "live"
    assert calls == [CODEX_LIVE, CODEX_LIVE]


def test_load_catalog_with_cache_from_the_future_refetches(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Act
    mr.load_catalog(profile, tmp_path, NOW - timedelta(seconds=1), runner=runner)

    # Assert
    assert len(calls) == 2


def test_load_catalog_with_refresh_bypasses_fresh_cache(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Act
    catalog, _ = mr.load_catalog(profile, tmp_path, NOW, refresh=True, runner=runner)

    # Assert
    assert catalog.source == "live"
    assert len(calls) == 2


def test_load_catalog_with_live_failure_falls_back_to_bundled(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_BUNDLED: CODEX_CATALOG})

    # Act
    catalog, cache_file = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert catalog.source == "bundled"
    assert catalog.error == f"{CODEX_LIVE} exited 1"
    assert cache_file is not None
    assert calls == [CODEX_LIVE, CODEX_BUNDLED]


def test_load_catalog_with_bundled_cache_expires_at_degraded_ttl(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_BUNDLED: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Act
    fresh, _ = mr.load_catalog(
        profile, tmp_path, NOW + timedelta(seconds=599), runner=runner
    )
    expired, _ = mr.load_catalog(
        profile, tmp_path, NOW + timedelta(seconds=600), runner=runner
    )

    # Assert
    assert fresh.source == "cache"
    assert expired.source == "bundled"
    assert calls.count(CODEX_LIVE) == 2


def test_load_catalog_with_unparseable_live_output_tries_bundled(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: "garbage", CODEX_BUNDLED: CODEX_CATALOG})

    # Act
    catalog, _ = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert catalog.source == "bundled"
    assert catalog.error == "live catalog unparseable"


def test_load_catalog_with_missing_cli_stops_without_bundled_attempt(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: mr.CliMissingError("codex not installed")})

    # Act
    catalog, cache_file = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert catalog.source == "none"
    assert catalog.models == ()
    assert catalog.error == "codex not installed"
    assert cache_file is None
    assert calls == [CODEX_LIVE]


def test_load_catalog_with_failure_and_old_cache_returns_stale_cache(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    ok_runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=ok_runner)
    failing, _ = fake_runner({})

    # Act
    catalog, cache_file = mr.load_catalog(
        profile, tmp_path, NOW + timedelta(days=30), runner=failing
    )

    # Assert
    assert catalog.source == "stale-cache"
    assert catalog.fetched_at == NOW
    assert CODEX_LIVE in (catalog.error or "")
    assert cache_file is None


def test_load_catalog_with_failure_does_not_write_cache(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    failing, calls = fake_runner({})

    # Act
    mr.load_catalog(profile, tmp_path, NOW, runner=failing)
    mr.load_catalog(profile, tmp_path, NOW, runner=failing)

    # Assert
    assert not (tmp_path / ".claude" / "logs" / "model-cache").exists()
    assert len(calls) == 4


def test_load_catalog_with_unwritable_cache_dir_warns_without_raising(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    (tmp_path / ".claude" / "logs").write_text("not a directory", encoding="utf-8")
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})

    # Act
    catalog, cache_file = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert catalog.source == "live"
    assert cache_file is None
    assert len(catalog.warnings) == 1
    assert catalog.warnings[0].startswith("model cache not written: ")


def test_load_catalog_with_atomic_write_leaves_no_temp_files(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})

    # Act
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)
    mr.load_catalog(profile, tmp_path, NOW, refresh=True, runner=runner)

    # Assert
    cache_dir = tmp_path / ".claude" / "logs" / "model-cache"
    assert sorted(p.name for p in cache_dir.iterdir()) == ["codex.json"]


def test_load_catalog_with_failed_replace_removes_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})

    def refuse(src: str, dst: object) -> None:
        raise PermissionError("denied")

    monkeypatch.setattr(mr.os, "replace", refuse)

    # Act
    catalog, cache_file = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    cache_dir = tmp_path / ".claude" / "logs" / "model-cache"
    assert cache_file is None
    assert list(cache_dir.iterdir()) == []
    assert "denied" in catalog.warnings[0]


@pytest.mark.parametrize(
    "mutation",
    [
        {"format": 2},
        {"cli": "antigravity"},
        {"source": "cache"},
        {"fetched_at": "yesterday"},
        {"models": [{"id": "gpt-6.2-sol; touch pwned", "efforts": ["high"]}]},
        {"models": "oops"},
    ],
)
def test_load_catalog_with_tampered_cache_ignores_it(
    tmp_path: Path, mutation: dict[str, object]
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    _, cache_file = mr.load_catalog(profile, tmp_path, NOW, runner=runner)
    path = tmp_path / str(cache_file)
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**data, **mutation}), encoding="utf-8")

    # Act
    catalog, _ = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert catalog.source == "live"
    assert len(calls) == 2


def test_load_catalog_with_cached_bad_effort_drops_only_that_effort(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    cache = tmp_path / ".claude" / "logs" / "model-cache" / "codex.json"
    cache.parent.mkdir(parents=True)
    cache.write_text(
        json.dumps(
            {
                "format": 1,
                "cli": "codex",
                "source": "live",
                "fetched_at": NOW.isoformat(),
                "executable": mr.identity_to_json(FIXED_IDENTITY),
                "models": [{"id": "gpt-6.2-sol", "efforts": ["high", "$(id)"]}],
            }
        ),
        encoding="utf-8",
    )
    runner, calls = fake_runner({})

    # Act
    catalog, _ = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert catalog.source == "cache"
    assert catalog.models[0].efforts == ("high",)
    assert calls == []


def test_load_catalog_with_naive_now_treats_it_as_utc(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Act
    catalog, _ = mr.load_catalog(
        profile, tmp_path, datetime(2026, 12, 2, 10, 30), runner=runner
    )

    # Assert
    assert catalog.source == "cache"
    assert calls == [CODEX_LIVE]


# --- resolve_model -----------------------------------------------------------------


def test_resolve_model_with_codex_default_returns_newest_sol(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert result.model == "gpt-6.2-sol"
    assert result.family == "sol"
    assert result.effort == "xhigh"
    assert result.model_source == "resolved"
    assert result.catalog_source == "live"
    assert result.cache_file == ".claude/logs/model-cache/codex.json"
    assert result.warnings == ()
    assert result.error is None


def test_resolve_model_with_top_returns_top_family(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW, top=True, catalog_text=CODEX_CATALOG
    )

    # Assert
    assert (result.model, result.family, result.effort) == (
        "gpt-6.2-astra",
        "astra",
        "xhigh",
    )
    assert result.catalog_source == "file"
    assert result.cache_file is None


def test_resolve_model_with_top_absent_falls_back_to_default_family(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW, top=True, catalog_text=CODEX_NO_ASTRA
    )

    # Assert
    assert result.model == "gpt-6.2-sol"
    assert result.family == "sol"
    assert result.model_source == "resolved"
    assert result.warnings == (
        "top family 'astra' is not in the codex catalog; using 'sol'",
    )


def test_resolve_model_with_unknown_explicit_family_sets_error(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW, family="nope", catalog_text=CODEX_CATALOG
    )

    # Assert
    assert result.model is None
    assert result.error == (
        "family 'nope' not found in the codex model catalog (source: file)"
    )


def test_resolve_model_with_explicit_family_and_no_catalog_sets_error(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    failing, _ = fake_runner({})

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, family="sol", runner=failing)

    # Assert
    assert result.error is not None
    assert "(source: none)" in result.error


def test_resolve_model_with_catalog_unavailable_uses_cli_default(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    failing, _ = fake_runner({})

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, runner=failing)

    # Assert
    assert result.model is None
    assert result.model_source == "cli-default"
    assert result.catalog_source == "none"
    assert result.effort == "xhigh"
    assert result.error is None
    assert result.warnings == (
        f"model catalog unavailable ({CODEX_LIVE} exited 1; {CODEX_BUNDLED} exited 1); "
        "running with the codex CLI's default model",
    )


def test_resolve_model_with_top_and_no_catalog_uses_cli_default(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    failing, _ = fake_runner({})

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, top=True, runner=failing)

    # Assert
    assert result.model is None
    assert result.family == "astra"
    assert result.model_source == "cli-default"
    assert result.error is None


def test_resolve_model_with_default_family_absent_warns_and_uses_cli_default(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    text = codex_json(("gpt-6-luna", ["low"]))

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, catalog_text=text)

    # Assert
    assert result.model is None
    assert result.model_source == "cli-default"
    assert result.warnings == (
        "no 'sol' model in the codex catalog; running with the codex CLI's default model",
    )


def test_resolve_model_with_stale_cache_resolves_and_warns(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    ok_runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=ok_runner)
    failing, _ = fake_runner({})

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW + timedelta(days=2), runner=failing
    )

    # Assert
    assert result.model == "gpt-6.2-sol"
    assert result.catalog_source == "stale-cache"
    assert result.cache_file is None
    assert result.warnings[0].startswith("model catalog unavailable (")
    assert result.warnings[0].endswith(f"using cached catalog from {NOW.isoformat()}")


def test_resolve_model_with_stale_cache_satisfies_explicit_family(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    ok_runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=ok_runner)
    failing, _ = fake_runner({})

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW + timedelta(days=2), family="astra", runner=failing
    )

    # Assert
    assert result.model == "gpt-6.2-astra"
    assert result.error is None


def test_resolve_model_with_effort_override_clamps_and_warns(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    text = codex_json(("gpt-6-sol", ["low", "medium", "high"]))

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, effort="max", catalog_text=text)

    # Assert
    assert result.effort == "high"
    assert result.warnings == ("effort 'max' not offered by gpt-6-sol; using 'high'",)


@pytest.mark.parametrize(
    ("top", "expected_model", "expected_family"),
    [(False, "gemini-4-neon-high", "neon"), (True, "gemini-4-carbon-high", "carbon")],
)
def test_resolve_model_with_agy_catalog_picks_family_at_effort(
    tmp_path: Path, top: bool, expected_model: str, expected_family: str
) -> None:
    # Arrange
    profile = agy_profile(tmp_path)
    runner, calls = fake_runner({AGY_LIVE: AGY_CATALOG})

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, top=top, runner=runner)

    # Assert
    assert result.model == expected_model
    assert result.family == expected_family
    assert result.effort == "high"
    assert result.warnings == ()
    assert calls == [AGY_LIVE]


def test_resolve_model_with_agy_catalog_unavailable_drops_effort(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = agy_profile(tmp_path)
    failing, _ = fake_runner({AGY_LIVE: mr.CliMissingError("agy not installed")})

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, runner=failing)

    # Assert
    assert result.model is None
    assert result.effort is None
    assert result.model_source == "cli-default"
    assert result.warnings == (
        "model catalog unavailable (agy not installed); "
        "running with the antigravity CLI's default model",
        "effort 'high' not applied: no model id resolved",
    )


def test_resolve_model_with_cache_write_failure_carries_the_warning(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = agy_profile(tmp_path)
    (tmp_path / ".claude" / "logs").write_text("not a directory", encoding="utf-8")
    runner, _ = fake_runner({AGY_LIVE: AGY_CATALOG})

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert result.model == "gemini-4-neon-high"
    assert result.cache_file is None
    assert result.warnings[0].startswith("model cache not written: ")


# --- CLI ------------------------------------------------------------------------------


def test_cli_with_catalog_file_reports_resolution(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "codex-system")
    shutil.copyfile(FIXTURES / "codex_models.json", tmp_path / "catalog.json")

    # Act
    code, payload = run_cli(
        tmp_path, "--cli", "codex", "--catalog-file", "catalog.json"
    )

    # Assert
    assert code == 0
    assert payload == {
        "ok": True,
        "cli": "codex",
        "model": "gpt-6.2-sol",
        "family": "sol",
        "effort": "xhigh",
        "model_source": "resolved",
        "catalog_source": "file",
        "catalog_error": None,
        "cache_file": None,
        "cli_version": None,
        "latest_cli_version": None,
        "warnings": [],
        "artifacts": [],
        "error": None,
    }
    assert not (tmp_path / ".claude" / "logs").exists()


def test_cli_with_fake_codex_writes_cache_then_hits_it(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "codex-system")
    env = fake_cli_env(tmp_path, "codex", FIXTURES / "codex_models.json")
    now = "2026-12-02T10:00:00+00:00"

    # Act
    first_code, first = run_cli(tmp_path, "--cli", "codex", "--now", now, env=env)
    second_code, second = run_cli(tmp_path, "--cli", "codex", "--now", now, env=env)

    # Assert
    assert (first_code, second_code) == (0, 0)
    assert first["catalog_source"] == "live"
    assert first["artifacts"] == [".claude/logs/model-cache/codex.json"]
    assert second["catalog_source"] == "cache"
    assert second["artifacts"] == []
    assert second["model"] == "gpt-6.2-sol"
    calls = (tmp_path / "codex.calls").read_text(encoding="utf-8").splitlines()
    assert calls == ["debug models"]


def test_cli_with_now_past_ttl_refetches(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "antigravity-system")
    env = fake_cli_env(tmp_path, "agy", FIXTURES / "agy_models.txt")
    run_cli(tmp_path, "--cli", "antigravity", "--now", "2026-12-02T10:00:00", env=env)

    # Act
    code, payload = run_cli(
        tmp_path, "--cli", "antigravity", "--now", "2026-12-02T22:00:00", env=env
    )

    # Assert
    assert code == 0
    assert payload["catalog_source"] == "live"
    assert payload["model"] == "gemini-4-neon-high"


@pytest.mark.parametrize("value", ["2026-12-02T10:00:00Z", "2026-12-02T10:00:00z"])
def test_parse_now_with_zulu_suffix_returns_utc(value: str) -> None:
    """Python 3.10's fromisoformat rejects "Z"; the resolver must not need 3.11."""
    # Act
    moment, error = mr.parse_now(value)

    # Assert
    assert error is None
    assert moment == NOW


@pytest.mark.parametrize(
    "args",
    [
        ["--cli", "codex", "--family", "sol", "--top"],
        [],
        ["--cli", "codex", "--check-profiles"],
        ["--cli", "codex", "--family", "Sol!"],
        ["--cli", "codex", "--effort", "HIGH"],
        ["--cli", "codex", "--now", "yesterday"],
        ["--cli", "codex", "--catalog-file", "missing.json"],
        ["--cli", "Codex"],
    ],
)
def test_cli_with_bad_args_exits_one(tmp_path: Path, args: list[str]) -> None:
    # Arrange
    install_profile(tmp_path, "codex-system")

    # Act
    code, payload = run_cli(tmp_path, *args)

    # Assert
    assert code == 1
    assert payload["ok"] is False
    assert payload["error"]


def test_cli_with_unparseable_catalog_file_exits_one(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "codex-system")
    (tmp_path / "catalog.json").write_text("{}", encoding="utf-8")

    # Act
    code, payload = run_cli(
        tmp_path, "--cli", "codex", "--catalog-file", "catalog.json"
    )

    # Assert
    assert code == 1
    assert "no valid codex-json model entries" in payload["error"]


def test_cli_with_unknown_cli_exits_two(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "codex-system")

    # Act
    code, payload = run_cli(tmp_path, "--cli", "antigravity")

    # Assert
    assert code == 2
    assert payload["ok"] is False
    assert '"cli": "antigravity"' in payload["error"]


def test_cli_with_unresolvable_explicit_family_exits_three(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "codex-system")
    shutil.copyfile(FIXTURES / "codex_models.json", tmp_path / "catalog.json")

    # Act
    code, payload = run_cli(
        tmp_path, "--cli", "codex", "--family", "nope", "--catalog-file", "catalog.json"
    )

    # Assert
    assert code == 3
    assert payload["ok"] is False
    assert payload["model"] is None
    assert payload["error"].startswith("family 'nope' not found")


def test_cli_check_profiles_with_no_profiles_exits_two(tmp_path: Path) -> None:
    # Act
    code, payload = run_cli(tmp_path, "--check-profiles")

    # Assert
    assert code == 2
    assert payload["ok"] is False
    assert payload["error"] == "no CLI plug-in profiles found under .claude/skills/"


def test_cli_check_profiles_with_invalid_profile_exits_two(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "codex-system")
    data = profile_data("antigravity-system")
    data["headless"]["unknown"] = 1
    write_profile(tmp_path, "antigravity-system", data)

    # Act
    code, payload = run_cli(tmp_path, "--check-profiles")

    # Assert
    assert code == 2
    assert [p["cli"] for p in payload["profiles"]] == ["codex"]
    assert payload["profiles"][0]["path"] == ".claude/skills/codex-system/cli.json"
    assert len(payload["errors"]) == 1
    assert "headless.unknown" in payload["errors"][0]


# --- executable identity: a changed CLI invalidates the cache -----------------------


def _cache_record(root: Path, cli: str = "codex") -> dict[str, Any]:
    path = root / ".claude" / "logs" / "model-cache" / f"{cli}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _rewrite_cache(root: Path, record: dict[str, Any], cli: str = "codex") -> None:
    path = root / ".claude" / "logs" / "model-cache" / f"{cli}.json"
    path.write_text(json.dumps(record), encoding="utf-8")


def test_load_catalog_with_live_success_records_the_executable_identity(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})

    # Act
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    record = _cache_record(tmp_path)
    assert record["executable"] == {
        "path": "/opt/fake/bin/codex",
        "size": 100,
        "mtime_ns": 1,
        "ctime_ns": 2,
        "inode": 3,
    }
    assert record["cli_version"] is None
    assert record["latest_cli_version"] is None


def test_load_catalog_with_unchanged_identity_hits_the_cache(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Act
    catalog, cache_file = mr.load_catalog(
        profile, tmp_path, NOW + timedelta(hours=1), runner=runner
    )

    # Assert
    assert catalog.source == "cache"
    assert cache_file is None
    assert calls == [CODEX_LIVE]


def test_load_catalog_with_changed_identity_refetches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)
    monkeypatch.setattr(mr, "executable_identity", lambda _name: OTHER_IDENTITY)

    # Act
    catalog, cache_file = mr.load_catalog(
        profile, tmp_path, NOW + timedelta(minutes=1), runner=runner
    )

    # Assert
    assert catalog.source == "live"
    assert cache_file is not None
    assert calls == [CODEX_LIVE, CODEX_LIVE]
    assert _cache_record(tmp_path)["executable"]["size"] == 120


def test_load_catalog_with_executable_gone_from_path_refetches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)
    monkeypatch.setattr(mr, "executable_identity", lambda _name: None)
    missing, calls = fake_runner(
        {CODEX_LIVE: mr.CliMissingError("codex not installed")}
    )

    # Act
    catalog, _ = mr.load_catalog(profile, tmp_path, NOW, runner=missing)

    # Assert
    assert catalog.source == "stale-cache"
    assert catalog.executable_changed is True
    assert calls == [CODEX_LIVE]


@pytest.mark.parametrize(
    "identity",
    [
        KeyError,
        "codex",
        {"path": "/x", "size": 1, "mtime_ns": 1, "ctime_ns": 1},
        {"path": "/x", "size": True, "mtime_ns": 1, "ctime_ns": 1, "inode": 1},
        {"path": "", "size": 1, "mtime_ns": 1, "ctime_ns": 1, "inode": 1},
    ],
)
def test_load_catalog_with_missing_or_invalid_identity_refetches(
    tmp_path: Path, identity: object
) -> None:
    # Arrange: an old-format record (no "executable") or a tampered one.
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)
    record = _cache_record(tmp_path)
    if identity is KeyError:
        del record["executable"]
    else:
        record["executable"] = identity
    _rewrite_cache(tmp_path, record)

    # Act
    catalog, _ = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert catalog.source == "live"
    assert calls == [CODEX_LIVE, CODEX_LIVE]
    assert _cache_record(tmp_path)["executable"]["path"] == "/opt/fake/bin/codex"


def test_load_catalog_with_null_identity_matches_an_absent_executable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    monkeypatch.setattr(mr, "executable_identity", lambda _name: None)
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Act
    catalog, _ = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert _cache_record(tmp_path)["executable"] is None
    assert catalog.source == "cache"
    assert calls == [CODEX_LIVE]


@pytest.mark.parametrize("change", ["identity", "old-format"])
def test_resolve_model_with_stale_cache_from_another_executable_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    ok_runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=ok_runner)
    if change == "identity":
        monkeypatch.setattr(mr, "executable_identity", lambda _name: OTHER_IDENTITY)
    else:
        record = _cache_record(tmp_path)
        del record["executable"]
        _rewrite_cache(tmp_path, record)
    failing, calls = fake_runner({})

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, runner=failing)

    # Assert
    assert result.model == "gpt-6.2-sol"
    assert result.catalog_source == "stale-cache"
    assert calls == [CODEX_LIVE, CODEX_BUNDLED]
    assert len(result.warnings) == 1
    assert result.warnings[0].startswith("model catalog unavailable (")
    assert (
        f"using cached catalog from {NOW.isoformat()}, which was not read from "
        in (result.warnings[0])
    )
    assert "the codex executable now on PATH" in result.warnings[0]


def test_resolve_model_with_stale_cache_from_same_executable_keeps_old_wording(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    ok_runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    mr.load_catalog(profile, tmp_path, NOW, runner=ok_runner)
    failing, _ = fake_runner({})

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW + timedelta(days=1), runner=failing
    )

    # Assert
    assert result.warnings[0].endswith(f"using cached catalog from {NOW.isoformat()}")


def test_executable_identity_with_real_file_changes_when_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    target = bin_dir / "toolx"
    target.write_text("#!/bin/sh\necho one\n", encoding="utf-8")
    target.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    before = REAL_EXECUTABLE_IDENTITY("toolx")

    # Act: replace it the way an installer does (a new file renamed over it).
    replacement = bin_dir / "toolx.new"
    replacement.write_text("#!/bin/sh\necho two\n", encoding="utf-8")
    replacement.chmod(0o755)
    os.replace(replacement, target)
    after = REAL_EXECUTABLE_IDENTITY("toolx")

    # Assert
    assert before is not None and after is not None
    assert before.path == after.path == os.path.realpath(target)
    assert before != after
    assert REAL_EXECUTABLE_IDENTITY("toolx") == after
    assert REAL_EXECUTABLE_IDENTITY("no-such-tool-here") is None


def test_executable_identity_with_symlink_stats_the_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange: npm installs `bin/codex` as a symlink to the package's script.
    real_dir = tmp_path / "pkg"
    real_dir.mkdir()
    script = real_dir / "cli.js"
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    script.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "toolx").symlink_to(script)
    monkeypatch.setenv("PATH", str(bin_dir))

    # Act
    identity = REAL_EXECUTABLE_IDENTITY("toolx")

    # Assert
    assert identity is not None
    assert identity.path == os.path.realpath(script)
    assert identity.size == script.stat().st_size


# --- version check: an outdated CLI warns on every resolution ----------------------


def recording_probe(
    *answers: tuple[str | None, str | None],
) -> tuple[Callable[[Any], tuple[str | None, str | None]], list[Any]]:
    """A version probe returning *answers* in turn (the last one repeats)."""
    seen: list[Any] = []

    def probe(check: Any) -> tuple[str | None, str | None]:
        seen.append(check)
        return answers[min(len(seen), len(answers)) - 1]

    return probe, seen


OUTDATED_WARNING = (
    "codex CLI 0.144.6 is older than the latest release 0.172.0; its catalog may "
    "not list the newest models. Update: npm install -g @openai/codex@latest"
)


def test_resolve_model_with_outdated_cli_warns_on_live_and_cached_resolutions(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    probe, seen = recording_probe(("0.144.6", "0.172.0"))

    # Act
    live = mr.resolve_model(profile, tmp_path, NOW, runner=runner, version_probe=probe)
    cached = mr.resolve_model(
        profile, tmp_path, NOW + timedelta(hours=1), runner=runner, version_probe=probe
    )
    top = mr.resolve_model(
        profile, tmp_path, NOW, top=True, runner=runner, version_probe=probe
    )

    # Assert
    assert live.catalog_source == "live"
    assert cached.catalog_source == "cache"
    for result in (live, cached, top):
        assert result.model is not None
        assert result.warnings == (OUTDATED_WARNING,)
        assert (result.cli_version, result.latest_cli_version) == ("0.144.6", "0.172.0")
    assert calls == [CODEX_LIVE]
    assert len(seen) == 1
    record = _cache_record(tmp_path)
    assert (record["cli_version"], record["latest_cli_version"]) == (
        "0.144.6",
        "0.172.0",
    )


def test_resolve_model_with_outdated_cli_record_warns_from_a_stale_cache(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    ok_runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    probe, _ = recording_probe(("0.144.6", "0.172.0"))
    mr.load_catalog(profile, tmp_path, NOW, runner=ok_runner, version_probe=probe)
    failing, _ = fake_runner({})

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW + timedelta(days=2), runner=failing
    )

    # Assert
    assert result.catalog_source == "stale-cache"
    assert OUTDATED_WARNING in result.warnings


def test_resolve_model_with_outdated_record_from_another_executable_does_not_warn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange: the versions on record describe the executable that was replaced.
    profile = codex_profile(tmp_path)
    ok_runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    probe, _ = recording_probe(("0.144.6", "0.172.0"))
    mr.load_catalog(profile, tmp_path, NOW, runner=ok_runner, version_probe=probe)
    monkeypatch.setattr(mr, "executable_identity", lambda _name: OTHER_IDENTITY)
    failing, _ = fake_runner({})

    # Act
    result = mr.resolve_model(profile, tmp_path, NOW, runner=failing)

    # Assert
    assert result.catalog_source == "stale-cache"
    assert OUTDATED_WARNING not in result.warnings
    assert result.cli_version is None


@pytest.mark.parametrize(
    ("installed", "latest"),
    [
        ("0.172.0", "0.172.0"),
        ("0.173.0", "0.172.0"),
        ("0.172", "0.172.0"),
        ("1.0.0", "0.999.999"),
        (None, "0.172.0"),
        ("0.144.6", None),
        (None, None),
    ],
)
def test_resolve_model_with_current_or_unknown_cli_version_does_not_warn(
    tmp_path: Path, installed: str | None, latest: str | None
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    probe, seen = recording_probe((installed, latest))

    # Act
    live = mr.resolve_model(profile, tmp_path, NOW, runner=runner, version_probe=probe)
    cached = mr.resolve_model(
        profile, tmp_path, NOW, runner=runner, version_probe=probe
    )

    # Assert
    assert live.warnings == ()
    assert cached.warnings == ()
    assert cached.catalog_source == "cache"
    assert len(seen) == 1


@pytest.mark.parametrize(
    ("installed", "latest"),
    [("0.9.9", "0.10.0"), ("0.144.6", "0.172.0"), ("1.2", "1.2.1"), ("9", "10.0")],
)
def test_outdated_cli_warning_compares_numerically(
    tmp_path: Path, installed: str, latest: str
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)

    # Act
    warning = mr.outdated_cli_warning(profile, installed, latest)

    # Assert
    assert warning is not None
    assert warning.startswith(f"codex CLI {installed} is older than the latest")


def test_resolve_model_with_hostile_probe_result_ignores_it(tmp_path: Path) -> None:
    # Arrange: even an injected probe's answer is re-validated before use.
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    probe, _ = recording_probe(("0.1.0; rm -rf /", "0.172.0"))

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW, runner=runner, version_probe=probe
    )

    # Assert
    assert result.warnings == ()
    assert _cache_record(tmp_path)["cli_version"] is None


def test_resolve_model_with_failed_version_check_retries_on_the_next_refetch(
    tmp_path: Path,
) -> None:
    # Arrange: the first check fails (recorded as unknown), the next succeeds.
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    probe, seen = recording_probe((None, None), ("0.144.6", "0.172.0"))
    mr.resolve_model(profile, tmp_path, NOW, runner=runner, version_probe=probe)

    # Act
    within_ttl = mr.resolve_model(
        profile, tmp_path, NOW + timedelta(hours=11), runner=runner, version_probe=probe
    )
    after_ttl = mr.resolve_model(
        profile, tmp_path, NOW + timedelta(hours=12), runner=runner, version_probe=probe
    )

    # Assert
    assert within_ttl.catalog_source == "cache"
    assert within_ttl.warnings == ()
    assert after_ttl.catalog_source == "live"
    assert after_ttl.warnings == (OUTDATED_WARNING,)
    assert len(seen) == 2


def test_resolve_model_with_refresh_reruns_the_version_check(tmp_path: Path) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})
    probe, seen = recording_probe(("0.144.6", "0.172.0"), ("0.172.0", "0.172.0"))
    mr.resolve_model(profile, tmp_path, NOW, runner=runner, version_probe=probe)

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW, refresh=True, runner=runner, version_probe=probe
    )

    # Assert
    assert result.warnings == ()
    assert len(seen) == 2


def test_resolve_model_with_failed_catalog_fetch_skips_the_version_check(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    failing, _ = fake_runner({})
    probe, seen = recording_probe(("0.144.6", "0.172.0"))

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW, runner=failing, version_probe=probe
    )

    # Assert
    assert result.model_source == "cli-default"
    assert seen == []


def test_resolve_model_with_catalog_file_skips_the_version_check(
    tmp_path: Path,
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    probe, seen = recording_probe(("0.144.6", "0.172.0"))

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW, catalog_text=CODEX_CATALOG, version_probe=probe
    )

    # Assert
    assert result.warnings == ()
    assert seen == []


@pytest.mark.parametrize("skill_dir", ["antigravity-system", "codex-system"])
def test_resolve_model_with_profile_without_version_check_behaves_as_before(
    tmp_path: Path, skill_dir: str
) -> None:
    # Arrange
    data = profile_data(skill_dir)
    data["model_policy"].pop("version_check", None)
    profile = mr.load_profile(write_profile(tmp_path, skill_dir, data))
    catalog = AGY_CATALOG if skill_dir == "antigravity-system" else CODEX_CATALOG
    command = AGY_LIVE if skill_dir == "antigravity-system" else CODEX_LIVE
    runner, calls = fake_runner({command: catalog})
    probe, seen = recording_probe(("0.144.6", "0.172.0"))

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW, runner=runner, version_probe=probe
    )

    # Assert
    assert profile.model_policy.version_check is None
    assert result.model_source == "resolved"
    assert result.warnings == ()
    assert (result.cli_version, result.latest_cli_version) == (None, None)
    assert seen == []
    assert calls == [command]


# --- probe_cli_versions and version parsing (untrusted output) ---------------------


def codex_check() -> Any:
    return mr.load_profile(
        SKILLS_DIR / "codex-system" / "cli.json"
    ).model_policy.version_check


CODEX_VERSION = "codex --version"
NPM_LATEST = "npm view @openai/codex version --tag=latest --json=false"


@pytest.fixture
def npm_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mr.shutil, "which", lambda name: f"/opt/fake/bin/{name}")


def test_probe_cli_versions_with_both_commands_returns_both(npm_on_path: None) -> None:
    # Arrange
    runner, calls = fake_runner(
        {CODEX_VERSION: "codex-cli 0.144.6\n", NPM_LATEST: "0.172.0\n"}
    )

    # Act
    result = REAL_PROBE_CLI_VERSIONS(codex_check(), runner)

    # Assert
    assert result == ("0.144.6", "0.172.0")
    assert calls == [CODEX_VERSION, NPM_LATEST]


def test_probe_cli_versions_with_latest_tool_missing_runs_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Arrange
    monkeypatch.setattr(
        mr.shutil, "which", lambda name: None if name == "npm" else "/bin/" + name
    )
    runner, calls = fake_runner({CODEX_VERSION: "codex-cli 0.144.6\n"})

    # Act
    result = REAL_PROBE_CLI_VERSIONS(codex_check(), runner)

    # Assert
    assert result == (None, None)
    assert calls == []


@pytest.mark.parametrize(
    "failure",
    [
        mr.CatalogError("codex --version exited 1"),
        mr.CatalogError("codex --version timed out after 10s"),
        mr.CliMissingError("codex not installed"),
        "garbage",
        "",
    ],
)
def test_probe_cli_versions_with_installed_version_failure_skips_the_registry(
    npm_on_path: None, failure: str | Exception
) -> None:
    # Arrange
    runner, calls = fake_runner({CODEX_VERSION: failure, NPM_LATEST: "0.172.0\n"})

    # Act
    result = REAL_PROBE_CLI_VERSIONS(codex_check(), runner)

    # Assert
    assert result == (None, None)
    assert calls == [CODEX_VERSION]


@pytest.mark.parametrize(
    "failure",
    [
        mr.CatalogError("npm view @openai/codex version timed out after 15s"),
        mr.CatalogError("npm view @openai/codex version exited 1"),
        "npm ERR! code E404\n",
        "<html>offline</html>",
    ],
)
def test_probe_cli_versions_with_latest_version_failure_returns_installed_only(
    npm_on_path: None, tmp_path: Path, failure: str | Exception
) -> None:
    # Arrange
    runner, _ = fake_runner({CODEX_VERSION: "codex-cli 0.144.6\n", NPM_LATEST: failure})

    # Act
    installed, latest = REAL_PROBE_CLI_VERSIONS(codex_check(), runner)

    # Assert
    assert (installed, latest) == ("0.144.6", None)
    assert mr.outdated_cli_warning(codex_profile(tmp_path), installed, latest) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("codex-cli 0.172.0\n", "0.172.0"),
        ("0.172.0\n", "0.172.0"),
        ("  v1.5.21  ", "1.5.21"),
        ("codex-cli 0.173.0-alpha.2\n", "0.173.0"),
        ("tool 1.2.3+build.7", "1.2.3"),
        ("1.2.3-rc.1+build.7", "1.2.3"),
        ("1.2", "1.2"),
        ("", None),
        ("garbage", None),
        ("1", None),
        ("0.1.0; rm -rf /", None),
        ("$(id) 0.1.0", None),
        ("0.1.0\n0.2.0\n", None),
        ("\x1b[31m0.1.0\x1b[0m", None),
        ("codex-cli 1234567.0.0", None),
        ("1.2.3.4.5", None),
        ("a" * 300 + " 1.2.3", None),
        ("codex cli 1.2.3", None),
    ],
)
def test_parse_cli_version_with_untrusted_output_is_strict(
    text: str, expected: str | None
) -> None:
    # Act / Assert
    assert mr.parse_cli_version(text) == expected


# --- version_check profile validation ------------------------------------------------


def test_load_profile_with_shipped_codex_profile_declares_the_version_check() -> None:
    # Act
    check = codex_check()

    # Assert
    assert check is not None
    assert check.installed_command.argv == ("codex", "--version")
    assert check.latest_command.argv == (
        "npm",
        "view",
        "@openai/codex",
        "version",
        "--tag=latest",
        "--json=false",
    )
    assert check.update_hint == "npm install -g @openai/codex@latest"
    assert 1 <= check.installed_command.timeout_sec <= 30
    assert 1 <= check.latest_command.timeout_sec <= 30


def test_load_profile_with_shipped_antigravity_profile_has_no_version_check() -> None:
    # Act
    profile = mr.load_profile(SKILLS_DIR / "antigravity-system" / "cli.json")

    # Assert
    assert profile.model_policy.version_check is None


@pytest.mark.parametrize(
    ("path", "value", "fragment"),
    [
        (("model_policy", "unknown"), 1, "'model_policy.unknown' is not a known key"),
        (("model_policy", "version_check"), [], "'model_policy.version_check' must"),
        (("model_policy", "version_check", "extra"), 1, "version_check.extra"),
        (("model_policy", "version_check", "update_hint"), KeyError, "update_hint"),
        (
            ("model_policy", "version_check", "latest_command"),
            KeyError,
            "latest_command",
        ),
        (
            ("model_policy", "version_check", "update_hint"),
            "npm install -g @openai/codex@0.172.0",
            "naming no version",
        ),
        (
            ("model_policy", "version_check", "update_hint"),
            "npm install\nrm -rf /",
            "naming no version",
        ),
        (("model_policy", "version_check", "update_hint"), "", "update_hint"),
        (
            ("model_policy", "version_check", "installed_command", "argv"),
            ["agy", "--version"],
            "must start with the executable 'codex'",
        ),
        (
            ("model_policy", "version_check", "installed_command", "argv"),
            [],
            "non-empty list",
        ),
        (
            ("model_policy", "version_check", "installed_command", "argv"),
            "codex --version",
            "non-empty list",
        ),
        (
            ("model_policy", "version_check", "latest_command", "argv"),
            ["npm", "view", "@openai/codex@1.2", "version"],
            "items must match",
        ),
        (
            ("model_policy", "version_check", "latest_command", "argv"),
            ["npm", "view", "$(id)", "version"],
            "items must match",
        ),
        (
            ("model_policy", "version_check", "latest_command", "argv"),
            ["npm", "view", "@../..", "version"],
            "items must match",
        ),
        (
            ("model_policy", "version_check", "latest_command", "argv"),
            ["/usr/bin/npm", "view"],
            "argv[0] must match",
        ),
        (
            ("model_policy", "version_check", "latest_command", "argv"),
            ["npm", 3],
            "items must match",
        ),
        (
            ("model_policy", "version_check", "latest_command", "timeout_sec"),
            31,
            "between 1 and 30",
        ),
        (
            ("model_policy", "version_check", "latest_command", "timeout_sec"),
            0,
            "between 1 and 30",
        ),
        (
            ("model_policy", "version_check", "installed_command", "timeout_sec"),
            True,
            "must be an integer",
        ),
        (
            ("model_policy", "version_check", "installed_command", "timeout"),
            5,
            "installed_command.timeout' is not a known key",
        ),
        (
            ("model_policy", "version_check", "latest_command", "argv"),
            ["npm", "install", "-g", "@openai/codex"],
            "'install' is refused",
        ),
        (
            ("model_policy", "version_check", "installed_command", "argv"),
            ["codex", "exec", "hi"],
            "'exec' is refused",
        ),
        (
            ("model_policy", "version_check", "installed_command", "argv"),
            ["codex", "Update"],
            "'Update' is refused",
        ),
        (
            ("model_policy", "version_check", "update_hint"),
            "npm install \ud800",
            "printable text",
        ),
    ],
)
def test_load_profile_with_invalid_version_check_raises_naming_the_key(
    tmp_path: Path, path: Sequence[str], value: object, fragment: str
) -> None:
    # Arrange
    data = profile_data("codex-system")
    _mutate(data, path, value)
    target = write_profile(tmp_path, "codex-system", data)

    # Act
    with pytest.raises(mr.ProfileError) as excinfo:
        mr.load_profile(target)

    # Assert
    assert target.as_posix() in str(excinfo.value)
    assert fragment in str(excinfo.value)


def test_check_profiles_with_invalid_version_check_exits_two(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "antigravity-system")
    data = profile_data("codex-system")
    data["model_policy"]["version_check"]["latest_command"]["timeout_sec"] = 999
    write_profile(tmp_path, "codex-system", data)

    # Act
    code, payload = run_cli(tmp_path, "--check-profiles")

    # Assert
    assert code == 2
    assert [p["cli"] for p in payload["profiles"]] == ["antigravity"]
    assert "version_check.latest_command.timeout_sec" in payload["errors"][0]


# --- CLI end to end: a fake codex and a fake npm on a private PATH -----------------


def fake_versioned_env(
    tmp_path: Path, installed: str, latest: str
) -> tuple[dict[str, str], Path]:
    """PATH with a fake codex (catalog + `--version`) and a fake npm; logs calls."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / "calls.log"
    catalog = FIXTURES / "codex_models.json"
    tools = {
        "codex": (
            "if sys.argv[1:] == ['--version']:\n"
            f"    print('codex-cli {installed}')\n"
            "else:\n"
            f"    sys.stdout.write(open({str(catalog)!r}).read())\n"
        ),
        "npm": f"print({latest!r})\n",
    }
    for name, body in tools.items():
        script = bin_dir / name
        script.write_text(
            f"#!{sys.executable}\n"
            "import sys\n"
            f"with open({str(log)!r}, 'a') as h:\n"
            f"    h.write({name!r} + ' ' + ' '.join(sys.argv[1:]) + '\\n')\n" + body,
            encoding="utf-8",
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return {**os.environ, "PATH": str(bin_dir)}, log


def test_cli_with_outdated_fake_codex_warns_live_then_from_cache(
    tmp_path: Path,
) -> None:
    # Arrange
    install_profile(tmp_path, "codex-system")
    env, log = fake_versioned_env(tmp_path, "0.144.6", "0.172.0")
    now = "2026-12-02T10:00:00+00:00"

    # Act
    first_code, first = run_cli(tmp_path, "--cli", "codex", "--now", now, env=env)
    second_code, second = run_cli(tmp_path, "--cli", "codex", "--now", now, env=env)

    # Assert
    assert (first_code, second_code) == (0, 0)
    assert (first["catalog_source"], second["catalog_source"]) == ("live", "cache")
    for payload in (first, second):
        assert payload["model"] == "gpt-6.2-sol"
        assert payload["warnings"] == [OUTDATED_WARNING]
        assert payload["cli_version"] == "0.144.6"
        assert payload["latest_cli_version"] == "0.172.0"
    assert log.read_text(encoding="utf-8").splitlines() == [
        "codex debug models",
        "codex --version",
        "npm view @openai/codex version --tag=latest --json=false",
    ]


def test_cli_with_current_fake_codex_does_not_warn(tmp_path: Path) -> None:
    # Arrange
    install_profile(tmp_path, "codex-system")
    env, _ = fake_versioned_env(tmp_path, "0.172.0", "0.172.0")

    # Act
    code, payload = run_cli(tmp_path, "--cli", "codex", env=env)

    # Assert
    assert code == 0
    assert payload["warnings"] == []
    assert payload["cli_version"] == payload["latest_cli_version"] == "0.172.0"


def test_cli_with_replaced_codex_executable_invalidates_the_cache(
    tmp_path: Path,
) -> None:
    # Arrange: an outdated CLI is cached, then "upgraded" in place.
    install_profile(tmp_path, "codex-system")
    env, log = fake_versioned_env(tmp_path, "0.144.6", "0.172.0")
    now = "2026-12-02T10:00:00+00:00"
    run_cli(tmp_path, "--cli", "codex", "--now", now, env=env)
    fake_versioned_env(tmp_path, "0.172.0", "0.172.0")

    # Act
    code, payload = run_cli(tmp_path, "--cli", "codex", "--now", now, env=env)

    # Assert
    assert code == 0
    assert payload["catalog_source"] == "live"
    assert payload["warnings"] == []
    assert payload["cli_version"] == "0.172.0"
    assert log.read_text(encoding="utf-8").splitlines().count("codex debug models") == 2


@pytest.mark.parametrize(
    "error",
    [
        OSError("boom"),
        ValueError("bad"),
        mr.CatalogError("x"),
        subprocess.TimeoutExpired("x", 1),
    ],
)
def test_resolve_model_with_raising_version_probe_still_resolves(
    tmp_path: Path, error: Exception
) -> None:
    # Arrange
    profile = codex_profile(tmp_path)
    runner, _ = fake_runner({CODEX_LIVE: CODEX_CATALOG})

    def probe(_check: Any) -> tuple[str | None, str | None]:
        raise error

    # Act
    result = mr.resolve_model(
        profile, tmp_path, NOW, runner=runner, version_probe=probe
    )

    # Assert
    assert result.model == "gpt-6.2-sol"
    assert result.warnings == ()
    assert _cache_record(tmp_path)["cli_version"] is None


def test_load_catalog_with_executable_replaced_mid_fetch_records_unknown_versions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Arrange: the identity flips while the version check runs.
    profile = codex_profile(tmp_path)
    runner, calls = fake_runner({CODEX_LIVE: CODEX_CATALOG})

    def probe(_check: Any) -> tuple[str | None, str | None]:
        monkeypatch.setattr(mr, "executable_identity", lambda _name: OTHER_IDENTITY)
        return "0.172.0", "0.172.0"

    # Act
    first, _ = mr.load_catalog(
        profile, tmp_path, NOW, runner=runner, version_probe=probe
    )
    record = _cache_record(tmp_path)
    second, _ = mr.load_catalog(profile, tmp_path, NOW, runner=runner)

    # Assert
    assert first.cli_version is None
    assert record["executable"]["size"] == FIXED_IDENTITY.size
    assert record["cli_version"] is None
    assert second.source == "live"
    assert calls == [CODEX_LIVE, CODEX_LIVE]
