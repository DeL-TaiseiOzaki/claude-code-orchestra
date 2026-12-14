#!/usr/bin/env bash
# scripts/check.sh -- Consistency checker for the repository's agent contracts.
# Validates shared contracts, the root AGENTS.md bootstrap, tier IDs,
# version-free model policy, CLI plug-in profiles, updater config, and the
# SKILL.md size limit.
# Exit 0 only if all checks pass.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

PASS=0
FAIL=0

check() {
    local name="$1"
    shift
    if "$@"; then
        echo "PASS: ${name}"
        PASS=$((PASS + 1))
    else
        echo "FAIL: ${name}"
        FAIL=$((FAIL + 1))
    fi
}

# --------------------------------------------------------------------------
# 1) Every relative markdown link / canonical-file path in INDEX.md exists
# --------------------------------------------------------------------------
check_index_links() {
    local index="${ROOT}/.claude/docs/INDEX.md"
    if [[ ! -f "${index}" ]]; then
        echo "  INDEX.md not found"
        return 1
    fi
    local ok=true
    # Extract paths that look like relative refs: backtick-wrapped or link targets
    # Matches: `path/to/file` and (path/to/file) patterns
    local paths
    paths=$(grep -oE '`\.[^`]+`' "${index}" | tr -d '`' || true)
    paths+=$'\n'
    paths+=$(grep -oE '\(\.[^)]+\)' "${index}" | tr -d '()' || true)
    # Deduplicate and filter
    paths=$(echo "${paths}" | sort -u | grep -v '^$' || true)
    while IFS= read -r p; do
        [[ -z "${p}" ]] && continue
        local target="${ROOT}/${p}"
        if [[ ! -e "${target}" ]]; then
            echo "  Missing: ${p}"
            ok=false
        fi
    done <<< "${paths}"
    ${ok}
}
check "INDEX.md links resolve" check_index_links

# --------------------------------------------------------------------------
# 2) Tier IDs default/sol/fable all appear in tiers.md
# --------------------------------------------------------------------------
check_tier_ids() {
    local tiers="${ROOT}/.claude/rules/tiers.md"
    if [[ ! -f "${tiers}" ]]; then
        echo "  tiers.md not found"
        return 1
    fi
    local ok=true
    for id in default sol fable; do
        if ! grep -q "\`${id}\`" "${tiers}"; then
            echo "  Missing tier ID: ${id}"
            ok=false
        fi
    done
    ${ok}
}
check "Tier IDs present in tiers.md" check_tier_ids

