# SPDX-License-Identifier: MIT
"""Arm Zena CSS v2.3 Cfg4 GPU cases on the native QVP Panthor profile."""

import json
from pathlib import Path

import pytest

from test_automation.checks.tmex_cfg4 import check_gpu_errors, reference_classes


pytestmark = [
    pytest.mark.domain("ap"),
    pytest.mark.category("devices"),
    pytest.mark.image("product-only"),
]


@pytest.fixture(autouse=True)
def _require_tmex(platform_base_obj, platform_driver, monkeypatch):
    # Use the deployed QVP profile in place of Arm's FVP variant selector.
    if platform_base_obj.target != "qbox":
        pytest.skip("Requires Apollo QVP")
    if platform_driver is not None:
        config = json.loads(platform_driver.qboxconf.read_text())
        images = config["images"]
        dtb = images.get("ap_dtb") or images["dtb"]
        if (config.get("env", {}).get("QBOX_APOLLO_GPU_CONTROL") != "1"
                or Path(dtb).name != "apollo-qvp-panthor.dtb"):
            pytest.skip("Requires the native Apollo QVP Panthor image")

    manager = platform_base_obj.mgr
    execute = manager.execute_command_with_prompt_capture

    def checked(*args, **kwargs):
        rc, output = execute(*args, **kwargs)
        check_gpu_errors(output)
        return rc, output

    monkeypatch.setattr(manager, "execute_command_with_prompt_capture", checked)


_arm = reference_classes()
_QVP = {"apollo-qvp", "qbox_apollo_qvp"}


class TestMaliGpuPanthorKernel(_arm["panthor_kernel"]):
    SUPPORTED_PLATFORMS = _QVP


class TestMaliGpuOpencl(_arm["opencl"]):
    SUPPORTED_PLATFORMS = _QVP


class TestMaliGpuOpengl(_arm["opengl"]):
    SUPPORTED_PLATFORMS = _QVP


class TestMaliGpuVulkan(_arm["vulkan"]):
    SUPPORTED_PLATFORMS = _QVP
