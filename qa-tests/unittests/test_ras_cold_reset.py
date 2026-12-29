# SPDX-License-Identifier: MIT
"""Regression checks for the Cfg2 fatal RAS reset cases."""

import pytest

from .test_runtime_cases import Manager, load_case


def test_cold_reset_cases_cover_fatal_records_once():
    case = load_case("si_cl0/safety/test_ras_cold_reset.py")
    marker = next(mark for mark in case.test_ap_gic_ue_cold_reset.pytestmark
                  if mark.name == "parametrize")
    cases = set(marker.args[1])
    assert cases == {("0 -subcomp 1", 2), ("0 -subcomp 0", 4),
                     ("0 -subcomp 2", 8), ("1", 8)}


def test_cold_reset_requires_new_boot_and_cli(monkeypatch):
    case = load_case("si_cl0/safety/test_ras_cold_reset.py")
    login = "apollo-qvp login:"
    boot = "U-Boot 2026\nBooting Linux on physical CPU\n" + login
    rse = "Starting TF-M BL1 main"
    scp = "[SI0_PLATFORM] SCP started\n[FWK] Module initialization complete!"
    for fresh in (False, True):
        mgr = Manager([(0, "Cold reset triggered"), (0, "Usage: einj -ip")],
                      {"ap": boot, "rse": rse, "si_cl0": scp})

        def capture(port, start, match, deadline):
            assert port == "ap" and start == len(boot)
            mgr.logs["ap"] += boot
            mgr.logs["si_cl0"] += scp
            if fresh:
                mgr.logs["rse"] += rse
            return match(mgr.logs["ap"][start:])

        def login_primary(start):
            assert start == 2 * len(boot) - len(login)

        mgr._capture = capture
        mgr.login_primary = login_primary
        if fresh:
            case._cold_reset(mgr, monkeypatch, "inject", "Cold reset triggered")
            assert mgr.commands[-1][1] == "einj -h"
        else:
            with pytest.raises(AssertionError):
                case._cold_reset(mgr, monkeypatch, "inject", "Cold reset triggered")


def test_fatal_cper_does_not_merge_events_or_use_the_next_boot():
    case = load_case("si_cl0/safety/test_ras_cold_reset.py")
    prefix = "{1}[Hardware Error]: event severity: fatal\n"
    body = ("{1}[Hardware Error]: Error 0, type: fatal\n"
            "{1}[Hardware Error]: section_type: ARM RAS node error\n"
            "{1}[Hardware Error]: ERRFR: ERRCTLR: ERRSTATUS: ERRADDR: ERRMISC0: ERRMISC1: 0x0000000000000000")
    assert case._fatal_cper("U-Boot" + prefix) == "not observed"
    assert case._fatal_cper(prefix + "U-Boot" + body) == "partial"
    assert case._fatal_cper(prefix + body) == "complete"
    assert case._fatal_cper(prefix + body[:-1]) == "partial"
    with pytest.raises(AssertionError):
        case._fatal_cper(prefix + body.replace("{1}", "{2}"))
    with pytest.raises(AssertionError):
        case._fatal_cper(prefix.replace("fatal", "corrected"))
    gic = (prefix + body).replace("fatal", "recoverable") + (
        "\n{1}[Hardware Error]: component_type: 4, GIC\n{1}[Hardware Error]: error_record_index: 2")
    assert case._fatal_cper(gic, gic=2) == "complete"
    with pytest.raises(AssertionError):
        case._fatal_cper(gic, gic=4)
