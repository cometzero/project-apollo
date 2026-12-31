#!/usr/bin/env bash
#
# Run the Apollo FVP full-system QBox target in a tmux session.
#
# The runner pane keeps the QBox wrapper output visible. Each known subsystem
# UART log is tailed in its own tmux pane so the same run is useful for a
# user-facing demo and for file-backed analysis.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
SCRIPT_PATH="${SCRIPT_DIR}/$(basename "${BASH_SOURCE[0]}")"
CURRENT_UID="$(id -u)"

PYTHON_BIN="${PYTHON:-python3}"
TMUX_BIN="${TMUX_BIN:-tmux}"
RUN_STAMP="${RUN_STAMP:-$(date +%Y%m%d-%H%M%S)}"
TMUX_SESSION="${TMUX_SESSION:-apollo-qbox-full-${RUN_STAMP}}"
OUT_DIR="${OUT_DIR:-${ROOT_DIR}/build/qbox-apollo-fvp/full-tmux-${RUN_STAMP}}"
ARTIFACT_ROOT="${ARTIFACT_ROOT:-${ROOT_DIR}/build}"
QBOX_CORE_DIR="${QBOX_CORE_DIR:-${ROOT_DIR}/hsoc-stack/tools/qbox}"
QBOX_BUILD_DIR="${QBOX_BUILD_DIR:-}"
QBOX_PLATFORM_BUILD_DIR="${QBOX_PLATFORM_BUILD_DIR:-}"
QBOX_PLATFORM_DIR="${QBOX_PLATFORM_DIR:-${ROOT_DIR}/hsoc-stack/tools/qbox-platform}"
QBOX_CONF="${QBOX_CONF:-${QBOX_PLATFORM_DIR}/platforms/apollo/apollo-qvp-saturn-v.lua}"
TIMEOUT="${TIMEOUT:-0}"
JOBS="${JOBS:-$(( ($(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2) + 1) / 2 ))}"
ROOTFS_BOOTARGS_PROFILE="${ROOTFS_BOOTARGS_PROFILE:-none}"
PRIMARY_LOGIN_PROMPT="${PRIMARY_LOGIN_PROMPT:-apollo-fvp login:}"
PRIMARY_SHELL_MARKER="${PRIMARY_SHELL_MARKER:-~ #}"
PRIMARY_SHELL_PROMPT_RE="${PRIMARY_SHELL_PROMPT_RE:-(?:root@apollo-fvp[^\\n]*[#>]|\\S+ #)\\s*$}"
QBOX_PERFORMANCE_PRESET="${QBOX_PERFORMANCE_PRESET:-1}"
LEGACY_FILE_BACKED_SRAM="${LEGACY_FILE_BACKED_SRAM:-0}"
RANGE_LIMITED_FLASH_DMI="${RANGE_LIMITED_FLASH_DMI:-1}"
CC3XX_STATS="${CC3XX_STATS:-0}"
CC3XX_STATS_INTERVAL="${CC3XX_STATS_INTERVAL:-1024}"
CC3XX_STATUS_READ_FASTPATH="${CC3XX_STATUS_READ_FASTPATH:-0}"
CC3XX_QEMU_NATIVE_BACKEND="${CC3XX_QEMU_NATIVE_BACKEND:-0}"
CC3XX_LOCAL_MMIO_FASTPATH="${CC3XX_LOCAL_MMIO_FASTPATH:-0}"
NETDEV="${NETDEV:-${QBOX_APOLLO_NETDEV:-}}"
SKIP_BUILD="${SKIP_BUILD:-1}"
KEEP_RUNNING_AFTER_PASS="${KEEP_RUNNING_AFTER_PASS:-1}"
MONITOR="${MONITOR:-0}"
STATS_INTERVAL="${STATS_INTERVAL:-}"
MONITOR_PORT="${MONITOR_PORT:-18080}"
TMUX_LAYOUT="${TMUX_LAYOUT:-tiled}"
TMUX_UART_INPUT_FIFOS="${TMUX_UART_INPUT_FIFOS:-1}"
MULTI_SESSION="${MULTI_SESSION:-0}"
DEBUG_TARGET="${DEBUG_TARGET:-}"
DEBUG_COMPONENT="${DEBUG_COMPONENT:-}"
DEBUG_ENDPOINT="${DEBUG_ENDPOINT:-}"
DEBUG_MANIFEST="${DEBUG_MANIFEST:-}"
DEBUG_WAIT_LOG="${DEBUG_WAIT_LOG:-}"
DEBUG_WAIT_MARKER="${DEBUG_WAIT_MARKER:-}"
TC397_QEMU="${TC397_QEMU:-}"
TC397_FIRMWARE="${TC397_FIRMWARE:-}"
SIL_KIT="${SIL_KIT:-0}"
VMCU_LINK="${VMCU_LINK:-uart}"
SIL_KIT_REGISTRY="${SIL_KIT_REGISTRY:-}"
SIL_KIT_ALLOW_ACTUATION="${SIL_KIT_ALLOW_ACTUATION:-0}"
SIL_KIT_ECHO_FIXTURE="${SIL_KIT_ECHO_FIXTURE:-0}"
NO_ATTACH=0
DRY_RUN=0
START_INTERACTIVE_PANE_ID=""
PRIMARY_CONSOLE_PANE_ID=""

RUNNER_ARGS_FILE="${RUNNER_ARGS_FILE:-}"
REMOVED_ENV_OVERRIDES=()
REMOVED_ENV_NAMES=(
    "RSE_CPU_MODE"
    "REMOTEPASS_DMI_CACHE"
)

for name in "${REMOVED_ENV_NAMES[@]}"; do
    [[ -v ${name} ]] && REMOVED_ENV_OVERRIDES+=("${name}")
done

usage()
{
    cat <<EOF
Usage: scripts/run/run_qbox_apollo_fvp_full_tmux.sh [options] [-- runner args]

Run the Apollo FVP full-system QBox path in tmux and tail subsystem logs.

Options:
  --session NAME       tmux session name (default: ${TMUX_SESSION})
  --out-dir PATH       log/output directory (default: ${OUT_DIR})
  --artifact-root P    artifact/provider root (default: ${ARTIFACT_ROOT})
  --qbox-build-dir P   QBox CMake build directory
                       (default: <artifact-root>/work/qbox-platform)
  --conf PATH          QBox Lua config (default: ${QBOX_CONF})
  --timeout SECONDS    runner timeout, 0 means no timeout (default: ${TIMEOUT})
  --jobs N             build jobs passed to the runner (default: ${JOBS})
  --build              build QBox targets before running
  --skip-build         skip QBox build before running (default)
  --keep-running-after-pass
                       keep QBox alive after Linux boot/probes pass (default)
  --exit-after-pass    stop QBox when the normal pass condition is reached
  --stats              log QBox load every 5 seconds; enable monitor/QMP
  --stats-interval SECONDS
                       set a positive interval and enable --stats
  --monitor            enable the QBox web dashboard (default port: 18080)
  --monitor-port PORT  enable the dashboard on the selected TCP port
  --rootfs-bootargs-profile NAME
                       runner bootargs profile (default: ${ROOTFS_BOOTARGS_PROFILE})
  --primary-login-prompt TEXT
                       primary console login prompt
                       (default: ${PRIMARY_LOGIN_PROMPT})
  --primary-shell-marker TEXT
                       primary console shell marker
                       (default: ${PRIMARY_SHELL_MARKER})
  --primary-shell-prompt-re REGEX
                       primary shell prompt regex
  --qbox-performance-preset
                       enable default QBox boot acceleration preset (default;
                       uses SRAM DMI/shared-memory fast boot)
  --no-qbox-performance-preset
                       disable default QBox boot acceleration preset
  --legacy-file-backed-sram
                       use legacy direct file-backed SRAM aliases instead of
                       the default SRAM DMI/shared-memory fast boot preset
  --range-limited-flash-dmi
                       enable range-limited flash DMI fast path (default)
  --no-range-limited-flash-dmi
                       disable range-limited flash DMI
  --cc3xx-stats        collect RSE CC3XX aggregate statistics
  --cc3xx-stats-interval N
                       CC3XX stats write interval (default: ${CC3XX_STATS_INTERVAL})
  --cc3xx-status-read-fastpath
                       enable QEMU-side CC3XX ready/status read fast path
  --cc3xx-qemu-native-backend
                       use QEMU-native CC3XX and direct MMIO fast path
  --cc3xx-local-mmio-fastpath
                       enable QEMU-local CC3XX direct MMIO fast path
  --netdev SPEC        QEMU user-net specification forwarded to the AP virtio
                       net device, for example type=user,hostfwd=tcp::2223-:22
  --tmux-layout MODE   pane layout: tiled or fvp-like
                       (default: ${TMUX_LAYOUT})
  --debug-target NAME  label used for the GDB pane
  --debug-component N  symbols.json component loaded in the GDB pane
  --debug-endpoint H:P QEMU or host gdbserver endpoint
  --debug-manifest P   generated local debug symbols.json
  --debug-wait-log P   defer remote attach until this log contains a marker
  --debug-wait-marker S
                       marker paired with --debug-wait-log
  --no-attach          start tmux but do not attach
  --sil-kit           start SIL Kit registry, CAN bridge and VehicleRestbus
  --sil-kit-registry URI use an external registry (requires --sil-kit)
  --sil-kit-allow-actuation allow explicit Restbus power/recovery commands
  --sil-kit-echo-fixture enable CAN fixture echo replies
  --tc397-qemu FILE    start this standalone TC397 QEMU with the QBox runner
  --tc397-firmware ELF TC397 Zephyr vMCU firmware (requires --tc397-qemu)
  --vmcu-link MODE     SI safety transport: uart (default) or spi
  --multi-session      preserve existing QBox tmux sessions
  --dry-run            print the run command and log layout only
  -h, --help           show this help

UART input:
  TMUX_UART_INPUT_FIFOS=1 enables FIFO-backed interactive UART panes (default).
  Set TMUX_UART_INPUT_FIFOS=0 to use read-only log panes with /dev/null input.

The default performance preset is expanded by the Python runner into the
QEMU-native CC3XX backend, RSE hotpaths, BL2 semantic accelerators, and RSE
fast-boot SRAM DMI/shared-memory mode. Use
--legacy-file-backed-sram for the older direct file-backed SRAM alias mode.

Environment overrides:
  PYTHON TMUX_BIN TMUX_SESSION OUT_DIR RUN_STAMP ARTIFACT_ROOT
  QBOX_CORE_DIR QBOX_PLATFORM_DIR QBOX_PLATFORM_BUILD_DIR QBOX_BUILD_DIR QBOX_CONF
  TIMEOUT JOBS SKIP_BUILD KEEP_RUNNING_AFTER_PASS
  TMUX_LAYOUT MULTI_SESSION
  TMUX_UART_INPUT_FIFOS
  ROOTFS_BOOTARGS_PROFILE
  QBOX_PERFORMANCE_PRESET LEGACY_FILE_BACKED_SRAM
  RANGE_LIMITED_FLASH_DMI CC3XX_STATS
  CC3XX_STATS_INTERVAL CC3XX_STATUS_READ_FASTPATH CC3XX_QEMU_NATIVE_BACKEND
  CC3XX_LOCAL_MMIO_FASTPATH
  NETDEV QBOX_APOLLO_NETDEV

Inside tmux:
  F12                  stop QBox and kill the whole session
  mouse                enabled

Subsystem UART logs:
  rse                  RSE / TF-M
  safety_island_cl0    Safety Island CL0 / SCP-firmware
  safety_island_cl1    Safety Island CL1 / Zephyr
  secure_console       TF-A / OP-TEE secure AP console
  primary_console      U-Boot / Linux primary console
EOF
}

