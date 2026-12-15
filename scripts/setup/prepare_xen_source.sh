#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Prepare the Xen 4.21 checkout before BitBake hashes EXTERNALSRC.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
xen=hsoc-stack/components/primary_compute/xen
source_dir=${1:-"$root/$xen"}
if (( $# > 1 )) || [[ ! -e "$source_dir/.git" ]]; then
    echo "Usage: ${0##*/} [path-to-initialized-xen-checkout]" >&2
    exit 2
fi

cd -- "$source_dir"
base=06af9ef22996cecc2024a2e6523cec77a655581e
pin=$(git -C "$root" rev-parse ":$xen")
temp=$(mktemp -d)
trap 'rm -rf -- "$temp"' EXIT
git -C "$root/$xen" diff --binary --no-ext-diff --no-textconv --no-color \
    --src-prefix=a/ --dst-prefix=b/ "$base" "$pin" > "$temp/series.diff"
git -C "$root/$xen" diff --name-only -z "$base" "$pin" > "$temp/paths"

# A forced submodule checkout restores tracked files but leaves new headers.
pending=()
while IFS= read -r -d '' path; do
    if ! git apply --reverse --check --include="$path" "$temp/series.diff" 2>/dev/null; then
        pending+=(--include="$path")
    fi
done < "$temp/paths"
if (( ${#pending[@]} )); then
    git apply --whitespace=nowarn "${pending[@]}" "$temp/series.diff"
    echo "Applied Apollo Xen changes from $pin in $PWD"
else
    echo "Apollo Xen patches already applied in $PWD"
fi
