import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
# One root contract: the main-agent orchestration policy and the CLI-executor
# contract were merged into AGENTS.md, and CLAUDE.md was deleted. Claude Code
# reads AGENTS.md directly only while no CLAUDE.md shadows it.
CONTRACT_PATH = REPO_ROOT / "AGENTS.md"
SHADOWING_CLAUDE_FILES = ("CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md")
SHARED_RUNTIME_DIRS = (
    "rules",
    "skills",
    "agents",
    "hooks",
    "docs",
    "logs",
    "checkpoints",
)

REQUIRED_HEADINGS = (
    "## Mission",
    "## Non-Goals",
    "## Agent Topology",
    "## Routing Policy",
    "## Skill Catalog",
    "## Execution Patterns",
    "## Context and Document Ownership",
    "## Quality Gates",
    "## Language Protocol",
    "## Native Runtime Boundary",
)


def count_headings(content: str, heading: str) -> int:
    """Count `heading` only where it is a real heading line.

    The contract quotes its own section names inline (``see `## Cross-CLI
    Subagent Invocation` below``), so a substring count reads a cross-reference
    as a duplicate section. This mirrors check.sh's `grep -Fxq`.
    """
    return len(re.findall(rf"^{re.escape(heading)}$", content, re.MULTILINE))


def read_repo_file(relative_path: str) -> str:
    return (REPO_ROOT / relative_path).read_text(encoding="utf-8")


def assert_references_in_order(content: str, references: tuple[str, ...]) -> None:
    positions = [content.index(reference) for reference in references]
    assert positions == sorted(positions)


def test_root_contract_is_the_main_agent_orchestration_contract() -> None:
    """The main-agent policy sections used to live in CLAUDE.md; they are now
    the first half of the single root AGENTS.md."""
    assert CONTRACT_PATH.is_file()
    assert not CONTRACT_PATH.is_symlink()
    content = CONTRACT_PATH.read_text(encoding="utf-8")

    for heading in REQUIRED_HEADINGS:
        assert count_headings(content, heading) == 1


def test_root_contract_is_concise_complete_instruction_file() -> None:
    content = read_repo_file("AGENTS.md")

    # The cap is 400 rather than the 150 that bounded the pre-merge router:
    # one file now carries both contracts. It is a ceiling, not a target.
    assert len(content.splitlines()) <= 400
    for reference in (
        ".claude/rules/",
        ".claude/skills/",
        ".claude/agents/",
        ".claude/STATE.md",
        ".claude/docs/DESIGN.md",
    ):
        assert reference in content
    assert "Japanese" in content
    assert ".claude/docs/change_main.md" in content
    assert "Claude Code" in content
    assert "verify" in content.lower()
    assert "@orchestra:" not in content
    assert not (REPO_ROOT / ".claude/rules/orchestration.md").exists()


def test_root_contract_catalogs_every_bundled_agent_and_skill() -> None:
    content = read_repo_file("AGENTS.md")
    agent_names = {
        path.stem for path in (REPO_ROOT / ".claude" / "agents").glob("*.md")
    }
    skill_names = {
        path.parent.name
        for path in (REPO_ROOT / ".claude" / "skills").glob("*/SKILL.md")
    }

    assert agent_names
    assert skill_names
    assert all(f"`{name}`" in content for name in agent_names | skill_names)


def test_root_agents_md_is_the_self_contained_cli_contract() -> None:
    """Every CLI runtime auto-loads root AGENTS.md and nothing else. When it was
    a thin router, a delegated Codex run loaded a pointer instead of the
    cross-CLI rules and the completion guardrails it is bound by — so the
    sections a delegated run depends on must be in this file, not behind a link.

    The same argument later applied to the main-agent half: CLAUDE.md was merged
    in and deleted, so this file now carries REQUIRED_HEADINGS too. Those
    headings were once asserted *absent* here — the design changed, the check
    was not loosened."""
    assert CONTRACT_PATH.is_file()
    assert not CONTRACT_PATH.is_symlink()
    content = CONTRACT_PATH.read_text(encoding="utf-8")

    for section in (
        "## Required Response Structure",
        "## Handoff Rules",
        "## Cross-CLI Subagent Invocation",
        "## Guardrails (Completion Verification)",
    ):
        assert count_headings(content, section) == 1
    for route in (
        ".claude/skills/codex-system/SKILL.md",
        ".claude/skills/antigravity-system/SKILL.md",
        ".claude/rules/tiers.md",
    ):
        assert route in content
    # The template ships no native CLI directory, so the contract must not
    # route through one, and must not mention the retired model pin.
    for retired in (
        ".codex/AGENTS.md",
        ".agents/AGENTS.md",
        ".codex/config.toml",
        "CODEX_MODEL",
    ):
        assert retired not in content, f"AGENTS.md still mentions {retired}"
    for policy_heading in REQUIRED_HEADINGS:
        assert policy_heading in content


