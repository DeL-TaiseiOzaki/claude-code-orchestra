"""Template hygiene: what the template ships carries no dead code, no stale
pointers, no development notes, and no ignore rule that hides a file which
silently changes what Claude Code loads."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SHELL_SCRIPTS = sorted((REPO_ROOT / "scripts").glob("*.sh"))

FUNCTION_DEFINITION = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\(\)\s*\{", re.M)
VARIABLE_ASSIGNMENT = re.compile(
    r"^(?:readonly |export |declare(?: -[A-Za-z]+)* )?([A-Za-z_][A-Za-z0-9_]*)=",
    re.M,
)


def _code_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if not line.lstrip().startswith("#")]


def _without_functions(lines: list[str], names: set[str]) -> list[str]:
    """Drop the bodies of *names*: ``name() {`` through the first ``}`` line."""
    kept: list[str] = []
    skipping = False
    for line in lines:
        match = FUNCTION_DEFINITION.match(line)
        if match and match.group(1) in names:
            skipping = True
        if not skipping:
            kept.append(line)
        elif line == "}":
            skipping = False
    return kept


def _uses(name: str, code: str) -> int:
    return len(re.findall(rf"(?<![A-Za-z0-9_]){re.escape(name)}(?![A-Za-z0-9_])", code))


def unreferenced_shell_names(text: str) -> list[str]:
    """Functions and top-level variables nothing live refers to.

    Runs to a fixed point, so a name only dead code uses is reported too.
    Comments do not count as a reference."""
    lines = _code_lines(text)
    dead: set[str] = set()
    while True:
        code = "\n".join(_without_functions(lines, dead))
        names = set(FUNCTION_DEFINITION.findall(code))
        names |= set(VARIABLE_ASSIGNMENT.findall(code))
        newly_dead = {name for name in names - dead if _uses(name, code) < 2}
        if not newly_dead:
            return sorted(dead)
        dead |= newly_dead


def test_dead_code_check_follows_names_only_dead_code_uses() -> None:
    script = (
        'USED=1\nONLY_DEAD=2\n# unused_in_comment\nlive() {\n    echo "${USED}"\n}\n'
        'dead() {\n    echo "${ONLY_DEAD}"\n}\nlive\n'
    )

    assert unreferenced_shell_names(script) == ["ONLY_DEAD", "dead"]


@pytest.mark.parametrize("script", SHELL_SCRIPTS, ids=lambda path: path.name)
def test_shell_scripts_define_no_unreferenced_functions_or_variables(
    script: Path,
) -> None:
    assert unreferenced_shell_names(script.read_text(encoding="utf-8")) == []


def _tracked_files() -> list[str]:
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()


def test_template_ships_no_development_review_notes() -> None:
    """``.claude/docs/reviews/`` is where a project keeps its own notes; the
    template's development notes would arrive in every project as if they
    were that project's record."""
    shipped = sorted(
        path for path in _tracked_files() if path.startswith(".claude/docs/reviews/")
    )

    assert shipped == [
        ".claude/docs/reviews/.gitkeep",
        ".claude/docs/reviews/README.md",
    ]


# Built by concatenation so this file never matches its own patterns.
STALE_POINTERS = (
    "skills/" + "init/",
    "init/" + "SKILL.md",
    "init/" + "detect_stack.py",
    "AGENTS.md` " + "Guardrails",
    "AGENTS.md " + "Guardrails",
    "AGENTS.md` section " + '"Guardrails',
)
# Records that quote history on purpose: the legacy manifest names removed
# files, fixtures are copies of old releases, and the design log is a history.
STALE_POINTER_EXEMPT_PREFIXES = (
    "scripts/legacy-template-files.txt",
    "tests/fixtures/",
    "TEMPLATE_DESIGN_LOG.md",
)


def test_tracked_files_carry_no_pointer_to_a_moved_skill_or_contract() -> None:
    """``/init`` became ``/start-project`` and the guardrails moved from root
    ``AGENTS.md`` to ``.claude/rules/cli-contract.md``."""
    hits: list[str] = []
    for relative in _tracked_files():
        if relative.startswith(STALE_POINTER_EXEMPT_PREFIXES):
            continue
        path = REPO_ROOT / relative
        if not path.is_file() or path.is_symlink():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if any(pointer in line for pointer in STALE_POINTERS):
                hits.append(f"{relative}:{number}: {line.strip()}")

    assert hits == []


INSTRUCTION_FILES = (
    "CLAUDE.md",
    "CLAUDE.local.md",
    ".claude/CLAUDE.md",
    "sub/CLAUDE.md",
)


@pytest.mark.skipif(shutil.which("git") is None, reason="git is required")
def test_template_gitignore_hides_no_file_that_changes_what_claude_code_loads(
    tmp_path: Path,
) -> None:
    """An ignored ``CLAUDE.local.md`` still makes Claude Code skip
    ``AGENTS.md``; ignoring it only hides the cause."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    shutil.copyfile(REPO_ROOT / ".gitignore", tmp_path / ".gitignore")

    result = subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path),
            "-c",
            "core.excludesFile=/dev/null",
            "check-ignore",
            "--no-index",
            "--verbose",
            *INSTRUCTION_FILES,
        ],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1, result.stdout
