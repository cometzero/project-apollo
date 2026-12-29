# SPDX-License-Identifier: MIT
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_automation.targets import fvp
from test_automation.configs.config import Config
from test_automation.targets.qbox import plugin
from test_automation.targets.registry import get_factory


def test_cfg2_platforms_keep_separate_drivers():
    cfg = Config(path=str(Path(__file__).parents[1] / "configs/qbox.yaml"))
    assert cfg.get_platform("apollo-qvp")["type"] == cfg.get_platform("qbox_apollo_qvp")["type"] == "qbox"
    assert cfg.get_platform("apollo-fvp")["type"] == "fvp"
    assert get_factory("qbox") is plugin.make_qbox_bundle
    assert get_factory("fvp") is fvp.make_fvp_bundle


@pytest.fixture
def model(tmp_path, monkeypatch):
    deploy = tmp_path / "tmp/deploy/images/apollo-fvp"
    deploy.mkdir(parents=True)
    keys = [*fvp.boot.FVP_WRITABLE_DISK_PARAMETERS, "css.smb.rseil.rse.lcm_nvm.raw_image",
            "css.smb.rseil.rse_flashloader.fnameWrite", "ros.flash_loader.fnameWrite"]
    params = {}
    for index, key in enumerate(keys):
        path = deploy / (f"file-{index}" if index else "nexios-image-apollo-fvp.wic")
        path.write_bytes(b"source")
        params[key] = str(path)
    conf = deploy / "nexios-image-apollo-fvp.fvpconf"
    conf.write_text(json.dumps({"exe": "FVP_Zena_CSS_Cfg2", "parameters": params,
                                "consoles": {key: "soc." + key for key in fvp.ROLES}}))
    monkeypatch.setattr(fvp.shutil, "which", lambda name: name)
    monkeypatch.setattr(fvp.boot, "runtime_configuration_errors", lambda data: [])
    monkeypatch.setattr(fvp.boot, "copy_sparse", fvp.shutil.copyfile)
    proc = Mock()
    proc.poll.return_value = None
    monkeypatch.setattr(fvp.subprocess, "Popen", Mock(return_value=proc))
    monkeypatch.setattr(fvp.boot, "stop_process_group",
                        lambda child: setattr(child.poll, "return_value", 0))
    driver = fvp.make_fvp_bundle(dict(workspace_root=tmp_path, build_dir=tmp_path,
                                    image="product", log_dir=tmp_path / "logs")).driver
    driver.init()
    return driver


def test_private_media_and_reset(model):
    model.start()
    assert fvp.subprocess.Popen.call_args.kwargs["env"]["PYTHONUNBUFFERED"] == "1"
    assert len(model.media) == 5
    for key, path in model.media.items():
        assert path.is_relative_to(model.run_dir)
        path.write_bytes(b"modified")
        assert Path(model.model["parameters"][key]).read_bytes() == b"source"
    first = model.run_dir
    model.reset()
    assert first != model.run_dir
    assert all(path.read_bytes() == b"source" for path in model.media.values())
    model.stop()
    assert not model.is_running()


def test_incomplete_media_prevents_launch(model):
    Path(model.model["parameters"]["ros.virtio_block1.image_path"]).unlink()
    with pytest.raises(ValueError, match="Missing private image"):
        model.start()
    fvp.subprocess.Popen.assert_not_called()


def test_wrong_wic_is_rejected(model):
    cfg = model.model
    cfg["parameters"]["ros.virtio_block0.image_path"] = cfg["parameters"]["ros.virtio_block1.image_path"]
    model.conf.write_text(json.dumps(cfg))
    with pytest.raises(ValueError, match="WIC"):
        model.init()


def test_fvp_uart_write_and_disconnect():
    mgr = fvp.FvpManager({})
    proc = Mock()
    proc.poll.return_value = None
    mgr.consoles = {"ap": SimpleNamespace(proc=proc)}
    mgr._write("ap", b"root\n", float("inf"))
    proc.stdin.write.assert_called_once_with("root\n")
    proc.poll.return_value = 1
    with pytest.raises(ConnectionError):
        mgr._write("ap", b"root\n", float("inf"))


def test_comparison_retains_attempts_and_missing_cases(tmp_path):
    from test_automation.cfg2_report import compare
    runs = []
    for name, status in (("apollo-fvp", "NOT_RUN"), ("qbox_apollo_qvp", "ERROR"),
                         ("apollo-qvp", "PASS")):
        directory = tmp_path / name
        directory.mkdir()
        runs.append(directory)
        (directory / "invocation.json").write_text(json.dumps(
            {"platform": name, "image_override": "product"}))
        (directory / "results.json").write_text(json.dumps({
            "status": status, "tests": [{"nodeid": "tests/test_a", "duration_s": 1,
                                         "status": status}]}))
    report = compare(runs)
    assert "| tests/test_a | NOT_RUN | ERROR (1.00s, #2) → PASS (1.00s, #3)" in report
    assert "apollo-qvp PASS 1" in report
    (runs[0] / "invocation.json").write_text(json.dumps({
        "platform": "apollo-fvp", "image_override": "product", "argv": ["--collect-only"]}))
    path = runs[1] / "results.json"
    data = json.loads(path.read_text())
    data["tests"].append({"nodeid": "obsolete", "duration_s": 1, "status": "FAIL"})
    path.write_text(json.dumps(data))
    assert "obsolete" not in compare(runs)


