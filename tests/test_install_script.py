from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from orchestra_fixture import bootstrap_blob, git_blob_sha, legacy_blob

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install.sh"
SKELETON = (REPO_ROOT / "AGENTS.md").read_bytes()
PENDING_HEADING = "## Pending Instruction Merge"
REVIEW_LABEL = "project instructions, review for merge into AGENTS.md"
# Blob SHAs of files that v1.0.0 shipped and the template no longer does.
V1_CODEX_CONFIG = "ff965e74bf4b8890739dd8e4e8d27615e35b25f2"
V1_AGENTS_ADAPTER = "c8e14f0d9ff8268c182103626de63f55c0696484"
V1_CODEX_ADAPTER = "ce1aaf92e87c0a63869f18c96afc78bda435e2bc"
PIN_WARNING_LINES = (
    "[WARN] .claude/settings.json sets env.CODEX_MODEL={value}, which pins Codex "
    "to one model version.",
    "[WARN] Orchestra now resolves the newest model of the Codex plug-in's family "
    "on every call; remove env.CODEX_MODEL to follow it. This script never edits "
    "settings.json.",
)


def init_git_repo(path: Path) -> None:
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)


def run_install(
    target: Path,
    *options: str,
    script: Path = INSTALL_SCRIPT,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(script), "--yes", *options, str(target)],
        check=False,
        capture_output=True,
        text=True,
    )


def build_template_repo(tmp_path: Path, name: str = "template") -> Path:
    """Copy this repository into a fresh git repo so scripts under test can
    be run against a template source distinct from the live checkout."""
    template = tmp_path / name
    shutil.copytree(
        REPO_ROOT,
        template,
        symlinks=True,
        ignore=shutil.ignore_patterns(
            ".git",
            ".venv",
            ".pytest_cache",
            ".ruff_cache",
            "__pycache__",
        ),
    )
    subprocess.run(["git", "init", "-q", str(template)], check=True)
    subprocess.run(
        ["git", "-C", str(template), "config", "user.email", "test@example.com"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(template), "config", "user.name", "Test User"],
        check=True,
    )
    subprocess.run(["git", "-C", str(template), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(template), "commit", "-qm", "template"], check=True
    )
    return template


def run_update(
    target: Path,
    template: Path,
    *options: str,
    extra_path: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "ORCHESTRA_TEMPLATE_REPO": str(template)}
    if extra_path is not None:
        env["PATH"] = f"{extra_path}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        ["bash", str(target / "scripts/update.sh"), "--yes", *options],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def state_text(target: Path) -> str:
    return (target / ".claude/STATE.md").read_text(encoding="utf-8")


def instruction_backups(target: Path) -> list[Path]:
    return list(target.glob(".orchestra-backup-instructions-*"))


def find_debris(root: Path) -> list[Path]:
    """Locate any leftover stage-and-swap artifacts under root (excluding .git)."""
    debris: list[Path] = []
    for pattern in ("*.orchestra-staging.*", "*.orchestra-old.*"):
        for match in root.rglob(pattern):
            if ".git" in match.relative_to(root).parts:
                continue
            debris.append(match)
    return debris


