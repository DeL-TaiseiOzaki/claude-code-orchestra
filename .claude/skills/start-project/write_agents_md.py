#!/usr/bin/env python3
"""Convert the root ``AGENTS.md`` into the project's own instructions.

``/start-project`` runs this once per project. The shipped ``AGENTS.md`` is a
skeleton; this writer replaces it with a document built from typed project
facts, carrying the ``## Agent Roles`` and ``## Orchestra References`` sections
forward verbatim, so the role split between the main agent and delegated
executors survives the conversion. Template updates never rewrite the converted
file. The module also owns the ``AGENTS.md`` model that ``detect_stack.py``
imports: required headings, size caps, the skeleton marker, the state
classification, and the instruction files that stop Claude Code loading it.

Input JSON (``--input``), unknown keys rejected::

    {"project_name": "Acme API",
     "identity": "One paragraph: what the repository is and who it serves.",
     "layout": ["`src/` - application code"],
     "commands": [{"purpose": "Test", "command": "uv run pytest"}],
     "conventions": ["Keep public APIs backwards compatible."],
     "languages": {"user": "Japanese", "code": "English"}}

Only ``project_name`` and ``identity`` are required. ``scripts/install.sh`` and
``scripts/update.sh`` record backups of removed ``CLAUDE.md``-family files in
the ``## Pending Instruction Merge`` section of ``.claude/STATE.md``; the
payload lists them under ``pending_merge`` with ``pending_merge_sha256``, and
``--resolve-pending-merge <that sha256>`` removes the section in the same
``--apply`` once their content was merged into ``conventions`` (or deliberately
dropped) with the user's approval. The hash pins the entries that were
reviewed: a section that gained or lost an entry since the preview is refused,
so a stale call cannot erase a newer backup record.

An ``unrecognized`` ``AGENTS.md`` (no sections to carry; typically a customized
older Orchestra contract the updater kept) is refused unless
``--adopt-unrecognized`` is given. Adoption carries the sections from
``.claude/skills/start-project/references/agents-skeleton.md``; its ``--apply``
requires ``--expect-hash``, copies the file to
``.orchestra-backup-instructions-<timestamp>-<pid>/AGENTS.md``, and records the
backup under ``## Pending Instruction Merge`` before replacing the file.

Writer Safety Contract: dry-run by default (the preview is written under
``.claude/logs/``), ``--apply`` replaces atomically after validating the
composed document, ``--expect-hash`` pins the ``AGENTS.md`` content that was
reviewed, and a file that changed while the run was composing is never
overwritten.

Usage:
    python3 write_agents_md.py --input .claude/logs/start-project-agents-input.json
    python3 write_agents_md.py --input .claude/logs/start-project-agents-input.json \
        --apply --expect-hash <sha256_before from the preview>
    python3 write_agents_md.py --input ... --apply \
        --resolve-pending-merge <pending_merge_sha256 from the preview>
    python3 write_agents_md.py --input ... --adopt-unrecognized \
        [--apply --expect-hash <sha256_before from the preview>]

Exit codes:
    0  ok (preview, applied, or no-op)
    1  bad arguments (including --adopt-unrecognized on a file that is not
       unrecognized), or an unreadable or invalid input file
    2  contract violation: AGENTS.md is missing, a symlink, or unrecognized
       without --adopt-unrecognized; an owned CLAUDE.md-family file shadows
       it; the reference skeleton or STATE.md is unusable for an adoption; or
       the composed document fails validation
    3  write failure, or AGENTS.md / STATE.md changed (--expect-hash or
       --resolve-pending-merge hash mismatch, or a concurrent modification)
"""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import NoReturn

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent

EXIT_OK = 0
EXIT_BAD_ARGS = 1
EXIT_CONTRACT = 2
EXIT_FAILED = 3

