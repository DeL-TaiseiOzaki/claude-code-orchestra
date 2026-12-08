"""Behavioral tests for start-project/write_agents_md.py.

The writer converts the root AGENTS.md skeleton into the project's own file
once. These tests pin the Writer Safety Contract (dry-run default, atomic
apply, hash guard, validation before replace), the carry-forward of the role
and reference sections, the pending-merge hand-off from install/update, and the
adoption of an unrecognized AGENTS.md through ``--adopt-unrecognized``. Every
run is pinned to ``--project-root tmp_path``.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / ".claude" / "skills" / "start-project"
SCRIPT = SKILL_DIR / "write_agents_md.py"
REFERENCE_REL = ".claude/skills/start-project/references/agents-skeleton.md"
SKELETON = (REPO_ROOT / REFERENCE_REL).read_text(encoding="utf-8")
STATE_WITH_PENDING = (
    "# Agent State\n\n## Main Agent\n\nClaude Code\n\n"
    "## Progress Tracker\n\nRolling progress: [PROGRESS.md](../PROGRESS.md)\n\n"
    "## Pending Instruction Merge\n\n"
    "- `CLAUDE.md` backed up to `.orchestra-backup-1/CLAUDE.md` and removed\n\n"
    "## Current Feature\n\nKeep me.\n"
)
STATE_WITHOUT_PENDING = (
    "# Agent State\n\n## Main Agent\n\nClaude Code\n\n"
    "## Progress Tracker\n\nRolling progress: [PROGRESS.md](../PROGRESS.md)\n"
)
CUSTOMIZED_CONTRACT = (
    "# Claude Code Orchestra — Root Agent Contract\n\n"
    "## Mission\n\n- Route work.\n- Project rule: never touch billing/.\n"
)
FACTS = {
    "project_name": "Acme API",
    "identity": "Acme API serves invoices to the billing team.",
    "layout": ["`src/` - application code"],
    "commands": [{"purpose": "Test", "command": "uv run pytest -q | tee log"}],
    "conventions": ["Keep public APIs backwards compatible."],
    "languages": {"user": "English", "code": "English"},
}
NOW = "2026-12-08T09:30:00Z"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "AGENTS.md").write_text(SKELETON, encoding="utf-8")
    state = tmp_path / ".claude" / "STATE.md"
    state.parent.mkdir(parents=True)
    state.write_text(STATE_WITH_PENDING, encoding="utf-8")
    reference = tmp_path / REFERENCE_REL
    reference.parent.mkdir(parents=True)
    reference.write_text(SKELETON, encoding="utf-8")
    return tmp_path


def write_input(root: Path, facts: dict) -> Path:
    path = root / "input.json"
    path.write_text(json.dumps(facts), encoding="utf-8")
    return path


def run(root: Path, *args: str) -> tuple[int, dict]:
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--project-root", str(root), *args],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.stderr == "", result.stderr
    return result.returncode, json.loads(result.stdout)


def backups(root: Path) -> list[Path]:
    return sorted(root.glob(".orchestra-backup-instructions-*"))


def test_preview_is_the_default_and_changes_nothing(project: Path) -> None:
    code, payload = run(project, "--input", str(write_input(project, FACTS)))

    assert code == 0, payload
    assert payload["ok"] is True
    assert payload["result"] == "preview"
    assert payload["agents_md_state_before"] == "skeleton"
    assert payload["carried_from"] == "AGENTS.md"
    assert payload["sha256_before"] == sha(SKELETON)
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == SKELETON
    preview = project / payload["preview_file"]
    assert payload["artifacts"] == [payload["preview_file"]]
    assert "# Acme API — Agent Instructions" in preview.read_text(encoding="utf-8")
    assert payload["pending_merge"] == [
        "`CLAUDE.md` backed up to `.orchestra-backup-1/CLAUDE.md` and removed"
    ]


def test_apply_converts_and_carries_roles_and_references_forward(
    project: Path,
) -> None:
    code, payload = run(
        project,
        "--input",
        str(write_input(project, FACTS)),
        "--apply",
        "--expect-hash",
        sha(SKELETON),
    )

    assert code == 0, payload
    assert payload["result"] == "applied"
    assert payload["agents_md_state_after"] == "converted"
    assert payload["artifacts"] == ["AGENTS.md"]
    converted = (project / "AGENTS.md").read_text(encoding="utf-8")
    assert converted.startswith("# Acme API — Agent Instructions\n")
    assert "_Not initialized" not in converted
    assert "- Test: `uv run pytest -q | tee log`" in converted
    assert "- Communicate with the user in English." in converted
    assert "- Keep public APIs backwards compatible." in converted
    for heading in ("## Agent Roles", "## Orchestra References"):
        carried = SKELETON.split(f"{heading}\n", 1)[1].split("\n## ", 1)[0].strip()
        assert carried in converted
    assert len(converted.splitlines()) <= 150
    # Without --resolve-pending-merge the STATE.md record stays for later.
    assert (project / ".claude/STATE.md").read_text(
        encoding="utf-8"
    ) == STATE_WITH_PENDING


def test_converted_file_names_the_shared_contracts_and_the_cli_plugins(
    project: Path,
) -> None:
    """The carried references point at the split contracts and the CLI
    plug-ins, never at the runtime adapter directories that are not shipped."""
    code, payload = run(project, "--input", str(write_input(project, FACTS)), "--apply")
    assert code == 0, payload
    references = (
        (project / "AGENTS.md")
        .read_text(encoding="utf-8")
        .split("## Orchestra References\n", 1)[1]
    )
    for path in (
        ".claude/rules/orchestration.md",
        ".claude/rules/cli-contract.md",
        ".claude/skills/_shared/executor_contract.md",
        ".claude/skills/codex-system/SKILL.md",
        ".claude/skills/antigravity-system/SKILL.md",
    ):
        assert path in references
    for stale in (".agents/", ".codex/", ".gemini/"):
        assert stale not in references


def test_apply_keeps_the_file_permissions(project: Path) -> None:
    agents = project / "AGENTS.md"
    agents.chmod(0o644)

    code, payload = run(project, "--input", str(write_input(project, FACTS)), "--apply")

    assert code == 0, payload
    assert stat.S_IMODE(agents.stat().st_mode) == 0o644


def test_reapplying_the_same_facts_is_a_no_op(project: Path) -> None:
    input_file = str(write_input(project, FACTS))
    assert run(project, "--input", input_file, "--apply")[0] == 0
    converted = (project / "AGENTS.md").read_text(encoding="utf-8")

    code, payload = run(project, "--input", input_file, "--apply")

    assert code == 0, payload
    assert payload["result"] == "no-op"
    assert payload["agents_md_state_before"] == "converted"
    assert payload["artifacts"] == []
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == converted


def pending_sha(state: str) -> str:
    body = state.split("## Pending Instruction Merge\n", 1)[1].split("\n## ", 1)[0]
    return sha(body.strip("\n"))


def test_resolve_pending_merge_removes_only_that_state_section(project: Path) -> None:
    preview_code, preview = run(project, "--input", str(write_input(project, FACTS)))
    assert preview_code == 0
    assert preview["pending_merge_sha256"] == pending_sha(STATE_WITH_PENDING)

    code, payload = run(
        project,
        "--input",
        str(write_input(project, FACTS)),
        "--apply",
        "--resolve-pending-merge",
        preview["pending_merge_sha256"],
    )

    assert code == 0, payload
    assert payload["pending_merge_resolved"] is True
    assert payload["pending_merge_resolved_entries"] == preview["pending_merge"]
    assert payload["artifacts"] == ["AGENTS.md", ".claude/STATE.md"]
    state = (project / ".claude/STATE.md").read_text(encoding="utf-8")
    assert "## Pending Instruction Merge" not in state
    assert ".orchestra-backup-1" not in state
    for kept in (
        "## Main Agent",
        "## Progress Tracker",
        "## Current Feature",
        "Keep me.",
    ):
        assert kept in state


def test_resolve_pending_merge_requires_apply(project: Path) -> None:
    code, payload = run(
        project,
        "--input",
        str(write_input(project, FACTS)),
        "--resolve-pending-merge",
        pending_sha(STATE_WITH_PENDING),
    )
    assert code == 1
    assert payload["ok"] is False


def test_a_stale_pending_hash_cannot_erase_a_newer_backup_record(project: Path) -> None:
    reviewed = pending_sha(STATE_WITH_PENDING)
    state_path = project / ".claude/STATE.md"
    newer = STATE_WITH_PENDING.replace(
        "and removed\n",
        "and removed\n- `CLAUDE.local.md` backed up to `.orchestra-backup-2/CLAUDE.local.md`\n",
    )
    state_path.write_text(newer, encoding="utf-8")

    code, payload = run(
        project,
        "--input",
        str(write_input(project, FACTS)),
        "--apply",
        "--resolve-pending-merge",
        reviewed,
    )

    assert code == 3
    assert payload["ok"] is False
    assert state_path.read_text(encoding="utf-8") == newer
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == SKELETON


def test_expect_hash_mismatch_refuses_without_writing(project: Path) -> None:
    code, payload = run(
        project,
        "--input",
        str(write_input(project, FACTS)),
        "--apply",
        "--expect-hash",
        "0" * 64,
    )

    assert code == 3
    assert payload["ok"] is False
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == SKELETON


@pytest.mark.parametrize("name", ["CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md"])
def test_owned_shadowing_file_blocks_the_conversion(project: Path, name: str) -> None:
    (project / name).write_text("# rules\n", encoding="utf-8")

    code, payload = run(project, "--input", str(write_input(project, FACTS)), "--apply")

    assert code == 2
    assert name in payload["error"]
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == SKELETON


def test_a_shim_claude_md_does_not_block_the_conversion(project: Path) -> None:
    (project / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")

    code, payload = run(project, "--input", str(write_input(project, FACTS)), "--apply")

    assert code == 0, payload
    assert payload["instruction_shadowing"]["shim"] == ["CLAUDE.md"]


def test_a_nested_claude_md_import_still_blocks_the_conversion(project: Path) -> None:
    """.claude/CLAUDE.md imports .claude/AGENTS.md, so it is never a shim."""
    (project / ".claude" / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")

    code, payload = run(project, "--input", str(write_input(project, FACTS)), "--apply")

    assert code == 2
    assert ".claude/CLAUDE.md" in payload["error"]
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == SKELETON


def test_a_file_without_orchestra_sections_is_not_converted(project: Path) -> None:
    (project / "AGENTS.md").write_text("# Hand-written\n", encoding="utf-8")

    code, payload = run(project, "--input", str(write_input(project, FACTS)), "--apply")

    assert code == 2
    assert payload["agents_md_state_before"] == "unrecognized"
    assert "--adopt-unrecognized" in payload["error"]
    assert payload["sha256_before"] == sha("# Hand-written\n")
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == "# Hand-written\n"
    assert backups(project) == []


def test_missing_agents_md_is_a_contract_violation(project: Path) -> None:
    (project / "AGENTS.md").unlink()
    code, payload = run(project, "--input", str(write_input(project, FACTS)))
    assert code == 2
    assert payload["agents_md_state_before"] == "missing"


def test_missing_agents_md_stays_a_violation_with_adoption(project: Path) -> None:
    """Install and update create AGENTS.md; adoption converts an existing
    file and never invents one."""
    (project / "AGENTS.md").unlink()
    code, payload = run(
        project, "--input", str(write_input(project, FACTS)), "--adopt-unrecognized"
    )
    assert code == 2
    assert payload["agents_md_state_before"] == "missing"
    assert not (project / "AGENTS.md").exists()


def test_a_symlinked_agents_md_is_a_contract_violation(project: Path) -> None:
    target = project / "elsewhere.md"
    target.write_text(SKELETON, encoding="utf-8")
    (project / "AGENTS.md").unlink()
    (project / "AGENTS.md").symlink_to("elsewhere.md")

    code, payload = run(project, "--input", str(write_input(project, FACTS)), "--apply")

    assert code == 2
    assert "symlink" in payload["error"]
    assert (project / "AGENTS.md").is_symlink()
    assert target.read_text(encoding="utf-8") == SKELETON


@pytest.mark.parametrize(
    "facts",
    [
        {"identity": "no name"},
        {**FACTS, "unexpected": True},
        {**FACTS, "identity": "## Injected heading"},
        {**FACTS, "project_name": "Two\nlines"},
        {**FACTS, "commands": [{"purpose": "Run", "command": "echo `x`"}]},
        {**FACTS, "commands": [{"purpose": "Run"}]},
        {**FACTS, "conventions": "not a list"},
        {**FACTS, "languages": {"user": "Japanese", "other": "x"}},
        {**FACTS, "identity": "_Not initialized — run `/start-project` again"},
    ],
)
def test_invalid_input_is_bad_arguments(project: Path, facts: dict) -> None:
    code, payload = run(project, "--input", str(write_input(project, facts)), "--apply")

    assert code == 1, payload
    assert payload["ok"] is False
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == SKELETON


def test_a_composed_file_over_the_line_cap_is_refused(project: Path) -> None:
    facts = {**FACTS, "conventions": [f"Rule {i}." for i in range(150)]}

    code, payload = run(project, "--input", str(write_input(project, facts)), "--apply")

    assert code == 2
    assert any("150-line cap" in e for e in payload["validation_errors"])
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == SKELETON


# --- --adopt-unrecognized ----------------------------------------------------


@pytest.fixture
def customized(project: Path) -> Path:
    """Path (c): a customized old full contract the updater kept."""
    (project / "AGENTS.md").write_text(CUSTOMIZED_CONTRACT, encoding="utf-8")
    (project / ".claude/STATE.md").write_text(STATE_WITHOUT_PENDING, encoding="utf-8")
    return project


def adopt(root: Path, *extra: str) -> tuple[int, dict]:
    return run(
        root,
        "--input",
        str(write_input(root, FACTS)),
        "--adopt-unrecognized",
        "--now",
        NOW,
        *extra,
    )


def test_adoption_apply_requires_expect_hash(customized: Path) -> None:
    code, payload = adopt(customized, "--apply")

    assert code == 1
    assert "--expect-hash" in payload["error"]
    assert (customized / "AGENTS.md").read_text(encoding="utf-8") == (
        CUSTOMIZED_CONTRACT
    )
    assert backups(customized) == []


def test_adoption_preview_changes_nothing(customized: Path) -> None:
    """The dry-run default still holds: the preview shows the adopted result
    and reports the hash the apply must pin, without a backup or a record."""
    code, payload = adopt(customized)

    assert code == 0, payload
    assert payload["result"] == "preview"
    assert payload["agents_md_state_before"] == "unrecognized"
    assert payload["carried_from"] == REFERENCE_REL
    assert payload["sha256_before"] == sha(CUSTOMIZED_CONTRACT)
    assert payload["artifacts"] == [payload["preview_file"]]
    assert (customized / "AGENTS.md").read_text(encoding="utf-8") == (
        CUSTOMIZED_CONTRACT
    )
    assert (customized / ".claude/STATE.md").read_text(encoding="utf-8") == (
        STATE_WITHOUT_PENDING
    )
    assert backups(customized) == []


def test_adoption_backs_up_records_and_converts_from_the_reference(
    customized: Path,
) -> None:
    code, payload = adopt(
        customized, "--apply", "--expect-hash", sha(CUSTOMIZED_CONTRACT)
    )

    assert code == 0, payload
    assert payload["result"] == "applied"
    assert payload["agents_md_state_after"] == "converted"
    [backup_dir] = backups(customized)
    assert backup_dir.name.startswith(".orchestra-backup-instructions-20261208093000-")
    backup = backup_dir / "AGENTS.md"
    assert backup.read_bytes() == CUSTOMIZED_CONTRACT.encode("utf-8")
    backup_rel = backup.relative_to(customized).as_posix()
    assert payload["backup_file"] == backup_rel
    assert payload["artifacts"] == [backup_rel, ".claude/STATE.md", "AGENTS.md"]
    # The backup may hold text never committed; it must not ride a `git add -A`.
    assert (backup_dir / ".gitignore").read_text(encoding="utf-8") == "*\n"

    converted = (customized / "AGENTS.md").read_text(encoding="utf-8")
    for heading in ("## Agent Roles", "## Orchestra References"):
        carried = SKELETON.split(f"{heading}\n", 1)[1].split("\n## ", 1)[0].strip()
        assert carried in converted
    assert "never touch billing" not in converted

    state = (customized / ".claude/STATE.md").read_text(encoding="utf-8")
    assert state.startswith(STATE_WITHOUT_PENDING)
    pending = state.split("## Pending Instruction Merge\n", 1)[1]
    assert f"`{backup_rel}`" in pending
    assert "review for merge into AGENTS.md" in pending
    assert payload["pending_merge_recorded"] in pending


def test_adoption_appends_to_an_existing_pending_section(customized: Path) -> None:
    (customized / ".claude/STATE.md").write_text(STATE_WITH_PENDING, encoding="utf-8")

    code, payload = adopt(
        customized, "--apply", "--expect-hash", sha(CUSTOMIZED_CONTRACT)
    )

    assert code == 0, payload
    state = (customized / ".claude/STATE.md").read_text(encoding="utf-8")
    assert state.count("## Pending Instruction Merge") == 1
    pending = state.split("## Pending Instruction Merge\n", 1)[1].split("\n## ")[0]
    entries = [line for line in pending.splitlines() if line.startswith("- ")]
    assert entries[0].startswith("- `CLAUDE.md` backed up")
    assert entries[1] == f"- {payload['pending_merge_recorded']}"
    assert "## Current Feature\n\nKeep me.\n" in state


def test_adoption_with_a_stale_hash_writes_nothing(customized: Path) -> None:
    code, payload = adopt(customized, "--apply", "--expect-hash", "0" * 64)

    assert code == 3
    assert (customized / "AGENTS.md").read_text(encoding="utf-8") == (
        CUSTOMIZED_CONTRACT
    )
    assert (customized / ".claude/STATE.md").read_text(encoding="utf-8") == (
        STATE_WITHOUT_PENDING
    )
    assert backups(customized) == []


def test_adoption_of_a_recognized_file_is_bad_arguments(project: Path) -> None:
    code, payload = adopt(project, "--apply", "--expect-hash", sha(SKELETON))

    assert code == 1
    assert "skeleton" in payload["error"]
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == SKELETON
    assert backups(project) == []


def test_adoption_cannot_resolve_the_pending_merge_in_the_same_run(
    customized: Path,
) -> None:
    """The adoption's own backup record must survive the run that made it."""
    code, payload = adopt(
        customized,
        "--apply",
        "--expect-hash",
        sha(CUSTOMIZED_CONTRACT),
        "--resolve-pending-merge",
        "0" * 64,
    )

    assert code == 1
    assert payload["ok"] is False
    assert backups(customized) == []


