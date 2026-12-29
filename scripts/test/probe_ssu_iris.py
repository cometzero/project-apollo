#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise the CL0 SSU on a disposable paused Cfg2 FVP. Resets the model."""
import argparse
import sys
from pathlib import Path


def probe(model):
    if model.is_running:
        raise RuntimeError("Expected a paused FVP")
    cpu = model.get_target("component.RD_ASD.css.smb.si.cluster0.cpu0")
    access = dict(memory_space="Physical Memory (Secure)", size=4, count=1)
    ssu, fmu = 0x2A500000, 0x2A510000

    def read(address):
        return int.from_bytes(cpu.read_memory(address, **access), "little")

    def write(base, offset, value):
        key = 0x804 if base == ssu else 0x8BFC
        cpu.write_memory(base + key, 0xBE, do_side_effects=True, **access)
        cpu.write_memory(base + offset, value, do_side_effects=True, **access)

    def check(step, state, error=0, critical=0, noncritical=0):
        observed = tuple(read(a) for a in (ssu + 0x808, ssu + 0x10, fmu + 0x10, fmu + 0x50))
        print(step, *(f"{v:#010x}" for v in observed), flush=True)
        expected = state, error, critical, noncritical
        if observed != expected:
            raise AssertionError(f"{step} expected {expected}, got {observed}")

    print("step SYS_STATUS ERR_STATUS FMU0 FMU1")
    check("TEST", 1)
    if read(ssu + 0x800) != 0x71:
        raise RuntimeError("Expected SSU reset masks")
    write(ssu, 0x810, 0)
    check("SAFE", 2)
    # Root FMU records 1 and 0 are non-critical and critical respectively.
    write(fmu, 0x48, 0x2119)
    write(fmu, 0x8008, 0x2180)
    check("NCR-masked", 2, noncritical=0x60001001)
    write(fmu, 0x8008, 0x18C)
    write(fmu, 0x50, 0x60000000)
    write(ssu, 0x800, 0x73)
    write(fmu, 0x8008, 0x2180)
    check("NCR", 4, 0x40001001, noncritical=0x60001001)
    write(fmu, 0x8008, 0x18C)
    write(fmu, 0x50, 0x60000000)
    check("NCR-ack", 4, 0x40001001)
    write(ssu, 0x10, 1 << 30)
    check("NCR-W1C", 4)
    for action, state in ((0, 4), (0, 2), (1, 4), (0, 2)):
        write(ssu, 0x810, action)
        check(f"SW-{action}", state)
    write(fmu, 0x08, 0x2119)
    write(fmu, 0x8000, 0x2180)
    check("CR", 8, 0x40001001, critical=0x40081001)
    write(fmu, 0x8000, 0x18C)
    write(fmu, 0x10, 0x40080000)
    check("CR-ack", 8, 0x40001001)
    write(ssu, 0x10, 1 << 30)
    check("CR-W1C", 8)
    for action in (0, 1):
        write(ssu, 0x810, action)
        check(f"CR-SW-{action}", 8)
    model.reset(allow_partial_reset=True)
    check("reset", 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iris-python", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.iris_python))
    from iris.debug import Model

    fvp = Model.NewNetworkModel("localhost", args.port, timeoutInMs=90000, synchronous=False)
    try:
        probe(fvp)
    finally:
        fvp.release()
