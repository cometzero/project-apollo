# SPDX-License-Identifier: MIT
"""Negative and recovery checks for the v2.3 QVP runtime cases."""
from io import BytesIO
import struct
from types import SimpleNamespace

import pytest

from test_automation.checks import ras

from .test_runtime_cases import Manager, load_case


def test_cmn_does_not_downgrade_a_latched_critical_state():
    case = load_case("si_cl0/safety/test_ras_injection.py")
    previous = "[SSU] SSU FSM status: ERRC (0x8)\n"
    assert case._cmn_ssu(previous)[0] == "ERRC (0x8)"
    for later in ("[SI0_PLATFORM] SCP started", "[SSU] SSU FSM status: ERRN (0x4)"):
        assert case._cmn_ssu(previous + later)[0] == "ERRN (0x4)"


def test_rasdaemon_requires_new_rows_and_matching_ffh_irq(monkeypatch):
    irq = "34: 0 0 0 5 GICv3 90 Edge 181000.ras-ffh\n"
    payload = bytearray(136)
    struct.pack_into("<IB3xIH", payload, 0, 1, 4, 1, 80)
    struct.pack_into("<I20xQ", payload, 80, 2, 0x64300107)
    row = "D5D432BF27B4254084958A9E5D4030E4|Recoverable|" + payload.hex()
    manager = SimpleNamespace(run_cmd=lambda *args: irq + "41")
    before = ras.ras_snapshot(manager)
    assert before == (5, 41)
    fresh = irq.replace("0 5 ", "0 6 ")

    def check(output):
        def run(port, command, timeout):
            assert "-readonly" in command and ".timeout 30000" in command and "WHERE id>41 " in command
            return output
        manager.run_cmd = run
        monkeypatch.setattr(ras, "time", SimpleNamespace(monotonic=iter([0, 121]).__next__))
        rows = ras.fresh_ras_rows(manager, before, 1)
        assert ras.node_event(rows[0]) == (4, 2, "recoverable", 0x64300107)

    check(fresh + row)
    for bad in (irq + row, fresh, fresh + row + "\n" + row,
                fresh + row.replace("D5D4", "1234"), fresh + row[:-2],
                fresh + row.replace("Recoverable", "Corrected")):
        with pytest.raises(AssertionError):
            check(bad)


def test_cpu_rasdaemon_matches_cper_fields_with_multiplicity():
    record = ("Hardware error from ffa00000.ras-ffh", "(MPIDR): 0x81000100",
              "error affinity level: 1", "error_info: 0x440007f")
    output = "".join(f"{{{n}}}[Hardware Error]: {field}\n" for n in range(14) for field in record)
    rows = [[0x81000100, 1, 0x440007f, 416]] * 14
    ras.check_cpu_events(output, rows)
    for index in range(4):
        wrong = rows[0].copy()
        wrong[index] = 0
        with pytest.raises(AssertionError):
            ras.check_cpu_events(output, [wrong, *rows[1:]])


def test_cl1_expiry_requires_two_cleared_irqs_and_exclusive_routing(monkeypatch):
    case = load_case("si_cl1/devices/test_timer_irqs.py")
    output = "".join(f"SI_IRQ intid=36 hits={n} cause=3 clear=0 pending=0\n" for n in (1, 2))
    trace = "".join(f"si_gic_multiview route intid=36 view=2 level={n}\n" for n in (1, 0)) * 2
    case.check_expiries(output, 36, 3)
    for bad in (output.splitlines()[0], output.replace("cause=3", "cause=7"),
                output.replace("clear=0", "clear=2"), output.replace("pending=0", "pending=1")):
        with pytest.raises(AssertionError):
            case.check_expiries(bad, 36, 3)
    chunks = iter([b"", trace[:24].encode(), trace[24:].encode()])
    monkeypatch.setattr(case.time, "sleep", lambda _: None)
    case.check_routes(SimpleNamespace(read=lambda: next(chunks)), 36)
    for bad in ("", trace + trace.replace("view=2", "view=1")):
        with pytest.raises(AssertionError):
            case.check_routes(BytesIO(bad.encode()), 36, timeout=0)