def test_adoption_needs_a_valid_reference_skeleton(customized: Path) -> None:
    (customized / REFERENCE_REL).write_text("# Not a skeleton\n", encoding="utf-8")

    code, payload = adopt(
        customized, "--apply", "--expect-hash", sha(CUSTOMIZED_CONTRACT)
    )

    assert code == 2
    assert REFERENCE_REL in payload["error"]
    assert backups(customized) == []


def test_adoption_needs_a_state_file_to_record_the_backup(customized: Path) -> None:
    (customized / ".claude/STATE.md").unlink()

    code, payload = adopt(
        customized, "--apply", "--expect-hash", sha(CUSTOMIZED_CONTRACT)
    )

    assert code == 2
    assert (customized / "AGENTS.md").read_text(encoding="utf-8") == (
        CUSTOMIZED_CONTRACT
    )
    assert backups(customized) == []


# --- the skeleton and the document contract ---------------------------------


def test_reference_skeleton_is_byte_identical_to_the_root_agents_md() -> None:
    """In the template repository the shipped root AGENTS.md is the skeleton,
    and adoption converts from the copy under the skill."""
    assert (REPO_ROOT / REFERENCE_REL).read_bytes() == (
        REPO_ROOT / "AGENTS.md"
    ).read_bytes()


def test_agents_md_document_contract_matches_the_writer_headings() -> None:
    """validate_doc.py's ``agents-md`` contract and the writer's required
    headings are the same list, so the two gates cannot disagree."""
    probe = (
        "import json, sys\n"
        f"sys.path[:0] = [{str(SKILL_DIR)!r}, "
        f"{str(REPO_ROOT / '.claude' / 'skills' / '_shared')!r}]\n"
        "import validate_doc, write_agents_md\n"
        "required, _ = validate_doc.CONTRACTS['agents-md'](set())\n"
        "print(json.dumps([required, list(write_agents_md.REQUIRED_HEADINGS)]))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", probe],
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    contract, writer = json.loads(result.stdout)
    assert [f"## {heading}" for heading in contract] == writer


