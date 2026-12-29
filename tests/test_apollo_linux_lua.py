"""Check executable Lua composition without loading native modules or firmware."""

import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("cpus", [1, 4, 16])
@pytest.mark.parametrize("disk", ["", "/private/rootfs.wic", "/private/ufs.wic"])
def test_linux_profile_has_only_ap_cpus_and_resolved_bindings(cpus, disk):
    lua = shutil.which("lua")
    if not lua:
        pytest.skip("Lua interpreter unavailable")
    env = {
        **os.environ,
        "QBOX_RDASPEN_ENABLE_AP_CPUS": "true",
        "QBOX_APOLLO_NUM_CPUS": str(cpus),
        "QBOX_APOLLO_RUNTIME_INJECTION": "false",
        "QBOX_RDASPEN_ROOTFS": disk,
        "QBOX_LINUX_BOOT_STUB": "/private/boot.bin",
        "QBOX_LINUX_KERNEL": "/private/Image",
        "QBOX_LINUX_DTB": "/private/linux.dtb",
    }
    if disk == "/private/ufs.wic":
        env.update(QBOX_APOLLO_UFS_BOOT0="/private/a.img",
                   QBOX_APOLLO_UFS_BOOT1="/private/b.img",
                   QBOX_APOLLO_UFS_RPMB="/private/rpmb.img",
                   QBOX_APOLLO_UFS_BOOT_LUN="2",
                   QBOX_APOLLO_VIRTIO_DIR="/scratch",
                   QBOX_RDASPEN_EXTRA_BLK1="/private/capsule.img")
    check = r'''
dofile("hsoc-stack/tools/qbox-platform/platforms/apollo/apollo-qvp-linux.lua")
local cpus = 0
for name, obj in pairs(platform) do
    if type(obj) == "table" and obj.moduletype == "cpu_arm_cortexA720AE" then
        cpus = cpus + 1
        assert(name:match("^ap_cpu_%d+$"))
        assert(obj.rvbar == 0x000f0000 and not obj.start_in_reset)
        assert(obj.psci_conduit == "smc")
    end
end
assert(cpus == tonumber(os.getenv("QBOX_APOLLO_NUM_CPUS")))
local boot_address = platform.linux_loader[1].address
local sram = platform.host_ap_shared_sram.target_socket
assert(boot_address == platform.ap_cpu_0.rvbar)
assert(boot_address >= sram.address and boot_address + 0x10000 <= sram.address + sram.size)
for _, entry in ipairs(platform.linux_loader) do
    -- GIC MMIO belongs to the boot payload, after SystemC elaboration.
    assert(entry.bin_file and not entry.data)
end
assert(platform.ap_gic_multiview.view_redist_stride == 0x40000)
assert(not platform.qemu_inst and not platform.si_cl0_qemu_inst)
assert(not platform.si_cl1_qemu_inst and not platform.ap_bl2_reset_loader)
local first_empty = os.getenv("QBOX_RDASPEN_ROOTFS") == "" and 0 or 1
if os.getenv("QBOX_APOLLO_UFS_BOOT0") then
    assert(platform.ap_ufs.boot_lun == 2 and platform.ap_ufs.mem.address == 0x30070000 and platform.ap_ufs.mem.size == 0x10000)
    assert(platform.ap_ufs.irq_out.bind == "&ap_gic.spi_in_262")
    assert(platform.ap_ufs.rpmb:find("/private/rpmb.img", 1, true))
    local files = {"ufs.wic", "a.img", "b.img", "capsule.img"}
    for i=0,3 do
        local lu = platform["ap_ufs_lu_"..i]
        local blk = platform["ap_virtioblk_"..i]
        assert(blk.moduletype == "virtio_mmio_blk")
        assert(blk.mem.address == 0x30020000 + i * 0x10000 and blk.mem.size == 0x10000)
        assert(blk.irq_out.bind == "&ap_gic.spi_in_"..(257 + i))
        assert(blk.blkdev_str:find("/scratch/virtio-blk"..i..".raw", 1, true))
        assert(lu.lun == i and lu.boot_id == ((i == 1 or i == 2) and i or 0))
        assert(lu.blkdev_str:find("/private/"..files[i+1], 1, true))
    end
    first_empty = 4
end
if first_empty == 1 then assert(platform.ap_virtioblk_0.moduletype == "virtio_mmio_blk") end
for i=first_empty,3 do
    local slot = platform["ap_virtioblk_"..i]
    assert(slot.moduletype == "gs_memory" and slot.read_only and not slot.dmi_allow)
    assert(slot.target_socket.address == 0x30020000 + i * 0x10000)
    assert(slot.load.data[1] == 0x74726976 and slot.load.data[3] == 0)
end
assert(platform.linux_si_stub.moduletype == "apollo_si_stub")
assert(platform.linux_si_stub.target_socket.address == 0x400c0000)
assert(platform.linux_si_stub.target_socket.size == 0x50000)
assert(platform.linux_scmi_pbx.cfg2_ns and platform.linux_scmi_mbx.cfg2_ns)
assert(platform.linux_si_stub.irq_pbx.bind == "&ap_gic.spi_in_120")
assert(platform.linux_si_stub.irq_mbx.bind == "&ap_gic.spi_in_121")
assert(not platform.linux_si_cl1_pbx and not platform.linux_si_cl1_mbx)
local function walk(t)
    for k, v in pairs(t) do
        if type(v) == "table" then walk(v)
        elseif type(v) == "string" and (k == "bind" or type(k) == "number") then
            for name in v:gmatch("&([%w_]+)%.") do
                assert(name == "platform" or platform[name], "dangling binding: "..v)
            end
        end
    end
end
walk(platform)
'''
    result = subprocess.run(
        [lua, "-"], input=check, text=True, capture_output=True, cwd=ROOT, env=env
    )
    assert result.returncode == 0, result.stdout + result.stderr
