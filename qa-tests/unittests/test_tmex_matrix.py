# SPDX-License-Identifier: MIT
import csv
import io
import json
from pathlib import Path
import subprocess

import pytest

from tools.tmex import opencl_matrix as matrix


DEVICE = "Compute Device Name = Mali-TMEx MC4 (Panfrost)"


def test_matrix_preserves_gpu_commands(tmp_path):
    source = tmp_path / "gpu.csv"
    source.write_text("# Heading\n\nBasic, basic/test_basic\n"
                      "CL_DEVICE_TYPE_CPU, Linear, images/linear\n"
                      "CL_DEVICE_TYPE_GPU, SPIRV, spirv/test --path spirv_bin\n")
    assert list(matrix.gpu_rows(source)) == [
        ("Basic", "basic/test_basic"), ("SPIRV", "spirv/test --path spirv_bin")]


def test_partial_matrix_preserves_unfinished_groups(tmp_path):
    rows = [("A", "a"), ("B, image", "b 1"), ("C", "c")]
    path = tmp_path / "summary.csv"
    matrix.write_summary(tmp_path, rows, {})
    assert path.read_text().count("NOT_RUN") == 3
    matrix.write_summary(tmp_path, rows, {2: ("PASS", 0, 7, 0, 3, 1.5)})
    with path.open() as stream:
        results = list(csv.DictReader(stream))
    assert [r["status"] for r in results] == ["NOT_RUN", "PASS", "NOT_RUN"]
    assert results[1]["name"] == "B, image" and results[1]["pass"] == "7"


@pytest.mark.parametrize("rc,log,results,expected", [
    (0, DEVICE, {"a": "pass", "b": "skip"}, "PASS"),
    (0, DEVICE, {"a": "skip"}, "SKIP"),
    (0, DEVICE, {"a": "fail"}, "FAIL"),
    (0, DEVICE + "\nFAILED", {"a": "pass"}, "FAIL"),
    (0, DEVICE + "\npanfrost_batch_submit failed: EIO", {"a": "pass"}, "ERROR"),
    (0, DEVICE + "\npanthor 650900000.gpu: GPU Fault 0x4", {"a": "pass"}, "ERROR"),
    (0, DEVICE + "\npanthor 650900000.gpu: Unhandled Page fault in AS1", {"a": "pass"}, "ERROR"),
    (0, DEVICE + "\nPanthor device coredump file has been created", {"a": "pass"}, "ERROR"),
    (0, DEVICE, {}, "ERROR"),
    (0, DEVICE, {"a": "invalid"}, "ERROR"),
    (0, "Other device", {"a": "pass"}, "ERROR"),
    (0, "Test not run because GL-CL interop is not supported", {}, "UNSUPPORTED"),
    (0, DEVICE + "\nMaximal number of sub-devices on device 0xa is 0.", {"a": "pass"}, "UNSUPPORTED"),
    (0, DEVICE + "\nSkipping mipmapped image test.", {"a": "pass"}, "UNSUPPORTED"),
    (None, DEVICE, {"a": "pass"}, "TIMEOUT"),
    (-11, DEVICE, {"a": "pass"}, "ERROR"),
    (1, DEVICE, {"a": "pass"}, "FAIL"),
])
def test_matrix_does_not_count_missing_work_as_pass(rc, log, results, expected):
    assert matrix.verdict(rc, log, results) == expected


def test_matrix_executes_relative_to_cts_binary(monkeypatch, tmp_path):
    root = tmp_path / "cts"
    program = root / "spirv_new" / "test_spirv_new"
    program.parent.mkdir(parents=True)
    out = tmp_path / "result"
    cmd = "spirv_new/test_spirv_new --spirv-binaries-path spirv_bin"

    def execute(args, *, cwd, env, stdout, timeout, **kwargs):
        assert args == ["./test_spirv_new", "--spirv-binaries-path", "spirv_bin"]
        assert cwd == program.parent
        assert env["CL_DEVICE_TYPE"] == "CL_DEVICE_TYPE_GPU"
        assert env["RUSTICL_ENABLE"] == "panthor"
        if timeout:
            raise subprocess.TimeoutExpired(args, timeout)
        print(DEVICE, file=stdout)
        Path(env["CL_CONFORMANCE_RESULTS_FILENAME"]).write_text(json.dumps(
            {"results": {"a": "pass", "b": "skip"}}))
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(matrix.subprocess, "run", execute)
    assert matrix.run(root, out, cmd, 0) == ("PASS", 0, 1, 0, 1)
    fault = b"3,436,999,-;panthor 650900000.gpu: [drm] GLB_FATAL_STATUS: watchdog\n"
    kernel = io.BytesIO(fault)
    assert matrix.run(root, tmp_path / "reset", cmd, 0, kernel) == ("ERROR", 0, 1, 0, 1)
    assert (tmp_path / "reset/kernel.log").read_bytes() == fault
    assert matrix.run(root, tmp_path / "next", cmd, 0, kernel) == ("PASS", 0, 1, 0, 1)
    assert matrix.run(root, tmp_path / "other", cmd, 2) == ("TIMEOUT", None, 0, 0, 0)
    with pytest.raises(FileExistsError):
        matrix.run(root, out, cmd, 0)
    with pytest.raises(ValueError):
        matrix.run(root, tmp_path / "bad", "../test", 0)
