#!/usr/bin/env python3
"""Resolve a CLI plug-in's version-free model policy to a concrete model id.

Every peer CLI the consult wrappers can reach is described by a plug-in
profile, ``.claude/skills/<dir>/cli.json``. Its ``model_policy`` names a model
*family* (plus a ``top_family`` for escalation) and a reasoning *effort*, never
a model version. This module reads the CLI's own model catalog through the
profile's ``catalog_commands``, picks the newest version of the requested
family, clamps the effort to what that model offers, and caches the catalog in
``.claude/logs/model-cache/<cli>.json`` so a consult does not pay for a
catalog query every time. Both consult wrappers import it
(``import model_resolver``); run directly it reports one resolution as JSON,
or validates every profile with ``--check-profiles``.

Catalog output is untrusted input: only ids matching a strict pattern are
accepted, catalog commands run from argv lists (never a shell) with stdin
closed and a timeout, and the cache is re-validated on every read. A failed
fetch degrades to a stale cache, then to the CLI's own default model; only an
explicitly requested ``--family`` that cannot be resolved is an error.

An old CLI lists only the models it knows, so a stale CLI silently hides newer
models. Two guards cover that. The cache records the identity of the
executable it was read from (real path, size, mtime, ctime, inode), and a
record from a different executable -- or one without an identity -- is not
served as fresh. And a profile may declare ``model_policy.version_check``: on
every catalog refetch the installed and the latest released CLI versions are
queried, stored in the cache, and every resolution served from that record
warns while the installed CLI is older. A failed or unparseable version query
records "unknown", never "up to date", and is retried on the next refetch
(within one ``cache_ttl_sec``). Nothing is ever updated automatically.

Usage:
    python3 model_resolver.py --cli codex
    python3 model_resolver.py --cli codex --top
    python3 model_resolver.py --cli antigravity --family carbon --effort medium
    python3 model_resolver.py --cli codex --refresh
    python3 model_resolver.py --cli codex --catalog-file catalog.json
    python3 model_resolver.py --check-profiles

Exit codes:
    0  resolved, or fell back to the CLI default model (see model_source/warnings)
    1  bad args (unknown flag, bad --family/--effort/--now, --family with --top,
       neither or both of --cli/--check-profiles, unreadable or unparseable --catalog-file)
    2  plug-in profile missing or invalid (--check-profiles: any profile error)
    3  an explicitly requested --family could not be resolved
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, NoReturn

PROJECT_ROOT = Path(__file__).parent.parent.parent.parent

# --- Patterns (fullmatch) ----------------------------------------------------
MODEL_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
FAMILY_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
EFFORT_RE = re.compile(r"[a-z]{1,16}")
CLI_ID_RE = re.compile(r"[a-z][a-z0-9-]{0,31}")
VERSION_TOKEN_RE = re.compile(r"\d{1,6}(?:\.\d{1,6}){0,5}")
EXECUTABLE_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")
ARG_RE = re.compile(r"[A-Za-z0-9._=-]{1,64}")
FLAG_RE = re.compile(r"-{1,2}[A-Za-z0-9][A-Za-z0-9-]{0,61}")
# A session deny rule such as "write_file(*)": one tool, every argument.
DENY_RULE_RE = re.compile(r"[a-z_]{1,32}\(\*\)")
DOTTED_KEY_RE = re.compile(r"[a-z0-9_]+(?:\.[a-z0-9_]+)*")
# A scoped npm package name such as "@scope/name": argv only, never a shell.
PACKAGE_ARG_RE = re.compile(r"@[a-z0-9][a-z0-9._-]{0,63}/[a-z0-9][a-z0-9._-]{0,63}")
# One line of `<cli> --version` / `npm view <pkg> version` output: an optional
# program name, a numeric dotted version, an optional pre-release/build suffix.
CLI_VERSION_OUTPUT_RE = re.compile(
    r"(?:[A-Za-z][A-Za-z0-9._-]{0,63}[ \t]+)?v?"
    r"(\d{1,6}(?:\.\d{1,6}){1,3})(?:[-+][0-9A-Za-z.+-]{1,64})?"
)
CLI_VERSION_RE = re.compile(r"\d{1,6}(?:\.\d{1,6}){1,3}")
PINNED_CLI_VERSION_RE = re.compile(r"\d+\.\d+")
# A version check only reads. Verbs that install, update, remove, or run
# something are refused in its commands, so a profile edit cannot turn the
# check into an automatic update.
MUTATING_VERBS = frozenset(
    {
        "add",
        "ci",
        "exec",
        "i",
        "install",
        "link",
        "publish",
        "remove",
        "rm",
        "run",
        "uninstall",
        "up",
        "update",
        "upgrade",
        "x",
    }
)
VERSION_LITERAL_RE = re.compile(r"(^|[^A-Za-z0-9_])(gpt|gemini)-[0-9]")
EFFORT_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")
EFFORT_RANK = {effort: rank for rank, effort in enumerate(EFFORT_ORDER)}

# --- Profile schema ----------------------------------------------------------
PROFILE_SCHEMA = 1
RESERVED_CLI = "claude"
WRAPPER_CODEX = "codex_consult.py"
WRAPPER_HEADLESS = "cli_consult.py"
CATALOG_CODEX_JSON = "codex-json"
CATALOG_AGY_LINES = "agy-lines"
SANDBOX_CHOICES = ("read-only", "workspace-write", "danger-full-access")
OUTPUT_PARSERS = ("text", "agy-json")
CONFIG_KEY_DENYLIST = ("sandbox", "approval")
TOP_KEYS = (
    "schema",
    "cli",
    "display_name",
    "executable",
    "wrapper",
    "install_hint",
    "model_policy",
)
POLICY_KEYS = (
    "family",
    "top_family",
    "effort",
    "effort_in_id",
    "catalog_kind",
    "catalog_commands",
    "cache_ttl_sec",
    "degraded_cache_ttl_sec",
)
POLICY_OPTIONAL_KEYS = ("version_check",)
VERSION_CHECK_KEYS = ("installed_command", "latest_command", "update_hint")
VERSION_COMMAND_KEYS = ("argv", "timeout_sec")
COMMAND_KEYS = ("source", "argv", "timeout_sec")
CODEX_KEYS = ("default_sandbox", "effort_config_key", "config_defaults")
HEADLESS_KEYS = (
    "prompt_flag",
    "output_args",
    "output_parser",
    "timeout_flag",
    "timeout_margin_sec",
    "read_only_args",
    "write_args",
    "model_flag",
    "resume_flag",
)
# Absent means "not supported", exactly as before these keys existed.
HEADLESS_OPTIONAL_KEYS = ("settings_flag", "read_only_deny_rules", "add_dir_flag")
MAX_DENY_RULES = 16
MAX_PROFILE_BYTES = 65_536
MAX_CATALOG_COMMANDS = 3
MAX_COMMAND_TIMEOUT_SEC = 120
MAX_VERSION_TIMEOUT_SEC = 30
MAX_VERSION_OUTPUT_CHARS = 256
MAX_UPDATE_HINT_CHARS = 200
MIN_TTL_SEC = 60
MAX_TTL_SEC = 604_800
MAX_TIMEOUT_MARGIN_SEC = 300

# --- Catalog and cache -------------------------------------------------------
SOURCE_LIVE = "live"
SOURCE_BUNDLED = "bundled"
SOURCE_CACHE = "cache"
SOURCE_STALE = "stale-cache"
SOURCE_FILE = "file"
SOURCE_NONE = "none"
FETCH_SOURCES = (SOURCE_LIVE, SOURCE_BUNDLED)
MODEL_SOURCE_RESOLVED = "resolved"
MODEL_SOURCE_CLI_DEFAULT = "cli-default"
MAX_CATALOG_ENTRIES = 500
MAX_CATALOG_CHARS = 1_000_000
MAX_CACHE_BYTES = 4_000_000
# Records gained "executable", "cli_version" and "latest_cli_version" without a
# format bump: older readers ignore them, and a record lacking "executable" is
# simply never served as fresh (it can still back a stale-cache fallback).
CACHE_FORMAT = 1
CACHE_DIR_PARTS = (".claude", "logs", "model-cache")
IDENTITY_KEYS = ("path", "size", "mtime_ns", "ctime_ns", "inode")
MAX_IDENTITY_PATH_CHARS = 4096

EXIT_OK = 0
EXIT_BAD_ARGS = 1
EXIT_PROFILE = 2
EXIT_UNRESOLVED = 3


class ProfileError(Exception):
    """A plug-in profile is invalid; the message names the file and the key."""


class ProfileNotFoundError(ProfileError):
    """No plug-in profile declares the requested cli id."""


class CatalogError(Exception):
    """A catalog command failed or produced nothing usable."""


class CliMissingError(CatalogError):
    """The catalog command's executable is not on PATH."""