die()
{
    printf 'error: %s\n' "$*" >&2
    exit 1
}

reject_removed_option()
{
    die "unsupported removed option: --$1"
}

require_command()
{
    command -v "$1" >/dev/null 2>&1 || die "missing required command: $1"
}

abspath()
{
    case "$1" in
        /*) printf '%s\n' "$1" ;;
        *) printf '%s/%s\n' "$PWD" "$1" ;;
    esac
}

quote_args()
{
    local arg
    (($# > 0)) || return 0
    printf '%q' "$1"
    shift || true
    for arg in "$@"; do
        printf ' %q' "$arg"
    done
}

validate_tmux_name()
{
    [[ "$1" =~ ^[A-Za-z0-9_.-]+$ ]] ||
        die "tmux session name must contain only letters, numbers, dot, underscore, or dash: $1"
}

validate_bool()
{
    case "$2" in
        0|1) ;;
        *) die "$1 must be 0 or 1: $2" ;;
    esac
}

validate_tmux_layout()
{
    case "$1" in
        tiled|fvp-like) ;;
        *) die "invalid --tmux-layout: $1" ;;
    esac
}

reject_removed_environment_overrides()
{
    local name

    for name in "${REMOVED_ENV_OVERRIDES[@]}"; do
        die "unsupported removed environment override: ${name}"
    done
}

tmux_cmd()
{
    env -u TMUX "${TMUX_BIN}" "$@"
}

is_positive_int()
{
    [[ "${1:-}" =~ ^[0-9]+$ ]] && (($1 > 0))
}

detect_tmux_window_size_args()
{
    local -n _size_args="$1"
    _size_args=()

    local rows="${LINES:-}"
    local cols="${COLUMNS:-}"
    if ! is_positive_int "${rows}" || ! is_positive_int "${cols}"; then
        rows=""
        cols=""
        if [[ -t 0 ]]; then
            read -r rows cols < <(stty size 2>/dev/null || true)
        fi
    fi

    is_positive_int "${rows}" || return 0
    is_positive_int "${cols}" || return 0
    ((rows >= 24 && cols >= 80)) || return 0
    _size_args=(-x "${cols}" -y "${rows}")
}

rebalance_fvp_like_log_panes()
{
    (($# == 4 || $# == 5)) || return 0

    local -a panes=("$@")
    local total_height=0
    local pane
    local height
    for pane in "${panes[@]}"; do
        height="$(tmux_cmd display-message -p -t "${pane}" '#{pane_height}' 2>/dev/null || true)"
        is_positive_int "${height}" || return 0
        total_height=$((total_height + height))
    done

    local target_height=$((total_height / ${#panes[@]}))
    is_positive_int "${target_height}" || return 0

    local i height_for_pane
    local remainder=$((total_height % ${#panes[@]}))
    for ((i = 0; i < ${#panes[@]} - 1; i++)); do
        height_for_pane=$((target_height + (i < remainder ? 1 : 0)))
        tmux_cmd resize-pane -t "${panes[$i]}" -y "${height_for_pane}" >/dev/null 2>&1 || return 0
    done
}

install_fvp_like_rebalance_hooks()
{
    local hook_body
    hook_body="$(
        printf 'TMUX_BIN=%q exec %q --rebalance-fvp-like-log-panes' \
            "${TMUX_BIN}" "${SCRIPT_PATH}"
        printf ' %q' "$@"
    )"

    local hook_command
    hook_command="$(printf 'run-shell -b %q' "${hook_body}")"
    tmux_cmd set-hook -t "${TMUX_SESSION}" client-attached "${hook_command}" >/dev/null
    tmux_cmd set-hook -t "${TMUX_SESSION}" client-resized "${hook_command}" >/dev/null
}

runner_command()
{
    local -n _out="$1"
    shift
    local -a extra_args=("$@")

    _out=(
        "${PYTHON_BIN}"
        "${ROOT_DIR}/scripts/run/run_qbox_apollo_fvp_full.py"
        --conf "${QBOX_CONF}"
        --artifact-root "${ARTIFACT_ROOT}"
        --qbox-build-dir "${QBOX_BUILD_DIR}"
        --out-dir "${OUT_DIR}"
        --timeout "${TIMEOUT}"
        --jobs "${JOBS}"
        --rootfs-bootargs-profile "${ROOTFS_BOOTARGS_PROFILE}"
        --primary-login-prompt "${PRIMARY_LOGIN_PROMPT}"
        --primary-shell-marker "${PRIMARY_SHELL_MARKER}"
        --primary-shell-prompt-re "${PRIMARY_SHELL_PROMPT_RE}"
    )

    if [[ "${RANGE_LIMITED_FLASH_DMI}" == "1" ]]; then
        _out+=(--range-limited-flash-dmi)
    fi
    if [[ "${QBOX_PERFORMANCE_PRESET}" == "1" ]]; then
        _out+=(--qbox-performance-preset)
    else
        _out+=(--no-qbox-performance-preset)
    fi
    if [[ "${LEGACY_FILE_BACKED_SRAM}" == "1" ]]; then
        _out+=(--legacy-file-backed-sram)
    fi
    if [[ "${CC3XX_STATS}" == "1" ]]; then
        _out+=(--cc3xx-stats --cc3xx-stats-interval "${CC3XX_STATS_INTERVAL}")
    fi
    if [[ "${CC3XX_STATUS_READ_FASTPATH}" == "1" ]]; then
        _out+=(--cc3xx-status-read-fastpath)
    fi
    if [[ "${CC3XX_QEMU_NATIVE_BACKEND}" == "1" ]]; then
        _out+=(--cc3xx-qemu-native-backend)
    fi
    if [[ "${CC3XX_LOCAL_MMIO_FASTPATH}" == "1" ]]; then
        _out+=(--cc3xx-local-mmio-fastpath)
    fi
    if [[ "${SKIP_BUILD}" == "1" ]]; then
        _out+=(--skip-build)
    fi
    if [[ "${KEEP_RUNNING_AFTER_PASS}" == "1" ]]; then
        _out+=(--keep-running-after-pass)
    fi
    if [[ -n "${STATS_INTERVAL}" ]]; then
        _out+=(--stats-interval "${STATS_INTERVAL}")
    fi
    if [[ "${MONITOR}" == "1" ]]; then
        _out+=(--monitor --monitor-port "${MONITOR_PORT}")
    fi
    if ((${#extra_args[@]} > 0)); then
        _out+=("${extra_args[@]}")
    fi
    if [[ -n "${TC397_QEMU}" ]]; then
        # Keep the companion alive for the actual runtime, including after login.
        _out+=(--foreground-runtime)
        local -a silkit_args=()
        if [[ "${SIL_KIT}" == "1" ]]; then
            silkit_args+=(--sil-kit)
            [[ -z "${SIL_KIT_REGISTRY}" ]] || silkit_args+=(--sil-kit-registry "${SIL_KIT_REGISTRY}")
            [[ "${SIL_KIT_ALLOW_ACTUATION}" == "0" ]] || silkit_args+=(--sil-kit-allow-actuation)
            [[ "${SIL_KIT_ECHO_FIXTURE}" == "0" ]] || silkit_args+=(--sil-kit-echo-fixture)
        fi
        _out=("${PYTHON_BIN}" "${ROOT_DIR}/scripts/run/qbox_tc397.py"
              --qemu "${TC397_QEMU}" --firmware "${TC397_FIRMWARE}"
              --vmcu-link "${VMCU_LINK}"
              --out-dir "${OUT_DIR}" "${silkit_args[@]}" -- "${_out[@]}")
    fi
}

known_logs()
{
    cat <<EOF
platform:qbox-platform.log:QBox platform stdout
rse:qbox-rse.log:RSE / TF-M
safety_island_cl0:qbox-safety-island-cl0.log:Safety Island CL0 / SCP-firmware
safety_island_cl1:qbox-safety-island-cl1.log:Safety Island CL1 / Zephyr
secure_console:qbox-secure-console.log:TF-A / OP-TEE secure AP
primary_console:qbox-primary-console.log:Primary Compute / AP UART
EOF
    if [[ -n "${TC397_QEMU}" ]]; then
        printf '%s\n' 'tc397:tc397-uart.log:TC397 / Zephyr vmcu-cli shell'
    fi
}

prepare_log_files()
{
    mkdir -p "${OUT_DIR}"
    local domain
    local file
    local title
    : >"${OUT_DIR}/tmux-log-layout.tsv"
    printf 'domain\tfile\ttitle\n' >"${OUT_DIR}/tmux-log-layout.tsv"
    while IFS=: read -r domain file title; do
        : >"${OUT_DIR}/${file}"
        printf '%s\t%s\t%s\n' "${domain}" "${OUT_DIR}/${file}" "${title}" \
            >>"${OUT_DIR}/tmux-log-layout.tsv"
    done < <(known_logs)
}

tail_supports_pid()
{
    tail --help 2>&1 | grep -q -- '--pid'
}

tail_log()
{
    (($# == 3)) || die "--tail-log requires DOMAIN TITLE LOG_PATH"

    local domain="$1"
    local title="$2"
    local log_path="$3"
    local pid_file="${OUT_DIR}/qbox-run.pid"
    local done_file="${OUT_DIR}/.qbox-run.done"
    local pid=""

    mkdir -p "$(dirname "${log_path}")"
    : >>"${log_path}"

    printf 'Subsystem: %s\n' "${title}"
    printf 'Domain: %s\n' "${domain}"
    printf 'Log: %s\n\n' "${log_path}"

    while [[ ! -e "${pid_file}" && ! -e "${done_file}" ]]; do
        sleep 0.2
    done

    if [[ -s "${pid_file}" ]]; then
        pid="$(<"${pid_file}")"
    fi

    if [[ "${KEEP_RUNNING_AFTER_PASS:-0}" == "1" ]]; then
        printf 'Keep-running demo mode is active; this pane follows the log until F12 stops the session.\n\n'
        tail -n +1 -F "${log_path}" || true
    elif [[ -n "${pid}" ]] && tail_supports_pid; then
        tail --pid="${pid}" -n +1 -F "${log_path}" || true
    elif [[ ! -e "${done_file}" ]]; then
        tail -n +1 -F "${log_path}" || true
    else
        tail -n +1 "${log_path}" || true
    fi

    printf '\nLog pane exited. Press Enter to close this pane, or F12 to kill the session.\n'
    read -r _ || true
}

supervise_run()
{
    require_command "${PYTHON_BIN}"

    mapfile -t EXTRA_RUNNER_ARGS <"${RUNNER_ARGS_FILE}"
    local -a cmd=()
    runner_command cmd "${EXTRA_RUNNER_ARGS[@]}"

    prepare_log_files
    if [[ "${TMUX_UART_INPUT_FIFOS}" == "1" ]]; then
        prepare_uart_input_fifos
    fi
    : >"${OUT_DIR}/qbox-runner.log"
    rm -f "${OUT_DIR}/.qbox-run.done" "${OUT_DIR}/qbox-run.pid"
    printf 'running\n' >"${OUT_DIR}/qbox-run.status"
    quote_args "${cmd[@]}" >"${OUT_DIR}/qbox-run.cmd"

    printf 'QBox Apollo full-system tmux run\n'
    printf 'Logs: %s\n' "${OUT_DIR}"
    printf 'Runner log: %s\n' "${OUT_DIR}/qbox-runner.log"
    printf 'Command: %s\n\n' "$(quote_args "${cmd[@]}")"
    printf 'F12 stops this run and kills the tmux session.\n\n'

    local status_file="${OUT_DIR}/qbox-run.status.tmp"
    rm -f "${status_file}"

    set +e
    if command -v stdbuf >/dev/null 2>&1; then
        stdbuf -oL -eL "${cmd[@]}" > >(tee -a "${OUT_DIR}/qbox-runner.log") 2>&1 &
    else
        "${cmd[@]}" > >(tee -a "${OUT_DIR}/qbox-runner.log") 2>&1 &
    fi
    local run_pid=$!
    printf '%s\n' "${run_pid}" >"${OUT_DIR}/qbox-run.pid"
    wait "${run_pid}"
    local pipeline_status=$?
    printf '%s\n' "${pipeline_status}" >"${status_file}"
    set -e

    local status="${pipeline_status}"
    if [[ -s "${status_file}" ]]; then
        status="$(<"${status_file}")"
    fi
    printf '%s\n' "${status}" >"${OUT_DIR}/qbox-run.status"
    rm -f "${status_file}"
    : >"${OUT_DIR}/.qbox-run.done"

    printf '\nQBox runner exited with status %s.\n' "${status}" |
        tee -a "${OUT_DIR}/qbox-runner.log"
    if [[ "${KEEP_RUNNING_AFTER_PASS}" == "1" && "${status}" == "0" &&
          -z "${TC397_QEMU}" ]]; then
        printf 'Boot pass condition was reached; QBox is still running for the interactive demo.\n' |
            tee -a "${OUT_DIR}/qbox-runner.log"
        printf 'Use F12 to stop this run and kill the tmux session.\n' |
            tee -a "${OUT_DIR}/qbox-runner.log"
    fi
    printf 'Logs remain under: %s\n' "${OUT_DIR}" |
        tee -a "${OUT_DIR}/qbox-runner.log"
    printf 'Press Enter to close this pane, or F12 to kill the session.\n'
    read -r _ || true
    return "${status}"
}

child_pids()
{
    local parent="$1"

    if command -v pgrep >/dev/null 2>&1; then
        pgrep -P "${parent}" 2>/dev/null || true
        return 0
    fi

    ps -e -o pid= -o ppid= |
        awk -v parent="${parent}" '$2 == parent {print $1}'
}

process_tree_pids()
{
    local parent="$1"
    local child

    while IFS= read -r child; do
        [[ -n "${child}" ]] || continue
        process_tree_pids "${child}"
        printf '%s\n' "${child}"
    done < <(child_pids "${parent}")
}

process_tree_snapshot()
{
    local root_pid="$1"

    [[ "${root_pid}" =~ ^[0-9]+$ ]] || return 0
    kill -0 "${root_pid}" 2>/dev/null || return 0
    process_tree_pids "${root_pid}"
    printf '%s\n' "${root_pid}"
}

signal_pids()
{
    local signal="$1"
    shift
    local pid

    for pid in "$@"; do
        [[ "${pid}" =~ ^[0-9]+$ ]] || continue
        kill "-${signal}" "${pid}" 2>/dev/null || true
    done
}

wait_pids_exit()
{
    local timeout_s="$1"
    shift
    local deadline=$((SECONDS + timeout_s))
    local pid
    local alive

    while ((SECONDS < deadline)); do
        alive=0
        for pid in "$@"; do
            if [[ "${pid}" =~ ^[0-9]+$ ]] &&
                kill -0 "${pid}" 2>/dev/null &&
                [[ "$(ps -o stat= -p "${pid}" 2>/dev/null || true)" != *Z* ]]; then
                alive=1
                break
            fi
        done
        ((alive)) || return 0
        sleep 0.2
    done
    return 1
}

process_is_managed_qbox_session()
{
    local pid="$1"
    local cmdline=""
    local env_lines=""

    [[ "${pid}" =~ ^[0-9]+$ ]] || return 1
    [[ -r "/proc/${pid}/cmdline" && -r "/proc/${pid}/environ" ]] || return 1
    [[ "$(stat -c %u "/proc/${pid}" 2>/dev/null || true)" == "${CURRENT_UID}" ]] ||
        return 1

    cmdline="$(tr '\0' '\n' <"/proc/${pid}/cmdline" 2>/dev/null || true)"
    case "${cmdline}" in
        *"run_qbox_apollo_fvp_full.py"*|*"qbox_tc397.py"*|*"qemu-system-tricore"*|*"platforms-vp"*) ;;
        *) return 1 ;;
    esac

    env_lines="$(tr '\0' '\n' <"/proc/${pid}/environ" 2>/dev/null || true)"
    grep -qx 'QBOX_MANAGED_SESSION=1' <<<"${env_lines}" &&
        grep -qx "QBOX_SESSION_OWNER_UID=${CURRENT_UID}" <<<"${env_lines}"
}

managed_qbox_session_pids()
{
    local proc
    local pid

    for proc in /proc/[0-9]*; do
        [[ -d "${proc}" ]] || continue
        pid="${proc##*/}"
        if process_is_managed_qbox_session "${pid}"; then
            printf '%s\n' "${pid}"
        fi
    done | sort -n -u
}

