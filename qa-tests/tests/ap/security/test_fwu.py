# SPDX-FileCopyrightText: Copyright 2026 Arm Limited and/or its affiliates
# SPDX-License-Identifier: MIT
"""Apollo Cfg2 adaptation of Arm v2.3 test_fwu and its partial ESRT checks."""

import json
from mmap import ACCESS_READ, mmap
from pathlib import Path
import re
import ssl
import time

import pytest

from scripts.inspect.inspect_qbox_fvp_rd_aspen_fwu import analyze_metadata

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("security"),
              pytest.mark.image("product-only"), pytest.mark.destructive]


def test_deployed_capsule_certificate(deploy_dir):
    """Catch a stale U-Boot .incbin after the Yocto certificate is renewed."""
    cert = deploy_dir / f"capsule_cert_{deploy_dir.name}.crt"
    der = ssl.PEM_cert_to_DER_cert(cert.read_text())
    for name in ("u-boot.bin", "efi-capsule-image.img.uefi.capsule",
                 "partial-update-efi-capsule-image.img.uefi.capsule"):
        if der not in (deploy_dir / name).read_bytes():
            pytest.fail(f"{name} lacks {cert.name}")


def _esrt(manager):
    rows = manager.run_cmd("ap", 'set -e; for d in /sys/firmware/efi/esrt/entries/entry*; '
                           'do cd "$d"; cat fw_class fw_version lowest_supported_fw_version '
                           'last_attempt_version last_attempt_status | xargs; done', 60)
    entries = {}
    for guid, *fields in re.findall(r"(?im)^([0-9a-f-]{36}) (\d+) (\d+) (\d+) (\d+)$", rows):
        entries[guid.lower()] = tuple(map(int, fields))
    assert len(entries) == 5, rows
    return entries


def _validate_esrt(before, after, selected, repeated):
    assert before.keys() == after.keys() and selected <= before.keys()
    for guid, entry in after.items():
        if guid not in selected:
            assert entry == before[guid], (guid, before[guid], entry)
            continue
        version, lowest, attempt, status = entry
        assert 0 < lowest <= version and attempt == version and status == 0, (guid, entry)
        if repeated:
            # The second installation uses the same signed capsule on the other bank.
            assert version == before[guid][0], (guid, before[guid], entry)
        else:
            assert version > before[guid][0], (guid, before[guid], entry)


def _si_builds(logs, boots):
    # Capsule processing boots the old bank once before switching to Trial.
    assert "PFDI monitor timeout" not in logs["si_cl0"], logs["si_cl0"][-3200:]
    scp = re.findall(r"\[\s*0\.0+\] (v\d+\.\d+\.\d+[^\s]*)", logs["si_cl0"])
    zephyr = re.findall(r"Booting Zephyr OS build (\S+) \*\*\*", logs["si_cl1"])
    assert len(scp) == len(zephyr) == boots, (scp, zephyr, boots)
    return scp[-1], zephyr[-1]


def _stage(mgr, capsule):
    mgr.run_cmd("ap", "set -e; if [ -b /dev/vda1 ]; then esp=vda1; cap=vdb1; "
                "else esp=sda1; cap=sdd1; fi; "
                "mount /dev/$esp /boot; mount -o ro /dev/$cap /mnt; "
                f"mkdir -p /boot/EFI/UpdateCapsule; cp /mnt/{capsule} /boot/EFI/UpdateCapsule/; "
                f"sync; cmp /mnt/{capsule} /boot/EFI/UpdateCapsule/{capsule}", 120)


def _reboot(manager, banks, capsule=None, count=0, *, reject=False, interrupt=False):
    offsets = {name: len(manager.read_log(name)) for name in ("ap", "secure", "rse", "si_cl0", "si_cl1")}
    deadline = time.monotonic() + max(900, manager.platform_config["boot_timeout"])
    manager._write("ap", b"reboot\n", deadline)
    if interrupt:
        # ExitBootServices accepts the Trial bank, so stop the second autoboot.
        for marker, command in (("Hit any key to stop autoboot", b" "), ("=> ", b"reset\n")):
            pattern = re.compile(r"FWU: System booting in Trial State.*" + re.escape(marker), re.S)
            rc, text = manager._capture("ap", offsets["ap"],
                                        lambda log: (0, log) if pattern.search(log) else None,
                                        deadline)
            assert rc == 0 and "ExitBootServices" not in text, text[-1500:]
            manager._write("ap", command, deadline)
    while True:
        logs = {name: manager.read_log(name)[start:] for name, start in offsets.items()}
        ap = logs["ap"]
        assert "Unhandled exception:" not in logs["si_cl0"], logs["si_cl0"][-3200:]
        login = re.search(r"apollo-[qf]vp login:", ap)
        if login:
            break
        assert manager.is_running() and time.monotonic() < deadline, {
            name: text[-500:] for name, text in logs.items()}
        time.sleep(1)
    states = ["Regular"]
    if capsule:
        result = "failed" if reject else "succeeded"
        assert re.search(rf"FWU: Updating {count} payload\(s\).*Applying capsule {re.escape(capsule)} {result}\."
                         r".*Reboot after firmware update\.", ap, re.S), ap[-3000:]
        states.append("Regular" if reject else "Trial")
        if interrupt:
            states.append("Regular")
    else:
        assert "FWU: Updating" not in ap
    assert re.findall(r"FWU: System booting in (\w+) State", ap) == states, ap[-3000:]
    assert re.findall(r"Attempting to boot image (\d+)", logs["rse"]) == list(map(str, banks))
    assert re.findall(r"Booting with partition FIP_([AB])", logs["secure"]) == ["AB"[b] for b in banks]
    manager.login_primary(start=offsets["ap"] + login.start())
    assert manager.run_cmd("ap", "systemctl is-system-running --wait", 240) == "running"
    return _si_builds(logs, len(banks))


