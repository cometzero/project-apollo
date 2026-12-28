# SPDX-License-Identifier: MIT
"""Check the Cfg2 R82AE node PFG controls and SCP error snapshots."""
import re

import pytest

pytestmark = [pytest.mark.domain("si_cl0"), pytest.mark.category("safety"),
              pytest.mark.image("product-only")]


def _inject(manager, monkeypatch, core, node, record, kind):
    port = manager.get_port("si_cl0")
    command = (f"einj -ip r82ae -cluster 1 -core {core} -node {node} "
               f"-record {record} -type {kind}")
    monkeypatch.setitem(manager.command_completion_patterns, (port, command),
                        r"R82AE fault: node_id=\d+ record_id=\d+ status=0x[\da-fA-F]+\s|CONSOLE ERROR:")
    return manager.execute_command_with_prompt_capture(port, command, timeout=120)


@pytest.mark.parametrize("node,record,kind", [
    (1, 2, "ce"), (1, 3, "de"), (4, 5, "ce"), (4, 6, "de"), (8, 9, "uc"),
    (1, 1, "uer"), (1, 1, "ueu"),
])
def test_r82ae_unsupported_injection(session_manager, monkeypatch, node, record, kind):
    rc, output = _inject(session_manager, monkeypatch, 1, node, record, kind)
    reason = ("has no runtime PFG control (PFGF=0x0)" if node != record else
              f"runtime PFG does not advertise {kind} (PFGF=0x40000062)")
    assert rc == 1 and "CONSOLE ERROR: E_PARAM" in output, output
    assert f"R82AE CL1 core 1 node {node} pfg_record {record} {reason}" in output, output
    assert "parse_cli_params failed" in output and "R82AE fault:" not in output, output


# Uncorrected faults can halt Zephyr even when the SCP logs an ERI.
@pytest.mark.destructive
@pytest.mark.parametrize("node,kind,uet", [(7, "uer", 3), (4, "ueu", 1), (1, "uc", 0)])
def test_r82ae_uncorrected(session_manager, monkeypatch, node, kind, uet):
    # The SCP scans the shared record through the first core in the cluster.
    shared = node == 4
    core = 0 if shared else 1
    device, fmu = (0x25, 0x81) if shared else (0x1f, 0xa1)
    rc, output = _inject(session_manager, monkeypatch, core, node, node, kind)
    assert rc == 0 and "did not clear" not in output, output
    assert f"[FMU] ERI fault received: Device: {device:#x}, Node {fmu:#x}, SM 0x10" in output, output
    base = 0x28820000 + 0x100000 * core
    assert f"R82AE fault: cluster_id=1 core_id={core} base={base:#x} complex={int(shared)}" in output, output
    records = re.findall(r"R82AE fault: node_id=(\d+) record_id=(\d+) status=(0x[\da-fA-F]+)", output)
    assert len(records) == 1 and records[0][:2] == (str(node), str(node)), output
    status = int(records[0][2], 16)
    assert status & (3 << 29) == 3 << 29 and (status >> 20) & 3 == uet, output
