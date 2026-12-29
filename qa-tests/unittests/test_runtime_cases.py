from __future__ import annotations

from dataclasses import replace
import importlib.util
from pathlib import Path
import re
import subprocess
from types import SimpleNamespace

import pytest

from scripts.run.qbox_validation.reuse_common import NoopCleanup
from scripts.run.qbox_validation.types import (
    AssertionObservation, CleanupReceipt, Console, EvaluationError,
    ProbeStep, ProfileProbeSpec,
)
from test_automation.checks import profiles


class Manager:
    def __init__(self, replies=(), logs=None):
        self.logs = {name: "" for name in ("ap", "secure", "rse", "si_cl0", "si_cl1", "ssh")}
        self.logs.update(logs or {})
        self.replies = iter(replies)
        self.commands = []
        self.waits = []
        self.command_completion_patterns = {}
        self.completions = []

    def get_port(self, name):
        return name

    def read_log(self, port):
        return self.logs[port]

    def execute_command_with_prompt_capture(self, port, command, timeout):
        self.commands.append((port, command, timeout))
        self.completions.append(self.command_completion_patterns.get((port, command)))
        rc, output = next(self.replies)
        self.logs[port] += output
        return rc, output

    def wait_for_prompt_in_log(self, port, prompt, timeout, regex=False, ignore_case=False):
        self.waits.append((port, prompt, timeout))
        if regex:
            return re.search(prompt, self.logs[port], re.I if ignore_case else 0) is not None
        return prompt in self.logs[port]


class Evaluator:
    def evaluate(self, snapshot, outputs):
        return (AssertionObservation("observed", "PASS" if outputs == ("OK\n",) else "FAIL"),)


def spec(console=Console.PRIMARY, command="check", completion=None):
    return ProfileProbeSpec(
        "host-fixture", frozenset({console}),
        (ProbeStep(console, command, r"(?m)^OK$", 7, completion),),
        ("observed",), "identical", Evaluator(), NoopCleanup(), None,
    )


def install_spec(monkeypatch, value):
    monkeypatch.setattr(profiles, "resolve_profile", lambda *_: value)


def test_profile_uses_manager_raw_commands_and_reports_real_assertions(monkeypatch):
    install_spec(monkeypatch, spec())
    manager = Manager([(0, "OK\n")])
    properties = []
    result = profiles.execute_profile(
        SimpleNamespace(mgr=manager), "host-fixture", lambda *item: properties.append(item),
    )
    assert manager.commands == [("ap", "check", 7)]
    assert result["verdict"] == "PASS"
    assert properties[0] == ("validation_profile", "host-fixture")
    assert '"id": "observed"' in properties[1][1]
    assert not any("duration" in key for key, _ in properties)


@pytest.mark.parametrize("rc", [1, 124, 125])
def test_ap_command_failure_cannot_be_hidden_by_success_output(monkeypatch, rc):
    install_spec(monkeypatch, spec())
    manager = Manager([(rc, "OK\n")])
    properties = []
    with pytest.raises(AssertionError, match="command rc="):
        profiles.execute_profile(
            SimpleNamespace(mgr=manager), "host-fixture", lambda *item: properties.append(item),
        )
    assert properties == [("validation_profile", "host-fixture")]


def test_missing_completion_record_fails_before_evaluation(monkeypatch):
    install_spec(monkeypatch, spec(completion="REQUIRED_RECORD"))
    with pytest.raises(AssertionError, match="completion record missing"):
        profiles.execute_profile(SimpleNamespace(mgr=Manager([(0, "OK\n")])), "host-fixture")


def test_si0_does_not_reuse_old_firmware_completion_or_add_control_bytes(monkeypatch):
    install_spec(monkeypatch, spec(Console.SI0, "test smcf"))
    manager = Manager([(0, "new command without completion\n")], {"si_cl0": "OK\n"})
    with pytest.raises(AssertionError, match="fresh firmware completion missing"):
        profiles.execute_profile(SimpleNamespace(mgr=manager), "host-fixture")
    assert manager.commands == [("si_cl0", "test smcf", 7)]
    assert manager.completions == [r"(?m)^OK$"]
    assert manager.command_completion_patterns == {}


def test_si0_accepts_only_current_firmware_completion(monkeypatch):
    install_spec(monkeypatch, spec(Console.SI0, "test smcf"))
    manager = Manager([(0, "OK\n")], {"si_cl0": "previous boot\n"})
    assert profiles.execute_profile(SimpleNamespace(mgr=manager), "host-fixture")["verdict"] == "PASS"


