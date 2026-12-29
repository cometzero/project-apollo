# SPDX-License-Identifier: MIT
"""Verify Cfg2 RAS paths that require a platform cold reset."""

import re
import time

import pytest

from test_automation.checks.ras import parse_cper


pytestmark = [pytest.mark.domain("si_cl0"), pytest.mark.category("safety"),
              pytest.mark.image("product-only"), pytest.mark.destructive]


def _cold_reset(manager, monkeypatch, command, expected, *, timeout=1800):
    """Inject one fatal error and prove that a fresh RSE to Linux boot followed."""
    port = manager.get_port("si_cl0")
    starts = {port: len(manager.read_log(port))
              for port in ("ap", "rse", "si_cl0")}
    monkeypatch.setitem(manager.command_completion_patterns, (port, command), expected)
    rc, output = manager.execute_command_with_prompt_capture(port, command, timeout=120)
    assert rc == 0 and re.search(expected, output), output
    login = r"(?:apollo-fvp|apollo-qvp|fvp-rd[-_]aspen) login:"
    deadline = time.monotonic() + timeout
    rc, ap = manager._capture("ap", starts["ap"],
                              lambda text: (0, text) if re.search(login, text) else None,
                              deadline)
    assert rc == 0, (command, ap[-3000:])
    manager.login_primary(start=starts["ap"] + ap.rindex(re.search(login, ap)[0]))

    ap = manager.read_log("ap")[starts["ap"]:]
    rse = manager.read_log("rse")[starts["rse"]:]
    scp = manager.read_log("si_cl0")[starts["si_cl0"]:]
    assert "Booting Linux on physical CPU" in ap, ap[-3000:]
    assert "Starting TF-M BL1 main" in rse, rse[-3000:]
    assert "[SI0_PLATFORM] SCP started" in scp, scp[-3000:]
    assert "[FWK] Module initialization complete!" in scp, scp[-3000:]
    assert "U-Boot" in ap, ap[-3000:]
    ready = "einj -h"
    monkeypatch.setitem(manager.command_completion_patterns, (port, ready),
                        r"Inject supported errors and FMU faults")
    rc, fresh = manager.execute_command_with_prompt_capture(port, ready, timeout=60)
    assert rc == 0 and "Usage: einj -ip" in fresh, fresh
    return output, {"ap": ap, "si_cl0": scp}


@pytest.mark.parametrize("component,record", [
    ("0 -subcomp 1", 2),
    ("0 -subcomp 0", 4),
    ("0 -subcomp 2", 8),
    ("1", 8),
], ids=("spi", "sgi", "ppi", "gicr"))
def test_ap_gic_ue_cold_reset(session_manager, monkeypatch, component, record, record_property):
    command = f"einj -ip gic -scope ap -comp {component} -type 1"
    output, logs = _cold_reset(session_manager, monkeypatch, command,
                               rf"ERR{record} recovery skipped for AP GIC base[\s\S]*?Cold reset triggered")
    assert "GIC event processing base address = 0xD0770000" in output, output
    record_property("pre_reset_cper", _fatal_cper(logs["ap"], gic=record))


def test_ap_gic_spi_ue_repeated_cold_reset(session_manager, monkeypatch, record_property):
    for iteration in range(1, 4):
        output, logs = _cold_reset(
            session_manager, monkeypatch,
            "einj -ip gic -scope ap -comp 0 -subcomp 1 -type 1",
            r"ERR2 recovery skipped for AP GIC base[\s\S]*?Cold reset triggered")
        assert "GIC event processing base address = 0xD0770000" in output, output
        record_property(f"pre_reset_cper_{iteration}", _fatal_cper(logs["ap"], gic=2))


def _fatal_cper(ap, *, gic=None):
    # AP GIC recovery is disabled even for recoverable records. Reset can interrupt printk.
    events = parse_cper(ap.partition("U-Boot")[0])
    severity = "recoverable" if gic is not None else "fatal"
    for event in events.values():
        if "event severity:" in event:
            assert f"event severity: {severity}" in event, event
        if re.search(r"ERRMISC1: 0x[\da-fA-F]{16}\b", event):
            for field in (f"event severity: {severity}", f"Error 0, type: {severity}",
                          "section_type: ARM RAS node error", "ERRFR:", "ERRCTLR:",
                          "ERRSTATUS:", "ERRADDR:", "ERRMISC0:"):
                assert field in event, event
            if gic is not None:
                assert "component_type: 4, GIC" in event, event
                assert re.search(rf"error_record_index: {gic}\b", event), event
            return "complete"
    return "partial" if events else "not observed"


@pytest.mark.parametrize("node,record", [
    ("hns", "ns"), ("hni", "ns"), ("hns", "root"), ("hni", "root"),
])
def test_cmn_ueu_cold_reset(session_manager, monkeypatch, node, record, record_property):
    command = f"einj -ip cmn -node {node} -type ueu -ldid 0 -record {record}"
    label, sra = ("HN-S", 3) if node == "hns" else ("HN-I", 6)
    bank, fhi = ("NS", "0x3f") if record == "ns" else ("Root", "0x3d")
    prefix = f"{label} LDID=0 {bank}"
    output, logs = _cold_reset(session_manager, monkeypatch, command,
                               f"{prefix} UEU detected, requesting cold reset")
    assert f"[FMU] FHI fault received: Device: 0x1, Node {fhi}, SM 0x10" in output, output
    assert f"SRA{sra} LDID=0 node={label} V=1 ERI=0 FHI=1" in output, output
    assert f"{prefix} V=1 ER=0 AV=0 OF=0 CE=0 DE=0 UE=1" in output, output
    assert "[CMN_CYPRUS] CMN Discovery complete" in logs["si_cl0"], logs["si_cl0"][-3000:]
    assert f"{prefix} ERRSTATUS=0x" in output, output
    assert "[SSU] SSU FSM status: ERRN (0x4)" in logs["si_cl0"], logs["si_cl0"][-3000:]
    if record == "root":
        assert "[Hardware Error]" not in logs["ap"], logs["ap"][-3000:]
    else:
        record_property("fatal_cper", _fatal_cper(logs["ap"]))
