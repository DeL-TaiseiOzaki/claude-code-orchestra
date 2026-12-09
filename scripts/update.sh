#!/usr/bin/env bash
# ==============================================================================
# scripts/update.sh — Claude Code Orchestra Template Updater
#
# Fetches the latest version of the claude-code-orchestra template and safely
# updates local files. Template-owned content lives under `.claude/`; mutable
# project context is preserved in `.claude/STATE.md` and `.claude/docs/`.
#
# Usage:
#   ./scripts/update.sh            # Update to latest main
#   ./scripts/update.sh v0.2.0     # Update to a specific tag/ref
#   ./scripts/update.sh --yes      # Skip confirmation prompts
#   ORCHESTRA_TEMPLATE_REPO=/path/to/template ./scripts/update.sh   # other source
#
# Root AGENTS.md belongs to the project once /start-project converts it: it is
# replaced only while it is a version the template shipped. CLAUDE.md,
# CLAUDE.local.md, and .claude/CLAUDE.md stop Claude Code from loading
# AGENTS.md, so they are backed up, recorded in .claude/STATE.md, and removed.
# ==============================================================================
set -euo pipefail

# =============================================================================
# Constants
# =============================================================================
TEMPLATE_REPO="${ORCHESTRA_TEMPLATE_REPO:-https://github.com/DeL-TaiseiOzaki/claude-code-orchestra.git}"
LOCAL_VERSION_FILE=".claude/orchestra-version"
TEMPLATE_BOUNDARY="@orchestra:template-boundary"
REPO_BOUNDARY="@orchestra:repo-boundary"
LEGACY_BOUNDARY="@orchestra:local-boundary"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
# Set to the fetched template once it is cloned (see fetch_template).
TEMPLATE_SOURCE=""
SCRIPT_LABEL="scripts/update.sh"

# Directories/files to overwrite entirely from template
SAFE_DIRS=(
    ".claude/rules"
    ".claude/skills"
    ".claude/agents"
    ".claude/hooks"
)
# Files that no SAFE_DIR already covers. `.claude/rules/`, `.claude/skills/`,
# above are replaced wholesale, so their contents must not be repeated here.
# Root AGENTS.md is deliberately absent: reconcile_agents_md decides whether the
# project's copy may be replaced.
SAFE_FILES=(
    ".claude/docs/INDEX.md"
    ".claude/docs/change_main.md"
    ".claude/docs/CODEX_HANDOFF_PLAYBOOK.md"
    ".claude/docs/libraries/.gitkeep"
    ".claude/docs/plans/.gitkeep"
    ".claude/docs/reviews/.gitkeep"
    "scripts/check.sh"
    "scripts/install.sh"
    "scripts/update.sh"
)

# Files and symlinks that earlier template versions shipped under .agent/,
# .agents/, .codex/ and .gemini/ are listed, with every shipped blob SHA or
# symlink target, in scripts/legacy-template-files.txt of the fetched template.
# cleanup_legacy_template_files removes a listed path only when it is unchanged;
# those directories belong to the project now (Codex and Antigravity read their
# own native skills and rules there), so nothing else in them is touched.
LEGACY_LIST_RELATIVE="scripts/legacy-template-files.txt"

# Project-owned data that pre-2.0 installations kept under .agents/. It is
# moved to .claude/ rather than removed: these directories hold the project's
# own design docs, logs, and checkpoints, not template content.
LEGACY_PROJECT_DIRS=(
    "docs"
    "logs"
    "checkpoints"
)

# Machine-readable native settings: never overwritten, shown as a diff only.
# A downstream project edits its model, approval policy, and hooks here.
SETTINGS_FILES=(
    ".claude/settings.json"
)

# =============================================================================
# Color output (with fallback for non-color terminals)
# =============================================================================
if [[ -t 1 ]] && command -v tput &>/dev/null && [[ "$(tput colors 2>/dev/null || echo 0)" -ge 8 ]]; then
    GREEN=$(tput setaf 2)
    YELLOW=$(tput setaf 3)
    RED=$(tput setaf 1)
    BOLD=$(tput bold)
    RESET=$(tput sgr0)
else
    GREEN=""
    YELLOW=""
    RED=""
    BOLD=""
    RESET=""
fi

# =============================================================================
# Utility functions
# =============================================================================
info()    { echo "${GREEN}[INFO]${RESET} $*"; }
warn()    { echo "${YELLOW}[WARN]${RESET} $*"; }
error()   { echo "${RED}[ERROR]${RESET} $*" >&2; }
header()  { echo ""; echo "${BOLD}━━━ $* ━━━${RESET}"; }

TMPDIR_UPDATE=""
UPDATED_FILES=()
KEPT_LEGACY_PATHS=()
KEPT_PLUGINS=()
AUTO_YES=false
TARGET_REF=""
SELF_UPDATED=false

# In-flight stage-and-swap tracking (see sync_safe_dirs). At most one
# SAFE_DIR is mid-transition at a time since the loop is sequential; the
# trap below inspects these to roll back a crash cleanly.
CURRENT_STAGING_DIR=""
CURRENT_OLD_DIR=""
CURRENT_LIVE_DIR=""
SWAP_IN_PROGRESS=false

cleanup() {
    # Roll back a stage-and-swap that was interrupted mid-transition: the
    # live directory has already been renamed to CURRENT_OLD_DIR but the
    # staged replacement has not yet been moved into place. Restore the
    # original so the target repo is never left without the directory.
    if [[ "${SWAP_IN_PROGRESS}" == true && -n "${CURRENT_OLD_DIR}" && -d "${CURRENT_OLD_DIR}" ]]; then
        rm -rf "${CURRENT_LIVE_DIR}"
        mv "${CURRENT_OLD_DIR}" "${CURRENT_LIVE_DIR}"
    fi
    # Remove any leftover staging directory (either the swap never started,
    # or it already completed and this is just belt-and-suspenders).
    if [[ -n "${CURRENT_STAGING_DIR}" && -d "${CURRENT_STAGING_DIR}" ]]; then
        rm -rf "${CURRENT_STAGING_DIR}"
    fi
    # Remove a leftover .orchestra-old.$$ if the swap completed but cleanup
    # of the old copy was interrupted.
    if [[ -n "${CURRENT_OLD_DIR}" && -d "${CURRENT_OLD_DIR}" ]]; then
        rm -rf "${CURRENT_OLD_DIR}"
    fi

    if [[ -n "${TMPDIR_UPDATE}" && -d "${TMPDIR_UPDATE}" ]]; then
        rm -rf "${TMPDIR_UPDATE}"
    fi
}
trap cleanup EXIT INT TERM

# =============================================================================
# Parse arguments
# =============================================================================
parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            -y|--yes)
                AUTO_YES=true
                shift
                ;;
            -h|--help)
                echo "Usage: $0 [OPTIONS] [VERSION_REF]"
                echo ""
                echo "Options:"
                echo "  -y, --yes    Skip confirmation prompts"
                echo "  -h, --help   Show this help message"
                echo ""
                echo "Arguments:"
                echo "  VERSION_REF  Git ref to checkout (tag, branch, commit). Default: main"
                exit 0
                ;;
            -*)
                error "Unknown option: $1"
                exit 1
                ;;
            *)
                TARGET_REF="$1"
                shift
                ;;
        esac
    done
}

