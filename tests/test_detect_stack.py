"""Pin the reduced contract of start-project/detect_stack.py.

This script had no tests, which is how it acquired the two defects that made it
the audit's counter-example to "script everything": ``if "ty" in text`` turned a
``typing-extensions`` dependency into a confident ``uv run ty check src/``, and a
non-greedy dependency regex silently dropped every dependency after
``uvicorn[standard]``. Both landed in DESIGN.md as fact.

The tests below therefore pin *absences* as much as presences: no fabricated
command, no truncated dependency list, no traceback on an undecodable manifest.
Every run is pinned to ``--project-root tmp_path``, so the real repository is
never read.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / ".claude" / "skills" / "start-project" / "detect_stack.py"
CLI_CONTRACT_HEADING = "## Cross-CLI Subagent Invocation"
CLI_CONTRACT = Path(".claude") / "rules" / "cli-contract.md"
SKELETON_AGENTS_MD = (
    "# Project — Agent Instructions\n\n## Project\n\n"
    "_Not initialized — run `/start-project` to convert this file._\n\n"
    "## Commands\n\nx\n\n## Conventions\n\nx\n\n"
    "## Agent Roles\n\nexecutor_contract.md ORCHESTRA_ROLE\n\n"
    "## Orchestra References\n\n.claude/rules/orchestration.md\n"
)
TOML_WARNING = "TOML parsing needs Python 3.11+ or the tomli package"


def run(root: Path, *extra: str) -> tuple[int, dict, str]:
    """Run the script against *root* and return (exit code, payload, stderr)."""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--project-root", str(root), *extra],
        capture_output=True,
        text=True,
        timeout=30,
    )
    payload = json.loads(result.stdout) if result.stdout.strip() else {}
    return result.returncode, payload, result.stderr


def make_project(root: Path) -> Path:
    """Lay out a complete, valid agent bootstrap under *root*.

    Mirrors what ``scripts/check.sh`` verifies: the root ``AGENTS.md``
    skeleton, shared state, the CLI-subagent contract in
    ``.claude/rules/cli-contract.md``, and both native runtime directories. No
    ``CLAUDE.md`` exists, because one would shadow AGENTS.md.
    """
    (root / "AGENTS.md").write_text(SKELETON_AGENTS_MD, encoding="utf-8")
    state = root / ".claude" / "STATE.md"
    state.parent.mkdir(parents=True)
    state.write_text("# Agent State\n\n## Repository Identity\n", encoding="utf-8")
    contract = root / CLI_CONTRACT
    contract.parent.mkdir(parents=True)
    contract.write_text(f"# CLI Contract\n\n{CLI_CONTRACT_HEADING}\n", encoding="utf-8")
    for name in ("agents", "skills"):
        (root / ".claude" / name).mkdir()
    return root


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A fixture repository with a complete, valid agent bootstrap."""
    return make_project(tmp_path)


def find_evidence(payload: dict, category: str, **match: str) -> list[dict]:
    """Return the evidence entries in *category* matching every field in *match*."""
    entries = payload["evidence"][category]
    return [e for e in entries if all(e.get(k) == v for k, v in match.items())]


# --- argument and root validation -------------------------------------------


def test_help_exits_zero() -> None:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0
    assert "--project-root" in result.stdout


def test_missing_project_root_is_bad_arguments(tmp_path: Path) -> None:
    """A typo'd root used to be indistinguishable from an empty repository:
    both produced "everything absent" and exit 2."""
    code, payload, stderr = run(tmp_path / "nope")
    assert code == 1, stderr
    assert payload["ok"] is False
    assert "--project-root" in payload["error"]


def test_project_root_pointing_at_a_file_is_bad_arguments(tmp_path: Path) -> None:
    target = tmp_path / "afile"
    target.write_text("x", encoding="utf-8")
    code, payload, stderr = run(target)
    assert code == 1, stderr
    assert payload["ok"] is False


# --- unreadable input --------------------------------------------------------


