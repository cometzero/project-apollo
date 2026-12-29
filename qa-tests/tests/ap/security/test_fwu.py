# SPDX-FileCopyrightText: Copyright 2026 Arm Limited and/or its affiliates
# SPDX-License-Identifier: MIT
"""Apollo Cfg2 adaptation of Arm v2.3 test_fwu and its partial ESRT checks."""

import json
from pathlib import Path
import re
import ssl
import time

import pytest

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
    scp = re.findall(r"\[\s*0\.0+\] (v\d+\.\d+\.\d+[^\s]*)", logs["si_cl0"])
    zephyr = re.findall(r"Booting Zephyr OS build (\S+) \*\*\*", logs["si_cl1"])
    assert len(scp) == len(zephyr) == boots, (scp, zephyr, boots)
    return scp[-1], zephyr[-1]


def _reboot(manager, bank, trial, capsule, count):
    offsets = {name: len(manager.read_log(name)) for name in ("ap", "secure", "rse", "si_cl0", "si_cl1")}
    manager.run_cmd("ap", "reboot", 30)
    deadline = time.monotonic() + max(900, manager.platform_config["boot_timeout"])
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
    if trial:
        assert re.search(rf"FWU: Updating {count} payload\(s\).*Applying capsule {re.escape(capsule)} succeeded\."
                         r".*Reboot after firmware update\..*FWU: System booting in Trial State", ap, re.S), ap[-3000:]
    else:
        assert "FWU: Updating" not in ap
        assert "FWU: System booting in Regular State" in ap
    assert re.findall(r"Attempting to boot image (\d+)", logs["rse"])[-1:] == [str(bank)]
    assert re.findall(r"Booting with partition FIP_([AB])", logs["secure"])[-1:] == ["AB"[bank]]
    manager.login_primary(start=offsets["ap"] + login.start())
    assert manager.run_cmd("ap", "systemctl is-system-running --wait", 240) == "running"
    return _si_builds(logs, 2 if trial else 1)


def test_consecutive_partial_fwu(platform_driver, session_manager, record_property):
    _update(platform_driver, session_manager, record_property, partial=True)


def test_full_fwu(platform_driver, session_manager, record_property):
    _update(platform_driver, session_manager, record_property, partial=False)


def _update(platform_driver, session_manager, record_property, partial):
    mgr = session_manager
    run = platform_driver.run_dir.resolve()
    if platform_driver.config["type"] == "fvp":
        media = list(platform_driver.media.values())
    else:
        env = json.loads((run / "board-launch.json").read_text())["environment"]
        media = [Path(env["QBOX_RDASPEN_" + name]) for name in
                 ("ROOTFS", "EXTRA_BLK1", "RSE_FLASH", "RSE_OTP", "AP_FLASH")]
    assert len(set(media)) == 5
    for image in media:
        path = image.resolve(strict=True)
        assert path.is_relative_to(run) and path.stat().st_nlink == 1, path
    capsule = "partial-fw.cap" if partial else "fw.cap"
    prefix = "partial-update-" if partial else ""
    manifest = platform_driver.deploy_dir / f"{prefix}efi-capsule-image.img.json"
    payloads = {p["Component"]: p["Guid"].lower() for p in json.loads(manifest.read_text())["Payloads"]
                if p["Component"] not in ("DUMMY_START", "DUMMY_END")}
    expected = {"SCP-FW", "FIP", "SI-CL1"}
    if not partial:
        expected.update(("BL2", "TFM_S"))
    assert payloads.keys() == expected and len(set(payloads.values())) == len(expected)
    initial = _si_builds({port: mgr.read_log(port) for port in ("si_cl0", "si_cl1")}, 1)
    record_property("si_initial", " ".join(initial))
    assert mgr.run_cmd("ap", "systemctl is-system-running --wait", 240) == "running"
    before = _esrt(mgr)
    for bank in ((1, 0) if partial else (1,)):
        mgr.run_cmd("ap", "set -e; mount /dev/vda1 /boot; mount -o ro /dev/vdb1 /mnt; "
                    f"mkdir -p /boot/EFI/UpdateCapsule; cp /mnt/{capsule} /boot/EFI/UpdateCapsule/; "
                    f"sync; cmp /mnt/{capsule} /boot/EFI/UpdateCapsule/{capsule}", 120)
        trial = _reboot(mgr, bank, True, capsule, len(payloads))
        for banner, image in zip(trial, ("si0_ramfw.bin", "zephyr-demos-cl1.bin")):
            assert banner.encode() in (platform_driver.deploy_dir / image).read_bytes(), (image, banner)
        regular = _reboot(mgr, bank, False, capsule, len(payloads))
        assert regular == trial, (regular, trial)
        record_property(f"si_bank_{bank}", " ".join(regular))
        after = _esrt(mgr)
        _validate_esrt(before, after, set(payloads.values()), repeated=bank == 0)
        before = after
