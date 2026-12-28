# SPDX-License-Identifier: MIT
"""Run the pinned RD-Aspen GPU tests on a QVP Linux console."""

import importlib
import importlib.util
from pathlib import Path
import re
import shlex
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from tools.tmex.opencl_matrix import GPU_FAULT


QA = Path(__file__).resolve().parents[2]
TEST = QA / "tests/ap/devices/test_tmex_cfg4_demos.py"
REFERENCE = QA.parent / "sw-ref-stack/test_automation/tests"
SUITES = {
    "panthor_kernel": "TestMaliGpuPanthorKernel",
    "opencl": "TestMaliGpuOpencl",
    "opengl": "TestMaliGpuOpengl",
    "vulkan": "TestMaliGpuVulkan",
}


def check_gpu_errors(output):
    # A demo or CTS command can still exit successfully after a GPU reset.
    error = GPU_FAULT.search(output)
    assert not error, error[0]


def reference_classes():
    # The Arm modules import tests.utils absolutely. Keep that namespace local
    # to this import so Apollo's tests and other pytest plugins remain intact.
    spec = importlib.util.spec_from_file_location("tests", REFERENCE / "__init__.py")
    with patch.dict(sys.modules):
        for key in tuple(sys.modules):
            if key.startswith(("tests.utils", "tests.test_baremetal_demos")):
                del sys.modules[key]
        sys.modules["tests"] = importlib.util.module_from_spec(spec)
        return {
            name: getattr(importlib.import_module(
                f"tests.test_baremetal_demos.test_mali_gpu_{name}"
            ), cls)
            for name, cls in SUITES.items()
        }


class _Console:
    """Bind one already booted AP UART to pytest without starting another VM."""

    def __init__(self, platform, command, driver):
        self.platform, self.command, self.driver = platform, command, driver
        self.rows = {}

    @pytest.fixture
    def platform_name(self):
        return "apollo-qvp"

    @pytest.fixture
    def platform_driver(self):
        return self.driver

    @pytest.fixture
    def platform_base_obj(self):
        return SimpleNamespace(target=self.platform.target, platform="apollo-qvp",
                               mgr=self, default_console="ap")

    def pytest_collection_finish(self, session):
        self.rows = {
            item.nodeid: {"case": item.nodeid.split("::", 1)[1],
                          "status": "NOT_RUN", "commands": []}
            for item in session.items
        }

    def pytest_runtest_logstart(self, nodeid):
        self.row = self.rows[nodeid]

    def get_port(self, name):
        assert name == "ap"
        return name

    def execute_command_with_prompt_capture(self, port, command, timeout):
        assert port == "ap"
        # The UART callback expects its outer shell to succeed. Preserve the
        # inner status, including expected failures in the matrix tests.
        script = (f"rc=0; timeout -k 5 {timeout} sh -c {shlex.quote(command)} || rc=$?; "
                  "printf '\\n__TMEX_RC__=%s\\n' \"$rc\"")
        record = {"command": command, "timeout": timeout}
        self.row["commands"].append(record)
        output = self.command(self.platform, script, timeout + 30)
        body, marker, status = output.rstrip().rpartition("__TMEX_RC__=")
        if not marker or (body and not body.endswith("\n")) or not status.isdecimal():
            raise RuntimeError(f"Missing command status: {output!r}")
        body = body.removesuffix("\n")
        rc = int(status)
        record.update(rc=rc, output=body)
        if rc == 124:
            raise TimeoutError(f"Timed out after {timeout}s: {command}")
        return rc, body

    def pytest_runtest_logreport(self, report):
        if report.passed and report.when != "call":
            return
        row = self.rows[report.nodeid]
        if report.user_properties:
            row["properties"] = dict(report.user_properties)
        if report.skipped:
            status = "SKIP"
        elif report.passed:
            status = "PASS"
        elif any(c.get("rc") == 124 for c in row["commands"]):
            status = "TIMEOUT"
        elif report.when != "call" or any("rc" not in c for c in row["commands"]):
            status = "ERROR"
        else:
            status = "FAIL"
        row["status"] = status
        if not report.passed:
            row["detail"] = report.longreprtext
        print(f"TMEX {status} {row['case']}", flush=True)


def run_suite(platform, command, suites=None, *, driver=None):
    """Run Arm's four suites by default. Apollo probes require an explicit selection."""
    control = TEST.with_name("test_tmex_gpu_control.py")
    choices = {name: f"{TEST}::{cls}" for name, cls in SUITES.items()}
    choices.update(execution=f"{control}::test_tmex_execution",
                   graphics_cts=f"{control}::test_tmex_graphics_cts")
    selected = list(SUITES if suites is None else suites)
    if not selected or len(set(selected)) != len(selected) or set(selected) - choices.keys():
        raise ValueError(f"Expected unique GPU suites from {list(choices)}")
    if driver is None and set(selected) - SUITES.keys():
        raise ValueError("Apollo probes need the deployed qboxconf and manifest")
    console = _Console(platform, command, driver)
    selectors = [choices[name] for name in selected]
    rc = pytest.main(["-c", str(QA / "pyproject.toml"), "--noconftest",
                      "-p", "no:cacheprovider", "-q", "-s", *selectors],
                     plugins=[console])
    if rc not in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED) or not console.rows:
        raise RuntimeError(f"GPU pytest invocation failed (rc={rc})")
    return list(console.rows.values())