# =============================================================================
# Phase 1: Pre-flight checks
# =============================================================================
preflight_checks() {
    header "Pre-flight Checks"

    # Verify we are in a git repo
    if ! git -C "${PROJECT_ROOT}" rev-parse --is-inside-work-tree &>/dev/null; then
        error "Not inside a git repository. Run this script from within your project."
        exit 1
    fi
    info "Git repository detected."

    # Check for uncommitted changes
    if ! git -C "${PROJECT_ROOT}" diff --quiet || ! git -C "${PROJECT_ROOT}" diff --cached --quiet; then
        warn "You have uncommitted changes."
        if [[ "${AUTO_YES}" == false ]]; then
            read -r -p "${YELLOW}Continue anyway? [y/N]${RESET} " response
            case "${response}" in
                [yY][eE][sS]|[yY]) ;;
                *)
                    info "Aborted. Please commit or stash your changes first."
                    exit 0
                    ;;
            esac
        else
            warn "Proceeding despite uncommitted changes (--yes flag)."
        fi
    else
        info "Working tree is clean."
    fi

    # Check for untracked files in paths we will overwrite
    local untracked
    untracked="$(git -C "${PROJECT_ROOT}" ls-files --others --exclude-standard 2>/dev/null || true)"
    if [[ -n "${untracked}" ]]; then
        warn "There are untracked files in the repository."
    fi

    # Read the installed Orchestra version. The repository's root VERSION,
    # when present, belongs to the downstream project and is never touched.
    if [[ -f "${PROJECT_ROOT}/${LOCAL_VERSION_FILE}" ]]; then
        OLD_VERSION="$(tr -d '[:space:]' < "${PROJECT_ROOT}/${LOCAL_VERSION_FILE}")"
        info "Current version: ${BOLD}${OLD_VERSION}${RESET}"
    else
        OLD_VERSION="(none)"
        warn "No ${LOCAL_VERSION_FILE} found. This may be a first-time setup."
    fi
}

# =============================================================================
# Phase 2: Fetch latest template
# =============================================================================
fetch_template() {
    header "Fetching Template"

    TMPDIR_UPDATE="$(mktemp -d)"
    info "Cloning template to temporary directory..."

    local clone_args=(--depth 1)
    if [[ -n "${TARGET_REF}" ]]; then
        clone_args+=(--branch "${TARGET_REF}")
        info "Target ref: ${BOLD}${TARGET_REF}${RESET}"
    fi

    if ! git clone "${clone_args[@]}" "${TEMPLATE_REPO}" "${TMPDIR_UPDATE}/template" 2>&1 | tail -1; then
        error "Failed to clone template repository."
        error "URL: ${TEMPLATE_REPO}"
        if [[ -n "${TARGET_REF}" ]]; then
            error "Ref: ${TARGET_REF}"
        fi
        exit 1
    fi

    TEMPLATE_DIR="${TMPDIR_UPDATE}/template"
    TEMPLATE_SOURCE="${TEMPLATE_DIR}"

    # Read new VERSION
    if [[ -f "${TEMPLATE_DIR}/VERSION" ]]; then
        NEW_VERSION="$(cat "${TEMPLATE_DIR}/VERSION" | tr -d '[:space:]')"
    else
        NEW_VERSION="(unknown)"
        warn "Template does not contain a VERSION file."
    fi

    info "Version: ${BOLD}${OLD_VERSION}${RESET} -> ${BOLD}${NEW_VERSION}${RESET}"
}

# =============================================================================
# Phase 2.5: Remove unchanged legacy template files
# =============================================================================
# Earlier template versions shipped files under .agent/, .agents/, .codex/ and
# .gemini/. Those directories are project-owned now, so nothing there is
# removed wholesale: a listed file goes only when its content equals a version
# the template shipped (git blob SHA), and a listed symlink only when its
# target string is one the template shipped. Symlinks are never followed,
# directories are never removed recursively (emptied parents are rmdir'ed),
# and everything that does not match is kept and reported.
LEGACY_LINK_ENTRIES=()
LEGACY_FILE_ENTRIES=()
LEGACY_DEFERRED_DIRS=()

# Return 0 when the first argument equals one of the remaining arguments.
_list_contains() {
    local needle="$1"
    shift
    local item
    for item in "$@"; do
        if [[ "${item}" == "${needle}" ]]; then
            return 0
        fi
    done
    return 1
}

# Parse the legacy list into LEGACY_LINK_ENTRIES / LEGACY_FILE_ENTRIES
# ("<path><TAB><target-or-sha>"), keeping file order. Malformed lines are
# reported and skipped.
_load_legacy_list() {
    local list="$1"
    local line kind path value extra line_number=0
    while IFS= read -r line || [[ -n "${line}" ]]; do
        line_number=$((line_number + 1))
        line="${line%$'\r'}"
        [[ -z "${line}" || "${line:0:1}" == "#" ]] && continue
        IFS=$'\t' read -r kind path value extra <<< "${line}"
        if [[ -z "${path}" || -z "${value}" || -n "${extra}" ]]; then
            error "Malformed legacy list line ${line_number}; skipping."
            continue
        fi
        case "${kind}" in
            link)
                LEGACY_LINK_ENTRIES+=("${path}"$'\t'"${value}")
                ;;
            file)
                if [[ ! "${value}" =~ ^[0-9a-f]{40}$ ]]; then
                    error "Malformed blob SHA on legacy list line ${line_number}; skipping."
                    continue
                fi
                LEGACY_FILE_ENTRIES+=("${path}"$'\t'"${value}")
                ;;
            *)
                error "Unknown entry kind '${kind}' on legacy list line ${line_number}; skipping."
                ;;
        esac
    done < "${list}"
}

# Validate the entry text itself. Errors are reported; the entry is skipped.
_legacy_entry_is_valid() {
    local path="$1"
    if [[ -z "${path}" || "${path}" == *[[:space:]]* ]]; then
        error "Legacy entry '${path}' is empty or contains whitespace; skipping."
        return 1
    fi
    if [[ "${path}" == /* ]]; then
        error "Legacy entry '${path}' is absolute; skipping."
        return 1
    fi
    if [[ "${path:0:1}" != "." ]]; then
        error "Legacy entry '${path}' does not start with '.'; skipping."
        return 1
    fi
    # Substring catches '.foo/../../etc' as well as a leading '..'.
    if [[ "${path}" == *".."* ]]; then
        error "Legacy entry '${path}' contains '..'; skipping."
        return 1
    fi
    if [[ "${path}" == "." || "${path}" == */ ]]; then
        error "Legacy entry '${path}' does not name a path below the root; skipping."
        return 1
    fi
    return 0
}

# Return 0 when some parent directory of the path is a symlink.
_legacy_parent_is_symlink() {
    local path="$1"
    local parent current component
    local -a components
    parent="$(dirname "${path}")"
    current="${PROJECT_ROOT}"
    IFS='/' read -r -a components <<< "${parent}"
    for component in "${components[@]}"; do
        [[ "${component}" == "." || -z "${component}" ]] && continue
        current="${current}/${component}"
        if [[ -L "${current}" ]]; then
            return 0
        fi
    done
    return 1
}

# Return 0 when the path (parent resolved physically, last component as is)
# lies strictly inside the project root.
_legacy_path_is_inside_root() {
    local path="$1"
    local project_root_abs="$2"
    local resolved
    resolved="$(realpath -m -- "${PROJECT_ROOT}/$(dirname "${path}")")/$(basename "${path}")"
    if [[ "${resolved}" != "${project_root_abs}/"* || "${resolved}" == "${project_root_abs}/" ]]; then
        error "Legacy entry '${path}' resolves outside or to the project root (${resolved}); skipping."
        return 1
    fi
    return 0
}

# Common checks for one path. Returns 0 when the caller should inspect it.
_legacy_path_is_inspectable() {
    local path="$1"
    local project_root_abs="$2"
    local absolute="${PROJECT_ROOT}/${path}"

    _legacy_entry_is_valid "${path}" || return 1
    if [[ ! -e "${absolute}" && ! -L "${absolute}" ]]; then
        return 1
    fi
    if _legacy_parent_is_symlink "${path}"; then
        _keep_legacy_path "${path}" "a parent directory is a symlink (not followed)"
        return 1
    fi
    _legacy_path_is_inside_root "${path}" "${project_root_abs}" || return 1
    return 0
}

