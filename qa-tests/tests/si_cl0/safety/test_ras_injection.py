# SPDX-License-Identifier: MIT
"""Exercise nonfatal Cfg2 RAS paths from the SCP debugger through their consumers."""

import re
import time

import pytest

from test_automation.checks.profiles import run_ap_command
from test_automation.checks.ras import fresh_ras_rows, node_event, parse_cper, ras_snapshot

pytestmark = [pytest.mark.domain("si_cl0"), pytest.mark.category("safety"),
              pytest.mark.image("product-only")]


@pytest.fixture
def inject(session_manager, monkeypatch, platform_base_obj, record_property):
    port = session_manager.get_port("si_cl0")

    def run(args, completion, *, error=None, records=None):
        # The handler can run after Ctrl-D. Match only new output from this CLI session.
        command = "einj -h" if args == "-h" else f"einj -ip {args}"
        monkeypatch.setitem(session_manager.command_completion_patterns, (port, command),
                            rf"{completion}|CONSOLE ERROR:|parse_cli_params failed")
        timeout = 180 if "-iterations 10" in command else 120 if args.startswith("gic -scope si") else 30
        monitor = platform_base_obj.target == "qbox" and records is not None
        if monitor:
            before = ras_snapshot(session_manager)
        rc, output = session_manager.execute_command_with_prompt_capture(port, command, timeout=timeout)
        assert rc == (1 if error else 0) and re.search(completion, output), output
        if error:
            assert f"CONSOLE ERROR: {error}" in output, output
            assert "fault received:" not in output and "GIC event processing" not in output, output
        if monitor:
            rows = fresh_ras_rows(session_manager, before, len(records))
            events = [node_event(row) for row in rows]
            assert events == list(records), (events, records)
            record_property("si_ffh_events", len(events))
        return output

    return run


def test_ras_startup(session_manager, inject):
    log = session_manager.read_log("si_cl0")
    for marker in ("[RAS_FFH_SERVICE]Initializing", "[SI0_PLATFORM] SCP started",
                   "[CMN_CYPRUS] Configuring CMN...", "[CMN_CYPRUS] CMN Discovery start...",
                   "[CMN_CYPRUS] CMN-CYPRUS revision: r3p0", "[CMN_CYPRUS] Total HN-S nodes: 8",
                   "[CMN_CYPRUS] Total HN-I nodes: 5", "[CMN_CYPRUS] CMN Discovery complete"):
        assert marker in log, marker
    help_text = inject("-h", "Inject supported errors and FMU faults")
    assert "Usage: einj -ip <name> <ip-specific arguments>" in help_text, help_text


@pytest.mark.parametrize("args,diagnostic", [
    ("gic -scope ap -comp 99 -type 0", "Invalid -comp value: 99"),
    ("gic -scope ap -comp 0 -subcomp 99 -type 0", "Invalid -subcomp value 99 for comp 0"),
    ("gic -scope ap -comp 0 -subcomp 1 -type 99", "Invalid -type value: 99"),
    ("gic -scope ap -comp 0 -type 0", "Invalid -subcomp value -1 for comp 0"),
    ("gic -scope si -comp 2 -type 0", "GITS is not supported for SI GIC"),
    ("gic -scope si -comp 0 -subcomp 1 -type 0 -iterations 2",
     "iterations param is not supported for SI GIC"),
    ("cmn -node foo -type ce", "Invalid CMN node type"),
    ("cmn -node hns -type foo", "Invalid CMN error type"),
    ("cmn -node hns -type ce -record foo", "Invalid CMN record bank"),
    ("r82ae -cluster 0 -core 0 -node 1 -record 1 -type 0", "Invalid R82AE -type: 0"),
    ("r82ae -cluster 0 -core 1 -node 1 -record 1 -type ce", "Invalid R82AE cluster/core: CL0 core 1"),
    ("r82ae -cluster 1 -core 4 -node 1 -record 1 -type ce", "Invalid R82AE cluster/core: CL1 core 4"),
])
def test_einj_bad_arguments(inject, args, diagnostic):
    output = inject(args, re.escape(diagnostic), error="E_PARAM")
    assert "parse_cli_params failed" in output, output


@pytest.mark.parametrize("node", ["hns", "hni"])
def test_cmn_bad_ldid(inject, node):
    inject(f"cmn -node {node} -type ce -ldid 999",
           f"No CMN node base for {node} LDID=999", error="E_RANGE")


SPI_CE = "ERR1 SPI RAM CE: No GIC recovery action is required"
PPI_CE = "ERR7 PPI RAM error reported; no SCP recovery action required"
ITS_CE = "ERR25 requires software correction; no automatic recovery is attempted"
PPI_UE = "PPI_ERROR PPI RAM error received; handling recovery"
PPI_SGI = "PPI_ERROR reports SGI generation error; no recovery required"


