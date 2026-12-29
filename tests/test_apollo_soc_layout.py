"""Exercise the Apollo SoC/VP/Board composition and its failure contracts."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import shutil

import pytest


ROOT = Path(__file__).resolve().parents[1]
APOLLO = ROOT / "hsoc-stack/tools/qbox-platform/platforms/apollo"
SPEC = importlib.util.spec_from_file_location(
    "apollo_soc_layout_descriptor", ROOT / "scripts/test/apollo_lua_descriptor.py"
)
assert SPEC and SPEC.loader
DESCRIPTOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(DESCRIPTOR)
LINUX_ENV = {
    "QBOX_LINUX_BOOT_STUB": "/test/boot.bin",
    "QBOX_LINUX_KERNEL": "/test/Image",
    "QBOX_LINUX_DTB": "/test/apollo.dtb",
}


@pytest.fixture
def sources():
    if not any(shutil.which(name) for name in ("lua5.4", "lua5.3", "lua", "luajit")):
        pytest.skip("Lua interpreter unavailable")
    return DESCRIPTOR.read_sources(APOLLO)


def evaluate_contract(sources, body, *, environment=None):
    return DESCRIPTOR.evaluate_modules(
        {**sources, "contract.lua": body},
        entrypoint="contract.lua", environment=environment,
    )


@pytest.mark.parametrize("cpu_count", [4, 16])
def test_rse_host_ni710ae_discovery_windows(sources, cpu_count):
    """BL2 walks all four DSU NCIs even when only one AP cluster is active."""
    evaluated = DESCRIPTOR.evaluate_modules(
        sources, entrypoint="apollo-qvp-saturn-v.lua",
        environment={"QBOX_APOLLO_NUM_CPUS": str(cpu_count)},
    )
    platform = DESCRIPTOR.plain_descriptor(evaluated["descriptor"])
    # Physical addresses from css-aspen/host_atu_base_address.h. The SI-local
    # primary, secondary and MHU NCIs live on a different bus.
    expected = {
        0x11000000: 5,  # SYSCTRL
        0x12000000: 6,  # peripheral
        0x140E20000: 7,
        0x144E20000: 7,
        0x148E20000: 7,
        0x14CE20000: 7,
        0x20000D3020000: 8,  # SMD
    }
    banks = [
        device for device in platform.values()
        if isinstance(device, dict) and device.get("moduletype") == "host_ni710ae_nci"
        and device["target_socket"]["address"] in expected
    ]
    assert len(banks) == len(expected)
    assert {bank["target_socket"]["address"]: bank["topology"] for bank in banks} == expected
    for bank in banks:
        window = bank["target_socket"]
        assert window["size"] == 0x100000
        assert window["bind"] == ("&smd_router.initiator_socket" if bank["topology"] == 8
                                  else "&system_router.initiator_socket")


@pytest.mark.parametrize("entry", ["apollo-qvp-saturn-v.lua", "apollo-qvp-linux.lua"])
def test_composition_exports_only_platform(sources, entry):
    evaluate_contract(sources, f'''
local before = {{}}
for key, value in pairs(_G) do before[key] = value end
dofile("./{entry}")
for key, value in pairs(_G) do
    assert(key == "platform" or before[key] == value, "global changed: " .. key)
end
for key, value in pairs(before) do
    assert(_G[key] == value, "global removed or changed: " .. key)
end
''', environment=LINUX_ENV)


def test_options_are_private_and_preserve_false(sources):
    evaluate_contract(sources, '''
local options = dofile("./vp/options.lua")
local first = options.create("./")
local second = options.create("./")
assert(first.options ~= second.options)
assert(first.options.host_memory_dmi == false)
assert(first.options.rse_smd_counter_mirror == false)
first.options.host_sram_shared_memory = true
assert(first.options.host_sram_shared_memory_enabled("") == true)
assert(second.options.host_sram_shared_memory_enabled("") == false)
platform = {}
''', environment={
        "QBOX_RDASPEN_HOST_MEMORY_DMI": "false",
        "QBOX_APOLLO_RSE_SMD_COUNTER_MIRROR": "false",
        "QBOX_RDASPEN_HOST_SRAM_SHARED_MEMORY": "false",
    })


def test_existing_hardware_object_is_rejected(sources):
    with pytest.raises(DESCRIPTOR.DescriptorError, match="duplicate Apollo object"):
        evaluate_contract(sources, '''
local ctx = dofile("./vp/options.lua").create("./")
platform = {host_ap_shared_sram = {moduletype = "sentinel"}}
dofile("./soc/hw-block/ap_compute/memory.lua").define(ctx, platform)
''')


SOC_STANDALONE = '''
local load = dofile
dofile = function(path)
    assert(path:match("^%%./soc/"), "SoC loaded an external layer: " .. path)
    return load(path)
end
os.getenv = function() error("SoC requested environment") end
assert(io == nil, "host file API must be unavailable")
local soc = dofile("./soc/apollo.lua")
local config = soc.default_config()
%s
platform = soc.create(config)
assert(platform.ap_gic.num_cpus == config.options.AP_NUM_CPUS)
for i = 0, config.options.AP_NUM_CPUS - 1 do
    assert(platform["ap_cpu_" .. i].moduletype == "cpu_arm_cortexA720AE")
end
assert(platform["ap_cpu_" .. config.options.AP_NUM_CPUS] == nil)
assert(platform.rse_cpu_pass.cpu_0.moduletype == "ApolloRseCPU")
assert(platform.si_cl0_cpu_0.moduletype == "cpu_arm_cortexR82")
assert(platform.si_cl1_cpu_3.moduletype == "cpu_arm_cortexR82")
assert(platform.si_cl0_gic.num_cpus == 1)
assert(platform.si_cl1_gic.num_cpus == 4)
for _, name in ipairs({"rse_itcm", "rse_dtcm", "host_ap_shared_sram",
                       "host_si_cl0_sram", "host_si_cl1_sram"}) do
    assert(platform[name].moduletype == "gs_memory", name)
end
assert(platform.rse_boot_flash.moduletype == "strata_flash_j3")
assert(platform.host_ap_rse_mhu_pbx.protocol == "doorbell-bridge")
assert(platform.host_ap_si_scmi_mhu_pbx.system_reset.bind ~= nil)
assert(platform.ap_bl2_reset_loader == nil and platform.si_cl0_loader == nil)
assert(platform.board_i2c0 == nil)
%s
-- Socket names can be implicit C++ model children, but their owning Lua
-- object must exist. Descend through explicit Container boundaries as well.
local function reference(target, scope)
    local parts = {}
    for part in target:sub(2):gmatch("[^.]+") do parts[#parts + 1] = part end
    local owner, index = scope, 1
    if parts[1] == "platform" then owner, index = platform, 2 end
    assert(owner[parts[index]], "missing SoC reference: " .. target)
    owner = owner[parts[index]]
    index = index + 1
    while type(owner) == "table" and owner.moduletype == "Container" and
          index < #parts do
        assert(owner[parts[index]], "missing SoC container child: " .. target)
        owner = owner[parts[index]]
        index = index + 1
    end
end
local function scan(value, scope)
    if type(value) == "string" and value:sub(1, 1) == "&" then
        for target in value:gmatch("[^;]+") do reference(target, scope) end
    elseif type(value) == "table" then
        assert(value.moduletype ~= "loader", "SoC contains a host loader")
        for key, child in pairs(value) do
            local child_scope = scope
            if value.moduletype == "Container" and type(child) == "table" and
               child.moduletype then child_scope = value end
            scan(child, child_scope)
        end
    end
end
scan(platform, platform)
'''


@pytest.mark.parametrize("cpus", [16, 4])
def test_soc_constructs_without_host_services(sources, cpus):
    configure = "" if cpus == 16 else (
        f"config.options.AP_NUM_CPUS = {cpus}; config.options.AP_GIC_NUM_CPUS = {cpus}"
    )
    evaluate_contract(sources, SOC_STANDALONE % (configure, ""))


@pytest.mark.parametrize("backend", ["systemc-strata", "qemu-cfi-local"])
def test_soc_local_backends_resolve_without_vp(sources, backend):
    configure = (
        'config.options.rse_local_boot_flash = true; '
        'config.options.rse_local_crypto = true; '
        'config.options.cc3xx_backend = "qemu-native"; '
        f'config.options.rse_flash_backend = "{backend}"'
    )
    body = SOC_STANDALONE.replace(
        'assert(platform.rse_boot_flash.moduletype == "strata_flash_j3")',
        'assert(platform.rse_cpu_pass.remote_main_router and platform.rse_boot_flash == nil)',
    )
    evaluate_contract(sources, body % (configure, ""))


@pytest.mark.parametrize(("target", "message"), [
    ("&missing.reset", "missing SoC reference"),
    ("&rse_cpu_pass.missing.reset", "missing SoC container child"),
])
def test_soc_reference_check_detects_dangling_reset(sources, target, message):
    mutation = f'platform.host_ap_si_scmi_mhu_pbx.system_reset.bind = "{target}"'
    with pytest.raises(DESCRIPTOR.DescriptorError, match=message):
        evaluate_contract(sources, SOC_STANDALONE % ("", mutation))


@pytest.mark.parametrize(("mutation", "message"), [
    ("config.options.enable_ap_cpus = false; config.options.AP_NUM_CPUS = 0; "
     "config.options.AP_GIC_NUM_CPUS = 1", "complete Apollo SoC requires AP CPUs"),
    ("config.options.AP_NUM_CPUS = 17", "Apollo AP CPU count"),
    ("config.options.AP_NUM_CPUS = 1.5", "Apollo AP CPU count"),
    ("config.options.AP_GIC_NUM_CPUS = 4", "Apollo GIC CPU count"),
    ('config.options.rse_flash_backend = "qemu-cfi-local"', "requires RSE local boot flash"),
    ('config.options.smmu_backend = "invalid"', "unsupported SMMU backend"),
])
def test_invalid_standalone_soc_configuration(sources, mutation, message):
    with pytest.raises(DESCRIPTOR.DescriptorError, match=message):
        evaluate_contract(sources, SOC_STANDALONE % (mutation, ""))


def test_soc_sources_exclude_host_policy(sources):
    for path, source in sources.items():
        if not path.startswith("soc/"):
            continue
        assert not re.search(r"\bgetenv\w*\b|vp/|board/|\bio\.open\b", source), path
        assert not re.search(
            r'moduletype\s*=\s*"(?:loader|char_backend_\w+)"', source
        ), path
        assert not re.search(
            r"\b(?:bin_file|backing_file|blkdev_str|map_file|trace_file|"
            r"trace_pc_file|stats_file|otp_image)\s*=", source
        ), path


@pytest.mark.parametrize("proxy", [False, True])
def test_system_mgmt_mailbox_modes_and_runtime_inputs(sources, proxy):
    evaluate_contract(sources, '''
dofile("./apollo-qvp-saturn-v.lua")
local proxy = os.getenv("QBOX_RDASPEN_RSE_PS_PROXY") == "true"
local pbx = platform.host_ap_rse_mhu_pbx
local mbx = platform.host_ap_rse_mhu_mbx
assert(pbx.protocol == (proxy and "rse-ps-proxy" or "doorbell-bridge"))
assert(mbx.protocol == pbx.protocol)
assert(pbx.pair == (proxy and "ap_rse_ps_proxy" or "ap_s_to_rse"))
assert(mbx.pair == (proxy and "ap_rse_ps_proxy" or "rse_to_ap_s"))
assert(mbx.doorbell_commit_on_notify == not proxy)
for _, name in ipairs({"host_si_atu", "host_ap_atu", "host_smdexp2smd_atu"}) do
    assert(platform[name].trace_address_min == 4096)
    assert(platform[name].trace_address_max == 8192)
end
-- Saturn-V pulls GPIO0/1 high while retaining the other input bits.
assert(platform.host_smd_gpio.init_inputs == 167)
assert(platform.host_smd_gpio.irq.bind == "&ap_gic.spi_in_193")
assert(platform.host_smd_gpio_cold_reset.args[1] == "&platform.host_smd_gpio")
assert(platform.host_ap_rse_mailbox.moduletype == "gs_memory")
assert(platform.host_ap_rse_mailbox.target_socket.address == 0x0FFFE0000)
assert(platform.host_ap_rse_mailbox.dmi_allow == false)
''', environment={
        "QBOX_RDASPEN_RSE_PS_PROXY": str(proxy).lower(),
        "QBOX_RDASPEN_ATU_TRACE_ADDRESS_MIN": "4096",
        "QBOX_RDASPEN_ATU_TRACE_ADDRESS_MAX": "8192",
        "QBOX_APOLLO_SMD_GPIO_INIT_INPUTS": "165",
    })


def test_si_cl0_protected_view_and_power_reset_order(sources):
    evaluate_contract(sources, '''
dofile("./apollo-qvp-saturn-v.lua")
assert(platform.si_cl0_cpu_0.mem.bind ==
       "&si_cl0_ni710ae_primary_nci.protected_target_socket")
local gic = platform.si_cl0_gic
local views = platform.si_gic_multiview
assert(views.view0_dist.address == 0x30000000 and views.view1_dist.address == 0x30100000)
assert(views.view0_dist.bind == "&si_cl0_router.initiator_socket")
assert(views.view1_dist.bind == "&si_cl0_router.initiator_socket")
assert(views.backend_socket.bind == "&si_gic_backend_router.target_socket")
assert(gic.dist_iface.address == views.backend_dist_base)
assert(gic.dist_iface.bind == "&si_gic_backend_router.initiator_socket")
local cl0 = platform.host_si_cl0_core0_ppu
assert(cl0.power_on_load == nil and platform.host_si_cl1_clus_ppu.power_on_load == nil)
for i = 0, 1 do
    local id = "si_cl" .. i
    assert(platform[id .. "_loader"] == nil)
    local view = platform[id .. "_sram"]
    assert(view.moduletype == "addrtr" and view.mapped_base_addr == 0)
    assert(view.initiator_socket.bind == "&host_" .. id .. "_sram.target_socket")
    assert(view.target_socket.relative_addresses == false and view.target_socket.size == 0x800000)
    assert(view.target_socket.address == 0x120000000 + i * 0x20000000)
    assert(platform["host_" .. id .. "_sram"].target_socket.address ==
           0x4000000000000 + view.target_socket.address)
end
assert(cl0.power_on_reset.bind == "&si_cl0_cpu_0.reset")
local ap = platform.si_cl0_ap_cluster0_core0_ppu
assert(ap.power_on_load.bind == "&host_reset_ctrl.ap_power_reset")
assert(ap.power_on_load_pulse_width_ns == 1)
assert(ap.power_on_load_to_reset_delay_ns == 1)
assert(ap.power_on_reset.bind == "&ap_cpu_0.reset")
assert(platform.si_cl0_smcf_smd_mgi.moduletype == "host_smcf_mgi")
assert(platform.si_cl0_smcf_ap_cluster_mgi_3.group_id == 4)
''')


def test_hipc_address_is_local_to_safety_island(sources):
    evaluate_contract(sources, '''
dofile("./apollo-qvp-saturn-v.lua")
local bridge = platform.si_cl1_hipc_bridge
local address = bridge.target_socket.address
local dram = platform.host_ap_dram1.target_socket
assert(address == 0xE0130000 and bridge.mapped_base_addr == address)
assert(bridge.target_socket.bind == "&si_cl1_router.initiator_socket")
assert(bridge.initiator_socket.bind == "&si_cl0_router.target_socket")
assert(dram.bind == "&ap_router.initiator_socket")
assert(address >= dram.address and address + bridge.target_socket.size <= dram.address + dram.size)
for _, device in pairs(platform) do
    local target = type(device) == "table" and device.target_socket
    if type(target) == "table" and target.address == address then
        assert(target.bind ~= dram.bind, "SI-local HIPC window shadows AP DRAM")
    end
end
''')


def test_si_cl1_gic_hipc_and_ordered_reset(sources):
    evaluate_contract(sources, '''
dofile("./apollo-qvp-saturn-v.lua")
local gic = platform.si_cl1_gic
assert(gic.num_cpus == 4)
for _, backend in ipairs({platform.si_cl0_gic, gic}) do
    assert(backend.gic720ae and backend.has_multi_view)
    assert(backend.num_spi == 960 and backend.num_espi == 1024 and backend.num_eppi == 64)
end
assert(platform.si_cl0_timer_cntctl.timer_frames == 2)
assert(platform.si_cl1_timer_cntbase.target_socket.address == 0x2a7a0000)
assert(platform.si_cl1_watchdog.control.address == 0x2a780000)
assert(platform.si_cl1_watchdog.refresh.address == 0x2a790000)
assert(platform.si_cl1_watchdog.ws1.bind == "&host_reset_ctrl.si_cl1_watchdog_reset")
assert(platform.si_cl1_timer_bridge.target_socket.address == 0x2a6f0000)
assert(platform.si_cl1_timer_bridge.target_socket.size == 0xc0000)
assert(platform.si_cl1_timer_bridge.initiator_socket.bind == "&si_cl0_router.target_socket")
assert(platform.si_gic_multiview.espi_count == gic.num_espi)
local views = platform.si_gic_multiview
assert(views.view2_redists.address == 0x30260000 and views.view2_redists.size == 4 * 0x20000)
assert(views.view2_redists.bind == "&si_cl1_router.initiator_socket")
for i = 0, 3 do
    local window = gic["redist_iface_" .. i]
    assert(window.address == views.backend_redist_base + (views.view2_redist_first + i) * 0x20000)
    assert(window.size == 0x20000 and window.bind == "&si_gic_backend_router.initiator_socket")
    assert(platform["si_cl1_cpu_" .. i].mp_affinity == 0x10000 + i * 0x100)
    assert(platform["si_cl1_cpu_" .. i].irq_timer_phys_out.bind ==
           "&si_cl1_gic.ppi_in_cpu_" .. i .. "_20")
end
local bridge = platform.si_cl1_hipc_bridge
assert(bridge.target_socket.address == 0xE0130000)
assert(bridge.target_socket.size == 0x80000)
assert(bridge.mapped_base_addr == bridge.target_socket.address)
assert(bridge.initiator_socket.bind == "&si_cl0_router.target_socket")
local positions = {}
local order = 0
for target in platform.apollo_system_reset_fanout.reset_out.bind:gmatch("[^;]+") do
    assert(positions[target] == nil, "duplicate reset: " .. target)
    order = order + 1
    positions[target] = order
end
assert(positions["&si_cl1_core3_ppu.reset"] < positions["&si_cl0_uart.reset"])
assert(positions["&si_cl1_uart.reset"] < positions["&si_gic_multiview.reset"])
assert(positions["&si_gic_multiview.reset"] < positions["&si_cl0_qemu_inst.reset"])
assert(positions["&si_cl0_smcf_smd_mgi.reset_in"] < positions["&si_cl0_qemu_inst.reset"])
for cluster = 0, 3 do
    local mgi = "&si_cl0_smcf_ap_cluster_mgi_" .. cluster .. ".reset_in"
    assert(positions[mgi] < positions["&si_cl0_qemu_inst.reset"])
end
assert(positions["&si_cl0_qemu_inst.reset"] < positions["&si_cl1_qemu_inst.reset"])
assert(positions["&si_cl1_qemu_inst.reset"] < positions["&ap_rgic2lgic_messreg.reset"])
''')


@pytest.mark.parametrize("vm_width", [18, 21])
@pytest.mark.parametrize("backend", ["qemu-cfi-local", "systemc-strata"])
@pytest.mark.parametrize("mirror", ["true", "false"])
def test_rse_memory_and_reset_domains(sources, vm_width, backend, mirror):
    evaluate_contract(sources, '''
dofile("./apollo-qvp-saturn-v.lua")
local cpu = platform.rse_cpu_pass
local nvic = cpu.cpu_0.nvic
assert(nvic.mem.address == 0xE000E000 and nvic.mem.size == 0x21000)
assert(nvic.num_irq == 160 and cpu.target_signals_num == nvic.num_irq)
assert(nvic.systick_cpuclk_hz == 100000000)
assert(cpu.rse_nvic_cold_reset.args[1] == "&cpu_0.nvic")
assert(platform.rse_nvic_cold_reset == nil)
local rss = platform.rse_sys_rss_reset_fanout.reset_out.bind
local aon = platform.rse_aon_reset_fanout.reset_out.bind
assert(rss:find("&rse_cpu_pass.rse_timer_2.reset", 1, true))
assert(not rss:find("rse_timer_3", 1, true))
assert(aon:find("&rse_cpu_pass.rse_timer_3.reset", 1, true))
assert(not aon:find("rse_timer_2", 1, true))
assert((rss:find("rse_pflash_cold_reset", 1, true) ~= nil) ==
       (cpu.rse_pflash_cold_reset ~= nil))
assert((aon:find("rse_local_system_counter", 1, true) ~= nil) ==
       (cpu.rse_local_system_counter ~= nil))
local size = 2 ^ tonumber(os.getenv("QBOX_RDASPEN_RSE_VMADDRWIDTH"))
assert(platform.rse_vm0.target_socket.size == size)
assert(platform.rse_vm1.target_socket.size == size)
assert(platform.rse_vm1.target_socket.address == 0x31000000 + size)
''', environment={
        "QBOX_RDASPEN_RSE_VMADDRWIDTH": str(vm_width),
        "QBOX_RDASPEN_RSE_FLASH_BACKEND": backend,
        "QBOX_RDASPEN_RSE_LOCAL_BOOT_FLASH": "true",
        "QBOX_APOLLO_RSE_SMD_COUNTER_MIRROR": mirror,
    })


@pytest.mark.parametrize("cpus", [1, 4, 16])
@pytest.mark.parametrize("backend", ["systemc-mmu720ae", "qemu-arm-smmuv3"])
def test_ap_interrupt_geometry_and_dma_routing(sources, cpus, backend):
    evaluate_contract(sources, '''
dofile("./apollo-qvp-saturn-v.lua")
local count = tonumber(os.getenv("QBOX_APOLLO_NUM_CPUS"))
local gic = platform.ap_gic
local views = platform.ap_gic_multiview
assert(gic.num_cpus == count)
assert(views.ras_fault.bind == "&si_gic_multiview.spi_in_316")
assert(views.ras_error.bind == "&si_gic_multiview.spi_in_317")
assert(views.fmu_error_socket.bind == "&ap_gic_fmu.error_socket")
local fmu = platform.ap_gic_fmu
assert(fmu.target_socket.address == 0x20000D2500000 and fmu.target_socket.size == 0x10000)
assert(fmu.target_socket.bind == "&smd_router.initiator_socket")
assert(fmu.fault_socket.bind == "&si_cl0_fmu.device_fault_socket" and fmu.parent_bank == 1)
assert(fmu.parent_critical_record == 78 and fmu.parent_non_critical_record == 77)
assert(platform.si_cl0_fmu.critical_records:find("1:78,", 1, true))
assert(views.view1_redists.address == 0x20880000 and views.view1_redists.size == count * 0x40000)
assert(views.view1_redists.bind == "&ap_router.initiator_socket")
for i = 0, count - 1 do
    local window = gic["redist_iface_" .. i]
    assert(window.address == views.backend_redist_base + i * 0x40000)
    assert(window.bind == "&ap_gic_backend_router.initiator_socket")
    assert(platform["ap_cpu_" .. i].mem.bind == "&ni_ap_direct.target_socket")
end
assert(gic["redist_iface_" .. count] == nil)
local cmn = platform.si_cl0_cmn_cyprus
assert(cmn.ap_socket.address == 0x100000000 and cmn.ap_socket.size == 0x10000000)
assert(cmn.pmu_irq.bind == "&ap_gic.spi_in_17")
assert(cmn.dram_in.address == platform.host_ap_dram1.target_socket.address)
assert(cmn.dram_in.aliases.dram2.address == platform.host_ap_dram2.target_socket.address)
assert(cmn.dram_in.relative_addresses == false)
assert(platform.ap_gic_multiview.view0_redist_15 ~= nil)
assert((platform.ap_gic_multiview.inactive_redists ~= nil) == (count < 16))
if os.getenv("QBOX_RDASPEN_SMMU_BACKEND") == "systemc-mmu720ae" then
    assert(platform.ap_smmu_0.irq_eventq.bind == "&ap_gic.spi_in_68")
    assert(platform.ap_gpex_0.bus_master.bind == "&ap_smmu_pmcg.upstream_2")
    local pmcg = platform.ap_smmu_pmcg
    assert(pmcg.downstream_2.bind == "&ap_smmu_lti00.upstream_socket")
    assert(pmcg.irq.bind == "&ap_gic.spi_in_64")
    for i, address in ipairs({0x1c0030000, 0x1c0120000, 0x1c01a0000,
                              0x1c0220000, 0x1c02a0000, 0x1c0320000}) do
        local regs = pmcg["regs_" .. (i - 1)]
        assert(regs.address == address and regs.size == 0x20000)
        assert(regs.bind == "&ap_router.initiator_socket")
        assert((regs.priority or 0) < platform.ap_smmu_0.target_socket.priority)
    end
    assert(platform.ap_smmu_lti00.downstream_socket.bind == "&ni_ap_direct.target_socket")
else
    assert(platform.ap_gpex_0.bus_master.bind == "&ni_ap_direct.target_socket")
    assert(platform.ap_smmu_0.irq_out_0.bind == "&ap_gic.spi_in_68")
    assert(platform.ap_smmu_0.args[2] == "&platform.ap_gpex_0")
    assert(platform.ap_smmu_pmcg == nil)
end
assert(platform.host_ap_flash.target_socket.bind == "&ap_router.initiator_socket")
assert(platform.ap_bl2_reset_loader.initiator_socket.bind == "&ni_ap_direct.target_socket")
-- The RSE has authenticated BL2 in AP SRAM before CPU0's power-on pulse.
local loader = platform.ap_bl2_reset_loader
assert(#loader == 1 and loader[1].address == 0x50 and loader[1].data[1] == 8)
assert(platform.ap_cpu_0.rvbar == 0x82000)
''', environment={
        "QBOX_APOLLO_NUM_CPUS": str(cpus),
        "QBOX_RDASPEN_SMMU_BACKEND": backend,
    })


@pytest.mark.parametrize("backend", ["systemc-mmu720ae", "qemu-arm-smmuv3"])
def test_smmu_fault_observer_preserves_gic_sink(sources, backend):
    evaluate_contract(sources, """