def test_scp_bursts_wait_for_echo(monkeypatch):
    mgr = fvp.FvpManager({})
    proc = Mock()
    proc.poll.return_value = None
    mgr.consoles = {"si_cl0": SimpleNamespace(proc=proc)}
    sent = []
    proc.stdin.write.side_effect = sent.append
    monkeypatch.setattr(mgr, "read_log", lambda domain: "".join(sent).lstrip("\x05"))
    monkeypatch.setattr(mgr, "is_running", lambda: True)
    wire = b"\x05einj -ip gic -scope ap -comp 99 -type 0\n\x04"
    mgr._write("si_cl0", wire, fvp.time.monotonic() + 1)
    assert max(map(len, sent)) <= 8 and "".join(sent).encode() == wire


def test_fvp_kernel_shell_absence_is_not_a_boot_failure():
    from test_automation.checks.profiles import execute_profile
    mgr = Mock()
    mgr.read_log.return_value = ""
    mgr.execute_command_with_prompt_capture.return_value = (1, "kernel: command not found")
    with pytest.raises(pytest.skip.Exception, match="CONFIG_KERNEL_SHELL"):
        execute_profile(SimpleNamespace(target="fvp", mgr=mgr), "si-cl1")


@pytest.mark.parametrize("raw,unit", [(0, None), (3, None), (4, "DSIDE"), (12, "RENAME"),
                                     (16, "AXIS_BRIDGE"), (17, None), (31, None)])
def test_qvp_tfp_requires_matching_firmware_records_and_scp_clear(raw, unit):
    from test_automation.checks.profiles import _check_qvp_cpu_record
    status = f"0x{0x6000001a | (raw << 8):x}"
    secure = f"TFP ERXSTATUS = {status}\nTFP Error Detected : {unit or 'Unknown Error'}\r\n"
    scp = (f"ERXSTATUS = {status}\nAP detected TFP Error : {unit or 'Unknown'}\n"
           "SI Clears Error record\nERXSTATUS = 0x0\n")
    _check_qvp_cpu_record(secure, scp, raw)
    for ap, si, expected in (
        (secure, scp, None),
        (secure * 2, scp, raw),
        (secure.replace(status, "0x60000000"), scp, raw),
        (secure, scp.replace(status, "0x6000101b"), raw),
        (secure, scp.replace(unit or "Unknown", "MMU"), raw),
        (secure, scp.replace("= 0x0", "= 0x1"), raw),
    ):
        with pytest.raises(AssertionError):
            _check_qvp_cpu_record(ap, si, expected)


@pytest.mark.parametrize("target,hostname", [("fvp", "apollo-fvp"), ("qbox", "apollo-qvp")])
def test_fatal_ras_requires_fresh_scp_and_ap_recovery(target, hostname):
    from test_automation.checks.profiles import _fatal_ras
    mgr = Mock()
    mgr.platform_config = {"boot_timeout": 30, "type": target}
    boot = f"ras_uncorrectable_rc:0\nroot@{hostname}:~# \nU-Boot 2026\nBooting Linux on physical CPU\n{hostname} login:"
    scp = ("Faulty CPU Identified\nERXSTATUS = 0x60000000\n"
           "Fault Type = Uncontainable Error\nSetting SSU FSM to: ERRC\n"
           "SI Clears Error record\nERXSTATUS = 0x0\nNotifying RSE and waiting for image load\n"
           "RSE doorbell received\nAP-facing SCMI mailboxes reset\nWarm reset complete")
    secure = ("CPU RAS: Uncontainable error detected\nCPU RAS: ESR_EL3 = 0xbe000211\n"
              "Warm reset syndrome detected\nSCMI driver initialized\n")
    secure += "\n".join(f"PFDI: OoR tests on {core} succeeded"
                        for core in ("primary core", "core 1", "core 2", "core 3"))
    rse = "Warm reset notify: signalling doorbell to SCP\nResetting system (warm) finished"
    mgr._capture.side_effect = lambda domain, start, check, end: check(boot)
    mgr.read_log.side_effect = ["old", "", "", "", secure, scp, rse]
    assert _fatal_ras(mgr, "inject") == boot
    assert (b"/dev/cpu_dma_latency" in mgr._write.call_args.args[1]) == (target == "qbox")
    mgr.login_primary.assert_called_once_with(start=3 + boot.index(f"{hostname} login:"))
    if target == "qbox":
        rejected = scp + "\nReceived OoR PFDI status for AP cluster 0 core 1 after Onl PFDI status"
        mgr.read_log.side_effect = ["old", "", "", "", secure, rejected, rse]
        with pytest.raises(AssertionError, match="Received OoR"):
            _fatal_ras(mgr, "inject")
    mgr.read_log.side_effect = ["old", "", scp, "", secure, scp]
    with pytest.raises(AssertionError, match="Faulty CPU"):
        _fatal_ras(mgr, "inject")
    mgr.read_log.side_effect = ["old", secure, "", "", secure]
    with pytest.raises(AssertionError, match="Uncontainable"):
        _fatal_ras(mgr, "inject")
    mgr.read_log.side_effect = ["old", "", "", rse, secure, scp, rse]
    with pytest.raises(AssertionError, match="Warm reset notify"):
        _fatal_ras(mgr, "inject")


def test_cl1_prompt_recovery_does_not_repeat_pfdi(monkeypatch):
    mgr = fvp.FvpManager({})
    response = "pfdi count 1 1\npfdi: cpu1, block id 1 supports 10 parts\n"
    capture = Mock(side_effect=[(124, response), (0, response + "uart:~$ ")])
    monkeypatch.setattr(fvp.QBoxNetworkManager, "_capture", capture)
    mgr._write = Mock()
    assert mgr._capture("si_cl1", 0, Mock(), float("inf"))[0] == 0
    mgr._write.assert_called_once_with("si_cl1", b"\n", float("inf"))