def test_sbistc_rejects_wrong_missing_or_duplicate_fmu_records():
    case = load_case("si_cl0/safety/test_sbistc.py")
    records = [f"[SBISTC] SBISTC_{kind}_CORE{i} detected (FMU dev 1, node {node})\n"
               for i in range(16) for kind, node in (("DEADLCK", 190 + i), ("EQ_FAIL", 210 + i))]
    good = "".join(records) + "32 Tests 0 Failures 0 Ignored\nOK\n"
    case.check_sbistc_records(good)
    for bad in (good.replace("node 190", "node 210"), good[len(records[0]):], records[0] + good):
        with pytest.raises(AssertionError):
            case.check_sbistc_records(bad)


def test_pfdi_requires_new_eq_fail_without_deadlock(monkeypatch):
    case = load_case("ap/safety/test_primary_pfdi.py")
    good = "".join(f"[SBISTC] SBISTC_EQ_FAIL_CORE{i} detected (FMU dev 1, node {210+i})\n"
                   for i in range(4))
    manager = Manager(logs={"si_cl0": good})
    platform = SimpleNamespace(mgr=manager)
    events = iter([good, "", good + "[SBISTC] SBISTC_DEADLCK_CORE3 detected"])

    def run(*args):
        manager.logs["si_cl0"] += next(events)

    monkeypatch.setattr(case, "execute_profile", run)
    test_pfdi = case.test_primary_pfdi_diagnostics_and_fault_propagation
    test_pfdi(platform, None)
    with pytest.raises(AssertionError, match="EQ_FAIL"):
        test_pfdi(platform, None)
    with pytest.raises(AssertionError, match="DEADLCK"):
        test_pfdi(platform, None)


def test_gptp_master_requires_exact_unit_state_amid_uart_messages():
    case = load_case("ap/network/test_cfg2_services.py")
    replies = iter(["4: ethsi1: <UP>", "hrtimer: interrupt took 20988560 ns\nenabled",
                    "active\nportState MASTER", "4: ethsi1: <UP>", "enabled-runtime"])
    manager = SimpleNamespace(run_cmd=lambda *args: next(replies))
    case.test_gptp_master(manager)
    with pytest.raises(AssertionError, match="enabled-runtime"):
        case.test_gptp_master(manager)


def test_hipc_requires_both_requesters_at_both_gates():
    case = load_case("si_cl1/network/test_hipc_network.py")
    lines = [f"platform.host_ni710ae_{bank} {event}\n"
             for bank, base in (("smd", "1b000"), ("peripheral", "8000"))
             for event in (f"APU grant requester=32 base=0x{base} addr=0x180204",
                           f"APU grant requester=34 base=0x{base} addr=0x120000",
                           "DMI requester=32 alt=34 range=0x100000-0x17ffff")]
    trace = "".join(lines)
    case.check_si_requesters(trace)
    for line in lines:
        with pytest.raises(AssertionError):
            case.check_si_requesters(trace.replace(line, ""))
    with pytest.raises(AssertionError):
        case.check_si_requesters(trace.replace("addr=0x120000", "addr=0x180000"))


def test_hipc_startup_checks_both_cl1_and_ap():
    case = load_case("si_cl1/network/test_hipc_network.py")
    log = ("PFDI Agent setup complete\nPFDI service ready (4 CPUs)\n"
           "si_net_init: Network interface configured\nRPMSG Endpoint: ATTACHED")
    good = "brsi1\n200\nnative-tagged\ninactive\n/usr/sbin/ptp4l -S -f /etc/linuxptp/ptp4l.conf -i ethsi1"
    bad = [good.replace(old, new) for old, new in (
        ("200", "201"), ("inactive", "active"), ("-S", "-H"), ("ethsi1", "brsi1"))]
    mgr = Manager([(0, good)] + [(0, s) for s in bad] + [(3, "")], {"si_cl1": log})
    mgr.platform_config = {"type": "qbox"}
    platform = SimpleNamespace(mgr=mgr)
    case.test_hipc_qvp_startup(platform)
    for _ in range(len(bad) + 1):
        with pytest.raises(AssertionError):
            case.test_hipc_qvp_startup(platform)
    mgr.logs["si_cl1"] = log.split("RPMSG")[0]
    with pytest.raises(AssertionError, match="RPMSG"):
        case.test_hipc_qvp_startup(platform)


