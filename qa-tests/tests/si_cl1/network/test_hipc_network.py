# SPDX-License-Identifier: MIT
from contextlib import contextmanager
import os
import re
import time

import pytest

from test_automation.checks.profiles import require_log_markers, run_ap_command

pytestmark = [pytest.mark.domain("si_cl1"), pytest.mark.category("network"),
              pytest.mark.image("product-only")]


def test_hipc_qvp_startup(platform_base_obj):
    if platform_base_obj.mgr.platform_config["type"] != "qbox":
        pytest.skip("Requires QVP boot logs and product services")
    require_log_markers(platform_base_obj, "si_cl1", (
        "PFDI Agent setup complete", "PFDI service ready (4 CPUs)",
        "si_net_init: Network interface configured", "RPMSG Endpoint: ATTACHED"))
    output = run_ap_command(platform_base_obj, (
        "systemctl is-active --quiet ptp4l@ethsi1.service && "
        "ovs-vsctl port-to-br ethsi1 && ovs-vsctl br-to-vlan brsi1 && "
        "ovs-vsctl get port ethsi1 vlan_mode && "
        "systemctl show -p ActiveState --value systemd-timesyncd.service && "
        "pid=$(systemctl show -p MainPID --value ptp4l@ethsi1.service) && "
        "tr '\\0' ' ' < /proc/$pid/cmdline"))
    bridge, vlan, mode, ntp, command = output.strip().splitlines()
    assert (bridge, vlan, mode, ntp) == ("brsi1", "200", "native-tagged", "inactive"), output
    # Software timestamps must come from the participant, not an OVS bridge.
    assert "-S" in command.split() and re.findall(r"(?:^| )-i (\S+)", command) == ["ethsi1"], command


def check_si_requesters(trace):
    for bank, base in (("smd", "1b000"), ("peripheral", "8000")):
        prefix = f"host_ni710ae_{bank} "
        grants = re.findall(prefix + rf"APU grant requester=(\d+) base=0x{base} addr=0x([0-9a-f]+)",
                            trace)
        assert any(uid == "32" for uid, _ in grants), (bank, grants)
        assert any(uid == "34" and 0x100000 <= int(addr, 16) < 0x180000
                   for uid, addr in grants), (bank, grants)
        assert prefix + "DMI requester=32 alt=34 range=0x100000-0x17ffff" in trace, bank


@pytest.mark.skipif(os.getenv("QBOX_APOLLO_FULL_SI_NI_TRACE") not in ("1", "true", "yes"),
                    reason="Requires QVP SI NI trace and normal HIPC DMI")
def test_hipc_si_requesters(session_manager, platform_driver):
    if session_manager.platform_config["type"] != "qbox":
        pytest.skip("Requires QVP NI-710AE trace")
    check_si_requesters((platform_driver.run_dir / "qbox-platform.log").read_text(errors="replace"))


def test_hipc_linux_stack(session_manager):
    run = session_manager.run_cmd
    state = run("ap", (
        "for m in arm_si_rproc virtio_rpmsg_bus rpmsg_core rpmsg_ns rpmsg_net; do "
        "test -d /sys/module/$m || { echo missing $m; exit 1; }; done; "
        "for r in /sys/class/remoteproc/remoteproc*; do "
        'grep -qi cl1 "$r/name" && cat "$r/state"; done'
    ), 120)
    assert state in {"attached", "running"}, state
    links = run("ap", "ip link show ethsi1 && ip addr show brsi1 && ip route get 192.168.1.1", 120)
    for name in ("ethsi1", "brsi1"):
        assert re.search(rf"\b{name}:\s*<[^>]*\bUP\b", links), links
    assert re.search(r"inet 192\.168\.1\.2/24\b", links), links
    assert re.search(r"192\.168\.1\.1 dev brsi1\b.*src 192\.168\.1\.2\b", links), links


def test_hipc_bidirectional_ping(session_manager, auto_platform_config_data):
    def uptime_ms():
        output = session_manager.run_cmd("si_cl1", "kernel uptime", 180)
        value, = re.findall(r"Uptime:\s*(\d+) ms\b", output)
        return int(value)

    # Only QVP exposes the kernel shell. Check the nine 1 s intervals
    # against a full 2^32-cycle jump (34.36 s at 125 MHz).
    start = uptime_ms() if auto_platform_config_data["type"] == "qbox" else None
    reply = session_manager.run_cmd("si_cl1", "net ping 192.168.1.2 -c 10", 600)
    received = re.findall(r"bytes from 192\.168\.1\.2 .*icmp_seq=(\d+)\b", reply)
    assert sorted(map(int, received)) == list(range(1, 11)), reply
    if start is not None:
        elapsed = uptime_ms() - start
        assert 9000 <= elapsed < 34000, f"CL1 ping elapsed {elapsed} ms"
    output = session_manager.run_cmd("ap", "ping -c 10 192.168.1.1", 400)
    assert re.search(r"10 packets transmitted,\s+10 (?:packets )?received,\s+0% packet loss",
                     output), output


def _check_udp_report(output, streams):
    reports = re.findall(r"\b(\d+)/\s*(\d+)\s+\((\d+(?:\.\d+)?)%\)", output)
    assert len(reports) == streams, output
    assert all(int(lost) == 0 and int(total) > 0 and float(percent) == 0
               for lost, total, percent in reports), output
    return sorted(int(total) for _, total, _ in reports)