def _gic_event(component, kind):
    ce = {"0 -subcomp 1": 1, "0 -subcomp 0": 3, "0 -subcomp 3": 5,
          "0 -subcomp 2": 7, "1": 7, "2": 25, "3": 25, "4": 25}[component]
    # ITS and distributor/redistributor records differ in SERR and UET.
    status = (0x46000106, 0x64200106) if ce == 25 else (0x46000107, 0x64300107)
    return 4, ce + kind, ("corrected", "recoverable")[kind], status[kind]


@pytest.mark.parametrize("component,ce,ue", [
    ("0 -subcomp 1", SPI_CE, "SPI_ERROR record received; handling recovery"),
    ("0 -subcomp 0", "ERR3 SGI RAM CE: No GIC recovery action is required",
     "SGI_ERROR record received; handling recovery"),
    ("0 -subcomp 2", PPI_CE, PPI_UE),
    ("0 -subcomp 3", "ERR5 TGT_SPI RAM error reported; no SCP recovery action required",
     "ERR6 TGT_SPI RAM error reported; no SCP recovery action required"),
    ("1", PPI_CE, PPI_UE),
], ids=["spi", "sgi", "ppi", "target-spi", "gicr"])
@pytest.mark.parametrize("kind", [0, 1], ids=["ce", "ue"])
def test_si_gic_ras(inject, component, ce, ue, kind, session_manager):
    mgr = session_manager
    spi_ue = kind and component == "0 -subcomp 1"
    if spi_ue:
        ap_start = len(mgr.read_log("ap"))
        scp_start = len(mgr.read_log("si_cl0"))
    expected = ue if kind else ce
    if kind and component == "0 -subcomp 2":
        expected += r"[\s\S]*?" + PPI_SGI
    output = inject(f"gic -scope si -comp {component} -type {kind}", expected,
                    records=[_gic_event(component, kind)])
    nodes = re.findall(r"\[FMU\]\s+FHI fault received:\s+Device: 0x4, Node (0xc[9a]), SM 0x10\b", output)
    assert nodes == ["0xca" if kind else "0xc9"], output
    if kind:
        assert "[SSU] SSU FSM status: ERRC (0x8)" in output, output
    severity = "Critical" if kind else "Non-Critical"
    assert (re.search(rf"(?<!-){severity} Error received from FMU module", output)
            or "By default, SSU FSM state is not changed for non-critical errors" in output), output
    assert "GIC event processing base address = 0x30000000" in output, output
    assert "handle_gict_record failed" not in output, output
    if kind and component == "0 -subcomp 0" and mgr.platform_config["type"] == "qbox":
        # SGI0 wakes the Zephyr scheduler. Each request must reach its pinned worker.
        for cpu in range(4):
            status = mgr.run_cmd("si_cl1", f"pfdi get-status {cpu}", 120)
            assert f"pfdi: cpu{cpu} running" in status, status
    if spi_ue:
        # SCP announces recovery before checking ICERRR. Only success forwards a CPER.
        deadline = time.monotonic() + 180
        while True:
            scp = mgr.read_log("si_cl0")[scp_start:]
            assert "handle_gict_record failed" not in scp, scp[-1500:]
            events = parse_cper(mgr.read_log("ap")[ap_start:])
            if any("event severity: recoverable" in event and "component_type: 4, GIC" in event
                   and re.search(r"error_record_index: 2\b", event) for event in events.values()):
                break
            assert time.monotonic() < deadline, f"Missing fresh SI GIC ERR2 CPER: {events}"
            time.sleep(0.5)


@pytest.mark.parametrize("component,expected", [
    ("0 -subcomp 1", SPI_CE),
    ("0 -subcomp 0", "ERR3 SGI RAM CE: No GIC recovery action is required"),
    ("0 -subcomp 2", PPI_CE),
    ("0 -subcomp 3", "ERR5 TGT_SPI RAM error reported; no SCP recovery action required"),
    ("1", PPI_CE),
    ("2", ITS_CE), ("3", ITS_CE), ("4", ITS_CE),
], ids=["spi", "sgi", "ppi", "target-spi", "gicr", "its-collection", "its-device", "its-event"])
def test_ap_gic_ce(inject, component, expected):
    output = inject(f"gic -scope ap -comp {component} -type 0", expected,
                    records=[_gic_event(component, 0)])
    assert "GIC event processing base address = 0xD0770000" in output, output


@pytest.mark.parametrize("component", ["0 -subcomp 3", "2", "3", "4"],
                         ids=["target-spi", "its-collection", "its-device", "its-event"])
def test_ap_gic_nonfatal_ue(inject, component):
    expected = ("ERR6 TGT_SPI RAM error reported; no SCP recovery action required"
                if component == "0 -subcomp 3" else
                "ERR26 requires software correction; no automatic recovery is attempted")
    output = inject(f"gic -scope ap -comp {component} -type 1", expected,
                    records=[_gic_event(component, 1)])
    assert "GIC event processing base address = 0xD0770000" in output, output


