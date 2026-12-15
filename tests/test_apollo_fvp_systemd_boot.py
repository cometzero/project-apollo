from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BSP_LAYER = ROOT / "hsoc-stack/yocto/meta-hsoc-bsp"
ARM_BSP = ROOT / "arm-zena-css/yocto/meta-zena-css-bsp"


def test_apollo_uses_arm_boot_command():
    reference = ARM_BSP / "recipes-bsp/u-boot/files/fvp-rd-aspen/rd-aspen.cfg"
    command = next(line for line in reference.read_text().splitlines()
                   if line.startswith("CONFIG_BOOTCOMMAND="))
    for machine in ("apollo_fvp", "apollo_qvp"):
        config = ROOT / f"hsoc-stack/components/primary_compute/u-boot/configs/{machine}_defconfig"
        assert command in config.read_text().splitlines()


def test_each_machine_selects_its_own_wic_template():
    for machine in ("apollo-fvp", "apollo-qvp"):
        config = (BSP_LAYER / f"conf/machine/{machine}.conf").read_text()
        assert "require conf/machine/fvp-rd-aspen.conf" in config
        name = f"{machine}-efi-disk.wks.in"
        assert f'WKS_FILE = "{name}"' in config.splitlines()
        template = BSP_LAYER / "files/wic" / name
        assert template.is_file() and not template.is_symlink()
