import pytest

from scripts.run.qbox_apollo_runtime import (
    RELEASE_AP_ERRORS, RELEASE_BL1_MAIN, RELEASE_BL2_MEASURED,
    release_ap_boot_marker_hits, release_boot_marker_hits,
)
from test_automation.checks.profiles import require_log_markers

pytestmark = [pytest.mark.domain("rse"), pytest.mark.category("boot"), pytest.mark.image("any")]


def test_rse_normal_boot_and_ap_power_on(platform_base_obj):
    mgr = platform_base_obj.mgr
    rse = mgr.read_log(mgr.get_port("rse"))
    if RELEASE_BL1_MAIN in rse:
        hits = release_boot_marker_hits({"rse": rse})
        for stage in ("rse_boot", "rse_scp_handoff"):
            missing = [name for name, ok in hits[stage].items() if not ok]
            assert not missing, f"rse: missing {stage} evidence: {missing}"
        assert "SI CL0 is released out of reset" in rse and "Booting TF-M" in rse
        assert "[ERR]" not in rse, "rse: boot error reported"
        return
    require_log_markers(platform_base_obj, "rse", (
        "Starting TF-M BL1_1", "Starting TF-M BL1_2", "Init SCMI comm to SCP succeeded",
        "RSE to SCP SCMI power on AP succeeded", "Jumping to the first image slot",
        "Booting TF-M",
    ))


def test_rse_measured_boot(platform_base_obj):
    mgr = platform_base_obj.mgr
    rse = mgr.read_log(mgr.get_port("rse"))
    if RELEASE_BL1_MAIN in rse:
        assert RELEASE_BL2_MEASURED in rse, "rse: missing BL2 measurement"
        # v2.3 reports the subsequent authenticated handoff on the secure UART.
        secure = mgr.read_log(mgr.get_port("secure"))
        stages = release_ap_boot_marker_hits(secure)
        assert all(stages.values()), f"secure: incomplete cold boot: {stages}"
        errors = [msg for msg in RELEASE_AP_ERRORS if msg in secure]
        assert not errors, f"secure: authentication errors: {errors}"
        return
    require_log_markers(platform_base_obj, "rse", (
        "MeasuredBoot: Extending measurement for sw_type: BL2",
        "MeasuredBoot: Extending measurement for sw_type: BL_33",
    ))


def test_rse_fw_encryption_during_boot(platform_base_obj):
    """Check the v2.3 default boot slot, independently of build-time metadata."""
    mgr = platform_base_obj.mgr
    rse = mgr.read_log(mgr.get_port("rse"))
    if "Starting TF-M BL1_1" in rse and RELEASE_BL1_MAIN not in rse:
        pytest.skip("Firmware encryption evidence requires v2.3 BL1 main")
    for marker in (RELEASE_BL1_MAIN, "BL2 image validated successfully",
                   "BL2 image decrypted successfully", "Jumping to BL2", "Starting bootloader",
                   "PSA Crypto init done, sig_type: EC-P256", "Key hash matched for image 0 at slot 0",
                   "Image 0 loaded from the primary slot", "Booting TF-M"):
        assert marker in rse, f"rse: missing {marker}"