@dataclass(frozen=True)
class CatalogCommand:
    source: str
    argv: tuple[str, ...]
    timeout_sec: int


@dataclass(frozen=True)
class VersionCommand:
    argv: tuple[str, ...]
    timeout_sec: int


@dataclass(frozen=True)
class VersionCheck:
    """How to tell whether the installed CLI is older than its latest release."""

    installed_command: VersionCommand
    latest_command: VersionCommand
    update_hint: str


@dataclass(frozen=True)
class ModelPolicy:
    family: str
    top_family: str
    effort: str
    effort_in_id: bool
    catalog_kind: str
    catalog_commands: tuple[CatalogCommand, ...]
    cache_ttl_sec: int
    degraded_cache_ttl_sec: int
    # Optional: absent means no version check, exactly as before it existed.
    version_check: VersionCheck | None = None


@dataclass(frozen=True)
class ExecutableIdentity:
    """What PATH resolves the CLI executable to, as cheap stat fields.

    An npm upgrade or a replaced native binary creates a new file, so at least
    one of these changes; nothing here spawns a process.
    """

    path: str
    size: int
    mtime_ns: int
    ctime_ns: int
    inode: int


@dataclass(frozen=True)
class CodexOptions:
    default_sandbox: str
    effort_config_key: str
    config_defaults: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class HeadlessOptions:
    prompt_flag: str
    output_args: tuple[str, ...]
    output_parser: str
    timeout_flag: str | None
    timeout_margin_sec: int
    read_only_args: tuple[str, ...] | None
    write_args: tuple[str, ...]
    model_flag: str | None
    resume_flag: str | None
    # Read-only runs also send `settings_flag` with these session deny rules.
    settings_flag: str | None = None
    read_only_deny_rules: tuple[str, ...] = ()
    add_dir_flag: str | None = None

    def flag_tokens(self) -> tuple[str | None, ...]:
        """Every argv token this spec can emit that may be a flag."""
        return (
            self.prompt_flag,
            self.timeout_flag,
            self.model_flag,
            self.resume_flag,
            self.settings_flag,
            self.add_dir_flag,
            *self.output_args,
            *(self.read_only_args or ()),
            *self.write_args,
        )


@dataclass(frozen=True)
class Profile:
    path: Path
    cli: str
    display_name: str
    executable: str
    wrapper: str
    install_hint: str
    model_policy: ModelPolicy
    codex: CodexOptions | None
    headless: HeadlessOptions | None


@dataclass(frozen=True)
class CatalogModel:
    model_id: str
    version: tuple[int, ...]
    family: str
    efforts: tuple[str, ...]


@dataclass(frozen=True)
class Catalog:
    cli: str
    source: str
    models: tuple[CatalogModel, ...]
    fetched_at: datetime | None
    error: str | None
    # Additive: non-fatal problems met while loading (a cache write failure,
    # an installed CLI older than its latest release).
    warnings: tuple[str, ...] = ()
    cli_version: str | None = None
    latest_cli_version: str | None = None
    # A stale-cache record read from another executable (or one predating
    # executable tracking): its models may not be what the current CLI lists.
    executable_changed: bool = False


@dataclass(frozen=True)
class Resolution:
    model: str | None
    family: str
    effort: str | None
    model_source: str
    catalog_source: str
    catalog_error: str | None
    warnings: tuple[str, ...]
    cache_file: str | None
    error: str | None
    cli_version: str | None = None
    latest_cli_version: str | None = None


@dataclass(frozen=True)
class _CacheEntry:
    source: str
    fetched_at: datetime
    models: tuple[CatalogModel, ...]
    # has_identity is False for a record without a valid "executable" field.
    has_identity: bool = False
    identity: ExecutableIdentity | None = None
    cli_version: str | None = None
    latest_cli_version: str | None = None


Runner = Callable[[Sequence[str], int], str]
# (version check) -> (installed version, latest released version), each None
# when unknown. Injectable so tests never run a real CLI or reach a registry.
VersionProbe = Callable[[VersionCheck], tuple[str | None, str | None]]


# =============================================================================
# Profiles
# =============================================================================
def _fail(where: str, key: str, message: str) -> NoReturn:
    raise ProfileError(f"{where}: '{key}' {message}")


def _check_keys(
    obj: dict[str, Any],
    where: str,
    prefix: str,
    allowed: Sequence[str],
    optional: Sequence[str] = (),
) -> None:
    """Unknown keys are an error so a typo fails loudly; *allowed* are required."""
    for key in obj:
        if key not in allowed and key not in optional:
            _fail(where, f"{prefix}{key}", "is not a known key")
    for key in allowed:
        if key not in obj:
            _fail(where, f"{prefix}{key}", "is required")


def _get_object(obj: dict[str, Any], key: str, where: str, prefix: str) -> dict:
    value = obj[key]
    if not isinstance(value, dict):
        _fail(where, f"{prefix}{key}", "must be an object")
    return value


def _get_str(
    obj: dict[str, Any],
    key: str,
    where: str,
    prefix: str,
    pattern: re.Pattern[str] | None = None,
    max_len: int = 64,
) -> str:
    value = obj[key]
    if not isinstance(value, str) or not 1 <= len(value) <= max_len:
        _fail(where, f"{prefix}{key}", f"must be a string of 1-{max_len} chars")
    if pattern is not None and not pattern.fullmatch(value):
        _fail(where, f"{prefix}{key}", f"must match {pattern.pattern}")
    return value