def test_install_adds_complete_template_without_overwriting_project_version(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    (target / "README.md").write_text("# Existing project\n", encoding="utf-8")
    (target / "VERSION").write_text("9.4.1\n", encoding="utf-8")

    result = run_install(target)

    assert result.returncode == 0, result.stderr
    assert (target / "README.md").read_text(encoding="utf-8") == "# Existing project\n"
    assert (target / "VERSION").read_text(encoding="utf-8") == "9.4.1\n"
    assert (target / ".claude/orchestra-version").read_text(encoding="utf-8") == (
        REPO_ROOT / "VERSION"
    ).read_text(encoding="utf-8")
    assert (target / ".claude/docs/INDEX.md").is_file()
    assert (target / ".claude/docs/change_main.md").is_file()
    # .agents/ and .codex/ belong to the project; the template ships neither.
    assert not (target / ".agents").exists()
    assert (target / ".claude/rules/tiers.md").is_file()
    assert not (target / ".codex").exists()
    # Template policy lives under .claude/rules/; the root file is the skeleton
    # the project converts with /start-project.
    assert (target / ".claude/rules/orchestration.md").is_file()
    assert (target / ".claude/skills/start-project/SKILL.md").is_file()
    assert not (target / ".claude/skills/init").exists()
    assert (target / "AGENTS.md").read_bytes() == SKELETON
    assert (target / ".claude/rules").is_dir()
    assert (target / ".claude/skills").is_dir()
    assert (target / ".claude/agents").is_dir()
    assert (target / ".claude/hooks").is_dir()
    assert (target / "AGENTS.md").is_file()
    assert not (target / "AGENTS.md").is_symlink()
    # Claude Code reads AGENTS.md only when no CLAUDE.md shadows it, so the
    # installer must never create one.
    for name in ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md"):
        assert not (target / name).exists(), name
        assert not (target / name).is_symlink(), name
    assert {path.name for path in (target / ".claude").iterdir()} == {
        "orchestra-version",
        "settings.json",
        "STATE.md",
        "agents",
        "skills",
        "rules",
        "hooks",
        "docs",
        "logs",
        "checkpoints",
    }
    assert not any(path.is_symlink() for path in (target / ".claude").iterdir())
    assert (target / "scripts/install.sh").is_file()
    assert (target / "scripts/update.sh").is_file()
    assert (target / ".claude/settings.json").is_file()
    assert (target / ".claude/docs/research/.gitkeep").is_file()
    assert (target / ".claude/STATE.md").is_file()
    assert "@orchestra:" not in (target / "AGENTS.md").read_text(encoding="utf-8")
    gitignore = (target / ".gitignore").read_text(encoding="utf-8")
    # Ignoring CLAUDE.local.md would hide a file that silently disables AGENTS.md.
    assert "CLAUDE.local.md" not in gitignore
    assert ".claude/logs/" in gitignore
    assert ".claude/checkpoints/" in gitignore
    assert ".orchestra-backup-*/" in gitignore


def test_install_backs_up_and_removes_claude_instruction_files(
    tmp_path: Path,
) -> None:
    """Claude Code skips AGENTS.md while any CLAUDE.md-family file exists, so
    install backs each one up, records it for /start-project, and removes it
    without a prompt, printing where the backup went."""
    target = tmp_path / "project"
    init_git_repo(target)
    contents = {
        "CLAUDE.md": "# Existing instructions\n\nKeep this project rule.\n",
        "CLAUDE.local.md": "# My local notes\n",
        ".claude/CLAUDE.md": "# Nested instructions\n",
    }
    for name, content in contents.items():
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        (target / name).write_text(content, encoding="utf-8")

    result = run_install(target)

    assert result.returncode == 0, result.stderr
    backups = instruction_backups(target)
    assert len(backups) == 1
    state = state_text(target)
    assert state.count(PENDING_HEADING) == 1
    for name, content in contents.items():
        assert not (target / name).exists(), name
        assert (backups[0] / name).read_text(encoding="utf-8") == content
        backup_rel = f"{backups[0].name}/{name}"
        assert f"Backed up {name} to {backup_rel}" in result.stdout
        assert (
            f"`{name}` backed up to `{backup_rel}` and removed by "
            f"scripts/install.sh ({REVIEW_LABEL})"
        ) in state
    # The content stays in the backup; neither the bootstrap nor STATE.md
    # receives a copy of it.
    assert (target / "AGENTS.md").read_bytes() == SKELETON
    assert "Keep this project rule." not in state
    validate = subprocess.run(
        [
            "python3",
            str(target / ".claude/skills/_shared/validate_doc.py"),
            "--contract",
            "state-doc",
            "--file",
            str(target / ".claude/STATE.md"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert validate.returncode == 0, validate.stdout


def test_install_keeps_a_claude_md_that_only_imports_agents_md(tmp_path: Path) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    (target / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")

    result = run_install(target)

    assert result.returncode == 0, result.stderr
    assert (target / "CLAUDE.md").read_text(encoding="utf-8") == "@AGENTS.md\n"
    assert "Kept CLAUDE.md: it only imports @AGENTS.md" in result.stdout
    assert instruction_backups(target) == []
    assert PENDING_HEADING not in state_text(target)


def test_install_backs_up_an_existing_agents_md_before_installing_the_skeleton(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    (target / "AGENTS.md").write_text("# Our Codex notes\n", encoding="utf-8")

    result = run_install(target)

    assert result.returncode == 0, result.stderr
    assert (target / "AGENTS.md").read_bytes() == SKELETON
    backups = instruction_backups(target)
    assert len(backups) == 1
    assert (backups[0] / "AGENTS.md").read_text(
        encoding="utf-8"
    ) == "# Our Codex notes\n"
    assert (
        f"`AGENTS.md` backed up to `{backups[0].name}/AGENTS.md` and replaced by "
        "the skeleton by scripts/install.sh"
    ) in state_text(target)


def test_install_replaces_a_shipped_agents_md_without_a_backup(tmp_path: Path) -> None:
    """A byte-identical copy of a shipped AGENTS.md is template content, so it
    is replaced silently; a converted one belongs to the project and is kept."""
    shipped = tmp_path / "shipped"
    converted = tmp_path / "converted"
    for target in (shipped, converted):
        init_git_repo(target)
    (shipped / "AGENTS.md").write_bytes(bootstrap_blob("AGENTS.md"))
    converted_text = (
        SKELETON.decode("utf-8")
        .replace("# Project — Agent Instructions", "# Acme — Agent Instructions")
        .replace(
            "_Not initialized — run `/start-project` to convert this file into the\n"
            "project's own instructions._",
            "Acme serves invoices.",
        )
    )
    assert converted_text.encode("utf-8") != SKELETON
    (converted / "AGENTS.md").write_text(converted_text, encoding="utf-8")

    shipped_result = run_install(shipped)
    converted_result = run_install(converted)

    assert shipped_result.returncode == 0, shipped_result.stderr
    assert converted_result.returncode == 0, converted_result.stderr
    assert (shipped / "AGENTS.md").read_bytes() == SKELETON
    assert (converted / "AGENTS.md").read_text(encoding="utf-8") == converted_text
    for target in (shipped, converted):
        assert instruction_backups(target) == []
        assert PENDING_HEADING not in state_text(target)


def converted_crlf_agents_md() -> bytes:
    text = (
        SKELETON.decode("utf-8")
        .replace("# Project — Agent Instructions", "# Acme — Agent Instructions")
        .replace(
            "_Not initialized — run `/start-project` to convert this file into the\n"
            "project's own instructions._",
            "Acme serves invoices.",
        )
        .replace(
            "## Commands\n\n_Not initialized", "## Commands\n\n- uv run pytest\n\n_x"
        )
    )
    return text.replace("\n", "\r\n").encode("utf-8")


def test_force_install_keeps_a_converted_agents_md_with_crlf_line_endings(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    assert run_install(target).returncode == 0
    converted = converted_crlf_agents_md()
    (target / "AGENTS.md").write_bytes(converted)

    result = run_install(target, "--force")

    assert result.returncode == 0, result.stderr
    assert (target / "AGENTS.md").read_bytes() == converted
    assert instruction_backups(target) == []
    assert PENDING_HEADING not in state_text(target)


def test_install_backup_directories_ignore_themselves(tmp_path: Path) -> None:
    """Backups may hold never-committed instruction files; each backup
    directory ignores itself, whatever the project's .gitignore says."""
    target = tmp_path / "project"
    init_git_repo(target)
    (target / "CLAUDE.md").write_text("# Team rules\n", encoding="utf-8")
    custom_file = target / ".claude/rules/custom.md"
    custom_file.parent.mkdir(parents=True)
    custom_file.write_text("custom contract\n", encoding="utf-8")

    result = run_install(target, "--force")

    assert result.returncode == 0, result.stderr
    backups = sorted(target.glob(".orchestra-backup-*"))
    assert len(backups) == 2
    for backup in backups:
        assert (backup / ".gitignore").read_text(encoding="utf-8") == "*\n"
    (target / ".gitignore").write_text("", encoding="utf-8")
    status = subprocess.run(
        ["git", "-C", str(target), "status", "--porcelain", "--untracked-files=all"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert ".orchestra-backup" not in status


def test_install_records_an_earlier_claude_md_backup_once_and_leaves_it(
    tmp_path: Path,
) -> None:
    """Earlier releases moved CLAUDE.md aside to CLAUDE.md.pre-agents-md.bak*.
    Those files are recorded for review once, and never moved or rewritten."""
    target = tmp_path / "project"
    init_git_repo(target)
    (target / "CLAUDE.md.pre-agents-md.bak").write_text("first\n", encoding="utf-8")
    (target / "CLAUDE.md").write_text("second\n", encoding="utf-8")

    first = run_install(target)
    second = run_install(target, "--force")

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert (target / "CLAUDE.md.pre-agents-md.bak").read_text(
        encoding="utf-8"
    ) == "first\n"
    state = state_text(target)
    assert state.count("`CLAUDE.md.pre-agents-md.bak`") == 1
    assert (
        "`CLAUDE.md.pre-agents-md.bak` was moved aside by an earlier install or "
        f"update and is left in place ({REVIEW_LABEL})"
    ) in state
    backups = instruction_backups(target)
    assert len(backups) == 1
    assert (backups[0] / "CLAUDE.md").read_text(encoding="utf-8") == "second\n"
    assert list(target.glob("CLAUDE.md.pre-agents-md.bak.*")) == []


def test_install_refuses_template_owned_path_conflicts_by_default(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    custom_file = target / ".claude/rules/custom.md"
    custom_file.parent.mkdir(parents=True)
    custom_file.write_text("custom contract\n", encoding="utf-8")

    result = run_install(target)

    assert result.returncode == 2
    assert "--force" in result.stderr
    assert custom_file.read_text(encoding="utf-8") == "custom contract\n"
    assert not (target / "AGENTS.md").exists()


def test_force_install_backs_up_conflicts_before_replacing_them(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    custom_file = target / ".claude/rules/custom.md"
    custom_file.parent.mkdir(parents=True)
    custom_file.write_text("custom contract\n", encoding="utf-8")

    result = run_install(target, "--force")

    assert result.returncode == 0, result.stderr
    backups = list(target.glob(".orchestra-backup-*"))
    assert len(backups) == 1
    assert (backups[0] / ".claude/rules/custom.md").read_text(
        encoding="utf-8"
    ) == "custom contract\n"
    assert (target / ".claude/docs/INDEX.md").is_file()
    assert not (target / ".claude/rules/custom.md").exists()


def test_install_refuses_to_destroy_existing_native_subagents_and_skills(
    tmp_path: Path,
) -> None:
    """A repo that already uses Claude Code natively keeps its own subagents and
    skills in .claude/. Linking those paths must never silently delete them."""
    target = tmp_path / "project"
    init_git_repo(target)
    existing_agent = target / ".claude/agents/my-agent.md"
    existing_agent.parent.mkdir(parents=True)
    existing_agent.write_text("user's own subagent\n", encoding="utf-8")
    existing_skill = target / ".claude/skills/my-skill/SKILL.md"
    existing_skill.parent.mkdir(parents=True)
    existing_skill.write_text("user's own skill\n", encoding="utf-8")

    result = run_install(target)

    assert result.returncode == 2
    assert "--force" in result.stderr
    assert existing_agent.read_text(encoding="utf-8") == "user's own subagent\n"
    assert existing_skill.read_text(encoding="utf-8") == "user's own skill\n"
    assert not (target / "AGENTS.md").exists()


def test_force_install_backs_up_existing_native_subagents_and_skills(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    existing_agent = target / ".claude/agents/my-agent.md"
    existing_agent.parent.mkdir(parents=True)
    existing_agent.write_text("user's own subagent\n", encoding="utf-8")

    result = run_install(target, "--force")

    assert result.returncode == 0, result.stderr
    backups = list(target.glob(".orchestra-backup-*"))
    assert len(backups) == 1
    assert (backups[0] / ".claude/agents/my-agent.md").read_text(
        encoding="utf-8"
    ) == "user's own subagent\n"
    assert (target / ".claude/agents").is_dir()
    assert not (target / ".claude/agents").is_symlink()
    assert (target / ".claude/agents/general-purpose-opus.md").is_file()


def test_install_skips_python_bytecode_from_the_source_tree(tmp_path: Path) -> None:
    template = build_template_repo(tmp_path)
    for directory in (".claude/skills/_shared", ".claude/hooks"):
        cache = template / directory / "__pycache__"
        cache.mkdir(exist_ok=True)
        (cache / "x.pyc").write_bytes(b"\x00")
    (template / ".claude/hooks/stray.pyc").write_bytes(b"\x00")
    target = tmp_path / "project"
    init_git_repo(target)

    result = run_install(target, script=template / "scripts/install.sh")

    assert result.returncode == 0, result.stderr
    assert (target / ".claude/skills/_shared").is_dir()
    assert list((target / ".claude").rglob("__pycache__")) == []
    assert list((target / ".claude").rglob("*.pyc")) == []


def test_install_retires_a_legacy_claude_md_symlink(tmp_path: Path) -> None:
    """Pre-2.0 installs shipped CLAUDE.md as a symlink to AGENTS.md. Any
    CLAUDE.md now disables AGENTS.md, so the link is backed up as a link and
    removed without a prompt -- never written through."""
    target = tmp_path / "project"
    init_git_repo(target)
    (target / "AGENTS.md").write_text("# Old bootstrap\n", encoding="utf-8")
    (target / "CLAUDE.md").symlink_to("AGENTS.md")

    result = run_install(target)

    assert result.returncode == 0, result.stderr
    assert not (target / "CLAUDE.md").exists()
    assert not (target / "CLAUDE.md").is_symlink()
    backups = instruction_backups(target)
    assert len(backups) == 1
    assert os.readlink(backups[0] / "CLAUDE.md") == "AGENTS.md"
    # The old AGENTS.md is neither shipped nor converted: backed up, replaced.
    assert (backups[0] / "AGENTS.md").read_text(encoding="utf-8") == "# Old bootstrap\n"
    assert (target / "AGENTS.md").read_bytes() == SKELETON
    state = state_text(target)
    assert "legacy symlink to AGENTS.md, no merge needed" in state
    assert "`AGENTS.md` backed up to" in state


def test_install_preserves_existing_settings_and_writes_merge_candidate(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    settings = target / ".claude/settings.json"
    settings.parent.mkdir(parents=True)
    custom_settings = '{"language": "english"}\n'
    settings.write_text(custom_settings, encoding="utf-8")

    result = run_install(target)

    assert result.returncode == 0, result.stderr
    assert settings.read_text(encoding="utf-8") == custom_settings
    candidate = target / ".claude/settings.orchestra.json"
    assert candidate.read_text(encoding="utf-8") == (
        REPO_ROOT / ".claude/settings.json"
    ).read_text(encoding="utf-8")
    assert "settings.orchestra.json" in result.stdout


def test_install_leaves_an_existing_codex_config_alone(tmp_path: Path) -> None:
    """`.codex/config.toml` belongs to the project: the template no longer ships
    one, so install neither rewrites it nor writes a merge candidate beside it."""
    target = tmp_path / "project"
    init_git_repo(target)
    config = target / ".codex/config.toml"
    config.parent.mkdir(parents=True)
    custom_config = b'model_reasoning_effort = "medium"\n'
    config.write_bytes(custom_config)

    result = run_install(target)

    assert result.returncode == 0, result.stderr
    assert config.read_bytes() == custom_config
    assert not (target / ".codex/config.orchestra.toml").exists()
    assert not (target / ".codex/AGENTS.md").exists()
    assert sorted(path.name for path in (target / ".codex").iterdir()) == [
        "config.toml"
    ]


def test_update_never_overwrites_an_edited_codex_config(tmp_path: Path) -> None:
    template = build_template_repo(tmp_path)
    target = tmp_path / "project"
    init_git_repo(target)
    assert run_install(target, script=template / "scripts/install.sh").returncode == 0

    # A v1.0.0 project whose shipped config was edited once.
    shipped = legacy_blob(V1_CODEX_CONFIG)
    edited = shipped.replace(
        b'model_reasoning_effort = "xhigh"', b'model_reasoning_effort = "medium"'
    )
    assert edited != shipped
    config = target / ".codex/config.toml"
    config.parent.mkdir(parents=True)
    config.write_bytes(edited)

    update_result = run_update(target, template)

    assert update_result.returncode == 0, update_result.stderr
    assert config.read_bytes() == edited
    assert "Kept .codex/config.toml" in update_result.stdout


def test_install_refuses_parent_symlink_that_escapes_target(tmp_path: Path) -> None:
    target = tmp_path / "project"
    outside = tmp_path / "outside"
    init_git_repo(target)
    outside.mkdir()
    (target / ".claude").symlink_to(outside, target_is_directory=True)

    result = run_install(target)

    assert result.returncode == 2
    assert "symlinked parent" in result.stderr
    assert list(outside.iterdir()) == []


def test_install_refuses_parent_symlink_that_aliases_inside_target(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    aliased_directory = target / "aliased"
    init_git_repo(target)
    aliased_directory.mkdir()
    (target / ".claude").symlink_to(aliased_directory, target_is_directory=True)

    result = run_install(target)

    assert result.returncode == 2
    assert "symlinked parent" in result.stderr
    assert list(aliased_directory.iterdir()) == []


def test_install_refuses_non_regular_project_file_before_writing(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    (target / "CLAUDE.md").mkdir()

    result = run_install(target)

    assert result.returncode == 2
    assert "regular file" in result.stderr
    assert not (target / "AGENTS.md").exists()


def test_update_uses_namespaced_version_file_and_preserves_project_version(
    tmp_path: Path,
) -> None:
    template = build_template_repo(tmp_path)

    target = tmp_path / "project"
    init_git_repo(target)
    (target / "VERSION").write_text("9.4.1\n", encoding="utf-8")
    install_result = run_install(target, script=template / "scripts/install.sh")
    assert install_result.returncode == 0, install_result.stderr

    (template / "VERSION").write_text("0.3.1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(template), "add", "VERSION"], check=True)
    subprocess.run(
        ["git", "-C", str(template), "commit", "-qm", "release 0.3.1"],
        check=True,
    )

    update_result = run_update(target, template)

    assert update_result.returncode == 0, update_result.stderr
    assert (target / "VERSION").read_text(encoding="utf-8") == "9.4.1\n"
    assert (target / ".claude/orchestra-version").read_text(
        encoding="utf-8"
    ) == "0.3.1\n"


def test_install_creates_real_runtime_directories(tmp_path: Path) -> None:
    target = tmp_path / "project"
    init_git_repo(target)

    result = run_install(target)

    assert result.returncode == 0, result.stderr
    # The runtime is physically owned by .claude/: nothing here is reached
    # through a link, and nothing is duplicated into .agents/ or .codex/.
    assert not any(path.is_symlink() for path in (target / ".claude").iterdir())
    assert not (target / ".agents").exists()
    assert not (target / ".codex").exists()
    assert (target / ".claude/agents/general-purpose-opus.md").is_file()
    assert (target / ".claude/skills/context-loader/SKILL.md").is_file()
    assert ".claude/hooks/" in (target / ".claude/settings.json").read_text(
        encoding="utf-8"
    )


def test_update_removes_unchanged_legacy_runtime_files_and_keeps_edited_ones(
    tmp_path: Path,
) -> None:
    template = build_template_repo(tmp_path)

    target = tmp_path / "project"
    init_git_repo(target)
    install_result = run_install(target, script=template / "scripts/install.sh")
    assert install_result.returncode == 0, install_result.stderr
    subprocess.run(["git", "-C", str(target), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(target), "config", "user.email", "test@example.com"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(target), "config", "user.name", "Test User"], check=True
    )
    subprocess.run(
        ["git", "-C", str(target), "commit", "-qm", "initial install"], check=True
    )

    # Recreate an older shape from byte-exact copies of files the template
    # shipped: these are removed, and the directories they emptied are pruned.
    shipped_files = {
        ".agents/AGENTS.md": V1_AGENTS_ADAPTER,
        ".codex/AGENTS.md": V1_CODEX_ADAPTER,
        ".codex/config.toml": V1_CODEX_CONFIG,
        ".agents/skills/context-loader/SKILL.md": (
            "284825ea283305163745d7a2b5c7d85cfa037b66"
        ),
        ".gemini/settings.json": "142940f1205c27318eb41d58c33696c988ba4722",
    }
    for relative_path, sha in shipped_files.items():
        legacy_path = target / relative_path
        legacy_path.parent.mkdir(parents=True, exist_ok=True)
        legacy_path.write_bytes(legacy_blob(sha))
    # Files whose content the template never shipped are project-owned now:
    # they are kept, and the listed one is reported.
    legacy_runtime = target / ".agents/rules"
    legacy_runtime.mkdir(parents=True)
    (legacy_runtime / "coding-principles.md").write_text("stale\n", encoding="utf-8")
    codex_skills = target / ".codex/skills"
    codex_skills.mkdir()
    (codex_skills / "legacy.md").write_text("legacy\n", encoding="utf-8")
    legacy_project_files = {
        "docs/DESIGN.md": "# Legacy design\n",
        "logs/session.log": "legacy log\n",
        "checkpoints/session.md": "legacy checkpoint\n",
    }
    for relative_path, content in legacy_project_files.items():
        legacy_path = target / ".agents" / relative_path
        legacy_path.parent.mkdir(parents=True, exist_ok=True)
        legacy_path.write_text(content, encoding="utf-8")
    claude_settings = target / ".claude/settings.json"
    claude_settings.write_text(
        claude_settings.read_text(encoding="utf-8").replace(
            ".claude/hooks/", ".agents/hooks/"
        ),
        encoding="utf-8",
    )

    update_result = run_update(target, template)

    assert update_result.returncode == 0, update_result.stderr
    output = update_result.stdout
    for relative_path in shipped_files:
        assert not (target / relative_path).exists(), relative_path
        assert f"Removed unchanged legacy template file {relative_path}" in output
    assert not (target / ".gemini").exists()
    assert not (target / ".agents/skills").exists()
    # Edited or unknown content is never deleted (Q4: per-file, content-guarded).
    assert (legacy_runtime / "coding-principles.md").read_text(
        encoding="utf-8"
    ) == "stale\n"
    assert (codex_skills / "legacy.md").read_text(encoding="utf-8") == "legacy\n"
    assert "Kept .agents/rules/coding-principles.md: content differs" in output
    assert "Kept .codex/skills: it is not the symlink the template shipped" in output
    assert {path.name for path in (target / ".codex").iterdir()} == {"skills"}
    assert (target / ".claude/rules").is_dir()
    assert not (target / ".claude/rules").is_symlink()
    migrated_settings = claude_settings.read_text(encoding="utf-8")
    assert ".claude/hooks/" in migrated_settings
    assert ".agents/hooks/" not in migrated_settings
    # Project-owned data is moved, never deleted.
    for relative_path in ("logs/session.log", "checkpoints/session.md"):
        assert (target / ".claude" / relative_path).read_text(encoding="utf-8") == (
            legacy_project_files[relative_path]
        )
    migration_backups = list(target.glob(".orchestra-backup-native-migration-*"))
    assert len(migration_backups) == 1
    assert (migration_backups[0] / ".agents/docs/DESIGN.md").read_text(
        encoding="utf-8"
    ) == legacy_project_files["docs/DESIGN.md"]


def test_update_migrates_legacy_claude_zones_into_shared_state(tmp_path: Path) -> None:
    template = build_template_repo(tmp_path)
    target = tmp_path / "project"
    init_git_repo(target)
    install_result = run_install(target, script=template / "scripts/install.sh")
    assert install_result.returncode == 0, install_result.stderr

    legacy_state = "## Current Project\n\nKeep this migrated state.\n"
    (target / "CLAUDE.md").write_text(
        "# Old Claude adapter\n\n"
        "# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "# @orchestra:template-boundary\n"
        "# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "## Repository Identity\n\nLegacy project.\n\n"
        "# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "# @orchestra:repo-boundary\n"
        "# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n\n" + legacy_state,
        encoding="utf-8",
    )
    (target / "AGENTS.md").write_text("# Old CLI bootstrap\n", encoding="utf-8")

    update_result = run_update(target, template)

    assert update_result.returncode == 0, update_result.stderr
    # The zones are migrated first; then the file that would shadow AGENTS.md
    # is backed up whole and removed.
    assert not (target / "CLAUDE.md").exists()
    assert not (target / "CLAUDE.md").is_symlink()
    backups = instruction_backups(target)
    assert len(backups) == 1
    assert "Legacy project." in (backups[0] / "CLAUDE.md").read_text(encoding="utf-8")
    migrated = state_text(target)
    assert "Legacy project." in migrated
    assert legacy_state.strip() in migrated
    # An AGENTS.md that is neither shipped nor converted is the project's own:
    # kept as it is and recorded for /start-project to adopt.
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == "# Old CLI bootstrap\n"
    assert "`AGENTS.md` is not a shipped template version" in migrated


def test_update_backs_up_a_plain_claude_md(tmp_path: Path) -> None:
    """Earlier templates installed a real CLAUDE.md with no boundary markers.
    It has nothing to migrate, but it still shadows AGENTS.md."""
    template = build_template_repo(tmp_path)
    target = tmp_path / "project"
    init_git_repo(target)
    install_result = run_install(target, script=template / "scripts/install.sh")
    assert install_result.returncode == 0, install_result.stderr
    (target / "CLAUDE.md").write_text("# Old main contract\n", encoding="utf-8")

    update_result = run_update(target, template)

    assert update_result.returncode == 0, update_result.stderr
    assert not (target / "CLAUDE.md").exists()
    backups = instruction_backups(target)
    assert len(backups) == 1
    assert (backups[0] / "CLAUDE.md").read_text(
        encoding="utf-8"
    ) == "# Old main contract\n"
    assert "Claude Code skips AGENTS.md while it exists" in update_result.stdout
    assert f"`CLAUDE.md` backed up to `{backups[0].name}/CLAUDE.md`" in state_text(
        target
    )


def test_update_leaves_no_stage_and_swap_debris_and_syncs_safe_dirs(
    tmp_path: Path,
) -> None:
    template = build_template_repo(tmp_path)

    target = tmp_path / "project"
    init_git_repo(target)
    install_result = run_install(target, script=template / "scripts/install.sh")
    assert install_result.returncode == 0, install_result.stderr

    marker = "# updated marker for debris test\n"
    (template / ".claude/docs/INDEX.md").write_text(
        (template / ".claude/docs/INDEX.md").read_text(encoding="utf-8") + marker,
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(template), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(template), "commit", "-qm", "bump .agents content"],
        check=True,
    )

    update_result = run_update(target, template)

    assert update_result.returncode == 0, update_result.stderr
    assert find_debris(target) == []
    assert (target / ".claude/docs/INDEX.md").read_text(encoding="utf-8") == (
        template / ".claude/docs/INDEX.md"
    ).read_text(encoding="utf-8")


def test_update_rolls_back_safe_dir_on_mid_swap_failure(tmp_path: Path) -> None:
    template = build_template_repo(tmp_path)

    target = tmp_path / "project"
    init_git_repo(target)
    install_result = run_install(target, script=template / "scripts/install.sh")
    assert install_result.returncode == 0, install_result.stderr

    original_index = (target / ".claude/docs/INDEX.md").read_text(encoding="utf-8")
    original_listing = sorted(
        p.relative_to(target / ".claude/rules")
        for p in (target / ".claude/rules").rglob("*")
    )
    assert original_listing

    marker = "# should never reach the target on a rolled-back update\n"
    (template / ".claude/docs/INDEX.md").write_text(
        (template / ".claude/docs/INDEX.md").read_text(encoding="utf-8") + marker,
        encoding="utf-8",
    )
    subprocess.run(["git", "-C", str(template), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(template), "commit", "-qm", "bump .agents content"],
        check=True,
    )

    # Shim `mv` on PATH to fail specifically on the second (staging -> live)
    # rename of the .claude/rules swap, simulating a crash between the two mv
    # calls in sync_safe_dirs(). Every other invocation delegates to the
    # real mv so the rest of the update proceeds normally.
    shim_dir = tmp_path / "fake-bin"
    shim_dir.mkdir()
    mv_shim = shim_dir / "mv"
    mv_shim.write_text(
        "#!/usr/bin/env bash\n"
        'for arg in "$@"; do\n'
        '    if [[ "${arg}" == *".claude/rules.orchestra-staging."* ]]; then\n'
        '        echo "shim: simulated mid-swap mv failure" >&2\n'
        "        exit 1\n"
        "    fi\n"
        "done\n"
        'exec /bin/mv "$@"\n',
        encoding="utf-8",
    )
    mv_shim.chmod(0o755)

    update_result = run_update(target, template, extra_path=shim_dir)

    assert update_result.returncode != 0
    assert find_debris(target) == []
    restored_listing = sorted(
        p.relative_to(target / ".claude/rules")
        for p in (target / ".claude/rules").rglob("*")
    )
    assert restored_listing == original_listing
    assert (target / ".claude/docs/INDEX.md").read_text(
        encoding="utf-8"
    ) == original_index


def write_settings_with_codex_pin(project: Path, value: str) -> Path:
    settings = project / ".claude/settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(
        '{\n  "env": {\n    "CODEX_MODEL": "' + value + '"\n  }\n}\n',
        encoding="utf-8",
    )
    return settings


def test_install_and_update_warn_about_a_codex_model_pin_without_editing_it(
    tmp_path: Path,
) -> None:
    template = build_template_repo(tmp_path)
    target = tmp_path / "project"
    init_git_repo(target)
    settings = write_settings_with_codex_pin(target, "pinned-model-1")
    pinned = settings.read_bytes()

    install_result = run_install(target, script=template / "scripts/install.sh")
    update_result = run_update(target, template)

    assert install_result.returncode == 0, install_result.stderr
    assert update_result.returncode == 0, update_result.stderr
    expected = [line.format(value="pinned-model-1") for line in PIN_WARNING_LINES]
    for result in (install_result, update_result):
        lines = result.stdout.splitlines()
        start = lines.index(expected[0])
        assert lines[start : start + 2] == expected
    assert settings.read_bytes() == pinned


def test_update_reports_retired_hooks_left_in_settings_without_editing_them(
    tmp_path: Path,
) -> None:
    template = build_template_repo(tmp_path)
    current = tmp_path / "current"
    stale = tmp_path / "stale"
    for project in (current, stale):
        init_git_repo(project)
        result = run_install(project, script=template / "scripts/install.sh")
        assert result.returncode == 0, result.stderr
    stale_settings = stale / ".claude/settings.json"
    stale_settings.write_text(
        '{"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", '
        '"command": "python3 .claude/hooks/agent-router.py"}]}], '
        '"PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", '
        '"command": "python3 .claude/hooks/error-to-codex.py"}]}]}}\n',
        encoding="utf-8",
    )
    stale_bytes = stale_settings.read_bytes()

    current_result = run_update(current, template)
    stale_result = run_update(stale, template)

    assert current_result.returncode == 0, current_result.stderr
    assert "retired hooks" not in current_result.stdout
    assert stale_result.returncode == 0, stale_result.stderr
    assert (
        "[WARN] .claude/settings.json still calls retired hooks: "
        "agent-router.py error-to-codex.py."
    ) in stale_result.stdout.splitlines()
    assert stale_settings.read_bytes() == stale_bytes
    assert (stale / ".claude/hooks/agent-router.py").is_file()


def test_settings_pin_warning_is_silent_without_a_pin_and_flags_unparsed_json(
    tmp_path: Path,
) -> None:
    template = build_template_repo(tmp_path)
    unpinned = tmp_path / "unpinned"
    init_git_repo(unpinned)
    settings = unpinned / ".claude/settings.json"
    settings.parent.mkdir(parents=True)
    settings.write_text('{"env": {"OTHER": "1"}}\n', encoding="utf-8")
    broken = tmp_path / "broken"
    init_git_repo(broken)
    broken_settings = broken / ".claude/settings.json"
    broken_settings.parent.mkdir(parents=True)
    broken_settings.write_text('{"env": {"CODEX_MODEL": "x",}}\n', encoding="utf-8")

    unpinned_result = run_install(unpinned, script=template / "scripts/install.sh")
    broken_result = run_install(broken, script=template / "scripts/install.sh")

    assert unpinned_result.returncode == 0, unpinned_result.stderr
    assert "CODEX_MODEL" not in unpinned_result.stdout
    assert broken_result.returncode == 0, broken_result.stderr
    assert PIN_WARNING_LINES[0].format(value="<unparsed>") in broken_result.stdout
    assert broken_settings.read_text(encoding="utf-8") == (
        '{"env": {"CODEX_MODEL": "x",}}\n'
    )


def test_a_freshly_installed_project_passes_its_own_consistency_check(
    tmp_path: Path,
) -> None:
    """`scripts/check.sh` ships with the template, so it must pass where it lands.

    It passed in this repository and failed in every downstream project:
    `INDEX.md` names `.claude/docs/plans/`, whose marker file is tracked here
    but was absent from both distribution lists, so check 1 reported
    `Missing: .claude/docs/plans/` on a clean install. A check that only holds
    in the repository that authors it is not a check.
    """
    target = tmp_path / "project"
    init_git_repo(target)

    assert run_install(target).returncode == 0

    result = subprocess.run(
        ["bash", str(target / "scripts/check.sh")],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "FAIL" not in result.stdout


def run_check(target: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(target / "scripts/check.sh")],
        check=False,
        capture_output=True,
        text=True,
    )


def test_consistency_check_tolerates_an_agents_md_import_shim(tmp_path: Path) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    assert run_install(target).returncode == 0
    (target / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")

    result = run_check(target)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS: No instruction file shadows AGENTS.md" in result.stdout


def test_consistency_check_fails_on_a_shadow_and_only_warns_about_a_parent(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    assert run_install(target).returncode == 0
    ancestor = tmp_path / "CLAUDE.md"
    ancestor.write_text("# Workspace rules\n", encoding="utf-8")
    # A nested file imports .claude/AGENTS.md, so it shadows the root file.
    (target / ".claude/CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")

    result = run_check(target)

    assert result.returncode == 1
    assert "FAIL: No instruction file shadows AGENTS.md" in result.stdout
    assert ".claude/CLAUDE.md makes Claude Code skip AGENTS.md" in result.stdout
    assert f"WARN: {ancestor} (a parent directory)" in result.stdout
    (target / ".claude/CLAUDE.md").unlink()
    assert run_check(target).returncode == 0


def test_consistency_check_accepts_a_converted_agents_md_with_crlf_line_endings(
    tmp_path: Path,
) -> None:
    """A CRLF checkout of a converted file must not be sent to
    --adopt-unrecognized, which the writer refuses for a converted file."""
    target = tmp_path / "project"
    init_git_repo(target)
    assert run_install(target).returncode == 0
    (target / "AGENTS.md").write_bytes(converted_crlf_agents_md())

    result = run_check(target)

    assert "PASS: Bootstrap references" in result.stdout, result.stdout
    assert "adopt-unrecognized" not in result.stdout


def test_consistency_check_names_the_adoption_step_for_an_unrecognized_agents_md(
    tmp_path: Path,
) -> None:
    target = tmp_path / "project"
    init_git_repo(target)
    assert run_install(target).returncode == 0
    (target / "AGENTS.md").write_text("# Our own contract\n", encoding="utf-8")

    result = run_check(target)

    assert result.returncode == 1
    assert "FAIL: Bootstrap references" in result.stdout
    assert "write_agents_md.py --adopt-unrecognized" in result.stdout


def test_consistency_check_requires_the_skeleton_in_the_manifest_only_where_it_exists(
    tmp_path: Path,
) -> None:
    """The manifest ships with the template repository only. Where it exists,
    the skeleton must be listed in it; downstream, the check does not apply."""
    target = tmp_path / "project"
    init_git_repo(target)
    assert run_install(target).returncode == 0
    assert not (target / "scripts/bootstrap-template-blobs.txt").exists()
    manifest = (REPO_ROOT / "scripts/bootstrap-template-blobs.txt").read_text(
        encoding="utf-8"
    )
    skeleton_line = f"AGENTS.md\t{git_blob_sha(SKELETON)}\n"
    assert skeleton_line in manifest
    (target / "scripts/bootstrap-template-blobs.txt").write_text(
        manifest.replace(skeleton_line, ""), encoding="utf-8"
    )

    unlisted = run_check(target)
    (target / "scripts/bootstrap-template-blobs.txt").write_text(
        manifest, encoding="utf-8"
    )
    listed = run_check(target)

    assert unlisted.returncode == 1
    assert "is not listed in scripts/bootstrap-template-blobs.txt" in unlisted.stdout
    assert listed.returncode == 0, listed.stdout + listed.stderr


def test_consistency_check_fails_a_skill_md_of_16384_bytes_or_more(
    tmp_path: Path,
) -> None:
    """A SKILL.md is loaded whole when its skill runs, so check.sh holds every
    installed skill under 16384 bytes; detail belongs in its references/."""
    target = tmp_path / "project"
    init_git_repo(target)
    assert run_install(target).returncode == 0
    skill_md = target / ".claude/skills/plan-doc/SKILL.md"

    skill_md.write_bytes(b"x" * 16383)
    under = run_check(target)
    assert under.returncode == 0, under.stdout + under.stderr
    assert "PASS: SKILL.md size limit" in under.stdout

    skill_md.write_bytes(b"x" * 16384)
    at_limit = run_check(target)
    assert at_limit.returncode == 1
    assert "FAIL: SKILL.md size limit" in at_limit.stdout
    assert ".claude/skills/plan-doc/SKILL.md is 16384 bytes" in at_limit.stdout


def test_consistency_check_fails_an_unquoted_frontmatter_value_with_a_colon(
    tmp_path: Path,
) -> None:
    """An unquoted description containing ": " is a YAML parse error, and a
    runtime that cannot parse the frontmatter loads the skill without it."""
    target = tmp_path / "project"
    init_git_repo(target)
    assert run_install(target).returncode == 0
    skill_md = target / ".claude/skills/plan-doc/SKILL.md"
    body = "\n# Plan\n"

    skill_md.write_text(
        '---\nname: plan-doc\ndescription: "Writes nothing: quoted is fine."\n---\n'
        + body
    )
    quoted = run_check(target)
    assert quoted.returncode == 0, quoted.stdout + quoted.stderr
    assert "PASS: Frontmatter plain scalars" in quoted.stdout

    skill_md.write_text(
        "---\nname: plan-doc\ndescription: Writes nothing: /catchup does.\n---\n" + body
    )
    unquoted = run_check(target)
    assert unquoted.returncode == 1
    assert "FAIL: Frontmatter plain scalars" in unquoted.stdout
    assert ".claude/skills/plan-doc/SKILL.md line 3" in unquoted.stdout
