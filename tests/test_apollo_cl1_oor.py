"""Host-run CL1's Zephyr OoR path through the SCMI mailbox boundary."""

from pathlib import Path
import re
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
SI = ROOT / "arm-zena-css/components/safety_island/zephyr/src"
BOARD = "apollo_qvp_safety_island_c1"
DTS = (
    ROOT
    / "hsoc-stack/components/system_mgmt/zephyrproject/zephyr_hsoc_src"
    / "boards/hsoc"
    / BOARD
    / f"{BOARD}.dts"
)


@pytest.fixture(scope="module")
def cl1(tmp_path_factory):
    gcc = shutil.which("gcc")
    if not gcc:
        pytest.skip("host gcc unavailable")
    work = tmp_path_factory.mktemp("cl1-oor")
    # The C fixture supplies only the Zephyr kernel, device and transport APIs.
    for name in (
        "arch/cpu",
        "device",
        "drivers/mbox",
        "init",
        "irq",
        "kernel",
        "logging/log",
        "sys/__assert",
        "sys/atomic",
        "sys/barrier",
        "sys/util",
        "types",
    ):
        header = work / "zephyr" / f"{name}.h"
        header.parent.mkdir(parents=True, exist_ok=True)
        header.touch()
    binary = work / "cl1-oor"
    source = Path(__file__).parent / "fixtures/apollo_cl1_oor.c"
    subprocess.run(
        [
            gcc,
            "-std=c11",
            "-Wall",
            "-Werror",
            f"-I{work}",
            f"-I{SI}",
            f"-I{SI / 'include'}",
            source,
            "-o",
            binary,
        ],
        check=True,
        timeout=30,
    )
    agent = DTS.read_text().split("pfdi_agent: pfdi-agent {", 1)[1].split("};", 1)[0]
    channels = re.findall(r"<&mhu_tx0\s+(\d+)>", agent)
    assert len(channels) == 4
    return [binary, *channels]


@pytest.mark.parametrize(
    "fault", [-1, 0, 1, 2, 3], ids=["healthy", "cpu0", "cpu1", "cpu2", "cpu3"]
)
def test_cl1_oor_notification_and_online_followup(cl1, fault):
    result = subprocess.run(
        [*cl1, str(fault)], text=True, capture_output=True, check=True, timeout=5
    )
    assert not result.stderr
    for cpu in range(4):
        assert result.stdout.count(f"OoR failed on CPU {cpu} (status -3)") == (
            cpu == fault
        )
        assert result.stdout.count(f"Out of Reset (OoR) completed on CPU: {cpu}") == (
            cpu != fault
        )


def test_cl1_rejected_notification_preserves_fault_and_allows_online(cl1):
    result = subprocess.run(
        [*cl1, "0", "reject"], text=True, capture_output=True, check=True, timeout=5
    )
    assert "OoR failed on CPU 0 (status -3)" in result.stdout
    assert result.stderr.count("Failed to send PFDI status") == 1
