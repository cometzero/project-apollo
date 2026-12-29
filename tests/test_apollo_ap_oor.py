# SPDX-License-Identifier: MIT
"""Host tests for Apollo QVP BL31 AP out-of-reset diagnostics."""

from pathlib import Path
import shutil
import subprocess

import pytest


TFA = (Path(__file__).resolve().parents[1] /
       "hsoc-stack/components/primary_compute/trusted-firmware-a")
AP = TFA / "plat/arm/board/automotive_rd/platform/apollo_qvp"


@pytest.fixture(scope="module")
def ap_oor(tmp_path_factory):
    gcc = shutil.which("gcc")
    if not gcc:
        pytest.skip("host gcc unavailable")
    work = tmp_path_factory.mktemp("ap-oor")
    for name in ("arch_helpers", "common/debug", "drivers/delay_timer", "lib/bakery_lock",
                 "lib/cassert", "lib/psci/psci", "plat/arm/common/plat_arm",
                 "plat/common/platform", "smccc_helpers"):
        header = work / f"{name}.h"
        header.parent.mkdir(parents=True, exist_ok=True)
        header.touch()

    # Isolate the PSCI callback from unrelated BL31 setup (GIC, RAS, DSU).
    setup = (AP / "apollo_qvp_bl31_setup.c").read_text()
    start = setup.index("static int apollo_qvp_pwr_domain_on(")
    end = setup.index("\n}", start) + 2
    assert "ops->pwr_domain_on = apollo_qvp_pwr_domain_on;" in setup
    (work / "power_on.inc").write_text(setup[start:end] + "\n")

    # Keep the actual weak self-test implementation in its own translation unit.
    source = Path(__file__).parent / "fixtures/apollo_ap_oor.c"
    binary = work / "ap-oor"
    subprocess.run([
        gcc, "-std=c11", "-Wall", "-Werror", f"-I{work}", f"-I{AP / 'include'}",
        f"-I{TFA / 'include'}", f"-I{TFA / 'drivers/arm/css/scmi'}",
        "-include", source.with_suffix(".h"), TFA / "drivers/arm/pfdi/pfdi_mod.c",
        TFA / "drivers/arm/css/scmi/vendor/scmi_pfdi_monitor.c", AP / "cpu_self_test.c",
        source, "-o", binary,
    ], check=True, timeout=30)
    return binary


@pytest.mark.parametrize("fault", [-1, 0, 1, 2, 3], ids=["healthy", "cpu0", "cpu1", "cpu2", "cpu3"])
def test_ap_oor_boot_and_cpu_on_policy(ap_oor, fault):
    result = subprocess.run([ap_oor, str(fault)], cwd=ap_oor.parent, timeout=5,
                            text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    if fault == 0:
        assert result.stderr == "PFDI: OoR tests on primary core failed.\n"
        assert "Running OoR tests on secondary cores" not in result.stdout
        return

    assert "OoR tests on primary core succeeded." in result.stdout
    expected = f"PFDI: OoR tests on core {fault} failed at test 7.\n" if fault > 0 else ""
    assert result.stderr == expected
    for cpu in range(1, 4):
        assert result.stdout.count(f"OoR tests on core {cpu} succeeded.") == (cpu != fault)