def test_undecodable_manifest_is_a_warning_not_a_traceback(project: Path) -> None:
    """Reproduces the crash: ``_safe_read`` caught only ``OSError``, so a
    non-UTF-8 manifest raised ``UnicodeDecodeError`` and exited 1 with a
    traceback and no JSON at all — at a step whose contract says stdout is
    JSON and whose exit 1 means "bad arguments"."""
    (project / "pyproject.toml").write_bytes(b'[project]\nname="caf\xe9"\nruff\n')
    code, payload, stderr = run(project)
    assert code == 0, stderr
    assert "Traceback" not in stderr
    assert payload["ok"] is True
    assert [w for w in payload["warnings"] if w["manifest"] == "pyproject.toml"]
    assert "pyproject.toml" not in payload["evidence"]["parsed_manifests"]


def test_malformed_toml_is_a_warning_not_a_crash(project: Path) -> None:
    (project / "pyproject.toml").write_text("[project\nname =", encoding="utf-8")
    code, payload, stderr = run(project)
    assert code == 0, stderr
    assert "Traceback" not in stderr
    assert [w for w in payload["warnings"] if w["manifest"] == "pyproject.toml"]


def test_toml_degrades_without_tomllib(project: Path) -> None:
    """Python 3.10 has no ``tomllib``; without ``tomli`` the manifest becomes a
    named warning and the run still exits 0 with JSON, never an import
    traceback. Both modules are blocked before the script runs."""
    (project / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n\n[tool.ruff]\n', encoding="utf-8"
    )
    blocked_run = (
        "import runpy, sys\n"
        "sys.modules['tomllib'] = None\n"
        "sys.modules['tomli'] = None\n"
        f"sys.argv = [{str(SCRIPT)!r}, '--project-root', {str(project)!r}]\n"
        f"runpy.run_path({str(SCRIPT)!r}, run_name='__main__')\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", blocked_run],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert {"manifest": "pyproject.toml", "error": TOML_WARNING} in payload["warnings"]
    assert payload["evidence"]["parsed_manifests"] == []
    assert payload["evidence"]["tools"] == []


def test_malformed_package_json_is_a_warning_not_a_crash(project: Path) -> None:
    (project / "package.json").write_text("{not json", encoding="utf-8")
    code, payload, stderr = run(project)
    assert code == 0, stderr
    assert [w for w in payload["warnings"] if w["manifest"] == "package.json"]


# --- the deliberate reduction: no inference ---------------------------------


def test_no_commands_are_inferred(project: Path) -> None:
    """The script reports evidence and never a command line. ``commands`` was
    the field the project-setup skill told the agent to copy into DESIGN.md."""
    (project / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n\n[tool.ruff]\nline-length = 88\n',
        encoding="utf-8",
    )
    code, payload, _ = run(project)
    assert code == 0
    assert "commands" not in payload
    assert json.dumps(payload).find("uv run") == -1


def test_typing_extensions_does_not_fabricate_the_ty_tool(project: Path) -> None:
    """``if "ty" in text`` matched ``typing-extensions`` and produced
    ``uv run ty check src/`` for a project with no type checker."""
    (project / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndependencies = ["typing-extensions"]\n',
        encoding="utf-8",
    )
    code, payload, _ = run(project)
    assert code == 0
    assert find_evidence(payload, "tools", tool="ty") == []
    assert find_evidence(payload, "dependencies", name="typing-extensions")


def test_tools_come_from_declared_tables_only(project: Path) -> None:
    (project / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n\n[tool.ruff.lint]\nselect = ["E"]\n\n'
        "[tool.pytest.ini_options]\naddopts = ''\n",
        encoding="utf-8",
    )
    code, payload, _ = run(project)
    assert code == 0
    ruff = find_evidence(payload, "tools", tool="ruff")
    assert ruff and ruff[0]["key"] == "tool.ruff"
    assert ruff[0]["manifest"] == "pyproject.toml"
    assert find_evidence(payload, "tools", tool="pytest")
    assert find_evidence(payload, "tools", tool="stability") == []


