#!/usr/bin/env bash
#
# SPDX-License-Identifier: MIT
#

set -euo pipefail

WORKSPACE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OE_CORE_DIR="${WORKSPACE_DIR}/layers/openembedded-core"

BUILD_DIR="${BUILD_DIR:-}"
TEMPLATECONF="${TEMPLATECONF:-}"

DEFAULT_APOLLO_MACHINE="apollo-qvp"
APOLLO_MACHINE="${MACHINE:-${DEFAULT_APOLLO_MACHINE}}"
DRY_RUN=0
KEEP_CONF=0
BSP_ONLY=0
XEN_PROFILE=0
FIRMWARE_ONLY=0
GEM5_ONLY=0
GEM5_ZEPHYR=0
BITBAKE_TASK=""
REQUESTED_TARGETS=()

usage() {
    cat <<'EOF'
Usage: ./yocto_build.sh [options] [target ...]

Build the Apollo Yocto product and BSP validation images.

Options:
  --machine apollo-fvp|apollo-qvp
                          Select the Apollo Yocto machine.
  --bsp                   Build only nexios-bsp-initramfs.
  --xen                   Select the four-core Xen QVP profile and EFI image.
  --firmware-only         Build Apollo firmware and QBox runtime providers.
  --gem5                  Build nexios-gem5-initramfs and gem5 artifacts.
  --gem5-zephyr           Build standalone SI CL1 Zephyr and gem5.
  -c TASK                 Run a BitBake task for the explicit targets.
  --keep-conf             Preserve the existing BUILD_DIR/conf directory.
  --dry-run               Print the BitBake command without running it.
  -h, --help              Show this help.

Environment:
  MACHINE=apollo-fvp|apollo-qvp
                          Select the Apollo Yocto machine.
  BUILD_DIR=PATH          Select the Yocto build directory (default: build).
  FVP_CSS_ZENA_CFG2=PATH  Select the installed Cfg2 FVP executable.
EOF
}

normalize_machine() {
    local machine="$1"

    case "${machine}" in
        apollo-fvp|apollo-qvp)
            echo "${machine}"
            ;;
        *)
            echo "error: invalid-machine '${machine}' (expected apollo-fvp or apollo-qvp)" >&2
            exit 2
            ;;
    esac
}

while (($#)); do
    case "$1" in
        -h|--help)
            usage
            exit 0
            ;;
        --machine)
            [[ $# -ge 2 ]] || {
                echo "error: --machine requires apollo-fvp or apollo-qvp" >&2
                exit 2
            }
            APOLLO_MACHINE="$2"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --xen)
            XEN_PROFILE=1
            shift
            ;;
        --firmware-only)
            FIRMWARE_ONLY=1
            KEEP_CONF=1
            shift
            ;;
        --bsp)
            BSP_ONLY=1
            shift
            ;;
        --gem5)
            GEM5_ONLY=1
            shift
            ;;
        --gem5-zephyr)
            GEM5_ZEPHYR=1
            shift
            ;;
        -c)
            [[ $# -ge 2 ]] || {
                echo "error: -c requires a BitBake task" >&2
                exit 2
            }
            [[ -z "${BITBAKE_TASK}" ]] || {
                echo "error: -c may be specified only once" >&2
                exit 2
            }
            BITBAKE_TASK="$2"
            shift 2
            ;;
        --keep-conf)
            KEEP_CONF=1
            shift
            ;;
        -*)
            echo "error: unknown option: $1" >&2
            usage >&2
            exit 2
            ;;
        *)
            REQUESTED_TARGETS+=("$1")
            shift
            ;;
    esac
done

APOLLO_MACHINE="$(normalize_machine "${APOLLO_MACHINE}")"
if [[ "${XEN_PROFILE}" == "1" ]]; then
    if [[ "${APOLLO_MACHINE}" != "apollo-qvp" || "${BSP_ONLY}${FIRMWARE_ONLY}${GEM5_ONLY}${GEM5_ZEPHYR}" != "0000" ]]; then
        echo "error: --xen requires apollo-qvp and its own image profile" >&2
        exit 2
    fi
    BUILD_DIR="${BUILD_DIR:-${WORKSPACE_DIR}/build-apollo-qvp-xen}"
    TEMPLATECONF="${TEMPLATECONF:-${WORKSPACE_DIR}/hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/templates/apollo-qvp-xen}"
    KEEP_CONF=1
