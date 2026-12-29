# SPDX-License-Identifier: MIT
import base64
import json
import os
import random
import re
import shutil
import socket
import stat
import struct
import subprocess
import sys
import zlib
from pathlib import Path

from test_automation.targets.qbox.networking import AP_SHELL, QBoxNetworkManager

if not __debug__:
    raise RuntimeError("validation requires Python assertions")


def counter(path):
    if not path.exists():
        return None
    st = path.lstat()
    assert (
        stat.S_ISREG(st.st_mode)
        and st.st_nlink == 1
        and stat.S_IMODE(st.st_mode) == 0o600
        and st.st_size == 1049600
    )
    values = []
    with path.open("rb") as dev:
        for bank in (0, 524800):
            dev.seek(bank)
            magic, n = struct.unpack(">8sI", dev.read(12))
            if magic == b"QEMURPM1":
                values.append(n)
            else:
                assert not magic.strip(b"\0") and not n
    return max(values, default=None)


def run(out, mode, series):
    assert re.fullmatch("[a-z0-9-]+", series) and mode in ("fresh", "foreign", "reuse")
    run_dir = out / (series + "-" + mode)
    assert not run_dir.exists()
    state = out / (series + ("-mismatch" if mode == "foreign" else "-state"))
    if mode != "reuse":
        state.mkdir(mode=0o700)
        (state / "index").write_text(str(random.randrange(1 << 32, 1 << 48)))
    assert state.resolve().parent == out and not state.is_symlink()
    value = int((state / "index").read_text())
    image = state / "ufs-rpmb.img"
    if mode == "foreign":
        raw = out / "base/target/run-0001/state/ufs-rpmb.img"
        assert counter(raw) == 1 and not image.exists()
        shutil.copyfile(raw, image)
    initial = counter(image)
    if mode == "fresh":
        assert not image.exists()
    elif mode == "reuse":
        assert initial and (out / (series + "-fresh.pass")).exists()
    else:
        assert initial == 1
    print("Starting", mode, "initial RPMB counter", initial, flush=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    os.environ["SSH_PORT"] = str(port)
    os.environ["QBOX_APOLLO_NETDEV"] = f"type=user,hostfwd=tcp:127.0.0.1:{port}-:22"
    run_dir.mkdir(mode=0o700)
    fifo = run_dir / "primary-uart-input.fifo"
    os.mkfifo(fifo, 0o600)
    os.environ["QBOX_RDASPEN_PRIMARY_UART_READ_FILE"] = str(fifo)
    mgr = QBoxNetworkManager({"image": "product", "boot_timeout": 120})
    with (out / (run_dir.name + ".log")).open("w") as log:
        proc = subprocess.Popen(
            ["bash", out / "boot.sh", run_dir.name, state.name],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            mgr.bind(run_dir, port, lambda: proc.poll() is None)
            mgr.connect()
            prompt = r"(?m)apollo-qvp login:|" + AP_SHELL.removeprefix("(?m)")
            assert mgr.wait_for_prompt_in_log("ap", prompt, 1300, regex=True), (
                "login failed"
            )
            mgr.login_primary()
            print("login", mode, "counter", counter(image), flush=True)
            diag = "findmnt -n -o SOURCE /; dmesg | grep -Ei 'optee|rpmb|ufs-qemu' | tail -20; ls -l /sys/class/rpmb/; cat /sys/class/tee/tee*/rpmb_routing_model /sys/bus/platform/devices/*ufs/string_descriptors/serial_number; true"
            rc, info = mgr.execute_command_with_prompt_capture("ap", diag, 90)
            print(info, flush=True)
            assert rc == 0 and "/dev/sda2" in info and "region 0 registered" in info
            payload = base64.b64encode(
                zlib.compress((out / "avb.py").read_bytes(), 9)
            ).decode()
            cmd = f"""python3 -u -c 'import zlib,base64;exec(zlib.decompress(base64.b64decode("{payload}")))' {mode} {value}"""
            assert len(cmd) < 3600
            rc, output = mgr.execute_command_with_prompt_capture("ap", cmd, 240)
            print(output, flush=True)
            assert rc == 0 and "AVB_PROBE_OK " + mode in output, rc
            rc, _ = mgr.execute_command_with_prompt_capture("ap", "sync", 90)
            assert rc == 0
        finally:
            mgr.disconnect()
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=60)
    secure = mgr.read_log("secure")
    print(
        "\n".join(line[:150] for line in secure.splitlines() if "RPMB:" in line),
        flush=True,
    )
    assert "User mode undef-abort" not in secure and "Panic" not in secure
    final = counter(image)
    if mode == "foreign":
        assert "authentication MAC mismatch" in secure
        assert "provisioning selected" not in secure and final == initial
        assert subprocess.run(["cmp", "-s", image, raw]).returncode == 0
    elif mode == "fresh":
        assert (
            secure.count("provisioning selected device") == 1
            and "authenticated UFS, counter 0" in secure
        )
        assert final and final > 0
    else:
        assert (
            "provisioning selected device" not in secure
            and "existing key verified" in secure
        )
        # rpmb_fs_setup() rewrites block zero once per boot to invalidate stale requests.
        assert "authenticated UFS, counter " + str(initial) in secure
        assert final == initial + 1, (initial, final)
    summary = dict(mode=mode, before=initial, after=final, result="PASS")
    (out / (run_dir.name + ".pass")).write_text(json.dumps(summary) + "\n")
    print(summary, flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    run(Path(os.environ["OUT"]).resolve(), *sys.argv[1:])
