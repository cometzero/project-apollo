"""v2.3 BL1 main, signed MCUboot images and TF-A use distinct UARTs."""

from pathlib import Path

from scripts.run import qbox_apollo_runtime as runtime
from scripts.run import run_qbox_apollo_fvp_full as runner


def test_safety_boot_blocker_uses_the_producing_uart():
    scp = "[ERR] BL2: SCP is not ready. Abort"
    pfdi = "ERROR:   PFDI: OoR tests on primary core failed."
    assert runtime.classify_known_runtime_blocker({"rse": scp}) == "rse_scp_not_ready"
    assert runtime.classify_known_runtime_blocker({"secure_console": pfdi}) == "ap_primary_pfdi_oor_failed"
    assert runtime.classify_known_runtime_blocker({"primary_console": scp + pfdi}) is None
    assert runtime.classify_known_runtime_blocker({
        "secure_console": "ERROR:   PFDI: OoR tests on core 1 failed at test 7."
    }) is None


def test_login_between_systemd_terminal_sequences():
    text = ("\x1b]104\x1b\\apollo-qvp login: root\r\n"
            "\x1b]3008;start=session\x1b\\root@apollo-qvp:~# "
            "\x1b]0;window title\a")
    assert runner.clean_console_text(text) == "apollo-qvp login: root\nroot@apollo-qvp:~# "


def release_rse_log():
    lines = [
        "[INF] Starting TF-M BL1 main",
        "[INF] BL2 image validated successfully",
        "[INF] BL2 image decrypted successfully",
        "[INF] BL2 boot measurement submitted successfully",
        "[INF] Jumping to BL2",
        "[INF] Starting bootloader",
        "[INF] BL2: Init SCMI comm to SCP succeeded",
    ]
    for image in (4, 3, 2, 0):
        lines += [
            f"[INF] Key hash matched for image {image} at slot 0",
            f"[INF] Image {image} loaded from the primary slot",
        ]
    for name in ("SYSCTRL", "Peripheral Block", *(f"DSU Cluster{i}" for i in range(4)), "SMD"):
        lines.append(f"[INF] BL2: [NI710AE] NCI discovery programming successful: {name}")
    lines += [
        "[INF] BL2: RSE to SCP SCMI power on AP succeeded.",
        "[INF] Jumping to the first image slot",
        "SCMI Comms subscribed to power state notifications",
    ]
    return "\n".join(lines)


SECURE = """NOTICE:  BL2: v2.15.0(debug)
INFO:    SDS reset syndrome = 0x0
INFO:    FCONF: Config file with image ID:32 loaded at address = 0x2010
INFO:    Image id=3 loaded: 0x4000 - 0x1cde8
INFO:    Image id=4 loaded: 0xffc00000 - 0xffcba120
INFO:    Image id=5 loaded: 0xe0000000 - 0xe009b388
NOTICE:  BL2: Booting BL31
NOTICE:  BL31: v2.15.0(debug)"""


def test_release_success_requires_rse_and_tf_a_measurements_on_their_own_uarts():
    logs = {"rse": release_rse_log(), "secure_console": SECURE,
            "primary_console": "fvp-rd-aspen login:"}
    assert runtime.evaluate(logs, release_rse_fw=True)["passed"]
    assert not runtime.evaluate(logs)["passed"]
    wrong_uart = {**logs, "platform_stdout": logs["primary_console"], "primary_console": ""}
    assert not runtime.evaluate(wrong_uart, release_rse_fw=True)["passed"]
    # AP UART text or a passed authentication step cannot establish RSE measurement.
    for rse, secure in ((logs["rse"] + "\n" + SECURE, ""),
                        (logs["rse"].replace(runtime.RELEASE_BL2_MEASURED, ""), SECURE)):
        assert not runtime.evaluate({**logs, "rse": rse, "secure_console": secure},
                                    release_rse_fw=True)["passed"]