def test_hipc_tcp_checks_new_mailbox_errors(monkeypatch):
    case = load_case("si_cl1/network/test_hipc_network.py")
    overflow = "Try increasing MBOX_TX_QUEUE_LEN"
    mgr = Manager(logs={"ap": overflow})
    messages = iter(["", overflow, "vq1_tx kick failed: -105"])

    def download(manager, protocol, options, streams):
        manager.logs["ap"] += next(messages)

    monkeypatch.setattr(case, "_download", download)
    case.test_hipc_tcp_ap_to_cl1(mgr)
    with pytest.raises(AssertionError, match="overflow"):
        case.test_hipc_tcp_ap_to_cl1(mgr)
    with pytest.raises(AssertionError, match="notification"):
        case.test_hipc_tcp_ap_to_cl1(mgr)


def test_smcf_idle_requires_transitions_without_restarts():
    case = load_case("si_cl0/safety/test_sensor_monitoring.py")
    mgr = Manager()
    mgr.platform_config = {"type": "qbox"}
    starts = "".join(f"[SMCF_SERVICE] start data_sampling for MGI[{i}]\n" for i in range(5))
    boot = "performing ATU cfg check\n" + starts
    idle = "".join(f"[PFDI_MONITOR] AP cluster 0 core 0 has been turned {s},\n" for s in ("off", "on"))
    props = {}
    mgr.logs["si_cl0"] = boot + idle + "[SMCF_SERVICE] Failed to refresh source for MGI 0 MLI 0\n"
    case.test_smcf_survives_cpu0_idle(mgr, props.__setitem__)
    assert props == {"cpu0_idle_cycles": 1, "smcf_refresh_errors": 1}
    for bad in (boot, starts + idle, boot + idle + starts, boot + idle + starts.replace("start", "Stop")):
        mgr.logs["si_cl0"] = bad
        with pytest.raises(AssertionError):
            case.test_smcf_survives_cpu0_idle(mgr, props.__setitem__)


def test_smcf_box1_cycles_and_print_restore(monkeypatch):
    case = load_case("si_cl0/safety/test_sensor_monitoring.py")

    def cycle(value):
        return "".join(
            f"[SMCF_SERVICE] Values for MGI {source} MLI 0 ({kind})\n"
            + "".join(f"[SMCF_SERVICE] Value[{i}] data = 0x{value:x}\n" for i in range(12))
            for source, kind in case.SOURCES.items())

    def check(second, initial):
        mgr = Manager(logs={"si_cl0": cycle(5) * 3})
        mgr.platform_config = {"type": "qbox"}
        enabled = initial

        def toggle(port, command, timeout):
            nonlocal enabled
            assert (port, command) == ("si_cl0", "test smcf")
            enabled = not enabled
            return ("[INTEGRATION_TEST] Start: smcf\n1 Tests 0 Failures 0 Ignored\nOK\n"
                    f"[TEST_SMCF] Set SMCF print to {'on' if enabled else 'off'}\n"
                    "[INTEGRATION_TEST] End: smcf")

        def capture(domain, cursor, complete, deadline):
            assert cursor == len(mgr.logs[domain])
            assert complete(cycle(1) + second) is None
            mgr.logs[domain] += cycle(1) + second + cycle(3)
            return complete(mgr.logs[domain][cursor:])

        mgr.run_cmd, mgr._capture = toggle, capture
        changes = {}
        try:
            case.test_box_1_telemetry_sources(mgr, monkeypatch, changes.__setitem__)
            assert changes == dict.fromkeys(case.SOURCES, 12)
        finally:
            assert enabled == initial

    for initial in (True, False):
        check(cycle(2), initial)
    with pytest.raises(AssertionError):
        case._check_qvp_window(cycle(1) * 2 + case.START)
    for invalid in (cycle(1), cycle(2).replace("Value[8]", "Value[7]"),
                    cycle(256), cycle(2).replace("MGI_3", "MGI_2"),
                    cycle(2).rsplit("[SMCF_SERVICE] Values", 1)[0]):
        with pytest.raises(AssertionError):
            check(invalid, False)


def test_gic_repeat_checks_linux_irq_delta_and_storage(monkeypatch):
    case = load_case("si_cl0/safety/test_ras_injection.py")
    cli = (case.SPI_CE + "\n") * 10 + "[EINJ_TOOL] Iteration 10\n"

    def check(count, warning="", irq=90):
        before = "52: 1 0 2 0 GICv3 90 Edge 181000.ras-ffh"
        after = f"52: 1 {count} 2 0 GICv3 {irq} Edge 181000.ras-ffh"
        replies = [(0, before)] if warning else [(0, before), (0, after)]
        platform = SimpleNamespace(target="qbox", mgr=Manager(replies))
        monkeypatch.setattr(case, "time", SimpleNamespace(monotonic=iter([0, 121]).__next__))
        case.test_ap_gic_repeated_spi_ce_ffh(platform, lambda *args, **kw: cli + warning)

    check(10)
    for args in ((9,), (11,), (10, "GIC ERR1 status block storage failed: -12"), (10, "", 91)):
        with pytest.raises(AssertionError):
            check(*args)


