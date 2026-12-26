# SPDX-License-Identifier: MIT
"""Check the CL1 HIPC layout in the deployed Cfg2 DTB."""
from pathlib import Path
import subprocess

import pytest

pytestmark = [pytest.mark.domain("si_cl1"), pytest.mark.category("network"),
              pytest.mark.image("any")]


def test_cl1_ipc_memory_regions(deploy_dir, auto_platform_config_data):
    dtb = deploy_dir / f"{deploy_dir.name}.dtb"
    tool = Path(auto_platform_config_data["build_dir"]) / "tmp/sysroots-components/x86_64/dtc-native/usr/bin/fdtget"

    def cells(node, prop):
        value = subprocess.check_output([tool, "-t", "x", dtb, node, prop], text=True, timeout=10)
        return [int(word, 16) for word in value.split()]

    _check_layout(cells)


@pytest.mark.image("product-only")
def test_hipc_live_memory_regions(session_manager):
    def cells(node, prop):
        output = session_manager.run_cmd("ap", f"od -An -v -tx1 /proc/device-tree{node}/{prop}", 120)
        raw = bytes.fromhex(output)
        assert len(raw) % 4 == 0, output
        return [int.from_bytes(raw[i:i + 4], "big") for i in range(0, len(raw), 4)]

    _check_layout(cells)


def _check_layout(cells):
    handles = []
    for index, name in enumerate(("rsctbl", "vdev0vring0", "vdev0vring1", "vdev0buffer")):
        start = 0x100000 + index * 0x20000
        node = f"/reserved-memory/{name}@{start:x}"
        assert cells(node, "reg") == [0, start, 0, 0x20000]
        handle, = cells(node, "phandle")
        handles.append(handle)
    assert len(set(handles)) == 4 and all(handles)
    assert cells("/soc/si_remoteproc/si-cl1", "memory-region") == handles
