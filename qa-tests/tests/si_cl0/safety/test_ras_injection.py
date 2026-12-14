# SPDX-License-Identifier: MIT
"""Exercise nonfatal QVP RAS paths from the SCP debugger through their consumers."""

import re
import time

import pytest

from test_automation.checks.profiles import run_ap_command

pytestmark = [pytest.mark.domain("si_cl0"), pytest.mark.category("safety"),
              pytest.mark.image("product-only")]


@pytest.fixture
def inject(session_manager, monkeypatch):
    port = session_manager.get_port("si_cl0")

    def run(args, completion):
        # The handler can run after Ctrl-D. Match only new output from this CLI session.
        command = f"einj -ip {args}"
        monkeypatch.setitem(session_manager.command_completion_patterns, (port, command),
                            rf"{completion}|CONSOLE ERROR:|parse_cli_params failed")
        rc, output = session_manager.execute_command_with_prompt_capture(port, command, timeout=30)
        assert rc == 0 and re.search(completion, output), output
        return output

    return run


def test_ap_gic_spi_ce(inject):
    output = inject("gic -scope ap -comp 0 -subcomp 1 -type 0",
                    "ERR1 SPI RAM CE: No GIC recovery action is required")
    assert "GIC event processing base address = 0xD0770000" in output, output


def test_ap_gic_fmu_noncritical(inject):
    output = inject("fmu -device AP_GIC_FMU -node 0 -sm 24 -critical 0",
                    r"\[FMU\] ERI fault received: Device: 0x16, Node 0x0, SM 0x18\b")
    assert "Injected AP_GIC_FMU, node 0, SM 24, iteration 1" in output, output


@pytest.mark.parametrize("cluster,core,device,node", [(0, 0, 0x1a, 0x17), (1, 1, 0x1e, 0xa0)])
def test_r82ae_core_ce(inject, cluster, core, device, node):
    record = r"R82AE fault: node_id=1 record_id=1 status=(0x[0-9a-fA-F]+)\s"
    output = inject(f"r82ae -cluster {cluster} -core {core} -node 1 -record 1 -type ce",
                    record)
    assert f"R82AE fault: cluster_id={cluster} core_id={core} " in output, output
    route = f"[FMU] FHI fault received: Device: {device:#x}, Node {node:#x}, SM 0x10"
    assert route in output, output
    status = int(re.search(record, output)[1], 16)
    assert status & (1 << 30) and status & (3 << 24), output  # ERRXSTATUS.V and CE


def _cper_events(platform):
    output = run_ap_command(platform, "dmesg | grep -F '[Hardware Error]' || true")
    events = {}
    for event, message in re.findall(r"\{(\d+)\}\[Hardware Error\](.*)", output):
        events.setdefault(event, []).append(message)
    return {event: "\n".join(lines) for event, lines in events.items()}


@pytest.mark.parametrize("node,sra,kind,severity", [
    ("HN-S", 3, "ce", "corrected"),
    ("HN-I", 6, "de", "recoverable"),
])
def test_cmn_nonsecure_cper(platform_base_obj, inject, node, sra, kind, severity):
    before = _cper_events(platform_base_obj)
    target = node.lower().replace("-", "")
    output = inject(f"cmn -node {target} -type {kind} -ldid 0 -record ns",
                    rf"\[CMN_S3_RAS\] {node} LDID=0 NS V=1 ER=1 AV=0 OF=0 "
                    rf"CE={int(kind == 'ce')} DE={int(kind == 'de')} UE=0")
    assert "[FMU] FHI fault received: Device: 0x1, Node 0x3f, SM 0x10" in output, output
    assert f"SRA{sra} LDID=0 node={node} V=1 ERI=0 FHI=1" in output, output
    status = re.search(rf"\[CMN_S3_RAS\] {node} LDID=0 NS ERRSTATUS=(0x[0-9a-fA-F]+)", output)
    assert status, output

    # Require all fields in one new Linux record, including the status read by SCP.
    expected = (f"event severity: {severity}", f"Error 0, type: {severity}",
                "section_type: ARM RAS node error", f"ERRSTATUS: {int(status[1], 16):#018x}",
                "ERRFR:", "ERRCTLR:", "ERRADDR:", "ERRMISC0:", "ERRMISC1:")
    deadline = time.monotonic() + 120
    while True:
        events = _cper_events(platform_base_obj)
        fresh = [events[key] for key in events.keys() - before.keys()]
        if any(all(field in record for field in expected) for record in fresh):
            return
        assert time.monotonic() < deadline, f"Missing {node} {kind} CPER: {expected}, received {fresh}"
        time.sleep(2)