def test_ras_recovery_keeps_only_the_expected_warm_boot_alive():
    recovery = (
        "\nERROR:   CPU RAS: Uncontainable error detected\n"
        "ERROR:   CPU RAS: ESR_EL3 = 0xbe000211\n"
        "NOTICE:  BL2: v2.15.0\nINFO:    SDS reset syndrome = 0x8\n"
        "INFO:    Warm reset syndrome detected\n"
        "INFO:    Attestation skipped due to warm reboot, previous evidence will be reused\n"
    )
    logs = {"rse": release_rse_log() + "\nResetting system (warm) finished",
            "secure_console": SECURE + recovery, "primary_console": "apollo-qvp login:"}
    result = runtime.evaluate(logs, release_rse_fw=True)
    assert not result["passed"]
    failures = result["fail_patterns"]
    assert runtime.expected_ras_warm_reset(logs, failures)
    assert not runtime.expected_ras_warm_reset(logs, {**failures, "Kernel panic": True})
    assert not runtime.expected_ras_warm_reset({**logs, "rse": ""}, failures)
    for secure in (recovery, SECURE + recovery.replace("0x8", "0x0"), SECURE + recovery * 2):
        assert not runtime.expected_ras_warm_reset({**logs, "secure_console": secure}, failures)


def test_shutdown_requires_terminal_messages_on_both_uarts():
    linux = "Booting Linux on physical CPU 0x0\r\nreboot: Power down\r\n"
    rse = "SCMI ready\r\n[NOT][SCMI] System shutdown complete\r\r\n"
    logs = {"primary_console": linux, "rse": rse}
    assert runtime.system_shutdown_complete(logs)
    for bad in ({"primary_console": ""}, {"rse": ""}, {"primary_console": rse, "rse": linux},
                {"primary_console": linux + "U-Boot 2026.07"},
                {"rse": rse + "Starting TF-M BL1 main"},
                {"rse": "echo System shutdown complete"}):
        assert not runtime.system_shutdown_complete({**logs, **bad})


def test_ap_warm_resets_require_matching_requests_and_firmware_receipts():
    warm = ("\nNOTICE:  BL2: v2.15.0\nINFO:    SDS reset syndrome = 0x8\n"
            "INFO:    Warm reset syndrome detected\nINFO:    " + runtime.WARM_ATTESTATION_REUSE)
    receipt = "\nResetting system (warm) finished"
    linux = "apollo-qvp login: root\nreboot: Restarting system\n"
    logs = {"primary_console": linux + "=> reset -w\nresetting ...\n",
            "rse": release_rse_log() + receipt * 2, "secure_console": SECURE + warm * 2}
    result = runtime.evaluate(logs, release_rse_fw=True)
    assert not result["passed"]
    failures = result["fail_patterns"]
    assert runtime.expected_ap_warm_reset(logs, failures)
    # While the next reset starts, the previous receipts are still valid.
    assert runtime.expected_ap_warm_reset(
        {**logs, "secure_console": logs["secure_console"] + "\nNOTICE:  BL2: v2.15"}, failures)
    assert not runtime.expected_ap_warm_reset(logs, {**failures, "Kernel panic": True})
    for bad in (
        {"rse": release_rse_log() + receipt},
        {"rse": logs["rse"] + runtime.RELEASE_BL1_MAIN},
        {"primary_console": linux},
        {"primary_console": linux.replace("apollo-qvp login:", "") * 2},
        {"secure_console": warm * 2},
        {"secure_console": SECURE + warm.replace("0x8", "0x0") + warm},
        {"secure_console": SECURE + warm + runtime.WARM_ATTESTATION_REUSE},
        {"secure_console": SECURE + warm * 2 + "\nCPU RAS: Uncontainable error detected"},
    ):
        assert not runtime.expected_ap_warm_reset({**logs, **bad}, failures), bad