def _get_choice(
    obj: dict[str, Any], key: str, where: str, prefix: str, choices: Sequence[str]
) -> str:
    value = obj[key]
    if value not in choices:
        _fail(where, f"{prefix}{key}", f"must be one of {', '.join(choices)}")
    return value


def _get_int(
    obj: dict[str, Any], key: str, where: str, prefix: str, low: int, high: int
) -> int:
    value = obj[key]
    if isinstance(value, bool) or not isinstance(value, int):
        _fail(where, f"{prefix}{key}", "must be an integer")
    if not low <= value <= high:
        _fail(where, f"{prefix}{key}", f"must be between {low} and {high}")
    return value


def _get_bool(obj: dict[str, Any], key: str, where: str, prefix: str) -> bool:
    value = obj[key]
    if not isinstance(value, bool):
        _fail(where, f"{prefix}{key}", "must be true or false")
    return value


def _get_flag(obj: dict[str, Any], key: str, where: str, prefix: str) -> str | None:
    if obj[key] is None:
        return None
    return _get_str(obj, key, where, prefix, FLAG_RE)


def _get_args(
    obj: dict[str, Any], key: str, where: str, prefix: str, nullable: bool = False
) -> tuple[str, ...] | None:
    value = obj[key]
    if value is None and nullable:
        return None
    if not isinstance(value, list):
        _fail(where, f"{prefix}{key}", "must be a list of strings")
    for item in value:
        if not isinstance(item, str) or not ARG_RE.fullmatch(item):
            _fail(where, f"{prefix}{key}", f"items must match {ARG_RE.pattern}")
    return tuple(value)


def _parse_command(
    item: Any, index: int, executable: str, where: str
) -> CatalogCommand:
    prefix = f"model_policy.catalog_commands[{index}]."
    if not isinstance(item, dict):
        _fail(where, prefix.rstrip("."), "must be an object")
    _check_keys(item, where, prefix, COMMAND_KEYS)
    source = _get_choice(item, "source", where, prefix, FETCH_SOURCES)
    argv = _get_args(item, "argv", where, prefix) or ()
    if not argv:
        _fail(where, f"{prefix}argv", "must not be empty")
    if argv[0] != executable:
        _fail(where, f"{prefix}argv", f"must start with the executable {executable!r}")
    timeout = _get_int(item, "timeout_sec", where, prefix, 1, MAX_COMMAND_TIMEOUT_SEC)
    return CatalogCommand(source, argv, timeout)


def _parse_version_command(
    raw: dict[str, Any], key: str, where: str, prefix: str, executable: str | None
) -> VersionCommand:
    """Parse one version command; *executable* pins argv[0] when given."""
    field = f"{prefix}{key}"
    item = _get_object(raw, key, where, prefix)
    _check_keys(item, where, f"{field}.", VERSION_COMMAND_KEYS)
    argv = item["argv"]
    if not isinstance(argv, list) or not argv:
        _fail(where, f"{field}.argv", "must be a non-empty list of strings")
    head = argv[0]
    if not isinstance(head, str) or not EXECUTABLE_RE.fullmatch(head):
        _fail(where, f"{field}.argv", f"argv[0] must match {EXECUTABLE_RE.pattern}")
    if executable is not None and head != executable:
        _fail(where, f"{field}.argv", f"must start with the executable {executable!r}")
    for arg in argv[1:]:
        if not isinstance(arg, str) or not (
            ARG_RE.fullmatch(arg) or PACKAGE_ARG_RE.fullmatch(arg)
        ):
            _fail(
                where,
                f"{field}.argv",
                f"items must match {ARG_RE.pattern} or {PACKAGE_ARG_RE.pattern}",
            )
        if arg.lower() in MUTATING_VERBS:
            _fail(where, f"{field}.argv", f"must only read; {arg!r} is refused")
    timeout = _get_int(
        item, "timeout_sec", where, f"{field}.", 1, MAX_VERSION_TIMEOUT_SEC
    )
    return VersionCommand(tuple(argv), timeout)


def _parse_version_check(
    raw: dict[str, Any], executable: str, where: str
) -> VersionCheck:
    prefix = "model_policy.version_check."
    _check_keys(raw, where, prefix, VERSION_CHECK_KEYS)
    hint = _get_str(raw, "update_hint", where, prefix, max_len=MAX_UPDATE_HINT_CHARS)
    if PINNED_CLI_VERSION_RE.search(hint) or not hint.isprintable():
        _fail(
            where,
            f"{prefix}update_hint",
            "must be printable text naming no version (the latest, not a pin)",
        )
    return VersionCheck(
        installed_command=_parse_version_command(
            raw, "installed_command", where, prefix, executable
        ),
        latest_command=_parse_version_command(
            raw, "latest_command", where, prefix, None
        ),
        update_hint=hint,
    )


def _parse_policy(raw: dict[str, Any], executable: str, where: str) -> ModelPolicy:
    prefix = "model_policy."
    _check_keys(raw, where, prefix, POLICY_KEYS, POLICY_OPTIONAL_KEYS)
    version_check: VersionCheck | None = None
    if "version_check" in raw:
        version_check = _parse_version_check(
            _get_object(raw, "version_check", where, prefix), executable, where
        )
    family = _get_str(raw, "family", where, prefix, FAMILY_RE)
    top_family = _get_str(raw, "top_family", where, prefix, FAMILY_RE)
    if top_family == family:
        _fail(where, f"{prefix}top_family", "must differ from model_policy.family")
    commands_raw = raw["catalog_commands"]
    if not isinstance(commands_raw, list) or not (
        1 <= len(commands_raw) <= MAX_CATALOG_COMMANDS
    ):
        _fail(
            where,
            f"{prefix}catalog_commands",
            f"must be a list of 1-{MAX_CATALOG_COMMANDS} commands",
        )
    commands = tuple(
        _parse_command(item, index, executable, where)
        for index, item in enumerate(commands_raw)
    )
    sources = [command.source for command in commands]
    if len(set(sources)) != len(sources):
        _fail(where, f"{prefix}catalog_commands", "sources must be unique")
    cache_ttl = _get_int(raw, "cache_ttl_sec", where, prefix, MIN_TTL_SEC, MAX_TTL_SEC)
    degraded_ttl = _get_int(
        raw, "degraded_cache_ttl_sec", where, prefix, MIN_TTL_SEC, cache_ttl
    )
    return ModelPolicy(
        family=family,
        top_family=top_family,
        effort=_get_str(raw, "effort", where, prefix, EFFORT_RE),
        effort_in_id=_get_bool(raw, "effort_in_id", where, prefix),
        catalog_kind=_get_choice(
            raw, "catalog_kind", where, prefix, (CATALOG_CODEX_JSON, CATALOG_AGY_LINES)
        ),
        catalog_commands=commands,
        cache_ttl_sec=cache_ttl,
        degraded_cache_ttl_sec=degraded_ttl,
        version_check=version_check,
    )


