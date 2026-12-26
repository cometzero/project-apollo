# SPDX-License-Identifier: MIT
"""Arm Cfg2 TF-A deploy checks. These do not establish runtime decryption."""
from pathlib import Path
import re
import struct
import subprocess

import pytest

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("boot"), pytest.mark.image("any")]


@pytest.mark.parametrize("key,expected", [("TFA_DECRYPTION_SUPPORT", "aes_gcm"),
                                          ("TFA_ENCRYPT_BL31", "1"), ("TFA_ENCRYPT_BL32", "1"),
                                          ("TFA_ENCRYPT_BL33", "1")])
def test_tfa_flags(cfg2_testdata, key, expected):
    assert cfg2_testdata.get(key) == expected, key


@pytest.mark.parametrize("stage", ["BL31", "BL32", "BL33"])
def test_fip_encryption_header(deploy_dir, auto_platform_config_data, cfg2_testdata, stage):
    assert cfg2_testdata["TFA_DECRYPTION_SUPPORT"] == "aes_gcm" and cfg2_testdata["TFA_ENCRYPT_" + stage] == "1"
    tool = (Path(auto_platform_config_data["build_dir"]) / "tmp/sysroots-components"
            / "x86_64/fiptool-native/usr/bin/fiptool")
    image = deploy_dir / "trusted-firmware-a/fip.bin"
    info = subprocess.check_output([tool, "info", image], text=True, timeout=30)
    entries = re.findall(rf"\b{stage}\b[^:]*: offset=(0x\w+), size=(0x\w+)", info)
    assert len(entries) == 1, info
    offset, size = (int(n, 16) for n in entries[0])
    assert size > 12 + 12 + 16 and offset + size <= image.stat().st_size
    with image.open("rb") as stream:
        stream.seek(offset)
        magic, algorithm, flags, iv, tag = struct.unpack("<IHHHH", stream.read(12))
    assert magic == 0xAA640001 and algorithm == 0 and flags in (0, 1)
    assert (iv, tag) == (12, 16)