def test_si_gic_requires_fresh_fmu_ssu_and_both_ppi_stages(monkeypatch):
    case = load_case("si_cl0/safety/test_ras_injection.py")
    log = ("[FMU] FHI fault received: Device: 0x4, Node 0xca, SM 0x10\n"
           "[SSU] SSU FSM status: ERRC (0x8)\n"
           "[SSU] Critical Error received from FMU module.\n"
           "[RAS_FFH_SERVICE]GIC event processing base address = 0x30000000\n"
           f"{case.PPI_UE}.\n{case.PPI_SGI}.\n")

    def check(reply):
        mgr = Manager([(0, reply)], {"si_cl0": log})
        inject = case.inject.__wrapped__(mgr, monkeypatch, SimpleNamespace(target="fvp"), None)
        case.test_si_gic_ras(inject, "0 -subcomp 2", case.PPI_CE, case.PPI_UE, 1, mgr)
        assert mgr.commands[0][1] == "einj -ip gic -scope si -comp 0 -subcomp 2 -type 1"

    check(log)
    with pytest.raises(AssertionError):
        check(log.replace("0xca", "0xc9") + log)
    for old, new in (("0xca", "0xc9"), ("SM 0x10", "SM 0x100"), ("Critical", "Non-Critical"),
                     ("ERRC (0x8)", "ERRN (0x4)"), ("0x30000000", "0xD0770000"),
                     (case.PPI_UE, ""), (case.PPI_SGI, "")):
        with pytest.raises(AssertionError):
            check(log.replace(old, new))


def test_spi_ue_requires_new_linux_record_after_recovery(monkeypatch):
    case = load_case("si_cl0/safety/test_ras_injection.py")
    start = ("[FMU] FHI fault received: Device: 0x4, Node 0xca, SM 0x10\n"
             "[SSU] SSU FSM status: ERRC (0x8)\n"
             "[SSU] Critical Error received from FMU module.\n"
             "GIC event processing base address = 0x30000000\nSPI_ERROR record received")
    cper = ("{3}[Hardware Error]: event severity: recoverable\n"
            "{3}[Hardware Error]: component_type: 4, GIC\n"
            "{3}[Hardware Error]: error_record_index: 2\n")

    def check(fresh, scp=""):
        monkeypatch.setattr(case, "time", SimpleNamespace(monotonic=iter([0, 181]).__next__))
        mgr = Manager(logs={"ap": cper})

        def inject(command, expected, *, records):
            mgr.logs["ap"] += fresh
            mgr.logs["si_cl0"] += start + scp
            return start

        case.test_si_gic_ras(inject, "0 -subcomp 1", "", "SPI_ERROR record received", 1, mgr)

    check(cper)
    for fresh, scp in (("", ""), (cper.replace("index: 2", "index: 25"), ""),
                       (cper.replace("{3}", "{4}", 1), ""), (cper, "handle_gict_record failed")):
        with pytest.raises(AssertionError):
            check(fresh, scp)


def test_measurement_requires_both_uarts_and_cold_handoff():
    case = load_case("rse/boot/test_rse_boot.py")
    rse = "Starting TF-M BL1 main\nBL2 boot measurement submitted successfully"
    secure = """NOTICE:  BL2: v2.14
INFO:    SDS reset syndrome = 0x0
INFO:    FCONF: Config file with image ID:32 loaded at address = 0x2010
INFO:    Image id=3 loaded: 0x4000
INFO:    Image id=4 loaded: 0x5000
INFO:    Image id=5 loaded: 0x6000
NOTICE:  BL2: Booting BL31
NOTICE:  BL31: v2.14"""
    mgr = Manager(logs={"rse": rse, "secure": secure})
    platform = SimpleNamespace(mgr=mgr)
    case.test_rse_measured_boot(platform)
    for bad in ("", secure.replace("0x0", "0x8"), secure.replace("id=4", "id=3"),
                secure + "\nMeasure and record failed"):
        mgr.logs.update(secure=bad, ap=secure)
        with pytest.raises(AssertionError, match="secure:"):
            case.test_rse_measured_boot(platform)
    mgr.logs.update(secure=secure, rse=rse.splitlines()[0])
    with pytest.raises(AssertionError, match="rse:"):
        case.test_rse_measured_boot(platform)