def _parse_codex_options(raw: dict[str, Any], where: str) -> CodexOptions:
    prefix = "codex."
    _check_keys(raw, where, prefix, CODEX_KEYS)
    defaults = _get_object(raw, "config_defaults", where, prefix)
    pairs: list[tuple[str, str]] = []
    for key, value in defaults.items():
        field = f"{prefix}config_defaults.{key}"
        if not DOTTED_KEY_RE.fullmatch(key):
            _fail(where, field, f"key must match {DOTTED_KEY_RE.pattern}")
        if any(denied in key for denied in CONFIG_KEY_DENYLIST):
            _fail(where, field, "sandbox and approval keys are refused")
        if not isinstance(value, str) or not EXECUTABLE_RE.fullmatch(value):
            _fail(where, field, f"value must match {EXECUTABLE_RE.pattern}")
        pairs.append((key, value))
    return CodexOptions(
        default_sandbox=_get_choice(
            raw, "default_sandbox", where, prefix, SANDBOX_CHOICES
        ),
        effort_config_key=_get_str(
            raw, "effort_config_key", where, prefix, DOTTED_KEY_RE
        ),
        config_defaults=tuple(pairs),
    )


def _parse_deny_rules(
    raw: dict[str, Any], where: str, prefix: str, read_only_args: object
) -> tuple[str | None, tuple[str, ...]]:
    """``(settings_flag, read_only_deny_rules)``: both present or both absent."""
    key = "read_only_deny_rules"
    has_flag = raw.get("settings_flag") is not None
    if has_flag != (key in raw):
        _fail(where, f"{prefix}{key}", "and headless.settings_flag go together")
    if not has_flag:
        return None, ()
    if read_only_args is None:
        _fail(where, f"{prefix}{key}", "needs a non-null headless.read_only_args")
    rules = raw[key]
    if not isinstance(rules, list) or not 1 <= len(rules) <= MAX_DENY_RULES:
        _fail(where, f"{prefix}{key}", f"must be a list of 1-{MAX_DENY_RULES} rules")
    for rule in rules:
        if not isinstance(rule, str) or not DENY_RULE_RE.fullmatch(rule):
            _fail(where, f"{prefix}{key}", f"items must match {DENY_RULE_RE.pattern}")
    return _get_flag(raw, "settings_flag", where, prefix), tuple(rules)


def _parse_headless_options(raw: dict[str, Any], where: str) -> HeadlessOptions:
    prefix = "headless."
    _check_keys(raw, where, prefix, HEADLESS_KEYS, HEADLESS_OPTIONAL_KEYS)
    read_only_args = _get_args(raw, "read_only_args", where, prefix, nullable=True)
    settings_flag, deny_rules = _parse_deny_rules(raw, where, prefix, read_only_args)
    return HeadlessOptions(
        prompt_flag=_get_str(raw, "prompt_flag", where, prefix, FLAG_RE),
        output_args=_get_args(raw, "output_args", where, prefix) or (),
        output_parser=_get_choice(raw, "output_parser", where, prefix, OUTPUT_PARSERS),
        timeout_flag=_get_flag(raw, "timeout_flag", where, prefix),
        timeout_margin_sec=_get_int(
            raw, "timeout_margin_sec", where, prefix, 0, MAX_TIMEOUT_MARGIN_SEC
        ),
        read_only_args=read_only_args,
        write_args=_get_args(raw, "write_args", where, prefix) or (),
        model_flag=_get_flag(raw, "model_flag", where, prefix),
        resume_flag=_get_flag(raw, "resume_flag", where, prefix),
        settings_flag=settings_flag,
        read_only_deny_rules=deny_rules,
        add_dir_flag=_get_flag(raw, "add_dir_flag", where, prefix)
        if "add_dir_flag" in raw
        else None,
    )


def _find_version_literal(value: object, key: str) -> str | None:
    """Return the dotted key of the first string value naming a model version."""
    if isinstance(value, str):
        return key if VERSION_LITERAL_RE.search(value) else None
    children: list[tuple[str, object]]
    if isinstance(value, dict):
        children = [(f"{key}.{k}" if key else str(k), v) for k, v in value.items()]
    elif isinstance(value, list):
        children = [(f"{key}[{i}]", v) for i, v in enumerate(value)]
    else:
        return None
    for child_key, child in children:
        found = _find_version_literal(child, child_key)
        if found is not None:
            return found
    return None


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if duplicates:
        raise ValueError(f"duplicate key {duplicates[0]!r}")
    return dict(pairs)


def _load_raw_profile(path: Path) -> dict[str, Any]:
    where = path.as_posix()
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ProfileError(f"{where}: cannot read: {exc}") from exc
    if len(data) > MAX_PROFILE_BYTES:
        raise ProfileError(f"{where}: larger than {MAX_PROFILE_BYTES} bytes")
    try:
        raw = json.loads(data.decode("utf-8"), object_pairs_hook=_reject_duplicate_keys)
    except (UnicodeDecodeError, ValueError) as exc:
        raise ProfileError(f"{where}: not valid UTF-8 JSON: {exc}") from exc
    if not isinstance(raw, dict):
        raise ProfileError(f"{where}: must contain one JSON object")
    return raw


def _build_profile(raw: dict[str, Any], path: Path) -> Profile:
    where = path.as_posix()
    _check_keys(
        {k: v for k, v in raw.items() if k not in ("codex", "headless")},
        where,
        "",
        TOP_KEYS,
    )
    schema = raw["schema"]
    if isinstance(schema, bool) or schema != PROFILE_SCHEMA:
        _fail(where, "schema", f"must be {PROFILE_SCHEMA}")
    cli = _get_str(raw, "cli", where, "", CLI_ID_RE)
    if cli == RESERVED_CLI:
        _fail(where, "cli", f"must not be {RESERVED_CLI!r} (built in to the wrapper)")
    executable = _get_str(raw, "executable", where, "", EXECUTABLE_RE)
    wrapper = _get_choice(raw, "wrapper", where, "", (WRAPPER_CODEX, WRAPPER_HEADLESS))
    section, other = (
        ("codex", "headless") if wrapper == WRAPPER_CODEX else ("headless", "codex")
    )
    if other in raw:
        _fail(where, other, f"is not allowed with wrapper {wrapper!r}")
    if section not in raw:
        _fail(where, section, f"is required with wrapper {wrapper!r}")
    literal_key = _find_version_literal(raw, "")
    if literal_key is not None:
        _fail(where, literal_key, "names a model version; profiles name families only")
    section_raw = _get_object(raw, section, where, "")
    return Profile(
        path=path.resolve(),
        cli=cli,
        display_name=_get_str(raw, "display_name", where, ""),
        executable=executable,
        wrapper=wrapper,
        install_hint=_get_str(raw, "install_hint", where, "", max_len=200),
        model_policy=_parse_policy(
            _get_object(raw, "model_policy", where, ""), executable, where
        ),
        codex=_parse_codex_options(section_raw, where)
        if wrapper == WRAPPER_CODEX
        else None,
        headless=_parse_headless_options(section_raw, where)
        if wrapper == WRAPPER_HEADLESS
        else None,
    )


def load_profile(path: Path) -> Profile:
    """Load and validate one ``cli.json``; raise ProfileError when invalid."""
    return _build_profile(_load_raw_profile(path), path)


