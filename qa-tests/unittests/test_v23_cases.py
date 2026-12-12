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
