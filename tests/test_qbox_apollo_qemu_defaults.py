from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from scripts.run import run_qbox_apollo_fvp_full as full_runner
from scripts.test.apollo_lua_descriptor import evaluated_platform


ROOT = Path(__file__).resolve().parents[1]
REQUESTED_QEMU_PARAMS = (
    "platform.ap_qemu_inst.accel=tcg",
    "platform.ap_qemu_inst.tcg_mode=MULTI",
    "platform.ap_qemu_inst.sync_policy=multithread-freerunning",
    "platform.ap_qemu_inst.time_sync_strategy=quantum_keeper",
    "platform.qemu_inst.accel=tcg",
    "platform.qemu_inst.tcg_mode=SINGLE",
    "platform.qemu_inst.sync_policy=multithread-freerunning",
    "platform.qemu_inst.time_sync_strategy=quantum_keeper",
    "platform.si_cl0_qemu_inst.accel=tcg",
    "platform.si_cl0_qemu_inst.tcg_mode=MULTI",
    "platform.si_cl0_qemu_inst.sync_policy=multithread-freerunning",
    "platform.si_cl0_qemu_inst.time_sync_strategy=quantum_keeper",
    "platform.si_cl1_qemu_inst.accel=tcg",
    "platform.si_cl1_qemu_inst.tcg_mode=MULTI",
    "platform.si_cl1_qemu_inst.sync_policy=multithread-freerunning",
    "platform.si_cl1_qemu_inst.time_sync_strategy=quantum_keeper",
)


@pytest.mark.parametrize("instance", ["ap_qemu_inst", "qemu_inst", "si_cl0_qemu_inst", "si_cl1_qemu_inst"])
def test_lua_qemu_defaults_use_freerunning(instance: str) -> None:
    platform, _ = evaluated_platform(ROOT / "hsoc-stack/tools/qbox-platform/platforms/apollo")
    assert platform[instance]["sync_policy"] == "multithread-freerunning"
    assert platform[instance]["time_sync_strategy"] == "quantum_keeper"


def test_full_system_uses_requested_qemu_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: no environment or command-line override of the QEMU defaults.
    for _, env_name, _ in (
        *full_runner.FULL_SYSTEM_AP_QEMU_DEFAULTS,
        *full_runner.FULL_SYSTEM_RSE_QEMU_DEFAULTS,
        *full_runner.FULL_SYSTEM_SI_SPLIT_QEMU_DEFAULTS,
    ):
        monkeypatch.delenv(env_name, raising=False)
    args = argparse.Namespace(platform_param=[], build_only=False)

    # When: the canonical full-system runner assembles platform parameters.
    params = tuple(full_runner.full_system_platform_params(args))

    # Then: all four QEMU instances use the requested explicit configuration.
    assert params == REQUESTED_QEMU_PARAMS


def test_persistent_rse_writes_follow_otp(tmp_path: Path) -> None:
    key = "platform.rse_boot_flash.defer_backing_write"
    args = full_runner.parse_args(["--release-rse-fw", "--out-dir", str(tmp_path)])
    assert not any(p.startswith(key) for p in full_runner.full_system_platform_params(args))
    args.rse_flash_state = tmp_path / "state" / "flash"
    assert f"{key}=false" in full_runner.full_system_platform_params(args)
    args.platform_param.append(f"{key}=true")
    params = full_runner.full_system_platform_params(args)
    assert [p for p in params if p.startswith(key)] == [f"{key}=true"]


def test_ap_quantum_override_replaces_freerunning_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Given: the AP sync policy is overridden for a bounded comparison boot.
    override = "platform.ap_qemu_inst.sync_policy=multithread-quantum"
    monkeypatch.delenv("QBOX_APOLLO_FULL_AP_SYNC_POLICY", raising=False)
    args = argparse.Namespace(platform_param=[override], build_only=False)

    # When: the canonical full-system runner assembles platform parameters.
    params = full_runner.full_system_platform_params(args)

    # Then: only the explicit quantum policy is sent for the AP instance.
    assert params.count(override) == 1
    assert "platform.ap_qemu_inst.sync_policy=multithread-freerunning" not in params


@pytest.mark.parametrize(("cpus", "options"), [
    (4, ["--uboot-only"]),
    (4, []),
    (4, ["--no-post-login-probe"]),
    (4, ["--no-post-login-probe", "--keep-running-after-pass"]),
    (4, ["--no-post-login-probe", "--timer-probe"]),
    (16, ["--uboot-only"]),
    (4, ["--uboot-only", "--keep-running-after-pass"]),
])
def test_release_ap_scheduler(
    cpus: int, options: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    for _, env, _ in full_runner.FULL_SYSTEM_AP_QEMU_DEFAULTS:
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("QBOX_APOLLO_NUM_CPUS", str(cpus))
    args = full_runner.parse_args(["--release-rse-fw", "--out-dir", str(tmp_path), *options])
    params = dict(item.split("=", 1) for item in full_runner.full_system_platform_params(args))
    assert params["platform.ap_qemu_inst.tcg_mode"] == "MULTI"
    assert params["platform.ap_qemu_inst.sync_policy"] == "multithread-freerunning"
    assert "platform.ap_qemu_inst.icount_mips_shift" not in params
    assert "platform.ap_qemu_inst.coroutine_slice_ns" not in params


def test_uboot_only_keeps_explicit_ap_schedule(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QBOX_APOLLO_FULL_AP_TCG_MODE", "COROUTINE")
    args = full_runner.parse_args([
        "--release-rse-fw", "--uboot-only", "--out-dir", str(tmp_path),
        "--platform-param", "platform.ap_qemu_inst.sync_policy=tlm2",
    ])
    params = full_runner.full_system_platform_params(args)
    assert "platform.ap_qemu_inst.tcg_mode=COROUTINE" in params
    assert "platform.ap_qemu_inst.sync_policy=tlm2" in params