@pytest.mark.parametrize("size,streams", [
    (1438, 1), (1024, 1), (1200, 1), (1472, 1), (1438, 2), (1438, 4),
])
def test_hipc_udp_ap_to_cl1(session_manager, size, streams):
    _download(session_manager, "udp", f"-u -t 3 -b 100K -l {size} -P {streams}", streams)


def test_hipc_tcp_ap_to_cl1(session_manager):
    ap = session_manager.get_port("ap")
    start = len(session_manager.read_log(ap))
    _download(session_manager, "tcp", "-n 8M", 1)
    log = session_manager.read_log(ap)[start:]
    assert "Try increasing MBOX_TX_QUEUE_LEN" not in log, "MHU TX queue overflow"
    assert not re.search(r"vq[01]_tx kick failed:", log), "Lost virtqueue notification"


@contextmanager
def _zperf_server(manager, protocol):
    command = f"zperf {protocol} download"
    try:
        ready = manager.run_cmd("si_cl1", f"{command} 5001 192.168.1.1", 180)
        assert f"{protocol.upper()} server started on port 5001" in ready, ready
        yield
    finally:
        stopped = manager.run_cmd("si_cl1", f"{command} stop", 180)
        assert f"{protocol.upper()} server stopped" in stopped, stopped


def _download(manager, protocol, options, streams):
    with _zperf_server(manager, protocol):
        cursor = len(manager.read_log("si_cl1"))
        # The 8 MiB transfer alone can take 90 guest seconds on a loaded QVP.
        qvp_tcp = protocol == "tcp" and manager.platform_config["type"] == "qbox"
        limit = 600 if qvp_tcp else 90
        client = manager.run_cmd("ap", f"timeout {limit} iperf -c 192.168.1.1 {options}", 1200)
        # The CL1 shell redraws its prompt between fields. Wait for the last
        # line of every asynchronous report before stopping the receiver.
        rc, server = manager._capture("si_cl1", cursor, lambda log: (0, log)
            if len(re.findall(r"rate:[^\n]*[KM]bps", log)) >= streams else None,
            time.monotonic() + 400)
        assert rc == 0, (client, server)
        if protocol == "udp":
            assert client.count("Server Report:") == streams, client
            totals = _check_udp_report(client, streams)
            assert server.count("End of session!") == streams, server
            received = re.findall(r"received packets:\s*(\d+)", server)
            assert sorted(map(int, received)) == totals, server
            for field in ("nb packets lost", "nb packets outorder"):
                assert re.findall(rf"{field}:\s*(\d+)", server) == ["0"] * streams, server
        else:
            assert "TCP session ended" in server, server
            assert re.search(r"\b8\.0+ MBytes\s+[\d.]+ [KMG]bits/sec", client), client


def test_hipc_udp_oversize_recovery(session_manager):
    # CL1 has no IPv4 reassembly. Check Linux stability and subsequent delivery.
    run = session_manager.run_cmd
    start = int(run("ap", "dmesg | wc -l", 120))
    with _zperf_server(session_manager, "udp"):
        client = run("ap", "timeout 30 iperf -u -c 192.168.1.1 -t 3 -b 100K -l 2500", 600)
        assert re.search(r"Sent [1-9]\d* datagrams", client), client
    run("ap", "ping -c 1 -W 10 192.168.1.1", 300)
    kernel = run("ap", f"dmesg | tail -n +{start + 1}", 120)
    assert not re.search(r"oops|panic|call trace|BUG:", kernel, re.I), kernel


@pytest.mark.parametrize("protocol", ["udp", "tcp"])
def test_hipc_cl1_to_ap(session_manager, protocol):
    run = session_manager.run_cmd
    udp = protocol == "udp"
    path = run("ap", "mktemp -d /tmp/hipc.XXXXXXXX", 120)
    assert re.fullmatch(r"/tmp/hipc\.[a-zA-Z0-9]{8}", path), path
    try:
        run("ap", (
            f"cd {path} || exit 1; iperf -s -B 192.168.1.2 -P 1 {'-u' if udp else ''} "
            ">log 2>&1 </dev/null & echo $! >pid; "
            "for i in $(seq 1 20); do "
            f"grep -q 'Server listening on {protocol.upper()} port 5001' log && exit 0; "
            "kill -0 $! || break; sleep 1; done; cat log; exit 1"
        ), 300)
        options = "3 1k 100K" if udp else "1 1k"
        client = run("si_cl1", f"zperf {protocol} upload 192.168.1.2 5001 {options}", 900)
        server = run("ap", (
            f"cd {path} || exit 1; for i in $(seq 1 20); do "
            "grep -q 'bits/sec' log && break; sleep 1; done; cat log"
        ), 300)
        assert re.search(r"Num packets:\s*[1-9]\d*\b", client) and "Rate:" in client, client
        assert "connected with 192.168.1.1 " in server, server
        if udp:
            assert re.search(r"Num packets lost:\s*0\b", client), client
            assert re.search(r"Num packets out order:\s*0\b", client), client
            total, = _check_udp_report(server, 1)
            assert re.search(rf"Num packets:\s*{total}\s+\({total}\)", client), client
        else:
            assert re.search(r"Num errors:\s*0\b", client), client
            assert re.search(r"\b[1-9][\d.]* [KMG]bits/sec", server), server
    finally:
        run("ap", (
            f"cd {path} || exit 1; p=$(cat pid); "
            'if [ "$(readlink /proc/$p/fd/1)" = "$PWD/log" ]; then kill -INT "$p"; fi; '
            f"rm -f log pid; rmdir {path}"
        ), 120)
