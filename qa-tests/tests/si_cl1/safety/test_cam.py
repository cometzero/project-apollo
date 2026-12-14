# SPDX-License-Identifier: MIT
"""Run the v2.3 four-stream CAM example against the QVP CL1 service."""

import re
import time

import pytest

from test_automation.checks.profiles import require_log_markers, run_ap_command

pytestmark = [pytest.mark.domain("si_cl1"), pytest.mark.category("safety"),
              pytest.mark.image("product-only")]

UUID_BASE = "11085ddc-bc10-11ed-9a44-7ef9696e"
STREAMS = tuple(f"{UUID_BASE}{n:04d}" for n in range(4))
CL1 = "192.168.1.1"


def _si(platform, command):
    manager = platform.mgr
    rc, output = manager.execute_command_with_prompt_capture(
        manager.get_port("si_cl1"), command, timeout=300)
    assert rc == 0, f"{command}: {output}"
    return output


def test_cam_service_boot(platform_base_obj):
    require_log_markers(platform_base_obj, "si_cl1", (
        "Cam service configuration:", f"IP address: {CL1}", "/RAM: is mounted:"))


def test_cam_hipc(platform_base_obj):
    # RPMsg can finish binding after the Linux login prompt.
    run_ap_command(platform_base_obj, "test -e /sys/class/net/ethsi1")
    output = run_ap_command(platform_base_obj, (
        f"for n in $(seq 1 20); do ping -c 1 -W 10 {CL1} && exit 0; sleep 1; done; exit 1"
    ), timeout=300)
    assert re.search(r"\b[1-9]\d* bytes from 192\.168\.1\.1\b", output), output
    reply = _si(platform_base_obj, "net ping 192.168.1.2 -c 4 -i 5000")
    assert re.search(r"\b[1-9]\d* bytes from 192\.168\.1\.2\b", reply), reply


def _wait_gptp(platform, state):
    deadline = time.monotonic() + 600
    while True:
        # The detailed port dump can occupy the CL1 UART for over 80 seconds.
        output = _si(platform, "net gptp")
        if re.search(rf"(?m)^\s*1\s+\S+\s+\[\d+\]\s+{state}\s*$", output):
            return
        assert time.monotonic() < deadline, output
        time.sleep(10)


def test_cam_gptp(platform_base_obj):
    service = "ptp4l@ethsi1.service"
    run_ap_command(platform_base_obj, f"systemctl is-active {service}")
    try:
        run_ap_command(platform_base_obj, f"systemctl stop {service}")
        time.sleep(60)  # Arm v2.3 peer-loss settling interval.
        _wait_gptp(platform_base_obj, "DISABLED")
    finally:
        run_ap_command(platform_base_obj, f"systemctl start {service}")
    time.sleep(60)
    _wait_gptp(platform_base_obj, "SLAVE")
    run_ap_command(platform_base_obj, f"systemctl is-active {service}")


@pytest.fixture(scope="module")
def deployed_runs():
    # A restarted QBox generation has a new log directory and empty CL1 RAM.
    return set()


@pytest.fixture
def cam(platform_base_obj, deployed_runs):
    platform = platform_base_obj
    if platform.mgr.log_dir not in deployed_runs:
        run_ap_command(platform, "test -e /sys/class/net/ethsi1")
        _wait_gptp(platform, "SLAVE")
        cursor = len(platform.mgr.read_log("si_cl1"))
        # Allow serialized RPMsg handshakes and delivery jitter on QBox (microseconds).
        run_ap_command(platform, (
            "set -e; work=$(mktemp -d); trap 'rm -rf -- \"$work\"' EXIT; cd \"$work\"; "
            f"cam-app-example -u {UUID_BASE} -C -s 4; "
            f"for id in {' '.join(STREAMS)}; do "
            "test -s $id.csel; cam-tool analyze -m 60000000 -i $id.csel; "
            "sed -i '/timeout_init_to_start/s/: .*/: 120000000/;"
            "/timeout_start_to_event/s/: .*/: 120000000/' $id.csc.yml; "
            "cam-tool pack -i $id.csc.yml; test -s $id.csd; "
            f"cam-tool deploy -i $id.csd -a {CL1}; done"
        ), timeout=900)
        # Deployment can return before CL1 closes the socket and redraws its prompt.
        _wait_closed(platform, cursor, len(STREAMS))
        for stream in STREAMS:
            output = _si(platform, f"fs read /RAM:/{stream}.csd 1")
            assert re.search(r"\bFile size:\s*[1-9]\d*\b", output), output
        deployed_runs.add(platform.mgr.log_dir)
    return platform


def _wait_closed(cam, cursor, count):
    deadline = time.monotonic() + 300
    while True:
        output = cam.mgr.read_log("si_cl1")[cursor:]
        closed = re.findall(r"\bConnection (\d+) is closed\.", output)
        if len(closed) >= count:
            return output, closed
        assert time.monotonic() < deadline, output
        time.sleep(.2)


def _exercise(cam, options, count, *, events=None, fault=None):
    cursor = len(cam.mgr.read_log("si_cl1"))
    run_ap_command(cam, f"cam-app-example -u {UUID_BASE} -a {CL1} {options}", timeout=900)
    output, closed = _wait_closed(cam, cursor, count)
    created = re.findall(r"\bConnection (\d+) is created\.", output)
    assert len(created) == len(set(created)) == count, output
    assert sorted(closed) == sorted(created), output
    if fault:
        assert output.count(f"Stream {fault} error:") == 1, output
        assert f"stream_uuid: {STREAMS[0]}" in output, output
        assert "Stream state timeout error" not in output, output
    else:
        assert not re.search(r"ERROR:|Stream .* error:", output), output
        assert output.count("Start Message") == output.count("Stop Message") == 4, output
        assert output.count("Event Message") == events, output


@pytest.mark.parametrize("options,count,events", [("-c 8 -s 4", 1, 32), ("-s 4 -e", 4, 8)])
def test_cam_connections(cam, options, count, events):
    _exercise(cam, options, count, events=events)


def test_cam_logical_violation(cam):
    _exercise(cam, "-i 0,100", 1, fault="logical")


def test_cam_temporal_violation(cam):
    _wait_gptp(cam, "SLAVE")
    # The app starts its injection timer before the stream handshake. Leave
    # time for a real event, then miss more than the calibrated deadline.
    _exercise(cam, "-t 10000 -c 22 -s 4 -f -S 0 -T 90000", 1, fault="temporal")
