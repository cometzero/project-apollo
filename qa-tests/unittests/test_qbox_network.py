from __future__ import annotations

import json
from pathlib import Path
import socket

from apollo_validation.qbox_runner import platform_network_server


def _request(port: int, path: str) -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=1.0) as stream:
        stream.sendall(
            f"GET {path} HTTP/1.0\r\nHost: 10.0.2.100\r\n\r\n".encode()
        )
        response = bytearray()
        while chunk := stream.recv(4096):
            response.extend(chunk)
    return bytes(response)


def test_platform_network_server_serves_exact_body_and_cleans_up(
    tmp_path: Path,
) -> None:
    log_path = tmp_path / "network.jsonl"

    with platform_network_server(log_path) as forward:
        assert forward.guest_endpoint == (
            "http://10.0.2.100:18080/apollo-qbox-net"
        )
        response = _request(forward.host_port, "/apollo-qbox-net")
        assert response.endswith(b"APOLLO_QBOX_NET_OK")
        host_port = forward.host_port

    with socket.socket() as probe:
        assert probe.connect_ex(("127.0.0.1", host_port)) != 0
    records = [json.loads(line) for line in log_path.read_text().splitlines()]
    assert [record["event"] for record in records] == [
        "server-started",
        "request-served",
        "server-stopped",
    ]


def test_platform_network_server_rejects_wrong_path(tmp_path: Path) -> None:
    with platform_network_server(tmp_path / "network.jsonl") as forward:
        response = _request(forward.host_port, "/wrong")

    assert b" 404 " in response
    assert not response.endswith(b"APOLLO_QBOX_NET_OK")


def test_opencl_disabled_by_default(tmp_path):
    with platform_network_server(tmp_path / "network.jsonl") as forward:
        values = "1,2,3,4,5,6,7,8"
        assert b" 404 " in _request(forward.host_port, f"/opencl/{values}/{values}")


def test_opencl_accepts_only_fixed_gpu_workloads(tmp_path, monkeypatch):
    from apollo_validation import qbox_opencl

    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return qbox_opencl.subprocess.CompletedProcess(command, 0, stdout=b"output")

    monkeypatch.delenv("QVP_OPENCL_RUNNER", raising=False)
    monkeypatch.setattr(qbox_opencl.subprocess, "run", run)
    demos = qbox_opencl.OpenCLDemos(tmp_path)
    calls.clear()
    values = "-1,2,3,4,5,6,7,8"
    for bad in ("1", values + ",9", "100" + values[2:], values + "/extra", values + "?"):
        assert demos.run(f"/opencl/{values}/{bad}")[0] == 400
    assert not calls
    assert demos.run(f"/opencl/{values}/{values}") == (200, b"output" * 3)
    assert [cmd[0].name for cmd in calls] == ["helloworld", "simple-example", "matrix-multiply"]
    assert calls[-1][-4:] == ["-mat_a", values, "-mat_b", values]


def test_opencl_failed_gpu_never_returns_results(tmp_path, monkeypatch):
    from apollo_validation import qbox_opencl

    def absent(*args, **kwargs):
        raise FileNotFoundError("no GPU runtime")

    with monkeypatch.context() as setup:
        setup.setattr(qbox_opencl.subprocess, "run", lambda *a, **kw: None)
        demos = qbox_opencl.OpenCLDemos(tmp_path)
    monkeypatch.setattr(qbox_opencl.subprocess, "run", absent)
    for _ in range(2):
        status, body = demos.run("/opencl" + "/1,2,3,4,5,6,7,8" * 2)
        assert status == 502
        assert b"Kernel result" not in body


def test_opencl_reuses_guestfwd_host_stream(tmp_path, monkeypatch):
    from http.client import HTTPConnection
    from apollo_validation import qbox_network

    class Demos:
        def __init__(self, directory):
            pass

        def run(self, path):
            return 200, path.encode()

    monkeypatch.setattr(qbox_network, "OpenCLDemos", Demos)
    with platform_network_server(tmp_path / "network.jsonl", opencl=True) as forward:
        connection = HTTPConnection("127.0.0.1", forward.host_port, timeout=2)
        connection.connect()
        stream = connection.sock
        try:
            for path in ("/opencl/first", "/opencl/second"):
                connection.request("GET", path)
                assert connection.getresponse().read() == path.encode()
                assert connection.sock is stream
        finally:
            connection.close()
