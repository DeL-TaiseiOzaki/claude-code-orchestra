"""Shared helpers for the installer/updater legacy-cleanup tests.

``build_template`` creates a minimal committed template repository from an
explicit file set plus the live ``scripts/install.sh``, ``scripts/update.sh``,
``scripts/legacy-template-files.txt``, ``scripts/bootstrap-template-blobs.txt``
and the root ``AGENTS.md`` skeleton. It does not copy the rest of the working
tree, so the tests neither read nor depend on any other content of this
repository (in particular not on whether it still contains ``.agents/`` or
``.codex/``).
"""

from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LEGACY_LIST = REPO_ROOT / "scripts" / "legacy-template-files.txt"
LEGACY_FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "legacy_template"
BOOTSTRAP_MANIFEST = REPO_ROOT / "scripts" / "bootstrap-template-blobs.txt"
BOOTSTRAP_FIXTURE_DIR = (
    Path(__file__).resolve().parent / "fixtures" / "bootstrap_template"
)
SCRIPTS_UNDER_TEST = (
    "scripts/install.sh",
    "scripts/update.sh",
    "scripts/legacy-template-files.txt",
    "scripts/bootstrap-template-blobs.txt",
)

# Byte-exact copies of blobs that earlier template versions shipped, keyed by
# the project path they were installed at. The file name is the blob SHA.
LEGACY_FIXTURES: dict[str, str] = {
    ".agents/AGENTS.md": "c8e14f0d9ff8268c182103626de63f55c0696484",
    ".codex/AGENTS.md": "ce1aaf92e87c0a63869f18c96afc78bda435e2bc",
    ".codex/config.toml": "ff965e74bf4b8890739dd8e4e8d27615e35b25f2",
    ".gemini/settings.json": "142940f1205c27318eb41d58c33696c988ba4722",
    ".agents/skills/context-loader/SKILL.md": "284825ea283305163745d7a2b5c7d85cfa037b66",
}
# Symlinks that earlier template versions shipped (path -> target).
LEGACY_LINKS: dict[str, str] = {
    ".codex/skills/design-tracker": "../../.claude/skills/design-tracker",
    ".codex/commands": "../.agent/commands",
}

# Byte-exact root AGENTS.md / CLAUDE.md blobs that earlier template versions
# shipped, keyed by the project path they were installed at. The file name is
# the blob SHA.
BOOTSTRAP_FIXTURES: dict[str, str] = {
    "AGENTS.md": "925990eaa6e8d6e47fea3624820f584d50320aec",
    "CLAUDE.md": "5f61cf8d1de48a38f171f7d7cbbe9d07e0d0e902",
}

# The skeleton is the real one: the updater recognizes it only through the
# manifest, which lists the live skeleton's blob.
SKELETON = (REPO_ROOT / "AGENTS.md").read_bytes()

TEMPLATE_FILES: dict[str, str | bytes] = {
    "VERSION": "9.9.9\n",
    "AGENTS.md": SKELETON,
    ".claude/settings.json": '{"hooks": {}}\n',
    ".claude/STATE.md": "# State\n",
    ".claude/skills/demo-skill/SKILL.md": "# Demo skill\n",
    ".claude/skills/design-tracker/SKILL.md": "# Design tracker\n",
    ".claude/skills/demo-system/SKILL.md": "# Demo CLI plug-in\n",
    ".claude/skills/demo-system/cli.json": '{"cli": "demo"}\n',
    ".claude/hooks/demo_hook.py": "print('hook')\n",
    ".claude/rules/demo-rule.md": "# Demo rule\n",
    ".claude/agents/demo-agent.md": "# Demo agent\n",
    ".claude/docs/INDEX.md": "# Index\n",
    ".claude/docs/change_main.md": "# Change main\n",
    ".claude/docs/CODEX_HANDOFF_PLAYBOOK.md": "# Playbook\n",
    ".claude/docs/DESIGN.md": "# Design\n",
    ".claude/docs/libraries/.gitkeep": "",
    ".claude/docs/plans/.gitkeep": "",
    ".claude/docs/reviews/.gitkeep": "",
    ".claude/docs/research/.gitkeep": "",
    "scripts/check.sh": "#!/usr/bin/env bash\necho 'check'\n",
}

GIT_IDENTITY = (
    "-c",
    "user.email=test@example.com",
    "-c",
    "user.name=Test User",
    "-c",
    "commit.gpgsign=false",
)


def git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *GIT_IDENTITY, *args],
        check=True,
        capture_output=True,
        text=True,
    )


def init_git_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)


def commit_all(repo: Path, message: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)


def make_executable(path: Path) -> None:
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_file(root: Path, relative: str, content: str | bytes) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


def git_blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def legacy_blob(sha: str) -> bytes:
    return (LEGACY_FIXTURE_DIR / f"{sha}.blob").read_bytes()


def legacy_fixture_bytes(project_path: str) -> bytes:
    return legacy_blob(LEGACY_FIXTURES[project_path])


def bootstrap_blob(project_path: str) -> bytes:
    """Return the shipped fixture blob for a root bootstrap path."""
    sha = BOOTSTRAP_FIXTURES[project_path]
    return (BOOTSTRAP_FIXTURE_DIR / f"{sha}.blob").read_bytes()


def plant_legacy_files(project: Path) -> None:
    """Recreate unchanged legacy template files and symlinks in a project."""
    for relative in LEGACY_FIXTURES:
        write_file(project, relative, legacy_fixture_bytes(relative))
    for relative, target in LEGACY_LINKS.items():
        link = project / relative
        link.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(target, link)


def parse_legacy_list(text: str) -> list[tuple[str, str, str]]:
    entries = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        kind, path, value = line.split("\t")
        entries.append((kind, path, value))
    return entries


def build_template(root: Path) -> Path:
    """Create a committed template repo with the live scripts under test."""
    init_git_repo(root)
    for relative, content in TEMPLATE_FILES.items():
        write_file(root, relative, content)
    for relative in SCRIPTS_UNDER_TEST:
        shutil.copyfile(REPO_ROOT / relative, root / relative)
    for relative in ("scripts/install.sh", "scripts/update.sh", "scripts/check.sh"):
        make_executable(root / relative)
    commit_all(root, "template")
    return root


def run_install(
    target: Path, *options: str, script: Path
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(script), "--yes", *options, str(target)],
        check=False,
        capture_output=True,
        text=True,
    )


def run_update(
    project: Path, template: Path, script: Path | None = None
) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "ORCHESTRA_TEMPLATE_REPO": str(template)}
    update_script = script or project / "scripts/update.sh"
    return subprocess.run(
        ["bash", str(update_script), "--yes"],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )


def installed_project(tmp_path: Path) -> tuple[Path, Path]:
    """Return (template, project) with the template installed and committed."""
    template = build_template(tmp_path / "template")
    project = tmp_path / "project"
    init_git_repo(project)
    result = run_install(project, script=template / "scripts/install.sh")
    assert result.returncode == 0, result.stdout + result.stderr
    commit_all(project, "install orchestra")
    return template, project
