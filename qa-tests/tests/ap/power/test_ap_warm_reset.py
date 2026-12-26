# SPDX-License-Identifier: MIT
"""Cfg2 Baremetal AP reset from the Linux console."""
from uuid import UUID

import pytest

from test_automation.checks.ap_reset import MODE, reset_ap

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("power"),
              pytest.mark.image("product-only")]


def test_negative_invalid_reboot_mode_value_handling(session_manager):
    run = session_manager.run_cmd
    before = run("ap", f"cat {MODE}", 60)
    rc, output = session_manager.execute_command_with_prompt_capture(
        "ap", f"echo foo > {MODE}", 60)
    assert rc == 1 and "Invalid argument" in output, (rc, output)
    assert before and run("ap", f"cat {MODE}", 60) == before


def _linux_cycle(mgr, uboot_cycles=0):
    boot_id = "cat /proc/sys/kernel/random/boot_id"
    before = UUID(mgr.run_cmd("ap", boot_id, 60))
    reset_ap(mgr, stop_at_uboot=bool(uboot_cycles))
    for cycle in range(uboot_cycles):
        reset_ap(mgr, from_uboot=True, stop_at_uboot=cycle + 1 < uboot_cycles)
    assert UUID(mgr.run_cmd("ap", boot_id, 60)) != before
    assert mgr.run_cmd("ap", "systemctl is-system-running --wait", 600) == "running"
    # systemd can reach running after the ethsi1 device job times out.
    mgr.run_cmd("ap", "ping -I brsi1 -c 1 -W 10 192.168.1.1", 180)


@pytest.mark.destructive
def test_linux_warm_reset(session_manager):
    _linux_cycle(session_manager)


@pytest.mark.destructive
def test_stability_linux_warm_reset_3x(session_manager):
    for _ in range(3):
        _linux_cycle(session_manager)


@pytest.mark.destructive
def test_stability_uboot_warm_reset_3x(session_manager):
    _linux_cycle(session_manager, uboot_cycles=3)