def test_the_converted_file_passes_the_repository_gates(tmp_path: Path) -> None:
    """A converted AGENTS.md must satisfy check.sh's bootstrap checks and the
    agents-md document contract, not only the writer's own validation.

    The copy leaves out scripts/bootstrap-template-blobs.txt, which is never
    installed into a project: its presence marks the template repository,
    whose root AGENTS.md must stay the shipped skeleton."""
    project = tmp_path / "repo"
    shutil.copytree(
        REPO_ROOT,
        project,
        ignore=shutil.ignore_patterns(
            ".git", ".venv", "*cache*", "logs", "bootstrap-template-blobs.txt"
        ),
    )
    (project / ".claude" / "logs").mkdir()
    subprocess.run(["git", "init", "-q", str(project)], check=True, timeout=60)
    code, payload = run(project, "--input", str(write_input(project, FACTS)), "--apply")
    assert code == 0, payload

    check = subprocess.run(
        ["bash", str(project / "scripts" / "check.sh")],
        capture_output=True,
        text=True,
        timeout=120,
    )
    validate = subprocess.run(
        [
            sys.executable,
            str(project / ".claude/skills/_shared/validate_doc.py"),
            "--contract",
            "agents-md",
            "--file",
            str(project / "AGENTS.md"),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert check.returncode == 0, check.stdout
    assert validate.returncode == 0, validate.stdout
