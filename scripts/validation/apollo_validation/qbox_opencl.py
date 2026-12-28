# SPDX-License-Identifier: MIT
"""Run the fixed Zena CSS OpenCL workloads on a host GPU for QVP."""
import os
from pathlib import Path
import re
import subprocess
from threading import Lock

ROOT = Path(__file__).resolve().parents[3]
SOURCES = ROOT / "sw-ref-stack/components/primary_compute/linux/user_space/mali-gpu/opencl"
MATRIX = r"(-?[0-9]{1,2}(?:,-?[0-9]{1,2}){7})"
REQUEST = re.compile(f"/opencl/{MATRIX}/{MATRIX}")


class OpenCLDemos:
    def __init__(self, directory: Path):
        self.directory = directory
        self.busy = Lock()
        for name in ("helloworld", "simple-example", "matrix-multiply"):
            source, = (SOURCES / f"opencl-{name}").glob("*.c")
            code = source.read_text().replace("TMEx GPU", "host GPU")
            if name == "simple-example":
                # Export the actual readback for a second check in the guest.
                marker = "free(result);"
                if code.count(marker) != 1:
                    raise ValueError(f"Unexpected buffer lifetime in {source}")
                code = code.replace(marker, r'''
    printf("Array:");
    for (unsigned i = 0; i < size; ++i)
        printf(" %d", result[i]);
    printf("\n");
    free(result);''')
            subprocess.run(["cc", "-DCL_TARGET_OPENCL_VERSION=300", "-x", "c", "-",
                            "-o", directory / name, "-lOpenCL"], input=code, text=True, check=True)

    def run(self, path: str) -> tuple[int, bytes]:
        request = REQUEST.fullmatch(path)
        if not request:
            return 400, b"Expected two matrices of eight signed one- or two-digit integers"
        if not self.busy.acquire(blocking=False):
            return 503, b"GPU demo busy"
        try:
            a, b = request.groups()
            runner = os.environ.get("QVP_OPENCL_RUNNER")
            prefix = [runner] if runner else []
            output = []
            for name, *args in [
                ("helloworld",),
                ("simple-example",),
                ("matrix-multiply", "-row_a", "2", "-col_a", "4", "-row_b", "4",
                 "-col_b", "2", "-mat_a", a, "-mat_b", b),
            ]:
                result = subprocess.run([*prefix, self.directory / name, *args],
                                        stdout=subprocess.PIPE, timeout=30, check=True)
                output.append(result.stdout)
            return 200, b"".join(output)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"Host GPU demo failed: {exc}", flush=True)
            return 502, b"Host GPU demo failed"
        finally:
            self.busy.release()
