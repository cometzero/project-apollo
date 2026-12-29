# SPDX-License-Identifier: MIT
"""QVP validation guest only. Access the OP-TEE AVB early TA via Linux TEE UAPI."""

import ctypes
import fcntl
import glob
import os
import struct
import sys

if not __debug__:
    raise RuntimeError("validation requires Python assertions")


def call(dev, cmd, fmt, *fields):
    blob = struct.pack(fmt, *fields)
    buf = ctypes.create_string_buffer(blob)
    fcntl.ioctl(dev, cmd, struct.pack("=QQ", ctypes.addressof(buf), len(blob)))
    return struct.unpack_from(fmt, buf)


def invoke(dev, sid, write=False, value=0):
    # Slot 1. VALUE_INPUT slot and VALUE_INPUT/OUTPUT 64-bit rollback index.
    rsp = call(
        dev,
        0x8010A403,
        "=6I8Q",
        int(write),
        sid,
        0,
        0,
        0,
        2,
        1,
        1,
        0,
        0,
        1 if write else 2,
        value >> 32,
        value & 0xFFFFFFFF,
        0,
    )
    val = (rsp[11] << 32) | rsp[12]
    print(
        "TA",
        "write" if write else "read",
        hex(rsp[3]),
        "origin",
        rsp[4],
        "index",
        value if write else val,
        flush=True,
    )
    return rsp[3], val


def verify(dev, mode, value):
    uuid = bytes.fromhex("023f8f1a292a432b8fc4de8471358067")
    reply = call(dev, 0x8010A402, "=16s16s6I", uuid, bytes(16), 0, 0, 0, 0, 0, 0)
    _, _, _, _, sid, rc, origin, _ = reply
    print("AVB open", hex(rc), "origin", origin, flush=True)
    assert rc == 0
    try:
        rc, before = invoke(dev, sid)
        if mode == "foreign":
            assert rc in (0xFFFF0008, 0xF0100003, 0xFFFF000F), hex(rc)
            return
        assert rc == 0
        if mode == "fresh":
            assert before == 0
            assert invoke(dev, sid, True, value)[0] == 0
            assert invoke(dev, sid) == (0, value)
        else:
            assert mode == "reuse" and before == value
        assert invoke(dev, sid, True, value - 1)[0] == 0xFFFF000F
        assert invoke(dev, sid) == (0, value)
    finally:
        fcntl.ioctl(dev, 0x8004A405, struct.pack("=I", sid))


if __name__ == "__main__":
    assert len(sys.argv) == 3 and sys.argv[1] in ("fresh", "reuse", "foreign")
    assert os.uname().nodename == "apollo-qvp"
    paths = glob.glob("/sys/class/rpmb/rpmb*")
    print("RPMB", list(map(os.path.realpath, paths)), flush=True)
    assert len(paths) == 1 and "/ufs_rpmb0/" in os.path.realpath(paths[0])
    serial = glob.glob(
        "/sys/bus/platform/devices/*ufs/string_descriptors/serial_number"
    )
    assert len(serial) == 1 and open(serial[0]).read().strip() == "ApolloUFS", serial
    print("UFS serial ApolloUFS", flush=True)
    for path in sorted(glob.glob("/dev/tee[0-9]*")):
        with open(path, "rb+", buffering=0) as dev:
            version = struct.unpack("=3I", fcntl.ioctl(dev, 0x800CA400, bytes(12)))
            if version[0] != 1:
                continue
            route = (
                open("/sys/class/tee/" + os.path.basename(path) + "/rpmb_routing_model")
                .read()
                .strip()
            )
            print(path, "OP-TEE RPMB route", route, flush=True)
            assert route == "kernel"
            verify(dev, sys.argv[1], int(sys.argv[2]))
            print("AVB_PROBE_OK", sys.argv[1])
            break
    else:
        raise RuntimeError("no OP-TEE device")
