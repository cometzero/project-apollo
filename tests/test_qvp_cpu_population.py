"""The kernel, TF-A and QBox manifest must describe the same AP population."""
from __future__ import annotations

import json
from pathlib import Path
import re
import struct
import subprocess
import sys

import pytest

from scripts.test.apollo_dt_contract import Tree, compare_trees, dependency_issues


ROOT = Path(__file__).resolve().parents[1]
LINUX = ROOT / "hsoc-stack/components/primary_compute/linux"
BSP = ROOT / "hsoc-stack/yocto/meta-hsoc-bsp"
PRODUCT = ROOT / "hsoc-stack/yocto/meta-hsoc-auto-solutions"
DT_NAME = "apollo-qvp.dtb"


@pytest.fixture(scope="module")
def qvp_tree(tmp_path_factory):
    directory = tmp_path_factory.mktemp("qvp-dtb")
    source = LINUX / "arch/arm64/boot/dts/hsoc/apollo-qvp.dts"
    cpp = subprocess.run(
        ["cpp", "-undef", "-nostdinc", "-x", "assembler-with-cpp",
         "-I", LINUX / "include", source], capture_output=True, check=True,
    )
    output = directory / DT_NAME
    subprocess.run(["dtc", "-q", "-o", output], input=cpp.stdout, check=True)
    return Tree.read(output)


def test_four_core_topology(qvp_tree):
    tree = qvp_tree
    count = 4
    cpus = [node for node in tree.nodes.values()
            if node.properties.get("device_type") == b"cpu\0"]
    assert len(cpus) == count
    assert [struct.unpack(">Q", node.properties["reg"])[0] for node in cpus] == [
        (cpu // 4) * 0x10000 + (cpu % 4) * 0x100 for cpu in range(count)
    ]
    assert len(tree.nodes["/cpus/cpu-map"].children) == count // 4
    assert {path for path in tree.nodes if re.fullmatch(r"/cpus/l3-cache\d+", path)} == {
        f"/cpus/l3-cache{cluster}" for cluster in range(count // 4)
    }
    assert {path for path in tree.nodes if path.startswith("/dsu-pmu-")} == {
        f"/dsu-pmu-{cluster}" for cluster in range(count // 4)
    }
    assert dependency_issues(tree) == []


def assignment(path, name):
    match = re.search(rf"^{re.escape(name)} = \"(.*)\"$", path.read_text(), re.MULTILINE)
    assert match is not None, f"missing assignment {name}: {path}"
    return match[1]


@pytest.mark.parametrize("count,gpu", [(4, False), (4, True), (16, False), (8, True)])
def test_metadata_selects_one_population_for_kernel_firmware_and_qbox(count, gpu):
    """Only expand a fresh datastore; never start a cooker or parse build config."""
    image = PRODUCT / "recipes-core/images/include/nexios-apollo-qboxboot.inc"
    variables = {
        "PC_CPUS_COUNT": str(count),
        "APOLLO_QVP_GPU_CONTROL": "1" if gpu else "0",
        "APOLLO_QVP_DTB": assignment(BSP / "conf/machine/apollo-qvp.conf", "APOLLO_QVP_DTB"),
        "kernel": assignment(BSP / "recipes-kernel/linux/linux-yocto-apollo-qvp.inc",
                             "KERNEL_DEVICETREE:apollo-qvp"),
        "firmware": assignment(
            BSP / "recipes-bsp/trusted-firmware-a/trusted-firmware-a-apollo-qvp.inc",
            "APOLLO_HW_CONFIG"),
        "DEPLOY_DIR_IMAGE": "/deploy",
        "qbox": assignment(image, "QBOX_IMAGES[dtb]"),
    }
    script = """
import json, sys
sys.path.insert(0, sys.argv[1])
import bb.data
import bb.parse
import logging
logging.basicConfig()
d = bb.data.init()
for key, value in json.load(sys.stdin).items():
    d.setVar(key, value)
try:
    print(json.dumps({key: d.getVar(key) for key in ('kernel', 'firmware', 'qbox')}))
except bb.BBHandledException as error:
    print(str(error), file=sys.stderr)
    sys.exit(2)
"""
    result = subprocess.run(
        [sys.executable, "-c", script, str(ROOT / "layers/bitbake/lib")],
        input=json.dumps(variables), capture_output=True, text=True,
    )
    if count != 4:
        assert result.returncode != 0
        assert "requires PC_CPUS_COUNT=4" in result.stderr
        return
    assert result.returncode == 0, result.stderr
    dtb = "apollo-qvp-gpu.dtb" if gpu else DT_NAME
    assert json.loads(result.stdout) == {
        "kernel": "hsoc/" + dtb, "firmware": "HW_CONFIG=/deploy/" + dtb, "qbox": dtb,
    }

def test_qvp_firmware_matches_linux(qvp_tree, tmp_path):
    tfa = LINUX.parent / "trusted-firmware-a"
    board = tfa / "plat/arm/board/automotive_rd"
    cpp = subprocess.run([
        "cpp", "-undef", "-x", "assembler-with-cpp",
        "-I", tfa / "include", "-I", tfa / "include/arch/aarch64",
        "-I", board / "platform/apollo_qvp/include", "-I", board / "include",
        "-DPLATFORM_CORE_COUNT=4", "-DAPOLLO_QVP_VARIANT_CFG2",
        "-DAPOLLO_QVP_VARIANT_FVP", tfa / "fdts/apollo_qvp_fvp.dts",
    ], capture_output=True, check=True)
    dtb = tmp_path / "hw-config.dtb"
    subprocess.run(["dtc", "-q", "-o", dtb], input=cpp.stdout, check=True)
    linux = qvp_tree
    assert compare_trees(Tree.read(dtb), linux) == []
    assert struct.unpack(">4Q", linux.nodes["/memory@80000000"].properties["reg"]) == (
        0x80000000, 0x7f000000, 0x880000000, 0x580000000,
    )
    assert linux.available("/soc/pcie@43b50000")
    assert linux.available("/soc/pcie-epc@30300000")
    assert not any(path.startswith("/soc/gpio@") for path in linux.nodes)