def test_zephyr_expected_error_output_is_evaluated_not_treated_as_transport_failure(monkeypatch):
    class ExpectedError:
        def evaluate(self, snapshot, outputs):
            return (AssertionObservation("observed", "PASS" if outputs == ("invalid cpu\n",) else "FAIL"),)

    install_spec(monkeypatch, replace(spec(Console.SI1), evaluator=ExpectedError()))
    manager = Manager([(1, "invalid cpu\n")])
    assert profiles.execute_profile(SimpleNamespace(mgr=manager), "host-fixture")["verdict"] == "PASS"


@pytest.mark.parametrize("rc", [124, 125])
def test_zephyr_transport_failure_is_not_an_expected_negative(monkeypatch, rc):
    install_spec(monkeypatch, spec(Console.SI1))
    with pytest.raises(AssertionError, match="command rc="):
        profiles.execute_profile(SimpleNamespace(mgr=Manager([(rc, "OK\n")])), "host-fixture")


def test_normalized_failed_assertion_fails_the_pytest_case(monkeypatch):
    install_spec(monkeypatch, spec())
    with pytest.raises(AssertionError, match="failed assertions.*observed"):
        profiles.execute_profile(SimpleNamespace(mgr=Manager([(0, "wrong\n")])), "host-fixture")


@pytest.mark.parametrize("cleanup_ok", [True, False])
def test_unsupported_is_skip_only_after_successful_cleanup(monkeypatch, cleanup_ok):
    class Unsupported:
        def evaluate(self, snapshot, outputs):
            raise EvaluationError("unsupported:psci_powerdown_wakeup_unmodeled")

    class Cleanup:
        def cleanup(self):
            return CleanupReceipt(cleanup_ok, "fixture-cleanup")

    install_spec(monkeypatch, replace(spec(), evaluator=Unsupported(), cleanup=Cleanup()))
    error = pytest.skip.Exception if cleanup_ok else AssertionError
    reason = "unsupported:" if cleanup_ok else "cleanup failed"
    with pytest.raises(error, match=reason):
        profiles.execute_profile(SimpleNamespace(mgr=Manager([(0, "OK\n")])), "host-fixture")


def test_cleanup_runs_after_failed_command(monkeypatch):
    called = []

    class Cleanup:
        def cleanup(self):
            called.append(True)
            return CleanupReceipt(True, "released")

    install_spec(monkeypatch, replace(spec(), cleanup=Cleanup()))
    with pytest.raises(AssertionError, match="command rc=125"):
        profiles.execute_profile(SimpleNamespace(mgr=Manager([(125, "")])), "host-fixture")
    assert called == [True]


def test_current_safety_failure_cannot_reuse_a_prior_success(monkeypatch):
    class Safety:
        def evaluate(self, snapshot, outputs):
            assert "old success" not in snapshot.si0
            return (AssertionObservation("observed", "FAIL"),)

    install_spec(monkeypatch, replace(spec(Console.SI0), evaluator=Safety()))
    manager = Manager([(0, "OK\n")], {"si_cl0": "old success\n"})
    with pytest.raises(AssertionError, match="failed assertions"):
        profiles.execute_profile(SimpleNamespace(mgr=manager), "safety-diagnostics-tests")


def test_complete_zephyr_profile_requires_secondary_cpu_boot_logs():
    logs = {"si_cl1": "Booting Zephyr OS build\n" + "\n".join(
        f"Secondary CPU core {cpu} (MPID:0x10{cpu}00) is up" for cpu in range(1, 4)
    ) + "\n"}
    manager = Manager([(0, "Zephyr version 4.1\n")], logs)
    assert profiles.execute_profile(SimpleNamespace(mgr=manager), "si-cl1")["verdict"] == "PASS"
    manager = Manager([(0, "Zephyr version 4.1\n")], {"si_cl1": "Booting Zephyr OS build\n"})
    with pytest.raises(AssertionError, match="safety-island-cluster1"):
        profiles.execute_profile(SimpleNamespace(mgr=manager), "si-cl1")


def load_case(relative):
    path = Path(__file__).resolve().parents[1] / "tests" / relative
    definition = importlib.util.spec_from_file_location("runtime_case_under_test", path)
    module = importlib.util.module_from_spec(definition)
    definition.loader.exec_module(module)
    return module


