"""scripts/update.sh and the project-owned root AGENTS.md.

Root AGENTS.md belongs to the project once /start-project converts it, so the
updater replaces it only while it is a version the template shipped (listed in
scripts/bootstrap-template-blobs.txt) and keeps everything else. CLAUDE.md,
CLAUDE.local.md, and .claude/CLAUDE.md stop Claude Code from loading AGENTS.md,
so the updater backs them up, records each backup under "## Pending Instruction
Merge" in .claude/STATE.md for /start-project, and only then removes them.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest
from orchestra_fixture import (
    BOOTSTRAP_FIXTURE_DIR,
    BOOTSTRAP_FIXTURES,
    BOOTSTRAP_MANIFEST,
    REPO_ROOT,
    SKELETON,
    bootstrap_blob,
    commit_all,
    git,
    git_blob_sha,
    installed_project,
    run_update,
    write_file,
)

UPDATE_SCRIPT = REPO_ROOT / "scripts" / "update.sh"
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install.sh"
PENDING_HEADING = "## Pending Instruction Merge"
REVIEW_LABEL = "project instructions, review for merge into AGENTS.md"
SHARED_BEGIN = "# --- Bootstrap files: shared verbatim by"
SHARED_END = "# --- End of the shared bootstrap functions"
UNRECOGNIZED_ENTRY = "`AGENTS.md` is not a shipped template version"
CUSTOM_CONTRACT = "# Our own contract\n\n- Always ship with a changelog entry.\n"


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, Path]:
    return installed_project(tmp_path)


def state_text(project: Path) -> str:
    return (project / ".claude/STATE.md").read_text(encoding="utf-8")


def backups(project: Path) -> list[Path]:
    return sorted(project.glob(".orchestra-backup-instructions-*"))


def pending_entries(project: Path) -> list[str]:
    """Bullet lines of the pending-merge section, as /start-project reads them."""
    state = state_text(project)
    if PENDING_HEADING not in state:
        return []
    body = state.split(PENDING_HEADING, 1)[1]
    body = re.split(r"^#{1,2} ", body, maxsplit=1, flags=re.MULTILINE)[0]
    return [line[2:] for line in body.splitlines() if line.startswith("- ")]


def converted_agents_md() -> str:
    """The skeleton as /start-project leaves it: project facts filled in, the
    Agent Roles and Orchestra References sections carried forward."""
    skeleton = SKELETON.decode("utf-8")
    converted = skeleton.replace(
        "# Project — Agent Instructions", "# Acme API — Agent Instructions"
    ).replace(
        "_Not initialized — run `/start-project` to convert this file into the\n"
        "project's own instructions._",
        "Acme API serves invoices to the billing team.",
    )
    assert converted != skeleton
    return converted


def shared_block(script: Path) -> str:
    text = script.read_text(encoding="utf-8")
    start = text.index(SHARED_BEGIN)
    return text[start : text.index(SHARED_END, start)]


def tracked(project: Path, path: str) -> bool:
    return bool(git(project, "ls-files", "--", path).stdout.strip())


# --- the manifest and its fixtures ------------------------------------------


def manifest_entries() -> set[tuple[str, str]]:
    entries = set()
    for line in BOOTSTRAP_MANIFEST.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            path, sha = line.split("\t")
            entries.add((path, sha))
    return entries


def test_bootstrap_fixture_blobs_hash_to_their_names_and_are_listed() -> None:
    blobs = sorted(BOOTSTRAP_FIXTURE_DIR.glob("*.blob"))
    entries = manifest_entries()

    assert {blob.stem for blob in blobs} == set(BOOTSTRAP_FIXTURES.values())
    for path, sha in BOOTSTRAP_FIXTURES.items():
        blob = BOOTSTRAP_FIXTURE_DIR / f"{sha}.blob"
        result = subprocess.run(
            ["git", "hash-object", "--no-filters", "--", str(blob)],
            check=True,
            capture_output=True,
            text=True,
        )
        assert result.stdout.strip() == sha
        assert git_blob_sha(blob.read_bytes()) == sha
        assert (path, sha) in entries


def test_manifest_lists_the_shipped_skeleton() -> None:
    """Without its blob in the manifest, every project still on the current
    skeleton would be kept as project content on the next template change."""
    assert ("AGENTS.md", git_blob_sha(SKELETON)) in manifest_entries()


def test_manifest_format_is_valid_and_sorted() -> None:
    text = BOOTSTRAP_MANIFEST.read_text(encoding="utf-8")
    data_lines = [
        line for line in text.splitlines() if line and not line.startswith("#")
    ]

    assert "\r" not in text
    assert data_lines == sorted(set(data_lines), key=lambda line: line.encode())
    for path, sha in manifest_entries():
        assert path in {"AGENTS.md", "CLAUDE.md"}
        assert re.fullmatch(r"[0-9a-f]{40}", sha)


def test_bootstrap_files_are_not_distributed_as_template_files() -> None:
    update_text = UPDATE_SCRIPT.read_text(encoding="utf-8")
    install_text = INSTALL_SCRIPT.read_text(encoding="utf-8")
    safe_files = re.search(r"^SAFE_FILES=\(\n(.*?)^\)", update_text, re.M | re.S)
    owned = re.search(r"^TEMPLATE_OWNED_FILES=\(\n(.*?)^\)", install_text, re.M | re.S)

    assert safe_files and owned
    for listing in (safe_files.group(1), owned.group(1)):
        assert '"AGENTS.md"' not in listing
        assert "bootstrap-template-blobs.txt" not in listing


def test_install_and_update_share_the_bootstrap_functions_verbatim() -> None:
    """Install and update must classify and back up instruction files the same
    way; the shared block is copied into both scripts, never adapted."""
    assert shared_block(INSTALL_SCRIPT) == shared_block(UPDATE_SCRIPT)


# --- root AGENTS.md -----------------------------------------------------------


def test_update_never_rewrites_a_converted_agents_md(setup: tuple[Path, Path]) -> None:
    template, project = setup
    converted = converted_agents_md()
    write_file(project, "AGENTS.md", converted)
    commit_all(project, "convert AGENTS.md")
    write_file(template, "AGENTS.md", SKELETON + b"\nNew skeleton line.\n")
    write_file(template, ".claude/rules/demo-rule.md", "# Demo rule v2\n")
    commit_all(template, "template change")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == converted
    assert "Preserved project-owned AGENTS.md" in result.stdout
    assert (project / ".claude/rules/demo-rule.md").read_text(encoding="utf-8") == (
        "# Demo rule v2\n"
    )
    assert backups(project) == []
    assert pending_entries(project) == []


def test_update_replaces_an_unconverted_known_skeleton(
    setup: tuple[Path, Path],
) -> None:
    template, project = setup
    title = "# Project — Agent Instructions".encode()
    new_skeleton = SKELETON.replace(title, title + b" (v2)")
    assert new_skeleton != SKELETON
    write_file(template, "AGENTS.md", new_skeleton)
    manifest = template / "scripts/bootstrap-template-blobs.txt"
    with manifest.open("a", encoding="utf-8") as handle:
        handle.write(f"AGENTS.md\t{git_blob_sha(new_skeleton)}\n")
    commit_all(template, "new skeleton")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / "AGENTS.md").read_bytes() == new_skeleton
    assert backups(project) == []
    assert pending_entries(project) == []


def test_update_replaces_a_previously_shipped_agents_md_version(
    setup: tuple[Path, Path],
) -> None:
    """Path (b): an unmodified, committed self-contained contract (#92/#93) is
    template content, so it becomes the skeleton with no backup and no entry."""
    template, project = setup
    write_file(project, "AGENTS.md", bootstrap_blob("AGENTS.md"))
    commit_all(project, "an earlier release")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / "AGENTS.md").read_bytes() == SKELETON
    assert "AGENTS.md was a shipped template version" in result.stdout
    assert backups(project) == []
    assert PENDING_HEADING not in state_text(project)


def test_update_keeps_a_customized_contract_and_records_it_once(
    setup: tuple[Path, Path],
) -> None:
    """Path (c): content no template shipped is the project's own. It is kept,
    reported in the summary, and recorded once for /start-project to adopt."""
    template, project = setup
    customized = bootstrap_blob("AGENTS.md") + b"\n- Project rule.\n"
    write_file(project, "AGENTS.md", customized)
    commit_all(project, "customize the contract")

    first = run_update(project, template)
    second = run_update(project, template)

    for result in (first, second):
        assert result.returncode == 0, result.stdout + result.stderr
        summary = result.stdout.split("Kept legacy paths (review manually):")[1]
        assert "AGENTS.md: it is not a shipped template version" in summary
        assert "--adopt-unrecognized" in summary
    assert (project / "AGENTS.md").read_bytes() == customized
    entries = pending_entries(project)
    assert len(entries) == 1
    assert UNRECOGNIZED_ENTRY in entries[0]
    assert "`write_agents_md.py --adopt-unrecognized`" in entries[0]
    assert backups(project) == []


def test_update_saves_a_committed_contract_an_older_updater_overwrote(
    setup: tuple[Path, Path],
) -> None:
    """Earlier updaters overwrote AGENTS.md with no backup. When the working
    tree holds a shipped version but HEAD holds the project's own text, the
    committed text is saved and recorded, once, however often update runs."""
    template, project = setup
    customized = CUSTOM_CONTRACT.encode("utf-8")
    write_file(project, "AGENTS.md", customized)
    commit_all(project, "customize the contract")
    write_file(project, "AGENTS.md", bootstrap_blob("AGENTS.md"))

    first = run_update(project, template)
    second = run_update(project, template)

    assert first.returncode == 0, first.stdout + first.stderr
    assert second.returncode == 0, second.stdout + second.stderr
    assert (project / "AGENTS.md").read_bytes() == SKELETON
    saved = backups(project)
    assert len(saved) == 1
    assert (saved[0] / "AGENTS.md.committed").read_bytes() == customized
    entries = pending_entries(project)
    assert len(entries) == 1
    assert f"blob `{git_blob_sha(customized)}`" in entries[0]
    assert f"`{saved[0].name}/AGENTS.md.committed`" in entries[0]
    assert "saved it to" in first.stdout
    assert "saved it to" not in second.stdout


def test_update_keeps_a_converted_agents_md_that_quotes_a_zone_marker(
    setup: tuple[Path, Path],
) -> None:
    """Converted wins over the zone test, and a bare `@orchestra:` string is not
    a zoned file: nothing was migrated, so nothing may be replaced or claimed."""
    template, project = setup
    converted = converted_agents_md() + "\n- Never add `@orchestra:` markers.\n"
    write_file(project, "AGENTS.md", converted)
    commit_all(project, "convert AGENTS.md")

    first = run_update(project, template)
    second = run_update(project, template)

    for result in (first, second):
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Preserved project-owned AGENTS.md" in result.stdout
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == converted
    assert backups(project) == []
    assert "zones were migrated" not in state_text(project)
    assert pending_entries(project) == []


def test_update_treats_a_marker_mention_without_zones_as_project_content(
    setup: tuple[Path, Path],
) -> None:
    template, project = setup
    custom = CUSTOM_CONTRACT + "- We retired the `@orchestra:` zones long ago.\n"
    write_file(project, "AGENTS.md", custom)
    commit_all(project, "custom contract")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / "AGENTS.md").read_text(encoding="utf-8") == custom
    assert "zones were migrated" not in state_text(project)
    entries = pending_entries(project)
    assert len(entries) == 1
    assert UNRECOGNIZED_ENTRY in entries[0]


def test_update_keeps_a_converted_agents_md_with_crlf_line_endings(
    setup: tuple[Path, Path],
) -> None:
    template, project = setup
    converted = converted_agents_md().replace("\n", "\r\n").encode("utf-8")
    write_file(project, "AGENTS.md", converted)
    commit_all(project, "convert AGENTS.md on Windows")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Preserved project-owned AGENTS.md" in result.stdout
    assert (project / "AGENTS.md").read_bytes() == converted
    assert pending_entries(project) == []
    assert backups(project) == []


def test_update_finds_a_contract_committed_before_the_old_updaters_result(
    setup: tuple[Path, Path],
) -> None:
    """A user who ran the old updater and committed its result (as it advised)
    before the second run still gets the customized text back, from history."""
    template, project = setup
    customized = CUSTOM_CONTRACT.encode("utf-8")
    write_file(project, "AGENTS.md", customized)
    commit_all(project, "customize the contract")
    write_file(project, "AGENTS.md", bootstrap_blob("AGENTS.md"))
    commit_all(project, "chore: update orchestra template (old updater)")

    first = run_update(project, template)
    second = run_update(project, template)

    assert first.returncode == 0, first.stdout + first.stderr
    assert second.returncode == 0, second.stdout + second.stderr
    saved = backups(project)
    assert len(saved) == 1
    assert (saved[0] / "AGENTS.md.committed").read_bytes() == customized
    entries = pending_entries(project)
    assert len(entries) == 1
    assert f"blob `{git_blob_sha(customized)}`" in entries[0]
    assert "saved it to" not in second.stdout


def test_update_does_not_resurface_a_migrated_zoned_agents_md_from_history(
    setup: tuple[Path, Path],
) -> None:
    """A zoned bootstrap in history was migrated and backed up when it was
    replaced; the committed-history safety net must not record it again."""
    template, project = setup
    zoned = (
        "# Old bootstrap\n\n# @orchestra:template-boundary\n\n"
        "## Repository Identity\n\nZoned project.\n\n"
        "# @orchestra:repo-boundary\n\n## Current Project\n\nZoned state.\n"
    )
    write_file(project, "AGENTS.md", zoned)
    commit_all(project, "zoned bootstrap")
    write_file(project, "AGENTS.md", SKELETON)
    commit_all(project, "skeleton")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert backups(project) == []
    assert pending_entries(project) == []


def test_update_stops_the_history_walk_at_a_migrated_zoned_agents_md(
    setup: tuple[Path, Path],
) -> None:
    """A contract older than the zoned bootstrap was superseded by it; the
    walk must end at the zoned file instead of resurfacing that older text."""
    template, project = setup
    write_file(project, "AGENTS.md", "# Ancient contract\n\n- an old rule\n")
    commit_all(project, "ancient contract")
    write_file(
        project,
        "AGENTS.md",
        "# Old bootstrap\n\n# @orchestra:template-boundary\n\nZoned.\n"
        "# @orchestra:repo-boundary\n",
    )
    commit_all(project, "zoned bootstrap")
    write_file(project, "AGENTS.md", SKELETON)
    commit_all(project, "skeleton")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert backups(project) == []
    assert pending_entries(project) == []


def test_update_backup_directories_ignore_themselves(
    setup: tuple[Path, Path],
) -> None:
    """update.sh prints `git add -A`; a backup of an ignored CLAUDE.local.md
    must not be committed even where .gitignore lacks .orchestra-backup-*/."""
    template, project = setup
    gitignore = project / ".gitignore"
    gitignore.write_text(
        "".join(
            line
            for line in gitignore.read_text(encoding="utf-8").splitlines(True)
            if ".orchestra-backup" not in line
        )
        + "CLAUDE.local.md\n",
        encoding="utf-8",
    )
    commit_all(project, "project gitignore without the backup entry")
    write_file(project, "CLAUDE.local.md", "# Private notes\n")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    saved = backups(project)
    assert len(saved) == 1
    assert (saved[0] / ".gitignore").read_text(encoding="utf-8") == "*\n"
    assert (saved[0] / "CLAUDE.local.md").read_text(encoding="utf-8") == (
        "# Private notes\n"
    )
    status = git(project, "status", "--porcelain", "--untracked-files=all").stdout
    assert ".orchestra-backup" not in status


def test_update_backs_up_a_legacy_zoned_agents_md_before_replacing_it(
    setup: tuple[Path, Path],
) -> None:
    template, project = setup
    zoned = (
        "# Old bootstrap\n\n# @orchestra:template-boundary\n\n"
        "## Repository Identity\n\nZoned project.\n\n"
        "# @orchestra:repo-boundary\n\n## Current Project\n\nZoned state.\n"
    )
    write_file(project, "AGENTS.md", zoned)

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / "AGENTS.md").read_bytes() == SKELETON
    saved = backups(project)
    assert (saved[0] / "AGENTS.md").read_text(encoding="utf-8") == zoned
    state = state_text(project)
    assert "Zoned state." in state
    assert "`AGENTS.md` (legacy zoned format; its zones were migrated" in state


def test_update_installs_a_missing_agents_md(setup: tuple[Path, Path]) -> None:
    template, project = setup
    (project / "AGENTS.md").unlink()

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / "AGENTS.md").read_bytes() == SKELETON
    assert backups(project) == []


def test_update_backs_up_a_symlinked_agents_md_and_installs_the_skeleton(
    tmp_path: Path, setup: tuple[Path, Path]
) -> None:
    template, project = setup
    outside = write_file(tmp_path, "outside/AGENTS.md", "# Shared elsewhere\n")
    (project / "AGENTS.md").unlink()
    (project / "AGENTS.md").symlink_to(outside)

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (project / "AGENTS.md").is_symlink()
    assert (project / "AGENTS.md").read_bytes() == SKELETON
    assert outside.read_text(encoding="utf-8") == "# Shared elsewhere\n"
    saved = backups(project)
    assert os.readlink(saved[0] / "AGENTS.md") == str(outside)
    assert f"`AGENTS.md` (a symlink to {outside})" in state_text(project)


# --- files that shadow AGENTS.md ----------------------------------------------


def test_update_backs_up_removes_and_records_claude_instruction_files(
    setup: tuple[Path, Path],
) -> None:
    template, project = setup
    contents = {
        "CLAUDE.md": "# Team rules\n\nAlways write tests.\n",
        "CLAUDE.local.md": "# Mine\n",
        ".claude/CLAUDE.md": "# Nested\n",
    }
    for name, content in contents.items():
        write_file(project, name, content)
    git(project, "add", "CLAUDE.md")
    git(project, "commit", "-qm", "add rules")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    saved = backups(project)
    assert len(saved) == 1
    state = state_text(project)
    assert state.count(PENDING_HEADING) == 1
    for name, content in contents.items():
        assert not (project / name).exists(), name
        assert (saved[0] / name).read_text(encoding="utf-8") == content
        backup_rel = f"{saved[0].name}/{name}"
        assert (
            f"`{name}` backed up to `{backup_rel}` and removed by "
            f"scripts/update.sh ({REVIEW_LABEL})"
        ) in state
        assert f"Backed up {name} to {backup_rel}" in result.stdout
    # A tracked CLAUDE.md is removed from the index too.
    assert not tracked(project, "CLAUDE.md")
    assert "Always write tests." not in state


def test_a_second_update_appends_to_the_pending_merge_section(
    setup: tuple[Path, Path],
) -> None:
    template, project = setup
    write_file(project, "CLAUDE.md", "# one\n")
    assert run_update(project, template).returncode == 0
    with (project / ".claude/STATE.md").open("a", encoding="utf-8") as handle:
        handle.write("\n## Later Notes\n\nKeep this section.\n")
    write_file(project, "CLAUDE.local.md", "# two\n")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    state = state_text(project)
    assert state.count(PENDING_HEADING) == 1
    entries = pending_entries(project)
    assert [entry.split("`")[1] for entry in entries] == [
        "CLAUDE.md",
        "CLAUDE.local.md",
    ]
    assert state.endswith("## Later Notes\n\nKeep this section.\n")


def test_update_labels_a_shipped_claude_md_as_a_template_copy(
    setup: tuple[Path, Path],
) -> None:
    template, project = setup
    write_file(project, "CLAUDE.md", bootstrap_blob("CLAUDE.md"))

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (project / "CLAUDE.md").exists()
    (entry,) = pending_entries(project)
    assert entry.endswith("(template copy, no merge needed)")
    assert (backups(project)[0] / "CLAUDE.md").read_bytes() == bootstrap_blob(
        "CLAUDE.md"
    )


@pytest.mark.parametrize(
    "content",
    [
        "@AGENTS.md\n",
        "@./AGENTS.md",
        "<!-- Loads the Orchestra bootstrap. -->\r\n\r\n  @AGENTS.md  \r\n\r\n",
        "<!-- a --> <!-- b -->\n@AGENTS.md\n",
    ],
    ids=["plain", "dot-slash", "comment-blank-lines-crlf", "two-comments-one-line"],
)
def test_update_keeps_a_claude_md_that_only_imports_agents_md(
    setup: tuple[Path, Path], content: str
) -> None:
    template, project = setup
    write_file(project, "CLAUDE.md", content)

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (project / "CLAUDE.md").read_bytes() == content.encode("utf-8")
    assert "Kept CLAUDE.md: it only imports @AGENTS.md" in result.stdout
    assert backups(project) == []


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("CLAUDE.md", "@AGENTS.md\n- one more rule\n"),
        ("CLAUDE.md", "@AGENTS.md\n@AGENTS.md\n"),
        ("CLAUDE.md", "<!--\nmulti-line comment\n-->\n@AGENTS.md\n"),
        ("CLAUDE.md", "@AGENTS.md <!-- inline comment -->\n"),
        ("CLAUDE.local.md", "@../AGENTS.md\n"),
        (".claude/CLAUDE.md", "@AGENTS.md\n"),
    ],
    ids=[
        "extra-rule",
        "repeated-import",
        "multi-line-comment",
        "inline-comment",
        "other-path",
        "nested",
    ],
)
def test_update_retires_a_file_that_is_more_than_an_agents_md_import(
    setup: tuple[Path, Path], name: str, content: str
) -> None:
    """Only a lone root import is a shim; .claude/CLAUDE.md would import
    .claude/AGENTS.md, so it shadows the root file whatever it holds."""
    template, project = setup
    write_file(project, name, content)

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (project / name).exists()
    assert (backups(project)[0] / name).read_text(encoding="utf-8") == content


def test_update_retires_a_symlinked_instruction_file_but_not_its_target(
    tmp_path: Path, setup: tuple[Path, Path]
) -> None:
    """A CLAUDE.md-family link is backed up as the link itself and removed;
    the file it points to is never followed, rewritten, or deleted."""
    template, project = setup
    outside = write_file(tmp_path, "outside/CLAUDE.md", "# not ours\n")
    (project / "CLAUDE.local.md").symlink_to(outside)

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not os.path.lexists(project / "CLAUDE.local.md")
    assert outside.read_text(encoding="utf-8") == "# not ours\n"
    backup = backups(project)[0] / "CLAUDE.local.md"
    assert backup.is_symlink()
    assert os.readlink(backup) == str(outside)
    (entry,) = pending_entries(project)
    assert entry.endswith(f"(symlink to {outside}; {REVIEW_LABEL})")


def test_update_keeps_a_dangling_instruction_symlink_as_a_link(
    setup: tuple[Path, Path],
) -> None:
    template, project = setup
    (project / "CLAUDE.md").symlink_to("missing-rules.md")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not os.path.lexists(project / "CLAUDE.md")
    backup = backups(project)[0] / "CLAUDE.md"
    assert os.readlink(backup) == "missing-rules.md"
    (entry,) = pending_entries(project)
    assert entry.endswith("(dangling symlink to missing-rules.md)")


def test_update_labels_the_legacy_claude_md_symlink(setup: tuple[Path, Path]) -> None:
    template, project = setup
    (project / "CLAUDE.md").symlink_to("AGENTS.md")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not os.path.lexists(project / "CLAUDE.md")
    assert (project / "AGENTS.md").read_bytes() == SKELETON
    (entry,) = pending_entries(project)
    assert entry.endswith("(legacy symlink to AGENTS.md, no merge needed)")


def test_update_skips_a_directory_named_like_an_instruction_file(
    setup: tuple[Path, Path],
) -> None:
    template, project = setup
    nested = write_file(project, "CLAUDE.md/notes.md", "# Notes\n")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert nested.read_text(encoding="utf-8") == "# Notes\n"
    assert "Skipped CLAUDE.md: it is not a regular file or a symlink." in result.stdout
    assert backups(project) == []


def test_update_records_an_earlier_claude_md_backup_once_and_leaves_it(
    setup: tuple[Path, Path],
) -> None:
    template, project = setup
    earlier = write_file(project, "CLAUDE.md.pre-agents-md.bak", "# Old rules\n")
    shipped = write_file(
        project,
        "CLAUDE.md.pre-agents-md.bak.20260101000000-1",
        bootstrap_blob("CLAUDE.md"),
    )

    first = run_update(project, template)
    second = run_update(project, template)

    assert first.returncode == 0, first.stdout + first.stderr
    assert second.returncode == 0, second.stdout + second.stderr
    assert earlier.read_text(encoding="utf-8") == "# Old rules\n"
    assert shipped.read_bytes() == bootstrap_blob("CLAUDE.md")
    entries = pending_entries(project)
    assert len(entries) == 2
    assert entries[0].startswith("`CLAUDE.md.pre-agents-md.bak` was moved aside")
    assert f"({REVIEW_LABEL})" in entries[0]
    assert entries[1].startswith(f"`{shipped.name}` was moved aside")
    assert "(template copy, no merge needed)" in entries[1]
    assert backups(project) == []


def test_update_warns_about_an_instruction_file_in_a_parent_directory(
    tmp_path: Path, setup: tuple[Path, Path]
) -> None:
    template, project = setup
    ancestor = write_file(tmp_path, "CLAUDE.md", "# Workspace rules\n")

    result = run_update(project, template)

    assert result.returncode == 0, result.stdout + result.stderr
    assert (
        f"{ancestor} (a parent directory) makes Claude Code skip AGENTS.md here."
        in result.stdout
    )
    assert ancestor.read_text(encoding="utf-8") == "# Workspace rules\n"
