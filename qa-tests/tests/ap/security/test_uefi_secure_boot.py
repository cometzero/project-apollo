# SPDX-License-Identifier: MIT
"""Arm v2.3 Baremetal UEFI Secure Boot on the private Product disk."""
import re
import shutil
import subprocess
import time
from uuid import UUID

import pytest

from scripts.run.qbox_apollo_runtime import mtools_image_arg
from test_automation.checks.ap_reset import reset_ap

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("security"),
              pytest.mark.image("product-only")]


def test_deployed_kernel_signatures(deploy_dir, tmp_path):
    for tool in ("mcopy", "sbverify"):
        if not shutil.which(tool):
            pytest.skip(f"{tool} is required to inspect the deployed ESP")
    disk = deploy_dir / f"nexios-image-{deploy_dir.name}.wic"
    for name in ("Image", "Image.unsigned"):
        image = tmp_path / name
        subprocess.run(["mcopy", "-i", mtools_image_arg(disk), f"::/{name}", image], check=True)
        result = subprocess.run(["sbverify", "--list", image], text=True, check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if name == "Image":
            assert re.findall(r"(?m)^signature (\d+)$", result.stdout) == ["1"], result.stdout
        else:
            assert "No signature table present" in result.stdout, result.stdout


def _uboot(mgr, command):
    start = len(mgr.read_log("ap"))
    deadline = time.monotonic() + 300
    mgr._write("ap", (command + "\n").encode(), deadline)
    rc, output = mgr._capture("ap", start, lambda text: (0, text)
                              if text.endswith("\n=> ") else None, deadline)
    assert rc == 0, (command, rc, output[-1000:])
    return output


def _check_variable(name, output):
    guid = ("8be4df61-93ca-11d2-aa0d-00e098032b8c (EFI_GLOBAL_VARIABLE_GUID)"
            if name in ("PK", "KEK") else
            "d719b2cb-3d3a-4596-a3bc-dad00e67656f (EFI_IMAGE_SECURITY_DATABASE_GUID)")
    assert re.search(rf"(?m)^{name}:\n +{re.escape(guid)}\n"
                     r"(?: +[0-9 :-]+\n)? +NV\|BS\|RT\|AT, DataSize = 0x[1-9a-f][0-9a-f]*$",
                     output), output


@pytest.mark.destructive
def test_unsigned_kernel_image(cfg2_testdata, session_manager):
    assert cfg2_testdata["UEFI_SECURE_BOOT"] == "1"
    mgr = session_manager
    boot_id = "cat /proc/sys/kernel/random/boot_id"
    before = UUID(mgr.run_cmd("ap", boot_id, 60))
    interface = "scsi" if "UFS: Boot W-LU 0xb0 verified" in mgr.read_log("ap") else "virtio"
    reset_ap(mgr, stop_at_uboot=True)
    for name in ("PK", "KEK", "db", "dbx"):
        _check_variable(name, _uboot(mgr, f"env print -e -n {name}"))

    loaded = _uboot(mgr, f"load {interface} 0:1 ${{loadaddr}} Image.unsigned")
    assert re.search(r"(?m)^[1-9]\d* bytes read\b", loaded), loaded
    rejected = _uboot(mgr, "bootefi ${loadaddr}")
    assert re.search(r"(?m)^Booting /Image\.unsigned\nImage not authenticated$", rejected), rejected
    assert "Booting Linux on physical CPU" not in rejected, rejected

    # A fresh signed boot must still work after the negative test.
    reset_ap(mgr, from_uboot=True)
    assert UUID(mgr.run_cmd("ap", boot_id, 60)) != before
    assert mgr.run_cmd("ap", "systemctl is-system-running --wait", 600) == "running"