def _scan_profiles(
    project_root: Path,
) -> tuple[list[Profile], list[tuple[str | None, str]]]:
    """Return (valid profiles, [(cli id the broken file claims or None, msg)])."""
    skills_dir = project_root / ".claude" / "skills"
    try:
        paths = sorted(skills_dir.glob("*/cli.json"))
    except OSError as exc:
        return [], [(None, f"cannot list {skills_dir.as_posix()}: {exc}")]
    loaded: list[Profile] = []
    errors: list[tuple[str | None, str]] = []
    for path in paths:
        try:
            raw = _load_raw_profile(path)
        except ProfileError as exc:
            errors.append((None, str(exc)))
            continue
        try:
            loaded.append(_build_profile(raw, path))
        except ProfileError as exc:
            claimed = raw.get("cli")
            errors.append((claimed if isinstance(claimed, str) else None, str(exc)))
    counts = Counter(profile.cli for profile in loaded)
    for profile in loaded:
        if counts[profile.cli] > 1:
            errors.append(
                (
                    profile.cli,
                    f"{profile.path.as_posix()}: 'cli' {profile.cli!r} is declared "
                    "by more than one profile",
                )
            )
    valid = [profile for profile in loaded if counts[profile.cli] == 1]
    return valid, errors


def discover_profiles(project_root: Path) -> tuple[list[Profile], list[str]]:
    """Glob ``<root>/.claude/skills/*/cli.json``; return (valid, error messages)."""
    valid, errors = _scan_profiles(project_root)
    return valid, [message for _, message in errors]


def find_profile(project_root: Path, cli: str) -> Profile:
    """Return the profile declaring *cli*.

    Raises ProfileNotFoundError when no profile declares it, and ProfileError
    when the profile that declares it (or a profile too broken to tell which
    cli it declares) is invalid.
    """
    valid, errors = _scan_profiles(project_root)
    for profile in valid:
        if profile.cli == cli:
            return profile
    owned = [message for owner, message in errors if owner == cli]
    if owned:
        raise ProfileError("; ".join(owned))
    unattributed = [message for owner, message in errors if owner is None]
    if unattributed:
        raise ProfileError(
            f"no valid profile declares cli {cli!r}, and an unreadable profile "
            f"may be it: {'; '.join(unattributed)}"
        )
    raise ProfileNotFoundError(
        f'no .claude/skills/*/cli.json with "cli": "{cli}" under '
        f"{project_root.as_posix()}"
    )


# =============================================================================
# Catalog parsing (catalog output is untrusted input)
# =============================================================================
def parse_model_id(
    model_id: str, effort_in_id: bool
) -> tuple[tuple[int, ...], str, str | None] | None:
    """Split ``<prefix>-<version>-<family>[-<effort>]`` into its parts."""
    if not isinstance(model_id, str) or not MODEL_ID_RE.fullmatch(model_id):
        return None
    tokens = model_id.lower().split("-")
    start = next(
        (i for i, token in enumerate(tokens) if VERSION_TOKEN_RE.fullmatch(token)),
        None,
    )
    if start is None:
        return None
    end = start
    while end < len(tokens) and VERSION_TOKEN_RE.fullmatch(tokens[end]):
        end += 1
    version = tuple(
        int(part) for token in tokens[start:end] for part in token.split(".")
    )
    rest = tokens[end:]
    effort: str | None = None
    if effort_in_id and rest and rest[-1] in EFFORT_RANK:
        effort = rest[-1]
        rest = rest[:-1]
    family = "-".join(rest)
    if not FAMILY_RE.fullmatch(family):
        return None
    return version, family, effort


def _build_model(
    model_id: object, efforts: object, effort_in_id: bool
) -> CatalogModel | None:
    if not isinstance(model_id, str):
        return None
    parsed = parse_model_id(model_id, effort_in_id)
    if parsed is None:
        return None
    version, family, embedded = parsed
    if effort_in_id:
        valid = (embedded,) if embedded is not None else ()
    else:
        listed = efforts if isinstance(efforts, list | tuple) else ()
        valid = tuple(
            dict.fromkeys(
                e for e in listed if isinstance(e, str) and EFFORT_RE.fullmatch(e)
            )
        )
    return CatalogModel(model_id, version, family, valid)


def _codex_entries(text: str) -> list[tuple[object, list[object]]]:
    try:
        data = json.loads(text)
    except ValueError:
        return []
    entries = data.get("models") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return []
    result: list[tuple[object, list[object]]] = []
    for entry in entries[:MAX_CATALOG_ENTRIES]:
        if not isinstance(entry, dict):
            continue
        if "visibility" in entry and entry["visibility"] != "list":
            continue
        levels = entry.get("supported_reasoning_levels")
        efforts = [
            level["effort"]
            for level in (levels if isinstance(levels, list) else [])
            if isinstance(level, dict) and isinstance(level.get("effort"), str)
        ]
        result.append((entry.get("slug"), efforts))
    return result


def _agy_entries(text: str) -> list[tuple[object, list[object]]]:
    lines = [line for line in text.splitlines() if line.strip()]
    return [(line.split(None, 1)[0], []) for line in lines[:MAX_CATALOG_ENTRIES]]


def parse_catalog(kind: str, text: str, effort_in_id: bool) -> tuple[CatalogModel, ...]:
    """Parse catalog text of *kind*; invalid entries are dropped, never raised."""
    if kind == CATALOG_CODEX_JSON:
        entries = _codex_entries(text)
    elif kind == CATALOG_AGY_LINES:
        entries = _agy_entries(text)
    else:
        raise CatalogError(f"unknown catalog kind {kind!r}")
    models = (_build_model(mid, efforts, effort_in_id) for mid, efforts in entries)
    return tuple(model for model in models if model is not None)


# =============================================================================
# Selection
# =============================================================================
def newest_in_family(
    models: Sequence[CatalogModel], family: str
) -> tuple[CatalogModel, ...]:
    """Every member of *family* at its newest version, in catalog order."""
    members = [model for model in models if model.family == family]
    if not members:
        return ()
    newest = max(model.version for model in members)
    return tuple(model for model in members if model.version == newest)


def clamp_effort(requested: str, supported: Sequence[str]) -> str:
    """Requested if offered, else the highest offered not above it, else the lowest."""
    if not supported:
        return requested
    if requested in supported:
        return requested
    known = sorted({EFFORT_RANK[e] for e in supported if e in EFFORT_RANK})
    if not known:
        return supported[0]
    target = EFFORT_RANK.get(requested)
    if target is None:
        return EFFORT_ORDER[known[-1]]
    not_above = [rank for rank in known if rank <= target]
    return EFFORT_ORDER[not_above[-1] if not_above else known[0]]


def select_model(
    models: Sequence[CatalogModel], family: str, effort: str, effort_in_id: bool
) -> tuple[CatalogModel, str] | None:
    """Pick (model, effective effort) for *family*, or None when absent."""
    candidates = newest_in_family(models, family)
    if not candidates:
        return None
    if not effort_in_id:
        model = candidates[0]
        return model, clamp_effort(effort, model.efforts)
    offered = tuple(dict.fromkeys(e for m in candidates for e in m.efforts))
    chosen = clamp_effort(effort, offered)
    model = next((m for m in candidates if chosen in m.efforts), candidates[0])
    return model, chosen


