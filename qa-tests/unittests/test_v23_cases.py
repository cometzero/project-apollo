# SPDX-License-Identifier: MIT
"""Negative and recovery checks for the v2.3 QVP runtime cases."""
from types import SimpleNamespace

import pytest

from .test_runtime_cases import Manager, load_case


def test_measurement_requires_both_uarts_and_cold_handoff():
    case = load_case("rse/boot/test_rse_boot.py")
    rse = "Starting TF-M BL1 main\nBL2 boot measurement submitted successfully"
    secure = """NOTICE:  BL2: v2.14
INFO:    SDS reset syndrome = 0x0
INFO:    FCONF: Config file with image ID:32 loaded at address = 0x2010
INFO:    Image id=3 loaded: 0x4000
INFO:    Image id=4 loaded: 0x5000
INFO:    Image id=5 loaded: 0x6000
NOTICE:  BL2: Booting BL31
NOTICE:  BL31: v2.14"""
    mgr = Manager(logs={"rse": rse, "secure": secure})
    platform = SimpleNamespace(mgr=mgr)
    case.test_rse_measured_boot(platform)
    for bad in ("", secure.replace("0x0", "0x8"), secure.replace("id=4", "id=3"),
                secure + "\nMeasure and record failed"):
        mgr.logs.update(secure=bad, ap=secure)
        with pytest.raises(AssertionError, match="secure:"):
            case.test_rse_measured_boot(platform)
    mgr.logs.update(secure=secure, rse=rse.splitlines()[0])
    with pytest.raises(AssertionError, match="rse:"):
        case.test_rse_measured_boot(platform)


def test_ni710_requires_ordered_apu_receipts_and_no_errors():
    case = load_case("rse/boot/test_ni710_nci_discovery.py")
    logs = []
    for bank, apu in (("SYSCTRL", "Sysctrl"), ("Peripheral Block", "Peripheral"),
                      ("DSU Cluster0", None), ("DSU Cluster1", None),
                      ("DSU Cluster2", None), ("DSU Cluster3", None), ("SMD", "SMD")):
        part = [f"[NI710AE] Starting NI710AE element: {bank}",
                f"[NI710AE] Starting NCI discovery: {bank}"]
        if apu:
            part.append(f"NCI {apu} APU programming successful")
        part.append(f"[NI710AE] NCI discovery programming successful: {bank}")
        logs.append("\n".join(part))
    valid = "\n".join(logs)
    case.test_ni710_nci_discovery_sequence(valid)
    for invalid in ("\n".join(reversed(logs)), valid.replace("SMD APU", "Sysctrl APU")):
        with pytest.raises(AssertionError, match="rse:"):
            case.test_ni710_nci_discovery_sequence(invalid)
    with pytest.raises(AssertionError, match="NI710AE failure"):
        case.test_ni710_no_unexpected_errors(valid + "\nInvalid child node type")


def test_scp_uptime_requires_fresh_well_formed_increasing_values(monkeypatch):
    case = load_case("si_cl0/devices/test_scp_uptime.py")
    monkeypatch.setattr(case.time, "sleep", lambda _: None)
    before = "System Uptime: 00:23:59:59.99"
    after = "System Uptime: 01:00:00:00.00"
    mgr = Manager([(0, before), (0, after)])
    case.test_scp_uptime_advances(SimpleNamespace(mgr=mgr))
    assert mgr.commands == [("si_cl0", "uptime", 30)] * 2
    for second in [(0, before), (0, "uptime"), (0, before + "\n" + after), (124, after)]:
        with pytest.raises(AssertionError):
            case.test_scp_uptime_advances(SimpleNamespace(mgr=Manager([(0, before), second])))
