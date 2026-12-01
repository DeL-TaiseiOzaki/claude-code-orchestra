"""Content-guarded removal of files earlier templates shipped outside .claude/.

The template no longer manages .agent/, .agents/, .codex/ or .gemini/. The
updater removes a listed path only when it is byte-identical to a version the
template shipped (or is the exact shipped symlink) and keeps everything else.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
from orchestra_fixture import (
    LEGACY_FIXTURE_DIR,
    LEGACY_FIXTURES,
    LEGACY_LINKS,
    LEGACY_LIST,
    REPO_ROOT,
    commit_all,
    git,
    git_blob_sha,
    installed_project,
    legacy_fixture_bytes,
    parse_legacy_list,
    plant_legacy_files,
    run_update,
    write_file,
)

UPDATE_SCRIPT = REPO_ROOT / "scripts" / "update.sh"
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install.sh"
NATIVE_PREFIXES = (".agent/", ".agents/", ".codex/", ".gemini/")
EXCLUDED_PREFIXES = (
    ".agents/docs/",
    ".agents/logs/",
    ".agents/checkpoints/",
    ".agent/docs/",
)
V1_0_0_BLOBS = {
    ("file", ".agents/AGENTS.md", "c8e14f0d9ff8268c182103626de63f55c0696484"),
    ("file", ".codex/AGENTS.md", "ce1aaf92e87c0a63869f18c96afc78bda435e2bc"),
    ("file", ".codex/config.toml", "ff965e74bf4b8890739dd8e4e8d27615e35b25f2"),
}
CONFIG_WARNING = (
    ".codex/config.toml is no longer managed by Orchestra. Codex applies it "
    "only to trusted projects"
)
PROJECT_OWNED_FILES: dict[str, bytes] = {
    ".agents/skills/own-skill/SKILL.md": b"# Own skill\n",
    ".agents/rules/style.md": b"Prefer small functions.\n",
    ".agents/workflows/release.md": b"# Our release workflow\n",
    ".codex/skills/own/SKILL.md": b"# Own Codex skill\n",
    ".codex/config.toml": b'model_reasoning_effort = "high"\n',
    ".gemini/config.json": b'{"theme": "dark"}\n',
}


def bash_array_entries(script: Path, name: str) -> list[str]:
    text = script.read_text(encoding="utf-8")
    match = re.search(rf"^{name}=\(\n(.*?)^\)", text, re.MULTILINE | re.DOTALL)
    assert match, f"{name} not found in {script}"
    return re.findall(r'^\s*"([^"]*)"\s*$', match.group(1), re.MULTILINE)


def legacy_entries() -> list[tuple[str, str, str]]:
    return parse_legacy_list(LEGACY_LIST.read_text(encoding="utf-8"))


def tracked_files(project: Path, *paths: str) -> list[str]:
    return git(project, "ls-files", "--", *paths).stdout.split()


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, Path]:
    return installed_project(tmp_path)


# --- the list and its fixtures ----------------------------------------------


def test_legacy_fixture_blobs_hash_to_their_names() -> None:
    blobs = sorted(LEGACY_FIXTURE_DIR.glob("*.blob"))

    assert {blob.stem for blob in blobs} == set(LEGACY_FIXTURES.values())
    for blob in blobs:
        result = subprocess.run(
            ["git", "hash-object", "--no-filters", "--", str(blob)],
            check=True,
            capture_output=True,
            text=True,
        )
        assert result.stdout.strip() == blob.stem
        assert git_blob_sha(blob.read_bytes()) == blob.stem


def test_legacy_fixtures_and_links_are_listed() -> None:
    entries = set(legacy_entries())

    for relative, sha in LEGACY_FIXTURES.items():
        assert ("file", relative, sha) in entries, relative
    for relative, target in LEGACY_LINKS.items():
        assert ("link", relative, target) in entries, relative


def test_legacy_list_format_is_valid_sorted_and_scoped() -> None:
    text = LEGACY_LIST.read_text(encoding="utf-8")
    data_lines = [
        line for line in text.splitlines() if line and not line.startswith("#")
    ]
    entries = legacy_entries()

    assert "\r" not in text
    assert data_lines == sorted(set(data_lines), key=lambda line: line.encode())
    for kind, path, value in entries:
        assert kind in {"file", "link"}, path
        assert path.startswith(NATIVE_PREFIXES), path
        assert not path.startswith(EXCLUDED_PREFIXES), path
        assert path != ".agents/STATE.md"
        assert not re.search(r"\s|\.\.", path), path
        if kind == "file":
            assert re.fullmatch(r"[0-9a-f]{40}", value), path
        else:
            assert value and not re.search(r"\s", value), path
    assert set(entries) >= V1_0_0_BLOBS


def test_legacy_list_covers_every_config_toml_blob_as_merge_candidate() -> None:
    entries = legacy_entries()

    config = {v for k, p, v in entries if (k, p) == ("file", ".codex/config.toml")}
    candidate = {
        v for k, p, v in entries if (k, p) == ("file", ".codex/config.orchestra.toml")
    }

    assert config
    assert candidate == config


def test_no_listed_legacy_path_ships_in_the_template() -> None:
    shipped = sorted(
        {path for _, path, _ in legacy_entries() if os.path.lexists(REPO_ROOT / path)}
    )

    assert shipped == []


def test_scripts_no_longer_manage_native_cli_directories() -> None:
    managed = [
        *bash_array_entries(UPDATE_SCRIPT, "SAFE_DIRS"),
        *bash_array_entries(UPDATE_SCRIPT, "SAFE_FILES"),
        *bash_array_entries(UPDATE_SCRIPT, "SETTINGS_FILES"),
        *bash_array_entries(INSTALL_SCRIPT, "TEMPLATE_OWNED_DIRS"),
        *bash_array_entries(INSTALL_SCRIPT, "TEMPLATE_OWNED_FILES"),
        *bash_array_entries(INSTALL_SCRIPT, "NATIVE_SETTINGS"),
        *bash_array_entries(INSTALL_SCRIPT, "GITIGNORE_ENTRIES"),
    ]
    update_text = UPDATE_SCRIPT.read_text(encoding="utf-8")
    install_text = INSTALL_SCRIPT.read_text(encoding="utf-8")

    assert not [
        path for path in managed if path.startswith((".agent", ".codex", ".gemini"))
    ]
    # The list is read from the fetched template and never distributed.
    assert "scripts/legacy-template-files.txt" not in managed
    assert "DEPRECATED_PATHS" not in update_text
    assert "LEGACY_RUNTIME_PATHS" not in install_text
    assert (
        "rm -rf"
        not in update_text.split("cleanup_legacy_template_files() {")[1].split("\n}\n")[
            0
        ]
    )


# --- updater behaviour ------------------------------------------------------


def test_update_preserves_project_owned_native_folders(
    setup: tuple[Path, Path],
) -> None:
    # Arrange
    template, project = setup
    for relative, content in PROJECT_OWNED_FILES.items():
        write_file(project, relative, content)
    commit_all(project, "project-owned native content")

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    for relative, content in PROJECT_OWNED_FILES.items():
        assert (project / relative).read_bytes() == content, relative
    assert "[WARN] Kept .codex/config.toml: content differs" in result.stdout
    assert CONFIG_WARNING in result.stdout
    assert "REMOVED" not in result.stdout


@pytest.mark.parametrize("tracked", [True, False], ids=["tracked", "untracked"])
def test_update_removes_unchanged_legacy_files_and_prunes_empty_dirs(
    setup: tuple[Path, Path], tracked: bool
) -> None:
    # Arrange
    template, project = setup
    plant_legacy_files(project)
    write_file(
        project,
        ".codex/config.orchestra.toml",
        legacy_fixture_bytes(".codex/config.toml"),
    )
    sibling = write_file(project, ".codex/prompts/own.md", "# Own prompt\n")
    if tracked:
        commit_all(project, "legacy layout")

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    for relative in [*LEGACY_FIXTURES, *LEGACY_LINKS, ".codex/config.orchestra.toml"]:
        assert not os.path.lexists(project / relative), relative
        assert f"Removed unchanged legacy template file {relative}" in result.stdout
    assert not (project / ".agents").exists()
    assert not (project / ".gemini").exists()
    assert not (project / ".codex/skills").exists()
    assert sorted(p.name for p in (project / ".codex").iterdir()) == ["prompts"]
    assert sibling.read_text(encoding="utf-8") == "# Own prompt\n"
    assert "Kept" not in result.stdout
    assert (project / ".claude/skills/design-tracker/SKILL.md").is_file()
    if tracked:
        assert tracked_files(project, ".agents", ".codex", ".gemini") == [
            ".codex/prompts/own.md"
        ]


def test_update_keeps_modified_legacy_files_and_warns(setup: tuple[Path, Path]) -> None:
    # Arrange
    template, project = setup
    edited_config = legacy_fixture_bytes(".codex/config.toml") + b'model = "x"\n'
    edited_agents = b"# Our own Antigravity contract\n"
    write_file(project, ".codex/config.toml", edited_config)
    write_file(project, ".agents/AGENTS.md", edited_agents)
    link = project / ".codex/skills/design-tracker"
    link.parent.mkdir(parents=True)
    os.symlink("../../custom/design-tracker", link)

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / ".codex/config.toml").read_bytes() == edited_config
    assert (project / ".agents/AGENTS.md").read_bytes() == edited_agents
    assert os.readlink(link) == "../../custom/design-tracker"
    assert "[WARN] Kept .codex/config.toml: content differs" in result.stdout
    assert CONFIG_WARNING in result.stdout
    assert "[WARN] Kept .agents/AGENTS.md: content differs" in result.stdout
    assert (
        "[WARN] Kept .codex/skills/design-tracker: symlink target "
        "'../../custom/design-tracker' was never shipped by the template"
    ) in result.stdout
    summary = result.stdout.split("Kept legacy paths (review manually):")[1]
    assert ".agents/AGENTS.md: content differs from every version" in summary
    assert ".codex/config.toml: content differs from every version" in summary


def test_update_does_not_follow_symlinks_pointing_outside(
    tmp_path: Path, setup: tuple[Path, Path]
) -> None:
    # Arrange
    template, project = setup
    outside = tmp_path / "outside"
    shipped_config = legacy_fixture_bytes(".codex/config.toml")
    shipped_settings = legacy_fixture_bytes(".gemini/settings.json")
    outside_config = write_file(outside, "config.toml", shipped_config)
    outside_settings = write_file(outside, "settings.json", shipped_settings)
    (project / ".codex").symlink_to(outside, target_is_directory=True)
    (project / ".gemini").mkdir()
    (project / ".gemini/settings.json").symlink_to(outside_settings)

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert outside_config.read_bytes() == shipped_config
    assert outside_settings.read_bytes() == shipped_settings
    assert (project / ".codex").is_symlink()
    assert (project / ".gemini/settings.json").is_symlink()
    assert (
        "Kept .codex/config.toml: a parent directory is a symlink (not followed)"
        in result.stdout
    )
    assert (
        "Kept .gemini/settings.json: it is a symlink, not a file shipped by the "
        "template (not followed)"
    ) in result.stdout


def test_update_keeps_a_real_directory_where_a_symlink_was_shipped(
    setup: tuple[Path, Path],
) -> None:
    # Arrange: .codex/skills was shipped as a symlink; here it is a real
    # directory that also holds a project skill.
    template, project = setup
    own = write_file(project, ".codex/skills/own/SKILL.md", "# Own\n")
    os.symlink(
        "../../.claude/skills/design-tracker", project / ".codex/skills/design-tracker"
    )

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert own.read_text(encoding="utf-8") == "# Own\n"
    assert not os.path.lexists(project / ".codex/skills/design-tracker")
    assert (
        "Kept .codex/skills: it is not the symlink the template shipped"
        in result.stdout
    )


def test_update_prunes_a_real_directory_left_empty_without_warning(
    setup: tuple[Path, Path],
) -> None:
    # Arrange: older layouts shipped .codex/skills as a real directory that
    # held only the design-tracker symlink.
    template, project = setup
    (project / ".codex/skills").mkdir(parents=True)
    os.symlink(
        "../../.claude/skills/design-tracker", project / ".codex/skills/design-tracker"
    )

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (project / ".codex").exists()
    assert "Kept" not in result.stdout


def test_update_keeps_a_directory_at_a_listed_file_path(
    setup: tuple[Path, Path],
) -> None:
    # Arrange
    template, project = setup
    nested = write_file(project, ".agents/AGENTS.md/notes.md", "# Notes\n")

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert nested.read_text(encoding="utf-8") == "# Notes\n"
    assert "Kept .agents/AGENTS.md: it is not a regular file" in result.stdout


def test_update_without_a_legacy_list_skips_cleanup(setup: tuple[Path, Path]) -> None:
    # Arrange
    template, project = setup
    (template / "scripts/legacy-template-files.txt").unlink()
    commit_all(template, "drop legacy list")
    plant_legacy_files(project)

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Template has no legacy file list; skipping legacy cleanup." in result.stdout
    for relative in LEGACY_FIXTURES:
        assert (project / relative).read_bytes() == legacy_fixture_bytes(relative)


def test_update_refuses_unsafe_legacy_list_entries(
    tmp_path: Path, setup: tuple[Path, Path]
) -> None:
    # Arrange: every entry names a file whose content matches the listed SHA,
    # so only the path validation stands between it and removal.
    template, project = setup
    content = b"victim\n"
    sha = git_blob_sha(content)
    victim = write_file(tmp_path, "victim.txt", content)
    in_root = write_file(project, "notdot.txt", content)
    write_file(project, ".agents/inner/keep.txt", content)
    entries = [
        f"file\t{victim}\t{sha}",
        f"file\t../victim.txt\t{sha}",
        f"file\t.agents/../../victim.txt\t{sha}",
        f"file\tnotdot.txt\t{sha}",
        f"file\t.\t{sha}",
        "file\t.agents/inner/keep.txt\tnot-a-sha",
        "link\t.agents\t../elsewhere",
        "bogus line without tabs",
    ]
    write_file(template, "scripts/legacy-template-files.txt", "\n".join(entries) + "\n")
    commit_all(template, "hostile legacy list")

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert victim.read_bytes() == content
    assert in_root.read_bytes() == content
    assert (project / ".agents/inner/keep.txt").read_bytes() == content
    assert (project / ".agents").is_dir()
    assert "REMOVED" not in result.stdout
    for fragment in ("is absolute", "contains '..'", "does not start with '.'"):
        assert fragment in result.stderr, fragment
    assert "Malformed blob SHA" in result.stderr
    assert "Malformed legacy list line" in result.stderr


def test_update_runs_legacy_cleanup_after_migrating_project_data(
    setup: tuple[Path, Path],
) -> None:
    # Arrange: .agents/docs is project data. It is migrated, never removed,
    # and the shipped adapter beside it is removed afterwards.
    template, project = setup
    write_file(project, ".agents/docs/notes.md", "# Our notes\n")
    write_file(project, ".agents/AGENTS.md", legacy_fixture_bytes(".agents/AGENTS.md"))

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / ".claude/docs/notes.md").read_text(encoding="utf-8") == (
        "# Our notes\n"
    )
    assert not (project / ".agents").exists()


# --- project-added CLI plug-ins under .claude/skills ------------------------

PLUGIN_FILES: dict[str, bytes] = {
    ".claude/skills/grok-system/SKILL.md": b"# Grok plug-in\n",
    ".claude/skills/grok-system/cli.json": b'{"schema": 1, "cli": "grok"}\n',
    ".claude/skills/grok-system/extra/notes.md": b"notes\n",
}


def tree_snapshot(root: Path) -> dict[str, bytes | str]:
    """Map every entry below root to its bytes, link target, or 'dir'."""
    snapshot: dict[str, bytes | str] = {}
    for path in sorted(root.rglob("*")):
        relative = str(path.relative_to(root))
        if path.is_symlink():
            snapshot[relative] = "link:" + os.readlink(path)
        elif path.is_dir():
            snapshot[relative] = "dir"
        else:
            snapshot[relative] = path.read_bytes()
    return snapshot


def test_update_keeps_a_project_added_cli_plugin(setup: tuple[Path, Path]) -> None:
    # Arrange
    template, project = setup
    for relative, content in PLUGIN_FILES.items():
        write_file(project, relative, content)

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    for relative, content in PLUGIN_FILES.items():
        assert (project / relative).read_bytes() == content, relative
    assert "[INFO] Kept project plug-in: .claude/skills/grok-system/" in result.stdout
    summary = result.stdout.split("Kept project plug-ins:")[1]
    assert ".claude/skills/grok-system/" in summary
    assert (project / ".claude/skills/demo-skill/SKILL.md").is_file()


def test_update_still_drops_a_project_skill_without_cli_json(
    setup: tuple[Path, Path],
) -> None:
    # Arrange: unchanged upstream semantics; only plug-ins are carried over.
    template, project = setup
    write_file(project, ".claude/skills/own-skill/SKILL.md", "# Own skill\n")

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert not (project / ".claude/skills/own-skill").exists()
    assert "Kept project plug-in" not in result.stdout


def test_update_replaces_an_edited_template_shipped_plugin(
    setup: tuple[Path, Path],
) -> None:
    # Arrange
    template, project = setup
    write_file(project, ".claude/skills/demo-system/cli.json", '{"cli": "edited"}\n')
    write_file(project, ".claude/skills/demo-system/local.md", "# Local\n")

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / ".claude/skills/demo-system").is_dir()
    assert tree_snapshot(project / ".claude/skills/demo-system") == tree_snapshot(
        template / ".claude/skills/demo-system"
    )
    assert "Kept project plug-in" not in result.stdout


def test_update_does_not_carry_over_symlinked_plugins(
    tmp_path: Path, setup: tuple[Path, Path]
) -> None:
    # Arrange: one plug-in directory is a symlink to outside the project, and
    # another plug-in's cli.json is a symlink to an outside file.
    template, project = setup
    outside = tmp_path / "outside"
    outside_plugin = outside / "linked-system"
    write_file(outside_plugin, "cli.json", '{"cli": "linked"}\n')
    write_file(outside_plugin, "SKILL.md", "# Linked\n")
    outside_cli = write_file(outside, "cli.json", '{"cli": "half"}\n')
    before = tree_snapshot(outside)
    (project / ".claude/skills/linked-system").symlink_to(
        outside_plugin, target_is_directory=True
    )
    write_file(project, ".claude/skills/half-system/SKILL.md", "# Half\n")
    (project / ".claude/skills/half-system/cli.json").symlink_to(outside_cli)

    # Act
    result = run_update(project, template)

    # Assert
    assert result.returncode == 0, result.stdout + result.stderr
    assert not os.path.lexists(project / ".claude/skills/linked-system")
    assert not os.path.lexists(project / ".claude/skills/half-system")
    assert tree_snapshot(outside) == before
    assert "Not keeping .claude/skills/linked-system: it is a symlink" in result.stdout
    assert "Not keeping .claude/skills/half-system/: its cli.json is a symlink" in (
        result.stdout
    )
    assert "Kept project plug-in" not in result.stdout


def test_update_rolls_back_skills_with_a_kept_plugin_on_mid_swap_failure(
    tmp_path: Path, setup: tuple[Path, Path]
) -> None:
    # Arrange
    template, project = setup
    for relative, content in PLUGIN_FILES.items():
        write_file(project, relative, content)
    write_file(project, ".claude/skills/demo-skill/SKILL.md", "# Local edit\n")
    original = tree_snapshot(project / ".claude/skills")
    shim_dir = tmp_path / "fake-bin"
    mv_shim = write_file(
        shim_dir,
        "mv",
        "#!/usr/bin/env bash\n"
        'for arg in "$@"; do\n'
        '    if [[ "${arg}" == *".claude/skills.orchestra-staging."* ]]; then\n'
        '        echo "shim: simulated mid-swap mv failure" >&2\n'
        "        exit 1\n"
        "    fi\n"
        "done\n"
        'exec /bin/mv "$@"\n',
    )
    mv_shim.chmod(0o755)
    env = {
        **os.environ,
        "ORCHESTRA_TEMPLATE_REPO": str(template),
        "PATH": f"{shim_dir}{os.pathsep}{os.environ['PATH']}",
    }

    # Act
    result = subprocess.run(
        ["bash", str(project / "scripts/update.sh"), "--yes"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )

    # Assert
    assert result.returncode != 0
    assert "Kept project plug-in: .claude/skills/grok-system/" in result.stdout
    assert tree_snapshot(project / ".claude/skills") == original
    debris = [
        path
        for pattern in ("*.orchestra-staging.*", "*.orchestra-old.*")
        for path in (project / ".claude").glob(pattern)
    ]
    assert debris == []