def test_no_claude_md_shadows_the_root_contract() -> None:
    """Claude Code loads root AGENTS.md directly only while no CLAUDE.md sits in
    the working directory or above it. It reads the first CLAUDE.md it finds
    instead and silently stops loading AGENTS.md — no warning, no error — so the
    main agent would run without its contract. This invariant is what makes the
    single-root-contract design work."""
    for relative_path in SHADOWING_CLAUDE_FILES:
        path = REPO_ROOT / relative_path
        assert not path.exists(), f"{relative_path} shadows root AGENTS.md"
        assert not path.is_symlink(), f"{relative_path} shadows root AGENTS.md"


def test_contract_files_are_real_files_not_symlinks() -> None:
    """The layout is symlink-free by design: a checkout on a filesystem or CI
    runner that does not honour symlinks must still carry every contract."""
    for relative_path in (
        "AGENTS.md",
        ".claude/STATE.md",
        ".claude/rules/tiers.md",
        ".claude/docs/INDEX.md",
        ".claude/docs/change_main.md",
        ".claude/skills/codex-system/SKILL.md",
        ".claude/skills/codex-system/cli.json",
        ".claude/skills/antigravity-system/SKILL.md",
        ".claude/skills/antigravity-system/cli.json",
    ):
        path = REPO_ROOT / relative_path
        assert path.is_file()
        assert not path.is_symlink()


def test_shared_runtime_content_is_canonical_under_claude() -> None:
    for directory_name in SHARED_RUNTIME_DIRS:
        canonical = REPO_ROOT / ".claude" / directory_name
        assert canonical.is_dir()
        assert not canonical.is_symlink()


def test_main_agent_change_runbook_is_present_but_not_mandatory_read() -> None:
    content = read_repo_file(".claude/docs/change_main.md")

    for heading in (
        "## Meaning of Main Agent",
        "## Invariants",
        "## Change Procedure",
        "## Validation",
        "## Rollback",
    ):
        assert heading in content
    assert "Claude Code" in read_repo_file(".claude/STATE.md")


def test_template_ships_no_native_cli_directories() -> None:
    """The template ships no `.agents/`, `.codex/`, `.gemini/` (or the legacy
    `.agent/`): each external CLI is a plug-in under `.claude/skills/`, and the
    native folders are project-owned. Downstream projects may keep their own
    files there, which is why scripts/check.sh does not police them and this
    template-only invariant lives in pytest."""
    for native_dir in (".agents", ".codex", ".gemini", ".agent"):
        path = REPO_ROOT / native_dir
        assert not path.exists(), f"template must not ship {native_dir}/"
        assert not path.is_symlink(), f"template must not ship {native_dir}"

    claude_entries = {path.name for path in (REPO_ROOT / ".claude").iterdir()}
    assert claude_entries <= {
        "settings.json",
        "settings.local.json",
        "settings.orchestra.json",
        "orchestra-version",
        "STATE.md",
        "agents",
        "skills",
        "rules",
        "hooks",
        "docs",
        "logs",
        "checkpoints",
    }
    # Nothing in the runtime layout is reached through a link.
    assert not any(path.is_symlink() for path in (REPO_ROOT / ".claude").iterdir())


def test_native_settings_reference_canonical_claude_paths_directly() -> None:
    claude_settings = read_repo_file(".claude/settings.json")

    assert ".claude/hooks/" in claude_settings
    assert ".agents/hooks/" not in claude_settings
    # No model version is pinned: the wrappers resolve the newest model of the
    # plug-in profile's family on every call.
    assert "CODEX_MODEL" not in json.loads(claude_settings).get("env", {})
    assert "DEFAULT_MODEL" not in read_repo_file(
        ".claude/skills/_shared/codex_consult.py"
    )