# --------------------------------------------------------------------------
# 3a) No pinned model versions in template-owned files. Models are resolved per
#     call from each CLI plug-in's family policy (cli.json), so a version
#     literal here is a pin that goes stale. The scope is template-owned paths
#     only: this script ships downstream, and project docs -- root AGENTS.md
#     included -- may name models.
# --------------------------------------------------------------------------
check_no_model_version_literals() {
    local -a scope=(
        "${ROOT}/.claude/rules"
        "${ROOT}/.claude/skills"
        "${ROOT}/.claude/agents"
        "${ROOT}/.claude/hooks"
        "${ROOT}/.claude/docs/INDEX.md"
        "${ROOT}/.claude/docs/change_main.md"
        "${ROOT}/.claude/docs/CODEX_HANDOFF_PLAYBOOK.md"
    )
    local -a existing=()
    local entry
    for entry in "${scope[@]}"; do
        [[ -e "${entry}" ]] && existing+=("${entry}")
    done
    ((${#existing[@]} > 0)) || return 0

    local hits
    hits=$(grep -rnE '(^|[^A-Za-z0-9_])(gpt|gemini)-[0-9]' \
        --include='*.md' --include='*.py' --include='*.sh' \
        --include='*.json' --include='*.toml' \
        "${existing[@]}" 2>/dev/null || true)
    if [[ -n "${hits}" ]]; then
        local hit_file hit_line
        while IFS=: read -r hit_file hit_line _; do
            echo "  Version literal: ${hit_file#"${ROOT}/"}:${hit_line}"
        done <<< "${hits}"
        return 1
    fi
}
check "No pinned model versions" check_no_model_version_literals

# --------------------------------------------------------------------------
# 3b) Every CLI plug-in profile (.claude/skills/*/cli.json) is valid. A project
#     that deleted a plug-in simply has fewer profiles; none at all is fine.
# --------------------------------------------------------------------------
check_cli_plugins() {
    local -a profiles=()
    local profile
    for profile in "${ROOT}"/.claude/skills/*/cli.json; do
        [[ -e "${profile}" ]] && profiles+=("${profile}")
    done
    if ((${#profiles[@]} == 0)); then
        echo "  No CLI plug-ins installed"
        return 0
    fi
    python3 "${ROOT}/.claude/skills/_shared/model_resolver.py" \
        --project-root "${ROOT}" --check-profiles
}
check "CLI plug-in profiles valid" check_cli_plugins

# --------------------------------------------------------------------------
# 4) Template-owned runtime subdirectories are listed in SAFE_DIRS
# --------------------------------------------------------------------------
check_safe_dirs() {
    local update="${ROOT}/scripts/update.sh"
    if [[ ! -f "${update}" ]]; then
        echo "  scripts/update.sh not found"
        return 1
    fi
    local dir
    for dir in .claude/rules .claude/skills .claude/agents .claude/hooks; do
        if ! grep -q "\"${dir}\"" "${update}"; then
            echo "  ${dir} not found in SAFE_DIRS"
            return 1
        fi
    done
}
check "Template runtime paths in SAFE_DIRS" check_safe_dirs

# --------------------------------------------------------------------------
# 5) .claude/rules/orchestration.md is the complete main-agent contract
# --------------------------------------------------------------------------
check_root_contract() {
    local contract="${ROOT}/.claude/rules/orchestration.md"
    if [[ ! -f "${contract}" || -L "${contract}" ]]; then
        echo "  .claude/rules/orchestration.md not found, or is a symlink instead of a real file"
        return 1
    fi

    local ok=true
    local headings=(
        "## Mission"
        "## Non-Goals"
        "## Agent Topology"
        "## Routing Policy"
        "## Skill Catalog"
        "## Execution Patterns"
        "## Context and Document Ownership"
        "## Quality Gates"
        "## Language Protocol"
        "## Native Runtime Boundary"
    )
    local heading
    for heading in "${headings[@]}"; do
        if [[ "$(grep -Fxc "${heading}" "${contract}" || true)" != "1" ]]; then
            echo "  Contract heading missing or duplicated: ${heading}"
            ok=false
        fi
    done

    local definition
    for definition in "${ROOT}"/.claude/agents/*.md; do
        [[ -e "${definition}" ]] || continue
        local agent_name
        agent_name="$(basename "${definition}" .md)"
        grep -Fq "\`${agent_name}\`" "${contract}" || {
            echo "  Missing agent in orchestration.md catalog: ${agent_name}"
            ok=false
        }
    done
    for definition in "${ROOT}"/.claude/skills/*/SKILL.md; do
        [[ -e "${definition}" ]] || continue
        local skill_name
        skill_name="$(basename "$(dirname "${definition}")")"
        grep -Fq "\`${skill_name}\`" "${contract}" || {
            echo "  Missing skill in orchestration.md catalog: ${skill_name}"
            ok=false
        }
    done

    # The contract the main agent loads must reach the plug-ins, the tiers, the
    # caller-side CLI contract, and the shared state it routes through.
    local reference
    for reference in ".claude/skills/codex-system/SKILL.md" \
        ".claude/skills/antigravity-system/SKILL.md" ".claude/rules/tiers.md" \
        ".claude/rules/cli-contract.md" "executor_contract.md" \
        ".claude/STATE.md" ".claude/docs/DESIGN.md" ".claude/docs/change_main.md"; do
        grep -Fq "${reference}" "${contract}" || {
            echo "  Missing reference in orchestration.md: ${reference}"
            ok=false
        }
    done

    # Detail belongs in the other rules; this cap keeps the always-loaded
    # contract from growing into one.
    if (( $(wc -l < "${contract}") > 180 )); then
        echo "  orchestration.md exceeds 180 lines"
        ok=false
    fi
    grep -Fq "Japanese" "${contract}" || {
        echo "  orchestration.md does not state the user-facing language"
        ok=false
    }
    grep -Fqi "verify" "${contract}" || {
        echo "  orchestration.md does not require verification"
        ok=false
    }
    # The scope line keeps a wrapper-started executor from acting as main.
    grep -Fq "delegated executor" "${contract}" || {
        echo "  orchestration.md does not scope itself away from delegated executors"
        ok=false
    }
    grep -Fq "built-in \`/init\`" "${contract}" || {
        echo "  orchestration.md does not forbid Claude Code's built-in /init"
        ok=false
    }

    local index="${ROOT}/.claude/docs/INDEX.md" row label file
    for row in "Main-agent contract:.claude/rules/orchestration.md" \
        "CLI contract:.claude/rules/cli-contract.md" \
        "Executor contract:.claude/skills/_shared/executor_contract.md"; do
        label="${row%%:*}"
        file="${row#*:}"
        local entry
        entry="$(grep -F "| ${label}" "${index}" 2>/dev/null || true)"
        if [[ "${entry}" != *"normative"* || "${entry}" != *"${file}"* ]]; then
            echo "  ${file} is not registered as normative (${label}) in INDEX.md"
            ok=false
        fi
    done

    ${ok}
}
check "Main-agent orchestration contract" check_root_contract

# --------------------------------------------------------------------------
# 5b) No instruction file shadows AGENTS.md: Claude Code skips AGENTS.md while
#     CLAUDE.md, CLAUDE.local.md, or .claude/CLAUDE.md exists in the project or
#     a parent. A regular root file that only imports "@AGENTS.md" (its one
#     line, blank lines and one-line HTML comments aside) is the manual
#     fallback; imports resolve relative to the importing file, so
#     .claude/CLAUDE.md never is.
# --------------------------------------------------------------------------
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

check_instruction_shadowing() {
    local ok=true name file dir
    local user_memory="${HOME:-/nonexistent}/.claude/CLAUDE.md"
    for name in CLAUDE.md CLAUDE.local.md .claude/CLAUDE.md; do
        file="${ROOT}/${name}"
        if [[ -e "${file}" || -L "${file}" ]] && ! is_agents_shim "${file}" "${name}"; then
            echo "  ${name} makes Claude Code skip AGENTS.md; scripts/update.sh backs it up,"
            echo "  records it for /start-project, and removes it"
            ok=false
        fi
    done
    dir="$(dirname "$(cd "${ROOT}" && pwd -P)")"
    while :; do
        for name in CLAUDE.md CLAUDE.local.md .claude/CLAUDE.md; do
            file="${dir%/}/${name}"
            [[ "${file}" == "${user_memory}" ]] && continue
            if [[ -f "${file}" ]] && ! is_agents_shim "${file}" "${name}"; then
                echo "  WARN: ${file} (a parent directory) makes Claude Code skip AGENTS.md"
            fi
        done
        [[ "${dir}" == "/" ]] && break
        dir="$(dirname "${dir}")"
    done
    ${ok}
}
check "No instruction file shadows AGENTS.md" check_instruction_shadowing

# --------------------------------------------------------------------------
# 6) Root AGENTS.md is the single, thin, project-owned bootstrap, and the
#    template policy it points to exists under .claude/
# --------------------------------------------------------------------------
# Body of a "## " section (up to the next "## " heading).
markdown_section() {
    awk -v h="$2" '{sub(/\r$/, "")} $0 == h {found = 1; next} found && /^## / {exit} found {print}' "$1"
}

check_bootstrap_references() {
    local agents="${ROOT}/AGENTS.md"
    local ok=true

    if [[ ! -f "${agents}" || -L "${agents}" ]]; then
        echo "  Root AGENTS.md not found, or is a symlink instead of a real file"
        return 1
    fi
    local heading formatted=true
    for heading in "## Project" "## Commands" "## Conventions" "## Agent Roles" \
        "## Orchestra References"; do
        if [[ "$(tr -d '\r' < "${agents}" | grep -Fxc "${heading}" || true)" != "1" ]]; then
            echo "  Root AGENTS.md heading missing or duplicated: ${heading}"
            formatted=false
            ok=false
        fi
    done
    if [[ "${formatted}" == false ]]; then
        echo "  AGENTS.md is not in the Orchestra format: run /start-project"
        echo "  (write_agents_md.py --adopt-unrecognized) to back it up and adopt the skeleton"
    fi
    if (( $(wc -l < "${agents}") > 150 )); then
        echo "  Root AGENTS.md exceeds 150 lines"
        ok=false
    fi
    if (( $(wc -c < "${agents}") >= 32768 )); then
        echo "  Root AGENTS.md is 32 KiB or larger"
        ok=false
    fi
    if grep -q '@orchestra:' "${agents}"; then
        echo "  Legacy boundary marker found in root AGENTS.md"
        ok=false
    fi
    # Sections are captured first: piping them into grep -q under pipefail
    # could fail on SIGPIPE when grep stops reading early.
    local roles references marker
    roles="$(markdown_section "${agents}" "## Agent Roles")"
    references="$(markdown_section "${agents}" "## Orchestra References")"
    for marker in "executor_contract.md" "ORCHESTRA_ROLE"; do
        grep -Fq "${marker}" <<< "${roles}" || {
            echo "  Root AGENTS.md Agent Roles does not mention ${marker}"
            ok=false
        }
    done
    for marker in ".claude/rules/orchestration.md" ".claude/rules/cli-contract.md"; do
        grep -Fq "${marker}" <<< "${references}" || {
            echo "  Root AGENTS.md Orchestra References does not mention ${marker}"
            ok=false
        }
    done

    # Template repository only (the manifest is never installed downstream):
    # the shipped skeleton must be a blob the updater recognizes, or the next
    # update would keep it as project content, and the copy /start-project
    # adopts from must be the same file.
    local manifest="${ROOT}/scripts/bootstrap-template-blobs.txt"
    if [[ -f "${manifest}" ]]; then
        local blob
        blob="$(git hash-object --no-filters -- "${agents}")"
        grep -Fxq "AGENTS.md"$'\t'"${blob}" "${manifest}" || {
            echo "  AGENTS.md blob ${blob} is not listed in scripts/bootstrap-template-blobs.txt"
            ok=false
        }
        cmp -s "${agents}" "${ROOT}/.claude/skills/start-project/references/agents-skeleton.md" || {
            echo "  start-project/references/agents-skeleton.md differs from AGENTS.md"
            ok=false
        }
    fi

    local section
    for section in "## Cross-CLI Subagent Invocation" \
        "## Guardrails (Completion Verification)"; do
        grep -Fxq "${section}" "${ROOT}/.claude/rules/cli-contract.md" 2>/dev/null || {
            echo "  .claude/rules/cli-contract.md is missing: ${section}"
            ok=false
        }
    done
    for section in "## Role" "## Required Response Structure" "## Handoff Rules"; do
        grep -Fxq "${section}" "${ROOT}/.claude/skills/_shared/executor_contract.md" 2>/dev/null || {
            echo "  executor_contract.md is missing: ${section}"
            ok=false
        }
    done

    ${ok}
}
check "Bootstrap references" check_bootstrap_references

# --------------------------------------------------------------------------
# 6c) Both consult wrappers inject the executor contract
# --------------------------------------------------------------------------
check_executor_contract_wiring() {
    local ok=true wrapper
    local shared="${ROOT}/.claude/skills/_shared"
    for wrapper in cli_consult.py codex_consult.py; do
        if ! grep -Fq "executor_contract.prepare_prompt" "${shared}/${wrapper}" 2>/dev/null ||
            ! grep -Fq "executor_contract.executor_env" "${shared}/${wrapper}" 2>/dev/null; then
            echo "  ${wrapper} does not inject the executor contract"
            ok=false
        fi
    done
    grep -Fq 'ROLE_ENV_VAR = "ORCHESTRA_ROLE"' "${shared}/executor_contract.py" 2>/dev/null || {
        echo "  executor_contract.py does not define ORCHESTRA_ROLE"
        ok=false
    }
    ${ok}
}
check "Executor contract wiring" check_executor_contract_wiring

# --------------------------------------------------------------------------
# 7) Runtime layout: .claude/ is the physical source. Native CLI directories
#    (.agents/, .codex/, .gemini/) are project-owned and are not policed here:
#    this script ships downstream, and the template-only "ships none" invariant
#    lives in the template's own tests.
# --------------------------------------------------------------------------
check_native_boundaries() {
    local ok=true
    local canonical_dir
    for canonical_dir in rules skills agents hooks docs logs checkpoints; do
        local canonical="${ROOT}/.claude/${canonical_dir}"
        if [[ ! -d "${canonical}" || -L "${canonical}" ]]; then
            echo "  Canonical runtime directory is missing or a symlink: .claude/${canonical_dir}"
            ok=false
        fi
    done

    # The layout is symlink-free: every contract file is a real file so the
    # checkout survives filesystems and CI runners that do not honour symlinks.
    local real_file
    for real_file in AGENTS.md \
        .claude/STATE.md .claude/rules/tiers.md .claude/rules/orchestration.md \
        .claude/rules/cli-contract.md .claude/skills/_shared/executor_contract.md \
        .claude/docs/INDEX.md .claude/docs/change_main.md; do
        if [[ ! -f "${ROOT}/${real_file}" || -L "${ROOT}/${real_file}" ]]; then
            echo "  Must be a real file, not a symlink or missing: ${real_file}"
            ok=false
        fi
    done

    local native_entry
    while IFS= read -r native_entry; do
        case "${native_entry}" in
            settings.json|settings.local.json|settings.orchestra.json|orchestra-version) ;;
            agents|skills|rules|hooks|docs|logs|checkpoints|STATE.md) ;;
            *) echo "  Unexpected .claude entry: ${native_entry}"; ok=false ;;
        esac
    done < <(find "${ROOT}/.claude" -mindepth 1 -maxdepth 1 -printf '%f\n' | sort)

    if [[ ! -f "${ROOT}/.claude/settings.json" ]] ||
        ! grep -Fq '.claude/hooks/' "${ROOT}/.claude/settings.json" ||
        grep -Fq '.agents/hooks/' "${ROOT}/.claude/settings.json"; then
        echo "  Claude settings must reference .claude/hooks directly"
        ok=false
    fi

    ${ok}
}
check "Native runtime boundaries" check_native_boundaries