def test_ni710_requires_ordered_apu_receipts_and_no_errors():
    case = load_case("rse/boot/test_ni710_nci_discovery.py")
    logs = []
    for bank, apu in (("SYSCTRL", "Sysctrl"), ("Peripheral Block", "Peripheral"),
                      ("DSU Cluster0", None), ("DSU Cluster1", None),
                      ("DSU Cluster2", None), ("DSU Cluster3", None), ("SMD", "SMD")):
        part = [f"[NI710AE] Starting NI710AE element: {bank}",
                f"[NI710AE] Starting NCI discovery: {bank}"]
        if apu:
            part.append(f"NCI {apu} APU programming successful")
        part.append(f"[NI710AE] NCI discovery programming successful: {bank}")
        logs.append("\n".join(part))
    valid = "\n".join(logs)
    case.test_ni710_nci_discovery_sequence(valid)
    for invalid in ("\n".join(reversed(logs)), valid.replace("SMD APU", "Sysctrl APU")):
        with pytest.raises(AssertionError, match="rse:"):
            case.test_ni710_nci_discovery_sequence(invalid)
    with pytest.raises(AssertionError, match="NI710AE failure"):
        case.test_ni710_no_unexpected_errors(valid + "\nInvalid child node type")


def test_scp_uptime_requires_fresh_well_formed_increasing_values(monkeypatch):
    case = load_case("si_cl0/devices/test_scp_uptime.py")
    monkeypatch.setattr(case.time, "sleep", lambda _: None)
    before = "System Uptime: 00:23:59:59.99"
    after = "System Uptime: 01:00:00:00.00"
    mgr = Manager([(0, before), (0, after)])
    case.test_scp_uptime_advances(SimpleNamespace(mgr=mgr))
    assert mgr.commands == [("si_cl0", "uptime", 30)] * 2
    for second in [(0, before), (0, "uptime"), (0, before + "\n" + after), (124, after)]:
        with pytest.raises(AssertionError):
            case.test_scp_uptime_advances(SimpleNamespace(mgr=Manager([(0, before), second])))


def test_system_telemetry_rejects_duplicate_stale_and_missing_data():
    case = load_case("ap/devices/test_system_telemetry.py").TestSystemTelemetry()
    case.expected = {"des": {0: {}, 1: {}}}
    first = "Sample DE ID: 0x0\nSample TimeStamp: 17\nSample Value: 21\n"
    second = first.replace("0x0", "0x1")
    pair = case._expected_samples(first + second)
    assert case._timestamps_ready(pair, None)
    assert not case._timestamps_ready(pair, pair)
    assert not case._timestamps_ready(case._expected_samples(first + second.replace("17", "18")), pair)
    assert not case._expected_samples(first + first)
    assert not case._expected_samples(first)
    assert not case._timestamps_ready(case._expected_samples((first + second).replace("17", "0")), None)


def test_telemetry_failure_attempts_both_cleanup_commands():
    case = load_case("ap/devices/test_system_telemetry.py").TestSystemTelemetry()
    case.expected = {"instance": "tlm_0", "interval": {"seconds": 1000, "exponent": -3}}
    mgr = Manager([(0, ""), (1, "enable failed"), (1, "disable failed"), (0, "")])
    with pytest.raises(AssertionError, match="disable failed"):
        case.test_03_enable_read_disable(SimpleNamespace(mgr=mgr))
    assert [cmd for _, cmd, _ in mgr.commands[-2:]] == [
        "stlm tlm_0 set instance telemetry=disable",
        "stlm tlm_0 set all telemetry=disable tstamp=disable",
    ]