REQUIRED_HEADINGS = (
    "## Project",
    "## Commands",
    "## Conventions",
    "## Agent Roles",
    "## Orchestra References",
)
CARRIED_SECTIONS = ("## Agent Roles", "## Orchestra References")
MAX_LINES = 150
MAX_BYTES = 32 * 1024
SKELETON_MARKER = "_Not initialized — run `/start-project`"
LEGACY_MARKER = "@orchestra:"
ROLE_MARKERS = ("executor_contract.md", "ORCHESTRA_ROLE")
REFERENCE_MARKERS = (".claude/rules/orchestration.md", ".claude/rules/cli-contract.md")
# Any of these in the project root or a parent stops Claude Code (>= 2.1.277)
# from loading AGENTS.md. A top-level one that only imports AGENTS.md is the
# documented manual fallback (a shim), as in scripts/*.sh is_agents_shim.
SHADOW_NAMES = ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md")
SHIM_IMPORTS = ("@AGENTS.md", "@./AGENTS.md")
HTML_COMMENT_LINE_RE = re.compile(r"^<!--.*-->$")
PENDING_HEADING = "## Pending Instruction Merge"
PENDING_NOTE = (
    "<!-- Backups of replaced instruction files. /start-project offers to "
    "merge each into AGENTS.md, then removes this section. -->"
)
STATE_REQUIRED = ("## Main Agent", "## Progress Tracker")
PREVIEW_NAME = "start-project-agents-preview.md"
REFERENCE_SKELETON = ".claude/skills/start-project/references/agents-skeleton.md"
BACKUP_PREFIX = ".orchestra-backup-instructions-"
ADOPTION_NOTE = "project instructions, review for merge into AGENTS.md"

INTRO = (
    "Root instructions that every agent runtime loads automatically (Claude Code,\n"
    "Codex, Antigravity, and other CLIs that read `AGENTS.md`). This file belongs\n"
    "to the project; template updates never rewrite it. Template policy lives\n"
    "under `.claude/` and is listed in Orchestra References."
)
DEFAULT_LANGUAGES = {"user": "Japanese", "code": "English"}
INPUT_KEYS = {
    "project_name",
    "identity",
    "layout",
    "commands",
    "conventions",
    "languages",
}
MAX_NAME_CHARS = 100
MAX_TEXT_CHARS = 2000
MAX_ITEM_CHARS = 500
MAX_LANGUAGE_CHARS = 40


class InputError(Exception):
    """The typed input is invalid (exit 1)."""


class ConcurrentModification(Exception):
    """A target file changed between load and replace (exit 3)."""


# --- AGENTS.md model ---------------------------------------------------------


def split_sections(text: str) -> dict[str, str]:
    """Map each ``## `` heading line to its body (up to the next ``## ``)."""
    sections: dict[str, str] = {}
    current: str | None = None
    body: list[str] = []
    for line in text.splitlines():
        if line.startswith("## "):
            if current is not None:
                sections[current] = "\n".join(body).strip("\n")
            current, body = line.rstrip(), []
        elif current is not None:
            body.append(line)
    if current is not None:
        sections[current] = "\n".join(body).strip("\n")
    return sections


def classify_agents_md(text: str | None) -> str:
    """``missing`` | ``skeleton`` | ``converted`` | ``unrecognized``."""
    if text is None:
        return "missing"
    sections = split_sections(text)
    if not all(heading in sections for heading in CARRIED_SECTIONS):
        return "unrecognized"
    return "skeleton" if SKELETON_MARKER in text else "converted"


def validation_errors(text: str, *, converted: bool) -> list[str]:
    """Contract violations of an AGENTS.md document; empty when valid."""
    errors: list[str] = []
    lines = text.splitlines()
    if not lines or not lines[0].startswith("# "):
        errors.append("the first line must be a '# ' title")
    for heading in REQUIRED_HEADINGS:
        count = sum(1 for line in lines if line.rstrip() == heading)
        if count != 1:
            errors.append(f"'{heading}' must appear exactly once (found {count})")
    if len(lines) > MAX_LINES:
        errors.append(f"{len(lines)} lines exceeds the {MAX_LINES}-line cap")
    if len(text.encode("utf-8")) >= MAX_BYTES:
        errors.append(f"size must stay under {MAX_BYTES} bytes")
    if LEGACY_MARKER in text:
        errors.append(f"legacy boundary marker '{LEGACY_MARKER}' found")
    if converted and SKELETON_MARKER in text:
        errors.append("the skeleton placeholder is still present")
    sections = split_sections(text)
    roles = sections.get("## Agent Roles", "")
    refs = sections.get("## Orchestra References", "")
    errors.extend(
        f"'## Agent Roles' must mention {marker}"
        for marker in ROLE_MARKERS
        if marker not in roles
    )
    errors.extend(
        f"'## Orchestra References' must mention {marker}"
        for marker in REFERENCE_MARKERS
        if marker not in refs
    )
    return errors