@pytest.mark.parametrize("target,its,redist", [
    ("fvp", "4bf700026f33", "40000f7"),
    ("qbox", "4b3700026f33", "b7"),
])
def test_cfg2_gic_rejects_wrong_capabilities_and_missing_frames(target, its, redist):
    case = load_case("ap/devices/test_cfg2_gic.py")
    rows = [
        "0x20800000 0x12 0x17f041e 0x702143b 0x0 0x4b",
        f"0x20840000 0x80000001 0x702143b 0x{its} 0x4b",
    ]
    for cpu, base in enumerate(("20880000", "208c0000", "20900000", "20940000")):
        typer = int(redist, 16) + cpu * 0x10000000100
        rows.append(f"0x{base} 0x3 0x702143b {typer:#x} 0x4b")
    good = "\n".join(rows)

    def check(output):
        case.test_cfg2_gic_registers(SimpleNamespace(target=target, mgr=Manager([(0, output)])))

    check(good)
    for invalid in (good.replace("0x12 ", "0x17 "), good.replace("0x702143b", "0x43b"),
                    good.replace(its, "33f0001efb3"), good.replace(rows[-1], rows[2]),
                    "\n".join(rows[:-1])):
        with pytest.raises(AssertionError):
            check(invalid)


def test_cfg2_gic_requires_real_disk_irq_progress_on_expected_intid():
    case = load_case("ap/devices/test_cfg2_gic.py")
    before = (" 13: 1 2 3 4 GICv3 26 Level arch_timer\n"
              " 19: 8 0 0 0 GICv3 289 Level virtio7\n"
              "IPI1: 1 0 0 2 Function call interrupts")
    after = before.replace("8 0 0 0", "8 0 1 0")

    def check(output, rc=0):
        manager = Manager([(0, "/sys/devices/platform/virtio7"), (0, before),
                           (rc, "dd"), (0, output)])
        case.test_cfg2_gic_irq_delivery(SimpleNamespace(mgr=manager))

    check(after)
    for invalid in (before, after.replace("289", "290"), after.replace("virtio7", "virtio1"),
                    after.replace("1 2 3 4", "1 2 0 4"), after.replace("1 0 0 2", "0 0 0 0")):
        with pytest.raises(AssertionError):
            check(invalid)
    with pytest.raises(AssertionError):
        check(after, rc=1)


def test_gptp_requires_both_role_and_as_capable(monkeypatch):
    case = load_case("ap/network/test_cfg2_services.py")
    statuses = iter(["Port id : 1 (SLAVE)\nAS capable : no",
                     "Port id : 1 (MASTER)\nAS capable : yes",
                     "Port id : 1 (SLAVE)\nAS capable : yes"])
    monkeypatch.setattr(case, "time", SimpleNamespace(monotonic=lambda: 0, sleep=lambda _: None))
    case.test_gptp_cl1_client(SimpleNamespace(run_cmd=lambda *args: next(statuses)))
    assert not list(statuses)


@pytest.mark.parametrize("stamp,error", [
    ("1970-01-01 00:00:05 UTC", AssertionError),
    ("2026-02-30 00:00:00 UTC", ValueError),
    ("2026-12-25 19:00:00", AssertionError),
    ("2025-01-01 00:00:00 UTC", AssertionError),
])
def test_gptp_rejects_unset_invalid_or_stale_date(stamp, error):
    case = load_case("ap/network/test_cfg2_services.py")
    responses = iter(["1767225600", stamp, "1767225601"])
    with pytest.raises(error):
        case._check_clock(SimpleNamespace(run_cmd=lambda *args: next(responses)))


def test_gptp_clock_brackets_slow_uart_read():
    case = load_case("ap/network/test_cfg2_services.py")
    responses = iter(["1767225600", "date get\n2026-01-01 00:00:30 UTC\nuart:~$ ", "1767225660"])
    case._check_clock(SimpleNamespace(run_cmd=lambda *args: next(responses)))


def test_gptp_restores_link_when_cl1_status_is_missing():
    case = load_case("ap/network/test_cfg2_services.py")
    commands = []
    outputs = iter(["4: ethsi1: <UP,LOWER_UP>", "active\nportState MASTER",
                    "Port id : 1 (SLAVE)\nAS capable : yes", "",
                    "4: ethsi1: <LOWER_UP>", "", "truncated", "", "4: ethsi1: <UP>"])

    def run(port, command, timeout):
        commands.append(command)
        return next(outputs)

    with pytest.raises(AssertionError, match="truncated"):
        case.test_gptp_link_recovery(SimpleNamespace(run_cmd=run))
    assert commands[-2:] == ["ip link set dev ethsi1 up", "ip -o link show dev ethsi1"]


