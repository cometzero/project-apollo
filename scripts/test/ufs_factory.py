#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise blank UFS provisioning in disposable Apollo QVP sessions only."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "hsoc-stack/yocto/meta-hsoc-bsp/lib/ufs"))
import provision  # noqa: E402

DEPLOY = ROOT / "build/tmp/deploy/images/apollo-qvp"
NAME = "nexios-image-apollo-qvp"


def blank(directory, counts):
    directory.mkdir(mode=0o700)
    for index, count in enumerate(counts):
        if count == 0:
            raise ValueError("factory test requires the capsule LU")
        with (directory / f"lu{index}.raw").open("xb") as stream:
            stream.truncate(count * provision.QVP_AU)
    with (directory / "config.raw").open("xb") as stream:
        stream.truncate(512)


def flash(directory, images):
    # Only our newly-created, private regular files. Reopen after QBox exits.
    for index, source in enumerate(images):
        dest = directory / f"lu{index}.raw"
        size = dest.stat().st_size
        if (dest.is_symlink() or not dest.is_file() or dest.stat().st_nlink != 1
                or source.stat().st_size > size):
            raise ValueError(f"unexpected backing for LU{index}")
        with dest.open("r+b") as out, source.open("rb") as data:
            fcntl.lockf(out, fcntl.LOCK_EX | fcntl.LOCK_NB)
            shutil.copyfileobj(data, out, length=1024 * 1024)
        subprocess.run(["cmp", "-n", str(source.stat().st_size), source, dest], check=True)
        if index == 0 and source.stat().st_size != size:
            # Keep the ESP/rootfs positions but move the backup GPT to the last LBA.
            cmd = ["sfdisk", "--sector-size", "4096"]
            subprocess.run([*cmd, "--relocate", "gpt-bak-std", dest], check=True)
            subprocess.run([*cmd, "--verify", dest], check=True)
        print(f"LU{index} image readback OK", flush=True)


def boot(work, stage, plan, timeout):
    out = work / stage
    uart = work / f"{stage}.in"
    uart.touch(exist_ok=False)
    env = dict(os.environ, QBOX_APOLLO_UFS_FACTORY=str(work / "media"),
               QBOX_RDASPEN_PRIMARY_UART_READ_FILE=str(uart),
               QBOX_APOLLO_NETDEV="type=user")
    cmd = [ROOT / "run_qbox_yocto.sh", "--headless", "--multi-session",
           "--out-dir", out, "--rse-state-dir", work / "state",
           "--timeout", str(timeout)]
    cmd.append("--exit-after-pass" if stage == "boot" else "--foreground-runtime")
    with (work / f"{stage}.log").open("wb") as log:
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    print(f"{stage} started in {out}", flush=True)
    deadline = time.monotonic() + timeout
    console = out / "qbox-primary-console.log"
    offset = 0

    def wait(pattern):
        nonlocal offset
        while time.monotonic() < deadline:
            text = console.read_bytes() if console.exists() else b""
            match = re.search(pattern, text[offset:])
            if match:
                reply = text[offset:offset + match.end()]
                offset += match.end()
                return reply
            if proc.poll() is not None:
                break
            time.sleep(0.05)
        raise RuntimeError(f"{stage} missing {pattern!r} in {console}")

    def send(line):
        with uart.open("ab") as stream:
            stream.write(line.encode() + b"\n")
        return wait(rb"=> ")

    def load(data):
        for i, (word,) in enumerate(struct.iter_unpack("<I", data)):
            send(f"mw.l {0x90000000 + 4*i:x} {word:x}")

    try:
        if stage == "boot":
            wait(b"Boot W-LU 0xb0 verified BootLU0")
            wait(b"SMP: Total of 4 processors activated")
            wait(rb"EXT4-fs \(sda2\): mounted filesystem")
            wait(b"apollo-qvp login:")
            if proc.wait(timeout=60):
                raise RuntimeError(f"launcher failed, see {work}/boot.log")
            return
        wait(b"Hit any key to stop autoboot")
        send("")
        info = send("ufs info")
        if b"UFS: AU=" not in info:
            raise RuntimeError(info)
        if stage == "apply":
            if b"LUs=0, lock=0" not in info:
                raise RuntimeError(f"expected blank, unlocked controller: {info}")
            load(plan[:-1] + bytes([plan[-1] ^ 1]))
        elif stage == "verify":
            # A valid CRC must not allow removal of an existing capsule LU.
            counts = list(struct.unpack_from(">4I", plan, 8))
            counts[3] = 0
            load(provision.plan(provision.QVP_AU, counts))
        if stage in ("apply", "verify"):
            if b"UFS provision apply failed" not in send("ufs provision apply 90000000 1c"):
                raise RuntimeError("bad or conflicting plan was not rejected")
            print(f"{stage}: invalid or conflicting plan rejected", flush=True)
        load(plan)
        actions = {"apply": ("check", "apply"), "verify": ("verify", "apply"),
                   "select": ("select-b", "select-a")}
        for action in actions[stage]:
            reply = send(f"ufs provision {action} 90000000 {len(plan):x}")
            if f"UFS provision {action} OK".encode() not in reply:
                raise RuntimeError(reply)
            if stage == "verify" and b"power cycle" in reply:
                raise RuntimeError("identical plan was written twice")
            print(f"{stage}: {action} OK", flush=True)
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=60)


def main():
    # A background shell can ignore SIGINT. The foreground runner forwards
    # shutdown with SIGINT to the runtime that owns the QBox process.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=900, help="seconds per boot")
    args = parser.parse_args()
    manifest = json.loads((DEPLOY / f"{NAME}.ufs.json").read_text())
    counts = provision.allocation(manifest)
    plan = (DEPLOY / f"{NAME}.ufs-plan.bin").read_bytes()
    if plan != provision.plan(provision.QVP_AU, counts):
        raise ValueError("plan does not match deployed UFS manifest")
    images = []
    for unit in manifest["logical_units"]:
        src = (DEPLOY / unit["file"]).resolve(strict=True)
        if src.parent != DEPLOY or not src.is_file() or src.stat().st_size != unit["bytes"]:
            raise ValueError(f"inconsistent media {src}")
        images.append(src)
    work = Path(tempfile.mkdtemp(prefix="ufs-factory-", dir=ROOT / "build/qbox-apollo-qvp"))
    blank(work / "media", counts)
    boot(work, "apply", plan, args.timeout)
    if (work / "media/config.raw").read_bytes()[:4] != b"UFS1":
        raise RuntimeError("no persisted UFS descriptor")
    boot(work, "verify", plan, args.timeout)
    flash(work / "media", images)
    boot(work, "select", plan, args.timeout)
    boot(work, "boot", plan, args.timeout)
    print(f"PASS factory provisioning and cold boot {work}")


if __name__ == "__main__":
    main()