def is_shim(path: Path, name: str) -> bool:
    """True when *path* (``SHADOW_NAMES`` entry *name*) only imports AGENTS.md.

    Blank lines and one-line HTML comments are ignored; the one remaining line
    is ``@AGENTS.md`` or ``@./AGENTS.md``. Never a symlink (classified by type)
    nor ``.claude/CLAUDE.md``, whose import would name ``.claude/AGENTS.md``.
    """
    if "/" in name or path.is_symlink() or not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    content = [
        line
        for line in (raw.strip() for raw in text.splitlines())
        if line and not HTML_COMMENT_LINE_RE.match(line)
    ]
    return len(content) == 1 and content[0] in SHIM_IMPORTS


def find_instruction_shadows(root: Path) -> dict[str, list[str]]:
    """Report CLAUDE.md-family files that would stop AGENTS.md from loading.

    ``owned`` are inside *root* (install and update back them up and remove
    them), ``shim`` only import AGENTS.md, and ``ancestor`` sit in a parent
    directory, which this project cannot fix. The user-level
    ``~/.claude/CLAUDE.md`` is a separate memory mechanism and is not reported.
    """
    report: dict[str, list[str]] = {"owned": [], "shim": [], "ancestor": []}
    for name in SHADOW_NAMES:
        path = root / name
        if path.is_file() or path.is_symlink():
            report["shim" if is_shim(path, name) else "owned"].append(name)
    user_memory = (Path.home() / ".claude" / "CLAUDE.md").resolve()
    for parent in root.resolve().parents:
        for name in SHADOW_NAMES:
            path = parent / name
            shadowing = path.is_file() and not is_shim(path, name)
            if shadowing and path.resolve() != user_memory:
                report["ancestor"].append(str(path))
    return report


# --- input -------------------------------------------------------------------


def _text(value: object, field: str, limit: int, *, single_line: bool) -> str:
    """Validate one string field: non-empty, bounded, and heading-free."""
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"'{field}' must be a non-empty string")
    value = value.strip()
    if len(value) > limit:
        raise InputError(f"'{field}' exceeds {limit} characters")
    if single_line and "\n" in value:
        raise InputError(f"'{field}' must be a single line")
    if any(line.lstrip().startswith("#") for line in value.splitlines()):
        raise InputError(f"'{field}' must not contain a markdown heading")
    if LEGACY_MARKER in value or SKELETON_MARKER in value:
        raise InputError(f"'{field}' contains a reserved marker")
    return value