def test_shared_runtime_docs_use_canonical_claude_paths() -> None:
    stale_paths = (
        ".agents/skills/",
        ".agents/rules/",
        ".agents/agents/",
        ".agents/docs/",
        ".agents/logs/",
        ".agents/checkpoints/",
        ".agents/STATE.md",
    )
    violations: list[str] = []
    reviews_dir = REPO_ROOT / ".claude" / "docs" / "reviews"
    logs_dir = REPO_ROOT / ".claude" / "logs"
    checker = REPO_ROOT / "scripts" / "check.sh"
    for path in (REPO_ROOT / ".claude").rglob("*"):
        if not path.is_file() or path.suffix not in {".md", ".py", ".sh"}:
            continue
        # The consistency checker has to name the legacy paths it rejects, and
        # the updater has to name the ones it migrates; quoting a path is the
        # opposite of relying on it.
        if path == checker:
            continue
        # Review notes are evidence records, not runtime documentation: an audit
        # finding has to be able to quote the legacy path it found, and a
        # proposal has to be able to name a script that does not exist yet.
        # Same rationale as check.sh's logs/checkpoints/research exclusions.
        if reviews_dir in path.parents:
            continue
        # Run logs are generated evidence, not runtime documentation, and are
        # gitignored. check.sh excludes them from its own doc scan for the same
        # reason: a migration inventory has to quote the paths it migrated away
        # from.
        if logs_dir in path.parents:
            continue
        content = path.read_text(encoding="utf-8")
        if any(stale_path in content for stale_path in stale_paths):
            violations.append(str(path.relative_to(REPO_ROOT)))

    assert violations == []


def test_skills_do_not_treat_the_root_contract_as_mutable_state() -> None:
    violations: list[str] = []
    for path in (REPO_ROOT / ".claude" / "skills").rglob("*.md"):
        content = path.read_text(encoding="utf-8")
        if "AGENTS.md Zone" in content or "@orchestra:repo-boundary" in content:
            violations.append(str(path.relative_to(REPO_ROOT)))

    assert violations == []


def test_state_tools_write_canonical_claude_state_file() -> None:
    tool_paths = (
        ".claude/skills/_shared/append_state_block.py",
        ".claude/skills/checkpointing/checkpoint.py",
        ".claude/skills/checkpointing/refresh_guard.py",
        ".claude/skills/init/detect_stack.py",
    )
    for tool_path in tool_paths:
        content = read_repo_file(tool_path)
        assert ' / ".claude" / "STATE.md"' in content
        if not tool_path.endswith("detect_stack.py"):
            assert ' / "CLAUDE.md"' not in content


def test_cli_plugin_skills_defer_to_the_root_contract() -> None:
    """Each CLI plug-in's SKILL.md adds only what is specific to its CLI and
    points back at the root contract; none restates it, which is how the old
    runtime adapters used to drift."""
    for adapter_path in (
        ".claude/skills/codex-system/SKILL.md",
        ".claude/skills/antigravity-system/SKILL.md",
    ):
        adapter = read_repo_file(adapter_path)
        assert "AGENTS.md" in adapter
        assert ".claude/rules/tiers.md" in adapter
        assert ".claude/rules/orchestration.md" not in adapter
        # The contract lives in one place: a plug-in that grew its own copy of
        # a root section is the drift this check exists to catch.
        for section in ("## Required Response Structure", "## Handoff Rules"):
            assert section not in adapter


