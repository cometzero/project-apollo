# SPDX-License-Identifier: MIT
import base64
import zlib
from pathlib import Path

import pytest

if not __debug__:
    raise RuntimeError("validation requires Python assertions")


@pytest.hookimpl(trylast=True)
def pytest_runtest_call(item):
    if item.name != "test_ufs_rpmb":
        return
    from test_automation.checks.profiles import run_ap_command

    p = item.funcargs["platform_base_obj"]
    assert p.target == "qbox"
    state = p.mgr.log_dir / "state" / "ufs-rpmb.img"
    assert state.is_file() and not state.is_symlink() and state.stat().st_nlink == 1
    script = (
        Path("tests/ap/devices/ufs_rpmb_probe.py").read_text().split("if __name__")[0]
        + """
with open(find_device(), "r+b",buffering=0) as dev:
    fd=dev.fileno()
    assert counter(fd)==1
    exchange(fd,1,frame(1,mac=os.urandom(32)),1)
    print("PASS second key rejected")
    run(fd,"--verify-disposable-qemu")
"""
    )
    data = base64.b64encode(zlib.compress(script.encode())).decode()
    out = run_ap_command(
        p,
        f"""python3 -c 'import zlib,base64; exec(zlib.decompress(base64.b64decode("{data}")))'""",
        180,
    )
    print(out)
    assert "PASS second key rejected" in out and "PASS RPMB signed 2-block" in out
    print(
        run_ap_command(
            p,
            "ls -l /dev/tee*; dmesg | grep -i optee; ls -ld /sys/class/rpmb* || true; ls /sys/bus/rpmb/devices/ || true; command -v tee-supplicant || true; cat /sys/class/tee/tee*/impl_id || true; true",
            60,
        )
    )