def _string_list(value: object, field: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise InputError(f"'{field}' must be a list of strings")
    return [
        _text(item, f"{field}[{i}]", MAX_ITEM_CHARS, single_line=True)
        for i, item in enumerate(value)
    ]


def _commands(value: object) -> list[tuple[str, str]]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise InputError("'commands' must be a list of {purpose, command} objects")
    commands: list[tuple[str, str]] = []
    for i, item in enumerate(value):
        if not isinstance(item, dict) or set(item) != {"purpose", "command"}:
            raise InputError(f"'commands[{i}]' must have exactly purpose and command")
        purpose = _text(
            item["purpose"], f"commands[{i}].purpose", MAX_ITEM_CHARS, single_line=True
        )
        command = _text(
            item["command"], f"commands[{i}].command", MAX_ITEM_CHARS, single_line=True
        )
        if "`" in command:
            raise InputError(f"'commands[{i}].command' must not contain a backtick")
        commands.append((purpose, command))
    return commands


def _languages(value: object) -> dict[str, str]:
    if value is None:
        return dict(DEFAULT_LANGUAGES)
    if not isinstance(value, dict) or not set(value) <= set(DEFAULT_LANGUAGES):
        raise InputError("'languages' must be an object with 'user' and/or 'code'")
    return {
        key: _text(
            value.get(key, default),
            f"languages.{key}",
            MAX_LANGUAGE_CHARS,
            single_line=True,
        )
        for key, default in DEFAULT_LANGUAGES.items()
    }


def parse_input(raw: object) -> dict:
    """Validate the typed input; raise ``InputError``."""
    if not isinstance(raw, dict):
        raise InputError("input must be a JSON object")
    unknown = sorted(set(raw) - INPUT_KEYS)
    if unknown:
        raise InputError(f"unknown input keys: {unknown}")
    return {
        "project_name": _text(
            raw.get("project_name"), "project_name", MAX_NAME_CHARS, single_line=True
        ),
        "identity": _text(
            raw.get("identity"), "identity", MAX_TEXT_CHARS, single_line=False
        ),
        "layout": _string_list(raw.get("layout"), "layout"),
        "commands": _commands(raw.get("commands")),
        "conventions": _string_list(raw.get("conventions"), "conventions"),
        "languages": _languages(raw.get("languages")),
    }


# --- composition -------------------------------------------------------------


def compose(facts: dict, carried: dict[str, str]) -> str:
    """Render the converted AGENTS.md."""
    parts = [f"# {facts['project_name']} — Agent Instructions", INTRO]
    project = [facts["identity"]]
    if facts["layout"]:
        project.append("Layout:\n\n" + "\n".join(f"- {i}" for i in facts["layout"]))
    parts.append("## Project\n\n" + "\n\n".join(project))
    commands = [f"- {purpose}: `{command}`" for purpose, command in facts["commands"]]
    parts.append(
        "## Commands\n\n"
        + ("\n".join(commands) or "_No commands are declared by the repository._")
    )
    languages = facts["languages"]
    conventions = [
        "- Think and reason in English.",
        "- Write code, identifiers, comments, commands, and technical documents "
        f"in {languages['code']}.",
        f"- Communicate with the user in {languages['user']}.",
        *(f"- {item}" for item in facts["conventions"]),
    ]
    parts.append("## Conventions\n\n" + "\n".join(conventions))
    parts.extend(f"{heading}\n\n{carried[heading]}" for heading in CARRIED_SECTIONS)
    return "\n\n".join(parts) + "\n"


def remove_pending_section(state: str) -> str:
    """Drop the ``## Pending Instruction Merge`` section from STATE.md text."""
    out: list[str] = []
    skipping = False
    for line in state.splitlines(keepends=True):
        if line.rstrip() == PENDING_HEADING:
            skipping = True
            continue
        if skipping and line.startswith("## "):
            skipping = False
        if not skipping:
            out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "".join(out))


def add_pending_entry(state: str, entry: str) -> str:
    """Append ``- entry`` to ``## Pending Instruction Merge``, creating the
    section at the end of STATE.md when it is absent."""
    item = f"- {entry}\n"
    lines = state.splitlines(keepends=True)
    start = next(
        (i for i, line in enumerate(lines) if line.rstrip() == PENDING_HEADING), None
    )
    if start is None:
        return f"{state.rstrip()}\n\n{PENDING_HEADING}\n\n{PENDING_NOTE}\n\n{item}"
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    last = max(i for i in range(start, end) if lines[i].strip())
    if not lines[last].endswith("\n"):
        lines[last] += "\n"
    lines.insert(last + 1, item if last > start else f"\n{item}")
    return "".join(lines)


def state_errors(state: str) -> list[str]:
    """Headings every STATE.md writer must leave exactly once."""
    lines = [line.rstrip() for line in state.splitlines()]
    return [
        f"STATE.md would lose or duplicate '{heading}'"
        for heading in STATE_REQUIRED
        if lines.count(heading) != 1
    ]


# --- io ----------------------------------------------------------------------


def _emit(obj: dict) -> None:
    """Print a single JSON object to stdout."""
    print(json.dumps(obj, ensure_ascii=False, indent=2))


class JsonArgumentParser(argparse.ArgumentParser):
    """Report usage errors as one JSON object on stdout with exit 1."""

    def error(self, message: str) -> NoReturn:
        _emit({"ok": False, "error": message, "artifacts": []})
        sys.exit(EXIT_BAD_ARGS)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read(path: Path) -> str | None:
    """Exact UTF-8 text of *path* (no newline translation); None when absent."""
    try:
        return path.read_bytes().decode("utf-8")
    except (FileNotFoundError, NotADirectoryError):
        return None


def _parse_now(raw: str | None) -> datetime:
    """Read the clock exactly once, or parse the injected ``--now`` value."""
    if raw is None:
        return datetime.now().astimezone()
    if raw.endswith(("Z", "z")):  # Python 3.10 rejects a trailing Zulu suffix
        raw = f"{raw[:-1]}+00:00"
    return datetime.fromisoformat(raw)


