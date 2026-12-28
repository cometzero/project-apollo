# SPDX-License-Identifier: MIT
"""Host checks for the Cfg4 guest test adapter. No simulator is started."""

from collections import Counter
import json
import subprocess
from types import SimpleNamespace

import pytest

from test_automation.checks.tmex_cfg4 import _Console, reference_classes, run_suite


QVP = SimpleNamespace(target="qbox")


def test_cfg2_reports_every_case_without_guest_commands(tmp_path):
    driver = SimpleNamespace(qboxconf=tmp_path / "cfg2.qboxconf")
    driver.qboxconf.write_text(json.dumps({"images": {"dtb": "apollo-qvp.dtb"}}))

    def forbidden(*args):
        pytest.fail("Unexpected Cfg2 command")

    rows = run_suite(QVP, forbidden, driver=driver)
    assert Counter(row["case"].split("::")[0] for row in rows) == {
        "TestMaliGpuPanthorKernel": 5,
        "TestMaliGpuOpencl": 29,
        "TestMaliGpuOpengl": 1,
        "TestMaliGpuVulkan": 1,
    }
    assert all(row["status"] == "SKIP" and not row["commands"] for row in rows)


def test_demos_require_all_arm_markers(tmp_path):
    driver = SimpleNamespace(qboxconf=tmp_path / "cfg4.qboxconf")
    driver.qboxconf.write_text(json.dumps({
        "images": {"ap_dtb": "apollo-qvp-panthor.dtb"},
        "env": {"QBOX_APOLLO_GPU_CONTROL": "1"},
    }))

    def command(platform, script, timeout):
        assert platform is QVP
        assert timeout == 330
        # Intentionally omit the Vulkan compute success marker.
        return ("OpenGL ES API test passed\nAll pixels are red\n"
                "Demo finished successfully\nVulkan TMEx GPU detected!\n"
                "__TMEX_RC__=0\n")

    gl, vk = run_suite(QVP, command, ("opengl", "vulkan"), driver=driver)
    assert gl["status"] == "PASS"
    assert gl["commands"][-1]["command"] == "opengl-cube-demo"
    assert vk["status"] == "FAIL"
    assert vk["commands"][-1]["command"] == "vulkan-compute-demo"
    assert "Vulkan compute workload passed." in vk["detail"]


def test_optional_suites_respect_the_product_manifest(tmp_path):
    driver = SimpleNamespace(qboxconf=tmp_path / "gpu.qboxconf")
    driver.qboxconf.write_text(json.dumps({
        "images": {"ap_dtb": "apollo-qvp-panthor.dtb"},
        "env": {"QBOX_APOLLO_GPU_CONTROL": "1"},
    }))
    driver.qboxconf.with_suffix(".manifest").write_text("opengl-es-cts target 1\n")

    def command(platform, script, timeout):
        assert "opengl-api-test" in script and "./glcts " in script
        name = script.split("--deqp-case=")[1].split()[0]
        return (f"TMEx GPU Renderer: Mali-TMEx MC4\n#beginSession\n#beginTestCaseResult {name}\n"
                '<Result StatusCode="Pass">Pass</Result>\n#endTestCaseResult\n#endSession\n__TMEX_RC__=0\n')

    rows = run_suite(QVP, command, ("execution", "graphics_cts"), driver=driver)
    assert Counter(row["status"] for row in rows) == {"SKIP": 48, "PASS": 3}
    for row in rows:
        if row["status"] == "PASS":
            assert row["properties"]["tmex_graphics_cts"] in row["case"]
        else:
            assert not row["commands"]


def test_console_preserves_guest_exit_code_and_quotes():
    def local_shell(platform, script, timeout):
        return subprocess.check_output(["sh", "-c", script], text=True, timeout=timeout)

    console = _Console(QVP, local_shell, None)
    console.row = {"commands": []}
    assert console.execute_command_with_prompt_capture(
        "ap", "printf '%s' 'expected failure'; exit 255", 5
    ) == (255, "expected failure")


def test_negative_matrix_requires_failure_then_recovery():
    def command(platform, script, timeout):
        if "invalid_opencl_driver" in script:
            return ("Dot product test\nselect_gpu_device failed (-1)\n"
                    "setup failed (-1)\n__TMEX_RC__=255\n")
        return "Result matrix C (1x1):\n6.0\n__TMEX_RC__=0\n"

    console = _Console(QVP, command, None)
    console.row = {"commands": []}
    guest = SimpleNamespace(mgr=console, default_console="ap")
    case = reference_classes()["opencl"]()
    case.test_opencl_matrix_without_opencl_gpu("rd_aspen", guest)
    assert [c["rc"] for c in console.row["commands"]] == [255, 0]


@pytest.mark.parametrize("output, expected", [
    ("missing status", "ERROR"),
    ("__TMEX_RC__=124\n", "TIMEOUT"),
])
def test_console_errors_are_not_demo_results(output, expected):
    row, = run_suite(QVP, lambda *_: output, ("vulkan",))
    assert row["status"] == expected
    assert len(row["commands"]) == 1


def test_driver_fault_rejects_successful_demo():
    def command(*_):
        return ("panthor 650900000.gpu: [drm] CS_FATAL: pid=604, comm=opengl-api-test\n"
                "OpenGL ES API test passed\n__TMEX_RC__=0\n")

    row, = run_suite(QVP, command, ("opengl",))
    assert row["status"] == "FAIL"
    assert "CS_FATAL" in row["detail"]