def test_telemetry_pause_each_sensor_and_require_fresh_peer_data():
    case = load_case("ap/devices/test_system_telemetry.py").TestSystemTelemetry()
    case.expected = {
        "instance": "tlm_0", "interval": {"seconds": 1000, "exponent": -3},
        "des": {0: {"name": "sensor_max"}, 1: {"name": "sensor_avg"}},
    }
    case.SAMPLE_POLL_INTERVAL = 0

    def inventory(*active):
        output = f"Telemetry Enabled: {'Yes' if active else 'No'}\nData Events (DEs)\n"
        for i, de in case.expected_des.items():
            flag = "Yes" if i in active else "No"
            output += (f"DE ID: 0x{i}\nName: {de['name']}\nTelemetry Enabled: {flag}\n"
                       f"TimeStamp Enabled: {flag}\nData Size: 8\nTimeStamp Rate (Khz): 1000000\n")
        return 0, output

    def samples(stamp, *ids):
        return 0, "".join(f"Sample DE ID: 0x{i}\nSample TimeStamp: {stamp}\nSample Value: 17\n"
                          for i in ids)

    ok = (0, "")
    disabled = (255, "Unable to fetch DE telemetry data: Invalid argument")
    start = [inventory(), ok, ok, samples(10, 0, 1), ok, inventory(1)]
    cleanup = [ok, ok, inventory()]
    mgr = Manager(start + [
        disabled, samples(11, 1), samples(11, 1), samples(12, 1),
        ok, inventory(0, 1), samples(13, 0, 1),
        ok, inventory(0), disabled, samples(14, 0), samples(15, 0),
        ok, inventory(0, 1), samples(16, 0, 1),
    ] + cleanup)
    case.test_04_independent_de_publication(SimpleNamespace(mgr=mgr))
    assert [cmd.split()[3] for _, cmd, _ in mgr.commands if " get de_id" in cmd] == [
        "de_id=0", "de_id=1", "de_id=1", "de_id=1", "de_id=1", "de_id=0", "de_id=0",
    ]

    case.SAMPLE_TIMEOUT = 0
    stale_resumed = (0, samples(10, 0)[1] + samples(13, 1)[1])
    for replies in (
        [samples(11, 0)],
        [(124, disabled[1])],
        [(255, "Cannot access the specified instance")],
        [(255, disabled[1] + "\n" + samples(11, 0)[1])],
        [disabled, disabled],
        [disabled, samples(11, 0)],
        [disabled, samples(11, 1), samples(11, 1)],
        [disabled, samples(11, 1), samples(12, 1), ok, inventory(0, 1), stale_resumed],
    ):
        mgr = Manager(start + replies + cleanup)
        with pytest.raises(AssertionError):
            case.test_04_independent_de_publication(SimpleNamespace(mgr=mgr))
        assert [cmd for _, cmd, _ in mgr.commands[-3:]] == [
            "stlm tlm_0 set instance telemetry=disable",
            "stlm tlm_0 set all telemetry=disable tstamp=disable",
            "stlm tlm_0",
        ]


def test_container_image_selection(monkeypatch):
    image = load_case("ap/network/test_container_engine.py").image.__wrapped__
    monkeypatch.delenv("CE_TEST_IMAGE", raising=False)
    monkeypatch.delenv("MIRROR_DOCKER", raising=False)
    assert image({}) == "docker.io/library/alpine:3.22"
    data = {"MIRROR_DOCKER": "registry.local:5000/library/"}
    assert image(data) == "registry.local:5000/library/alpine:3.22"
    monkeypatch.setenv("MIRROR_DOCKER", "mirror.local")
    assert image(data) == "mirror.local/alpine:3.22"
    monkeypatch.setenv("CE_TEST_IMAGE", "registry.local/alpine:test")
    assert image(data) == "registry.local/alpine:test"
    for invalid in ("--help", "alpine; true", "test\nimage"):
        monkeypatch.setenv("CE_TEST_IMAGE", invalid)
        with pytest.raises(AssertionError):
            image(data)


def test_container_cleanup_after_missing_id():
    case = load_case("ap/network/test_container_engine.py")
    commands = []

    def run(port, command, timeout):
        commands.append(command)
        return "no container id"

    with pytest.raises(AssertionError, match="no container id"):
        case.test_container_engine_run_container(SimpleNamespace(run_cmd=run), "alpine")
    name = commands[0].split("--name ")[1].split()[0]
    assert name.startswith("apollo-qa-")
    assert commands[1:] == [f"podman rm -f --ignore {name}"]


@pytest.mark.parametrize("rc", [0, 125])
def test_container_removal_requires_confirmed_absence(rc):
    case = load_case("ap/network/test_container_engine.py")
    manager = Manager([(rc, "")])
    manager.run_cmd = lambda *args: "a" * 64
    with pytest.raises(AssertionError):
        case.test_container_engine_run_container(manager, "alpine")
    assert manager.commands[0][1].startswith("podman container exists apollo-qa-")