def _atomic_write(path: Path, text: str, expected_before: str) -> None:
    """Replace *path* via a verified same-directory temp file, keeping its
    permissions; refuse if *path* no longer holds *expected_before*."""
    data = text.encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        if tmp.read_bytes() != data:
            raise OSError(f"temporary file for {path.name} did not verify")
        if _read(path) != expected_before:
            raise ConcurrentModification(f"{path.name} changed during the run")
        os.chmod(tmp, stat.S_IMODE(path.stat().st_mode))
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _write_backup(backup: Path, content: str) -> None:
    """Copy the replaced AGENTS.md into a fresh backup directory that ignores
    itself (``*``, as the updaters write); never overwrite an existing one."""
    data = content.encode("utf-8")
    backup.parent.mkdir()
    (backup.parent / ".gitignore").write_text("*\n", encoding="utf-8")
    with backup.open("xb") as handle:
        handle.write(data)
    if backup.read_bytes() != data:
        raise OSError(f"backup {backup.name} did not verify")


def _relative(path: Path, root: Path) -> str:
    """Repo-relative POSIX form of a path built as ``root / ...``."""
    return path.relative_to(root).as_posix()


def _pending_entries(state: str | None) -> list[str]:
    if state is None:
        return []
    body = split_sections(state).get(PENDING_HEADING, "")
    return [line[2:].strip() for line in body.splitlines() if line.startswith("- ")]


def _pending_sha(state: str | None) -> str | None:
    """sha256 of the pending-merge section body, or None when there is none."""
    if state is None or PENDING_HEADING not in split_sections(state):
        return None
    return _sha(split_sections(state)[PENDING_HEADING])


def _reference_sections(root: Path) -> tuple[dict[str, str] | None, str | None]:
    """Carried sections of the shipped reference skeleton, or an error."""
    try:
        text = _read(root / REFERENCE_SKELETON)
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"cannot read {REFERENCE_SKELETON}: {exc}"
    if text is None:
        return None, f"{REFERENCE_SKELETON} does not exist; re-run scripts/update.sh"
    if classify_agents_md(text) != "skeleton" or validation_errors(
        text, converted=False
    ):
        return None, (
            f"{REFERENCE_SKELETON} is not a valid Orchestra skeleton; "
            "re-run scripts/update.sh"
        )
    sections = split_sections(text)
    return {heading: sections[heading] for heading in CARRIED_SECTIONS}, None


def build_parser() -> JsonArgumentParser:
    parser = JsonArgumentParser(
        description="Convert root AGENTS.md into the project's own instructions.",
    )
    parser.add_argument("--input", type=Path, required=True, help="Typed JSON input")
    parser.add_argument(
        "--apply", action="store_true", help="Replace AGENTS.md (default: preview)"
    )
    parser.add_argument(
        "--expect-hash",
        default=None,
        help="sha256 of the AGENTS.md content that was reviewed",
    )
    parser.add_argument(
        "--resolve-pending-merge",
        default=None,
        metavar="SHA256",
        help="With --apply, remove '## Pending Instruction Merge' from STATE.md; "
        "the value is pending_merge_sha256 from the reviewed preview",
    )
    parser.add_argument(
        "--adopt-unrecognized",
        action="store_true",
        help="Convert an AGENTS.md without Orchestra sections: back it up, record "
        "the backup in STATE.md, and carry the sections from the reference "
        "skeleton (--apply then requires --expect-hash)",
    )
    parser.add_argument(
        "--now",
        default=None,
        help="ISO 8601 timestamp for the adoption backup directory name "
        "(default: the real clock)",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=PROJECT_ROOT,
        help="Repository root (defaults to 4 levels above this script)",
    )
    return parser


def _argument_error(args: argparse.Namespace) -> str | None:
    """Flag combinations that are wrong whatever the documents contain."""
    if not args.project_root.is_dir():
        return f"--project-root is not a directory: {args.project_root}"
    if args.resolve_pending_merge is not None and not args.apply:
        return "--resolve-pending-merge requires --apply"
    if args.adopt_unrecognized and args.resolve_pending_merge is not None:
        return (
            "--adopt-unrecognized records its backup in '## Pending Instruction "
            "Merge'; resolve that section in a later run"
        )
    if args.adopt_unrecognized and args.apply and args.expect_hash is None:
        return "--adopt-unrecognized --apply requires --expect-hash"
    return None


