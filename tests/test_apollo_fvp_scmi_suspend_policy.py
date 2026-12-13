"""Host-compile the actual Apollo policy, isolating framework logging/config."""

import ctypes
from pathlib import Path
import re
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCP = ROOT / "hsoc-stack/components/system_mgmt/scp-firmware"


@pytest.fixture(scope="module")
def policy(tmp_path_factory):
    compiler = shutil.which("gcc")
    if compiler is None:
        pytest.skip("host compiler unavailable")
    header = (SCP / "module/scmi_system_power/include/mod_scmi_system_power.h").read_text()
    policy_enum = re.search(
        r"enum mod_scmi_sys_power_policy_status\s*\{.*?\};", header, re.S
    ).group()
    source = (SCP / "product/automotive-rd/apollo-fvp/si0_ramfw/config_scmi_system_power.c").read_text()
    function = source[source.index("int scmi_sys_power_state_set_policy("):]
    unit = (
        '#include <stdint.h>\n#include <stdbool.h>\n'
        '#include <internal/scmi_system_power.h>\n'
        'typedef unsigned int fwk_id_t;\n#define FWK_SUCCESS 0\n'
        'static int si0_platform_schedule_ras_recovery(void) { return FWK_SUCCESS; }\n'
        + policy_enum + '\n' + function
    )
    output = tmp_path_factory.mktemp("apollo-policy") / "policy.so"
    subprocess.run(
        [compiler, "-shared", "-fPIC", "-Werror", "-x", "c",
         f"-I{SCP / 'module/scmi_system_power/include'}", "-o", str(output), "-"],
        input=unit, text=True, capture_output=True, check=True, timeout=20,
    )
    library = ctypes.CDLL(str(output))
    function = library.scmi_sys_power_state_set_policy
    function.argtypes = [ctypes.POINTER(ctypes.c_int),
                         ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint,
                         ctypes.c_bool]
    function.restype = ctypes.c_int
    return function


SKIP, HANDLED, EXECUTE = range(3)


@pytest.mark.parametrize("state,graceful,expected", [
    (4, True, EXECUTE),   # PSCI suspend must reach the power-domain handler.
    (4, False, EXECUTE),
    (2, True, EXECUTE),
    (2, False, HANDLED),  # SI0 schedules RAS recovery for forced warm reset.
    (0, True, SKIP),
    (1, True, SKIP),
    (0, False, EXECUTE),
    (1, False, EXECUTE),
])
def test_apollo_system_power_policy(policy, state, graceful, expected):
    result = ctypes.c_int(-1)
    requested = ctypes.c_uint32(state)
    assert policy(ctypes.byref(result), ctypes.byref(requested), 0, graceful) == 0
    assert result.value == expected
    assert requested.value == state
