#!/usr/bin/env bash
# Install Claude Code Orchestra into an existing Git repository.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd -P)"
TEMPLATE_SOURCE="${SOURCE_ROOT}"
SCRIPT_LABEL="scripts/install.sh"
TEMPLATE_OWNED_DIRS=(
    ".claude/rules"
    ".claude/skills"
    ".claude/agents"
    ".claude/hooks"
)
# .agents/, .codex/ and .gemini/ belong to the project (Codex and Antigravity
# read their own native skills and rules there), so the installer never touches
# them. Files that earlier template versions shipped there are retired by
# scripts/update.sh, which removes only unchanged copies.
# Template-owned files that no template-owned directory already covers.
# `.claude/rules/`, `.claude/skills/`, `.claude/agents/`, `.claude/hooks/`,
# above are replaced wholesale, so their contents must not be repeated here.
TEMPLATE_OWNED_FILES=(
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
# Machine-readable native settings. These are the user's to edit — a downstream
# project changes its model, approval policy, or hooks here — so they are never
# overwritten; when they differ from the template a merge candidate is written
# beside them. Format: "<settings-path>:<candidate-path>".
NATIVE_SETTINGS=(
    ".claude/settings.json:.claude/settings.orchestra.json"
)
PROJECT_FILES_IF_MISSING=(
    ".claude/STATE.md"
    ".claude/docs/DESIGN.md"
    ".claude/docs/research/.gitkeep"
)
# CLAUDE.local.md is deliberately not ignored: an ignored copy would still
# make Claude Code skip AGENTS.md, only out of sight.
GITIGNORE_ENTRIES=(
    ".claude/settings.local.json"
    ".claude/settings.orchestra.json"
    ".claude/logs/"
    ".claude/checkpoints/"
    ".orchestra-backup-*/"
)

AUTO_YES=false
FORCE=false
TARGET_ARG="."
TARGET_SET=false
PROJECT_ROOT=""
BACKUP_ROOT=""
CONFLICTS=()

info() { echo "[INFO] $*"; }
warn() { echo "[WARN] $*"; }
error() { echo "[ERROR] $*" >&2; }

usage() {
    cat <<'EOF'
Usage: scripts/install.sh [OPTIONS] [TARGET_DIR]

Install Claude Code Orchestra into an existing Git repository.

Options:
  -y, --yes    Skip confirmation prompts
  -f, --force  Back up and replace conflicting template-owned paths
  -h, --help   Show this help message

The template installs the root AGENTS.md skeleton; run /start-project in
Claude Code afterwards to convert it into the project's own instructions.
Existing CLAUDE.md, CLAUDE.local.md, and .claude/CLAUDE.md files stop Claude
Code from loading AGENTS.md, so they are backed up to
.orchestra-backup-instructions-*/ and removed; a root file that only imports
@AGENTS.md is kept. An existing AGENTS.md that is neither a shipped template
version nor already converted is backed up before the skeleton replaces it.
Each backup is printed and recorded under "## Pending Instruction Merge" in
.claude/STATE.md so /start-project can offer to merge it. Existing
.claude/settings.json is never overwritten; a merge candidate is written to
.claude/settings.orchestra.json when the files differ.
EOF
}

parse_args() {
    while [[ $# -gt 0 ]]; do
        case "$1" in
            -y|--yes)
                AUTO_YES=true
                shift
                ;;
            -f|--force)
                FORCE=true
                shift
                ;;
            -h|--help)
                usage
                exit 0
                ;;
            -*)
                error "Unknown option: $1"
                usage >&2
                exit 2
                ;;
            *)
                if [[ "${TARGET_SET}" == true ]]; then
                    error "Only one TARGET_DIR may be specified."
                    exit 2
                fi
                TARGET_ARG="$1"
                TARGET_SET=true
                shift
                ;;
        esac
    done
}

require_source_paths() {
    local path
    for path in "${TEMPLATE_OWNED_DIRS[@]}" \
        "${TEMPLATE_OWNED_FILES[@]}" "${PROJECT_FILES_IF_MISSING[@]}" \
        "AGENTS.md" "${BOOTSTRAP_MANIFEST_RELATIVE}" ".claude/settings.json" \
        "VERSION"; do
        if [[ ! -e "${SOURCE_ROOT}/${path}" && ! -L "${SOURCE_ROOT}/${path}" ]]; then
            error "Template source is incomplete: ${path} is missing."
            exit 1
        fi
    done
}