fi
if [[ "$FIRMWARE_ONLY" == 1 && ( "$BSP_ONLY" == 1 || "$GEM5_ONLY" == 1 || "$GEM5_ZEPHYR" == 1 || ${#REQUESTED_TARGETS[@]} -gt 0 || -n "$BITBAKE_TASK" || "$APOLLO_MACHINE" != apollo-qvp ) ]]; then
    echo "error: --firmware-only requires apollo-qvp and no other targets/selectors" >&2
    exit 2
fi


if [[ "${GEM5_ZEPHYR}" == "1" && ( "${GEM5_ONLY}" == "1" || "${BSP_ONLY}" == "1" || ${#REQUESTED_TARGETS[@]} -gt 0 || "${APOLLO_MACHINE}" != "apollo-qvp" ) ]]; then
    echo "error: --gem5-zephyr requires apollo-qvp and cannot be combined with other image selectors or explicit targets" >&2
    exit 2
fi

if [[ "${GEM5_ONLY}" == "1" && ( "${BSP_ONLY}" == "1" || ${#REQUESTED_TARGETS[@]} -gt 0 || "${APOLLO_MACHINE}" != "apollo-qvp" ) ]]; then
    echo "error: --gem5 requires apollo-qvp and cannot be combined with --bsp or explicit targets" >&2
    exit 2
fi

if [[ -n "${BITBAKE_TASK}" && ${#REQUESTED_TARGETS[@]} -eq 0 ]]; then
    echo "error: -c requires at least one explicit target" >&2
    exit 2
elif [[ "${BSP_ONLY}" == "1" && ${#REQUESTED_TARGETS[@]} -gt 0 ]]; then
    echo "error: --bsp cannot be combined with explicit targets" >&2
    exit 2
elif [[ -n "${BITBAKE_TASK}" || ${#REQUESTED_TARGETS[@]} -gt 0 ]]; then
    KEEP_CONF=1
fi

if [[ -z "${BUILD_DIR}" ]]; then
    BUILD_DIR="${WORKSPACE_DIR}/build"
fi

if [[ -z "${TEMPLATECONF}" ]]; then
    TEMPLATECONF="${WORKSPACE_DIR}/hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/templates/${APOLLO_MACHINE}"
fi

host_cpus() {
    if [[ -n "${APOLLO_HOST_CPUS:-}" ]]; then
        printf '%s\n' "${APOLLO_HOST_CPUS}"
        return 0
    fi
    nproc 2>/dev/null || getconf _NPROCESSORS_ONLN 2>/dev/null || echo 1
}

host_mem_mib() {
    local meminfo="${APOLLO_MEMINFO_PATH:-/proc/meminfo}"
    awk '/^MemTotal:/ { print int($2 / 1024); exit }' "${meminfo}" 2>/dev/null || echo 0
}

auto_build_threads() {
    local cpus mem_mib

    cpus="$(host_cpus)"
    if [[ ! "${cpus}" =~ ^[1-9][0-9]*$ ]]; then
        cpus=1
    fi
    mem_mib="$(host_mem_mib)"
    if [[ ! "${mem_mib}" =~ ^[0-9]+$ ]]; then
        mem_mib=0
    fi

    if [[ "${mem_mib}" -gt 16384 ]]; then
        echo "${cpus}"
    else
        echo 6
    fi
}

deactivate_virtualenv() {
    local virtualenv_bin="${VIRTUAL_ENV:-}"
    local path_entry
    local -a clean_path=() path_entries=()

    [[ -n "${virtualenv_bin}" ]] || return 0
    virtualenv_bin="${virtualenv_bin%/}/bin"
    IFS=: read -r -a path_entries <<<"${PATH}"
    for path_entry in "${path_entries[@]}"; do
        [[ "${path_entry}" == "${virtualenv_bin}" ]] || clean_path+=("${path_entry}")
    done
    PATH="$(IFS=:; printf '%s' "${clean_path[*]}")"
    unset VIRTUAL_ENV
    export PATH
    hash -r
}

if [[ ! -f "${OE_CORE_DIR}/oe-init-build-env" ]]; then
    echo "error: missing ${OE_CORE_DIR}/oe-init-build-env" >&2
    exit 1
fi

if [[ ! -d "${TEMPLATECONF}" ]]; then
    echo "error: missing TEMPLATECONF directory: ${TEMPLATECONF}" >&2
    exit 1
fi

if [[ "${KEEP_CONF}" == 1 && -f "${BUILD_DIR}/conf/bblayers.conf" ]] &&
    grep -Eq '^[^#]*layers/poky/' "${BUILD_DIR}/conf/bblayers.conf"; then
    echo "error: ${BUILD_DIR}/conf/bblayers.conf still uses the Walnascar Poky layout. Set BUILD_DIR to a fresh directory or migrate the preserved configuration." >&2
    exit 2
fi

export TEMPLATECONF
export MACHINE="${APOLLO_MACHINE}"
export BB_ENV_PASSTHROUGH_ADDITIONS="${BB_ENV_PASSTHROUGH_ADDITIONS:-} FVP_CSS_ZENA_CFG1 FVP_CSS_ZENA_CFG2 FVP_CSS_ZENA_CFG4"
deactivate_virtualenv
python3 "${WORKSPACE_DIR}/scripts/setup/prepare_wrynose_layers.py"

if [[ "${KEEP_CONF}" == "1" ]]; then
    echo "notice: preserving existing configuration in ${BUILD_DIR}/conf" >&2
else
    echo "notice: removing ${BUILD_DIR}/conf and recreating it from TEMPLATECONF" >&2
    rm -rf -- "${BUILD_DIR}/conf"
fi

set +u
# shellcheck source=/dev/null
source "${OE_CORE_DIR}/oe-init-build-env" "${BUILD_DIR}"
set -u

active_template="$(cat conf/templateconf.cfg 2>/dev/null || true)"
if [[ "${XEN_PROFILE}" == 1 && "${active_template##*/}" != "apollo-qvp-xen" ]]; then
    echo "error: --xen needs a build directory initialized with the apollo-qvp-xen template" >&2
    exit 2
fi
if [[ "${active_template##*/}" == "apollo-qvp-xen" && "${DRY_RUN}" == 0 && ! -e xen-dev-keys/recovery.pem ]]; then
    # One development trust anchor per build; a configured signing key takes precedence in BitBake.
    (
        umask 077
        key_dir="${PWD}/xen-dev-keys"
        mkdir -p "${key_dir}"
        candidate="$(mktemp "${key_dir}/recovery.XXXXXXXX")"
        trap 'rm -f -- "${candidate}"' EXIT
        openssl genpkey -algorithm EC -pkeyopt ec_paramgen_curve:P-256 -out "${candidate}"
        ln -T "${candidate}" "${key_dir}/recovery.pem" || [[ -s "${key_dir}/recovery.pem" ]]
    )
fi

BITBAKE_ARGS=()
BITBAKE_TASK_ARGS=()
if ((${#REQUESTED_TARGETS[@]})); then
    BITBAKE_TARGETS=("${REQUESTED_TARGETS[@]}")
elif [[ "${XEN_PROFILE}" == "1" ]]; then
    BITBAKE_TARGETS=("apollo-qvp-xen-image")
elif [[ "$FIRMWARE_ONLY" == 1 ]]; then
    BITBAKE_TARGETS=("apollo-autosd-platform" "firmware-apollo-qvp" "efi-capsule-update-disk-image-apollo-qvp" "qbox-apollo-qvp-native" "zephyr-vmcu" "qemu-apollo-native" "vmcu-silkit-native")
elif [[ "${GEM5_ZEPHYR}" == "1" ]]; then
    BITBAKE_TARGETS=("gem5-native" "zephyr-si-cl1-bench" "zephyr-si-cl1-boot" "gem5-si-cl1-probes")
elif [[ "${GEM5_ONLY}" == "1" ]]; then
    BITBAKE_TARGETS=("nexios-gem5-initramfs")
elif [[ "${BSP_ONLY}" == "1" ]]; then
    BITBAKE_TARGETS=("nexios-bsp-initramfs")
else
    BITBAKE_TARGETS=("nexios-image")
fi
if [[ -n "${BITBAKE_TASK}" ]]; then
    BITBAKE_TASK_ARGS=(-c "${BITBAKE_TASK}")
fi

echo "notice: machine '${APOLLO_MACHINE}' uses shared build directory ${PWD}" >&2

if [[ "${APOLLO_AUTO_RESOURCE_LIMITS:-1}" != "0" ||
    -n "${APOLLO_BUILD_THREADS:-}" ||
    -n "${BB_NUMBER_THREADS:-}" ||
    -n "${BB_NUM_THREADS:-}" ||
    -n "${APOLLO_PARALLEL_MAKE:-}" ||
    -n "${PARALLEL_MAKE:-}" ]]; then
    AUTO_THREADS="$(auto_build_threads)"
    BUILD_THREADS="${APOLLO_BUILD_THREADS:-${BB_NUMBER_THREADS:-${BB_NUM_THREADS:-${AUTO_THREADS}}}}"
    PARALLEL_MAKE_VALUE="${APOLLO_PARALLEL_MAKE:-${PARALLEL_MAKE:--j${AUTO_THREADS}}}"
    RESOURCE_CONF="${PWD}/conf/apollo-bitbake-resources.conf"
    {
        echo "#"
        echo "# Generated by yocto_build.sh."
        echo "# Set APOLLO_AUTO_RESOURCE_LIMITS=0 to use BitBake defaults."
        echo "#"
        echo "BB_NUMBER_THREADS = \"${BUILD_THREADS}\""
        echo "PARALLEL_MAKE = \"${PARALLEL_MAKE_VALUE}\""
    } >"${RESOURCE_CONF}"
    BITBAKE_ARGS+=(-R "${RESOURCE_CONF}")
    echo "notice: using BitBake resource limits from ${RESOURCE_CONF}" >&2
    echo "notice: BB_NUMBER_THREADS=${BUILD_THREADS} PARALLEL_MAKE=${PARALLEL_MAKE_VALUE}" >&2
fi

if [[ "${DRY_RUN}" == "1" ]]; then
    printf 'MACHINE=%q bitbake' "${APOLLO_MACHINE}"
    printf ' %q' "${BITBAKE_ARGS[@]}" "${BITBAKE_TARGETS[@]}" \
        "${BITBAKE_TASK_ARGS[@]}"
    printf '\n'
    exit 0
fi

MACHINE="${APOLLO_MACHINE}" \
    bitbake "${BITBAKE_ARGS[@]}" "${BITBAKE_TARGETS[@]}" \
    "${BITBAKE_TASK_ARGS[@]}"