# =============================================================================
# Catalog fetching and caching
# =============================================================================
def run_catalog_command(argv: Sequence[str], timeout_sec: int) -> str:
    """Run one catalog command (argv list, no shell, stdin closed); return stdout."""
    command = list(argv)
    if not command:
        raise CatalogError("empty catalog command")
    if shutil.which(command[0]) is None:
        raise CliMissingError(f"{command[0]} not installed")
    joined = " ".join(command)
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise CatalogError(f"{joined} timed out after {timeout_sec}s") from exc
    except OSError as exc:
        raise CatalogError(f"{joined} failed: {exc}") from exc
    if result.returncode != 0:
        raise CatalogError(f"{joined} exited {result.returncode}")
    if len(result.stdout) > MAX_CATALOG_CHARS:
        raise CatalogError(f"{joined} printed more than {MAX_CATALOG_CHARS} chars")
    return result.stdout


def executable_identity(
    executable: str, search_path: str | None = None
) -> ExecutableIdentity | None:
    """Stat the file PATH (or *search_path*) resolves *executable* to.

    Returns None when it is not found or cannot be stat'ed.
    """
    found = shutil.which(executable, path=search_path)
    if found is None:
        return None
    try:
        real = os.path.realpath(found)
        info = os.stat(real)
    except OSError:
        return None
    return ExecutableIdentity(
        real, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino
    )


def identity_to_json(identity: ExecutableIdentity | None) -> dict[str, Any] | None:
    """The cache record's ``executable`` value: an object, or null if not on PATH."""
    if identity is None:
        return None
    return {key: getattr(identity, key) for key in IDENTITY_KEYS}


def _identity_from_json(value: object) -> tuple[bool, ExecutableIdentity | None]:
    """Return (valid, identity); ``null`` is a valid "not on PATH" identity."""
    if value is None:
        return True, None
    if not isinstance(value, dict) or set(value) != set(IDENTITY_KEYS):
        return False, None
    path = value["path"]
    if not isinstance(path, str) or not 1 <= len(path) <= MAX_IDENTITY_PATH_CHARS:
        return False, None
    numbers = [value[key] for key in IDENTITY_KEYS[1:]]
    if any(isinstance(n, bool) or not isinstance(n, int) for n in numbers):
        return False, None
    size, mtime_ns, ctime_ns, inode = numbers
    return True, ExecutableIdentity(path, size, mtime_ns, ctime_ns, inode)


def parse_cli_version(text: str) -> str | None:
    """Pull the numeric version out of one line of version output, or None."""
    if not isinstance(text, str) or len(text) > MAX_VERSION_OUTPUT_CHARS:
        return None
    match = CLI_VERSION_OUTPUT_RE.fullmatch(text.strip())
    return match.group(1) if match else None


def _is_older(installed: str, latest: str) -> bool:
    """Compare dotted versions as integer tuples, padding with zeros (1.2 == 1.2.0)."""
    left = [int(part) for part in installed.split(".")]
    right = [int(part) for part in latest.split(".")]
    width = max(len(left), len(right))
    left += [0] * (width - len(left))
    right += [0] * (width - len(right))
    return tuple(left) < tuple(right)


def _run_version_command(command: VersionCommand, runner: Runner) -> str | None:
    try:
        return parse_cli_version(runner(command.argv, command.timeout_sec))
    except CatalogError:
        return None


def probe_cli_versions(
    check: VersionCheck, runner: Runner = run_catalog_command
) -> tuple[str | None, str | None]:
    """Return (installed, latest) CLI versions; a failure yields None, never raises.

    The latest-version tool is looked up first without spawning anything, and
    the registry is only asked once the installed version is known, so a
    machine without that tool, or a CLI whose version is unreadable, pays for
    at most one local process.
    """
    if shutil.which(check.latest_command.argv[0]) is None:
        return None, None
    installed = _run_version_command(check.installed_command, runner)
    if installed is None:
        return None, None
    return installed, _run_version_command(check.latest_command, runner)


def outdated_cli_warning(
    profile: Profile, installed: str | None, latest: str | None
) -> str | None:
    """The warning for an installed CLI older than its latest release, or None."""
    check = profile.model_policy.version_check
    if check is None or installed is None or latest is None:
        return None
    if not _is_older(installed, latest):
        return None
    return (
        f"{profile.cli} CLI {installed} is older than the latest release {latest}; "
        f"its catalog may not list the newest models. Update: {check.update_hint}"
    )


def _cached_version(value: object) -> str | None:
    if isinstance(value, str) and CLI_VERSION_RE.fullmatch(value):
        return value
    return None


