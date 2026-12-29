from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Final

import pytest


ROOT: Final = Path(__file__).resolve().parents[1]
TF_A: Final = ROOT / "hsoc-stack/components/primary_compute/trusted-firmware-a"
LINUX: Final = ROOT / "hsoc-stack/components/primary_compute/linux"
SMMU_PATH: Final = "/soc/iommu@1c0000000"


def _run(*command: str) -> str:
    return subprocess.run(
        command,
        check=True,
        cwd=ROOT,
        text=True,
        capture_output=True,
    ).stdout


def _compile(source: Path, output: Path, include_dirs: tuple[Path, ...], *defines: str) -> Path:
    preprocessed = output.with_suffix(".pre.dts")
    cpp_command = ["cpp", "-undef", "-x", "assembler-with-cpp", *defines]
    for include_dir in include_dirs:
        cpp_command.extend(("-I", str(include_dir)))
    cpp_command.append(str(source))
    preprocessed.write_text(_run(*cpp_command))
    _run(
        "dtc",
        "-Wno-unit_address_vs_reg",
        "-Wno-simple_bus_reg",
        "-Wno-unique_unit_address",
        "-I",
        "dts",
        "-O",
        "dtb",
        "-o",
        str(output),
        str(preprocessed),
    )
    return output


def _cells(dtb: Path, node: str, property_name: str) -> tuple[int, ...]:
    return tuple(
        int(cell, 16)
        for cell in _run(
            "fdtget", "-t", "x", str(dtb), node, property_name
        ).split()
    )


def _string(dtb: Path, node: str, property_name: str) -> str:
    return _run("fdtget", "-t", "s", str(dtb), node, property_name).strip()


def test_fvp_cfg2_matches_rd_aspen(tmp_path: Path) -> None:
    board = TF_A / "plat/arm/board/automotive_rd"

    def firmware(platform: str, prefix: str) -> Path:
        return _compile(
            TF_A / f"fdts/{platform}_fvp.dts",
            tmp_path / f"{platform}.dtb",
            (TF_A / "include", TF_A / "include/arch/aarch64", TF_A / "fdts",
             board / "platform" / platform / "include", board / "include"),
            "-DPLATFORM_CORE_COUNT=4", f"-D{prefix}_VARIANT_FVP",
            f"-D{prefix}_VARIANT_CFG2",
        )

    reference = firmware("rdaspen", "RD_ASPEN")
    linux = _compile(
        LINUX / "arch/arm64/boot/dts/arm/apollo-fvp.dts",
        tmp_path / "linux.dtb",
        (LINUX / "include", LINUX / "scripts/dtc/include-prefixes"),
    )
    for dtb in (firmware("apollo_fvp", "APOLLO_FVP"), linux):
        assert "pcie@10040000000" not in _run("fdtget", "-l", str(dtb), "/soc").split()
        assert dtb.read_bytes() == reference.read_bytes()
        assert _cells(dtb, SMMU_PATH, "interrupts") == (0, 68, 1)


@pytest.fixture(scope="module")
def compiled_qvp_dtb(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("apollo-qvp-smmu-dts")
    return _compile(
        LINUX / "arch/arm64/boot/dts/hsoc/apollo-qvp.dts",
        out / "linux-apollo-qvp.dtb",
        (
            LINUX / "include",
            LINUX / "scripts/dtc/include-prefixes",
            LINUX / "arch/arm64/boot/dts/hsoc",
        ),
    )


def test_qvp_smmu_matches_modeled_ap_contract(compiled_qvp_dtb: Path) -> None:
    its_path = "/soc/interrupt-controller@20800000/msi-controller@20840000"
    its_phandle = _cells(compiled_qvp_dtb, its_path, "phandle")
    properties = set(_run("fdtget", "-p", str(compiled_qvp_dtb), SMMU_PATH).split())

    assert _string(compiled_qvp_dtb, SMMU_PATH, "compatible") == "arm,smmu-v3"
    assert _cells(compiled_qvp_dtb, SMMU_PATH, "reg") == (
        1,
        0xC0000000,
        0,
        0x08000000,
    )
    assert _cells(compiled_qvp_dtb, SMMU_PATH, "#iommu-cells") == (1,)
    assert _cells(compiled_qvp_dtb, SMMU_PATH, "interrupts") == (0, 68, 1)
    assert _string(compiled_qvp_dtb, SMMU_PATH, "interrupt-names") == "combined"
    assert _cells(compiled_qvp_dtb, SMMU_PATH, "msi-parent") == (*its_phandle, 0x10000)
    assert "dma-coherent" in properties

    host = "/soc/pcie@43b50000"
    smmu_phandle = _cells(compiled_qvp_dtb, SMMU_PATH, "phandle")
    assert _cells(compiled_qvp_dtb, host, "reg") == (0, 0x43B50000, 0, 0x10000000)
    assert _cells(compiled_qvp_dtb, host, "bus-range") == (0, 255)
    assert _cells(compiled_qvp_dtb, host, "iommu-map") == (0, *smmu_phandle, 0, 0x10000)
    assert _cells(compiled_qvp_dtb, host, "msi-map") == (0, *its_phandle, 0, 0x10000)
    gic = _cells(compiled_qvp_dtb, "/soc/interrupt-controller@20800000", "phandle")
    assert _cells(compiled_qvp_dtb, host, "interrupt-map-mask") == (0x1800, 0, 0, 7)
    mapping = _cells(compiled_qvp_dtb, host, "interrupt-map")
    for slot in range(4):
        for pin in range(4):
            start = (slot * 4 + pin) * 10
            assert mapping[start:start + 10] == (
                slot << 11, 0, 0, pin + 1, *gic, 0, 0, 0, 300 + (slot + pin) % 4, 4,
            )
