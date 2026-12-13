from __future__ import annotations

from pathlib import Path
import re
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
FVP_HW_CONFIG = (
    ROOT
    / "hsoc-stack/components/primary_compute/trusted-firmware-a/fdts/"
    "apollo_fvp_fvp.dts"
)
QVP_HW_CONFIG = (
    ROOT
    / "hsoc-stack/components/primary_compute/trusted-firmware-a/fdts/"
    "apollo_qvp_fvp.dts"
)
LINUX = ROOT / "hsoc-stack/components/primary_compute/linux"
QVP_LINUX_DTS = LINUX / "arch/arm64/boot/dts/hsoc/apollo-qvp-saturn-v.dts"
QVP_DEFCONFIG = (
    ROOT
    / "hsoc-stack/components/primary_compute/linux/arch/arm64/configs/"
    "apollo_qvp_defconfig"
)
QVP_BSP_IMAGE = (
    ROOT
    / "hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/images/"
    "nexios-bsp-initramfs.bb"
)
QVP_TFM_PLATFORM = (
    ROOT
    / "hsoc-stack/components/system_mgmt/trusted-firmware-m/platform/ext/target/"
    "arm/rse/automotive_rd/apollo-qvp"
)


@pytest.mark.parametrize("platform, size", [("apollo-fvp", 0x2000), ("apollo-qvp", 0x1000)])
def test_rse_maps_smd_pl061_for_linux(platform: str, size: int) -> None:
    devices = (
        ROOT / "hsoc-stack/components/system_mgmt/rse-fw/platform/ext/target/"
        "arm/rse/automotive_rd" / platform / "device/host_device_definition.c"
    ).read_text(encoding="utf-8")
    region = re.search(r"\[AP_ATU_REGION_IDX_SMD_GPIO\]\s*=\s*\{([^}]*)\}", devices)
    assert region is not None
    mapping = region.group(1)
    assert ".log_addr = 0x40750000UL" in mapping
    assert ".phy_addr = 0x20000D0310000ULL" in mapping
    assert f".size = {size:#x}UL" in mapping
    assert ".bus_attr = ATU_ENCODE_ATTRIBUTES_NON_SECURE_PAS" in mapping


def test_fvp_hw_config_exposes_smd_pl061_to_linux() -> None:
    hw_config = FVP_HW_CONFIG.read_text(encoding="utf-8")

    assert "gpio@40750000" in hw_config
    assert 'compatible = "arm,pl061", "arm,primecell";' in hw_config
    assert "interrupts = <GIC_SPI 193 IRQ_TYPE_LEVEL_HIGH>;" in hw_config


def test_qvp_hw_config_exposes_smd_pl061_to_linux() -> None:
    hw_config = QVP_HW_CONFIG.read_text(encoding="utf-8")

    assert "gpio@40750000" in hw_config
    assert 'compatible = "arm,pl061", "arm,primecell";' in hw_config
    assert "interrupts = <GIC_SPI 193 IRQ_TYPE_LEVEL_HIGH>;" in hw_config


@pytest.fixture(scope="module")
def qvp_linux_dtb(tmp_path_factory: pytest.TempPathFactory) -> Path:
    output = tmp_path_factory.mktemp("qvp-gpio") / "apollo-qvp-saturn-v.dtb"
    source = subprocess.run(
        ["cpp", "-undef", "-x", "assembler-with-cpp", "-I", str(LINUX / "include"),
         str(QVP_LINUX_DTS)], check=True, capture_output=True,
    ).stdout
    subprocess.run(["dtc", "-I", "dts", "-O", "dtb", "-o", str(output)],
                   input=source, check=True, capture_output=True)
    return output


def test_qvp_kernel_enables_smd_pl061(qvp_linux_dtb: Path) -> None:
    defconfig = QVP_DEFCONFIG.read_text(encoding="utf-8")

    def prop(name: str, kind: str = "s") -> str:
        return subprocess.check_output(
            ["fdtget", "-t", kind, str(qvp_linux_dtb), "/soc/gpio@40750000", name],
            text=True,
        ).strip()

    assert prop("compatible") == "arm,pl061 arm,primecell"
    assert tuple(int(cell, 16) for cell in prop("interrupts", "x").split()) == (0, 193, 4)
    assert prop("status") == "okay"
    assert "CONFIG_GPIO_PL061=y" in defconfig


def test_qvp_bsp_installs_gpio_tools() -> None:
    image = QVP_BSP_IMAGE.read_text(encoding="utf-8")

    packages = re.search(r'^PACKAGE_INSTALL:append:apollo-qvp\s*=\s*"([^"]*)"', image, re.MULTILINE)
    assert packages is not None
    assert "libgpiod-tools" in packages.group(1).split()


def test_qvp_tfm_enables_gpio_self_test_and_ap_atu() -> None:
    config = (QVP_TFM_PLATFORM / "config.cmake").read_text(encoding="utf-8")
    cmake = (QVP_TFM_PLATFORM / "CMakeLists.txt").read_text(encoding="utf-8")
    header = (QVP_TFM_PLATFORM / "device/host_device_definition.h").read_text(
        encoding="utf-8"
    )
    devices = (QVP_TFM_PLATFORM / "device/host_device_definition.c").read_text(
        encoding="utf-8"
    )

    assert "RSE_GPIO_SELF_TEST" in config
    assert "$<$<BOOL:${RSE_GPIO_SELF_TEST}>:RSE_GPIO_SELF_TEST>" in cmake
    assert "AP_ATU_REGION_IDX_SMD_GPIO" in header
    assert ".log_addr = 0x40750000UL" in devices
    assert ".phy_addr = 0x20000D0310000ULL" in devices
    assert ".bus_attr = ATU_ENCODE_ATTRIBUTES_NON_SECURE_PAS" in devices