def test_release_private_inputs_can_use_an_already_provisioned_otp(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    otp = inputs / "otp.img"
    otp.write_bytes(bytes(65536))
    args = runner.parse_args(["--release-rse-fw", "--rse-otp", str(otp),
                              "--out-dir", str(tmp_path / "run")])
    assert args.release_rse_fw and not args.qbox_performance_preset
    assert args.rse_flash_backend == "systemc-strata"
    assert args.rse_fast_boot_sram_dmi
    legacy = runner.parse_args(["--release-rse-fw", "--rse-otp", str(otp),
                                "--out-dir", str(tmp_path / "run"), "--legacy-file-backed-sram"])
    assert not legacy.rse_fast_boot_sram_dmi


def test_signed_image_and_selection_must_match():
    rse = release_rse_log().replace("Image 2 loaded from the primary", "Image 2 loaded from the secondary")
    assert not runtime.release_boot_marker_hits({"rse": rse})["rse_boot"]["signed_image_2"]
    rse = rse.replace("matched for image 2 at slot 0", "matched for image 2 at slot 1")
    assert runtime.release_boot_marker_hits({"rse": rse})["rse_boot"]["signed_image_2"]


def test_release_stopped_at_sysctrl_reports_next_missing_handoff(tmp_path: Path):
    rse = release_rse_log().split("[INF] BL2: [NI710AE]", 1)[0]
    args = runner.parse_args(["--out-dir", str(tmp_path)])
    args.release_rse_fw = True
    status = runtime.evaluate({"rse": rse}, release_rse_fw=True)
    groups = runner.build_marker_groups(args, status)
    assert runner.first_failing_marker(groups) == (
        "rse:[NI710AE] NCI discovery programming successful: SYSCTRL"
    )
    hits = {}
    runtime.update_progress_marker_first_hits({"rse": rse}, hits, 1.0, release_rse_fw=True)
    timeline = runtime.build_rse_boot_timing_profile(hits, release_rse_fw=True)
    seen = {item["name"] for item in timeline["markers"] if item["seen"]}
    assert {"rse_bl1_main", "rse_bl2_validated", "rse_bl2_decrypted", "rse_bl2_measured"} <= seen
    assert "rse_first_image_slot" not in seen


def test_ap_bl2_timing_uses_first_secure_console_banner():
    hits = {}
    for t, uart in enumerate(("rse", "secure_console", "secure_console")):
        runtime.update_progress_marker_first_hits({uart: SECURE}, hits, t, release_rse_fw=True)
    assert hits["ap_bl2_start"]["elapsed_s"] == 1


def test_release_cold_boot_requires_ordered_images_and_completed_transfer():
    logs = {"rse": release_rse_log(), "primary_console": "fvp-rd-aspen login:"}
    for secure in (
        SECURE.replace("syndrome = 0x0", "syndrome = 0x8"),
        SECURE.replace("Image id=3 loaded:", "Image id=4 loaded:", 1),
        SECURE.replace("Image id=4 loaded:", "NOTICE:  BL2: v2.15.0\nImage id=4 loaded:"),
        SECURE.split("NOTICE:  BL2: Booting BL31")[0],
        SECURE + "\nERROR:   dpe_derive_context failed: -133",
    ):
        assert not runtime.evaluate({**logs, "secure_console": secure}, release_rse_fw=True)["passed"]


def test_release_bcc_receipt_is_independent_of_boot(tmp_path):
    uart = tmp_path / runner.CONSOLE_LOGS["secure_console"]
    for extra, state in (
        ("", "unobserved"),
        ("VERBOSE: BCC blob written to memory address 0x80008000 for retrieval in Linux", "written"),
        ("ERROR: BCC creation failed - no attestation evidence will be passed to Linux!", "failed"),
    ):
        uart.write_text(SECURE + "\n" + extra)
        assert runner.secure_console_observations(tmp_path)["bcc_handover_uart"] == state