def _as_utc(moment: datetime) -> datetime:
    """A naive datetime is taken to be UTC."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def cache_path(project_root: Path, cli: str) -> Path:
    """Where the catalog cache for *cli* lives under *project_root*."""
    return project_root.joinpath(*CACHE_DIR_PARTS, f"{cli}.json")


def _read_cache(profile: Profile, project_root: Path) -> _CacheEntry | None:
    """Return the cached catalog at any age, re-validated; None when unusable."""
    path = cache_path(project_root, profile.cli)
    try:
        data = path.read_bytes()
    except OSError:
        return None  # an absent or unreadable cache is the "no cache" state
    if len(data) > MAX_CACHE_BYTES:
        return None
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(raw, dict) or raw.get("format") != CACHE_FORMAT:
        return None
    if raw.get("cli") != profile.cli or raw.get("source") not in FETCH_SOURCES:
        return None
    try:
        fetched_at = _as_utc(datetime.fromisoformat(str(raw.get("fetched_at"))))
    except ValueError:
        return None
    entries = raw.get("models")
    items = entries[:MAX_CATALOG_ENTRIES] if isinstance(entries, list) else []
    effort_in_id = profile.model_policy.effort_in_id
    built = (
        _build_model(item.get("id"), item.get("efforts"), effort_in_id)
        for item in items
        if isinstance(item, dict)
    )
    models = tuple(model for model in built if model is not None)
    if not models:
        return None
    has_identity, identity = (
        _identity_from_json(raw["executable"]) if "executable" in raw else (False, None)
    )
    return _CacheEntry(
        str(raw["source"]),
        fetched_at,
        models,
        has_identity,
        identity,
        _cached_version(raw.get("cli_version")),
        _cached_version(raw.get("latest_cli_version")),
    )


def _is_fresh(entry: _CacheEntry, policy: ModelPolicy, now: datetime) -> bool:
    ttl = (
        policy.cache_ttl_sec
        if entry.source == SOURCE_LIVE
        else policy.degraded_cache_ttl_sec
    )
    return 0 <= (now - entry.fetched_at).total_seconds() < ttl


@dataclass(frozen=True)
class _Fetched:
    """What one successful refetch learned, ready to be written to the cache."""

    source: str
    models: tuple[CatalogModel, ...]
    identity: ExecutableIdentity | None
    cli_version: str | None
    latest_cli_version: str | None


def _write_cache(
    profile: Profile, project_root: Path, fetched: _Fetched, now: datetime
) -> tuple[str | None, str | None]:
    """Atomically write the cache; return (repo-relative path, warning)."""
    path = cache_path(project_root, profile.cli)
    payload = {
        "format": CACHE_FORMAT,
        "cli": profile.cli,
        "source": fetched.source,
        "fetched_at": now.isoformat(),
        "executable": identity_to_json(fetched.identity),
        "cli_version": fetched.cli_version,
        "latest_cli_version": fetched.latest_cli_version,
        "models": [
            {"id": m.model_id, "efforts": list(m.efforts)} for m in fetched.models
        ],
    }
    temp_name: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # A unique temp name per writer: parallel consults race on this file.
        fd, temp_name = tempfile.mkstemp(
            dir=path.parent, prefix=f".{profile.cli}.", suffix=".tmp"
        )
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=1)
            handle.write("\n")
        os.replace(temp_name, path)
    except OSError as exc:
        warning = f"model cache not written: {exc}"
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError as cleanup_exc:
                warning += f"; temp file {temp_name} left behind: {cleanup_exc}"
        return None, warning
    return path.relative_to(project_root).as_posix(), None


def load_catalog(
    profile: Profile,
    project_root: Path,
    now: datetime,
    *,
    refresh: bool = False,
    runner: Runner = run_catalog_command,
    version_probe: VersionProbe | None = None,
) -> tuple[Catalog, str | None]:
    """Return (catalog, repo-relative cache file written by this call or None).

    Fresh cache read from the same executable, then each catalog command in
    order, then a stale cache, then an empty catalog with ``source == "none"``.
    Never raises a CatalogError. *version_probe* defaults to
    ``probe_cli_versions`` and runs only after a successful refetch.
    """
    moment = _as_utc(now)
    policy = profile.model_policy
    identity = executable_identity(profile.executable)
    cached = _read_cache(profile, project_root)
    same_executable = (
        cached is not None and cached.has_identity and cached.identity == identity
    )
    if (
        not refresh
        and cached is not None
        and same_executable
        and _is_fresh(cached, policy, moment)
    ):
        return _cached_catalog(profile, cached, SOURCE_CACHE, None, True), None
    errors: list[str] = []
    for command in policy.catalog_commands:
        try:
            text = runner(command.argv, command.timeout_sec)
            models = parse_catalog(policy.catalog_kind, text, policy.effort_in_id)
        except CliMissingError as exc:
            errors.append(str(exc))
            break
        except CatalogError as exc:
            errors.append(str(exc))
            continue
        if not models:
            errors.append(f"{command.source} catalog unparseable")
            continue
        installed, latest = _probe_versions(policy.version_check, version_probe)
        if executable_identity(profile.executable) != identity:
            # Replaced mid-fetch: the catalog and the versions may describe two
            # different CLIs. Keep the pre-fetch identity so the next call
            # refetches, and record the versions as unknown.
            installed = latest = None
        fetched = _Fetched(command.source, models, identity, installed, latest)
        cache_file, write_warning = _write_cache(profile, project_root, fetched, moment)
        outdated = outdated_cli_warning(profile, installed, latest)
        catalog = Catalog(
            profile.cli,
            command.source,
            models,
            moment,
            "; ".join(errors) or None,
            tuple(w for w in (write_warning, outdated) if w),
            installed,
            latest,
        )
        return catalog, cache_file
    error = "; ".join(errors) or "no catalog command succeeded"
    if cached is not None:
        stale = _cached_catalog(profile, cached, SOURCE_STALE, error, same_executable)
        return stale, None
    return Catalog(profile.cli, SOURCE_NONE, (), None, error), None


def _probe_versions(
    check: VersionCheck | None, version_probe: VersionProbe | None
) -> tuple[str | None, str | None]:
    """Run the profile's version check, if any; looked up at call time.

    The check is advisory: an error in it means "unknown", never a failed
    resolution, so the errors a probe can meet are converted here.
    """
    if check is None:
        return None, None
    probe = version_probe if version_probe is not None else probe_cli_versions
    try:
        installed, latest = probe(check)
    except (CatalogError, OSError, ValueError, subprocess.SubprocessError):
        return None, None
    return _cached_version(installed), _cached_version(latest)


def _cached_catalog(
    profile: Profile,
    cached: _CacheEntry,
    source: str,
    error: str | None,
    same_executable: bool,
) -> Catalog:
    """A catalog served from a cache record, carrying its version warning.

    The recorded versions describe the executable the record was read from, so
    they are only reported (and only warn) while that is still the one on PATH.
    """
    installed = cached.cli_version if same_executable else None
    latest = cached.latest_cli_version if same_executable else None
    outdated = outdated_cli_warning(profile, installed, latest)
    return Catalog(
        profile.cli,
        source,
        cached.models,
        cached.fetched_at,
        error,
        (outdated,) if outdated else (),
        installed,
        latest,
        executable_changed=not same_executable,
    )


# =============================================================================
# Resolution
# =============================================================================
def _file_catalog(profile: Profile, text: str) -> Catalog:
    policy = profile.model_policy
    models = parse_catalog(policy.catalog_kind, text, policy.effort_in_id)
    error = None if models else f"{SOURCE_FILE} catalog unparseable"
    return Catalog(profile.cli, SOURCE_FILE, models, None, error)


def resolve_model(
    profile: Profile,
    project_root: Path,
    now: datetime,
    *,
    family: str | None = None,
    top: bool = False,
    effort: str | None = None,
    refresh: bool = False,
    catalog_text: str | None = None,
    runner: Runner = run_catalog_command,
    version_probe: VersionProbe | None = None,
) -> Resolution:
    """Resolve the profile's policy (or an override) to a model id.

    *family* and *top* are mutually exclusive; the caller validates that.
    ``Resolution.error`` is set only when an explicit *family* is unresolved.
    """
    policy = profile.model_policy
    cli = profile.cli
    requested = effort or policy.effort
    explicit = family is not None
    target = (
        family if family is not None else (policy.top_family if top else policy.family)
    )
    if catalog_text is not None:
        catalog, cache_file = _file_catalog(profile, catalog_text), None
    else:
        catalog, cache_file = load_catalog(
            profile,
            project_root,
            now,
            refresh=refresh,
            runner=runner,
            version_probe=version_probe,
        )
    warnings = list(catalog.warnings)
    if catalog.source == SOURCE_STALE and catalog.fetched_at is not None:
        stale_warning = (
            f"model catalog unavailable ({catalog.error}); using cached catalog "
            f"from {catalog.fetched_at.isoformat()}"
        )
        if catalog.executable_changed:
            stale_warning += (
                f", which was not read from the {cli} executable now on PATH "
                "(the CLI changed, or the cache predates executable tracking), "
                "so it may not list that CLI's models"
            )
        warnings.append(stale_warning)
    selected = select_model(catalog.models, target, requested, policy.effort_in_id)
    if selected is None and top and not explicit and catalog.models:
        warnings.append(
            f"top family '{target}' is not in the {cli} catalog; "
            f"using '{policy.family}'"
        )
        target = policy.family
        selected = select_model(catalog.models, target, requested, policy.effort_in_id)

    def build(
        model: str | None, used_effort: str | None, source: str, error: str | None
    ) -> Resolution:
        return Resolution(
            model=model,
            family=target,
            effort=used_effort,
            model_source=source,
            catalog_source=catalog.source,
            catalog_error=catalog.error,
            warnings=tuple(warnings),
            cache_file=cache_file,
            error=error,
            cli_version=catalog.cli_version,
            latest_cli_version=catalog.latest_cli_version,
        )

    if selected is not None:
        model, chosen = selected
        if chosen != requested:
            warnings.append(
                f"effort '{requested}' not offered by {model.model_id}; "
                f"using '{chosen}'"
            )
        return build(model.model_id, chosen, MODEL_SOURCE_RESOLVED, None)
    error: str | None = None
    if explicit:
        error = (
            f"family '{target}' not found in the {cli} model catalog "
            f"(source: {catalog.source})"
        )
    elif catalog.models:
        warnings.append(
            f"no '{target}' model in the {cli} catalog; "
            f"running with the {cli} CLI's default model"
        )
    else:
        warnings.append(
            f"model catalog unavailable ({catalog.error or 'empty'}); "
            f"running with the {cli} CLI's default model"
        )
    used_effort: str | None = requested
    if policy.effort_in_id:
        used_effort = None
        warnings.append(f"effort '{requested}' not applied: no model id resolved")
    return build(None, used_effort, MODEL_SOURCE_CLI_DEFAULT, error)


# =============================================================================
# CLI
# =============================================================================
def _emit(obj: dict[str, Any]) -> None:
    """Print a single JSON object to stdout."""
    print(json.dumps(obj, ensure_ascii=False))


class JsonArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that reports usage errors through this tool's own
    JSON-on-stdout / exit-1 contract instead of argparse's default stderr
    text + exit(2) — so even an argparse-level failure (an unknown flag, or a
    value that looks like an option) stays machine-readable and never
    masquerades as this tool's exit code 2."""

    def error(self, message: str) -> NoReturn:
        _emit({"ok": False, "error": message, "artifacts": []})
        sys.exit(EXIT_BAD_ARGS)


