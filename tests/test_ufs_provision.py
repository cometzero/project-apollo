# SPDX-License-Identifier: MIT
import importlib.util
from pathlib import Path
import struct
import zlib

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "provision", ROOT / "hsoc-stack/yocto/meta-hsoc-bsp/lib/ufs/provision.py")
ufs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ufs)


def media():
    return {"logical_block_size": 4096, "logical_units": [
        {"lun": 0, "bytes": 9 * ufs.MIB},
        {"lun": 1, "boot_id": 1, "bytes": 4 * ufs.MIB},
        {"lun": 2, "boot_id": 2, "bytes": 4 * ufs.MIB},
        {"lun": 3, "bytes": 33 * ufs.MIB},
    ]}


def test_layout_and_descriptor():
    au = 4 * ufs.MIB
    counts = ufs.allocation(media())
    assert counts == [3, 1, 1, 9]
    data = ufs.plan(au, counts)
    assert struct.unpack(">4s6I", data) == (b"AUF1", au, *counts, zlib.crc32(data[:-4]))
    blank = bytearray(230)
    blank[:2] = b"\xe6\x01"
    blank[12] = 1
    result = ufs.configuration(blank, counts)
    assert result[3] == result[12] == 1
    for i, boot in enumerate((0, 1, 2, 0)):
        assert struct.unpack_from(">BBxxIxB", result, 22 + 26*i) == (1, boot, counts[i], 12)
    with pytest.raises(ValueError, match="blank"):
        ufs.configuration(result, counts)


def test_geometry_and_alignment():
    desc = bytearray(0x69)
    desc[:2] = b"\x69\x07"
    struct.pack_into(">QxIBB", desc, 4, 64 * 2048, 8192, 2, 8)
    au, capacity = ufs.geometry(desc)
    assert (au, capacity) == (8 * ufs.MIB, 64 * ufs.MIB)
    with pytest.raises(ValueError, match="capacity"):
        ufs.allocation(media(), au, capacity)
    layout = media()
    layout["logical_units"].pop()
    assert ufs.allocation(layout, au, capacity, 24) == [3, 1, 1, 0]
    with pytest.raises(ValueError, match="smaller"):
        ufs.allocation(layout, au, capacity, 8)
    desc[17] = 0
    with pytest.raises(ValueError):
        ufs.geometry(desc)


def test_reject_duplicate_and_partial_sector():
    layout = media()
    layout["logical_units"][1]["boot_id"] = 2
    with pytest.raises(ValueError):
        ufs.allocation(layout)
    layout = media()
    layout["logical_units"][0]["bytes"] -= 1
    with pytest.raises(ValueError):
        ufs.allocation(layout)
