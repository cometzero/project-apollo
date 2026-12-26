# SPDX-License-Identifier: MIT
"""Inspect only MCUboot metadata, never log key or payload contents."""
from pathlib import Path
import struct
import pytest

pytestmark = [pytest.mark.domain("rse"), pytest.mark.category("boot"),
              pytest.mark.image("product-only")]


def _tlvs(blob, start, magic):
    actual, length = struct.unpack_from("<HH", blob, start)
    assert actual == magic and 4 <= length <= len(blob) - start
    entries = []
    pos = start + 4
    while pos < start + length:
        kind, size = struct.unpack_from("<HH", blob, pos)
        entries.append((kind, size, pos + 4))
        pos += 4 + size
    assert pos == start + length
    return entries, pos


def test_signed_tfm_slot(deploy_dir):
    image = deploy_dir / "rse-fw/tfm_s_signed.bin"
    blob = image.read_bytes()
    assert len(blob) == 217088
    magic, _, header, protected, size, flags = struct.unpack_from("<IIHHII", blob)
    assert magic == 0x96F3B83D and header == 0x400 and flags & 4
    dependencies, end = _tlvs(blob, header + size, 0x6908)
    assert (0x40, 12) in [entry[:2] for entry in dependencies] and end == header + size + protected
    records, _ = _tlvs(blob, end, 0x6907)
    records = [entry[:2] for entry in records]
    assert {0x10, 2, 0x22, 0x31} <= {kind for kind, _ in records}
    assert (0x31, 24) in records


def test_signed_image_security_counters(deploy_dir, cfg2_testdata):
    required = cfg2_testdata["TEST_REQUIRED_SIGNED_IMAGES"].split()
    assert required
    for name in required + cfg2_testdata.get("TEST_OPTIONAL_SIGNED_IMAGES", "").split():
        assert Path(name).name == name and name != ".."
        image = deploy_dir / name
        if not image.is_file():
            image = deploy_dir / "rse-fw" / name
        if name not in required and not image.exists():
            continue
        assert image.resolve().is_relative_to(deploy_dir.resolve()), image
        blob = image.read_bytes()
        magic, _, header, protected, size = struct.unpack_from("<IIHHI", blob)
        assert magic == 0x96F3B83D, name
        records, end = _tlvs(blob, header + size, 0x6908)
        assert end == header + size + protected, name
        counters = [(length, offset) for kind, length, offset in records if kind == 0x50]
        assert len(counters) == 1 and counters[0][0] == 4, name
        assert struct.unpack_from("<I", blob, counters[0][1])[0] >= 1, name
