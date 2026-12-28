# SPDX-License-Identifier: MIT
"""Guest-driven OpenCL on the host GPU, independent of the TMEx control model."""
import re

import pytest

from test_automation.checks.profiles import run_ap_command


pytestmark = [
    pytest.mark.domain("ap"),
    pytest.mark.category("devices"),
    pytest.mark.image("product-only"),
]


@pytest.mark.parametrize("args, expected", [
    ("", "50, 60, 114, 140"),
    ("-1,2,3,4,5,6,7,8 1,2,3,4,5,6,7,8", "48, 56, 114, 140"),
], ids=["reference", "signed"])
def test_qvp_host_opencl(auto_platform_config_data, platform_base_obj, args, expected, record_property):
    if not auto_platform_config_data.get("host_opencl"):
        pytest.skip("Requires QVP Product and --host-opencl")
    output = run_ap_command(platform_base_obj, f"qvp-opencl {args}", timeout=240)
    device = re.search(r"Selected Device\s*: ([^\r\n]+)", output)
    assert device and "Backend: QVP host OpenCL GPU" in output, output
    assert f"PASS host GPU hello=1234 array=256 matrix=[{expected}]" in output, output
    record_property("host_opencl_gpu", device[1])
    record_property("matrix", expected)