def test_extras_marker_does_not_truncate_the_dependency_list(project: Path) -> None:
    """The non-greedy ``dependencies\\s*=\\s*\\[(.*?)\\]`` regex stopped at the
    first ``]``, which is inside ``uvicorn[standard]``: ``httpx`` was dropped and
    nothing in the JSON said the list was partial."""
    (project / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n'
        'dependencies = ["fastapi", "uvicorn[standard]", "httpx>=0.27"]\n',
        encoding="utf-8",
    )
    code, payload, _ = run(project)
    assert code == 0
    names = [
        e["name"]
        for e in find_evidence(
            payload,
            "dependencies",
            manifest="pyproject.toml",
            key="project.dependencies",
        )
    ]
    assert names == ["fastapi", "uvicorn", "httpx"]
    uvicorn = find_evidence(payload, "dependencies", name="uvicorn")[0]
    assert uvicorn["spec"] == "uvicorn[standard]"


def test_optional_and_group_dependencies_keep_their_own_keys(project: Path) -> None:
    """The old regex also matched ``optional-dependencies`` when it came first,
    reporting development extras as runtime dependencies."""
    (project / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndependencies = ["fastapi"]\n'
        "[project.optional-dependencies]\n"
        'dev = ["pytest"]\n'
        "[dependency-groups]\n"
        'lint = ["ruff"]\n',
        encoding="utf-8",
    )
    code, payload, _ = run(project)
    assert code == 0
    assert find_evidence(payload, "dependencies", name="fastapi")[0]["key"] == (
        "project.dependencies"
    )
    assert find_evidence(payload, "dependencies", name="pytest")[0]["key"] == (
        "project.optional-dependencies.dev"
    )
    assert find_evidence(payload, "dependencies", name="ruff")[0]["key"] == (
        "dependency-groups.lint"
    )


def test_python_evidence_does_not_suppress_node_evidence(project: Path) -> None:
    """``if package_json.exists() and not commands`` meant any Python command
    found first suppressed *all* npm scripts in a polyglot repository."""
    (project / "pyproject.toml").write_text(
        '[project]\nname = "demo"\n\n[tool.ruff]\n', encoding="utf-8"
    )
    (project / "package.json").write_text(
        json.dumps(
            {
                "scripts": {"lint": "eslint .", "test": "vitest run"},
                "dependencies": {"react": "^19.0.0"},
            }
        ),
        encoding="utf-8",
    )
    code, payload, _ = run(project)
    assert code == 0
    assert find_evidence(payload, "tools", tool="ruff")
    lint = find_evidence(payload, "scripts", name="lint")
    assert lint and lint[0]["command"] == "eslint ."
    assert lint[0]["key"] == "scripts.lint"
    assert find_evidence(payload, "dependencies", name="react")
    assert set(payload["evidence"]["parsed_manifests"]) == {
        "pyproject.toml",
        "package.json",
    }
    assert payload["languages"] == ["python", "javascript"]


def test_present_but_unparsed_manifest_is_named(project: Path) -> None:
    """ "No dependency evidence" must be distinguishable from "not parsed"."""
    (project / "Cargo.toml").write_text('[package]\nname = "demo"\n', encoding="utf-8")
    code, payload, _ = run(project)
    assert code == 0
    assert payload["evidence"]["unparsed_manifests"] == ["Cargo.toml"]
    assert payload["languages"] == ["rust"]


def test_absent_manifests_are_reported_as_false(project: Path) -> None:
    """Filtering ``manifests`` to present-only entries made "checked and absent"
    indistinguishable from "never checked"."""
    code, payload, _ = run(project)
    assert code == 0
    assert payload["manifests"]["pyproject.toml"] is False
    assert payload["manifests"]["Makefile"] is False
    assert payload["evidence"]["parsed_manifests"] == []


def test_ci_evidence_names_the_path(project: Path) -> None:
    (project / ".github" / "workflows").mkdir(parents=True)
    code, payload, _ = run(project)
    assert code == 0
    assert find_evidence(payload, "ci", system="github-actions")[0]["path"] == (
        ".github/workflows"
    )