@pytest.mark.parametrize("address", ["127.0.0.1", "0.0.0.0", "10.88.0.2; true", ""])
def test_container_bridge_rejects_invalid_address_and_cleans_up(address):
    case = load_case("ap/network/test_container_engine.py")
    commands = []

    def run(port, command, timeout):
        commands.append(command)
        return "a" * 64 if command.startswith("podman run ") else address

    with pytest.raises((AssertionError, ValueError)):
        case.test_container_engine_bridge(SimpleNamespace(run_cmd=run), "alpine")
    assert len(commands) == 3 and commands[-1].startswith("podman rm -f --ignore ")


def test_container_bridge_and_repository_have_separate_verdicts():
    case = load_case("ap/network/test_container_engine.py")
    manager = Manager([(1, "")])
    commands = []

    def run(port, command, timeout):
        commands.append(command)
        if command.startswith("podman run -id"):
            return "a" * 64
        if command.startswith("podman inspect"):
            return "10.88.0.2"
        return ""

    manager.run_cmd = run
    case.test_container_engine_bridge(manager, "alpine")
    assert "ping -c 1 -W 10 10.88.0.2" in commands
    with pytest.raises(AssertionError):
        case.test_container_engine_network_connectivity(manager, "alpine")
    manager.run_cmd = lambda *_: "OK: 123 distinct packages available"
    case.test_container_engine_network_connectivity(manager, "alpine")


WARM_TFA = "Warm reset syndrome detected\nSCMI driver initialized\n" + "\n".join(
    f"PFDI: OoR tests on {core} succeeded" for core in ("primary core", "core 1", "core 2", "core 3"))


@pytest.mark.parametrize("port,bad_log", [
    ("rse", ""),
    ("rse", "Starting TF-M BL1 main\nResetting system (warm) finished"),
    ("si_cl0", "Unhandled exception:\nWarm reset complete"),
    ("si_cl0", "Warm reset complete\nReceived OoR PFDI status for core 0 after Onl PFDI status"),
    ("secure", WARM_TFA.replace("core 2 succeeded", "core 2 failed")),
    ("secure", "SCMI driver initialized\nWarm reset syndrome detected"),
])
def test_warm_reset_requires_fresh_firmware_logs(port, bad_log):
    from test_automation.checks import ap_reset as case
    logs = {"ap": "apollo-qvp login:", "rse": "Resetting system (warm) finished",
            "si_cl0": "Warm reset complete",
            "secure": WARM_TFA}
    case._check_firmware(logs["rse"], logs["si_cl0"], logs["secure"])
    fresh = dict(logs, ap="Restarting system\nU-Boot 2026\nBooting Linux on physical CPU\napollo-qvp login:")
    fresh[port] = bad_log

    def write(domain, data, deadline):
        assert (domain, data) == ("ap", b"reboot\n")
        for key in logs:
            logs[key] += fresh[key]

    manager = SimpleNamespace(
        platform_config={"type": "qbox", "boot_timeout": 600},
        run_cmd=lambda *_: "warm", read_log=logs.get, _write=write,
        _capture=lambda domain, start, match, deadline: match(logs[domain][start:]))
    with pytest.raises(AssertionError):
        case.reset_ap(manager)


def test_uboot_reset_loop_stops_autoboot_only_before_next_reset(monkeypatch):
    case = load_case("ap/power/test_ap_warm_reset.py")
    calls = []
    monkeypatch.setattr(case, "reset_ap", lambda mgr, from_uboot=False, stop_at_uboot=False:
                        calls.append((from_uboot, stop_at_uboot)))
    replies = iter(["1" * 32, "2" * 32, "running", "ok"])
    commands = []

    def run(domain, command, timeout):
        commands.append(command)
        return next(replies)

    case.test_stability_uboot_warm_reset_3x(SimpleNamespace(run_cmd=run))
    assert commands[-1] == "ping -I brsi1 -c 1 -W 10 192.168.1.1"
    assert calls == [(False, True), (True, True), (True, True), (True, False)]


@pytest.mark.parametrize("after,state", [("1" * 32, "running"), ("2" * 32, "degraded")])
def test_warm_reset_requires_new_kernel_and_healthy_systemd(monkeypatch, after, state):
    case = load_case("ap/power/test_ap_warm_reset.py")
    monkeypatch.setattr(case, "reset_ap", lambda *args, **kwargs: None)
    replies = iter(["1" * 32, after, state])
    with pytest.raises(AssertionError):
        case.test_linux_warm_reset(SimpleNamespace(run_cmd=lambda *_: next(replies)))