resolve_target() {
    if [[ ! -d "${TARGET_ARG}" ]]; then
        error "Target directory does not exist: ${TARGET_ARG}"
        exit 2
    fi
    PROJECT_ROOT="$(cd "${TARGET_ARG}" && pwd -P)"
    if [[ "${PROJECT_ROOT}" == "${SOURCE_ROOT}" ]]; then
        error "The template repository cannot be installed into itself."
        error "Use scripts/update.sh to update an existing installation."
        exit 2
    fi
    if ! git -C "${PROJECT_ROOT}" rev-parse --is-inside-work-tree &>/dev/null; then
        error "Target is not a Git repository: ${PROJECT_ROOT}"
        exit 2
    fi
}

validate_destination_paths() {
    local path resolved parent component current
    local paths=(
        "${TEMPLATE_OWNED_DIRS[@]}"
        "${TEMPLATE_OWNED_FILES[@]}"
        "${PROJECT_FILES_IF_MISSING[@]}"
        "AGENTS.md"
        "${INSTRUCTION_SHADOW_FILES[@]}"
        ".claude/settings.json"
        ".claude/settings.orchestra.json"
        ".claude/orchestra-version"
        ".gitignore"
    )
    for path in "${paths[@]}"; do
        current="${PROJECT_ROOT}"
        parent="$(dirname "${path}")"
        IFS='/' read -r -a parent_components <<< "${parent}"
        for component in "${parent_components[@]}"; do
            [[ "${component}" == "." || -z "${component}" ]] && continue
            current="${current}/${component}"
            if [[ -L "${current}" ]]; then
                error "Refusing symlinked parent for managed path: ${path}"
                exit 2
            fi
        done

        resolved="$(realpath -m -- "${PROJECT_ROOT}/${path}")"
        if [[ "${resolved}" != "${PROJECT_ROOT}/"* ]]; then
            error "Refusing path that resolves outside the target: ${path} -> ${resolved}"
            exit 2
        fi
    done
}

is_instruction_shadow_file() {
    local name
    for name in "${INSTRUCTION_SHADOW_FILES[@]}"; do
        [[ "$1" == "${name}" ]] && return 0
    done
    return 1
}

validate_project_files() {
    local path destination
    local project_files=(
        "AGENTS.md"
        "${INSTRUCTION_SHADOW_FILES[@]}"
        ".claude/settings.json"
        ".claude/STATE.md"
        ".claude/docs/DESIGN.md"
        ".gitignore"
    )
    for path in "${project_files[@]}"; do
        destination="${PROJECT_ROOT}/${path}"
        if [[ -L "${destination}" ]]; then
            # A CLAUDE.md-family link (pre-2.0 installs shipped CLAUDE.md ->
            # AGENTS.md) is backed up as a link and removed, never followed.
            # Any other symlink here is still refused.
            if ! is_instruction_shadow_file "${path}"; then
                error "Refusing project-owned symlink: ${path}"
                exit 2
            fi
            continue
        fi
        if [[ -e "${destination}" && ! -f "${destination}" ]]; then
            error "Expected a regular file at project-owned path: ${path}"
            exit 2
        fi
        if [[ -f "${destination}" && ! -r "${destination}" ]]; then
            error "Project-owned file is not readable: ${path}"
            exit 2
        fi
    done
}