# rmdir directories emptied by a removal, deepest first. Never recursive,
# never through a symlink, never the project root.
_prune_empty_legacy_parents() {
    local dir absolute
    dir="$(dirname "$1")"
    while [[ -n "${dir}" && "${dir}" != "." && "${dir}" != "/" ]]; do
        absolute="${PROJECT_ROOT}/${dir}"
        if [[ -L "${absolute}" ]]; then
            break
        fi
        # git rm may already have removed an emptied directory.
        if [[ -e "${absolute}" ]]; then
            [[ -d "${absolute}" ]] || break
            rmdir -- "${absolute}" 2>/dev/null || break
            info "Removed empty directory ${dir}/"
        fi
        dir="$(dirname "${dir}")"
    done
}

_keep_legacy_path() {
    local path="$1"
    local reason="$2"
    warn "Kept ${path}: ${reason}"
    KEPT_LEGACY_PATHS+=("${path}: ${reason}")
    if [[ "${path}" == ".codex/config.toml" ]]; then
        warn ".codex/config.toml is no longer managed by Orchestra. Codex applies it only to trusted projects; keys earlier templates shipped (verbosity, [features] skills, [[skills.config]]) are invalid - check with 'codex exec --strict-config'."
    fi
}

_remove_legacy_path() {
    local path="$1"
    local absolute="${PROJECT_ROOT}/${path}"
    if git -C "${PROJECT_ROOT}" --literal-pathspecs ls-files --error-unmatch -- "${path}" &>/dev/null; then
        # Never -r: a tracked path that is a directory in the index fails here
        # and falls through to the single-entry rm below.
        git -C "${PROJECT_ROOT}" --literal-pathspecs rm -q -f -- "${path}" &>/dev/null \
            || rm -f -- "${absolute}"
    else
        rm -f -- "${absolute}"
    fi
    if [[ -e "${absolute}" || -L "${absolute}" ]]; then
        _keep_legacy_path "${path}" "it could not be removed"
        return 0
    fi
    info "Removed unchanged legacy template file ${path}"
    UPDATED_FILES+=("REMOVED: ${path}")
    _prune_empty_legacy_parents "${path}"
}

