import json
import re
import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
# Root AGENTS.md is the project-owned thin bootstrap. The template's policy lives
# in three files: the main-agent contract (`orchestration.md`), the caller-side
# CLI contract (`cli-contract.md`), and the executor contract the wrappers
# prepend to every delegated prompt (`executor_contract.md`).
BOOTSTRAP_PATH = REPO_ROOT / "AGENTS.md"
ORCHESTRATION_PATH = REPO_ROOT / ".claude" / "rules" / "orchestration.md"
ORCHESTRATION_REL = ".claude/rules/orchestration.md"
CLI_CONTRACT_REL = ".claude/rules/cli-contract.md"
EXECUTOR_CONTRACT_REL = ".claude/skills/_shared/executor_contract.md"
BOOTSTRAP_MANIFEST_REL = "scripts/bootstrap-template-blobs.txt"
# Cap for orchestration.md. It is above the 150 lines that bounded the first
# split because the main-agent text it carries is newer and longer.
ORCHESTRATION_MAX_LINES = 180
BOOTSTRAP_MAX_LINES = 150
BOOTSTRAP_MAX_BYTES = 32 * 1024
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

BOOTSTRAP_HEADINGS = (
    "## Project",
    "## Commands",
    "## Conventions",
    "## Agent Roles",
    "## Orchestra References",
)
ORCHESTRATION_HEADINGS = (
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
CLI_CONTRACT_HEADINGS = (
    "## Cross-CLI Subagent Invocation",
    "## Guardrails (Completion Verification)",
    "### (a) Independent Verification of Completion Reports",
    "### (b) Cheating Detection",
    "### (c) False Completion Response Protocol",
)
EXECUTOR_CONTRACT_HEADINGS = (
    "## Role",
    "## Required Response Structure",
    "## Handoff Rules",
    "## Context References",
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


def markdown_section(content: str, heading: str) -> str:
    """Return the body of a `## ` heading, up to the next `## ` heading."""
    return content.split(f"{heading}\n", 1)[1].split("\n## ", 1)[0]


def test_orchestration_rule_is_the_main_agent_contract() -> None:
    assert ORCHESTRATION_PATH.is_file()
    assert not ORCHESTRATION_PATH.is_symlink()
    content = ORCHESTRATION_PATH.read_text(encoding="utf-8")

    for heading in ORCHESTRATION_HEADINGS:
        assert count_headings(content, heading) == 1


def test_orchestration_rule_is_concise_and_complete() -> None:
    content = read_repo_file(ORCHESTRATION_REL)

    assert len(content.splitlines()) <= ORCHESTRATION_MAX_LINES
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
    assert CLI_CONTRACT_REL in content


def test_orchestration_rule_yields_to_delegated_executors() -> None:
    """Claude Code auto-loads `.claude/rules/`, so a headless `claude -p`
    executor loads this file too; its first section must scope it away."""
    content = read_repo_file(ORCHESTRATION_REL)
    scope = content.split("## Mission", 1)[0]

    assert "active main agent" in scope
    assert "delegated executor" in scope
    assert EXECUTOR_CONTRACT_REL in scope


def test_orchestration_rule_catalogs_every_bundled_agent_and_skill() -> None:
    content = read_repo_file(ORCHESTRATION_REL)
    agent_names = {
        path.stem for path in (REPO_ROOT / ".claude" / "agents").glob("*.md")
    }
    skill_names = {
        path.parent.name
        for path in (REPO_ROOT / ".claude" / "skills").glob("*/SKILL.md")
    }

    assert agent_names
    assert skill_names
    assert "antigravity-delegate" in agent_names
    assert "start-project" in skill_names
    assert all(f"`{name}`" in content for name in agent_names | skill_names)


def test_root_agents_md_is_the_thin_project_owned_bootstrap() -> None:
    """Root AGENTS.md is the single always-loaded file. It stays thin, carries
    the role split, and points into `.claude/` instead of restating policy: a
    delegated run gets its contract from the wrapper, and the main agent loads
    `orchestration.md` as a rule. Earlier designs asserted the opposite (the
    contract self-contained here, so a delegated Codex run could not miss it);
    the wrappers' executor-contract injection is what replaced that."""
    assert BOOTSTRAP_PATH.is_file()
    assert not BOOTSTRAP_PATH.is_symlink()
    content = BOOTSTRAP_PATH.read_text(encoding="utf-8")

    assert len(content.splitlines()) <= BOOTSTRAP_MAX_LINES
    assert len(content.encode("utf-8")) < BOOTSTRAP_MAX_BYTES
    for heading in BOOTSTRAP_HEADINGS:
        assert content.splitlines().count(heading) == 1
    roles = markdown_section(content, "## Agent Roles")
    assert "ORCHESTRA_ROLE" in roles
    assert EXECUTOR_CONTRACT_REL in roles
    for route in (
        ORCHESTRATION_REL,
        CLI_CONTRACT_REL,
        EXECUTOR_CONTRACT_REL,
        ".claude/skills/codex-system/SKILL.md",
        ".claude/skills/antigravity-system/SKILL.md",
        ".claude/rules/tiers.md",
    ):
        assert route in content
    for moved in (
        "## Required Response Structure",
        "## Handoff Rules",
        "## Cross-CLI Subagent Invocation",
        "## Guardrails (Completion Verification)",
        *ORCHESTRATION_HEADINGS,
    ):
        assert moved not in content
    # The template ships no native CLI directory, so no contract may route
    # through one, and none may mention the retired model pin.
    for retired in (
        ".codex/AGENTS.md",
        ".agents/AGENTS.md",
        ".codex/config.toml",
        "CODEX_MODEL",
    ):
        assert retired not in content, f"AGENTS.md still mentions {retired}"
    assert "@orchestra:" not in content


def test_template_policy_lives_in_exactly_one_contract_file() -> None:
    """Caller-side and callee-side halves of the CLI contract each live in
    exactly one file, and the main-agent half in a third."""
    orchestration = read_repo_file(ORCHESTRATION_REL)
    cli_contract = read_repo_file(CLI_CONTRACT_REL)
    executor = read_repo_file(EXECUTOR_CONTRACT_REL)

    for heading in CLI_CONTRACT_HEADINGS:
        assert count_headings(cli_contract, heading) == 1
        assert count_headings(executor, heading) == 0
        assert count_headings(orchestration, heading) == 0
    for heading in EXECUTOR_CONTRACT_HEADINGS:
        assert count_headings(executor, heading) == 1
        assert count_headings(cli_contract, heading) == 0
    for retired in (".codex/AGENTS.md", ".agents/AGENTS.md", "CODEX_MODEL"):
        for content in (orchestration, cli_contract, executor):
            assert retired not in content
    assert "ORCHESTRA_ROLE=executor" in executor
    assert "executor_contract.md" in cli_contract
    assert "executor_contract.md" in orchestration


def test_no_claude_md_exists_and_builtin_init_is_forbidden() -> None:
    """Claude Code loads root AGENTS.md directly only while no CLAUDE.md-family
    file sits in the working directory or above it; it reads the first one it
    finds instead and silently stops loading AGENTS.md. The built-in `/init`
    creates one, so every always-loaded contract forbids it. (A lone
    `@AGENTS.md` import is tolerated downstream as a manual fallback; the
    template itself never ships one.)"""
    for name in SHADOWING_CLAUDE_FILES:
        path = REPO_ROOT / name
        assert not path.exists(), f"{name} shadows root AGENTS.md"
        assert not path.is_symlink(), f"{name} shadows root AGENTS.md"
    for relative_path in (
        "AGENTS.md",
        ORCHESTRATION_REL,
        ".claude/rules/agent-state.md",
        EXECUTOR_CONTRACT_REL,
    ):
        assert "built-in `/init`" in read_repo_file(relative_path), relative_path


def test_shipped_skeleton_is_recognized_by_the_updater() -> None:
    """update.sh replaces AGENTS.md only while it is a known shipped blob; an
    unregistered skeleton would be preserved forever as "project-owned". The
    manifest is a template-repo file, read by install.sh and update.sh."""
    content = BOOTSTRAP_PATH.read_text(encoding="utf-8")
    assert "_Not initialized — run `/start-project`" in content
    blob = subprocess.run(
        ["git", "hash-object", "--no-filters", str(BOOTSTRAP_PATH)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    entries = {
        tuple(line.split("\t"))
        for line in read_repo_file(BOOTSTRAP_MANIFEST_REL).splitlines()
        if line and not line.startswith("#")
    }
    assert ("AGENTS.md", blob) in entries


def test_contract_files_are_real_files_not_symlinks() -> None:
    """The layout is symlink-free by design: a checkout on a filesystem or CI
    runner that does not honour symlinks must still carry every contract."""
    for relative_path in (
        "AGENTS.md",
        ORCHESTRATION_REL,
        CLI_CONTRACT_REL,
        EXECUTOR_CONTRACT_REL,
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
        ".claude/skills/start-project/detect_stack.py",
        ".claude/skills/start-project/write_agents_md.py",
    )
    for tool_path in tool_paths:
        content = read_repo_file(tool_path)
        assert ' / ".claude" / "STATE.md"' in content
        if not tool_path.endswith(("detect_stack.py", "write_agents_md.py")):
            assert ' / "CLAUDE.md"' not in content


def test_cli_plugin_skills_defer_to_the_shared_contracts() -> None:
    """Each CLI plug-in's SKILL.md adds only what is specific to its CLI and
    points back at the shared contracts; none restates them, which is how the
    old runtime adapters used to drift, and none routes an executor to the
    main-agent contract."""
    for adapter_path in (
        ".claude/skills/codex-system/SKILL.md",
        ".claude/skills/antigravity-system/SKILL.md",
    ):
        adapter = read_repo_file(adapter_path)
        assert "AGENTS.md" in adapter
        assert ".claude/rules/tiers.md" in adapter
        assert CLI_CONTRACT_REL in adapter
        assert ORCHESTRATION_REL not in adapter
        # The contract lives in one place: a plug-in that grew its own copy of
        # a shared section is the drift this check exists to catch.
        for section in ("## Required Response Structure", "## Handoff Rules"):
            assert section not in adapter


def test_cross_cli_invocation_routes_through_the_shared_wrappers() -> None:
    """Regression guard: the cross-CLI section used to hand callers a raw
    `codex exec "<prompt>" < /dev/null` idiom, contradicting the rule (enforced
    by tests/test_shared_script_contract.py) that Codex is reached only through
    the wrapper — and leaving `claude -p` / `agy -p` with no hardened path
    at all."""
    content = read_repo_file(CLI_CONTRACT_REL)
    section = content.split("## Cross-CLI Subagent Invocation", 1)[1].split("\n## ", 1)[
        0
    ]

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
    # The executor contract is injected by every wrapper call.
    assert "executor_contract.md" in section
    assert "ORCHESTRA_ROLE=executor" in section
    assert "executor_contract_sha" in section
    # argparse rejects `--cli-arg --max-turns`; the attached form is the one the
    # wrapper itself documents.
    assert "--cli-arg=--max-turns" in section
    assert "--cli-arg --max-turns" not in section
    # Antigravity read-only is plan mode plus session deny rules.
    assert "--settings" in section

    # The main-agent half of the same contract names the wrapper as well, so a
    # caller that only read the Native Runtime Boundary section still finds it.
    assert "cli_consult.py" in read_repo_file(ORCHESTRATION_REL)


def test_registry_marks_main_agent_contract_as_normative() -> None:
    content = read_repo_file(".claude/docs/INDEX.md")
    lines = content.splitlines()

    def row(label: str) -> str:
        matching = [line for line in lines if line.startswith(f"| {label}")]
        assert len(matching) == 1, label
        return matching[0]

    assert "normative" in row("Main-agent contract")
    assert ORCHESTRATION_REL in row("Main-agent contract")
    assert "normative" in row("CLI contract")
    assert CLI_CONTRACT_REL in row("CLI contract")
    assert "normative" in row("Executor contract")
    assert EXECUTOR_CONTRACT_REL in row("Executor contract")
    assert "normative" in row("Project setup")
    assert ".claude/skills/start-project/" in row("Project setup")
    assert "project-owned" in row("Root bootstrap")
    assert "Root agent contract" not in content


def test_consistency_checker_validates_contract_and_bootstraps() -> None:
    content = read_repo_file("scripts/check.sh")

    assert "check_root_contract" in content
    assert "check_bootstrap_references" in content
    assert "check_native_boundaries" in content
    assert "check_peer_cli_routing" in content
    assert "check_instruction_shadowing" in content
    assert "check_executor_contract_wiring" in content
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
    # Read-only is plan mode *and* session deny rules; web search cannot be
    # denied, so the rules do not make it a network boundary.
    assert antigravity["headless"]["settings_flag"] == "--settings"
    assert antigravity["headless"]["read_only_deny_rules"] == [
        "write_file(*)",
        "command(*)",
        "mcp(*)",
        "read_url(*)",
        "execute_url(*)",
    ]
    assert antigravity["headless"]["add_dir_flag"] == "--add-dir"


def test_antigravity_is_routed_not_just_callable() -> None:
    """Antigravity used to be reachable through the wrapper but named by no
    routing document, so the main agent had no reason to pick it."""
    orchestration = read_repo_file(ORCHESTRATION_REL)
    for heading in ("## Agent Topology", "## Routing Policy"):
        assert "antigravity-delegate" in markdown_section(orchestration, heading)

    delegation = read_repo_file(".claude/rules/delegation.md")
    assert "antigravity-delegate" in markdown_section(delegation, "## Route Selection")

    tiers = read_repo_file(".claude/rules/tiers.md")
    tier_1 = markdown_section(
        tiers, "## Tier 1 -- `default` (Main Agent and Default Executors)"
    )
    assert "Antigravity" in tier_1
    assert "antigravity-delegate" in tier_1

    plugin = read_repo_file(".claude/skills/antigravity-system/SKILL.md")
    assert "Tier-1" in plugin
    assert "antigravity-delegate" in plugin

    agent = read_repo_file(".claude/agents/antigravity-delegate.md")
    assert "cli_consult.py --cli antigravity --read-only" in agent


def test_executor_contract_allows_prompt_specified_deliverable_format() -> None:
    """Antigravity returns `## TL;DR` / `## Deliverable` / `## Notes`; the
    executor contract must not force the six-section structure onto such a
    reply."""
    content = read_repo_file(EXECUTOR_CONTRACT_REL)
    # The structure's own code block contains `## ` lines, so cut at the next
    # top-level section instead of the first `\n## `.
    structure = content.split("## Required Response Structure", 1)[1].split(
        "## Handoff Rules", 1
    )[0]

    assert "specifies a deliverable format" in structure
    assert "## Deliverable" in structure


def test_routed_antigravity_uses_always_run_read_only() -> None:
    delegation = read_repo_file(".claude/rules/delegation.md")
    boundaries = delegation.split("### Antigravity boundaries", 1)[1].split("\n## ", 1)[
        0
    ]

    assert "alone writes" in boundaries
    assert "Codex" in boundaries
    assert "general-purpose-opus" in boundaries
    assert "read-only" in boundaries
    assert "plan mode" in boundaries
    assert "URL" in boundaries


READ_ONLY_COMMAND = "cli_consult.py --cli antigravity --read-only"
READ_ONLY_CHECK_MESSAGE = f"must call '{READ_ONLY_COMMAND}'"


def run_peer_cli_check(tmp_path: Path, agent_text: str) -> str:
    """Run scripts/check.sh against a minimal tree and return its output.

    Only the files `check_peer_cli_routing` reads are present, so unrelated
    checks fail; the assertions look for this check's own message. The check
    runs only where the Antigravity plug-in profile exists.
    """
    for relative_path in (
        "scripts/check.sh",
        ORCHESTRATION_REL,
        ".claude/rules/delegation.md",
        ".claude/rules/tiers.md",
        ".claude/skills/antigravity-system/cli.json",
    ):
        destination = tmp_path / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / relative_path, destination)
    agent = tmp_path / ".claude/agents/antigravity-delegate.md"
    agent.parent.mkdir(parents=True)
    agent.write_text(agent_text, encoding="utf-8")

    result = subprocess.run(
        ["bash", str(tmp_path / "scripts/check.sh")],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.stdout


def test_antigravity_delegate_command_carries_the_read_only_flag() -> None:
    agent = read_repo_file(".claude/agents/antigravity-delegate.md")

    assert READ_ONLY_COMMAND in agent


def test_check_script_accepts_the_agent_command_with_read_only(
    tmp_path: Path,
) -> None:
    agent = read_repo_file(".claude/agents/antigravity-delegate.md")

    output = run_peer_cli_check(tmp_path, agent)

    assert READ_ONLY_CHECK_MESSAGE not in output


def test_check_script_fails_when_the_command_drops_read_only(tmp_path: Path) -> None:
    """Prose such as "never omit `--read-only`" must not satisfy the check."""
    agent = read_repo_file(".claude/agents/antigravity-delegate.md")
    mutated = agent.replace(READ_ONLY_COMMAND, "cli_consult.py --cli antigravity")
    assert mutated != agent
    assert "never omit `--read-only`" in mutated

    output = run_peer_cli_check(tmp_path, mutated)

    assert READ_ONLY_CHECK_MESSAGE in output


def test_documented_python_floor_is_3_10() -> None:
    readme = read_repo_file("README.md")

    assert "Python >= 3.10" in readme
    assert "3.11" not in readme


def _readme_init_paragraphs(readme: str) -> list[str]:
    return [
        " ".join(paragraph.split())
        for paragraph in readme.split("\n\n")
        if "`/init`" in paragraph
    ]


def test_readme_sends_setup_to_start_project_never_to_the_builtin_init() -> None:
    """The built-in `/init` creates `CLAUDE.md`, which stops Claude Code from
    loading `AGENTS.md`; the README may name it only to warn against it or to
    describe the claude-only branch, which keeps its own `/init` skill."""
    readme = read_repo_file("README.md")
    paragraphs = _readme_init_paragraphs(readme)

    assert "run `/start-project`" in readme
    assert paragraphs, "the README no longer warns against the built-in /init"
    unexplained = [
        paragraph
        for paragraph in paragraphs
        if "built-in" not in paragraph and "branch" not in paragraph
    ]
    assert unexplained == []