# --- bootstrap integrity -----------------------------------------------------


def test_complete_bootstrap_is_ok(project: Path) -> None:
    code, payload, stderr = run(project)
    assert code == 0, stderr
    assert payload["ok"] is True
    assert all(payload["agent_bootstrap"].values())
    assert payload["artifacts"] == []
    assert "error" not in payload


def test_missing_skills_directory_fails_the_bootstrap(project: Path) -> None:
    """A missing ``.claude/skills`` disables all native skill auto-discovery,
    yet detect_stack.py used to report ``agent_bootstrap`` all-true and the
    setup skill reported success."""
    (project / ".claude" / "skills").rmdir()
    code, payload, stderr = run(project)
    assert code == 2, stderr
    assert payload["ok"] is False
    assert payload["agent_bootstrap"]["claude_skills_dir"] is False
    assert payload["agent_bootstrap"]["claude_agents_dir"] is True
    assert "claude_skills_dir" in payload["error"]


def test_runtime_directory_replaced_by_a_symlink_fails(project: Path) -> None:
    """The runtime directories are physical: a link here means a second source
    of truth somewhere else, which is exactly what this layout removed."""
    runtime_dir = project / ".claude" / "agents"
    runtime_dir.rmdir()
    runtime_dir.symlink_to("../elsewhere")
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["claude_agents_dir"] is False


def test_missing_state_marker_fails_the_bootstrap(project: Path) -> None:
    (project / ".claude" / "STATE.md").write_text("nothing\n", encoding="utf-8")
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["state_md"] is False
    assert "state_md" in payload["error"]


def test_a_root_claude_md_fails_the_bootstrap(project: Path) -> None:
    """Claude Code reads AGENTS.md only when no CLAUDE.md is present, so a
    leftover CLAUDE.md silently disables the contract."""
    (project / "CLAUDE.md").write_text("# CLAUDE\n", encoding="utf-8")
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["no_claude_md_shadow"] is False
    assert "no_claude_md_shadow" in payload["error"]


def test_a_claude_local_md_fails_the_bootstrap(project: Path) -> None:
    (project / "CLAUDE.local.md").write_text("# local\n", encoding="utf-8")
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["no_claude_md_shadow"] is False


def test_a_nested_claude_md_fails_the_bootstrap(project: Path) -> None:
    (project / ".claude" / "CLAUDE.md").write_text("# nested\n", encoding="utf-8")
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["no_claude_md_shadow"] is False


def test_complete_bootstrap_reports_the_skeleton_state(project: Path) -> None:
    code, payload, _ = run(project)
    assert code == 0
    assert payload["agents_md_state"] == "skeleton"
    assert payload["instruction_shadowing"] == {"owned": [], "shim": [], "ancestor": []}
    assert payload["bootstrap_warnings"] == []
    assert "claude_md" not in payload["agent_bootstrap"]


def test_converted_agents_md_is_reported_as_converted(project: Path) -> None:
    agents = project / "AGENTS.md"
    agents.write_text(
        agents.read_text(encoding="utf-8").replace(
            "_Not initialized — run `/start-project` to convert this file._",
            "Acme API serves invoices.",
        ),
        encoding="utf-8",
    )
    code, payload, _ = run(project)
    assert code == 0
    assert payload["agents_md_state"] == "converted"


def test_agents_md_without_orchestra_sections_is_unrecognized(project: Path) -> None:
    (project / "AGENTS.md").write_text("# Mine\n\nhand-written\n", encoding="utf-8")
    code, payload, _ = run(project)
    assert code == 0
    assert payload["agents_md_state"] == "unrecognized"


def test_missing_agents_md_fails_the_bootstrap(project: Path) -> None:
    (project / "AGENTS.md").unlink()
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["agents_md"] is False
    assert payload["agents_md_state"] == "missing"


