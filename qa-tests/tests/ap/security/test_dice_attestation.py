# SPDX-FileCopyrightText: Copyright 2026 Arm Limited and/or its affiliates
# SPDX-License-Identifier: MIT
"""QVP adaptation of the Arm v2.3 DICE boot and BCC handover checks."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import runpy
import shlex
import socket

import pytest

from test_automation.checks.profiles import run_ap_command

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("security"),
              pytest.mark.image("product-only")]

NODE = "/proc/device-tree/reserved-memory/open-dice@80008000"
ERRORS = (
    "failed open a communication channel between ap and rse",
    "failed to record in dpe image id",
    "dpe_derive_context failed",
    "failed to get the certificate chain from dpe",
    "failed to create a bcc blob from the certificate chain",
    "bcc creation failed - no attestation evidence will be passed to linux",
    "exceeds reserved memory size",
)


def test_dice_cold_boot(session_manager):
    secure = session_manager.read_log("secure")
    assert "SDS reset syndrome = 0x0" in secure
    assert not [error for error in ERRORS if error in secure.lower()]
    assert "open-dice@80008000" in session_manager.read_log("ap")


def test_dice_handover(platform_base_obj):
    reg = run_ap_command(platform_base_obj, f"od -An -tx1 -v {NODE}/reg")
    assert bytes.fromhex(reg) == bytes.fromhex("0000000080008000 0000000000002000")
    compatible = run_ap_command(platform_base_obj, f"tr -d '\\000' < {NODE}/compatible")
    assert compatible == "google,open-dice"
    run_ap_command(platform_base_obj, f"test -f {NODE}/no-map && test -c /dev/open-dice0 "
                   "&& test -L /sys/class/misc/open-dice0/device/driver")


def test_dice_image_components(platform_base_obj):
    output = run_ap_command(platform_base_obj,
                            "test -x /root/dump-bcc && test -x /root/dice-bcc-client.py "
                            "&& python3 -c 'from cryptography.fernet import Fernet' "
                            "&& python3 /root/dice-bcc-client.py --help")
    assert "--host_address" in output and "--port" in output


def _with_writable_root(platform, command):
    # The product rootfs is immutable. Shadow only /root in a private mount namespace.
    script = (
        "set -e; mount --make-rprivate /; cd /root; "
        "mount -t tmpfs -o mode=0700,nosuid,nodev tmpfs /root; "
        "cp ./dump-bcc ./dice-bcc-client.py /root/; cd /root; " + command
    )
    return run_ap_command(platform, "python3 -c 'import os,sys; os.unshare(os.CLONE_NEWNS); "
                          "os.execl(\"/bin/sh\", \"sh\", \"-c\", sys.argv[1])' " + shlex.quote(script))


def test_dice_bcc_repeat_read(platform_base_obj):
    # Never send raw attestation data to the UART or test report.
    output = _with_writable_root(platform_base_obj, (
        "for name in first second; do ./dump-bcc >dump.log; head -n 2 dump.log; "
        "mv bcc.blob $name; wc -c < $name; done; cmp -s first second"
    ))
    sizes = re.findall(r"reserved-memory section is (\d+) bytes.*?BCC blob is (\d+) bytes"
                       r"[^\n]*\n\s*(\d+)", output, re.S)
    assert len(sizes) == 2, output
    for region, reported, actual in sizes:
        assert int(region) == 8192 and 0 < int(reported) <= 8192, output
        assert reported == actual, output


def test_dice_unavailable_server(platform_base_obj):
    _with_writable_root(platform_base_obj, (
        "if python3 ./dice-bcc-client.py -a 127.0.0.1 -p 0 >client.log 2>&1; then exit 1; fi; "
        "grep -qF ConnectionRefusedError client.log; "
        "! grep -Eq 'Connected to server|Decrypting|decrypted' client.log"
    ))


def test_dice_demo_decryption(platform_base_obj, monkeypatch):
    """Use the Arm Cfg2 format checker and demo key over QBox user networking."""
    if platform_base_obj.target != "qbox":
        pytest.skip("QBox-only DICE demo needs the host alias 10.0.2.2")
    pytest.importorskip("cbor2")
    host = (Path(__file__).resolve().parents[4] / "sw-ref-stack/yocto/"
            "meta-arm-auto-solutions/recipes-demos/dice/files/host")
    monkeypatch.syspath_prepend(str(host))
    demo = runpy.run_path(str(host / "dice-bcc-server.py"))
    size = int(_with_writable_root(platform_base_obj, "./dump-bcc >/dev/null; wc -c < bcc.blob"))
    assert 0 < size <= demo["SOCK_BUF_SIZE"]

    def serve(listener):
        conn, _ = listener.accept()
        with conn, conn.makefile("rb") as stream:
            conn.settimeout(30)
            assert stream.read(len(b"bcc-blob-raw")) == b"bcc-blob-raw"
            conn.sendall(b"bcc-blob-raw-ACK")
            # A single TCP recv can return just the first segment on QVP.
            data = stream.read(size)
            assert len(data) == size
            valid = demo["CertChainDecoder"](data, True, True).check_format()
            conn.sendall(b"secret-key")
            assert stream.read(len(b"secret-key-ACK")) == b"secret-key-ACK"
            conn.sendall(demo["SECRET_KEY"].encode() if valid else b"ERROR")
            return valid

    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
        listener.bind(("127.0.0.1", 0))
        listener.settimeout(60)
        listener.listen(1)
        result = pool.submit(serve, listener)
        port = listener.getsockname()[1]
        output = _with_writable_root(platform_base_obj, (
            f"timeout 60 python3 ./dice-bcc-client.py -a 10.0.2.2 -p {port} >client.log 2>&1; "
            "grep -Fxq \"Hey, here's a secret message. Read it, and pass it on.\" client.log "
            "&& echo decrypted"
        ))
        assert result.result() and "decrypted" in output