collect_conflicts() {
    local path
    for path in "${TEMPLATE_OWNED_DIRS[@]}" "${TEMPLATE_OWNED_FILES[@]}"; do
        if [[ -e "${PROJECT_ROOT}/${path}" || -L "${PROJECT_ROOT}/${path}" ]]; then
            CONFLICTS+=("${path}")
        fi
    done

    if [[ ${#CONFLICTS[@]} -eq 0 ]]; then
        return 0
    fi

    warn "Template-owned paths already exist:"
    printf '  %s\n' "${CONFLICTS[@]}"
    if [[ "${FORCE}" == false ]]; then
        error "Installation stopped before making changes."
        error "Review the paths, then re-run with --force to back up and replace them."
        exit 2
    fi
}

confirm_install() {
    local status
    status="$(git -C "${PROJECT_ROOT}" status --porcelain 2>/dev/null || true)"
    if [[ -n "${status}" ]]; then
        warn "The target repository has uncommitted or untracked changes."
    fi
    if [[ "${AUTO_YES}" == true ]]; then
        return 0
    fi

    local response
    read -r -p "Install Orchestra into ${PROJECT_ROOT}? [y/N] " response
    case "${response}" in
        [yY]|[yY][eE][sS]) ;;
        *)
            info "Installation cancelled."
            exit 0
            ;;
    esac
}

backup_conflicts() {
    [[ ${#CONFLICTS[@]} -gt 0 ]] || return 0

    BACKUP_ROOT="${PROJECT_ROOT}/.orchestra-backup-$(date +%Y%m%d%H%M%S)-$$"
    make_ignored_backup_dir "${BACKUP_ROOT}"
    local path
    for path in "${CONFLICTS[@]}"; do
        mkdir -p "${BACKUP_ROOT}/$(dirname "${path}")"
        cp -a "${PROJECT_ROOT}/${path}" "${BACKUP_ROOT}/${path}"
    done
    warn "Conflicting paths were backed up to ${BACKUP_ROOT}"
}

# Remove Python bytecode that cp -a copied from the source working tree (it is
# ignored there, never shipped). Scoped strictly to the destination passed in.
prune_bytecode() {
    local destination="$1"
    [[ -d "${destination}" ]] || return 0
    find "${destination}" -name __pycache__ -type d -prune -exec rm -rf -- {} +
    find "${destination}" -name '*.pyc' -type f -delete
}

copy_owned_paths() {
    local path destination temporary
    for path in "${TEMPLATE_OWNED_DIRS[@]}"; do
        destination="${PROJECT_ROOT}/${path}"
        rm -rf -- "${destination}"
        mkdir -p "$(dirname "${destination}")"
        cp -a "${SOURCE_ROOT}/${path}" "${destination}"
        prune_bytecode "${destination}"
        info "Installed ${path}/"
    done

    for path in "${TEMPLATE_OWNED_FILES[@]}"; do
        destination="${PROJECT_ROOT}/${path}"
        mkdir -p "$(dirname "${destination}")"
        temporary="${destination}.tmp.$$"
        cp -a "${SOURCE_ROOT}/${path}" "${temporary}"
        mv -f "${temporary}" "${destination}"
        info "Installed ${path}"
    done
    chmod +x "${PROJECT_ROOT}/scripts/check.sh" \
        "${PROJECT_ROOT}/scripts/install.sh" "${PROJECT_ROOT}/scripts/update.sh"
}

copy_project_files_if_missing() {
    local path destination
    mkdir -p "${PROJECT_ROOT}/.claude/logs" "${PROJECT_ROOT}/.claude/checkpoints"
    for path in "${PROJECT_FILES_IF_MISSING[@]}"; do
        destination="${PROJECT_ROOT}/${path}"
        if [[ -e "${destination}" || -L "${destination}" ]]; then
            info "Preserved existing ${path}"
            continue
        fi
        mkdir -p "$(dirname "${destination}")"
        cp -a "${SOURCE_ROOT}/${path}" "${destination}"
        info "Installed ${path}"
    done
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

# An existing root AGENTS.md is replaced while it is the skeleton or a shipped
# template version, kept once /start-project has converted it, and otherwise
# backed up and recorded before the skeleton replaces it: at install time it
# is by definition not yet the project's Orchestra bootstrap.
install_agents_md() {
    local destination="${PROJECT_ROOT}/AGENTS.md"
    if [[ ! -e "${destination}" ]]; then
        install_skeleton
        info "Installed the AGENTS.md skeleton; run /start-project to convert it."
    elif cmp -s "${TEMPLATE_SOURCE}/AGENTS.md" "${destination}"; then
        info "AGENTS.md already matches the skeleton; run /start-project to convert it."
    elif is_bootstrap_blob "AGENTS.md" "${destination}"; then
        install_skeleton
        info "Replaced a shipped template AGENTS.md with the skeleton; run /start-project to convert it."
    elif is_converted_agents_md "${destination}"; then
        info "Preserved project-owned AGENTS.md (already in Orchestra format)"
    else
        backup_bootstrap_file "AGENTS.md"
        add_pending_merge_entry "\`AGENTS.md\` backed up to \`${LAST_BACKUP}\` and replaced by the skeleton by ${SCRIPT_LABEL} (${REVIEW_LABEL})"
        install_skeleton
        warn "Backed up AGENTS.md to ${LAST_BACKUP} and installed the skeleton; /start-project offers to merge it."
    fi
}

install_bootstrap_files() {
    retire_instruction_shadow_files
    record_earlier_claude_md_backups
    install_agents_md
}

install_settings() {
    local entry settings_path candidate_path source destination candidate
    for entry in "${NATIVE_SETTINGS[@]}"; do
        settings_path="${entry%%:*}"
        candidate_path="${entry##*:}"
        source="${SOURCE_ROOT}/${settings_path}"
        destination="${PROJECT_ROOT}/${settings_path}"
        candidate="${PROJECT_ROOT}/${candidate_path}"
        mkdir -p "$(dirname "${destination}")"

        if [[ ! -f "${destination}" ]]; then
            cp -a "${source}" "${destination}"
            info "Installed ${settings_path}"
            continue
        fi
        if cmp -s "${source}" "${destination}"; then
            info "Preserved matching ${settings_path}"
            continue
        fi

        cp -a "${source}" "${candidate}.tmp.$$"
        mv -f "${candidate}.tmp.$$" "${candidate}"
        warn "Preserved existing ${settings_path}."
        warn "Merge required Orchestra settings from ${candidate_path}, then delete the candidate."
    done

    warn_codex_model_pin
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

install_version_marker() {
    local destination="${PROJECT_ROOT}/.claude/orchestra-version"
    cp -a "${SOURCE_ROOT}/VERSION" "${destination}.tmp.$$"
    mv -f "${destination}.tmp.$$" "${destination}"
    info "Recorded Orchestra version in .claude/orchestra-version"
}

ensure_gitignore_entries() {
    local gitignore="${PROJECT_ROOT}/.gitignore"
    local missing=()
    local entry
    touch "${gitignore}"
    for entry in "${GITIGNORE_ENTRIES[@]}"; do
        if ! grep -Fqx "${entry}" "${gitignore}"; then
            missing+=("${entry}")
        fi
    done
    [[ ${#missing[@]} -gt 0 ]] || return 0

    if [[ -s "${gitignore}" ]]; then
        echo "" >> "${gitignore}"
    fi
    echo "# Claude Code Orchestra local state" >> "${gitignore}"
    printf '%s\n' "${missing[@]}" >> "${gitignore}"
    info "Updated .gitignore with Orchestra local-state paths"
}

print_summary() {
    echo ""
    info "Claude Code Orchestra installation complete."
    info "Project files such as README.md and VERSION were preserved."
    warn_ancestor_shadowing
    if [[ ${#PENDING_MERGE_ENTRIES[@]} -gt 0 ]]; then
        warn "Recorded under '${PENDING_MERGE_HEADING}' in .claude/STATE.md (offered for merging by /start-project):"
        printf '  %s\n' "${PENDING_MERGE_ENTRIES[@]}"
    fi
    if [[ -f "${PROJECT_ROOT}/.claude/settings.orchestra.json" ]]; then
        warn "Complete the settings merge before starting Claude Code."
    else
        info "Next: start Claude Code and run /start-project (not the built-in /init, which creates CLAUDE.md)."
    fi
}

main() {
    parse_args "$@"
    require_source_paths
    resolve_target
    validate_destination_paths
    validate_project_files
    collect_conflicts
    confirm_install
    backup_conflicts
    copy_owned_paths
    copy_project_files_if_missing
    install_bootstrap_files
    install_settings
    install_version_marker
    ensure_gitignore_entries
    print_summary
}

main "$@"
