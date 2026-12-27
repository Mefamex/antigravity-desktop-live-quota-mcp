#!/usr/bin/env bash
# ============================================================================
# antigravity-desktop-live-quota-mcp — One-Command Auto-Installer (install.sh)
#
# Usage:
#   ./install.sh                    # MCP registration + interactive [Y/n] prompt for CDP launcher
#   ./install.sh --with-cdp         # MCP registration + 2.33+ persistent CDP launcher (non-interactive)
#   ./install.sh --no-cdp           # MCP registration only (skip CDP launcher; alias: --no-cdp-launcher)
#   ./install.sh --cdp-only         # User-level CDP launcher setup only
#   ./install.sh --disable-cdp      # Remove managed CDP launcher overrides (keep MCP registered)
# ============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONFIG_DIR="${HOME}/.gemini/config"
MCP_CONFIG="${CONFIG_DIR}/mcp_config.json"
TARGET_MAIN="${SCRIPT_DIR}/main.py"
SERVER_KEY="antigravity-desktop-live-quota-mcp"
MARKER="managed-by: antigravity-desktop-live-quota-mcp"
DESKTOP_NAMES=("antigravity.desktop" "antigravity-app.desktop")
# Overridable so that tests can point the installer at a fake system directory
SYSTEM_APP_DIR="${AGY_SYSTEM_APP_DIR:-/usr/share/applications}"
LOCAL_APP_DIR="${AGY_LOCAL_APP_DIR:-/usr/local/share/applications}"

CDP_ONLY=0
DISABLE_CDP=0
CDP_MODE="prompt" # prompt | with | without
for arg in "$@"; do
    case "${arg}" in
        --cdp-only)
            CDP_ONLY=1
            ;;
        --disable-cdp)
            DISABLE_CDP=1
            ;;
        --with-cdp)
            if [[ "${CDP_MODE}" == "without" ]]; then
                echo "[ERROR] Cannot combine --with-cdp and --no-cdp/--no-cdp-launcher." >&2
                exit 2
            fi
            CDP_MODE="with"
            ;;
        --no-cdp|--no-cdp-launcher)
            if [[ "${CDP_MODE}" == "with" ]]; then
                echo "[ERROR] Cannot combine --with-cdp and --no-cdp/--no-cdp-launcher." >&2
                exit 2
            fi
            CDP_MODE="without"
            ;;
        -h|--help)
            sed -n '2,12p' "$0"
            exit 0
            ;;
        *)
            echo "[ERROR] Unknown argument: ${arg}" >&2
            exit 2
            ;;
    esac
done

if [[ "${CDP_ONLY}" -eq 1 && "${DISABLE_CDP}" -eq 1 ]]; then
    echo "[ERROR] Cannot combine --cdp-only and --disable-cdp." >&2
    exit 2
fi