@pytest.mark.parametrize("fault", [None, "guid", "attrs", "empty", "load", "other_image",
                                   "stale", "same_boot", "degraded"])
@pytest.mark.parametrize("interface", ["virtio", "scsi"])
def test_secure_boot_requires_unsigned_rejection_and_signed_recovery(monkeypatch, fault, interface):
    case = load_case("ap/security/test_uefi_secure_boot.py")
    resets = []
    monkeypatch.setattr(case, "reset_ap", lambda mgr, **kw: resets.append(kw))
    global_guid = "8be4df61-93ca-11d2-aa0d-00e098032b8c (EFI_GLOBAL_VARIABLE_GUID)"
    db_guid = "d719b2cb-3d3a-4596-a3bc-dad00e67656f (EFI_IMAGE_SECURITY_DATABASE_GUID)"
    rejection = "Booting /Image.unsigned\nImage not authenticated"
    media = "UFS: Boot W-LU 0xb0 verified BootLU1\n" if interface == "scsi" else ""
    mgr = Manager(logs={"ap": media + rejection + "\n=> "})
    replies = iter(["1" * 32, ("1" if fault == "same_boot" else "2") * 32,
                    "degraded" if fault == "degraded" else "running"])
    mgr.run_cmd = lambda *_: next(replies)
    mgr._capture = lambda port, start, match, deadline: match(mgr.logs[port][start:])

    def write(port, data, deadline):
        command = data.decode().strip()
        if command.startswith("env print -e -n "):
            name = command.split()[-1]
            guid = global_guid if name in ("PK", "KEK") or fault == "guid" else db_guid
            attrs = "NV|BS|RT" if fault == "attrs" else "NV|BS|RT|AT"
            size = "0" if fault == "empty" else "335"
            output = f"{name}:\n    {guid}\n    2105-05-25 17:44:48\n    {attrs}, DataSize = 0x{size}"
        elif command == f"load {interface} 0:1 ${{loadaddr}} Image.unsigned":
            output = "0 bytes read" if fault == "load" else "32473600 bytes read in 88 ms"
        else:
            assert command == "bootefi ${loadaddr}"
            output = rejection.replace(".unsigned", "") if fault == "other_image" else rejection
            if fault == "stale":
                output = "Loading image failed"
        mgr.logs[port] += command + "\n" + output + "\n=> "

    mgr._write = write
    if fault:
        with pytest.raises(AssertionError):
            case.test_unsigned_kernel_image({"UEFI_SECURE_BOOT": "1"}, mgr)
    else:
        case.test_unsigned_kernel_image({"UEFI_SECURE_BOOT": "1"}, mgr)
        assert resets == [{"stop_at_uboot": True}, {"from_uboot": True}]


def test_shutdown_requires_four_static_off_receipts_without_wake():
    case = load_case("ap/power/test_linuxshutdown.py")
    events = ("write offset=0x0 len=0x4 value=0x1100", "dynamic-power-off asserted=true",
              "power-on-reset asserted=true", "write offset=0x38 len=0x4 value=0x20",
              "read offset=0x8 len=0x4 value=0x1000",
              "write offset=0x1c len=0x4 value=0x1 pwsr=0x0")
    prefix = "platform.si_cl0_ap_cluster0_core"
    trace = "".join(f"{prefix}{cpu}_ppu {event}\n" for event in events for cpu in range(4))
    case._check_ppu_shutdown(trace)
    idle = (events[0], "write offset=0x0 len=0x4 value=0x100",
            "write offset=0x1c len=0x4 value=0x1 pwsr=0x108", events[1], events[2],
            "warm-resume asserted=true", "power-on-reset asserted=false")
    case._check_ppu_shutdown("".join(f"{prefix}1_ppu {event}\n" for event in idle) + trace)
    with pytest.raises(pytest.fail.Exception):
        case._check_ppu_shutdown(trace.replace("core3_ppu", "core2_ppu"))
    for bad in (trace.replace("value=0x1000", "value=0x1100"),
                trace.replace("pwsr=0x0", "pwsr=0x8"),
                trace + prefix + "2_ppu read offset=0x8 len=0x4 value=0x8\n",
                trace + prefix + "1_ppu warm-resume asserted=true\n",
                trace + prefix + "0_ppu power-on-reset asserted=false\n"):
        with pytest.raises(AssertionError):
            case._check_ppu_shutdown(bad)
