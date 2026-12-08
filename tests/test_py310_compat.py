"""Python 3.10 compatibility of the shared scripts.

``--now`` / ``--since`` values with a trailing ``Z`` must parse on 3.10, where
``datetime.fromisoformat`` rejects them, and the scripts that read TOML must
degrade to a warning instead of a traceback when neither ``tomllib`` nor
``tomli`` can be imported.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS = REPO_ROOT / ".claude" / "skills"
TOML_WARNING = "TOML parsing needs Python 3.11+ or the tomli package"

NOW_PARSERS = [
    (SKILLS / "_shared" / "append_state_block.py", "_parse_now"),
    (SKILLS / "_shared" / "update_design.py", "_parse_now"),
    (SKILLS / "_shared" / "verify_delegation.py", "_parse_now"),
    (SKILLS / "checkpointing" / "refresh_guard.py", "_parse_now"),
    (SKILLS / "checkpointing" / "checkpoint.py", "_parse_iso"),
    (SKILLS / "catchup" / "write_guide.py", "_parse_iso"),
]


def load_script(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"py310_{path.stem}", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(path.parent))
    return module


@pytest.mark.parametrize(
    ("path", "name"), NOW_PARSERS, ids=[p.stem for p, _ in NOW_PARSERS]
)
@pytest.mark.parametrize("suffix", ["Z", "z"])
def test_now_parser_with_zulu_suffix_returns_utc_instant(
    path: Path, name: str, suffix: str
) -> None:
    parse = getattr(load_script(path), name)

    parsed = parse(f"2026-07-01T09:30:00{suffix}")

    assert parsed == datetime(2026, 7, 1, 9, 30, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("path", "name"), NOW_PARSERS, ids=[p.stem for p, _ in NOW_PARSERS]
)
def test_now_parser_with_offset_is_unchanged(path: Path, name: str) -> None:
    parse = getattr(load_script(path), name)

    parsed = parse("2026-07-01T09:30:00+09:00")

    assert parsed.utcoffset().total_seconds() == 9 * 3600


@pytest.mark.parametrize(
    ("path", "name"), NOW_PARSERS, ids=[p.stem for p, _ in NOW_PARSERS]
)
def test_now_parser_with_garbage_raises_value_error(path: Path, name: str) -> None:
    parse = getattr(load_script(path), name)

    with pytest.raises(ValueError):
        parse("not-a-date")


def test_collect_env_without_toml_support_reports_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load_script(SKILLS / "catchup" / "collect_repo_state.py")
    monkeypatch.setattr(module, "tomllib", None)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n', encoding="utf-8"
    )

    env = module.collect_env(tmp_path)

    assert any(TOML_WARNING in error for error in env["errors"])
    assert env["scripts"] == []
    assert "pyproject.toml" in env["manifests"]


def test_load_toml_without_toml_support_returns_an_error_not_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load_script(SKILLS / "update-lib-docs" / "lib_inventory.py")
    monkeypatch.setattr(module, "tomllib", None)
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nname = "demo"\n', encoding="utf-8")

    data, error = module._load_toml(pyproject)

    assert data is None
    assert error == TOML_WARNING


def test_lib_inventory_main_without_toml_support_reports_manifest_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = load_script(SKILLS / "update-lib-docs" / "lib_inventory.py")
    monkeypatch.setattr(module, "tomllib", None)
    (tmp_path / "pyproject.toml").write_text(
        '[project]\ndependencies = ["duckdb"]\n', encoding="utf-8"
    )
    monkeypatch.setattr(
        sys, "argv", ["lib_inventory.py", "--project-root", str(tmp_path)]
    )

    exit_code = module.main()

    payload = json.loads(capsys.readouterr().out)
    assert exit_code == module.EXIT_CONTRACT
    assert payload["manifest_errors"] == [
        {"file": "pyproject.toml", "error": TOML_WARNING}
    ]