# --------------------------------------------------------------------------
# 8) Bundled skill scripts and the docs that invoke them stay in sync:
#    every script path named in shared markdown exists, and every bundled
#    script is reachable from at least one document.
# --------------------------------------------------------------------------
check_skill_scripts() {
    local ok=true
    # Generated content is not documentation: run logs, checkpoints, project
    # research, and review notes can quote any path and must not drive this
    # check. Review notes in particular record audit findings and proposals, so
    # they name scripts that do not exist yet by design.
    local -a doc_scope=(
        --include='*.md'
        --exclude-dir=logs
        --exclude-dir=checkpoints
        --exclude-dir=research
        --exclude-dir=reviews
    )

    # 8a) Every .claude/skills/**.py|.sh path mentioned in shared markdown resolves.
    local referenced
    referenced=$(grep -rhoE "${doc_scope[@]}" '\.claude/skills/[A-Za-z0-9_/-]+\.(py|sh)' \
        "${ROOT}/.claude" 2>/dev/null | sort -u || true)
    referenced+=$'\n'
    referenced+=$(grep -rhoE '\.claude/skills/[A-Za-z0-9_/-]+\.(py|sh)' \
        "${ROOT}/AGENTS.md" "${ROOT}/README.md" 2>/dev/null | sort -u || true)
    local ref
    while IFS= read -r ref; do
        [[ -z "${ref}" ]] && continue
        if [[ ! -f "${ROOT}/${ref}" ]]; then
            echo "  Documented script does not exist: ${ref}"
            ok=false
        fi
    done <<< "$(echo "${referenced}" | sort -u)"

    # 8b) Every bundled script is documented somewhere, so orphans surface.
    #     Matching on the bare filename is enough: a script's own directory
    #     README refers to it by name, while callers use the full path.
    local script
    while IFS= read -r script; do
        [[ -z "${script}" ]] && continue
        local rel="${script#"${ROOT}/"}"
        if ! grep -rqF "${doc_scope[@]}" "$(basename "${rel}")" \
            "${ROOT}/.claude" "${ROOT}/README.md" 2>/dev/null; then
            echo "  Bundled script is not documented in any markdown: ${rel}"
            ok=false
        fi
    done < <(find "${ROOT}/.claude/skills" -type f \( -name '*.py' -o -name '*.sh' \) | sort)

    ${ok}
}
check "Skill scripts and docs in sync" check_skill_scripts

