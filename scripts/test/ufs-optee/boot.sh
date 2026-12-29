#!/bin/bash
# SPDX-License-Identifier: MIT
set -euo pipefail
umask 077
cd "$R"
name=$1
state=$2
exec ./run_qbox_yocto.sh --headless --foreground-runtime --multi-session --keep-running-after-pass \
    --build-dir "$OUT/sandbox" --deploy-dir "$OUT/deploy" --qboxconf "$OUT/deploy/nexios-image-apollo-qvp.qboxconf" \
    --no-vmcu --copy-disks --timeout 1500 --rse-state-dir "$OUT/$state" --out-dir "$OUT/$name"
