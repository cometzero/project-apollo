# SPDX-License-Identifier: MIT
import json
from pathlib import Path
import re
import struct
import zlib

import pytest

from scripts.inspect import inspect_qbox_fvp_rd_aspen_fwu as fwu
from scripts.inspect import inspect_rse_flash_storage as storage
from scripts.run import qbox_apollo_runtime as runtime


def test_runtime_matches_arm_firmware_cfg():
    cfg = (Path(__file__).resolve().parents[1] / "arm-zena-css/yocto/meta-zena-css-bsp/"
           "recipes-bsp/images/files/fvp-rd-aspen/firmware.cfg").read_text()
    offsets = {key: int(value, 16) for key, value in
               re.findall(r"partition (\w+) \{\s+offset = (0x[\da-fA-F]+)", cfg)}
    assert runtime.RSE_BOOT_FLASH_IMAGE_SLOT_OFFSETS == [
        offsets[f"{component}_{bank}"] for bank in ("primary", "secondary")
        for component in ("tfm_s", "si_cl0", "si_cl1")
    ]
    for device, start, end in (("BOOT", "tfm_bl2_primary", "tfm_bl2_secondary"),
                               ("AP", "FIP_A", "FIP_B")):
        spec = runtime.RANGE_LIMITED_FLASH_DMI_DEFAULTS[f"QBOX_RDASPEN_{device}_FLASH_DMI_RANGES"]
        base, size = (int(v, 16) for v in spec.split(":"))
        assert (base, base + size) == (offsets[start], offsets[end])
    assert runtime.HOST_AP_FLASH_LOGICAL_BASE == 0x70286000
    assert runtime.rse_storage_direct_fastpath_spec() == "0xb3007000:0x100000"
    assert storage.RSE_FLASH_ITS_OFFSET == runtime.RSE_BOOT_FLASH_STORAGE_OFFSET
    assert storage.RSE_FLASH_ITS_SIZE == runtime.RSE_BOOT_FLASH_STORAGE_SIZE


def _gpt(entries):
    data = bytearray(128 * 512)
    for i, (name, start, end) in enumerate(entries):
        struct.pack_into("<16s16xQQ8x72s", data, 1024 + i * 128, b"X", start, end,
                         name.encode("utf-16le"))
    struct.pack_into("<8sII8xQQQQ16xQIII", data, 512, b"EFI PART", 65536, 92,
                     1, 127, 34, 94, 2, 128, 128, zlib.crc32(data[1024:17408]))
    struct.pack_into("<I", data, 528, zlib.crc32(data[512:604]))
    return data


def test_banks_follow_names_and_keep_fip_capacity():
    rse = _gpt([(f"{name}_{bank}", start, start + 1)
                for bank, base in (("secondary", 60), ("primary", 35))
                for start, name in zip(range(base, base + 8, 2),
                                       ("tfm_bl2", "tfm_s", "si_cl0", "si_cl1"))])
    ap = _gpt([("FIP_B", 48, 55), ("FIP_A", 40, 42)])
    banks = fwu.analyze_banks(rse, ap)
    assert banks[2]["primary"]["offset"] == hex(39 * 512)
    assert banks[4]["secondary"]["offset"] == hex(66 * 512)
    assert banks[3]["primary_gpt_size"] == hex(3 * 512)
    assert banks[3]["slot_size"] == hex(8 * 512)
    ap[1024] ^= 1
    with pytest.raises(ValueError, match="CRC"):
        fwu.gpt_partitions(ap)


@pytest.mark.parametrize("entries", [
    [("A", 34, 40), ("A", 41, 42)], [("A", 34, 40), ("B", 40, 42)], [("A", 34, 95)]
])
def test_invalid_partition(entries):
    with pytest.raises(ValueError):
        fwu.gpt_partitions(_gpt(entries))


def test_firmware_owns_crc_metadata(tmp_path):
    body = bytes([1, 0, 2]) + bytes(84)
    record = struct.pack("<I", zlib.crc32(body)) + body
    flash = tmp_path / "flash"
    original = bytes(0x5000) + record + bytes(4096 - len(record)) + record
    flash.write_bytes(original)
    result = runtime.init_rse_fwu_private_metadata(
        flash, enabled=True, writable_copy=True, release_rse_fw=True)
    assert not result["changed"] and flash.read_bytes() == original
    parsed = fwu.parse_private_metadata(original, 0x5000)
    assert parsed["crc_valid"] and parsed["boot_index"] == 1
    assert parsed["last_trial_index"] == 0 and parsed["fwu_image_state"][0] == 2
    assert not fwu.parse_private_metadata(bytes(91), 0)["crc_valid"]
    assert fwu.parse_private_metadata(bytes(68), 0, legacy=True)["all_zero_ready"]


def test_storage_preservation_is_exact_and_legacy_requires_reset(tmp_path):
    src, dst, otp = (tmp_path / name for name in ("src", "dst", "otp"))
    otp.write_bytes(b"seed")
    src.write_bytes(b"old")
    start, end = 0x3007000, 0x3107000

    def prepare():
        _, status, lock = runtime.prepare_persistent_rse_flash(
            src, dst, reset=False, minimum_size=end + 1,
            storage_compatibility=runtime.rse_storage_compatibility(otp))
        lock.close()
        return status

    assert prepare()["action"] == "created"
    with dst.open("r+b") as f:
        f.seek(start - 1)
        f.write(b"XA")
        f.seek(end - 1)
        f.write(b"BY")
    src.write_bytes(b"new")
    assert prepare()["action"] == "storage-preserved"
    with dst.open("rb") as f:
        assert f.read(3) == b"new"
        f.seek(start - 1)
        assert f.read(2) == b"\xffA"
        f.seek(end - 1)
        assert f.read(2) == b"B\xff"
    sidecar = tmp_path / "dst.source.json"
    sidecar.write_text(json.dumps({"format_version": 2}))
    before = runtime.sha256_file(dst)
    with pytest.raises(RuntimeError, match="incompatible"):
        prepare()
    assert runtime.sha256_file(dst) == before


def test_fip_entry_cannot_cross_the_bank_boundary():
    data = bytearray(4096)
    struct.pack_into("<I", data, 512, fwu.FIP_TOC_HEADER_NAME)
    struct.pack_into("<16sQQQ", data, 528, b"FIP", 1000, 32, 0)
    slot = fwu.analyze_slot(data, offset=512, size=1024, parser="fip")
    assert slot["image"]["reason"] == "fip_entry_out_of_range"


def test_ap_metadata_crc_covers_the_declared_size():
    data = bytearray(512)
    struct.pack_into("<IIIIH", data, 4, 2, 1, 0, 440, 32)
    struct.pack_into("<I", data, 0, zlib.crc32(data[4:440]))
    data[-1] = 1
    assert fwu.parse_fwu_metadata_v2(data, 0)["crc_valid"]
    data[8] ^= 1
    assert not fwu.parse_fwu_metadata_v2(data, 0)["crc_valid"]
