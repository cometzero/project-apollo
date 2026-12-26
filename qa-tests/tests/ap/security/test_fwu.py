# SPDX-FileCopyrightText: Copyright 2026 Arm Limited and/or its affiliates
# SPDX-License-Identifier: MIT
"""Apollo Cfg2 adaptation of Arm v2.3 test_fwu and its partial ESRT checks."""

import json
from pathlib import Path
import re
import time

import pytest

from test_automation.targets.qbox.networking import AP_SHELL

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("security"),
              pytest.mark.image("product-only"), pytest.mark.destructive]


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


def _reboot(manager, bank, trial):
    offsets = {name: len(manager.read_log(name)) for name in ("ap", "secure", "rse", "si_cl0")}
    manager.run_cmd("ap", "reboot", 30)
    deadline = time.monotonic() + max(900, manager.platform_config["boot_timeout"])
    while True:
        logs = {name: manager.read_log(name)[start:] for name, start in offsets.items()}
        ap = logs["ap"]
        assert "Unhandled exception:" not in logs["si_cl0"], logs["si_cl0"][-3200:]
        if re.search(r"apollo-[qf]vp login:", ap):
            break
        assert manager.is_running() and time.monotonic() < deadline, {
            name: text[-500:] for name, text in logs.items()}
        time.sleep(1)
    if trial:
        assert re.search(r"FWU: Updating 3 payload\(s\).*Applying capsule partial-fw\.cap succeeded\."
                         r".*Reboot after firmware update\..*FWU: System booting in Trial State", ap, re.S), ap[-3000:]
    else:
        assert "FWU: Updating" not in ap
        assert "FWU: System booting in Regular State" in ap
    assert re.findall(r"Attempting to boot image (\d+)", logs["rse"])[-1:] == [str(bank)]
    assert re.findall(r"Booting with partition FIP_([AB])", logs["secure"])[-1:] == ["AB"[bank]]
    # login_primary scans the entire log, including shells from previous boots.
    cursor = len(manager.read_log("ap"))
    deadline = time.monotonic() + 120
    manager._write("ap", b"root\n", deadline)
    rc, output = manager._capture("ap", cursor, lambda text: (0, text) if re.search(AP_SHELL, text)
                                  else None, deadline)
    assert rc == 0, output
    assert manager.run_cmd("ap", "systemctl is-system-running --wait", 240) == "running"


def test_consecutive_partial_fwu(platform_driver, session_manager):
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
    manifest = platform_driver.deploy_dir / "partial-update-efi-capsule-image.img.json"
    payloads = {p["Component"]: p["Guid"].lower() for p in json.loads(manifest.read_text())["Payloads"]
                if p["Component"] not in ("DUMMY_START", "DUMMY_END")}
    assert payloads.keys() == {"SCP-FW", "FIP", "SI-CL1"} and len(set(payloads.values())) == 3
    assert mgr.run_cmd("ap", "systemctl is-system-running --wait", 240) == "running"
    before = _esrt(mgr)
    for bank in (1, 0):
        mgr.run_cmd("ap", "set -e; mount /dev/vda1 /boot; mount -o ro /dev/vdb1 /mnt; "
                    "mkdir -p /boot/EFI/UpdateCapsule; cp /mnt/partial-fw.cap /boot/EFI/UpdateCapsule/; "
                    "sync; cmp /mnt/partial-fw.cap /boot/EFI/UpdateCapsule/partial-fw.cap", 120)
        _reboot(mgr, bank, trial=True)
        _reboot(mgr, bank, trial=False)
        after = _esrt(mgr)
        _validate_esrt(before, after, set(payloads.values()), repeated=bank == 0)
        before = after
