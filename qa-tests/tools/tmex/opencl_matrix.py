#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Run the installed OpenCL CTS GPU rows independently, keeping each test's JSON."""

import argparse
from collections import Counter
import csv
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import time


ROOT = Path("/usr/bin/opencl_test_conformance")
GPU = "CL_DEVICE_TYPE_GPU"
GPU_FAULT = re.compile(
    r"(?im)^.*(?:panthor .*?(?:FW ping timeout|CS_FATAL:|GLB_FATAL_STATUS:|GPU Fault |"
    r"Unhandled Page fault in AS|device coredump file|FW (?:fast|slow) reset failed|"
    r"FATAL error occurred|job timeout:)|panfrost_batch_submit failed:).*$"
)


def gpu_rows(path):
    with path.open(encoding="utf-8") as csv_file:
        for row in csv.reader(csv_file, skipinitialspace=True):
            if not row or row[0].lstrip().startswith("#"):
                continue
            if len(row) == 3:
                device, *row = row
                if device.strip() != GPU:
                    continue
            name, command = row
            yield name.strip(), command.strip()


def verdict(rc, log, results):
    # A GPU reset can be followed by valid JSON and a zero exit status.
    if GPU_FAULT.search(log):
        return "ERROR"
    if rc is None:
        return "TIMEOUT"
    if rc < 0 or rc in (126, 127):
        return "ERROR"
    if rc or "fail" in results.values() or re.search(r"\bFAILED\b", log):
        return "FAIL"
    # Several extension tests return zero and even report JSON passes without running.
    if any(marker in log for marker in (
        "Test not run because GL-CL interop is not supported",
        "Spir extension version 1.2 is not supported",
        "Skipping mipmapped image test.",
    )) or re.search(r"Maximal number of sub-devices on device \S+ is 0\.", log):
        return "UNSUPPORTED"
    if not results or set(results.values()) - {"pass", "skip"}:
        return "ERROR"
    if not re.search(r"Compute Device Name = Mali-TMEx\b", log, re.I):
        return "ERROR"
    return "PASS" if "pass" in results.values() else "SKIP"


def run(root, directory, command, timeout, kernel=None):
    directory.mkdir()
    output = directory / "results.json"
    log = directory / "stdout.log"
    args = shlex.split(command)
    binary = root / args[0]
    if not binary.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"CTS executable outside installation: {binary}")
    env = dict(os.environ, CL_DEVICE_TYPE=GPU, RUSTICL_ENABLE="panthor",
               CL_CONFORMANCE_RESULTS_FILENAME=str(output.resolve()))
    # Match run_conformance.py: SPIR-V paths are relative to the executable.
    with log.open("w") as stream:
        try:
            rc = subprocess.run(["./" + binary.name, *args[1:]], cwd=binary.parent,
                                env=env, stdout=stream, stderr=subprocess.STDOUT,
                                timeout=timeout or None, check=False).returncode
        except subprocess.TimeoutExpired:
            rc = None
        except OSError as exc:
            print(exc, file=stream)
            rc = 127
    text = log.read_text(errors="replace")
    if kernel is not None:
        # The read cursor belongs to this process. Never clear the kernel log.
        with (directory / "kernel.log").open("wb") as trace:
            while record := kernel.read(65536):
                trace.write(record)
        text += "\n" + (directory / "kernel.log").read_text(errors="replace")
    results = {}
    if output.exists():
        try:
            data = json.loads(output.read_bytes())
            if isinstance(data, dict) and isinstance(data.get("results"), dict):
                results = data["results"]
        except (ValueError, UnicodeError):
            pass
    if any(not isinstance(status, str) for status in results.values()):
        results = {}
    status = verdict(rc, text, results)
    counts = Counter(results.values())
    return status, rc, counts["pass"], counts["fail"], counts["skip"]


def write_summary(directory, rows, completed):
    # An interrupted run still has a full inventory. Publish only complete files.
    pending = directory / "summary.tmp"
    with pending.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("index", "name", "command", "status", "rc", "pass", "fail", "skip", "seconds"))
        for i, row in enumerate(rows, 1):
            result = completed.get(i, ("NOT_RUN", "", "", "", "", ""))
            writer.writerow((i, *row, *result))
    pending.replace(directory / "summary.csv")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new directory for logs and summary.csv")
    parser.add_argument("groups", type=int, nargs="*", help="one-based GPU row numbers (default all)")
    parser.add_argument("--timeout", type=int, default=0, help="seconds per command, 0 for no limit")
    args = parser.parse_args()
    rows = list(gpu_rows(ROOT / "opencl_conformance_tests_full.csv"))
    if len(rows) != 62:
        parser.error(f"expected 62 GPU commands in CTS 2025.04.14, got {len(rows)}")
    if args.timeout < 0 or any(i < 1 or i > len(rows) for i in args.groups):
        parser.error("out of range timeout or group")
    if Path("/sys/class/drm/renderD128/device/driver").resolve(strict=True).name != "panthor":
        parser.error("expected Panthor on renderD128")
    args.output.mkdir()
    totals = Counter()
    completed = {}
    write_summary(args.output, rows, completed)
    with open("/dev/kmsg", "rb", buffering=0) as kernel:
        os.set_blocking(kernel.fileno(), False)
        kernel.seek(0, os.SEEK_END)
        for i, (_, command) in enumerate(rows, 1):
            if args.groups and i not in args.groups:
                continue
            print(f"BEGIN {i} {command}", flush=True)
            start = time.monotonic()
            result = run(ROOT, args.output / str(i), command, args.timeout, kernel)
            elapsed = round(time.monotonic() - start, 2)
            completed[i] = (*result, elapsed)
            write_summary(args.output, rows, completed)
            totals[result[0]] += 1
            print("END", i, *result, elapsed, flush=True)
    print(json.dumps(totals, sort_keys=True))
    if any(totals[k] for k in ("FAIL", "ERROR", "TIMEOUT")):
        return 1
    return 77 if totals["SKIP"] or totals["UNSUPPORTED"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
