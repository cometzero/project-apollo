#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Prepare the Xen 4.21 checkout before BitBake hashes EXTERNALSRC.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
source_dir=${1:-"$root/hsoc-stack/components/primary_compute/xen"}
if (( $# > 1 )) || [[ ! -e "$source_dir/.git" ]]; then
    echo "Usage: ${0##*/} [path-to-initialized-xen-checkout]" >&2
    exit 2
fi

cd -- "$source_dir"
base=06af9ef22996cecc2024a2e6523cec77a655581e
oe="$root/layers/meta-virtualization/recipes-extended/xen/files"
apollo="$root/hsoc-stack/yocto/meta-hsoc-auto-solutions/dynamic-layers/meta-virtualization/recipes-extended/xen/files"
series=(
    "$oe/0001-menuconfig-mconf-cfg-Allow-specification-of-ncurses-location.patch"
    "$oe/0001-python-pygrub-pass-DISTUTILS-xen-4.19.patch"
    "$apollo/0001-libxl_nocpuid-fix-build-error.patch"
    "$apollo/0001-tools-libxl-Fix-build-with-NOCPUID-and-json-c.patch"
    "$apollo/0001-arm-dom0less-delegate-boot-PIO-resources.patch"
    "$apollo/0002-apollo-device-model-silo-ioreq.patch"
    "$apollo/0003-apollo-device-model-reap-stale-ioreq.patch"
    "$apollo/0004-scmversion-recognize-gitfiles.patch"
    "$apollo/0005-arm-vpl011-prefix-selected-domain.patch"
)

# Fold overlapping patches in a private index so a conflict changes no files.
temp=$(mktemp -d)
trap 'rm -rf -- "$temp"' EXIT
(
    export GIT_INDEX_FILE="$temp/index"
    git read-tree "$base"
    for patch in "${series[@]}"; do
        git apply --cached --unidiff-zero --whitespace=nowarn "$patch"
    done
    git diff --cached --binary --no-ext-diff --no-textconv --no-color \
        --src-prefix=a/ --dst-prefix=b/ --unified=3 "$base" > "$temp/series.diff"
    git diff --cached --name-only -z "$base" > "$temp/paths"
)

# A forced submodule checkout restores tracked files but leaves new headers.
pending=()
while IFS= read -r -d '' path; do
    if ! git apply --reverse --check --include="$path" "$temp/series.diff" 2>/dev/null; then
        pending+=(--include="$path")
    fi
done < "$temp/paths"
if (( ${#pending[@]} )); then
    git apply --whitespace=nowarn "${pending[@]}" "$temp/series.diff"
    echo "Applied ${#series[@]} patches in $PWD"
else
    echo "Apollo Xen patches already applied in $PWD"
fi