# --------------------------------------------------------------------------
# 9) Peer-CLI routing: where the Antigravity plug-in is installed, it is a
#    formally routed, read-only Tier 1 subagent, not just a wrapper target.
# --------------------------------------------------------------------------
check_peer_cli_routing() {
    if [[ ! -f "${ROOT}/.claude/skills/antigravity-system/cli.json" ]]; then
        echo "  Antigravity plug-in not installed"
        return 0
    fi
    local ok=true
    local agent="${ROOT}/.claude/agents/antigravity-delegate.md"
    if [[ ! -f "${agent}" ]]; then
        echo "  Missing agent definition: .claude/agents/antigravity-delegate.md"
        return 1
    fi
    grep -Fxq 'model: sonnet' "${agent}" || {
        echo "  antigravity-delegate.md must declare 'model: sonnet'"
        ok=false
    }
    # The flag must sit in the command itself; prose such as "never omit
    # `--read-only`" must not be able to satisfy the check on its own.
    grep -Fq -- 'cli_consult.py --cli antigravity --read-only' "${agent}" || {
        echo "  antigravity-delegate.md must call 'cli_consult.py --cli antigravity --read-only'"
        ok=false
    }
    local rule
    for rule in delegation.md tiers.md; do
        grep -Fq 'antigravity-delegate' "${ROOT}/.claude/rules/${rule}" 2>/dev/null || {
            echo "  .claude/rules/${rule} does not route to antigravity-delegate"
            ok=false
        }
    done
    ${ok}
}
check "Peer CLI routing" check_peer_cli_routing