def _repeat_spi_ce(inject):
    output = inject("gic -scope ap -comp 0 -subcomp 1 -type 0 -iterations 10",
                    rf"(?:{SPI_CE}[\s\S]*?){{10}}", records=[_gic_event("0 -subcomp 1", 0)] * 10)
    assert output.count(SPI_CE) == 10, output
    assert re.search(r"\[EINJ_TOOL\]\s+Iteration 10\b", output), output
    return output


def _ffh_count(platform):
    output = run_ap_command(platform, "grep -F 181000.ras-ffh /proc/interrupts")
    counts = re.findall(r":\s+((?:\d+\s+)+)GICv3\s+90\s+Edge\s+181000\.ras-ffh\b", output)
    assert len(counts) == 1, output
    return sum(map(int, counts[0].split()))


def test_ap_gic_repeated_spi_ce_ffh(platform_base_obj, inject):
    # Linux coalesces identical CPER messages. Count the dedicated FFH IRQ instead.
    before = _ffh_count(platform_base_obj)
    output = _repeat_spi_ce(inject)
    # Preserve the firmware failure even if CPER output overruns the AP UART.
    assert not re.search(r"status block .*failed|cper_generate failed|handle_gict_record failed",
                         output), output
    deadline = time.monotonic() + 120
    while True:
        delta = _ffh_count(platform_base_obj) - before
        if delta == 10:
            return
        assert 0 <= delta < 10 and time.monotonic() < deadline, f"FFH IRQ delta {delta}"
        time.sleep(1)


def test_ap_gic_repeated_spi_ce(inject):
    _repeat_spi_ce(inject)


def test_ap_gic_fmu_noncritical(inject):
    output = inject("fmu -device AP_GIC_FMU -node 0 -sm 24 -critical 0",
                    r"\[FMU\] ERI fault received: Device: 0x16, Node 0x0, SM 0x18\b", records=[])
    assert "Injected AP_GIC_FMU, node 0, SM 24, iteration 1" in output, output
    assert "GIC event processing" not in output, output


@pytest.mark.parametrize("cluster,core,device,node", [
    (0, 0, 0x1a, 0x17), (1, 0, 0x1c, 0x9a), (1, 1, 0x1e, 0xa0),
    (1, 2, 0x20, 0xa6), (1, 3, 0x22, 0xac),
])
@pytest.mark.parametrize("kind", ["ce", "de"])
def test_r82ae_core(inject, cluster, core, device, node, kind):
    record = r"R82AE fault: node_id=1 record_id=1 status=(0x[0-9a-fA-F]+)\s"
    output = inject(f"r82ae -cluster {cluster} -core {core} -node 1 -record 1 -type {kind}",
                    record, records=[])
    assert "did not clear" not in output and "CPER generation failed" not in output, output
    assert f"R82AE fault: cluster_id={cluster} core_id={core} " in output, output
    route = f"[FMU] FHI fault received: Device: {device:#x}, Node {node:#x}, SM 0x10"
    assert route in output, output
    status = int(re.search(record, output)[1], 16)
    assert status & (1 << 30) and not status & (1 << 29), output
    assert bool(status & (3 << 24)) == (kind == "ce"), output
    assert bool(status & (1 << 23)) == (kind == "de"), output


def _ras_command(platform, command):
    # FVP ttyAMA0 can overrun while the kernel logs injected errors.
    if platform.target == "fvp":
        return platform.mgr.run_cmd("ssh", command, 240)
    return run_ap_command(platform, command)


def _cper_events(platform):
    output = _ras_command(platform, "dmesg | grep -F '[Hardware Error]' || true")
    return parse_cper(output)


HNS = tuple(range(8))
HNI = (0, 1, 2, 3, 7)


def test_cmn_listing(inject):
    _check_cmn_listing(inject)


def _check_cmn_listing(inject):
    output = inject("cmn list both", r"CMN RAS node=hni ldid=7 base=0x[0-9a-fA-F]+\s")
    rows = re.findall(r"CMN RAS node=(hns|hni) ldid=(\d+) base=0x([0-9a-fA-F]+)", output)
    expected = [("hns", i) for i in HNS] + [("hni", i) for i in HNI]
    assert sorted((name, int(ldid)) for name, ldid, _ in rows) == sorted(expected), output
    bases = {int(base, 16) for _, _, base in rows}
    assert 0 not in bases and len(bases) == len(expected), output


