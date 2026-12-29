# SPDX-License-Identifier: MIT
"""Cfg2 AP GIC-720AE discovery and delivery on a running product kernel."""

import re
import shlex

import pytest

from test_automation.checks.profiles import run_ap_command

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("devices"),
              pytest.mark.image("product-only")]

# Read aligned MMIO words. GITS_TYPER and GICR_TYPER require 64-bit loads.
_READ_GIC = """\
import mmap, os
fd = os.open("/dev/mem", os.O_RDONLY | os.O_SYNC)
for frame in range(6):
    base = 0x20800000 + frame * 0x40000
    with mmap.mmap(fd, 65536, prot=mmap.PROT_READ, offset=base) as mem:
        with memoryview(mem).cast("I") as regs:
            values = [regs[0], regs[1]]
            if frame == 0:
                values.extend([regs[2], regs[3]])
            else:
                values.append(memoryview(mem).cast("Q")[1])
            print(hex(base), *map(hex, values), hex(regs[0xffe8 // 4]), flush=True)
"""


def test_cfg2_gic_registers(platform_base_obj):
    command = "python3 -c " + shlex.quote(f"exec({_READ_GIC!r})")
    output = run_ap_command(platform_base_obj, command, 180)
    rows = [tuple(int(word, 16) for word in line.split())
            for line in output.splitlines() if line.startswith("0x")]
    assert len(rows) == 6, output

    # FVP 11.32.5 advertises VSGI and MPAM. QBox must leave both clear.
    its_typer, redist_typer = {
        "fvp": (0x4BF700026F33, 0x040000F7),
        "qbox": (0x4B3700026F33, 0x000000B7),
    }[platform_base_obj.target]
    iidr = 0x0702143B
    # With ARE_NS enabled, the non-secure Group 1 enable is at bit 1.
    assert rows[0] == (0x20800000, 0x12, 0x017F041E, iidr, 0, 0x4B), output
    for index, (base, ctlr, ident, typer, pidr2) in enumerate(rows[1:]):
        assert (base, ident, pidr2) == (0x20840000 + index * 0x40000, iidr, 0x4B), output
        # Check Enable/EnableLPIs, independent of quiescence or pending writes.
        assert ctlr & 1, output
        if index == 0:
            assert typer == its_typer, output
        else:
            cpu = index - 1
            assert typer == redist_typer | (cpu << 8) | (cpu << 40), output


def _counts(output, irq, name):
    matches = re.findall(rf"(?m)^[ \t]*{irq}:([ \t\d]+?){name}[ \t]*$", output)
    assert len(matches) == 1, output
    counts = list(map(int, matches[0].split()))
    assert len(counts) == 4, output
    return counts


def test_cfg2_gic_irq_delivery(platform_base_obj):
    # Both QVP UFS and the FVP virtio disk use INTID 289.
    disk = run_ap_command(platform_base_obj,
                          "readlink -f /sys/block/vda/device || readlink -f /sys/block/sda/device")
    if "/30020000.ufs/" in disk:
        drive, irq_name = "sda", "ufshcd"
    else:
        device = re.search(r"/(virtio\d+)$", disk)
        assert device, disk
        drive, irq_name = "vda", device[1]
    snapshot = "cat /proc/interrupts"
    before = run_ap_command(platform_base_obj, snapshot)
    run_ap_command(platform_base_obj, f"dd if=/dev/{drive} of=/dev/null bs=4096 count=16 iflag=direct", 180)
    after = run_ap_command(platform_base_obj, snapshot)
    assert all(_counts(after, r"\d+", r"GICv3\s+26\s+Level\s+arch_timer")), after
    assert sum(_counts(after, "IPI1", r"Function call interrupts")) > 0, after
    spi = rf"GICv3\s+289\s+Level\s+{irq_name}"
    assert sum(_counts(after, r"\d+", spi)) > sum(_counts(before, r"\d+", spi)), (before, after)