# --------------------------------------------------------------------------
# 10) Every skill's SKILL.md stays under 16384 bytes. A SKILL.md is loaded
#     whole when its skill runs; detail read on one branch belongs in that
#     skill's references/. This covers a project's own skills as well.
# --------------------------------------------------------------------------
SKILL_MD_MAX_BYTES=16384

check_skill_md_size() {
    local ok=true
    local skill_md size
    while IFS= read -r skill_md; do
        [[ -z "${skill_md}" ]] && continue
        size=$(wc -c < "${skill_md}")
        size=$((size + 0))
        if (( size >= SKILL_MD_MAX_BYTES )); then
            echo "  ${skill_md#"${ROOT}/"} is ${size} bytes (must be under ${SKILL_MD_MAX_BYTES}); move branch-specific detail into its references/"
            ok=false
        fi
    done < <(find "${ROOT}/.claude/skills" -mindepth 2 -maxdepth 2 -name SKILL.md 2>/dev/null | sort)
    ${ok}
}
check "SKILL.md size limit" check_skill_md_size

# --------------------------------------------------------------------------
# 11. Frontmatter plain scalars
# --------------------------------------------------------------------------
# An unquoted `name:` or `description:` value that contains ": " or " #", or
# ends with ":", is not the string it looks like: YAML reads a nested mapping
# (a parse error) or a comment (a silently truncated description). A runtime
# that cannot parse the frontmatter loads the skill or agent without it.
check_frontmatter_scalars() {
    local ok=true
    local doc hits
    while IFS= read -r doc; do
        [[ -z "${doc}" ]] && continue
        hits=$(awk '
            NR == 1 { if ($0 != "---") exit; next }
            $0 == "---" { exit }
            /^(name|description):[ \t]/ {
                value = $0
                sub(/^[a-z]+:[ \t]+/, "", value)
                if (value ~ /^["\047>|]/) next
                if (value ~ /: / || value ~ /:$/ || value ~ / #/) print "line " NR
            }
        ' "${doc}")
        if [[ -n "${hits}" ]]; then
            echo "  ${doc#"${ROOT}/"} ${hits//$'\n'/, }: unquoted frontmatter value contains ': ' or ' #'; reword or quote it"
            ok=false
        fi
    done < <(
        find "${ROOT}/.claude/skills" -mindepth 2 -maxdepth 2 -name SKILL.md 2>/dev/null | sort
        find "${ROOT}/.claude/agents" -maxdepth 1 -name '*.md' 2>/dev/null | sort
    )
    ${ok}
}
check "Frontmatter plain scalars" check_frontmatter_scalars

# --------------------------------------------------------------------------
# Summary
# --------------------------------------------------------------------------
echo ""
echo "Results: ${PASS} passed, ${FAIL} failed"

if [[ ${FAIL} -gt 0 ]]; then
    exit 1
fi
exit 0