def _refusal(
    state_before: str, shadows: dict, adopt: bool, state: str | None
) -> tuple[str, int] | None:
    """Why an existing AGENTS.md cannot be converted as requested, with the
    exit code."""
    if adopt and state is None:
        return (
            "adoption records its backup in .claude/STATE.md, which does not "
            "exist; re-run scripts/update.sh",
            EXIT_CONTRACT,
        )
    if state_before == "unrecognized" and not adopt:
        return (
            "AGENTS.md has no '## Agent Roles' and '## Orchestra References' to "
            "carry forward; re-run with --adopt-unrecognized to back it up, record "
            "it for merge, and convert the reference skeleton instead",
            EXIT_CONTRACT,
        )
    if adopt and state_before != "unrecognized":
        return (
            f"--adopt-unrecognized applies only to an unrecognized AGENTS.md "
            f"(this one is {state_before}); drop the flag",
            EXIT_BAD_ARGS,
        )
    if shadows["owned"]:
        return (
            "Claude Code will not load AGENTS.md while these exist: "
            + ", ".join(shadows["owned"])
            + " (back them up and remove them, or re-run scripts/update.sh)",
            EXIT_CONTRACT,
        )
    return None


def _new_state(
    args: argparse.Namespace, state: str | None, report: dict, backup_entry: str
) -> tuple[str | None, str | None, int]:
    """STATE.md after this run: (new text, error, exit code on error)."""
    if args.adopt_unrecognized and state is not None:  # _refusal requires it
        new_state = add_pending_entry(state, backup_entry)
    elif args.resolve_pending_merge is not None:
        if args.resolve_pending_merge != report["pending_merge_sha256"]:
            return (
                None,
                "## Pending Instruction Merge does not match --resolve-pending-merge "
                "(it changed since the preview, or there is none); re-run the preview",
                EXIT_FAILED,
            )
        new_state = remove_pending_section(state or "")
    else:
        return state, None, EXIT_OK
    errors = state_errors(new_state)
    if errors:
        return None, "; ".join(errors), EXIT_CONTRACT
    return new_state, None, EXIT_OK


def _apply(
    args: argparse.Namespace,
    root: Path,
    docs: tuple[str, str | None],
    composed: str,
    report: dict,
    stamp: str,
) -> tuple[dict, int]:
    """Back up (adoption), then write STATE.md and AGENTS.md in a safe order."""
    current, state = docs
    agents_path = root / "AGENTS.md"
    state_path = root / ".claude" / "STATE.md"
    artifacts: list[str] = []

    def failed(message: str) -> tuple[dict, int]:
        return {**report, "error": message, "artifacts": artifacts}, EXIT_FAILED

    backup = root / f"{BACKUP_PREFIX}{stamp}-{os.getpid()}" / "AGENTS.md"
    backup_rel = _relative(backup, root)
    entry = (
        f"`AGENTS.md` backed up to `{backup_rel}` and replaced by "
        f"`write_agents_md.py --adopt-unrecognized` ({ADOPTION_NOTE})"
    )
    new_state, error, code = _new_state(args, state, report, entry)
    if error is not None:
        return {**report, "error": error}, code
    writes: list[tuple[Path, str, str]] = []
    if composed != current:
        writes.append((agents_path, composed, current))
    if new_state is not None and state is not None and new_state != state:
        writes.append((state_path, new_state, state))
    if args.adopt_unrecognized:
        # The record must exist before the file it describes is replaced.
        writes.reverse()
    try:
        if args.adopt_unrecognized:
            _write_backup(backup, current)
            artifacts.append(backup_rel)
            report["backup_file"] = backup_rel
            report["pending_merge_recorded"] = entry
        for path, text, before in writes:
            _atomic_write(path, text, before)
            artifacts.append(_relative(path, root))
    except ConcurrentModification as exc:
        return failed(str(exc))
    except OSError as exc:
        return failed(f"write failed: {exc}")
    written = _read(agents_path)
    if written != composed or validation_errors(written, converted=True):
        return failed("AGENTS.md did not verify after the write")
    resolved = (
        args.resolve_pending_merge is not None and ".claude/STATE.md" in artifacts
    )
    return {
        **report,
        "result": "applied" if artifacts else "no-op",
        "agents_md_state_after": classify_agents_md(written),
        "pending_merge_resolved": resolved,
        "pending_merge_resolved_entries": report["pending_merge"] if resolved else [],
        "artifacts": artifacts,
    }, EXIT_OK


