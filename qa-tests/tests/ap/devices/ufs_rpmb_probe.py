# SPDX-License-Identifier: MIT
"""Linux AArch64 SG_IO probe for an isolated Apollo QVP UFS RPMB image."""
import ctypes
import fcntl
import hmac
import os
from pathlib import Path
import struct
import sys

# Test fixture for a throw-away emulator state. Never use on real media.
KEY = b"Apollo QVP disposable RPMB test!".ljust(32, b"!")[:32]
PAYLOAD = bytes(range(256)) + bytes(reversed(range(256)))
HEADER = struct.Struct("@iiBBHIQQQIIiQBBBBHHiII4x")


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def find_device():
    paths = list(Path("/sys/class/scsi_device").glob("*:0:0:49476/device"))
    check(len(paths) == 1, "expected one UFS RPMB W-LUN (0xc144)")
    path = paths[0]
    check((path / "vendor").read_text().strip() == "QEMU" and
          (path / "model").read_text().strip() == "QEMU UFS",
          "refusing to touch a non-QEMU device")
    sg, = (path / "scsi_generic").glob("sg*")
    return "/dev/" + sg.name


def transfer(fd, buf, write):
    size = len(buf)
    cdb = ctypes.create_string_buffer(struct.pack(">BBHHIH",
        0xb5 if write else 0xa2, 0xec, 1, 0, size, 0))
    sense = ctypes.create_string_buffer(64)
    data = ctypes.create_string_buffer(buf, size)
    addr = ctypes.addressof
    hdr = bytearray(HEADER.pack(ord("S"), -2 if write else -3, 12, 64, 0,
        size, addr(data), addr(cdb), addr(sense), 30000, 0, 0, 0,
        0, 0, 0, 0, 0, 0, 0, 0, 0))
    fcntl.ioctl(fd, 0x2285, hdr, True)
    status, _, _, slen, host, driver, resid, _, info = HEADER.unpack(hdr)[13:]
    check(not (status or host or driver or resid or info & 1),
          f"SG_IO {status=} {host=} {driver=} {resid=} sense={sense.raw[:slen].hex()}")
    return data.raw


def frame(op, data=bytes(256), nonce=bytes(16), count=0, mac=bytes(32)):
    return struct.pack(">196x32s256s16sIHHHH", mac, data, nonce,
                       0, 0, count, 0, op)


def sign(data):
    return hmac.digest(KEY, b"".join(data[i+228:i+512]
                       for i in range(0, len(data), 512)), "sha256")


def exchange(fd, op, outgoing, result=0, frames=1, nonce=None):
    transfer(fd, outgoing, True)
    if op in (1, 3):
        transfer(fd, frame(5), True)
    incoming = transfer(fd, bytes(frames * 512), False)
    for off in range(0, len(incoming), 512):
        block = incoming[off:off+512]
        check(struct.unpack(">HH", block[508:]) == (result, op << 8),
              f"unexpected RPMB response op={op} tail={block[500:].hex()}")
        if nonce is not None:
            check(block[484:500] == nonce, "nonce mismatch")
    if op != 1 and result != 7:
        check(hmac.compare_digest(sign(incoming), incoming[-316:-284]), "MAC mismatch")
    return incoming


def counter(fd, no_key=False):
    nonce = os.urandom(16)
    r = exchange(fd, 2, frame(2, nonce=nonce), 7 if no_key else 0, nonce=nonce)
    return int.from_bytes(r[500:504], "big")


def run(fd, mode):
    if mode != "--verify-disposable-qemu":
        check(counter(fd, True) == 0, "expected fresh test image")
        print("PASS RPMB no key, counter=0, nonce echo", flush=True)
        if mode == "--no-key":
            return
        exchange(fd, 1, frame(1, mac=KEY))
        check(counter(fd) == 0, "counter after key programming")
        print("PASS RPMB key programming and authenticated counter", flush=True)
        packet = frame(3, PAYLOAD[:256], count=2) + frame(3, PAYLOAD[256:], count=2)
        exchange(fd, 3, packet, result=2)
        packet = packet[:708] + sign(packet) + packet[740:]
        exchange(fd, 3, packet)
        exchange(fd, 3, packet, result=3)
        print("PASS RPMB 2-block write, invalid MAC and stale counter rejected", flush=True)
    check(counter(fd) == 1, "counter after data write")
    nonce = os.urandom(16)
    data = exchange(fd, 4, frame(4, nonce=nonce, count=2), frames=2, nonce=nonce)
    check(data[228:484] + data[740:996] == PAYLOAD, "readback mismatch")
    print("PASS RPMB signed 2-block data, nonce and counter=1", flush=True)


if __name__ == "__main__":
    mode = sys.argv[1:] or ["--no-key"]
    check(mode in (["--initialize-disposable-qemu"], ["--verify-disposable-qemu"],
                   ["--no-key"]), "use --no-key, --initialize-disposable-qemu or --verify-disposable-qemu")
    check(HEADER.size == 88, "expected 64-bit Linux sg_io_hdr")
    dev = find_device()
    print("RPMB", dev, mode[0], flush=True)
    with open(dev, "r+b", buffering=0) as sg:
        run(sg.fileno(), mode[0])