def test_consecutive_partial_fwu(platform_driver, session_manager, record_property):
    _update(platform_driver, session_manager, record_property, partial=True)


def test_full_fwu(platform_driver, session_manager, record_property):
    _update(platform_driver, session_manager, record_property, partial=False)


def _qbox_media(run):
    env = json.loads((run / "board-launch.json").read_text())["environment"]
    return {name: Path(env["QBOX_RDASPEN_" + name]) for name in
            ("ROOTFS", "EXTRA_BLK1", "RSE_FLASH", "RSE_OTP", "AP_FLASH")}


def _check_regular_bank(driver, bank):
    if driver.config["type"] != "qbox":
        return
    media = _qbox_media(driver.run_dir)
    with (media["RSE_FLASH"].open("rb") as rse, media["AP_FLASH"].open("rb") as ap,
          mmap(rse.fileno(), 0, access=ACCESS_READ) as rse_map,
          mmap(ap.fileno(), 0, access=ACCESS_READ) as ap_map):
        metadata = analyze_metadata(rse_map, ap_map)
    for first, backup in metadata.values():
        assert first["crc_valid"] and backup["crc_valid"] and first["sha256"] == backup["sha256"], metadata
    assert metadata["rse_private_metadata"][0]["boot_index"] == bank, metadata
    active = metadata["ap_fwu_metadata"][0]
    assert active["active_index"] == bank and active["bank_state"][bank] == "0xfc", metadata


def _payloads(platform_driver, partial):
    run = platform_driver.run_dir.resolve()
    if platform_driver.config["type"] == "fvp":
        media = list(platform_driver.media.values())
    else:
        media = _qbox_media(run).values()
    assert len(set(media)) == 5
    for image in media:
        path = image.resolve(strict=True)
        assert path.is_relative_to(run) and path.stat().st_nlink == 1, path
    prefix = "partial-update-" if partial else ""
    manifest = platform_driver.deploy_dir / f"{prefix}efi-capsule-image.img.json"
    payloads = {p["Component"]: p["Guid"].lower() for p in json.loads(manifest.read_text())["Payloads"]
                if p["Component"] not in ("DUMMY_START", "DUMMY_END")}
    expected = {"SCP-FW", "FIP", "SI-CL1"}
    if not partial:
        expected.update(("BL2", "TFM_S"))
    assert payloads.keys() == expected and len(set(payloads.values())) == len(expected)
    return payloads


def _update(platform_driver, mgr, record_property, partial):
    payloads = _payloads(platform_driver, partial)
    capsule = "partial-fw.cap" if partial else "fw.cap"
    initial = _si_builds({port: mgr.read_log(port) for port in ("si_cl0", "si_cl1")}, 1)
    record_property("si_initial", " ".join(initial))
    assert mgr.run_cmd("ap", "systemctl is-system-running --wait", 240) == "running"
    before = _esrt(mgr)
    record_property("esrt_initial", json.dumps(before))
    for bank in ((1, 0) if partial else (1,)):
        _stage(mgr, capsule)
        trial = _reboot(mgr, [bank ^ 1, bank], capsule, len(payloads))
        for banner, image in zip(trial, ("si0_ramfw.bin", "zephyr-demos-cl1.bin")):
            assert banner.encode() in (platform_driver.deploy_dir / image).read_bytes(), (image, banner)
        regular = _reboot(mgr, [bank])
        assert regular == trial, (regular, trial)
        record_property(f"si_bank_{bank}", " ".join(regular))
        after = _esrt(mgr)
        _validate_esrt(before, after, set(payloads.values()), repeated=bank == 0)
        _check_regular_bank(platform_driver, bank)
        record_property(f"esrt_bank_{bank}", json.dumps(after))
        before = after
    return payloads, after


def _check_unchanged(before, after):
    assert before.keys() == after.keys()
    for guid, entry in after.items():
        assert entry[:2] == before[guid][:2], (guid, before[guid], entry)


def test_trial_reset_fwu(platform_driver, session_manager, record_property):
    mgr = session_manager
    payloads = _payloads(platform_driver, partial=False)
    _si_builds({port: mgr.read_log(port) for port in ("si_cl0", "si_cl1")}, 1)
    before = _esrt(mgr)
    record_property("esrt_initial", json.dumps(before))
    _stage(mgr, "fw.cap")
    _reboot(mgr, [0, 1, 0], "fw.cap", len(payloads), interrupt=True)
    after = _esrt(mgr)
    record_property("esrt_reverted", json.dumps(after))
    _check_unchanged(before, after)
    _check_regular_bank(platform_driver, 0)
    for guid in payloads.values():
        assert after[guid][2] > before[guid][0] and after[guid][3] == 1, (guid, after[guid])


def test_reject_old_bl2_fwu(deploy_dir, request, record_property):
    if not (deploy_dir / "reject.cap").is_file():
        pytest.skip("Requires a private EFI disk containing reject.cap with the original BL2")
    platform_driver = request.getfixturevalue("platform_driver")
    mgr = request.getfixturevalue("session_manager")
    payloads, before = _update(platform_driver, mgr, record_property, partial=False)
    _stage(mgr, "reject.cap")
    _reboot(mgr, [1, 1], "reject.cap", len(payloads), reject=True)
    after = _esrt(mgr)
    record_property("esrt_rejected", json.dumps(after))
    _check_unchanged(before, after)
    _check_regular_bank(platform_driver, 1)
    version, lowest, attempt, status = after[payloads["BL2"]]
    assert 0 < attempt < lowest <= version and status == 3, after
