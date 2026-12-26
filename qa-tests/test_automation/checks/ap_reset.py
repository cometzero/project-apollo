# SPDX-License-Identifier: MIT
"""AP warm reset and fresh firmware evidence for Cfg2 Product tests."""
import re
import time

MODE = "/sys/kernel/reboot/mode"


def _check_firmware(rse, si_cl0, secure):
    assert "Resetting system (warm) finished" in rse, rse[-1500:]
    assert not re.search(r"Starting TF-M BL1 main|Measured Boot\s*:", rse, re.I), rse[-1500:]
    assert "Unhandled exception:" not in si_cl0, si_cl0[-1500:]
    assert "Warm reset complete" in si_cl0, si_cl0[-1500:]
    assert re.search(r"Warm reset syndrome detected.*SCMI driver initialized", secure, re.S), secure[-1500:]
    for core in ("primary core", "core 1", "core 2", "core 3"):
        assert f"PFDI: OoR tests on {core} succeeded" in secure, secure[-1500:]
    # TF-A may report success even if SCP rejects the new boot's results.
    rejected = re.search(r"Received OoR PFDI status .* after Onl PFDI status", si_cl0)
    assert not rejected, rejected[0]


def reset_ap(mgr, *, from_uboot=False, stop_at_uboot=False):
    if not from_uboot:
        assert mgr.run_cmd("ap", f"echo warm > {MODE} && cat {MODE}", 60) == "warm"
    offsets = {port: len(mgr.read_log(port)) for port in ("ap", "rse", "si_cl0", "secure")}
    start = offsets.pop("ap")
    deadline = time.monotonic() + max(1800, mgr.platform_config["boot_timeout"])

    def wait_for(marker):
        rc, text = mgr._capture("ap", start, lambda log: (0, log) if marker in log else None,
                                deadline)
        assert rc == 0, (marker, rc, text[-1500:])
        return text

    # A successful reboot may interrupt the usual shell command trailer.
    mgr._write("ap", b"reset -w\n" if from_uboot else b"reboot\n", deadline)
    if stop_at_uboot:
        wait_for("Hit any key to stop autoboot")
        mgr._write("ap", b"\n", deadline)
        ap = wait_for("=> ")
    else:
        login = "apollo-qvp login:" if mgr.platform_config["type"] == "qbox" else "apollo-fvp login:"
        ap = wait_for(login)
        assert "Booting Linux on physical CPU" in ap, ap[-1500:]
    origin = r"resetting\s*\.\.\." if from_uboot else "Restarting system"
    assert re.search(origin + r".*U-Boot 20", ap, re.S), ap[-1500:]
    _check_firmware(**{port: mgr.read_log(port)[start:] for port, start in offsets.items()})
    if not stop_at_uboot:
        mgr.login_primary(start=start + ap.rindex(login))