cleanup_legacy_links() {
    local project_root_abs="$1"
    local entry path actual absolute
    local -a seen=()

    for entry in "${LEGACY_LINK_ENTRIES[@]}"; do
        path="${entry%%$'\t'*}"
        if [[ ${#seen[@]} -gt 0 ]] && _list_contains "${path}" "${seen[@]}"; then
            continue
        fi
        seen+=("${path}")
        _legacy_path_is_inspectable "${path}" "${project_root_abs}" || continue

        absolute="${PROJECT_ROOT}/${path}"
        if [[ ! -L "${absolute}" ]]; then
            if [[ -d "${absolute}" ]]; then
                # A real directory where a symlink was once shipped holds files
                # the later passes inspect one by one. Report it only if it is
                # still there afterwards.
                LEGACY_DEFERRED_DIRS+=("${path}")
            else
                _keep_legacy_path "${path}" "it is not the symlink the template shipped"
            fi
            continue
        fi
        actual="$(readlink -- "${absolute}")"
        if _list_contains "${path}"$'\t'"${actual}" "${LEGACY_LINK_ENTRIES[@]}"; then
            _remove_legacy_path "${path}"
        else
            _keep_legacy_path "${path}" "symlink target '${actual}' was never shipped by the template"
        fi
    done
}

cleanup_legacy_files() {
    local project_root_abs="$1"
    local entry path sha absolute
    local -a seen=()

    for entry in "${LEGACY_FILE_ENTRIES[@]}"; do
        path="${entry%%$'\t'*}"
        if [[ ${#seen[@]} -gt 0 ]] && _list_contains "${path}" "${seen[@]}"; then
            continue
        fi
        seen+=("${path}")
        _legacy_path_is_inspectable "${path}" "${project_root_abs}" || continue

        absolute="${PROJECT_ROOT}/${path}"
        if [[ -L "${absolute}" ]]; then
            _keep_legacy_path "${path}" "it is a symlink, not a file shipped by the template (not followed)"
            continue
        fi
        if [[ ! -f "${absolute}" ]]; then
            _keep_legacy_path "${path}" "it is not a regular file"
            continue
        fi
        if ! sha="$(git hash-object --no-filters -- "${absolute}" 2>/dev/null)"; then
            _keep_legacy_path "${path}" "its content could not be read"
            continue
        fi
        if _list_contains "${path}"$'\t'"${sha}" "${LEGACY_FILE_ENTRIES[@]}"; then
            _remove_legacy_path "${path}"
        else
            _keep_legacy_path "${path}" "content differs from every version the template shipped (treated as project-owned)"
        fi
    done
}

cleanup_legacy_template_files() {
    header "Cleaning Up Legacy Template Files"

    local list="${TEMPLATE_DIR}/${LEGACY_LIST_RELATIVE}"
    if [[ ! -f "${list}" ]]; then
        info "Template has no legacy file list; skipping legacy cleanup."
        return 0
    fi

    local project_root_abs path
    project_root_abs="$(cd "${PROJECT_ROOT}" && pwd -P)"
    _load_legacy_list "${list}"

    # Links first: removing a shipped symlinked parent (e.g. .codex/skills)
    # lets the file pass see a plain path instead of a symlinked parent.
    # The size guards keep bash 3.2 (set -u) happy with empty arrays.
    if [[ ${#LEGACY_LINK_ENTRIES[@]} -gt 0 ]]; then
        cleanup_legacy_links "${project_root_abs}"
    fi
    if [[ ${#LEGACY_FILE_ENTRIES[@]} -gt 0 ]]; then
        cleanup_legacy_files "${project_root_abs}"
    fi
    if [[ ${#LEGACY_DEFERRED_DIRS[@]} -gt 0 ]]; then
        for path in "${LEGACY_DEFERRED_DIRS[@]}"; do
            if [[ -e "${PROJECT_ROOT}/${path}" || -L "${PROJECT_ROOT}/${path}" ]]; then
                _keep_legacy_path "${path}" "it is not the symlink the template shipped"
            fi
        done
    fi
}

migrate_legacy_native_data() {
    header "Migrating Legacy Project Data"

    local name legacy canonical backup_root=""
    for name in "${LEGACY_PROJECT_DIRS[@]}"; do
        legacy="${PROJECT_ROOT}/.agents/${name}"
        canonical="${PROJECT_ROOT}/.claude/${name}"
        if [[ ! -d "${legacy}" || -L "${legacy}" ]]; then
            continue
        fi

        if [[ ! -e "${canonical}" ]] ||
            [[ -d "${canonical}" && -z "$(find "${canonical}" -mindepth 1 -print -quit)" ]]; then
            rm -rf -- "${canonical}"
            mkdir -p "$(dirname "${canonical}")"
            mv -- "${legacy}" "${canonical}"
            UPDATED_FILES+=(".claude/${name} (migrated from .agents/${name})")
            continue
        fi

        if [[ -z "${backup_root}" ]]; then
            backup_root="${PROJECT_ROOT}/.orchestra-backup-native-migration-$(date +%Y%m%d%H%M%S)-$$"
            make_ignored_backup_dir "${backup_root}"
        fi
        mkdir -p "${backup_root}/.agents" "${canonical}"
        cp -a -- "${legacy}" "${backup_root}/.agents/${name}"
        cp -an -- "${legacy}/." "${canonical}/"
        rm -rf -- "${legacy}"
        UPDATED_FILES+=(".claude/${name} (merged from .agents/${name})")
    done

    # Shared state is a single file, not a directory, but has the same
    # project-owned character: never drop it, move it if .claude/ has none.
    local legacy_state="${PROJECT_ROOT}/.agents/STATE.md"
    local canonical_state="${PROJECT_ROOT}/.claude/STATE.md"
    if [[ -f "${legacy_state}" && ! -L "${legacy_state}" ]]; then
        mkdir -p "${PROJECT_ROOT}/.claude"
        if [[ ! -e "${canonical_state}" ]]; then
            mv -- "${legacy_state}" "${canonical_state}"
            UPDATED_FILES+=(".claude/STATE.md (migrated from .agents/STATE.md)")
        else
            if [[ -z "${backup_root}" ]]; then
                backup_root="${PROJECT_ROOT}/.orchestra-backup-native-migration-$(date +%Y%m%d%H%M%S)-$$"
                make_ignored_backup_dir "${backup_root}"
            fi
            mkdir -p "${backup_root}/.agents"
            cp -a -- "${legacy_state}" "${backup_root}/.agents/STATE.md"
            rm -f -- "${legacy_state}"
            warn "Both .agents/STATE.md and .claude/STATE.md existed; kept .claude/STATE.md."
        fi
    fi

    if [[ -n "${backup_root}" ]]; then
        warn "Legacy project data was backed up before merging: ${backup_root}"
    fi
}

# =============================================================================
# Phase 3: Safe files (full overwrite)
# =============================================================================
# Stage-and-swap keeps a crash (Ctrl-C, power loss, copy failure) from ever
# leaving a SAFE_DIR half-updated. Each directory is staged and swapped
# independently: a mid-run interruption may leave later SAFE_DIRS un-synced
# (the update is simply incomplete and re-runnable), but it can never corrupt
# a directory that was in flight. The staging/old siblings live inside the
# target repo (same filesystem as the destination) so the final `mv` swaps
# are atomic renames, not copies.
# A CLI plug-in is a .claude/skills/<name>/ directory with a cli.json in it.
# Projects add their own; .claude/skills is otherwise replaced wholesale, so
# copy each project-added plug-in (a name the template does not ship) into the
# staging tree before the swap. Symlinks are never followed or carried over.
carry_project_plugins() {
    local live="$1"
    local staging="$2"
    local template_skills="${TEMPLATE_DIR}/.claude/skills"
    local candidate name
    [[ -d "${live}" && ! -L "${live}" ]] || return 0

    for candidate in "${live}"/* "${live}"/.[!.]* "${live}"/..?*; do
        [[ -e "${candidate}" || -L "${candidate}" ]] || continue
        name="$(basename "${candidate}")"
        if [[ -z "${name}" || "${name}" == "." || "${name}" == ".." || "${name}" == */* ]]; then
            continue
        fi
        # A name the template ships is replaced by the template's version.
        if [[ -e "${template_skills}/${name}" || -L "${template_skills}/${name}" ]]; then
            continue
        fi
        if [[ -L "${candidate}" ]]; then
            warn "Not keeping .claude/skills/${name}: it is a symlink (not followed)."
            continue
        fi
        [[ -d "${candidate}" ]] || continue
        if [[ -L "${candidate}/cli.json" ]]; then
            warn "Not keeping .claude/skills/${name}/: its cli.json is a symlink (not followed)."
            continue
        fi
        [[ -f "${candidate}/cli.json" ]] || continue

        # cp -a copies nested symlinks as links; it never dereferences them.
        cp -a -- "${candidate}" "${staging}/${name}"
        info "Kept project plug-in: .claude/skills/${name}/"
        KEPT_PLUGINS+=(".claude/skills/${name}/")
    done
}

sync_safe_dirs() {
    header "Updating Safe Directories"

    for dir in "${SAFE_DIRS[@]}"; do
        local src="${TEMPLATE_DIR}/${dir}/"
        local dst="${PROJECT_ROOT}/${dir}"

        if [[ ! -d "${src}" ]]; then
            warn "Template does not contain ${dir}/, skipping."
            continue
        fi

        local staging="${dst}.orchestra-staging.$$"
        local old="${dst}.orchestra-old.$$"
        rm -rf "${staging}" "${old}"
        mkdir -p "${staging}"

        # Track in-flight state so the EXIT/INT/TERM trap can roll back if
        # anything below fails or the process is interrupted.
        CURRENT_STAGING_DIR="${staging}"
        CURRENT_OLD_DIR="${old}"
        CURRENT_LIVE_DIR="${dst}"
        SWAP_IN_PROGRESS=false

        # `cp -a` rather than rsync: the staging directory was just created
        # empty, so rsync's --delete had nothing to delete and its only job
        # here was an attribute-preserving tree copy. rsync is absent from
        # minimal images (containers, CI runners), where the updater died with
        # exit 127 partway through; cp ships with coreutils everywhere.
        # The trailing "." copies dotfiles too and preserves symlinks.
        cp -a "${src}." "${staging}/"
        if [[ "${dir}" == ".claude/skills" ]]; then
            carry_project_plugins "${dst}" "${staging}"
        fi

        if [[ -d "${dst}" ]]; then
            SWAP_IN_PROGRESS=true
            mv "${dst}" "${old}"
            mv "${staging}" "${dst}"
            SWAP_IN_PROGRESS=false
            rm -rf "${old}"
        else
            mkdir -p "$(dirname "${dst}")"
            mv "${staging}" "${dst}"
        fi

        # Swap completed; clear in-flight tracking so the trap is a no-op
        # for this directory.
        CURRENT_STAGING_DIR=""
        CURRENT_OLD_DIR=""
        CURRENT_LIVE_DIR=""

        info "Synced ${dir}/"
        UPDATED_FILES+=("${dir}/")
    done
}

sync_safe_files() {
    header "Updating Safe Files"

    for file in "${SAFE_FILES[@]}"; do
        local src="${TEMPLATE_DIR}/${file}"
        local dst="${PROJECT_ROOT}/${file}"

        if [[ ! -f "${src}" ]]; then
            warn "Template does not contain ${file}, skipping."
            continue
        fi

        mkdir -p "$(dirname "${dst}")"
        if [[ "${file}" == "scripts/update.sh" && -f "${dst}" ]] \
            && ! cmp -s "${src}" "${dst}"; then
            SELF_UPDATED=true
        fi
        # Copy via temp + mv: an atomic rename gives the destination a new
        # inode, so the running update.sh keeps reading its original file
        # instead of a half-overwritten one (self-update safety).
        cp -f "${src}" "${dst}.tmp.$$"
        mv -f "${dst}.tmp.$$" "${dst}"
        info "Updated ${file}"
        UPDATED_FILES+=("${file}")
    done

    # Ensure scripts/update.sh stays executable after self-update
    if [[ -f "${PROJECT_ROOT}/scripts/update.sh" ]]; then
        chmod +x "${PROJECT_ROOT}/scripts/update.sh"
    fi
}

# =============================================================================
# Phase 4: Legacy state migration
# =============================================================================
#
# Mutable context lives in .claude/STATE.md. Boundary helpers remain only to
# migrate older 2/3-zone AGENTS.md or CLAUDE.md files before
# retire_instruction_shadow_files and reconcile_agents_md back them up.

# Strip leading blank or ━ separator lines from stdin
_strip_leading_frame() {
    awk '
    started == 0 {
        if ($0 ~ /^[[:space:]]*$/ || $0 ~ /^# ━/) next
        started = 1
    }
    started { print }'
}

# Strip trailing blank or ━ separator lines from stdin
_strip_trailing_frame() {
    awk '
    { buf[NR] = $0 }
    END {
        last = NR
        while (last > 0 && (buf[last] ~ /^[[:space:]]*$/ || buf[last] ~ /^# ━/)) last--
        for (i = 1; i <= last; i++) print buf[i]
    }'
}

# Print content between marker1 and marker2, with surrounding frames stripped
_extract_zone_between() {
    local file="$1"
    local m1="$2"
    local m2="$3"
    awk -v m1="${m1}" -v m2="${m2}" '
        index($0, m1) { inside = 1; next }
        index($0, m2) { exit }
        inside { print }
    ' "${file}" | _strip_leading_frame | _strip_trailing_frame
}

# Print content after the marker's box, with leading frame stripped
_extract_zone_below() {
    local file="$1"
    local marker="$2"
    awk -v m="${marker}" 'found { print } index($0, m) { found = 1 }' "${file}" | _strip_leading_frame
}

# Detect a local agent-contract format: "new" | "legacy" | "none"
_detect_format() {
    local file="$1"
    local has_template=false has_repo=false has_legacy=false
    grep -q "${TEMPLATE_BOUNDARY}" "${file}" 2>/dev/null && has_template=true
    grep -q "${REPO_BOUNDARY}" "${file}" 2>/dev/null && has_repo=true
    grep -q "${LEGACY_BOUNDARY}" "${file}" 2>/dev/null && has_legacy=true

    if [[ "${has_template}" == true && "${has_repo}" == true ]]; then
        echo "new"
    elif [[ "${has_legacy}" == true ]]; then
        echo "legacy"
    else
        echo "none"
    fi
}

migrate_legacy_agent_state() {
    header "Preserving Agent State"

    local state="${PROJECT_ROOT}/.claude/STATE.md"
    mkdir -p "${PROJECT_ROOT}/.claude/docs/research" \
        "${PROJECT_ROOT}/.claude/logs" "${PROJECT_ROOT}/.claude/checkpoints"
    if [[ ! -f "${state}" ]]; then
        cp -f "${TEMPLATE_DIR}/.claude/STATE.md" "${state}"
        UPDATED_FILES+=(".claude/STATE.md")
    fi
    if [[ ! -f "${PROJECT_ROOT}/.claude/docs/DESIGN.md" ]]; then
        cp -f "${TEMPLATE_DIR}/.claude/docs/DESIGN.md" \
            "${PROJECT_ROOT}/.claude/docs/DESIGN.md"
        UPDATED_FILES+=(".claude/docs/DESIGN.md")
    fi

    local source="" fmt="none" label=""
    for label in CLAUDE.md AGENTS.md; do
        local candidate="${PROJECT_ROOT}/${label}"
        [[ -f "${candidate}" && ! -L "${candidate}" ]] || continue
        fmt="$(_detect_format "${candidate}")"
        if [[ "${fmt}" != "none" ]]; then
            source="${candidate}"
            break
        fi
    done
    [[ -n "${source}" ]] || return 0

    local migration_marker="<!-- Migrated from legacy ${label} by scripts/update.sh. -->"
    if grep -Fqx "${migration_marker}" "${state}"; then
        info "Legacy state from ${label} was already migrated."
        return 0
    fi

    local identity="" working=""
    if [[ "${fmt}" == "new" ]]; then
        identity="$(_extract_zone_between "${source}" "${TEMPLATE_BOUNDARY}" "${REPO_BOUNDARY}")"
        working="$(_extract_zone_below "${source}" "${REPO_BOUNDARY}")"
    else
        working="$(_extract_zone_below "${source}" "${LEGACY_BOUNDARY}")"
    fi
    {
        echo ""
        echo "${migration_marker}"
        [[ -z "${identity}" ]] || printf '\n%s\n' "${identity}"
        [[ -z "${working}" ]] || printf '\n%s\n' "${working}"
    } >> "${state}"
    warn "Migrated legacy agent state from ${label} to .claude/STATE.md."
}

# --- Bootstrap files: shared verbatim by scripts/install.sh and scripts/update.sh
#
# Claude Code skips the root AGENTS.md while CLAUDE.md, CLAUDE.local.md, or
# .claude/CLAUDE.md exists in the project or a parent directory. Each such file
# is backed up to .orchestra-backup-instructions-<timestamp>-<pid>/, recorded
# under PENDING_MERGE_HEADING in .claude/STATE.md (so /start-project can offer
# to merge it into AGENTS.md), and only then removed. A root file that only
# imports "@AGENTS.md" is the documented manual fallback and is kept.
#
# Callers set PROJECT_ROOT (the project), TEMPLATE_SOURCE (the template tree
# that holds the skeleton AGENTS.md and the manifest), and SCRIPT_LABEL (the
# name written into STATE.md entries). The manifest lists every AGENTS.md and
# CLAUDE.md blob a template version shipped; it tells an unmodified template
# copy from project content and is never installed into a project.
INSTRUCTION_SHADOW_FILES=(
    "CLAUDE.md"
    "CLAUDE.local.md"
    ".claude/CLAUDE.md"
)
BOOTSTRAP_MANIFEST_RELATIVE="scripts/bootstrap-template-blobs.txt"
PENDING_MERGE_HEADING="## Pending Instruction Merge"
PENDING_MERGE_NOTE="<!-- Backups of replaced instruction files. /start-project offers to merge each into AGENTS.md, then removes this section. -->"
REVIEW_LABEL="project instructions, review for merge into AGENTS.md"
INSTRUCTION_BACKUP_ROOT=""
LAST_BACKUP=""
PENDING_MERGE_ENTRIES=()

# Return 0 when the regular file only imports the root AGENTS.md: its one line,
# blank lines and one-line HTML comments aside, is "@AGENTS.md" or
# "@./AGENTS.md" (start-project/write_agents_md.py applies the same rule).
# Imports resolve relative to the importing file, so .claude/CLAUDE.md is
# never such a file.
is_agents_shim() {
    local file="$1" relative="$2"
    [[ -f "${file}" && ! -L "${file}" && "${relative}" != */* ]] || return 1
    awk '
        {
            line = $0
            gsub(/^[ \t\r\v\f]+|[ \t\r\v\f]+$/, "", line)
            if (line == "" || line ~ /^<!--.*-->$/) next
            if (line != "@AGENTS.md" && line != "@./AGENTS.md") { other = 1; exit }
            imports++
        }
        END { exit (!other && imports == 1 ? 0 : 1) }' "${file}"
}

# Return 0 when the manifest lists the blob for the path.
manifest_lists() {
    local manifest="${TEMPLATE_SOURCE}/${BOOTSTRAP_MANIFEST_RELATIVE}"
    [[ -f "${manifest}" ]] || return 1
    awk -v wanted="$1"$'\t'"$2" '
        { sub(/\r$/, "") }
        $0 == wanted { found = 1 }
        END { exit (found ? 0 : 1) }' "${manifest}"
}

# Return 0 when the regular file is byte-identical to a listed blob. Content is
# hashed without the project's filters, so no filter can make a file match.
is_bootstrap_blob() {
    local relative="$1" file="$2" sha
    [[ -f "${file}" && ! -L "${file}" ]] || return 1
    sha="$(git hash-object --no-filters -- "${file}" 2>/dev/null)" || return 1
    manifest_lists "${relative}" "${sha}"
}

# Return 0 when the root AGENTS.md was converted by /start-project (or is a
# hand-edited skeleton): it carries both Orchestra sections. CRLF line endings
# are tolerated, as start-project/write_agents_md.py tolerates them.
is_converted_agents_md() {
    awk '
        { sub(/\r$/, "") }
        $0 == "## Agent Roles" { roles = 1 }
        $0 == "## Orchestra References" { references = 1 }
        END { exit (roles && references ? 0 : 1) }' "$1"
}

# Refuse a path that is absolute, contains "..", has a symlinked parent, or
# resolves outside the project. The last component is not resolved: a
# symlinked instruction file is itself the entry, and its target is never
# followed.
safe_bootstrap_path() {
    local path="$1" root current component resolved
    local -a components
    root="$(cd "${PROJECT_ROOT}" && pwd -P)"
    if [[ -z "${path}" || "${path}" == /* || "${path}" == *".."* ]]; then
        error "Refusing unsafe bootstrap path: '${path}'"
        return 1
    fi
    current="${PROJECT_ROOT}"
    IFS='/' read -r -a components <<< "$(dirname "${path}")"
    for component in "${components[@]}"; do
        [[ "${component}" == "." || -z "${component}" ]] && continue
        current="${current}/${component}"
        if [[ -L "${current}" ]]; then
            error "Refusing ${path}: a parent directory is a symlink."
            return 1
        fi
    done
    resolved="$(realpath -m -- "$(dirname "${PROJECT_ROOT}/${path}")")/$(basename "${path}")"
    if [[ "${resolved}" != "${root}/"* ]]; then
        error "Refusing ${path}: it resolves outside the project (${resolved})."
        return 1
    fi
}

# Create a backup directory that git ignores by itself: a backup may hold an
# instruction file that was never committed (an ignored CLAUDE.local.md), and
# the project's .gitignore may lack the .orchestra-backup-*/ entry.
make_ignored_backup_dir() {
    mkdir -p -- "$1"
    [[ -e "$1/.gitignore" ]] || printf '*\n' > "$1/.gitignore"
}

ensure_instruction_backup_root() {
    if [[ -z "${INSTRUCTION_BACKUP_ROOT}" ]]; then
        INSTRUCTION_BACKUP_ROOT="${PROJECT_ROOT}/.orchestra-backup-instructions-$(date +%Y%m%d%H%M%S)-$$"
    fi
    make_ignored_backup_dir "${INSTRUCTION_BACKUP_ROOT}"
}

# Copy one project file into the backup directory and set LAST_BACKUP to the
# copy's path relative to the project. A symlink is copied as the link itself.
backup_bootstrap_file() {
    local path="$1" source="${PROJECT_ROOT}/$1" destination
    ensure_instruction_backup_root
    destination="${INSTRUCTION_BACKUP_ROOT}/${path}"
    mkdir -p -- "$(dirname "${destination}")"
    if [[ -L "${source}" ]]; then
        cp -P -- "${source}" "${destination}"
    else
        cp -p -- "${source}" "${destination}"
    fi
    LAST_BACKUP="${destination#"${PROJECT_ROOT}/"}"
}

# Remove a backed-up file and stage its removal when it is tracked. When git
# refuses (staged content that differs from both HEAD and the file), the
# staged copy stays in the index and only the file is removed.
remove_bootstrap_file() {
    local path="$1"
    if git -C "${PROJECT_ROOT}" --literal-pathspecs ls-files --error-unmatch -- "${path}" &>/dev/null; then
        git -C "${PROJECT_ROOT}" --literal-pathspecs rm -q --cached -- "${path}" &>/dev/null \
            || warn "Could not stage the removal of ${path}; its staged content stays in the index."
    fi
    rm -f -- "${PROJECT_ROOT:?}/${path}"
}

# Return 0 when .claude/STATE.md already contains the text.
state_mentions() {
    grep -Fq -- "$1" "${PROJECT_ROOT}/.claude/STATE.md" 2>/dev/null
}

# Append one entry to PENDING_MERGE_HEADING in .claude/STATE.md, creating the
# section at the end of the file when it is absent. Each entry is written
# before the file it describes is removed.
add_pending_merge_entry() {
    local state="${PROJECT_ROOT}/.claude/STATE.md"
    PENDING_MERGE_ENTRIES+=("$1")
    PENDING_ENTRY="- $1" PENDING_HEADING="${PENDING_MERGE_HEADING}" \
        PENDING_NOTE="${PENDING_MERGE_NOTE}" awk '
        {
            line[NR] = $0
            bare = $0
            sub(/\r$/, "", bare)
            if (!start && bare == ENVIRON["PENDING_HEADING"]) start = NR
            else if (start && !stop && bare ~ /^##? /) stop = NR
        }
        END {
            if (!start) {
                for (i = 1; i <= NR; i++) print line[i]
                if (NR > 0 && line[NR] != "") print ""
                print ENVIRON["PENDING_HEADING"]
                print ""
                print ENVIRON["PENDING_NOTE"]
                print ""
                print ENVIRON["PENDING_ENTRY"]
                exit
            }
            last = (stop ? stop : NR + 1) - 1
            while (last > start && line[last] ~ /^[ \t\r]*$/) last--
            for (i = 1; i <= last; i++) print line[i]
            if (last == start) print ""
            print ENVIRON["PENDING_ENTRY"]
            for (i = last + 1; i <= NR; i++) print line[i]
        }' "${state}" > "${state}.tmp.$$"
    mv -f -- "${state}.tmp.$$" "${state}"
}

# Print a link target on one line, for a STATE.md entry.
link_target() {
    local target
    target="$(readlink -- "$1")"
    printf '%s' "${target//[$'\t\r\n']/ }"
}

# How a backed-up instruction file is labelled for /start-project.
shadow_file_label() {
    local path="$1" file="${PROJECT_ROOT}/$1"
    if [[ -L "${file}" && ! -e "${file}" ]]; then
        echo "dangling symlink to $(link_target "${file}")"
    elif [[ -L "${file}" && "$(realpath -- "${file}")" == "$(realpath -m -- "${PROJECT_ROOT}/AGENTS.md")" ]]; then
        echo "legacy symlink to AGENTS.md, no merge needed"
    elif [[ -L "${file}" ]]; then
        echo "symlink to $(link_target "${file}"); ${REVIEW_LABEL}"
    elif is_bootstrap_blob "${path}" "${file}"; then
        echo "template copy, no merge needed"
    else
        echo "${REVIEW_LABEL}"
    fi
}

retire_instruction_shadow_files() {
    local path file label
    for path in "${INSTRUCTION_SHADOW_FILES[@]}"; do
        file="${PROJECT_ROOT}/${path}"
        [[ -e "${file}" || -L "${file}" ]] || continue
        safe_bootstrap_path "${path}" || continue
        if [[ ! -L "${file}" && ! -f "${file}" ]]; then
            warn "Skipped ${path}: it is not a regular file or a symlink."
            continue
        fi
        if is_agents_shim "${file}" "${path}"; then
            info "Kept ${path}: it only imports @AGENTS.md"
            continue
        fi
        label="$(shadow_file_label "${path}")"
        backup_bootstrap_file "${path}"
        add_pending_merge_entry "\`${path}\` backed up to \`${LAST_BACKUP}\` and removed by ${SCRIPT_LABEL} (${label})"
        remove_bootstrap_file "${path}"
        warn "Backed up ${path} to ${LAST_BACKUP} and removed it: Claude Code skips AGENTS.md while it exists (${label})."
    done
}

# Earlier releases moved CLAUDE.md aside to CLAUDE.md.pre-agents-md.bak*. Each
# such file is recorded once, while STATE.md does not name it yet, and is left
# where it is.
record_earlier_claude_md_backups() {
    local file name label
    for file in "${PROJECT_ROOT}"/CLAUDE.md.pre-agents-md.bak*; do
        [[ -e "${file}" || -L "${file}" ]] || continue
        name="$(basename -- "${file}")"
        state_mentions "\`${name}\`" && continue
        if is_bootstrap_blob "CLAUDE.md" "${file}"; then
            label="template copy, no merge needed"
        else
            label="${REVIEW_LABEL}"
        fi
        add_pending_merge_entry "\`${name}\` was moved aside by an earlier install or update and is left in place (${label}); delete it once reviewed"
        warn "Recorded ${name} under '${PENDING_MERGE_HEADING}' in .claude/STATE.md (${label})."
    done
}

# Instruction files in a parent directory also make Claude Code skip
# AGENTS.md. They are outside the project, so they are only reported.
warn_ancestor_shadowing() {
    local dir name file user_memory="${HOME:-/nonexistent}/.claude/CLAUDE.md"
    dir="$(dirname "$(cd "${PROJECT_ROOT}" && pwd -P)")"
    while :; do
        for name in "${INSTRUCTION_SHADOW_FILES[@]}"; do
            file="${dir%/}/${name}"
            [[ "${file}" == "${user_memory}" ]] && continue
            if [[ -f "${file}" ]] && ! is_agents_shim "${file}" "${name}"; then
                warn "${file} (a parent directory) makes Claude Code skip AGENTS.md here."
            fi
        done
        [[ "${dir}" == "/" ]] && break
        dir="$(dirname "${dir}")"
    done
}

# Write the template skeleton to the root AGENTS.md through a rename, so a
# symlink there is replaced, never written through.
install_skeleton() {
    local temporary="${PROJECT_ROOT}/.AGENTS.md.tmp.$$"
    cp -f -- "${TEMPLATE_SOURCE}/AGENTS.md" "${temporary}"
    mv -f -- "${temporary}" "${PROJECT_ROOT}/AGENTS.md"
}
# --- End of the shared bootstrap functions

retire_shadowing_instruction_files() {
    header "Retiring Files That Shadow AGENTS.md"

    local recorded=${#PENDING_MERGE_ENTRIES[@]}
    retire_instruction_shadow_files
    record_earlier_claude_md_backups
    if [[ ${#PENDING_MERGE_ENTRIES[@]} -eq ${recorded} ]]; then
        info "No CLAUDE.md, CLAUDE.local.md, or .claude/CLAUDE.md to retire."
    fi
}

# How reconcile_agents_md found the root AGENTS.md; save_committed_agents_md
# reads it.
AGENTS_MD_FOUND=""

# Root AGENTS.md is project-owned once /start-project converts it. Cases, in
# order: missing -> install the skeleton; symlink -> back up, replace, record;
# the current skeleton -> keep; a shipped template version -> replace without a
# backup; converted -> keep (whatever text it quotes); a legacy zoned file, as
# _detect_format reads it (its zones were already migrated) -> back up,
# replace, record; anything else is a customized contract -> keep, warn, and
# record once so /start-project can adopt it.
reconcile_agents_md() {
    header "Reconciling Root AGENTS.md"

    local destination="${PROJECT_ROOT}/AGENTS.md" link
    if [[ ! -f "${TEMPLATE_SOURCE}/AGENTS.md" ]]; then
        warn "Template does not contain AGENTS.md, skipping."
        return 0
    fi
    safe_bootstrap_path "AGENTS.md" || return 0

    if [[ ! -e "${destination}" && ! -L "${destination}" ]]; then
        AGENTS_MD_FOUND="missing"
        install_skeleton
        UPDATED_FILES+=("AGENTS.md (skeleton)")
        info "Installed the AGENTS.md skeleton; run /start-project to convert it."
    elif [[ -L "${destination}" ]]; then
        AGENTS_MD_FOUND="symlink"
        link="$(link_target "${destination}")"
        backup_bootstrap_file "AGENTS.md"
        add_pending_merge_entry "\`AGENTS.md\` (a symlink to ${link}) backed up to \`${LAST_BACKUP}\` and replaced by the skeleton by ${SCRIPT_LABEL} (${REVIEW_LABEL})"
        install_skeleton
        UPDATED_FILES+=("AGENTS.md (skeleton; the symlink was backed up)")
        warn "Backed up the AGENTS.md symlink to ${LAST_BACKUP} and installed the skeleton."
    elif [[ ! -f "${destination}" ]]; then
        AGENTS_MD_FOUND="other"
        _keep_legacy_path "AGENTS.md" "it is not a regular file"
    elif cmp -s "${TEMPLATE_SOURCE}/AGENTS.md" "${destination}"; then
        AGENTS_MD_FOUND="skeleton"
        info "AGENTS.md matches the current skeleton; run /start-project to convert it."
    elif is_bootstrap_blob "AGENTS.md" "${destination}"; then
        AGENTS_MD_FOUND="shipped"
        install_skeleton
        UPDATED_FILES+=("AGENTS.md (skeleton)")
        info "AGENTS.md was a shipped template version; replaced it with the skeleton (run /start-project to convert it)."
    elif is_converted_agents_md "${destination}"; then
        AGENTS_MD_FOUND="converted"
        info "Preserved project-owned AGENTS.md; template updates never rewrite it."
    elif [[ "$(_detect_format "${destination}")" != "none" ]]; then
        AGENTS_MD_FOUND="zoned"
        backup_bootstrap_file "AGENTS.md"
        add_pending_merge_entry "\`AGENTS.md\` (legacy zoned format; its zones were migrated into this file) backed up to \`${LAST_BACKUP}\` and replaced by the skeleton by ${SCRIPT_LABEL} (${REVIEW_LABEL})"
        install_skeleton
        UPDATED_FILES+=("AGENTS.md (skeleton; the zoned file was backed up)")
        warn "Backed up legacy zoned AGENTS.md to ${LAST_BACKUP} and installed the skeleton."
    else
        AGENTS_MD_FOUND="unrecognized"
        _keep_legacy_path "AGENTS.md" "it is not a shipped template version and has no Orchestra sections; adopt the skeleton with /start-project (write_agents_md.py --adopt-unrecognized)"
        if ! state_mentions "\`AGENTS.md\` is not a shipped template version"; then
            add_pending_merge_entry "\`AGENTS.md\` is not a shipped template version and has no Orchestra sections; kept. Adopt the skeleton with /start-project (\`write_agents_md.py --adopt-unrecognized\`)."
        fi
    fi
    save_committed_agents_md
}

# Updaters before this release overwrote AGENTS.md without a backup, and only
# then asked for a second run (and to commit). When the working tree holds
# template content, walk the last COMMITTED_AGENTS_MD_DEPTH committed versions
# past shipped versions and the skeleton; the first other version decides. A
# legacy zoned file ends the walk (the migration already moved its zones, and
# anything older predates it); any other is the project's own text: save it
# and record it once.
COMMITTED_AGENTS_MD_DEPTH=10
newest_committed_project_agents_md() {
    local commit entry mode type sha skeleton_sha
    skeleton_sha="$(git hash-object --no-filters -- "${TEMPLATE_SOURCE}/AGENTS.md")"
    while read -r commit; do
        entry="$(git -C "${PROJECT_ROOT}" ls-tree "${commit}" -- AGENTS.md 2>/dev/null)" || continue
        [[ -n "${entry}" ]] || continue
        read -r mode type sha _ <<< "${entry}"
        [[ "${type}" == "blob" && ( "${mode}" == "100644" || "${mode}" == "100755" ) ]] || continue
        [[ "${sha}" != "${skeleton_sha}" ]] || continue
        manifest_lists "AGENTS.md" "${sha}" && continue
        # A substitution, not a pipe: under pipefail an early-exiting grep -q
        # could fail the pipeline and let a zoned blob through.
        [[ "$(git -C "${PROJECT_ROOT}" cat-file blob "${sha}")" == *"@orchestra:"* ]] && return 1
        printf '%s %s\n' "${commit}" "${sha}"
        return 0
    done < <(git -C "${PROJECT_ROOT}" log -n "${COMMITTED_AGENTS_MD_DEPTH}" --format=%H -- AGENTS.md 2>/dev/null)
    return 1
}

save_committed_agents_md() {
    case "${AGENTS_MD_FOUND}" in
        skeleton|shipped) ;;
        *) return 0 ;;
    esac
    local found commit sha saved
    found="$(newest_committed_project_agents_md)" || return 0
    read -r commit sha <<< "${found}"
    state_mentions "${sha}" && return 0

    ensure_instruction_backup_root
    saved="${INSTRUCTION_BACKUP_ROOT}/AGENTS.md.committed"
    git -C "${PROJECT_ROOT}" cat-file blob "${sha}" > "${saved}"
    saved="${saved#"${PROJECT_ROOT}/"}"
    add_pending_merge_entry "committed \`AGENTS.md\` (blob \`${sha}\`, commit \`${commit:0:12}\`) differed from every shipped version; saved to \`${saved}\` by ${SCRIPT_LABEL} (${REVIEW_LABEL})"
    warn "A committed AGENTS.md differed from every shipped version; saved it to ${saved}."
}

# =============================================================================
# Phase 5: Native settings migration and diff
# =============================================================================
migrate_native_settings_paths() {
    local settings="${PROJECT_ROOT}/.claude/settings.json"
    [[ -f "${settings}" ]] || return 0
    if ! grep -Eq '\.agents/(hooks|logs)/' "${settings}"; then
        return 0
    fi

    sed -i -e 's#\.agents/hooks/#.claude/hooks/#g' \
        -e 's#\.agents/logs/#.claude/logs/#g' "${settings}"
    UPDATED_FILES+=(".claude/settings.json (migrated hook and log paths)")
    info "Migrated legacy .agents paths in settings to .claude paths."
}

check_settings_files() {
    header "Checking Settings Files"

    for file in "${SETTINGS_FILES[@]}"; do
        local src="${TEMPLATE_DIR}/${file}"
        local dst="${PROJECT_ROOT}/${file}"

        if [[ ! -f "${src}" ]]; then
            warn "Template does not contain ${file}, skipping."
            continue
        fi

        if [[ ! -f "${dst}" ]]; then
            info "Local ${file} does not exist. You may want to copy it from the template."
            info "  cp ${src} ${dst}"
            continue
        fi

        local settings_diff
        settings_diff="$(diff -u "${dst}" "${src}" --label "local" --label "template" 2>/dev/null || true)"

        if [[ -n "${settings_diff}" ]]; then
            warn "${file} differs from template (NOT auto-merged):"
            echo "${settings_diff}"
            echo ""
            warn "Please review and merge ${file} manually."
        else
            info "${file} matches template. No action needed."
        fi
    done

    warn_codex_model_pin
    warn_retired_hooks
}

# Hooks that injected routing and review reminders were retired; each file now
# ships as a no-op stub so a settings.json that still names it keeps working.
# settings.json is project-owned, so the stale entries are only reported.
RETIRED_HOOKS=(
    "agent-router.py"
    "check-codex-before-write.py"
    "check-codex-after-plan.py"
    "post-implementation-review.py"
    "error-to-codex.py"
    "post-test-analysis.py"
)

warn_retired_hooks() {
    local settings="${PROJECT_ROOT}/.claude/settings.json"
    local hook
    local found=()
    [[ -f "${settings}" && ! -L "${settings}" ]] || return 0

    for hook in "${RETIRED_HOOKS[@]}"; do
        if grep -Fq "hooks/${hook}" "${settings}"; then
            found+=("${hook}")
        fi
    done
    [[ ${#found[@]} -gt 0 ]] || return 0

    warn ".claude/settings.json still calls retired hooks: ${found[*]}."
    warn "They are now no-op stubs; remove their entries from settings.json (see the diff above). This script does not remove them."
}

# Orchestra resolves the Codex model on every call; an env.CODEX_MODEL pin in
# settings.json overrides that. settings.json is project-owned, so the pin is
# only reported, never removed.
warn_codex_model_pin() {
    local settings="${PROJECT_ROOT}/.claude/settings.json"
    local value=""
    [[ -f "${settings}" && ! -L "${settings}" ]] || return 0

    if ! value="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("env",{}).get("CODEX_MODEL",""))' "${settings}" 2>/dev/null)"; then
        value=""
        if grep -q '"CODEX_MODEL"' "${settings}" 2>/dev/null; then
            value="<unparsed>"
        fi
    fi
    [[ -n "${value}" ]] || return 0

    warn ".claude/settings.json sets env.CODEX_MODEL=${value}, which pins Codex to one model version."
    warn "Orchestra now resolves the newest model of the Codex plug-in's family on every call; remove env.CODEX_MODEL to follow it. This script never edits settings.json."
}

# =============================================================================
# Phase 6: Installed Orchestra version update
# =============================================================================
update_version() {
    header "Updating Orchestra Version"

    if [[ -f "${TEMPLATE_DIR}/VERSION" ]]; then
        local destination="${PROJECT_ROOT}/${LOCAL_VERSION_FILE}"
        mkdir -p "$(dirname "${destination}")"
        cp -f "${TEMPLATE_DIR}/VERSION" "${destination}.tmp.$$"
        mv -f "${destination}.tmp.$$" "${destination}"
        info "${LOCAL_VERSION_FILE} updated to ${BOLD}${NEW_VERSION}${RESET}"
        UPDATED_FILES+=("${LOCAL_VERSION_FILE}")
    else
        warn "No VERSION file in template. Skipping version update."
    fi
}

# =============================================================================
# Phase 7: Summary
# =============================================================================
print_summary() {
    header "Update Summary"

    echo ""
    info "Version: ${BOLD}${OLD_VERSION}${RESET} -> ${BOLD}${NEW_VERSION}${RESET}"
    echo ""

    if [[ ${#UPDATED_FILES[@]} -gt 0 ]]; then
        info "Updated files/directories:"
        for item in "${UPDATED_FILES[@]}"; do
            if [[ "${item}" == REMOVED:* ]]; then
                echo "  ${RED}-${RESET} ${item#REMOVED: }"
            else
                echo "  ${GREEN}+${RESET} ${item}"
            fi
        done
    else
        info "No files were updated."
    fi

    echo ""

    # Check if settings file differed
    for file in "${SETTINGS_FILES[@]}"; do
        local src="${TEMPLATE_DIR}/${file}"
        local dst="${PROJECT_ROOT}/${file}"
        if [[ -f "${src}" && -f "${dst}" ]]; then
            local settings_diff
            settings_diff="$(diff -q "${dst}" "${src}" 2>/dev/null || true)"
            if [[ -n "${settings_diff}" ]]; then
                warn "Remember to review and manually merge: ${BOLD}${file}${RESET}"
            fi
        fi
    done

    echo ""

    if [[ ${#KEPT_PLUGINS[@]} -gt 0 ]]; then
        info "Kept project plug-ins:"
        for item in "${KEPT_PLUGINS[@]}"; do
            echo "  ${GREEN}=${RESET} ${item}"
        done
        echo ""
    fi

    if [[ ${#KEPT_LEGACY_PATHS[@]} -gt 0 ]]; then
        warn "Kept legacy paths (review manually):"
        for item in "${KEPT_LEGACY_PATHS[@]}"; do
            echo "  ${YELLOW}!${RESET} ${item}"
        done
        echo ""
    fi

    warn_ancestor_shadowing
    if [[ ${#PENDING_MERGE_ENTRIES[@]} -gt 0 ]]; then
        warn "Recorded under '${PENDING_MERGE_HEADING}' in .claude/STATE.md (run /start-project to merge them):"
        for item in "${PENDING_MERGE_ENTRIES[@]}"; do
            echo "  ${YELLOW}!${RESET} ${item}"
        done
        echo ""
    fi

    if [[ "${SELF_UPDATED}" == "true" ]]; then
        warn "scripts/update.sh itself was updated during this run."
        warn "Run ${BOLD}./scripts/update.sh${RESET} once more to sync targets added in the new version (e.g. new template directories)."
        echo ""
    fi

    info "Please review the changes and commit when ready:"
    echo "  git add -A && git commit -m \"chore: update orchestra template to ${NEW_VERSION}\""
    echo ""
}

# =============================================================================
# Main
# =============================================================================
main() {
    echo "${BOLD}Claude Code Orchestra — Template Updater${RESET}"

    parse_args "$@"
    preflight_checks
    fetch_template
    migrate_legacy_native_data
    cleanup_legacy_template_files
    migrate_legacy_agent_state
    retire_shadowing_instruction_files
    sync_safe_dirs
    sync_safe_files
    reconcile_agents_md
    migrate_native_settings_paths
    check_settings_files
    update_version
    print_summary

    info "Done!"
}

main "$@"