signal_managed_qbox_session_pids()
{
    local signal="$1"
    shift
    local pid

    for pid in "$@"; do
        if process_is_managed_qbox_session "${pid}"; then
            kill "-${signal}" "${pid}" 2>/dev/null || true
        fi
    done
}

stop_existing_managed_processes()
{
    local -a pids=()

    mapfile -t pids < <(managed_qbox_session_pids)
    ((${#pids[@]} > 0)) || return 0

    printf 'Stopping %d previous QBox process(es) owned by UID %s\n' \
        "${#pids[@]}" "${CURRENT_UID}"
    signal_managed_qbox_session_pids INT "${pids[@]}"
    wait_pids_exit 5 "${pids[@]}" ||
        signal_managed_qbox_session_pids TERM "${pids[@]}"
    wait_pids_exit 2 "${pids[@]}" ||
        signal_managed_qbox_session_pids KILL "${pids[@]}"
}

process_environment_matches_out_dir()
{
    local pid="$1"
    local env_lines=""
    local line
    local value

    [[ "${pid}" =~ ^[0-9]+$ ]] || return 1
    [[ -r "/proc/${pid}/environ" ]] || return 1
    [[ "$(stat -c %u "/proc/${pid}" 2>/dev/null || true)" == "${CURRENT_UID}" ]] ||
        return 1

    env_lines="$(tr '\0' '\n' <"/proc/${pid}/environ" 2>/dev/null || true)"
    while IFS= read -r line; do
        value="${line#*=}"
        case "${line}" in
            OUT_DIR=*)
                [[ "${value}" == "${OUT_DIR}" ]] && return 0
                ;;
            QBOX_*=*|RUNNER_ARGS_FILE=*)
                [[ "${value}" == "${OUT_DIR}" || "${value}" == "${OUT_DIR}/"* ]] &&
                    return 0
                ;;
        esac
    done <<<"${env_lines}"

    return 1
}

process_matches_out_dir()
{
    local pid="$1"
    local cmdline=""

    [[ -r "/proc/${pid}/cmdline" ]] || return 1
    cmdline="$(tr '\0' '\n' <"/proc/${pid}/cmdline" 2>/dev/null || true)"
    case "${cmdline}" in
        *"platforms-vp"*|*"qemu-system-tricore"*) ;;
        *) return 1 ;;
    esac

    process_environment_matches_out_dir "${pid}"
}

qbox_runtime_pids_for_out_dir()
{
    local proc
    local pid

    for proc in /proc/[0-9]*; do
        [[ -d "${proc}" ]] || continue
        pid="${proc##*/}"
        if process_matches_out_dir "${pid}"; then
            printf '%s\n' "${pid}"
        fi
    done | sort -n -u
}

qbox_runtime_pgids_for_pids()
{
    local pid
    local pgid

    for pid in "$@"; do
        [[ "${pid}" =~ ^[0-9]+$ ]] || continue
        pgid="$(ps -o pgid= -p "${pid}" 2>/dev/null | tr -d '[:space:]')"
        [[ "${pgid}" =~ ^[0-9]+$ ]] || continue
        printf '%s\n' "${pgid}"
    done | sort -n -u
}

signal_pgids()
{
    local signal="$1"
    shift
    local pgid

    for pgid in "$@"; do
        [[ "${pgid}" =~ ^[0-9]+$ ]] || continue
        kill "-${signal}" -"${pgid}" 2>/dev/null || true
    done
}

stop_session()
{
    (($# == 1)) || die "--stop-session requires SESSION"

    local session="$1"
    local pid_file="${OUT_DIR}/qbox-run.pid"
    local done_file="${OUT_DIR}/.qbox-run.done"
    local pid=""
    local companion=0
    local -a pids=()
    local -a runtime_pids=()
    local -a runtime_pgids=()

    if [[ -s "${pid_file}" ]]; then
        pid="$(<"${pid_file}")"
    fi

    if process_environment_matches_out_dir "${pid}" &&
        kill -0 "${pid}" 2>/dev/null; then
        mapfile -t pids < <(process_tree_snapshot "${pid}")
        case "$(tr '\0' '\n' <"/proc/${pid}/cmdline" 2>/dev/null || true)" in
            *"/qbox_tc397.py"*) companion=1 ;;
        esac
    fi
    mapfile -t runtime_pids < <(qbox_runtime_pids_for_out_dir)
    mapfile -t runtime_pgids < <(qbox_runtime_pgids_for_pids "${runtime_pids[@]}")

    if ((companion)); then
        # Let the owner stop its foreground runner and MCU in order, allowing
        # result/log writers to finish before falling back to tree signals.
        signal_pids TERM "${pid}"
    else
        signal_pids INT "${pids[@]}"
        signal_pgids TERM "${runtime_pgids[@]}"
    fi
    wait_pids_exit 5 "${pids[@]}" "${runtime_pids[@]}" || {
        signal_pids TERM "${pids[@]}"
        signal_pgids TERM "${runtime_pgids[@]}"
    }
    wait_pids_exit 2 "${pids[@]}" "${runtime_pids[@]}" || {
        mapfile -t runtime_pids < <(qbox_runtime_pids_for_out_dir)
        mapfile -t runtime_pgids < <(qbox_runtime_pgids_for_pids "${runtime_pids[@]}")
        signal_pids KILL "${pids[@]}"
        signal_pgids KILL "${runtime_pgids[@]}"
    }

    : >"${done_file}"
    tmux_cmd kill-session -t "${session}" 2>/dev/null || true
}

is_legacy_qbox_session()
{
    case "$1" in
        apollo-qbox-demo-*|apollo-qbox-yocto-*|apollo-qbox-debug-*|apollo-qbox-full-*)
            return 0
            ;;
        *)
            return 1
            ;;
    esac
}