@pytest.mark.parametrize("rc,output,passes", [
    (0, "APOLLO_SSH_OK\nLinux\naarch64\n0\n", True),
    (255, "APOLLO_SSH_OK\nLinux\naarch64\n0\n", False),
    (0, "APOLLO_SSH_OK\nLinux\nx86_64\n0\n", False),
])
def test_ssh_runtime_case_uses_the_ssh_transport(rc, output, passes):
    case = load_case("ap/network/test_ssh.py")
    manager = Manager([(rc, output)])
    if passes:
        case.test_primary_ssh_executes_guest_command(SimpleNamespace(mgr=manager))
    else:
        with pytest.raises(AssertionError):
            case.test_primary_ssh_executes_guest_command(SimpleNamespace(mgr=manager))
    assert manager.commands[0][0] == "ssh"


def test_missing_boot_marker_fails_with_domain_context():
    with pytest.raises(AssertionError, match="rse: boot marker missing"):
        profiles.require_log_markers(SimpleNamespace(mgr=Manager()), "rse", ("TF-M",))


def test_smcf_profile_with_real_manager_waits_for_samples_and_preserves_uart_framing(tmp_path, monkeypatch):
    from test_automation.targets.qbox.networking import QBoxNetworkManager

    manager = QBoxNetworkManager({})
    manager.bind(tmp_path, 8022, lambda: True)
    path = manager.log_path("si_cl0")
    path.write_text("[SI0_PLATFORM] SCP started\r\n[SMCF_CLIENT] start data_sampling for MGI[0]\r\n")
    sent = []

    def respond(domain, payload, deadline):
        sent.append((domain, payload))
        if payload == b"\x05":
            with path.open("a") as stream:
                stream.write("[CLI_DEBUGGER_MODULE] Entering CLI\r\n> ")
            return
        transcript = (
            "test smcf\r\n"
            "[INTEGRATION_TEST] Start: smcf\r\n"
            "4 Tests 0 Failures 0 Ignored\r\nOK\r\n"
            "[INTEGRATION_TEST] End: smcf\r\n"
            "[CLI_DEBUGGER_MODULE] Exiting CLI\r\n"
        )
        if len(sent) == 2:
            transcript += "[SMCF_CLIENT] start data_sampling for MGI[0]\r\n"
        if len(sent) in (2, 6):
            transcript += (
                "[SMCF_CLIENT] Values for MGI SYSTEM MLI 0 (Sensor)\r\n"
                "[SMCF_CLIENT] Value[0] data = 0x01\r\n"
            )
        with path.open("a") as stream:
            stream.write(transcript)

    monkeypatch.setattr(manager, "_write", respond)
    result = profiles.execute_profile(SimpleNamespace(mgr=manager), "smcf")
    assert result["verdict"] == "PASS"
    assert sent == [("si_cl0", b"\x05"), ("si_cl0", b"test smcf\n\x04")] * 4
    assert manager.command_completion_patterns == {}


def test_si0_completion_override_is_restored_even_on_transport_failure(monkeypatch):
    install_spec(monkeypatch, spec(Console.SI0, "test smcf"))
    manager = Manager([(125, "")])
    manager.command_completion_patterns[("si_cl0", "test smcf")] = "previous rule"
    with pytest.raises(AssertionError, match="command rc=125"):
        profiles.execute_profile(SimpleNamespace(mgr=manager), "host-fixture")
    assert manager.completions == [r"(?m)^OK$"]
    assert manager.command_completion_patterns == {("si_cl0", "test smcf"): "previous rule"}


@pytest.mark.parametrize("dt_cpus", [4, 16])
def test_topology_command_reports_actual_values_without_hiding_failure(tmp_path, dt_cpus):
    from test_automation.checks.bsp import TOPOLOGY_COMMAND

    dt = tmp_path / "cpus"
    dt.mkdir()
    for cpu in range(dt_cpus):
        (dt / f"cpu@{cpu:x}").mkdir()
    sysfs = tmp_path / "sysfs"
    sysfs.mkdir()
    for name in ("possible", "present", "online"):
        (sysfs / name).write_text("0-3\n")
    for cpu in range(4):
        cache = sysfs / f"cpu{cpu}" / "cache" / "index3"
        cache.mkdir(parents=True)
        (cache / "size").write_text("4096K\n")
        (cache / "shared_cpu_list").write_text("0-3\n")
    command = (TOPOLOGY_COMMAND.replace("nproc --all", "printf '4\\n'")
               .replace("/sys/firmware/devicetree/base/cpus", str(dt))
               .replace("/sys/devices/system/cpu", str(sysfs)))
    result = subprocess.run(["sh", "-c", command], text=True, capture_output=True)
    assert result.returncode == (0 if dt_cpus == 4 else 1)
    assert f"field=dt_cpu_nodes actual={dt_cpus} expected=4" in result.stdout
    assert "field=cpu3_cache_shared actual=0-3 expected=0-3" in result.stdout
    assert ("__QBOX_BSP_CORE_TOPOLOGY_OK__" in result.stdout) == (dt_cpus == 4)