@pytest.mark.parametrize("name", ["CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md"])
def test_owned_instruction_file_shadowing_agents_md_fails(
    project: Path, name: str
) -> None:
    """Claude Code skips AGENTS.md while any of these exists, so a set-up
    project with one is broken even though every other marker is green."""
    (project / name).write_text("# My rules\n", encoding="utf-8")
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["no_claude_md_shadow"] is False
    assert payload["instruction_shadowing"]["owned"] == [name]
    assert "no_claude_md_shadow" in payload["error"]


@pytest.mark.parametrize("name", ["CLAUDE.md", "CLAUDE.local.md"])
@pytest.mark.parametrize(
    "content",
    [
        "@AGENTS.md\n",
        "@./AGENTS.md",
        "\n<!-- Manual fallback: import the root instructions. -->\n\n@AGENTS.md\n",
    ],
)
def test_a_file_that_only_imports_agents_md_is_a_shim_not_a_failure(
    project: Path, name: str, content: str
) -> None:
    (project / name).write_text(content, encoding="utf-8")
    code, payload, _ = run(project)
    assert code == 0, payload
    assert payload["agent_bootstrap"]["no_claude_md_shadow"] is True
    assert payload["instruction_shadowing"]["shim"] == [name]
    assert payload["instruction_shadowing"]["owned"] == []


@pytest.mark.parametrize("content", ["@AGENTS.md\n", "@./AGENTS.md\n"])
def test_a_nested_claude_md_that_imports_agents_md_is_owned_not_a_shim(
    project: Path, content: str
) -> None:
    """An import resolves relative to the importing file, so .claude/CLAUDE.md
    would import .claude/AGENTS.md and still shadow the root file. The shell
    scripts' is_agents_shim refuses it for the same reason."""
    (project / ".claude" / "CLAUDE.md").write_text(content, encoding="utf-8")
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["no_claude_md_shadow"] is False
    assert payload["instruction_shadowing"]["owned"] == [".claude/CLAUDE.md"]
    assert payload["instruction_shadowing"]["shim"] == []


def test_a_nested_import_in_a_parent_directory_is_an_ancestor_warning(
    tmp_path: Path,
) -> None:
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    nested = tmp_path / "nested"
    nested.mkdir()
    make_project(nested)

    code, payload, _ = run(nested)

    assert code == 0, payload
    ancestor = str((tmp_path / ".claude" / "CLAUDE.md").resolve())
    assert ancestor in payload["instruction_shadowing"]["ancestor"]


# (name, content) pairs the shell scripts and the detector must classify alike.
SHIM_PARITY_CASES = [
    ("CLAUDE.md", "@AGENTS.md\n"),
    ("CLAUDE.md", "@./AGENTS.md"),
    ("CLAUDE.md", "\n<!-- Manual fallback. -->\n\n  @AGENTS.md  \n"),
    ("CLAUDE.md", "@AGENTS.md\r\n"),
    ("CLAUDE.local.md", "@AGENTS.md\n"),
    (".claude/CLAUDE.md", "@AGENTS.md\n"),
    (".claude/CLAUDE.md", "@./AGENTS.md\n"),
    ("CLAUDE.md", "@AGENTS.md\n- one more rule\n"),
    ("CLAUDE.md", "@AGENTS.md\n@AGENTS.md\n"),
    ("CLAUDE.md", "<!--\nmulti-line comment\n-->\n@AGENTS.md\n"),
    ("CLAUDE.md", "@AGENTS.md <!-- inline comment -->\n"),
    ("CLAUDE.local.md", "@../AGENTS.md\n"),
    ("CLAUDE.md", "<!-- only a comment -->\n"),
    ("CLAUDE.md", ""),
]


def _shell_function(script: Path, name: str) -> str:
    """The source of the top-level bash function *name* in *script*."""
    lines = script.read_text(encoding="utf-8").splitlines()
    start = lines.index(f"{name}() {{")
    end = lines.index("}", start)
    return "\n".join(lines[start : end + 1])