def test_cross_cli_invocation_routes_through_the_shared_wrappers() -> None:
    """Regression guard: the cross-CLI section used to hand callers a raw
    `codex exec "<prompt>" < /dev/null` idiom, contradicting the rule (enforced
    by tests/test_shared_script_contract.py) that Codex is reached only through
    the wrapper — and leaving `claude -p` / `agy -p` with no hardened path
    at all."""
    content = read_repo_file("AGENTS.md")
    section = content.split("\n## Cross-CLI Subagent Invocation\n", 1)[1].split(
        "\n## ", 1
    )[0]

    for wrapper in (
        ".claude/skills/_shared/cli_consult.py",
        ".claude/skills/_shared/codex_consult.py",
    ):
        assert wrapper in section, f"cross-CLI section does not route through {wrapper}"
    for raw_idiom in ('codex exec "', 'claude -p "', 'agy -p "'):
        assert raw_idiom not in section, (
            f"cross-CLI section still recommends the raw idiom {raw_idiom!r}"
        )
    # Access must be stated per callee, in both directions.
    assert "read-only" in section.lower()
    assert "--read-only" in section

    # The main-agent half of the same contract names the wrapper as well, so a
    # caller that only read the Native Runtime Boundary section still finds it.
    assert "cli_consult.py" in read_repo_file("AGENTS.md")


def test_registry_marks_main_agent_contract_as_normative() -> None:
    content = read_repo_file(".claude/docs/INDEX.md")
    matching_lines = [
        line for line in content.splitlines() if "Root agent contract" in line
    ]

    assert len(matching_lines) == 1
    assert "normative" in matching_lines[0]


def test_consistency_checker_validates_contract_and_bootstraps() -> None:
    content = read_repo_file("scripts/check.sh")

    assert "check_root_contract" in content
    assert "check_bootstrap_references" in content
    assert "check_native_boundaries" in content
    # Version-free policy and plug-in profiles are enforced by the shipped checker.
    assert "check_no_model_version_literals" in content
    assert "check_cli_plugins" in content
    assert "--check-profiles" in content
    assert "check_model_coherence" not in content


MODEL_VERSION_LITERAL = re.compile(r"(^|[^A-Za-z0-9_])(gpt|gemini)-[0-9]")
VERSION_LITERAL_SUFFIXES = {".md", ".py", ".sh", ".json", ".toml"}
# Generated or evidence-only trees may quote any model id (sample catalogs,
# audit notes, run logs); the shipped policy itself may not.
VERSION_LITERAL_EXCLUDED_DIRS = (
    ".claude/docs/reviews/",
    ".claude/logs/",
    ".claude/checkpoints/",
    ".claude/worktrees/",
)


def test_shipped_files_carry_no_model_version_literals() -> None:
    """Version-free policy: the shipped files never name a model version. The
    wrappers resolve the newest model of the profile's family on every call, so
    a literal here is a pin that goes stale. scripts/check.sh enforces the
    template-owned subset downstream; this also covers README and settings."""
    candidates = [
        REPO_ROOT / "AGENTS.md",
        REPO_ROOT / "README.md",
        REPO_ROOT / ".claude" / "settings.json",
        *(REPO_ROOT / ".claude").rglob("*"),
    ]
    hits: list[str] = []
    for path in candidates:
        if not path.is_file() or path.suffix not in VERSION_LITERAL_SUFFIXES:
            continue
        relative = path.relative_to(REPO_ROOT).as_posix()
        if relative.startswith(VERSION_LITERAL_EXCLUDED_DIRS):
            continue
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if MODEL_VERSION_LITERAL.search(line):
                hits.append(f"{relative}:{number}: {line.strip()}")

    assert hits == []


def test_cli_plugin_profiles_declare_the_directed_policy() -> None:
    codex = json.loads(read_repo_file(".claude/skills/codex-system/cli.json"))
    assert codex["cli"] == "codex"
    assert codex["wrapper"] == "codex_consult.py"
    assert codex["model_policy"]["family"] == "sol"
    assert codex["model_policy"]["top_family"] == "astra"
    assert codex["model_policy"]["effort"] == "xhigh"
    assert codex["model_policy"]["effort_in_id"] is False

    antigravity = json.loads(
        read_repo_file(".claude/skills/antigravity-system/cli.json")
    )
    assert antigravity["cli"] == "antigravity"
    assert antigravity["wrapper"] == "cli_consult.py"
    assert antigravity["model_policy"]["family"] == "neon"
    assert antigravity["model_policy"]["top_family"] == "carbon"
    assert antigravity["model_policy"]["effort"] == "high"
    assert antigravity["model_policy"]["effort_in_id"] is True
    assert antigravity["headless"]["read_only_args"] == ["--mode", "plan"]
    assert antigravity["headless"]["write_args"] == []
