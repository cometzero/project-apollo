# SPDX-License-Identifier: MIT
"""Arm Cfg2 Baremetal service checks on the product image."""
from datetime import datetime, timezone
import re
import time

import pytest

from test_automation.checks.profiles import run_ap_command

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("network"),
              pytest.mark.image("product-only")]


def test_gptp_cfg2_sanity(platform_base_obj):
    state = run_ap_command(platform_base_obj, (
        "test -d /sys/class/net/ethsi1 || exit 1; "
        "for r in /sys/class/remoteproc/remoteproc*; do "
        'grep -qi cl1 "$r/name" && cat "$r/state"; done'
    ))
    assert state.strip() in {"attached", "running"}, state


def _check_link(manager, up):
    link = manager.run_cmd("ap", "ip -o link show dev ethsi1", 120)
    flags = re.search(r"\bethsi1:\s*<([^>]+)>", link)
    assert flags and ("UP" in flags[1].split(",")) == up, link


def _wait_master(manager):
    deadline = time.monotonic() + 300
    while True:
        output = manager.run_cmd("ap", "systemctl is-active ptp4l@ethsi1.service && "
                                 "pmc -u -b 0 -t 1 'GET PORT_DATA_SET'", 120)
        if re.search(r"(?m)^\s*portState\s+MASTER\s*$", output):
            return
        assert time.monotonic() < deadline, output
        time.sleep(2)


def _wait_client(manager, synced=True):
    deadline = time.monotonic() + 600
    while True:
        status = manager.run_cmd("si_cl1", "net gptp 1", 300)
        role = re.search(r"Port id\s*:\s*1 \(([A-Z-]+)\)", status)
        capable = re.search(r"AS capable\s*:\s*(yes|no)\b", status)
        assert role and capable, status
        if synced and role[1] == "SLAVE" and capable[1] == "yes":
            return
        if not synced and role[1] != "SLAVE":
            return
        assert time.monotonic() < deadline, status
        time.sleep(5)


def _check_clock(manager):
    before = int(manager.run_cmd("ap", "date -u +%s", 120))
    output = manager.run_cmd("si_cl1", "date get", 180)
    after = int(manager.run_cmd("ap", "date -u +%s", 120))
    stamp = re.search(r"\b2\d{3}-\d\d-\d\d \d\d:\d\d:\d\d UTC\b", output)
    assert stamp, output
    clock = datetime.strptime(stamp[0], "%Y-%m-%d %H:%M:%S UTC")
    seconds = int(clock.replace(tzinfo=timezone.utc).timestamp())
    # Bracket the UART read and allow three two-second QVP Sync intervals.
    assert before <= after and before - 6 <= seconds <= after + 6, (before, seconds, after)


def test_gptp_master(session_manager):
    _check_link(session_manager, True)
    enabled = session_manager.run_cmd("ap", "test -f /etc/linuxptp/ptp4l.conf && "
                                     "systemctl is-enabled ptp4l@ethsi1.service", 120)
    # Kernel diagnostics can share the UART with the systemctl output.
    assert "enabled" in enabled.splitlines(), enabled
    _wait_master(session_manager)


def test_gptp_cl1_client(session_manager):
    _wait_client(session_manager)


def test_gptp_cl1_clock(session_manager):
    _wait_client(session_manager)
    _check_clock(session_manager)


def test_gptp_link_recovery(session_manager):
    _check_link(session_manager, True)
    _wait_master(session_manager)
    _wait_client(session_manager)
    try:
        session_manager.run_cmd("ap", "ip link set dev ethsi1 down", 120)
        _check_link(session_manager, False)
        # Let the six-second Cfg2 BMCA interval elapse on the guest clock.
        session_manager.run_cmd("ap", "sleep 6", 300)
        _wait_client(session_manager, synced=False)
    finally:
        session_manager.run_cmd("ap", "ip link set dev ethsi1 up", 120)
        _check_link(session_manager, True)
    _wait_master(session_manager)
    _wait_client(session_manager)
    _check_clock(session_manager)
    session_manager.run_cmd("ap", "ping -I brsi1 -c 1 -W 10 192.168.1.1", 180)


def test_bluechi_topology(platform_base_obj):
    output = run_ap_command(platform_base_obj, "bluechictl status")
    nodes = [(row[0], row[2]) for line in output.splitlines()
             if len(row := line.split()) >= 3 and row[2] in ("online", "offline")]
    assert nodes == [("localrootfs", "online")], output


@pytest.fixture
def nginx(platform_base_obj):
    mgr = platform_base_obj.mgr
    show = "systemctl show -p ActiveState --value nginx.service"
    initial = mgr.run_cmd("ap", show)
    assert initial in {"active", "inactive"}, initial

    def switch(action):
        expected = "active" if action == "start" else "inactive"
        # The first start pulls the image on the guest under emulation.
        mgr.run_cmd("ap", f"bluechictl {action} localrootfs nginx.service",
                    3600 if action == "start" else 600)
        if mgr.run_cmd("ap", show) != expected:
            pytest.fail(mgr.run_cmd("ap", "systemctl show nginx.service "
                                    "-p ActiveState -p Result -p ExecMainStatus"))
        if action == "start":
            # Podman can report active before nginx accepts connections.
            output = run_ap_command(platform_base_obj,
                                    "wget --no-proxy --retry-connrefused --tries=10 -T 30 "
                                    "--server-response -O /dev/null http://127.0.0.1 2>&1", 360)
            assert re.search(r"HTTP/\S+ 200\b", output), output

    try:
        yield switch
    finally:
        current = mgr.run_cmd("ap", show)
        if current == "failed" and initial == "inactive":
            mgr.run_cmd("ap", "systemctl reset-failed nginx.service")
        elif current != initial:
            switch("start" if initial == "active" else "stop")


def test_bluechi_nginx_connection(nginx):
    nginx("start")


def test_bluechi_service_lifecycle(nginx):
    for action in ("start", "stop", "start"):
        nginx(action)