@pytest.mark.parametrize("shell_script", ["check.sh", "install.sh", "update.sh"])
def test_shim_rule_matches_the_shell_scripts(tmp_path: Path, shell_script: str) -> None:
    """detect_stack.py (through write_agents_md.is_shim) and the shell scripts'
    is_agents_shim must agree, or a file check.sh accepts fails /start-project
    (or the reverse) and update.sh retires a file the detector called a shim."""
    function = _shell_function(REPO_ROOT / "scripts" / shell_script, "is_agents_shim")
    for index, (name, content) in enumerate(SHIM_PARITY_CASES):
        root = tmp_path / f"case-{index}"
        root.mkdir()
        make_project(root)
        (root / name).write_text(content, encoding="utf-8", newline="")

        _, payload, _ = run(root)
        shell = subprocess.run(
            [
                "bash",
                "-c",
                f'{function}\nis_agents_shim "$1" "$2"',
                "_",
                str(root / name),
                name,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )

        python_shim = name in payload["instruction_shadowing"]["shim"]
        assert python_shim is (shell.returncode == 0), (
            f"{shell_script} and detect_stack.py disagree on {name} = {content!r}: "
            f"python shim={python_shim}, shell exit={shell.returncode}"
        )


def test_an_import_with_any_other_content_is_not_a_shim(project: Path) -> None:
    (project / "CLAUDE.md").write_text("@AGENTS.md\n- Use tabs.\n", encoding="utf-8")
    code, payload, _ = run(project)
    assert code == 2
    assert payload["instruction_shadowing"]["owned"] == ["CLAUDE.md"]


def test_a_symlinked_claude_md_is_never_a_shim(project: Path) -> None:
    """install.sh and update.sh classify a link by its type and retire it, so
    the detector must not call it a tolerated shim whatever it points at."""
    (project / "shim.md").write_text("@AGENTS.md\n", encoding="utf-8")
    (project / "CLAUDE.md").symlink_to("shim.md")
    code, payload, _ = run(project)
    assert code == 2
    assert payload["instruction_shadowing"]["owned"] == ["CLAUDE.md"]


def test_ancestor_claude_md_is_a_warning_not_a_failure(tmp_path: Path) -> None:
    (tmp_path / "CLAUDE.md").write_text("# parent rules\n", encoding="utf-8")
    nested = tmp_path / "nested"
    nested.mkdir()
    make_project(nested)

    code, payload, _ = run(nested)

    assert code == 0, payload
    ancestor = str((tmp_path / "CLAUDE.md").resolve())
    assert ancestor in payload["instruction_shadowing"]["ancestor"]
    assert any(ancestor in w for w in payload["bootstrap_warnings"])
    assert payload["agent_bootstrap"]["no_claude_md_shadow"] is True


def test_missing_cli_subagent_contract_fails_the_bootstrap(project: Path) -> None:
    contract = project / CLI_CONTRACT
    contract.write_text(
        contract.read_text(encoding="utf-8").replace(CLI_CONTRACT_HEADING + "\n", ""),
        encoding="utf-8",
    )
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["cli_subagent_contract"] is False


def test_cli_contract_heading_in_agents_md_does_not_count(project: Path) -> None:
    """The caller-side CLI contract moved out of the root AGENTS.md, which is
    now project-owned; the heading there is not the contract."""
    (project / CLI_CONTRACT).unlink()
    (project / "AGENTS.md").write_text(
        SKELETON_AGENTS_MD + f"\n{CLI_CONTRACT_HEADING}\n", encoding="utf-8"
    )
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["cli_subagent_contract"] is False


def test_inline_mention_of_the_cli_contract_heading_is_not_the_heading(
    project: Path,
) -> None:
    (project / CLI_CONTRACT).write_text(
        f"# CLI Contract\n\nsee `{CLI_CONTRACT_HEADING}` below\n", encoding="utf-8"
    )
    code, payload, _ = run(project)
    assert code == 2
    assert payload["agent_bootstrap"]["cli_subagent_contract"] is False


def test_isolated_mode_still_finds_the_sibling_writer(project: Path) -> None:
    """``python3 -I`` drops the script's directory from sys.path; the AGENTS.md
    model imported from write_agents_md.py must still load there."""
    result = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--project-root", str(project)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["agents_md_state"] == "skeleton"