def parse_now(value: str | None) -> tuple[datetime | None, str | None]:
    """Resolve the run's single clock reading, honouring ``--now``."""
    if value is None:
        return datetime.now(tz=timezone.utc), None
    # Python 3.10's fromisoformat rejects the "Z" designator that 3.11 accepts.
    normalized = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
    try:
        return _as_utc(datetime.fromisoformat(normalized)), None
    except ValueError:
        return None, f"--now must be an ISO 8601 timestamp, got {value!r}"


def _build_parser() -> JsonArgumentParser:
    parser = JsonArgumentParser(
        description="Resolve a CLI plug-in's model policy to a concrete model id.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--cli", help="cli id of the plug-in profile to resolve")
    mode.add_argument(
        "--check-profiles",
        action="store_true",
        help="validate every .claude/skills/*/cli.json and list them",
    )
    family = parser.add_mutually_exclusive_group()
    family.add_argument("--family", help="explicit model family (exit 3 if absent)")
    family.add_argument(
        "--top",
        action="store_true",
        help="use the profile's top_family (falls back to family with a warning)",
    )
    parser.add_argument("--effort", help="reasoning effort (default: the profile's)")
    parser.add_argument(
        "--catalog-file",
        type=Path,
        help="read the catalog from this file instead (no cache read or write)",
    )
    parser.add_argument(
        "--refresh", action="store_true", help="bypass a fresh catalog cache"
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=PROJECT_ROOT,
        help="Repository root (defaults to 4 levels above this script)",
    )
    parser.add_argument(
        "--now",
        default=None,
        help="ISO 8601 timestamp to use instead of the real clock (cache TTL)",
    )
    return parser


def _repo_relative(path: Path, project_root: Path) -> str:
    try:
        return path.relative_to(project_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _bad_args(message: str) -> int:
    _emit({"ok": False, "error": message, "artifacts": []})
    return EXIT_BAD_ARGS


def _check_profiles(project_root: Path) -> int:
    valid, errors = discover_profiles(project_root)
    error: str | None = "; ".join(errors) or None
    if not valid and not errors:
        error = "no CLI plug-in profiles found under .claude/skills/"
    _emit(
        {
            "ok": error is None,
            "profiles": [
                {
                    "cli": profile.cli,
                    "path": _repo_relative(profile.path, project_root),
                    "wrapper": profile.wrapper,
                }
                for profile in valid
            ],
            "errors": errors,
            "artifacts": [],
            "error": error,
        }
    )
    return EXIT_OK if error is None else EXIT_PROFILE


def _read_catalog_file(path: Path) -> tuple[str | None, str | None]:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return None, f"cannot read --catalog-file {path.as_posix()}: {exc}"
    if len(text) > MAX_CATALOG_CHARS:
        return None, f"--catalog-file is larger than {MAX_CATALOG_CHARS} chars"
    return text, None


def _validate_args(args: argparse.Namespace) -> str | None:
    if args.cli is not None and not CLI_ID_RE.fullmatch(args.cli):
        return f"--cli must match {CLI_ID_RE.pattern}, got {args.cli!r}"
    if args.family is not None and not FAMILY_RE.fullmatch(args.family):
        return f"--family must match {FAMILY_RE.pattern}, got {args.family!r}"
    if args.effort is not None and not EFFORT_RE.fullmatch(args.effort):
        return f"--effort must match {EFFORT_RE.pattern}, got {args.effort!r}"
    return None


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    project_root: Path = args.project_root
    now, now_error = parse_now(args.now)
    if now is None:
        return _bad_args(now_error or "--now is invalid")
    if args.check_profiles:
        return _check_profiles(project_root)
    arg_error = _validate_args(args)
    if arg_error is not None:
        return _bad_args(arg_error)
    catalog_text: str | None = None
    if args.catalog_file is not None:
        catalog_path = args.catalog_file
        if not catalog_path.is_absolute():
            catalog_path = project_root / catalog_path
        catalog_text, read_error = _read_catalog_file(catalog_path)
        if catalog_text is None:
            return _bad_args(read_error or "--catalog-file is unreadable")
    try:
        profile = find_profile(project_root, args.cli)
    except ProfileError as exc:
        _emit({"ok": False, "cli": args.cli, "error": str(exc), "artifacts": []})
        return EXIT_PROFILE
    policy = profile.model_policy
    if catalog_text is not None and not parse_catalog(
        policy.catalog_kind, catalog_text, policy.effort_in_id
    ):
        return _bad_args(
            f"--catalog-file has no valid {policy.catalog_kind} model entries"
        )
    resolution = resolve_model(
        profile,
        project_root,
        now,
        family=args.family,
        top=args.top,
        effort=args.effort,
        refresh=args.refresh,
        catalog_text=catalog_text,
    )
    _emit(
        {
            "ok": resolution.error is None,
            "cli": profile.cli,
            "model": resolution.model,
            "family": resolution.family,
            "effort": resolution.effort,
            "model_source": resolution.model_source,
            "catalog_source": resolution.catalog_source,
            "catalog_error": resolution.catalog_error,
            "cache_file": resolution.cache_file,
            "cli_version": resolution.cli_version,
            "latest_cli_version": resolution.latest_cli_version,
            "warnings": list(resolution.warnings),
            "artifacts": [resolution.cache_file] if resolution.cache_file else [],
            "error": resolution.error,
        }
    )
    return EXIT_OK if resolution.error is None else EXIT_UNRESOLVED


if __name__ == "__main__":
    sys.exit(main())