resolve_system_antigravity_bin() {
    local user_bin_dir="${1:-${HOME}/.local/bin}"
    user_bin_dir="${user_bin_dir%/}"
    local user_bin="${user_bin_dir}/antigravity"
    local user_bin_dir_canon user_bin_canon
    user_bin_dir_canon="$(readlink -m "${user_bin_dir}" 2>/dev/null || readlink -f "${user_bin_dir}" 2>/dev/null || printf '%s' "${user_bin_dir}")"
    user_bin_canon="$(readlink -m "${user_bin}" 2>/dev/null || readlink -f "${user_bin}" 2>/dev/null || printf '%s' "${user_bin}")"

    local -a candidates=()
    local -a path_dirs=()
    local dir dir_canon cand cand_canon header

    IFS=':' read -ra path_dirs <<< "${PATH:-}"
    if [[ ${#path_dirs[@]} -gt 0 ]]; then
        for dir in "${path_dirs[@]}"; do
            [[ -n "${dir}" ]] || continue
            dir="${dir%/}"
            [[ -n "${dir}" ]] || dir="/"
            if [[ "${dir}" == "${user_bin_dir}" ]]; then
                continue
            fi
            dir_canon="$(readlink -m "${dir}" 2>/dev/null || readlink -f "${dir}" 2>/dev/null || printf '%s' "${dir}")"
            if [[ "${dir_canon}" == "${user_bin_dir_canon}" ]]; then
                continue
            fi
            candidates+=("${dir%/}/antigravity" "${dir%/}/antigravity-app")
        done
    fi

    candidates+=(
        "/usr/bin/antigravity"
        "/usr/local/bin/antigravity"
        "/opt/Antigravity/antigravity"
        "/opt/Antigravity/antigravity-app"
    )

    for cand in "${candidates[@]}"; do
        [[ -f "${cand}" && -x "${cand}" ]] || continue
        if [[ "${cand}" == "${user_bin}" ]]; then
            continue
        fi
        cand_canon="$(readlink -m "${cand}" 2>/dev/null || readlink -f "${cand}" 2>/dev/null || printf '%s' "${cand}")"
        if [[ "${cand_canon}" == "${user_bin_canon}" ]]; then
            continue
        fi
        header="$({ head -c 1024 "${cand}" | tr -d '\0'; } 2>/dev/null || true)"
        if [[ "${header}" == *"${MARKER}"* ]]; then
            continue
        fi
        printf '%s\n' "${cand}"
        return 0
    done

    return 1
}

setup_cdp_launcher() {
    echo "--------------------------------------------------------------------"
    echo "🔧 Configuring persistent CDP launcher for Antigravity Desktop (>= 2.33.0) (no sudo required)..."

    local user_app_dir="${HOME}/.local/share/applications"
    local desktop_name sys_desktop user_desktop
    local found_desktop=0
    local user_bin_dir="${HOME}/.local/bin"
    local user_bin="${user_bin_dir}/antigravity"
    local real_bin=""
    if ! real_bin="$(resolve_system_antigravity_bin "${user_bin_dir}")"; then
        real_bin=""
    fi

    # 1. XDG Desktop Entry override: it only works under the same file name as the system
    #    entry, and packages since 2.42.0 ship antigravity-app.desktop.
    #    A manual (tarball) install has its entry under /usr/local, or only in the user's own
    #    directory, which is then edited in place (the original is kept as .bak).
    local source_dir="" dir
    for dir in "${SYSTEM_APP_DIR}" "${LOCAL_APP_DIR}" "${user_app_dir}"; do
        for desktop_name in "${DESKTOP_NAMES[@]}"; do
            [[ -f "${dir}/${desktop_name}" ]] || continue
            # In the user's directory, our own override without a .bak is a leftover, not an install
            if [[ "${dir}" == "${user_app_dir}" && ! -f "${dir}/${desktop_name}.bak" ]] \
                && grep -qF "${MARKER}" "${dir}/${desktop_name}"; then
                continue
            fi
            source_dir="${dir}"
        done
        [[ -z "${source_dir}" ]] || break
    done

    for desktop_name in "${DESKTOP_NAMES[@]}"; do
        sys_desktop="${source_dir}/${desktop_name}"
        user_desktop="${user_app_dir}/${desktop_name}"
        [[ -n "${source_dir}" && -f "${sys_desktop}" ]] || continue
        found_desktop=1
        mkdir -p "${user_app_dir}"
        python3 -B - "${sys_desktop}" "${user_desktop}" "${MARKER}" <<'PYEOF'
import os
import re
import shutil
import sys

src_path, dst_path, marker = sys.argv[1:4]
marker_line = f"# {marker}"

# Read first: the source can be the destination itself
with open(src_path, "r", encoding="utf-8") as f:
    lines = f.read().splitlines()

if os.path.exists(dst_path):
    with open(dst_path, "r", encoding="utf-8", errors="ignore") as f:
        existing = f.read()
    if os.path.islink(dst_path):
        # Never write through a link: keep the link itself as the backup
        if marker in existing:
            os.remove(dst_path)
        else:
            os.replace(dst_path, dst_path + ".bak")
    elif marker not in existing:
        shutil.copyfile(dst_path, dst_path + ".bak")

out_lines = [marker_line]
for line in lines:
    if line == marker_line:
        continue
    if line.startswith("Exec=") and "--remote-debugging-port" not in line:
        # Append --remote-debugging-port=0 after quoted or unquoted command token
        line = re.sub(
            r'^Exec=\s*("[^"]+"|\S+)',
            r"Exec=\1 --remote-debugging-port=0",
            line,
            count=1,
        )
    out_lines.append(line)

with open(dst_path, "w", encoding="utf-8") as f:
    f.write("\n".join(out_lines) + "\n")
print(f"[SUCCESS] Desktop launcher updated -> {dst_path}")
PYEOF

        if command -v desktop-file-validate >/dev/null 2>&1; then
            if desktop-file-validate "${user_desktop}"; then
                echo "[SUCCESS] desktop-file-validate passed."
            else
                echo "[WARN] desktop-file-validate returned a warning: ${user_desktop}" >&2
            fi
        fi
    done

    # A managed override whose system entry is gone (package renamed it, or was downgraded) would
    # show up as a second menu entry. Rewrite it as a hidden copy of the current one: a pinned
    # taskbar icon keeps working, even if the old entry pointed at a binary that no longer exists.
    local current=""
    for desktop_name in "${DESKTOP_NAMES[@]}"; do
        [[ -n "${source_dir}" && -f "${source_dir}/${desktop_name}" ]] && current="${user_app_dir}/${desktop_name}"
    done
    if [[ -n "${current}" ]]; then
        for desktop_name in "${DESKTOP_NAMES[@]}"; do
            user_desktop="${user_app_dir}/${desktop_name}"
            [[ ! -f "${source_dir}/${desktop_name}" && -f "${user_desktop}" ]] || continue
            grep -qF "${MARKER}" "${user_desktop}" || continue
            sed '/^NoDisplay=/d; s/^\[Desktop Entry\]$/&\nNoDisplay=true/' "${current}" > "${user_desktop}"
            echo "[INFO] Hid the outdated desktop launcher from the menu -> ${user_desktop}"
        done
    fi

    if [[ "${found_desktop}" -eq 1 ]]; then
        if command -v update-desktop-database >/dev/null 2>&1; then
            update-desktop-database "${user_app_dir}" >/dev/null 2>&1 || true
        fi
        if command -v kbuildsycoca6 >/dev/null 2>&1; then
            kbuildsycoca6 --noincremental >/dev/null 2>&1 || kbuildsycoca6 >/dev/null 2>&1 || true
        fi
    else
        echo "[INFO] No Antigravity desktop file found (${SYSTEM_APP_DIR}, ${LOCAL_APP_DIR}, ${user_app_dir}: ${DESKTOP_NAMES[*]}); skipping .desktop override."
    fi

    # 2. Terminal CLI wrapper (~/.local/bin/antigravity)
    local user_bin_header=""
    local user_bin_managed=0
    if [[ -e "${user_bin}" || -L "${user_bin}" ]]; then
        user_bin_header="$({ head -c 1024 "${user_bin}" | tr -d '\0'; } 2>/dev/null || true)"
        if [[ "${user_bin_header}" == *"${MARKER}"* ]]; then
            user_bin_managed=1
        fi
    fi

    if [[ ( -e "${user_bin}" || -L "${user_bin}" ) && "${user_bin_managed}" -eq 0 ]]; then
        echo "[WARN] Existing ${user_bin} does not carry our marker; leaving untouched." >&2
    elif [[ -z "${real_bin}" ]]; then
        echo "[WARN] No system-wide executable Antigravity binary found; ${user_bin} wrapper not created." >&2
    else
        mkdir -p "${user_bin_dir}"
        local quoted_real_bin
        quoted_real_bin="$(printf '%q' "${real_bin}")"
        cat > "${user_bin}" <<EOF
#!/usr/bin/env bash
# ${MARKER}
for arg in "\$@"; do
    case "\$arg" in
        --remote-debugging-port|--remote-debugging-port=*)
            exec ${quoted_real_bin} "\$@"
            ;;
    esac
done
exec ${quoted_real_bin} --remote-debugging-port=0 "\$@"
EOF
        chmod +x "${user_bin}"
        echo "[SUCCESS] Terminal wrapper ready -> ${user_bin} (target: ${real_bin})"
    fi
}

print_cdp_security_notice() {
    echo "--------------------------------------------------------------------"
    echo "ℹ️  Live Title-Bar Badge (Local CDP) Notice:"
    echo "   Showing the live quota badge inside Antigravity Desktop >= 2.33.0"
    echo "   requires launching it with --remote-debugging-port=0 on 127.0.0.1"
    echo "   (no --remote-allow-origins; inaccessible from the network/web)."
    echo "   Other local processes under your OS user could attach via CDP,"
    echo "   though a malicious local process running as your user already has"
    echo "   broad local access without Antigravity; on a personal dev machine"
    echo "   this trade-off is generally acceptable. Undo anytime: make disable-cdp"
}

sync_mcp_ui_injection() {
    local enabled="${1:-1}"
    [[ -f "${MCP_CONFIG}" ]] || return 0
    python3 -B - "${MCP_CONFIG}" "${SERVER_KEY}" "${enabled}" <<'PYEOF'
import json
import sys

config_file, server_key, enabled_flag = sys.argv[1:4]
enabled = enabled_flag == "1"
try:
    with open(config_file, "r", encoding="utf-8-sig") as f:
        data = json.load(f)
except Exception:
    sys.exit(0)

if not isinstance(data, dict):
    sys.exit(0)

servers = data.get("mcpServers")
if not isinstance(servers, dict) or server_key not in servers or not isinstance(servers[server_key], dict):
    sys.exit(0)

entry = servers[server_key]
env = entry.get("env")
if not isinstance(env, dict):
    env = {}

if enabled:
    if str(env.get("AGY_UI_INJECTION_ENABLED", "")).lower() in ("false", "0", "no"):
        env.pop("AGY_UI_INJECTION_ENABLED", None)
    if env:
        entry["env"] = env
    else:
        entry.pop("env", None)
else:
    env["AGY_UI_INJECTION_ENABLED"] = "false"
    entry["env"] = env

with open(config_file, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
    f.write("\n")
PYEOF
}

remove_cdp_launcher() {
    echo "--------------------------------------------------------------------"
    echo "🧹 Removing managed CDP launcher overrides (keeping MCP registration)..."

    local user_app_dir="${HOME}/.local/share/applications"
    local desktop_name user_desktop
    local user_bin="${HOME}/.local/bin/antigravity"
    local removed_any=0

    for desktop_name in "${DESKTOP_NAMES[@]}"; do
        user_desktop="${user_app_dir}/${desktop_name}"
        if [[ -f "${user_desktop}" ]] && head -c 1024 "${user_desktop}" 2>/dev/null | tr -d '\0' | grep -qF "${MARKER}"; then
            rm -f "${user_desktop}"
            removed_any=1
            if [[ -f "${user_desktop}.bak" ]]; then
                mv "${user_desktop}.bak" "${user_desktop}"
                echo "[INFO] Restored previous desktop launcher from backup -> ${user_desktop}"
            else
                echo "[INFO] Removed managed desktop launcher -> ${user_desktop}"
            fi
        fi
    done

    if [[ -f "${user_bin}" ]] && head -c 1024 "${user_bin}" 2>/dev/null | tr -d '\0' | grep -qF "${MARKER}"; then
        rm -f "${user_bin}"
        removed_any=1
        echo "[INFO] Removed managed CLI wrapper -> ${user_bin}"
    fi

    if [[ "${removed_any}" -eq 1 ]]; then
        if command -v update-desktop-database >/dev/null 2>&1; then
            update-desktop-database "${user_app_dir}" >/dev/null 2>&1 || true
        fi
        if command -v kbuildsycoca6 >/dev/null 2>&1; then
            kbuildsycoca6 --noincremental >/dev/null 2>&1 || kbuildsycoca6 >/dev/null 2>&1 || true
        fi
    else
        echo "[INFO] No managed CDP launcher overrides were found."
    fi
}

echo "===================================================================="
echo "⚡ Starting ${SERVER_KEY} Installation..."
echo "===================================================================="

if [[ "${DISABLE_CDP}" -eq 1 ]]; then
    remove_cdp_launcher
    sync_mcp_ui_injection 0
    echo "===================================================================="
    echo "✨ Managed CDP launcher overrides removed!"
    echo "MCP quota tools and desktop notifications remain active (AGY_UI_INJECTION_ENABLED=false)."
    echo "Fully quit and reopen Antigravity Desktop to close any active CDP port."
    echo "===================================================================="
    exit 0
fi

if [[ "${CDP_ONLY}" -eq 1 ]]; then
    print_cdp_security_notice
    setup_cdp_launcher
    sync_mcp_ui_injection 1
    echo "===================================================================="
    echo "✨ CDP launcher configuration complete!"
    echo "Note: If Antigravity Desktop is already running, fully quit and reopen"
    echo "the application once for changes to take effect."
    echo "===================================================================="
    exit 0
fi

# 1. Project file check
if [[ ! -f "${TARGET_MAIN}" ]]; then
    echo "[ERROR] main.py not found: ${TARGET_MAIN}" >&2
    exit 1
fi
chmod +x "${TARGET_MAIN}"

# 2. Configuration directory check
mkdir -p "${CONFIG_DIR}"

# 3. Automatic registration in mcp_config.json (preserving any existing user env vars)
python3 -B - "${MCP_CONFIG}" "${TARGET_MAIN}" "${SERVER_KEY}" <<'PYEOF'
import sys, json, os, shutil

config_file = sys.argv[1]
main_script = sys.argv[2]
server_key = sys.argv[3]

data = {"mcpServers": {}}
if os.path.exists(config_file):
    try:
        with open(config_file, "r", encoding="utf-8-sig") as f:
            raw = f.read()
        data = json.loads(raw) if raw.strip() else {}
    except (OSError, ValueError) as e:
        sys.exit(f"[ERROR] Refusing to overwrite unreadable {config_file}: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        sys.exit(f"[ERROR] Refusing to overwrite {config_file}: 'mcpServers' must be a JSON object.")
    shutil.copyfile(config_file, config_file + ".bak")

servers = data.setdefault("mcpServers", {})
# Remove legacy short name if present
servers.pop("antigravity-quota", None)

existing_entry = servers.get(server_key)
existing_env = existing_entry.get("env") if isinstance(existing_entry, dict) else None

entry = {
    "command": "python3",
    "args": ["-B", main_script],
    "disabled": False,
}
if isinstance(existing_env, dict) and existing_env:
    entry["env"] = existing_env

servers[server_key] = entry

with open(config_file, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
    f.write("\n")

print(f"[SUCCESS] Registered '{server_key}' MCP server in {config_file}.")
PYEOF

# 4. Persistent CDP launcher setup for Antigravity >= 2.33.0
CDP_ENABLED_THIS_RUN=0
if [[ "${CDP_MODE}" == "with" ]]; then
    print_cdp_security_notice
    setup_cdp_launcher
    CDP_ENABLED_THIS_RUN=1
elif [[ "${CDP_MODE}" == "without" ]]; then
    echo "--------------------------------------------------------------------"
    echo "ℹ️  Skipping CDP launcher setup (--no-cdp). MCP registration still works;"
    echo "   quota data on Antigravity 2.34+ needs CDP. Enable it anytime with: make enable-cdp"
else
    print_cdp_security_notice
    if [[ -t 0 ]]; then
        read -r -p "Enable persistent CDP launcher for the live title-bar badge? [Y/n]: " cdp_reply || cdp_reply=""
        case "${cdp_reply}" in
            ""|[Yy]|[Yy][Ee][Ss])
                setup_cdp_launcher
                CDP_ENABLED_THIS_RUN=1
                ;;
            *)
                echo "[INFO] Skipped CDP launcher setup. You can enable it later with: make enable-cdp"
                ;;
        esac
    else
        echo "[INFO] Non-interactive shell detected; skipping CDP launcher override by default."
        echo "       Run './install.sh --with-cdp' or 'make enable-cdp' to enable the live badge."
    fi
fi

sync_mcp_ui_injection "${CDP_ENABLED_THIS_RUN}"

# 5. Test live window injection if CDP launcher was enabled (or CDP is already active)
if [[ "${CDP_ENABLED_THIS_RUN}" -eq 1 ]]; then
    echo "--------------------------------------------------------------------"
    echo "🔍 Attempting badge injection into active Antigravity Desktop window..."
    python3 -B "${TARGET_MAIN}" --inject || true

    PYTHONPATH="${SCRIPT_DIR}" python3 -B - <<'PYEOF'
from src.discovery import diagnose_cdp_status

diag = diagnose_cdp_status()
if not diag.get("cdp_available") and diag.get("reason") == "cdp_disabled_in_antigravity_2_33":
    print("")
    print("⚠️  IMPORTANT WARNING (Antigravity >= 2.33.0):")
    print("    The running Antigravity Desktop window was launched without")
    print("    --remote-debugging-port=0, so the live badge could not be injected now.")
    print("    The persistent launcher has been configured; please fully quit and")
    print("    reopen Antigravity Desktop once for the badge to appear.")
PYEOF
fi

echo "--------------------------------------------------------------------"
echo "✨ Installation complete!"
if [[ "${CDP_ENABLED_THIS_RUN}" -eq 1 ]]; then
    echo "Whenever Antigravity Desktop or agy CLI starts, this MCP server will"
    echo "launch automatically and attach the live quota badge to the title bar."
else
    echo "MCP server is registered (without CDP overrides; quota data on Antigravity 2.34+ needs CDP)."
    echo "To enable the live title-bar badge later, run: make enable-cdp"
fi
echo "===================================================================="