dofile("./apollo-qvp-saturn-v.lua")
local port = platform.ap_smmu_0.irq_eventq or platform.ap_smmu_0.irq_out_0
assert(port.bind == "&ap_smmu_event_fanout.signal_in")
assert(platform.ap_smmu_event_fanout.signal_out.bind == "&ap_gic.spi_in_68;&ap_smmu_fault_observer.fault_in")
assert(platform.ap_smmu_fault_observer.fault_sink == "ap_gic.spi_in_68")
""", environment={"QBOX_RDASPEN_SMMU_BACKEND": backend, "QBOX_APOLLO_FAULT_EVENT_TEST": "true"})


@pytest.mark.parametrize(("module", "ports", "message"), [
    ("pca9539", "{}", "Saturn-V requires AP I2C0"),
    ("pca9539", "{ap_dw_i2c_0 = {}}", "Saturn-V requires SMD GPIO"),
    ("tps6594", "{}", "Saturn-V PMIC requires the SI host I2C extension"),
    ("tps6594", "{si_cl0_dw_i2c_0 = {}}", "Saturn-V PMIC requires the SI host GPIO extension"),
])
def test_board_requires_declared_soc_ports(sources, module, ports, message):
    with pytest.raises(DESCRIPTOR.DescriptorError, match=re.escape(message)):
        evaluate_contract(sources, f'''
platform = {ports}
dofile("./board/hw-block/{module}.lua").connect(platform)
''')


@pytest.mark.parametrize(("module", "ports"), [
    ("pca9539", "{ap_dw_i2c_0 = {}, ap_dw_i2c_0_eeprom = {}, host_smd_gpio = {}}"),
    ("tps6594", "{si_cl0_dw_i2c_0 = {}, si_cl0_pmic_gpio = {}}"),
])
def test_board_population_cannot_be_defined_twice(sources, module, ports):
    with pytest.raises(DESCRIPTOR.DescriptorError, match="duplicate"):
        evaluate_contract(sources, f'''
platform = {ports}
local board = dofile("./board/hw-block/{module}.lua")
board.connect(platform)
board.connect(platform)
''')


def test_source_relative_includes_from_foreign_directory(sources, monkeypatch, tmp_path):
    # No module exists in this cwd. Both the entry and includes are relocated in
    # the evaluator's allowlist to expose accidental cwd-relative dofile calls.
    monkeypatch.chdir(tmp_path)
    prefix = "relocated/platforms/apollo/"
    result = DESCRIPTOR.evaluate_modules(
        {prefix + name: text for name, text in sources.items()},
        entrypoint=prefix + "apollo-qvp-saturn-v.lua",
    )
    executed = result["executed"]
    assert "./" + prefix + "soc/hw-block/ap_compute/cpu.lua" in executed
    assert "./" + prefix + "board/hw-block/pca9539.lua" in executed
    assert all(name.startswith("./" + prefix) for name in executed)


@pytest.mark.parametrize(("environment", "message"), [
    ({"QBOX_RDASPEN_SMMU_BACKEND": "invalid"}, "QBOX_RDASPEN_SMMU_BACKEND must be"),
    ({"QBOX_RDASPEN_CC3XX_BACKEND": "invalid"}, "QBOX_RDASPEN_CC3XX_BACKEND must be"),
    ({"QBOX_RDASPEN_RSE_FLASH_BACKEND": "invalid"}, "QBOX_RDASPEN_RSE_FLASH_BACKEND must be"),
    ({"QBOX_APOLLO_NUM_CPUS": "1.5"}, "QBOX_APOLLO_NUM_CPUS must be an integer in 1..16"),
    ({"QBOX_APOLLO_NUM_CPUS": "17"}, "QBOX_APOLLO_NUM_CPUS must be an integer in 1..16"),
    ({"QBOX_APOLLO_NUM_CPUS": "invalid"}, "QBOX_APOLLO_NUM_CPUS must be numeric"),
    ({"QBOX_APOLLO_MONITOR_PORT": "65536"}, "QBOX_APOLLO_MONITOR_PORT must be an integer"),
    ({"QBOX_APOLLO_RUNTIME_INJECTION": "true"}, "QBOX_APOLLO_RUNTIME_INJECTION requires QBOX_APOLLO_MONITOR"),
    ({"QBOX_APOLLO_NVME_IMAGE": "relative.img"}, "QBOX_APOLLO_NVME_IMAGE must be an absolute image path"),
])
def test_invalid_configuration_fails_before_elaboration(sources, environment, message):
    with pytest.raises(DESCRIPTOR.DescriptorError, match=re.escape(message)):
        DESCRIPTOR.evaluate_modules(
            sources, entrypoint="apollo-qvp-saturn-v.lua", environment=environment,
        )


@pytest.mark.parametrize(("address", "model", "message"), [
    ("0x48", "dw_i2c_eeprom", "I2C address collision"),
    ("0x4a", "dw_i2c_eeprom", "I2C address collision"),
    ("0x7e", "tps6594", "invalid I2C address range"),
    ("1.5", "dw_i2c_eeprom", "invalid I2C address range"),
])
def test_board_i2c_aliases_and_address_ranges(sources, address, model, message):
    with pytest.raises(DESCRIPTOR.DescriptorError, match=message):
        evaluate_contract(sources, f'''
platform = {{
    bus = {{moduletype = "i2c_bus"}},
    pmic = {{moduletype = "tps6594", address = 0x48,
             i2c_socket = {{bind = "&bus.initiator_socket"}}}},
    candidate = {{moduletype = "{model}", address = {address},
                  i2c_socket = {{bind = "&bus.initiator_socket"}}}},
}}
dofile("./board/hw-block/validate.lua").i2c_bus(platform, "bus")
''')


def test_i2c_addresses_are_scoped_to_each_bus(sources):
    evaluate_contract(sources, '''
platform = {
    first_bus = {moduletype = "i2c_bus"},
    second_bus = {moduletype = "i2c_bus"},
    first = {moduletype = "dw_i2c_eeprom", address = 0x50,
             i2c_socket = {bind = "&first_bus.initiator_socket"}},
    second = {moduletype = "dw_i2c_eeprom", address = 0x50,
              i2c_socket = {bind = "&second_bus.initiator_socket"}},
}
local validator = dofile("./board/hw-block/validate.lua")
validator.i2c_bus(platform, "first_bus")
validator.i2c_bus(platform, "second_bus")
''')


def test_full_composition_runs_board_address_validation(sources):
    source = sources["board/hw-block/pca9539.lua"]
    assert "address = 0x74" in source
    sources["board/hw-block/pca9539.lua"] = source.replace(
        "address = 0x74", "address = 0x50", 1
    )
    with pytest.raises(DESCRIPTOR.DescriptorError, match="I2C address collision on board_i2c0"):
        DESCRIPTOR.evaluate_modules(sources, entrypoint="apollo-qvp-saturn-v.lua")


SI_IRQ_CONTRACT = '''
dofile("./apollo-qvp-saturn-v.lua")
local expected = {
    {"si_cl1_timer_cntbase", "irq", 1, 33},
    {"si_cl1_watchdog", "ws0", 1, 36},
    {"si_cl0_timer_cntbase", "irq", 0, 34},
    {"si_cl0_watchdog", "ws0", 0, 37},
    {"si_cl0_uart", "irq", 0, 40},
    {"si_cl1_uart", "irq", 1, 39},
    {"si_cl0_vmcu_uart", "irq", 0, 41},
    {"si_cl0_vmcu_gpio", "irq", 0, 42},
    {"si_cl0_vmcu_spi", "irq", 0, 43},
    {"si_cl1_hipc_mhu_pbx", "irq", 1, 72},
    {"si_cl1_hipc_mhu_mbx", "irq", 1, 73},
    {"si_cl1_pfdi_mhu_pbx", "irq", 1, 82},
    {"si_cl0_ap_ns_mhu_pbx", "irq", 0, 96},
    {"si_cl0_ap_ns_mhu_mbx", "irq", 0, 97},
    {"si_cl0_ap_scmi_mhu_pbx", "irq", 0, 98},
    {"si_cl0_ap_scmi_mhu_mbx", "irq", 0, 99},
    {"si_cl0_ap_pfdi_monitor_mhu_pbx", "irq", 0, 102},
    {"si_cl0_ap_pfdi_monitor_mhu_mbx", "irq", 0, 103},
    {"si_cl0_rse_mhu_mbx", "irq", 0, 105},
    {"si_cl0_pfdi_mhu_mbx", "irq", 0, 107},
    {"si_cl0_smcf_smd_mgi", "irq", 0, 288},
    {"si_cl0_fmu", "critical_irq", 0, 128},
    {"si_cl0_fmu", "non_critical_irq", 0, 129},
    {"ap_gic_multiview", "ras_fault", 0, 348},
    {"ap_gic_multiview", "ras_error", 0, 349},
}
for cluster = 0, 3 do
    table.insert(expected, {"si_cl0_smcf_ap_cluster_mgi_" .. cluster, "irq", 0, 360 + 2 * cluster})
    table.insert(expected, {"si_cl0_ap_ras_cluster" .. cluster, "cluster_irq", 0, 325 + 2 * cluster})
    local prefix = "si_cl0_ap_cluster" .. cluster
    table.insert(expected, {prefix .. "_ppu", "irq", 0, 260 + 5 * cluster})
    for core = 0, 3 do
        table.insert(expected, {prefix .. "_core" .. core .. "_ppu", "irq", 0, 261 + 5 * cluster + core})
    end
end
local owners = {}
for _, route in ipairs(expected) do
    local controller = "si_cl" .. route[3] .. "_gic"
    local index = route[4] - 32
    assert(index >= 0 and index < platform[controller].num_spi)
    local target = "&si_gic_multiview.spi_in_" .. index
    assert(not owners[target], "duplicate SI SPI: " .. target)
    owners[target] = true
    assert(platform[route[1]][route[2]].bind == target, "SI IRQ mismatch: " .. route[1])
end
local watchdog = platform.ap_ns_watchdog_ws1_fanout.signal_out.bind
assert(watchdog == "&ap_gic.spi_in_51;&si_gic_multiview.spi_in_289")
assert(not owners["&si_gic_multiview.spi_in_289"])
owners["&si_gic_multiview.spi_in_289"] = true
-- Check every actual SI SPI binding, including fanout entries.
local seen = {}
local function scan(value)
    if type(value) ~= "table" then return end
    for key, child in pairs(value) do
        if key == "bind" and type(child) == "string" then
            for target in child:gmatch("[^;]+") do
                assert(not target:match("^&si_cl[01]_gic%.spi_in_%d+$"), "direct backend SPI: " .. target)
                if target:match("^&si_gic_multiview%.spi_in_%d+$") then
                    assert(owners[target], "unexpected SI SPI: " .. target)
                    assert(not seen[target], "duplicate SI binding: " .. target)
                    seen[target] = true
                end
            end
        elseif type(child) == "table" then scan(child) end
    end
end
scan(platform)
for target in pairs(owners) do assert(seen[target], "missing SI SPI: " .. target) end
local ppis = {sec = 29, phys = 20, virt = 27, hyp = 19}
for cluster = 0, 1 do
    for cpu = 0, (cluster == 0 and 0 or 3) do
        local device = platform["si_cl" .. cluster .. "_cpu_" .. cpu]
        for timer, intid in pairs(ppis) do
            assert(device["irq_timer_" .. timer .. "_out"].bind ==
                   "&si_cl" .. cluster .. "_gic.ppi_in_cpu_" .. cpu .. "_" .. intid)
        end
    end
end
'''


@pytest.mark.parametrize("external_vmcu", [False, True])
def test_si_irq_connections(sources, external_vmcu):
    environment = {}
    if external_vmcu:
        environment = {
            "QBOX_APOLLO_VMCU_SAFETY_ENDPOINT": "127.0.0.1:44002",
            "QBOX_APOLLO_VMCU_GPIO_ENDPOINT": "127.0.0.1:44003",
        }
    evaluate_contract(sources, SI_IRQ_CONTRACT, environment=environment)


@pytest.mark.parametrize(("device", "target"), [
    ("si_cl1_uart", "&si_gic_multiview.spi_in_8"),
    ("si_cl1_uart", "&si_cl0_gic.spi_in_7"),
    ("si_cl0_vmcu_spi", "&si_gic_multiview.spi_in_12"),
    ("si_cl0_vmcu_spi", "&si_cl1_gic.spi_in_11"),
])
def test_si_irq_contract_rejects_wrong_index_or_owner(sources, device, target):
    mutation = f'platform.{device}.irq.bind = "{target}"\n'
    body = SI_IRQ_CONTRACT.replace('local expected = {', mutation + 'local expected = {', 1)
    with pytest.raises(DESCRIPTOR.DescriptorError, match=f"SI IRQ mismatch: {device}"):
        evaluate_contract(sources, body)


def test_si_irq_contract_rejects_duplicate_binding(sources):
    mutation = 'platform.unexpected_irq = {bind = "&si_gic_multiview.spi_in_7"}\n'
    body = SI_IRQ_CONTRACT.replace('local expected = {', mutation + 'local expected = {', 1)
    with pytest.raises(DESCRIPTOR.DescriptorError, match="duplicate SI binding"):
        evaluate_contract(sources, body)


@pytest.mark.parametrize("host_dmi", [False, True])
@pytest.mark.parametrize("atu_dmi", [False, True])
def test_host_ni710ae_atu_gates_keep_address_and_requester(sources, host_dmi, atu_dmi):
    """Check against the v2.3 RSE NCI ownership and address map."""
    platform = DESCRIPTOR.plain_descriptor(
        DESCRIPTOR.evaluate_modules(
            sources, entrypoint="apollo-qvp-saturn-v.lua",
            environment={"QBOX_RDASPEN_HOST_MEMORY_DMI": str(host_dmi).lower(),
                         "QBOX_RDASPEN_ATU_DMI": str(atu_dmi).lower()},
        )["descriptor"]
    )
    hipc_dmi = host_dmi and atu_dmi
    assert platform["si_cl0_cpu_0"]["request_domain_id"] == 4
    assert {platform[f"si_cl1_cpu_{i}"]["request_domain_id"] for i in range(4)} == {5}
    assert platform["host_si_atu"]["enable_dmi"] == hipc_dmi
    if hipc_dmi:
        assert platform["host_si_atu"]["secure_dmi_window"] == {1: 0x100000, 2: 0x17FFFF}
    peripheral = {
        ("host_ni710ae_sysctrl", 0x18000): {(0x20000000, 0x8000000)},
        ("host_ni710ae_peripheral", 0x08000): {
            (0, 0x8000000), (0x1A400000, 0xB0000), (0x1A800000, 0x70000)
        },
    }
    smd = {
        ("host_ni710ae_smd", 0x1B000): {(0, 1 << 32), (0x140000000, 0xEC0000000)},
        ("host_ni710ae_smd", 0x27000): {(0x20000D8000000, 0x8000000)},
        ("host_ni710ae_smd", 0x1D000): {(0x2000060000000, 0x100000)},
    }

    def check_view(router, destination, apuid, expected):
        fallback = platform[f"{router}_other"]
        assert fallback["moduletype"] == "addrtr" and fallback["mapped_base_addr"] == 0
        assert fallback["initiator_socket"]["bind"] == f"&{destination}.target_socket"
        bypass = fallback["target_socket"]
        assert (bypass["address"], bypass["size"]) == (0, 1 << 52)
        assert bypass["bind"] == f"&{router}.initiator_socket"
        observed = {}
        for device in platform.values():
            if not isinstance(device, dict) or device.get("moduletype") != "host_ni710ae_apu_gate":
                continue
            window = device["target_socket"]
            if window["bind"] != f"&{router}.initiator_socket":
                continue
            assert window["relative_addresses"] is False
            assert window["priority"] < bypass["priority"]
            assert device.get("output_secure", -1) == -1
            assert device["initiator_socket"]["bind"] == f"&{destination}.target_socket"
            assert device["apuid"] == apuid
            alternate = (device.get("alt_domain"), device.get("alt_apuid"))
            assert alternate == ((5, 34) if router.startswith("ni_si_") else (None, None))
            key = (device["nci"], device["apu_offset"])
            assert device.get("dual_pas_dmi", False) == (
                host_dmi and router == "ni_ap_direct" and device["nci"] == "host_ni710ae_peripheral"
            )
            assert device.get("secure_atu_dmi", False) == (hipc_dmi and (router, key) in {
                ("ni_si_smd", ("host_ni710ae_smd", 0x1B000)),
                ("ni_si_peripheral", ("host_ni710ae_peripheral", 0x08000)),
            })
            assert key not in observed
            observed[key] = {
                (alias["address"], alias["size"])
                for alias in (window, *window.get("aliases", {}).values())
            }
        assert observed == expected

    for name, atu, apuid in (
        ("rse", "rse_atu_regs", 62), ("si", "host_si_atu", 32),
        ("ap", "host_ap_atu", 0), ("smb", "host_smdexp2smd_atu", 16),
    ):
        smd_view, peripheral_view = f"ni_{name}_smd", f"ni_{name}_peripheral"
        assert platform[atu]["initiator_socket"]["bind"] == f"&{smd_view}.target_socket"
        check_view(smd_view, peripheral_view, apuid, smd)
        check_view(peripheral_view, "system_router", apuid, peripheral)
    check_view("ni_ap_direct", "ap_router", 0, peripheral)


@pytest.mark.parametrize("direct", [False, True], ids=["full", "linux"])
@pytest.mark.parametrize("enabled,native", [(False, False), (True, False), (True, True)])
def test_tmex_control_topology(sources, enabled, native, direct):
    env = {"QBOX_APOLLO_NUM_CPUS": "4"}
    if direct:
        env.update(LINUX_ENV)
    if enabled:
        env["QBOX_APOLLO_GPU_CONTROL"] = "1"
    if native:
        env["QBOX_APOLLO_GPU_NATIVE"] = "1"
    entry = "apollo-qvp-linux.lua" if direct else "apollo-qvp-saturn-v.lua"
    board = DESCRIPTOR.evaluate_modules(sources, entrypoint=entry, environment=env)
    platform = DESCRIPTOR.plain_descriptor(board["descriptor"])
    if direct:
        assert platform["ap_time_limit"]["moduletype"] == "realtimelimiter"
        assert platform["ap_time_limit"]["RTquantum_ms"] * 1_000_000 == platform["quantum_ns"]
        assert "si_cl0_cmn_cyprus" not in platform
        cmn = platform["ap_cmn_cyprus"]
        assert cmn["moduletype"] == "host_cmn_cyprus"
        assert cmn["ap_socket"] == {
            "address": 0x100000000, "size": 0x10000000,
            "priority": 0, "bind": "&ap_router.initiator_socket",
        }
        assert cmn["pmu_irq"]["bind"] == "&ap_gic.spi_in_17"
        assert "target_socket" not in cmn
    else:
        assert "ap_time_limit" not in platform
        assert "ap_cmn_cyprus" not in platform
        assert platform["si_cl0_system_id"]["vc_present"] is enabled
        assert "vc_present" not in platform["si_cl0_scr"]
        for reset in ("ap_cold_reset_fanout", "apollo_system_reset_fanout"):
            targets = platform[reset]["reset_out"]["bind"].split(";")
            assert targets.count("&tmex_am.reset") == int(enabled)
            if enabled:
                assert targets.index("&tmex_am.reset") < targets.index("&ap_reset_gpio.reset_in")
    if not enabled:
        assert "tmex_am" not in platform
        return
    gpu = platform["tmex_am"]
    assert gpu["panthor"] is native
    assert gpu["dma"]["bind"] == "&ap_router.target_socket"
    for bank in ("host_ap_dram1", "host_ap_dram2"):
        assert platform[bank]["target_socket"]["bind"] == "&ap_router.initiator_socket"
    for port, base, size in (("system", 0x650800000, 0x20000),
                             ("pc", 0x650840000, 0x40000),
                             ("rg", 0x6508C0000, 0x40000),
                             ("aw", 0x650900000, 0x480000 if native else 0x20000)):
        assert gpu[port + "_socket"] == {
            "bind": "&ap_router.initiator_socket", "address": base, "size": size}
    assert gpu["aw_irq"]["bind"] == "&ap_gic.spi_in_559"
    assert gpu["system_irq"]["bind"] == "&ap_gic.spi_in_546"
    for i in range(4):
        assert gpu[f"pc_irq_{i}"]["bind"] == f"&ap_gic.spi_in_{558-i}"
        assert gpu[f"rg_irq_{i}"]["bind"] == f"&ap_gic.spi_in_{550-i}"
