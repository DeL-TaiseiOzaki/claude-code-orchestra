from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AGENTS_DIR = REPO_ROOT / ".claude/agents"
# The main-agent routing policy lives in `.claude/rules/orchestration.md`, which
# the rules glob covers; the root AGENTS.md is the project-owned bootstrap, and
# the executor contract is what every delegated run reads.
ROUTING_FILES = (
    REPO_ROOT / "AGENTS.md",
    REPO_ROOT / "README.md",
    REPO_ROOT / ".claude/skills/_shared/executor_contract.md",
    *sorted((REPO_ROOT / ".claude/skills").glob("*-system/SKILL.md")),
    *sorted((REPO_ROOT / ".claude/rules").glob("*.md")),
    *sorted((REPO_ROOT / ".claude/hooks").glob("*.py")),
)
BARE_GENERAL_PURPOSE = re.compile(
    r"(?<![A-Za-z0-9-])general-purpose(?!-(?:opus|sonnet)|[A-Za-z0-9-])"
)


def read_frontmatter(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "---"

    frontmatter: dict[str, str] = {}
    for line in lines[1:]:
        if line == "---":
            return frontmatter
        key, separator, value = line.partition(":")
        if separator:
            frontmatter[key.strip()] = value.strip().strip('"')

    raise AssertionError(f"Unclosed frontmatter: {path}")


def test_model_specific_general_purpose_agents_are_defined() -> None:
    expected_models = {
        "general-purpose-opus.md": ("general-purpose-opus", "opus"),
        "general-purpose-sonnet.md": ("general-purpose-sonnet", "sonnet"),
        "antigravity-delegate.md": ("antigravity-delegate", "sonnet"),
    }

    for filename, (expected_name, expected_model) in expected_models.items():
        frontmatter = read_frontmatter(AGENTS_DIR / filename)
        assert frontmatter["name"] == expected_name
        assert frontmatter["model"] == expected_model

    assert not (AGENTS_DIR / "general-purpose.md").exists()


def test_antigravity_delegate_tool_list_has_bash_and_write_but_no_edit() -> None:
    """Asserts the tool list only. Write and Bash can still change files, so the
    real boundary is procedural: prompts go under the gitignored `.claude/logs/`."""
    frontmatter = read_frontmatter(AGENTS_DIR / "antigravity-delegate.md")
    tools = {tool.strip() for tool in frontmatter["tools"].split(",")}

    assert {"Read", "Write", "Bash"} <= tools
    assert "Edit" not in tools


def test_unspecified_subagents_default_to_sonnet() -> None:
    settings = json.loads(
        (REPO_ROOT / ".claude/settings.json").read_text(encoding="utf-8")
    )

    assert settings["env"]["CLAUDE_CODE_SUBAGENT_MODEL"] == "sonnet"


def test_routing_docs_do_not_reference_removed_general_purpose_agent() -> None:
    # The plug-in skills replaced the .agents/.codex adapters in this scan; make
    # sure the glob cannot silently become empty.
    for plugin in ("codex-system", "antigravity-system"):
        assert REPO_ROOT / ".claude/skills" / plugin / "SKILL.md" in ROUTING_FILES

    stale_references = []
    for path in ROUTING_FILES:
        for line_number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if BARE_GENERAL_PURPOSE.search(line):
                stale_references.append(f"{path.relative_to(REPO_ROOT)}:{line_number}")

    assert stale_references == []


def test_team_execution_defaults_to_sonnet_with_opus_escalation() -> None:
    team_execute = (REPO_ROOT / ".claude/skills/team-execute/SKILL.md").read_text(
        encoding="utf-8"
    )

    assert "general-purpose-sonnet" in team_execute
    assert "general-purpose-opus" in team_execute
