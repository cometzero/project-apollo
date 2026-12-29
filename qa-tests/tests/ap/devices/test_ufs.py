# SPDX-License-Identifier: MIT
"""Boot W-LU selection, user disk and RPMB on the Apollo QVP product image."""
import base64
import json
import os
from pathlib import Path
import zlib

import pytest

from test_automation.checks.profiles import run_ap_command

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("devices"),
              pytest.mark.image("product-only")]


@pytest.fixture(autouse=True)
def ufs_media(platform_base_obj, platform_driver):
    if platform_base_obj.target != "qbox" or platform_driver is None:
        pytest.skip("Requires Apollo QVP UFS media")
    images = json.loads(platform_driver.qboxconf.read_text())["images"]
    if "ufs_boot0" not in images:
        pytest.skip("Requires a UFS image")


def test_ufs_boot(platform_base_obj):
    slot = int(os.environ.get("QBOX_APOLLO_UFS_BOOT_LU", "0"))
    log = platform_base_obj.mgr.read_log("ap")
    assert f"UFS: bBootLunEn={slot + 1}" in log
    assert f"UFS: Boot W-LU 0xb0 verified BootLU{slot}" in log
    assert f"Apollo UFS BootLU{slot}" in log
    result = run_ap_command(platform_base_obj, """
        set -e
        lsblk -o NAME,MAJ:MIN,LOG-SEC,PARTLABEL,FSTYPE,MOUNTPOINT
        findmnt -n -o SOURCE,FSTYPE /
        test ! -b /dev/vda
        test "$(findmnt -nro MAJ:MIN /)" = "$(cat /sys/class/block/sda2/dev)"
        test "$(findmnt -nro FSTYPE /)" = ext4
        for disk in sda sdb sdc sdd; do :
            test "$(cat /sys/block/$disk/queue/logical_block_size)" = 4096
            readlink -f /sys/block/$disk/device | grep '/30020000.ufs/'
        done
        test "$(lsblk -nro PARTLABEL /dev/sda1)" = ESP
        test "$(lsblk -nro PARTLABEL /dev/sda2)" = rootfs
        test "$(lsblk -nro FSTYPE /dev/sdd1)" = vfat
        grep -E 'GICv3 +289 +Level +ufshcd' /proc/interrupts
    """.strip().replace("\n", "; "))
    print(result)


def test_ufs_rpmb(platform_base_obj):
    # The QA controller creates a fresh, nonpersistent state per launch.
    state = platform_base_obj.mgr.log_dir / "state" / "ufs-rpmb.img"
    assert state.is_file() and not state.is_symlink() and state.stat().st_nlink == 1
    assert not any(state.read_bytes()), "refusing to program a used RPMB"
    probe = Path(__file__).with_name("ufs_rpmb_probe.py").read_bytes()
    encoded = base64.b64encode(zlib.compress(probe)).decode()
    output = run_ap_command(platform_base_obj,
        f"""python3 -c 'import zlib,base64; exec(zlib.decompress(base64.b64decode("{encoded}")))' """
        "--initialize-disposable-qemu", 180)
    print(output)
    assert "PASS RPMB signed 2-block data" in output
