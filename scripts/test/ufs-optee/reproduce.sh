#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Use only disposable images under the dedicated local validation directory.
set -eo pipefail
umask 077
export R=$PWD
export Q=$R/qa-tests
export D=$R/build/tmp/deploy/images/apollo-qvp
export OUT=$R/build/qbox-apollo-qvp/ufs-optee
export TD=$R/build/tmp-ufs-optee/deploy/images/apollo-qvp
export NB=$R/build/tmp/work/x86_64-linux/qbox-libqemu-native/1.0/build/qemu-prefix/src/qemu-build
export SE=$OUT/src/qemu
export PYTHONPATH=$OUT:$R:$Q
profile=$(cd "$(dirname "$0")" && pwd)
test -f "$D/nexios-image-apollo-qvp.qboxconf"
test -f "$NB/build.ninja"
test -x "$R/run_qbox_yocto.sh"
grep -q '/apollo-qvp$' build/conf/templateconf.cfg
test ! -e "$R/build/tmp-ufs-optee" && test ! -L "$R/build/tmp-ufs-optee" || {
    echo "Refusing to reuse build/tmp-ufs-optee" >&2
    exit 1
}
mkdir -p "$R/build/qbox-apollo-qvp"
mkdir "$OUT"
mkdir "$OUT/src"
cp "$profile/"{host.py,avb.py,prepare.py,link.py,check_base.py,boot.sh} "$OUT/"
while read -r component revision; do
    source_dir="$R/hsoc-stack/components/primary_compute/$component"
    if [ "$component" = qemu ]; then source_dir="$R/hsoc-stack/tools/qemu"; fi
    test "$(git -C "$source_dir" rev-parse HEAD)" = "$revision"
    git clone -q --shared --single-branch "$source_dir" "$OUT/src/$component"
    git -C "$OUT/src/$component" apply --whitespace=error-all "$profile/$component.patch"
done < "$profile/revisions.txt"
(
    cd "$NB"
    ninja -t commands libqemu-system-aarch64.so | grep -F ' -c ' | grep '/hw/ufs/ufs.c$' > "$OUT/ninja-paths"
    test "$(wc -l < "$OUT/ninja-paths")" = 1
    python3 "$OUT/link.py"
)
(
    umask 022
    TEMPLATECONF=$(cat build/conf/templateconf.cfg)
    export MACHINE=apollo-qvp TEMPLATECONF
    # shellcheck source=layers/openembedded-core/oe-init-build-env
    source "$R/layers/openembedded-core/oe-init-build-env" "$R/build" >/dev/null
    bitbake -R "$R/build/conf/apollo-bitbake-resources.conf" -R "$profile/verify.conf" virtual/kernel firmware-apollo-qvp -c deploy
)
python3 "$OUT/prepare.py" --final
(
    cd "$Q"
    python3 -m pytest -p check_base --platform=qbox_apollo_qvp --image=product --boot-timeout=1800 \
        --run-dir="$OUT/base" --junitxml="$OUT/base.xml" -vs tests/ap/devices/test_ufs.py
)
for mode in fresh reuse foreign; do
    python3 -u "$OUT/host.py" "$mode" run
done