@pytest.mark.parametrize("refills,accesses", [
    ("2147483649", "2147483649"), ("0", "5"), ("8", "7"), ("<not counted>", "12"),
])
def test_qvp_rejects_invalid_dsu_counts(monkeypatch, refills, accesses):
    case = load_case("ap/devices/test_cfg2_telemetry.py")
    output = (f"{refills},,arm_dsu_0/event=0x002a/,100,100.00,,\n"
              f"{accesses},,arm_dsu_0/event=0x002b/,100,100.00,,\n")
    monkeypatch.setattr(case, "run_ap_command", lambda *args: output)
    with pytest.raises(AssertionError):
        case.test_dsu_cache_events(SimpleNamespace(target="qbox"))


def test_dsu_command_keeps_perf_failure_output(tmp_path):
    from test_automation.checks.bsp import DSU_COMMAND

    perf = tmp_path / "perf"
    perf.write_text("#!/bin/sh\nprintf 'fixture PMU unavailable\\n' >&2\nexit 17\n")
    perf.chmod(0o700)
    result = subprocess.run(
        ["sh", "-c", DSU_COMMAND.replace("perf stat", f"{perf} stat")],
        text=True, capture_output=True,
    )
    assert result.returncode != 0
    assert "DSU event=0x002A rc=17" in result.stdout
    assert "fixture PMU unavailable" in result.stdout
    assert "__QBOX_BSP_CORE_DSU_OK__" not in result.stdout


@pytest.mark.parametrize("report", [
    "0/ 27 (0%)", "0/ 27 (0%)\n1/ 29 (3.4%)", "0/ 27 (0%)\n0/ 0 (0%)",
    "0/ 27 (0%)\n10/ 100 (10%)",
])
def test_hipc_rejects_missing_empty_or_lossy_stream(report):
    case = load_case("si_cl1/network/test_hipc_network.py")
    with pytest.raises(AssertionError):
        case._check_udp_report(report, 2)


def test_hipc_rejects_cl1_clock_jump_despite_all_ping_replies():
    case = load_case("si_cl1/network/test_hipc_network.py")
    replies = "\n".join(f"28 bytes from 192.168.1.2 icmp_seq={i}" for i in range(1, 11))
    responses = iter(["Uptime: 1000 ms", replies, "Uptime: 44360 ms"])
    manager = SimpleNamespace(run_cmd=lambda *args: next(responses))
    with pytest.raises(AssertionError, match="CL1 ping elapsed 43360 ms"):
        case.test_hipc_bidirectional_ping(manager, {"type": "qbox"})


def test_hipc_stops_download_after_client_failure():
    case = load_case("si_cl1/network/test_hipc_network.py")
    calls = []

    def run(port, command, timeout):
        calls.append(command)
        if port == "ap":
            raise RuntimeError("iperf failed")
        return "UDP server stopped" if command.endswith("stop") else "UDP server started on port 5001"

    manager = SimpleNamespace(run_cmd=run, read_log=lambda port: "")
    with pytest.raises(RuntimeError, match="iperf failed"):
        case.test_hipc_udp_ap_to_cl1(manager, 1438, 1)
    assert calls[-1] == "zperf udp download stop"


def test_hipc_waits_for_complete_fresh_report_and_compares_packet_counts():
    case = load_case("si_cl1/network/test_hipc_network.py")
    stale = "End of session!\nrate: 100 Kbps\n"
    replies = iter(("UDP server started on port 5001", "Server Report:\n0/28 (0%)",
                    "UDP server stopped"))

    def capture(port, cursor, complete, deadline):
        assert port == "si_cl1" and cursor == len(stale)
        stats = ("End of session!\nreceived packets: 27\nnb packets lost: 0\n"
                 "nb packets outorder: 0\nuart:~$ rate: ")
        assert complete(stats) is None
        return complete(stats + "uart:~$ 100 Kbps\n")

    manager = SimpleNamespace(run_cmd=lambda *args: next(replies), read_log=lambda port: stale,
                              _capture=capture)
    with pytest.raises(AssertionError, match="received packets: 27"):
        case.test_hipc_udp_ap_to_cl1(manager, 1438, 1)
