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
        test "$(findmnt -nro MAJ:MIN /)" = "$(cat /sys/class/block/sda2/dev)"
        test "$(findmnt -nro FSTYPE /)" = ext4
        for disk in sda sdb sdc sdd; do :
            test "$(cat /sys/block/$disk/queue/logical_block_size)" = 4096
            readlink -f /sys/block/$disk/device | grep '/30070000.ufs/'
        done
        test "$(lsblk -nro PARTLABEL /dev/sda1)" = ESP
        test "$(lsblk -nro PARTLABEL /dev/sda2)" = rootfs
        test "$(lsblk -nro FSTYPE /dev/sdd1)" = vfat
    """.strip().replace("\n", "; "))
    print(result)


def test_ufs_descriptors(platform_base_obj):
    """Read the four enabled LUs via the actual Linux UFS BSG path."""
    result = run_ap_command(platform_base_obj, (
        """(set -e; d=$(mktemp -d); trap 'rm -rf "$d"' EXIT; """
        'for t in 0 1 7; do ufs-utils desc -t "$t" -p /dev/bsg/ufs-bsg0 '
        '-D "$d/$t" >>"$d/list"; test -s "$d/$t"; done; '
        'test "$(wc -c <"$d/1")" -eq 230; '
        "grep -E 'bNumberLU|bLUEnable|bBootLunID|dSegmentSize|bAllocationUnitSize' "
        '"$d/list")'
    ), 180)
    assert "bNumberLU = 0x4" in result
    assert result.count("bLUEnable = 0x1") == 4
    assert result.count("bBootLunID = 0x1") == 1
    assert result.count("bBootLunID = 0x2") == 1
    assert "dSegmentSize = 0x2000" in result
    assert "bAllocationUnitSize = 0x1" in result


@pytest.mark.parametrize("disk,base,intid", [
    ("sda", "30070000.ufs", 294),
    ("vda", "30020000.virtio", 289),
    ("vdb", "30030000.virtio", 290),
    ("vdc", "30040000.virtio", 291),
    ("vdd", "30050000.virtio", 292),
])
def test_ufs_and_virtio_irqs(platform_base_obj, disk, base, intid):
    # Match the hardware INTID, independent of the Linux IRQ number.
    result = run_ap_command(platform_base_obj, f"""
        set -e
        dev=$(readlink -f /sys/block/{disk}/device)
        echo "$dev"
        irq() {{ awk '$6 == "GICv3" && $7 == {intid} && $8 == "Level" {{print $2+$3+$4+$5,$9}}' /proc/interrupts; }}
        irq
        dd if=/dev/{disk} of=/dev/null bs=4096 count=16 iflag=direct status=none
        irq
    """.strip().replace("\n", "; "), 180)
    print(result)
    path, before, after = result.strip().splitlines()
    assert f"/{base}/" in path, result
    name = "ufshcd" if disk == "sda" else Path(path).name
    assert before.split()[1] == after.split()[1] == name, result
    assert int(after.split()[0]) > int(before.split()[0]), result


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