def _cmn_ssu(log):
    # A previous SI GIC UE latches ERRC until reset. A CMN FHI must not downgrade it.
    boot = log.rsplit("[SI0_PLATFORM] SCP started", 1)[-1]
    if boot.rpartition("[SSU] SSU FSM status: ")[2].startswith("ERRC (0x8)"):
        return "ERRC (0x8)", "By default, SSU FSM state is not changed for non-critical errors"
    return "ERRN (0x4)", "Non-Critical Error received from FMU module"


def _inject_cmn(platform, inject, node, ldid, bank, kind):
    target = node.lower().replace("-", "")
    sra = 3 if node == "HN-S" else 6
    fhi = 0x3f if bank == "NS" else 0x3d
    state, message = _cmn_ssu(platform.mgr.read_log("si_cl0"))
    expected = ("corrected", 0x51000000) if kind == "ce" else ("recoverable", 0x50800000)
    output = inject(f"cmn -node {target} -type {kind} -ldid {ldid} -record {bank.lower()}",
                    re.escape(f"[SSU] {message}"), records=[(3, 0, *expected)] if bank == "NS" else [])
    assert f"[FMU] FHI fault received: Device: 0x1, Node {fhi:#x}, SM 0x10" in output, output
    assert f"SRA{sra} LDID={ldid} node={node} V=1 ERI=0 FHI=1" in output, output
    assert f"[SSU] SSU FSM status: {state}" in output, output
    prefix = f"[CMN_S3_RAS] {node} LDID={ldid} {bank}"
    fields = f"V=1 ER=1 AV=0 OF=0 CE={int(kind == 'ce')} DE={int(kind == 'de')} UE=0"
    assert f"{prefix} {fields}" in output, output
    status = re.search(rf"{re.escape(prefix)} ERRSTATUS=(0x[0-9a-fA-F]+)", output)
    assert status, output
    if platform.target == "qbox":
        assert int(status[1], 16) == expected[1], output
    return int(status[1], 16)


@pytest.mark.parametrize("node,kind", [("HN-S", "ce"), ("HN-S", "de"), ("HN-I", "de")])
def test_cmn_root_stays_local(platform_base_obj, inject, node, kind):
    before = _cper_events(platform_base_obj)
    for ldid in HNS if node == "HN-S" else HNI:
        _inject_cmn(platform_base_obj, inject, node, ldid, "Root", kind)
    # Leave the Arm observation window after the final injection in each group.
    time.sleep(5)
    after = _cper_events(platform_base_obj)
    assert not after.keys() - before.keys(), after


@pytest.mark.parametrize("node,kind,severity", [
    ("HN-S", "ce", "corrected"),
    ("HN-I", "de", "recoverable"),
    ("HN-S", "de", "recoverable"),
])
def test_cmn_nonsecure_cper(platform_base_obj, inject, node, kind, severity):
    if node == "HN-S" and kind == "de":
        # Linux can suppress an identical HN-I DE record for ten guest seconds.
        _ras_command(platform_base_obj, "sleep 11")
    before = _cper_events(platform_base_obj)
    status = _inject_cmn(platform_base_obj, inject, node, 0, "NS", kind)

    _wait_cper(platform_base_obj, before, status, severity)


def _wait_cper(platform_base_obj, before, status, severity):
    # Require all fields in one new Linux record, including the status read by SCP.
    expected = (f"event severity: {severity}", f"Error 0, type: {severity}",
                "section_type: ARM RAS node error", f"ERRSTATUS: {status:#018x}",
                "ERRFR:", "ERRCTLR:", "ERRADDR:", "ERRMISC0:", "ERRMISC1:")
    deadline = time.monotonic() + 120
    while True:
        events = _cper_events(platform_base_obj)
        fresh = [events[key] for key in events.keys() - before.keys()]
        if any(all(field in record for field in expected) for record in fresh):
            assert len(fresh) == 1, fresh
            return events
        assert time.monotonic() < deadline, f"Missing CPER: {expected}, received {fresh}"
        time.sleep(2)


@pytest.mark.parametrize("bank", ("NS", "Root"))
def test_cmn_hns_nonfatal_stability(platform_base_obj, inject, bank):
    """Port Arm TC-14 and TC-15, retaining the failed stage in the assertion."""
    before = _cper_events(platform_base_obj)
    events = before
    for kind, severity in (("ce", "corrected"), ("de", "recoverable")):
        for ldid in HNS:
            if bank == "NS":
                # All HN-S targets can report identical CPER bytes for ten guest seconds.
                _ras_command(platform_base_obj, "sleep 11")
            status = _inject_cmn(platform_base_obj, inject, "HN-S", ldid, bank, kind)
            if bank == "NS":
                events = _wait_cper(platform_base_obj, events, status, severity)
    if bank == "Root":
        time.sleep(5)
    new_ids = _cper_events(platform_base_obj).keys() - before.keys()
    assert len(new_ids) == (0 if bank == "Root" else 2 * len(HNS)), new_ids
    _check_cmn_listing(inject)
