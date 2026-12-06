# SPDX-License-Identifier: MIT
from concurrent.futures import ThreadPoolExecutor
import fcntl
from threading import Event

import pytest

from scripts.run import provision_qvp_rse_otp as provisioner
from scripts.run import run_qbox_apollo_fvp_full as runner


@pytest.fixture
def launch(tmp_path, monkeypatch):
    deploy = tmp_path / "deploy"
    deploy.mkdir()
    artifacts = {}
    for role in ("rse_rom", "rse_flash", "provisioning_bundle", "rse_otp"):
        artifacts[role] = deploy / role
        artifacts[role].write_bytes(b"" if role == "rse_otp" else role.encode())
    args = runner.parse_args(["--out-dir", str(tmp_path / "run"), "--rse-otp", str(artifacts["rse_otp"]),
                              "--rse-flash-state", str(tmp_path / "state/flash")])
    calls = []

    def provision(output, rom, flash, bundle, *, timeout):
        calls.append((rom, flash, bundle))
        output.write_bytes(b"provisioned:" + bytes([len(calls)]))
        output.chmod(0o600)

    monkeypatch.setattr(provisioner, "provision_otp", provision)
    monkeypatch.setattr(provisioner, "is_provisioned_otp",
                        lambda path: path.read_bytes().startswith(b"provisioned:"))
    return args, artifacts, calls


def test_private_seed_reuse_reset_and_input_change(launch):
    args, deploy, calls = launch

    def boot(expected):
        artifacts = deploy.copy()
        assert runner.auto_provision_rse_otp(args, artifacts) is None
        assert args.rse_otp_auto_provision["action"] == expected
        assert deploy["rse_otp"].read_bytes() == b""
        return artifacts["rse_otp"]

    first = boot("created")
    second = boot("reused")
    assert calls == [(deploy["rse_rom"], deploy["rse_flash"], deploy["provisioning_bundle"])]
    assert first != second and first.read_bytes() == second.read_bytes()
    assert first.stat().st_mode & 0o777 == 0o600

    args.reset_rse_flash_state = True
    assert boot("reset").read_bytes() != first.read_bytes()
    args.reset_rse_flash_state = False
    for source in ("rse_rom", "rse_flash", "provisioning_bundle"):
        deploy[source].write_bytes(b"changed")
        boot("created")
    args.rse_flash_state = None
    assert boot("ephemeral") != boot("ephemeral")
    assert len(calls) == 7


def test_failed_reset_preserves_existing_seed(launch, monkeypatch):
    args, deploy, calls = launch
    first = deploy.copy()
    assert runner.auto_provision_rse_otp(args, first) is None

    def fail(output, *inputs, timeout):
        output.write_bytes(b"partial")
        raise RuntimeError("provisioning failed")

    monkeypatch.setattr(provisioner, "provision_otp", fail)
    args.reset_rse_flash_state = True
    assert "provisioning failed" in runner.auto_provision_rse_otp(args, deploy.copy())
    args.reset_rse_flash_state = False
    next_run = deploy.copy()
    assert runner.auto_provision_rse_otp(args, next_run) is None
    assert next_run["rse_otp"].read_bytes() == first["rse_otp"].read_bytes()
    assert len(calls) == 1


def test_concurrent_first_use_publishes_one_seed(launch, monkeypatch):
    args, deploy, calls = launch
    entered, release = Event(), Event()
    provision = provisioner.provision_otp

    def wait_then_provision(output, *inputs, timeout):
        entered.set()
        assert release.wait(5)
        provision(output, *inputs, timeout=timeout)

    monkeypatch.setattr(provisioner, "provision_otp", wait_then_provision)
    with ThreadPoolExecutor(2) as pool:
        a = pool.submit(runner.prepare_release_rse_otp, args, deploy.copy())
        assert entered.wait(5)
        b = pool.submit(runner.prepare_release_rse_otp, args, deploy.copy())
        release.set()
        assert {a.result(), b.result()} == {"created", "reused"}
    assert len(calls) == 1


def test_preprovisioned_and_xen_skip_first_launch(launch):
    args, deploy, calls = launch
    args.xen_domains = True
    assert runner.auto_provision_rse_otp(args, deploy.copy()) is None
    assert not args.rse_otp_auto_provision["requested"]
    args.xen_domains = False
    deploy["rse_otp"].write_bytes(b"x" * 65536)
    artifacts = deploy.copy()
    assert runner.auto_provision_rse_otp(args, artifacts) is None
    assert artifacts == deploy and not calls


def test_release_hooks_and_deploy_state_alias_are_rejected(launch, tmp_path, monkeypatch):
    _, deploy, calls = launch
    args = ["--rse-otp", str(deploy["rse_otp"]), "--out-dir", str(tmp_path / "out")]
    default = runner.parse_args(args)
    assert default.release_rse_fw and not default.qbox_performance_preset
    with pytest.raises(SystemExit):
        runner.parse_args([*args, "--rse-lms-accel"])
    with monkeypatch.context() as env:
        env.setenv("QBOX_RDASPEN_RSE_LMS_ACCEL", "true")
        with pytest.raises(SystemExit):
            runner.parse_args(args)
    alias = tmp_path / "state"
    alias.symlink_to(deploy["rse_otp"].parent, target_is_directory=True)
    with pytest.raises(SystemExit):
        runner.parse_args([*args, "--rse-flash-state", str(alias / "flash")])
    with pytest.raises(SystemExit):
        runner.parse_args([*args, "--out-dir", str(alias / "out")])
    assert not calls


@pytest.mark.parametrize("suffix", [".launch.lock", ".lock"])
def test_reset_refuses_active_session(launch, monkeypatch, suffix):
    args, deploy, calls = launch
    args.reset_rse_flash_state = True
    state = args.rse_flash_state
    state.parent.mkdir()
    blockers = []

    def record(_args, _artifacts, **details):
        blockers.append(details["blocker"])
        return 1

    monkeypatch.setattr(runner, "parse_args", lambda _: args)
    monkeypatch.setattr(runner, "resolved_artifacts", lambda _: deploy.copy())
    monkeypatch.setattr(runner, "missing_required", lambda *_: [])
    monkeypatch.setattr(runner, "prepare_si_cl1_boot", lambda *_: None)
    monkeypatch.setattr(runner, "write_result", record)
    with state.with_name(state.name + suffix).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert runner.main([]) == 1
    assert blockers == [f"rse_flash_state_in_use:{state}"]
    assert not calls and not state.with_name(state.name + ".otp").exists()