stop_existing_sessions()
{
    stop_existing_managed_processes
    command -v "${TMUX_BIN}" >/dev/null 2>&1 || return 0

    local session
    local managed
    local owner_uid
    local server_pid
    local session_out_dir
    local -a sessions=()

    mapfile -t sessions < <(
        tmux_cmd list-sessions -F '#{session_name}' 2>/dev/null || true
    )
    for session in "${sessions[@]}"; do
        [[ -n "${session}" ]] || continue
        managed="$(
            tmux_cmd show-options -v -t "${session}" @qbox-managed \
                2>/dev/null || true
        )"
        if [[ "${managed}" != "1" ]] && ! is_legacy_qbox_session "${session}"; then
            continue
        fi

        owner_uid="$(
            tmux_cmd show-options -v -t "${session}" @qbox-owner-uid \
                2>/dev/null || true
        )"
        if [[ ! "${owner_uid}" =~ ^[0-9]+$ ]]; then
            server_pid="$(
                tmux_cmd display-message -p -t "${session}" '#{pid}' \
                    2>/dev/null || true
            )"
            if [[ "${server_pid}" =~ ^[0-9]+$ ]]; then
                owner_uid="$(
                    ps -o uid= -p "${server_pid}" 2>/dev/null |
                        tr -d '[:space:]'
                )"
            fi
        fi
        if [[ "${owner_uid}" != "${CURRENT_UID}" ]]; then
            printf 'Skipping QBox tmux session owned by UID %s: %s\n' \
                "${owner_uid:-unknown}" "${session}" >&2
            continue
        fi

        session_out_dir="$(
            tmux_cmd show-options -v -t "${session}" @qbox-out-dir \
                2>/dev/null || true
        )"
        printf 'Stopping previous QBox tmux session: %s\n' "${session}"
        if [[ "${session_out_dir}" == /* && -d "${session_out_dir}" ]]; then
            (
                OUT_DIR="${session_out_dir}"
                stop_session "${session}"
            )
        else
            tmux_cmd kill-session -t "${session}" 2>/dev/null || true
        fi
    done
}

mark_managed_session()
{
    tmux_cmd set-option -t "${TMUX_SESSION}" @qbox-managed 1
    tmux_cmd set-option -t "${TMUX_SESSION}" @qbox-owner-uid "${CURRENT_UID}"
    tmux_cmd set-option -t "${TMUX_SESSION}" @qbox-out-dir "${OUT_DIR}"
}

print_dry_run()
{
    mapfile -t EXTRA_RUNNER_ARGS <"${RUNNER_ARGS_FILE}"
    local -a cmd=()
    runner_command cmd "${EXTRA_RUNNER_ARGS[@]}"
    local effective_cc3xx_qemu_native_backend="${CC3XX_QEMU_NATIVE_BACKEND}"
    local effective_cc3xx_local_mmio_fastpath="${CC3XX_LOCAL_MMIO_FASTPATH}"
    local explicit_sram_dmi=0
    local explicit_legacy_file_backed_sram="${LEGACY_FILE_BACKED_SRAM}"
    local rse_fast_boot_mode="disabled"
    local rse_fast_boot_summary="disabled: no SRAM fast-boot mode selected"
    local arg

    if [[ "${QBOX_PERFORMANCE_PRESET}" == "1" ]]; then
        effective_cc3xx_qemu_native_backend=1
        effective_cc3xx_local_mmio_fastpath=1
    elif [[ "${CC3XX_QEMU_NATIVE_BACKEND}" == "1" ]]; then
        effective_cc3xx_local_mmio_fastpath=1
    fi

    for arg in "${EXTRA_RUNNER_ARGS[@]}"; do
        case "${arg}" in
            --rse-fast-boot-sram-dmi)
                explicit_sram_dmi=1
                ;;
            --legacy-file-backed-sram|--rse-fast-boot-aliases)
                explicit_legacy_file_backed_sram=1
                ;;
            --rse-direct-si-sram-alias|--rse-direct-ap-bl2-alias)
                explicit_legacy_file_backed_sram=1
                ;;
            --rse-direct-file-aliases|--rse-direct-file-aliases=*)
                explicit_legacy_file_backed_sram=1
                ;;
        esac
    done

    if [[ "${explicit_sram_dmi}" == "1" &&
          "${explicit_legacy_file_backed_sram}" == "1" ]]; then
        rse_fast_boot_mode="conflict"
        rse_fast_boot_summary="conflict: both SRAM DMI and legacy file-backed SRAM requested"
    elif [[ "${explicit_legacy_file_backed_sram}" == "1" ]]; then
        rse_fast_boot_mode="legacy_file_backed_sram"
        rse_fast_boot_summary="legacy file-backed SRAM aliases active"
    elif [[ "${QBOX_PERFORMANCE_PRESET}" == "1" ||
            "${explicit_sram_dmi}" == "1" ]]; then
        rse_fast_boot_mode="sram_dmi"
        rse_fast_boot_summary="SRAM DMI/shared-memory fast boot active"
    fi

    cat <<EOF
Apollo QBox full-system tmux run
  session: ${TMUX_SESSION}
  multi_session: ${MULTI_SESSION}
  monitor: $([[ "${MONITOR}" == "1" ]] && printf 'http://127.0.0.1:%s/' "${MONITOR_PORT}" || printf disabled)
  qbox_performance_preset: ${QBOX_PERFORMANCE_PRESET}
  legacy_file_backed_sram: ${explicit_legacy_file_backed_sram}
  explicit_rse_fast_boot_sram_dmi: ${explicit_sram_dmi}
  effective_rse_fast_boot_mode: ${rse_fast_boot_mode}
  sram_fast_boot_summary: ${rse_fast_boot_summary}
  range_limited_flash_dmi: ${RANGE_LIMITED_FLASH_DMI}
  cc3xx_stats: ${CC3XX_STATS}
  cc3xx_status_read_fastpath: ${CC3XX_STATUS_READ_FASTPATH}
  cc3xx_qemu_native_backend: ${CC3XX_QEMU_NATIVE_BACKEND}
  cc3xx_local_mmio_fastpath: ${CC3XX_LOCAL_MMIO_FASTPATH}
  effective_cc3xx_qemu_native_backend: ${effective_cc3xx_qemu_native_backend}
  effective_cc3xx_local_mmio_fastpath: ${effective_cc3xx_local_mmio_fastpath}
  netdev: ${NETDEV:-default}
  tmux_layout: ${TMUX_LAYOUT}
  tc397_qemu: ${TC397_QEMU:-disabled}
  tc397_firmware: ${TC397_FIRMWARE:-disabled}
  debug_target: ${DEBUG_TARGET:-disabled}
  debug_component: ${DEBUG_COMPONENT:-disabled}
  debug_endpoint: ${DEBUG_ENDPOINT:-disabled}
  debug_attach_gate: ${DEBUG_WAIT_LOG:+${DEBUG_WAIT_LOG} contains ${DEBUG_WAIT_MARKER}}
  interactive_pane: ${DEBUG_TARGET:+gdb-${DEBUG_TARGET}}
  out_dir: ${OUT_DIR}
  qbox_core_dir: ${QBOX_CORE_DIR}
  qbox_platform_dir: ${QBOX_PLATFORM_DIR}
  qbox_conf: ${QBOX_CONF}
  qbox_build_dir: ${QBOX_BUILD_DIR}
  command: $(quote_args "${cmd[@]}")

file-backed logs
EOF
    local domain
    local file
    local title
    while IFS=: read -r domain file title; do
        printf '  %-18s %s/%s (%s)\n' "${domain}" "${OUT_DIR}" "${file}" "${title}"
    done < <(known_logs)
    if [[ "${TMUX_UART_INPUT_FIFOS}" == "1" ]]; then
        printf '\nUART input FIFOs\n'
        for domain in rse safety_island_cl0 safety_island_cl1 secure_console primary_console ${TC397_QEMU:+tc397}; do
            printf '  %-18s %s\n' "${domain}" "$(uart_fifo_for_domain "${domain}")"
        done
    else
        printf '\nUART input FIFOs disabled; logs use /dev/null input.\n'
    fi
}

uart_fifo_for_domain()
{
    (($# == 1)) || die "uart_fifo_for_domain requires DOMAIN"

    case "$1" in
        rse) printf '%s/rse-uart-input.fifo\n' "${OUT_DIR}" ;;
        safety_island_cl0) printf '%s/si-cl0-uart-input.fifo\n' "${OUT_DIR}" ;;
        safety_island_cl1) printf '%s/si-cl1-uart-input.fifo\n' "${OUT_DIR}" ;;
        secure_console) printf '%s/secure-uart-input.fifo\n' "${OUT_DIR}" ;;
        primary_console) printf '%s/primary-uart-input.fifo\n' "${OUT_DIR}" ;;
        tc397) printf '%s/tc397-uart-input.fifo\n' "${OUT_DIR}" ;;
        *) return 1 ;;
    esac
}

prepare_uart_input_fifos()
{
    local domain
    local fifo_path

    : >"${OUT_DIR}/tmux-uart-inputs.tsv"
    printf 'domain\tfifo\n' >"${OUT_DIR}/tmux-uart-inputs.tsv"
    for domain in rse safety_island_cl0 safety_island_cl1 secure_console primary_console ${TC397_QEMU:+tc397}; do
        fifo_path="$(uart_fifo_for_domain "${domain}")"
        rm -f "${fifo_path}"
        mkfifo "${fifo_path}"
        printf '%s\t%s\n' "${domain}" "${fifo_path}" >>"${OUT_DIR}/tmux-uart-inputs.tsv"
    done
}

is_terminal_status_response_line()
{
    (($# == 1)) || die "is_terminal_status_response_line requires LINE"

    local clean_line

    clean_line="$(sanitize_uart_input_line "$1")"
    [[ "${clean_line}" != "$1" && "${clean_line}" =~ ^[[:space:]]*$ ]]
}

sanitize_uart_input_line()
{
    (($# == 1)) || die "sanitize_uart_input_line requires LINE"

    local sanitized="$1"
    local csi_response_re=$'\033''\[{1,2}[0-9]{1,5};[0-9]{1,5}R'
    local caret_response_re='\^\[\[{0,1}[0-9]{1,5};[0-9]{1,5}R'
    local bracket_response_re='\[{1,2}[0-9]{1,5};[0-9]{1,5}R'

    while [[ "${sanitized}" =~ ${csi_response_re} ]]; do
        sanitized="${sanitized/${BASH_REMATCH[0]}/}"
    done
    while [[ "${sanitized}" =~ ${caret_response_re} ]]; do
        sanitized="${sanitized/${BASH_REMATCH[0]}/}"
    done
    while [[ "${sanitized}" =~ ${bracket_response_re} ]]; do
        sanitized="${sanitized/${BASH_REMATCH[0]}/}"
    done

    printf '%s\n' "${sanitized}"
}

is_raw_terminal_status_response_prefix()
{
    (($# == 1)) || die "is_raw_terminal_status_response_prefix requires FRAGMENT"

    local fragment="$1"
    local esc=$'\033'

    [[ "${fragment}" == "${esc}" ]] ||
        [[ "${fragment}" =~ ^${esc}\[{1,2}[0-9]{0,5}$ ]] ||
        [[ "${fragment}" =~ ^${esc}\[{1,2}[0-9]{1,5}\;[0-9]{0,5}$ ]]
}

write_fifo_line()
{
    (($# == 2)) || die "write_fifo_line requires FIFO_PATH LINE"

    local fifo_path="$1"
    local line="$2"

    if command -v timeout >/dev/null 2>&1; then
        # shellcheck disable=SC2016
        timeout 1 bash -c 'printf "%s\n" "$1" >"$2"' _ "${line}" "${fifo_path}"
    else
        printf '%s\n' "${line}" >"${fifo_path}"
    fi
}

write_fifo_bytes()
{
    (($# == 2)) || die "write_fifo_bytes requires FIFO_PATH BYTES"

    local fifo_path="$1"
    local bytes="$2"

    if command -v timeout >/dev/null 2>&1; then
        printf '%s' "${bytes}" | timeout 1 tee "${fifo_path}" >/dev/null
    else
        printf '%s' "${bytes}" >"${fifo_path}"
    fi
}

interactive_uart_console()
{
    (($# == 3)) || die "--uart-console requires DOMAIN TITLE LOG_PATH"

    local domain="$1"
    local title="$2"
    local log_path="$3"
    local fifo_path
    local tail_pid=""
    local fifo_keeper_pid=""
    local line
    local raw_line
    local input_char
    local tty_input_buffer=""
    local fifo_ready=0
    local stdin_is_tty=0
    local stdin_tty_state=""

    fifo_path="$(uart_fifo_for_domain "${domain}")" ||
        die "domain does not have UART input: ${domain}"

    cleanup_uart_console()
    {
        local status="${1:-0}"

        trap - EXIT INT TERM HUP
        if [[ -n "${tail_pid}" ]]; then
            kill "${tail_pid}" 2>/dev/null || true
            wait "${tail_pid}" 2>/dev/null || true
        fi
        if [[ -n "${fifo_keeper_pid}" ]]; then
            kill "${fifo_keeper_pid}" 2>/dev/null || true
            wait "${fifo_keeper_pid}" 2>/dev/null || true
        fi
        if [[ -n "${stdin_tty_state}" ]]; then
            stty "${stdin_tty_state}" 2>/dev/null || true
            stdin_tty_state=""
        fi
        exit "${status}"
    }

    start_uart_fifo_keeper()
    {
        [[ -p "${fifo_path}" ]] || return 1
        if [[ -n "${fifo_keeper_pid}" ]] &&
            kill -0 "${fifo_keeper_pid}" 2>/dev/null; then
            return 0
        fi

        tail -f /dev/null >"${fifo_path}" &
        fifo_keeper_pid=$!
    }

    # shellcheck disable=SC2317  # invoked indirectly by the INT trap.
    forward_uart_interrupt()
    {
        if [[ ! -p "${fifo_path}" ]]; then
            printf '\nUART input FIFO is not ready; ignored Ctrl+C.\n'
            return 0
        fi

        start_uart_fifo_keeper || true
        if ! write_fifo_bytes "${fifo_path}" $'\003'; then
            printf '\nUART input FIFO write timed out; dropped Ctrl+C.\n'
        fi
    }

    mkdir -p "$(dirname "${log_path}")"
    : >>"${log_path}"

    if [[ -t 0 ]]; then
        stdin_is_tty=1
        stdin_tty_state="$(stty -g 2>/dev/null || true)"
        if [[ -n "${stdin_tty_state}" ]]; then
            stty -echo -icanon min 0 time 0 2>/dev/null || true
        fi
    fi

    printf 'Subsystem: %s\n' "${title}"
    printf 'Domain: %s\n' "${domain}"
    printf 'Log: %s\n' "${log_path}"
    printf 'UART input FIFO: %s\n\n' "${fifo_path}"

    tail -n +1 -F "${log_path}" &
    tail_pid=$!
    trap 'cleanup_uart_console $?' EXIT
    trap 'forward_uart_interrupt' INT
    trap 'cleanup_uart_console 143' TERM HUP

    printf '\nWaiting for UART input FIFO. F12 stops QBox.\n'
    while true; do
        if [[ -p "${fifo_path}" ]]; then
            start_uart_fifo_keeper || true
            if [[ "${fifo_ready}" == 0 ]]; then
                printf '\nUART is interactive. Type commands here; F12 stops QBox.\n'
                fifo_ready=1
            fi
        elif [[ "${fifo_ready}" == 1 ]]; then
            if [[ -n "${fifo_keeper_pid}" ]]; then
                kill "${fifo_keeper_pid}" 2>/dev/null || true
                wait "${fifo_keeper_pid}" 2>/dev/null || true
                fifo_keeper_pid=""
            fi
            printf '\nUART input FIFO is unavailable; waiting for it to return.\n'
            fifo_ready=0
        fi

        if ((stdin_is_tty)); then
            if IFS= read -r -s -N 1 -t 0.2 input_char; then
                if [[ ! -p "${fifo_path}" ]]; then
                    tty_input_buffer=""
                    printf 'UART input FIFO is not ready; dropped input byte.\n'
                    continue
                fi
                if [[ -n "${tty_input_buffer}" ||
                    "${input_char}" == $'\033' ]]; then
                    tty_input_buffer+="${input_char}"
                    if is_terminal_status_response_line "${tty_input_buffer}"; then
                        tty_input_buffer=""
                        continue
                    fi
                    if is_raw_terminal_status_response_prefix \
                        "${tty_input_buffer}"; then
                        continue
                    fi
                    write_fifo_bytes "${fifo_path}" "${tty_input_buffer}" ||
                        printf 'UART input FIFO write timed out; dropped input bytes.\n'
                    tty_input_buffer=""
                    continue
                fi
                write_fifo_bytes "${fifo_path}" "${input_char}" ||
                    printf 'UART input FIFO write timed out; dropped input byte.\n'
            elif [[ -n "${tty_input_buffer}" ]]; then
                if [[ ! -p "${fifo_path}" ]]; then
                    tty_input_buffer=""
                    printf 'UART input FIFO is not ready; dropped input bytes.\n'
                    continue
                fi
                write_fifo_bytes "${fifo_path}" "${tty_input_buffer}" ||
                    printf 'UART input FIFO write timed out; dropped input bytes.\n'
                tty_input_buffer=""
            fi
        elif IFS= read -r -t 0.2 line; then
            if [[ ! -p "${fifo_path}" ]]; then
                printf 'UART input FIFO is not ready; dropped input line.\n'
                continue
            fi
            if is_terminal_status_response_line "${line}"; then
                continue
            fi
            raw_line="${line}"
            line="$(sanitize_uart_input_line "${line}")"
            if [[ -n "${raw_line}" &&
                "${line}" != "${raw_line}" &&
                "${line}" =~ ^[[:space:]]*$ ]]; then
                continue
            fi
            write_fifo_line "${fifo_path}" "${line}" ||
                printf 'UART input FIFO write timed out; dropped input line.\n'
        fi
    done

    cleanup_uart_console 0
}

start_log_pane()
{
    local domain="$1"
    local file="$2"
    local title="$3"
    shift 3
    local pane_body
    local pane_id
    local -a split_args=("$@")

    if [[ "${domain}" == primary_console && "${xen_domains}" == 1 ]]; then
        pane_body="$(xen_console_body domd)"
    else
        pane_body="$(log_pane_body "${domain}" "${file}" "${title}")"
    fi

    if ((${#split_args[@]} == 0)); then
        split_args=(-t "${TMUX_SESSION}:qbox")
    fi

    pane_id="$(tmux_cmd split-window -P -F '#{pane_id}' "${split_args[@]}" bash -lc "${pane_body}")"
    if [[ "${domain}" == primary_console ]]; then
        PRIMARY_CONSOLE_PANE_ID="${pane_id}"
    fi
    tmux_cmd select-pane -t "${pane_id}" -T "${domain}"
    if [[ "${TMUX_LAYOUT}" == "tiled" ]]; then
        tmux_cmd select-layout -t "${TMUX_SESSION}:qbox" tiled >/dev/null
    fi
    START_LOG_PANE_ID="${pane_id}"
}

xen_console_body()
{
    printf 'tail -n +1 -F -- %q | %q -u %q %q' \
        "${OUT_DIR}/qbox-primary-console.log" "${PYTHON_BIN}" \
        "${SCRIPT_DIR}/xen_console_view.py" "$1"
    if [[ "${TMUX_UART_INPUT_FIFOS}" == 1 ]]; then
        printf ' --input-dir %q' "${OUT_DIR}"
    fi
}

start_xen_pane()
{
    local role="$1"
    shift
    local body
    body="$(xen_console_body "${role}")"
    START_LOG_PANE_ID="$(tmux_cmd split-window -d -P -F '#{pane_id}' "$@" bash -c "${body}")"
    tmux_cmd select-pane -t "${START_LOG_PANE_ID}" -T "${role}"
}

start_xen_window()
{
    local window="${TMUX_SESSION}:xen"
    local xen_pane
    tmux_cmd break-pane -d -s "${PRIMARY_CONSOLE_PANE_ID}" -t "${TMUX_SESSION}:" -n xen
    tmux_cmd set-window-option -t "${window}" pane-border-status top
    tmux_cmd set-window-option -t "${window}" pane-border-format '#{pane_title}'
    tmux_cmd select-pane -t "${PRIMARY_CONSOLE_PANE_ID}" -T 'primary_compute | AP UART (DomD)'
    start_xen_pane xen -h -l 50% -t "${PRIMARY_CONSOLE_PANE_ID}"
    xen_pane="${START_LOG_PANE_ID}"
    start_xen_pane domc -v -l 50% -t "${PRIMARY_CONSOLE_PANE_ID}"
    start_xen_pane domu -v -l 50% -t "${xen_pane}"
    tmux_cmd select-pane -t "${PRIMARY_CONSOLE_PANE_ID}"
}

log_pane_body()
{
    local domain="$1"
    local file="$2"
    local title="$3"
    local log_path="${OUT_DIR}/${file}"

    printf 'cd %q || exit 1; ' "${ROOT_DIR}"
    if [[ "${TMUX_UART_INPUT_FIFOS}" == "1" ]] &&
        uart_fifo_for_domain "${domain}" >/dev/null; then
        printf 'OUT_DIR=%q exec %q --uart-console %q %q %q' \
            "${OUT_DIR}" "${SCRIPT_PATH}" "${domain}" "${title}" "${log_path}"
    else
        printf 'OUT_DIR=%q KEEP_RUNNING_AFTER_PASS=%q exec %q --tail-log %q %q %q' \
            "${OUT_DIR}" "${KEEP_RUNNING_AFTER_PASS}" "${SCRIPT_PATH}" \
            "${domain}" "${title}" "${log_path}"
    fi
}

start_domain_log_pane()
{
    local requested="$1"
    shift
    local domain
    local file
    local title

    while IFS=: read -r domain file title; do
        if [[ "${domain}" == "${requested}" ]]; then
            start_log_pane "${domain}" "${file}" "${title}" "$@"
            return 0
        fi
    done < <(known_logs)

    die "unknown log domain: ${requested}"
}

start_tiled_log_panes()
{
    local domain
    local file
    local title

    while IFS=: read -r domain file title; do
        start_log_pane "${domain}" "${file}" "${title}"
    done < <(known_logs)
}

start_shell_pane()
{
    local pane_body
    local pane_id

    pane_body="printf \"Interactive shell\r\n\r\n\"; exec \"\${SHELL:-bash}\" -l"
    pane_id="$(tmux_cmd split-window -P -F '#{pane_id}' "$@" bash -lc "${pane_body}")"
    tmux_cmd select-pane -t "${pane_id}" -T shell
    START_LOG_PANE_ID="${pane_id}"
    START_INTERACTIVE_PANE_ID="${pane_id}"
}

start_debug_pane()
{
    local pane_body
    local pane_id

    pane_body=$(
        printf 'cd %q || exit 1; ' "${ROOT_DIR}"
        printf 'printf "GDB target: %%s\\nEndpoint: %%s\\nManifest: %%s\\n\\n" %q %q %q; ' \
            "${DEBUG_TARGET}" "${DEBUG_ENDPOINT}" "${DEBUG_MANIFEST}"
        printf 'exec %q --manifest %q %q --remote %q --wait-remote' \
            "${ROOT_DIR}/scripts/debug/run_local_gdb.py" "${DEBUG_MANIFEST}" \
            "${DEBUG_COMPONENT}" "${DEBUG_ENDPOINT}"
        if [[ -n "${DEBUG_WAIT_LOG}" ]]; then
            printf ' --wait-log-marker %q %q' \
                "${DEBUG_WAIT_LOG}" "${DEBUG_WAIT_MARKER}"
        fi
        if [[ "${DEBUG_TARGET}" == "qbox" ]]; then
            printf ' --continue'
        fi
    )
    pane_id="$(tmux_cmd split-window -P -F '#{pane_id}' "$@" bash -lc "${pane_body}")"
    tmux_cmd select-pane -t "${pane_id}" -T "gdb-${DEBUG_TARGET}"
    START_LOG_PANE_ID="${pane_id}"
    START_INTERACTIVE_PANE_ID="${pane_id}"
}

start_fvp_like_log_panes()
{
    local platform_pane_id="$1"
    local primary_pane_id
    local rse_pane_id
    local si0_pane_id
    local si1_pane_id
    local secure_pane_id
    local -a right_panes=()
    local rse_split=75 si0_split=67 si1_split=50
    if [[ -n "${TC397_QEMU}" ]]; then
        rse_split=80 si0_split=75 si1_split=67
    fi

    start_domain_log_pane primary_console -v -b -l 70% -t "${platform_pane_id}"
    primary_pane_id="${START_LOG_PANE_ID}"
    start_domain_log_pane rse -h -l 40% -t "${primary_pane_id}"
    rse_pane_id="${START_LOG_PANE_ID}"
    start_domain_log_pane safety_island_cl0 -v -l "${rse_split}%" -t "${rse_pane_id}"
    si0_pane_id="${START_LOG_PANE_ID}"
    start_domain_log_pane safety_island_cl1 -v -l "${si0_split}%" -t "${si0_pane_id}"
    si1_pane_id="${START_LOG_PANE_ID}"
    start_domain_log_pane secure_console -v -l "${si1_split}%" -t "${si1_pane_id}"
    secure_pane_id="${START_LOG_PANE_ID}"
    right_panes=("${rse_pane_id}" "${si0_pane_id}" "${si1_pane_id}" "${secure_pane_id}")
    if [[ -n "${TC397_QEMU}" ]]; then
        start_domain_log_pane tc397 -v -l 50% -t "${secure_pane_id}"
        right_panes+=("${START_LOG_PANE_ID}")
    fi
    if [[ -n "${DEBUG_COMPONENT}" ]]; then
        start_debug_pane -h -l 50% -t "${platform_pane_id}"
    else
        start_shell_pane -h -l 50% -t "${platform_pane_id}"
    fi
    rebalance_fvp_like_log_panes "${right_panes[@]}"
    install_fvp_like_rebalance_hooks "${right_panes[@]}"
}

start_tmux()
{
    validate_tmux_name "${TMUX_SESSION}"
    validate_bool "QBOX_PERFORMANCE_PRESET" "${QBOX_PERFORMANCE_PRESET}"
    validate_bool "LEGACY_FILE_BACKED_SRAM" "${LEGACY_FILE_BACKED_SRAM}"
    validate_bool "RANGE_LIMITED_FLASH_DMI" "${RANGE_LIMITED_FLASH_DMI}"
    validate_bool "CC3XX_STATS" "${CC3XX_STATS}"
    validate_bool "CC3XX_STATUS_READ_FASTPATH" "${CC3XX_STATUS_READ_FASTPATH}"
    validate_bool "CC3XX_QEMU_NATIVE_BACKEND" "${CC3XX_QEMU_NATIVE_BACKEND}"
    validate_bool "CC3XX_LOCAL_MMIO_FASTPATH" "${CC3XX_LOCAL_MMIO_FASTPATH}"
    validate_bool "SKIP_BUILD" "${SKIP_BUILD}"
    validate_bool "KEEP_RUNNING_AFTER_PASS" "${KEEP_RUNNING_AFTER_PASS}"
    if [[ -n "${STATS_INTERVAL}" ]]; then
        "${PYTHON_BIN}" -c 'import math, sys; value = float(sys.argv[1]); sys.exit(0 if math.isfinite(value) and value > 0 else 1)' "${STATS_INTERVAL}" 2>/dev/null ||
            die "--stats-interval must be a finite positive number: ${STATS_INTERVAL}"
        MONITOR=1
    fi
    validate_bool "MONITOR" "${MONITOR}"
    [[ "${MONITOR_PORT}" =~ ^[0-9]+$ ]] &&
        ((MONITOR_PORT >= 1 && MONITOR_PORT <= 65535)) ||
        die "--monitor-port must be in range 1..65535: ${MONITOR_PORT}"
    validate_bool "TMUX_UART_INPUT_FIFOS" "${TMUX_UART_INPUT_FIFOS}"
    validate_bool "MULTI_SESSION" "${MULTI_SESSION}"
    validate_tmux_layout "${TMUX_LAYOUT}"
    if [[ -n "${DEBUG_COMPONENT}" ]]; then
        [[ -n "${DEBUG_TARGET}" ]] || die "--debug-component requires --debug-target"
        [[ -n "${DEBUG_ENDPOINT}" ]] || die "--debug-component requires --debug-endpoint"
        [[ -n "${DEBUG_MANIFEST}" ]] || die "--debug-component requires --debug-manifest"
        [[ "${TMUX_LAYOUT}" == "fvp-like" ]] ||
            die "--debug-component requires --tmux-layout fvp-like"
    fi
    if [[ -n "${DEBUG_WAIT_LOG}" || -n "${DEBUG_WAIT_MARKER}" ]]; then
        [[ -n "${DEBUG_WAIT_LOG}" && -n "${DEBUG_WAIT_MARKER}" ]] ||
            die "--debug-wait-log and --debug-wait-marker must be used together"
        [[ -n "${DEBUG_COMPONENT}" ]] ||
            die "--debug-wait-log requires --debug-component"
    fi
    require_command "${TMUX_BIN}"
    require_command "${PYTHON_BIN}"

    [[ -f "${QBOX_CONF}" ]] || die "QBox config not found: ${QBOX_CONF}"
    if [[ "${SIL_KIT}" == "1" ]]; then
        [[ -n "${TC397_QEMU}" ]] || die "--sil-kit requires --tc397-qemu and --tc397-firmware"
        [[ -z "${SIL_KIT_REGISTRY}" || "${SIL_KIT_REGISTRY}" == silkit://* ]] ||
            die "--sil-kit-registry must be a silkit:// URI"
        local -a silkit_resolve_args=()
        (( ! DRY_RUN )) || silkit_resolve_args+=(--dry-run)
        [[ -z "${SIL_KIT_REGISTRY}" ]] || silkit_resolve_args+=(--external-registry)
        local silkit_assignments
        silkit_assignments="$("${PYTHON_BIN}" "${ROOT_DIR}/scripts/run/qbox_silkit.py" "${silkit_resolve_args[@]}")" ||
            die "SIL Kit provider unavailable; run ./yocto_build.sh --bsp"
        eval "${silkit_assignments}"
    elif [[ -n "${SIL_KIT_REGISTRY}" || "${SIL_KIT_ALLOW_ACTUATION}" == "1" || "${SIL_KIT_ECHO_FIXTURE}" == "1" ]]; then
        die "SIL Kit options require --sil-kit"
    fi
    [[ "${VMCU_LINK}" == uart || "${VMCU_LINK}" == spi ]] || die "--vmcu-link must be uart or spi"
    [[ "${VMCU_LINK}" != spi || -n "${TC397_QEMU}" ]] || die "--vmcu-link spi requires --tc397-qemu"
    if [[ -n "${TC397_QEMU}" || -n "${TC397_FIRMWARE}" ]]; then
        [[ -n "${TC397_QEMU}" && -n "${TC397_FIRMWARE}" ]] ||
            die "--tc397-qemu and --tc397-firmware must be used together"
        [[ -z "${QBOX_APOLLO_VMCU_UART_ENDPOINT:-}" ]] ||
            die "TC397 companion conflicts with an external QBOX_APOLLO_VMCU_UART_ENDPOINT"
        TC397_QEMU="$(abspath "${TC397_QEMU}")"
        TC397_FIRMWARE="$(abspath "${TC397_FIRMWARE}")"
        ((DRY_RUN)) || [[ -x "${TC397_QEMU}" && -f "${TC397_FIRMWARE}" ]] ||
            die "TC397 executable or firmware missing; build the minimal model/firmware first"
    fi
    ((DRY_RUN)) || [[ -d "${ARTIFACT_ROOT}" ]] ||
        die "QBox input directory not found: ${ARTIFACT_ROOT}"

    ROOT_DIR="$(abspath "${ROOT_DIR}")"
    SCRIPT_PATH="$(abspath "${SCRIPT_PATH}")"
    OUT_DIR="$(abspath "${OUT_DIR}")"
    ARTIFACT_ROOT="$(abspath "${ARTIFACT_ROOT}")"
    QBOX_CORE_DIR="$(abspath "${QBOX_CORE_DIR}")"
    QBOX_PLATFORM_DIR="$(abspath "${QBOX_PLATFORM_DIR}")"
    if [[ -z "${QBOX_PLATFORM_BUILD_DIR}" ]]; then
        if [[ -n "${QBOX_BUILD_DIR}" ]]; then
            QBOX_PLATFORM_BUILD_DIR="${QBOX_BUILD_DIR}"
        else
            QBOX_PLATFORM_BUILD_DIR="${ARTIFACT_ROOT}/work/qbox-platform"
        fi
    fi
    QBOX_PLATFORM_BUILD_DIR="$(abspath "${QBOX_PLATFORM_BUILD_DIR}")"
    QBOX_BUILD_DIR="${QBOX_PLATFORM_BUILD_DIR}"
    QBOX_CONF="$(abspath "${QBOX_CONF}")"
    if [[ -n "${DEBUG_COMPONENT}" ]]; then
        DEBUG_MANIFEST="$(abspath "${DEBUG_MANIFEST}")"
        ((DRY_RUN)) || [[ -f "${DEBUG_MANIFEST}" ]] ||
            die "debug manifest not found: ${DEBUG_MANIFEST}"
        if [[ -n "${DEBUG_WAIT_LOG}" ]]; then
            DEBUG_WAIT_LOG="$(abspath "${DEBUG_WAIT_LOG}")"
        fi
    fi
    mkdir -p "${OUT_DIR}"

    local runner_args_file="${OUT_DIR}/extra-runner-args.txt"
    : >"${runner_args_file}"
    local arg
    local xen_domains=0
    for arg in "${EXTRA_RUNNER_ARGS[@]}"; do
        printf '%s\n' "${arg}" >>"${runner_args_file}"
        if [[ "${arg}" == --xen-domains ]]; then xen_domains=1; fi
    done
    RUNNER_ARGS_FILE="${runner_args_file}"

    prepare_log_files

    if ((DRY_RUN)); then
        print_dry_run
        return 0
    fi

    if [[ "${MULTI_SESSION}" == "0" ]]; then
        stop_existing_sessions
    fi
    if tmux_cmd has-session -t "${TMUX_SESSION}" 2>/dev/null; then
        die "tmux session already exists: ${TMUX_SESSION}"
    fi

    local supervisor_body
    supervisor_body=$(
        printf 'cd %q || exit 1; ' "${ROOT_DIR}"
        # The tmux server may have inherited a different session's endpoint.
        if [[ -n "${QBOX_APOLLO_VMCU_UART_ENDPOINT:-}" ]]; then
            printf 'export QBOX_APOLLO_VMCU_UART_ENDPOINT=%q; ' "${QBOX_APOLLO_VMCU_UART_ENDPOINT}"
        else
            printf 'unset QBOX_APOLLO_VMCU_UART_ENDPOINT; '
        fi
        printf 'ROOT_DIR=%q SCRIPT_PATH=%q PYTHON_BIN=%q QBOX_CONF=%q ' \
            "${ROOT_DIR}" "${SCRIPT_PATH}" "${PYTHON_BIN}" "${QBOX_CONF}"
        printf 'TC397_QEMU=%q TC397_FIRMWARE=%q ' "${TC397_QEMU}" "${TC397_FIRMWARE}"
        printf 'VMCU_LINK=%q ' "${VMCU_LINK}"
        printf 'QBOX_TC397_LIBRARY_PATH=%q ' "${QBOX_TC397_LIBRARY_PATH:-}"
        printf 'SIL_KIT=%q SIL_KIT_REGISTRY=%q SIL_KIT_ALLOW_ACTUATION=%q SIL_KIT_ECHO_FIXTURE=%q ' \
            "${SIL_KIT}" "${SIL_KIT_REGISTRY}" "${SIL_KIT_ALLOW_ACTUATION}" "${SIL_KIT_ECHO_FIXTURE}"
        printf 'QBOX_SILKIT_BINARY=%q QBOX_SILKIT_REGISTRY_BINARY=%q QBOX_SILKIT_LIBRARY_PATH=%q ' \
            "${QBOX_SILKIT_BINARY:-}" "${QBOX_SILKIT_REGISTRY_BINARY:-}" "${QBOX_SILKIT_LIBRARY_PATH:-}"
        printf 'QBOX_MANAGED_SESSION=1 QBOX_SESSION_OWNER_UID=%q ' \
            "${CURRENT_UID}"
        printf 'QBOX_SESSION_OUT_DIR=%q ' "${OUT_DIR}"
        printf 'QBOX_CORE_DIR=%q QBOX_PLATFORM_DIR=%q QBOX_PLATFORM_BUILD_DIR=%q ' \
            "${QBOX_CORE_DIR}" "${QBOX_PLATFORM_DIR}" "${QBOX_PLATFORM_BUILD_DIR}"
        printf 'ARTIFACT_ROOT=%q QBOX_BUILD_DIR=%q OUT_DIR=%q TIMEOUT=%q JOBS=%q ' \
            "${ARTIFACT_ROOT}" "${QBOX_BUILD_DIR}" "${OUT_DIR}" "${TIMEOUT}" "${JOBS}"
        printf 'PRIMARY_LOGIN_PROMPT=%q PRIMARY_SHELL_MARKER=%q PRIMARY_SHELL_PROMPT_RE=%q ' \
            "${PRIMARY_LOGIN_PROMPT}" "${PRIMARY_SHELL_MARKER}" "${PRIMARY_SHELL_PROMPT_RE}"
        if [[ "${TMUX_UART_INPUT_FIFOS}" == "1" ]]; then
            printf 'QBOX_RDASPEN_UART_READ_FILE=%q ' \
                "$(uart_fifo_for_domain rse)"
            printf 'QBOX_APOLLO_FULL_SI_CL0_UART_READ_FILE=%q ' \
                "$(uart_fifo_for_domain safety_island_cl0)"
            printf 'QBOX_APOLLO_FULL_SI_CL1_UART_READ_FILE=%q ' \
                "$(uart_fifo_for_domain safety_island_cl1)"
            printf 'QBOX_RDASPEN_SECURE_UART_READ_FILE=%q ' \
                "$(uart_fifo_for_domain secure_console)"
            printf 'QBOX_RDASPEN_PRIMARY_UART_READ_FILE=%q ' \
                "$(uart_fifo_for_domain primary_console)"
        fi
        printf 'ROOTFS_BOOTARGS_PROFILE=%q ' "${ROOTFS_BOOTARGS_PROFILE}"
        printf 'QBOX_PERFORMANCE_PRESET=%q ' "${QBOX_PERFORMANCE_PRESET}"
        printf 'LEGACY_FILE_BACKED_SRAM=%q ' "${LEGACY_FILE_BACKED_SRAM}"
        printf 'RANGE_LIMITED_FLASH_DMI=%q CC3XX_STATS=%q ' \
            "${RANGE_LIMITED_FLASH_DMI}" "${CC3XX_STATS}"
        printf 'CC3XX_STATS_INTERVAL=%q CC3XX_STATUS_READ_FASTPATH=%q ' \
            "${CC3XX_STATS_INTERVAL}" "${CC3XX_STATUS_READ_FASTPATH}"
        printf 'CC3XX_QEMU_NATIVE_BACKEND=%q ' "${CC3XX_QEMU_NATIVE_BACKEND}"
        printf 'CC3XX_LOCAL_MMIO_FASTPATH=%q ' "${CC3XX_LOCAL_MMIO_FASTPATH}"
        if [[ -n "${NETDEV}" ]]; then
            printf 'NETDEV=%q QBOX_APOLLO_NETDEV=%q ' \
                "${NETDEV}" "${NETDEV}"
        fi
        for ufs_var in QBOX_APOLLO_UFS_FACTORY QBOX_APOLLO_UFS_BOOT0 QBOX_APOLLO_UFS_BOOT1 QBOX_APOLLO_UFS_RPMB QBOX_APOLLO_UFS_BOOT_LUN QBOX_APOLLO_VIRTIO_DIR; do
            if [[ -n "${!ufs_var:-}" ]]; then
                printf '%s=%q ' "$ufs_var" "${!ufs_var}"
            fi
        done
        if [[ -n "${QBOX_APOLLO_NUM_CPUS:-}" ]]; then
            printf 'QBOX_APOLLO_NUM_CPUS=%q ' "${QBOX_APOLLO_NUM_CPUS}"
        fi
        if [[ -n "${LD_LIBRARY_PATH:-}" ]]; then
            printf 'LD_LIBRARY_PATH=%q ' "${LD_LIBRARY_PATH}"
        fi
        if [[ -n "${QBOX_HOST_GDB_EXEC:-}" ]]; then
            printf 'QBOX_HOST_GDB_EXEC=%q ' "${QBOX_HOST_GDB_EXEC}"
        fi
        if [[ -n "${QBOX_HOST_GDBSERVER_ENDPOINT:-}" ]]; then
            printf 'QBOX_HOST_GDBSERVER_ENDPOINT=%q ' \
                "${QBOX_HOST_GDBSERVER_ENDPOINT}"
        fi
        printf 'SKIP_BUILD=%q ' "${SKIP_BUILD}"
        printf 'KEEP_RUNNING_AFTER_PASS=%q ' "${KEEP_RUNNING_AFTER_PASS}"
        printf 'STATS_INTERVAL=%q ' "${STATS_INTERVAL}"
        printf 'MONITOR=%q MONITOR_PORT=%q ' "${MONITOR}" "${MONITOR_PORT}"
        printf 'TMUX_LAYOUT=%q TMUX_UART_INPUT_FIFOS=%q ' \
            "${TMUX_LAYOUT}" "${TMUX_UART_INPUT_FIFOS}"
        printf 'RUNNER_ARGS_FILE=%q exec %q --supervise' \
            "${RUNNER_ARGS_FILE}" "${SCRIPT_PATH}"
    )

    local -a new_session_size_args=()
    detect_tmux_window_size_args new_session_size_args

    local stop_body
    stop_body=$(
        printf 'OUT_DIR=%q TMUX_BIN=%q exec %q --stop-session %q' \
            "${OUT_DIR}" "${TMUX_BIN}" "${SCRIPT_PATH}" "${TMUX_SESSION}"
    )

    if [[ "${TMUX_LAYOUT}" == "fvp-like" ]]; then
        local platform_pane_body
        local platform_pane_id
        platform_pane_body="$(log_pane_body platform qbox-platform.log "QBox platform stdout")"
        platform_pane_id="$(
            tmux_cmd new-session -d "${new_session_size_args[@]}" -P -F '#{pane_id}' \
                -s "${TMUX_SESSION}" -n qbox bash -lc "${platform_pane_body}"
        )"
        mark_managed_session
        tmux_cmd set-option -t "${TMUX_SESSION}" mouse on
        tmux_cmd set-window-option -t "${TMUX_SESSION}:qbox" pane-border-status top
        tmux_cmd set-window-option -t "${TMUX_SESSION}:qbox" pane-border-format '#{pane_index}: #{pane_title}'
        tmux_cmd select-pane -t "${platform_pane_id}" -T platform
        tmux_cmd bind-key -n F12 run-shell -b "${stop_body}"
        start_fvp_like_log_panes "${platform_pane_id}"
        tmux_cmd run-shell -b "${supervisor_body}"
        if [[ -n "${DEBUG_COMPONENT}" ]]; then
            tmux_cmd select-pane -t "${START_INTERACTIVE_PANE_ID}"
            tmux_cmd resize-pane -Z -t "${START_INTERACTIVE_PANE_ID}"
        else
            tmux_cmd select-pane -t "${platform_pane_id}"
        fi
    else
        local runner_pane_id
        runner_pane_id="$(tmux_cmd new-session -d "${new_session_size_args[@]}" -P -F '#{pane_id}' -s "${TMUX_SESSION}" -n qbox bash -lc "${supervisor_body}")"
        mark_managed_session
        tmux_cmd set-option -t "${TMUX_SESSION}" mouse on
        tmux_cmd set-window-option -t "${TMUX_SESSION}:qbox" pane-border-status top
        tmux_cmd set-window-option -t "${TMUX_SESSION}:qbox" pane-border-format '#{pane_index}: #{pane_title}'
        tmux_cmd select-pane -t "${runner_pane_id}" -T qbox-runner
        tmux_cmd bind-key -n F12 run-shell -b "${stop_body}"
        start_tiled_log_panes
        tmux_cmd select-pane -t "${runner_pane_id}"
        tmux_cmd select-layout -t "${TMUX_SESSION}:qbox" tiled >/dev/null
    fi

    if ((xen_domains)); then
        start_xen_window
        if [[ -z "${DEBUG_COMPONENT}" ]]; then
            tmux_cmd select-window -t "${TMUX_SESSION}:xen"
        fi
    fi

    printf 'started tmux session: %s\n' "${TMUX_SESSION}"
    printf 'logs: %s\n' "${OUT_DIR}"
    if [[ "${MONITOR}" == "1" ]]; then
        printf 'monitor dashboard: http://127.0.0.1:%s/\n' "${MONITOR_PORT}"
    fi
    printf 'attach command: %s attach-session -t %s\n' "${TMUX_BIN}" "${TMUX_SESSION}"
    printf 'F12 stops this run and kills the session.\n'

    if ((NO_ATTACH)); then
        return 0
    fi

    if [[ -n "${TMUX:-}" ]]; then
        tmux_cmd switch-client -t "${TMUX_SESSION}"
    else
        tmux_cmd attach-session -t "${TMUX_SESSION}"
    fi
}

case "${1:-}" in
    -h|--help)
        usage
        exit 0
        ;;
esac

reject_removed_environment_overrides

if [[ "${1:-}" == "--supervise" ]]; then
    supervise_run
    exit $?
fi

if [[ "${1:-}" == "--tail-log" ]]; then
    shift
    tail_log "$@"
    exit $?
fi

if [[ "${1:-}" == "--uart-console" ]]; then
    shift
    interactive_uart_console "$@"
    exit $?
fi

if [[ "${1:-}" == "--stop-session" ]]; then
    shift
    stop_session "$@"
    exit $?
fi

if [[ "${1:-}" == "--stop-existing-sessions" ]]; then
    stop_existing_sessions
    exit 0
fi

if [[ "${1:-}" == "--rebalance-fvp-like-log-panes" ]]; then
    shift
    rebalance_fvp_like_log_panes "$@"
    exit 0
fi

EXTRA_RUNNER_ARGS=()
while (($# > 0)); do
    case "$1" in
        --sil-kit)
            SIL_KIT=1
            shift
            ;;
        --sil-kit-registry)
            (($# >= 2)) || die "--sil-kit-registry requires a value"
            SIL_KIT_REGISTRY="$2"
            shift 2
            ;;
        --sil-kit-allow-actuation)
            SIL_KIT_ALLOW_ACTUATION=1
            shift
            ;;
        --sil-kit-echo-fixture)
            SIL_KIT_ECHO_FIXTURE=1
            shift
            ;;
        --vmcu-link)
            (($# >= 2)) || die "--vmcu-link requires uart or spi"
            VMCU_LINK="$2"
            shift 2
            ;;
        --tc397-qemu)
            (($# >= 2)) || die "--tc397-qemu requires a value"
            TC397_QEMU="$2"
            shift 2
            ;;
        --tc397-firmware)
            (($# >= 2)) || die "--tc397-firmware requires a value"
            TC397_FIRMWARE="$2"
            shift 2
            ;;
        --session)
            (($# >= 2)) || die "--session requires a value"
            TMUX_SESSION="$2"
            shift 2
            ;;
        --out-dir)
            (($# >= 2)) || die "--out-dir requires a value"
            OUT_DIR="$2"
            shift 2
            ;;
        --artifact-root)
            (($# >= 2)) || die "--artifact-root requires a value"
            ARTIFACT_ROOT="$2"
            shift 2
            ;;
        --qbox-build-dir)
            (($# >= 2)) || die "--qbox-build-dir requires a value"
            QBOX_BUILD_DIR="$2"
            QBOX_PLATFORM_BUILD_DIR="${QBOX_BUILD_DIR}"
            shift 2
            ;;
        --conf)
            (($# >= 2)) || die "--conf requires a value"
            QBOX_CONF="$2"
            shift 2
            ;;
        --timeout)
            (($# >= 2)) || die "--timeout requires a value"
            TIMEOUT="$2"
            shift 2
            ;;
        --jobs)
            (($# >= 2)) || die "--jobs requires a value"
            JOBS="$2"
            shift 2
            ;;
        --build)
            SKIP_BUILD=0
            shift
            ;;
        --skip-build)
            SKIP_BUILD=1
            shift
            ;;
        --keep-running-after-pass)
            KEEP_RUNNING_AFTER_PASS=1
            shift
            ;;
        --exit-after-pass)
            KEEP_RUNNING_AFTER_PASS=0
            shift
            ;;
        --stats)
            STATS_INTERVAL="${STATS_INTERVAL:-5}"
            shift
            ;;
        --stats-interval)
            [[ $# -ge 2 ]] || die "--stats-interval requires a value"
            STATS_INTERVAL="$2"
            [[ -n "${STATS_INTERVAL}" ]] || die "--stats-interval requires a value"
            shift 2
            ;;
        --stats-interval=*)
            STATS_INTERVAL="${1#*=}"
            [[ -n "${STATS_INTERVAL}" ]] || die "--stats-interval requires a value"
            shift
            ;;
        --monitor)
            MONITOR=1
            shift
            ;;
        --monitor-port)
            (($# >= 2)) || die "--monitor-port requires a value"
            MONITOR=1
            MONITOR_PORT="$2"
            shift 2
            ;;
        --rootfs-bootargs-profile)
            (($# >= 2)) || die "--rootfs-bootargs-profile requires a value"
            ROOTFS_BOOTARGS_PROFILE="$2"
            shift 2
            ;;
        --primary-login-prompt)
            (($# >= 2)) || die "--primary-login-prompt requires a value"
            PRIMARY_LOGIN_PROMPT="$2"
            shift 2
            ;;
        --primary-shell-marker)
            (($# >= 2)) || die "--primary-shell-marker requires a value"
            PRIMARY_SHELL_MARKER="$2"
            shift 2
            ;;
        --primary-shell-prompt-re)
            (($# >= 2)) || die "--primary-shell-prompt-re requires a value"
            PRIMARY_SHELL_PROMPT_RE="$2"
            shift 2
            ;;
        --rse-cpu-mode|--rse-cpu-mode=*)
            reject_removed_option "rse-cpu-mode"
            ;;
        --qbox-performance-preset)
            QBOX_PERFORMANCE_PRESET=1
            shift
            ;;
        --no-qbox-performance-preset)
            QBOX_PERFORMANCE_PRESET=0
            shift
            ;;
        --legacy-file-backed-sram)
            LEGACY_FILE_BACKED_SRAM=1
            shift
            ;;
        --range-limited-flash-dmi)
            RANGE_LIMITED_FLASH_DMI=1
            shift
            ;;
        --no-range-limited-flash-dmi)
            RANGE_LIMITED_FLASH_DMI=0
            shift
            ;;
        --cc3xx-stats)
            CC3XX_STATS=1
            shift
            ;;
        --cc3xx-stats-interval)
            (($# >= 2)) || die "--cc3xx-stats-interval requires a value"
            CC3XX_STATS_INTERVAL="$2"
            shift 2
            ;;
        --cc3xx-status-read-fastpath)
            CC3XX_STATUS_READ_FASTPATH=1
            shift
            ;;
        --cc3xx-qemu-native-backend)
            CC3XX_QEMU_NATIVE_BACKEND=1
            shift
            ;;
        --cc3xx-local-mmio-fastpath)
            CC3XX_LOCAL_MMIO_FASTPATH=1
            shift
            ;;
        --remotepass-dmi-cache|--remotepass-dmi-cache=*)
            reject_removed_option "remotepass-dmi-cache"
            ;;
        --netdev)
            (($# >= 2)) || die "--netdev requires a value"
            NETDEV="$2"
            shift 2
            ;;
        --tmux-layout)
            (($# >= 2)) || die "--tmux-layout requires a value"
            TMUX_LAYOUT="$2"
            shift 2
            ;;
        --debug-target)
            (($# >= 2)) || die "--debug-target requires a value"
            DEBUG_TARGET="$2"
            shift 2
            ;;
        --debug-component)
            (($# >= 2)) || die "--debug-component requires a value"
            DEBUG_COMPONENT="$2"
            shift 2
            ;;
        --debug-endpoint)
            (($# >= 2)) || die "--debug-endpoint requires a value"
            DEBUG_ENDPOINT="$2"
            shift 2
            ;;
        --debug-manifest)
            (($# >= 2)) || die "--debug-manifest requires a value"
            DEBUG_MANIFEST="$2"
            shift 2
            ;;
        --debug-wait-log)
            (($# >= 2)) || die "--debug-wait-log requires a value"
            DEBUG_WAIT_LOG="$2"
            shift 2
            ;;
        --debug-wait-marker)
            (($# >= 2)) || die "--debug-wait-marker requires a value"
            DEBUG_WAIT_MARKER="$2"
            shift 2
            ;;
        --no-attach)
            NO_ATTACH=1
            shift
            ;;
        --multi-session)
            MULTI_SESSION=1
            shift
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        --)
            shift
            EXTRA_RUNNER_ARGS=("$@")
            break
            ;;
        *)
            die "unknown argument: $1"
            ;;
    esac
done

start_tmux