def _preview(root: Path, composed: str, report: dict) -> tuple[dict, int]:
    preview = root / ".claude" / "logs" / PREVIEW_NAME
    try:
        preview.parent.mkdir(parents=True, exist_ok=True)
        preview.write_text(composed, encoding="utf-8")
    except OSError as exc:
        return {**report, "error": f"cannot write preview: {exc}"}, EXIT_FAILED
    rel = _relative(preview, root)
    payload = {**report, "result": "preview", "preview_file": rel, "artifacts": [rel]}
    return payload, EXIT_OK


def run(args: argparse.Namespace) -> tuple[dict, int]:
    error = _argument_error(args)
    if error is not None:
        return {"error": error}, EXIT_BAD_ARGS
    root: Path = args.project_root
    try:
        stamp = _parse_now(args.now).strftime("%Y%m%d%H%M%S")
    except ValueError as exc:
        return {"error": f"cannot parse '--now': {exc}"}, EXIT_BAD_ARGS
    input_path = args.input if args.input.is_absolute() else root / args.input
    try:
        facts = parse_input(json.loads(input_path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"error": f"cannot read input: {exc}"}, EXIT_BAD_ARGS
    except InputError as exc:
        return {"error": str(exc)}, EXIT_BAD_ARGS

    agents_path = root / "AGENTS.md"
    if agents_path.is_symlink():
        return {
            "error": "AGENTS.md is a symlink; re-run scripts/update.sh, which backs "
            "it up and installs the skeleton"
        }, EXIT_CONTRACT
    try:
        current = _read(agents_path)
        state = _read(root / ".claude" / "STATE.md")
    except (OSError, UnicodeDecodeError) as exc:
        return {"error": f"cannot read project documents: {exc}"}, EXIT_BAD_ARGS
    state_before = classify_agents_md(current)
    shadows = find_instruction_shadows(root)
    report: dict = {
        "agents_md_state_before": state_before,
        "instruction_shadowing": shadows,
        "pending_merge": _pending_entries(state),
        "pending_merge_sha256": _pending_sha(state),
        "adopt_unrecognized": args.adopt_unrecognized,
    }
    if current is None:
        report["error"] = (
            "AGENTS.md does not exist; reinstall the Orchestra skeleton first "
            "(scripts/update.sh)"
        )
        return report, EXIT_CONTRACT
    report["sha256_before"] = _sha(current)
    refusal = _refusal(state_before, shadows, args.adopt_unrecognized, state)
    if refusal is not None:
        return {**report, "error": refusal[0]}, refusal[1]
    if args.expect_hash is not None and args.expect_hash != report["sha256_before"]:
        report["error"] = "AGENTS.md does not match --expect-hash"
        return report, EXIT_FAILED

    if args.adopt_unrecognized:
        carried, error = _reference_sections(root)
        if carried is None:
            return {**report, "error": error}, EXIT_CONTRACT
        report["carried_from"] = REFERENCE_SKELETON
    else:
        sections = split_sections(current)
        carried = {heading: sections[heading] for heading in CARRIED_SECTIONS}
        report["carried_from"] = "AGENTS.md"
    composed = compose(facts, carried)
    errors = validation_errors(composed, converted=True)
    report.update(
        {
            "sha256_after": _sha(composed),
            "lines": len(composed.splitlines()),
            "bytes": len(composed.encode("utf-8")),
            "validation_errors": errors,
        }
    )
    if errors:
        report["error"] = "composed AGENTS.md fails validation"
        return report, EXIT_CONTRACT
    if not args.apply:
        return _preview(root, composed, report)
    return _apply(args, root, (current, state), composed, report, stamp)


def main() -> int:
    args = build_parser().parse_args()
    report, code = run(args)
    report.setdefault("artifacts", [])
    _emit({"ok": code == EXIT_OK, **report})
    return code


if __name__ == "__main__":
    sys.exit(main())
