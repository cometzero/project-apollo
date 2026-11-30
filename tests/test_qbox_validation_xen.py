# SPDX-License-Identifier: MIT
import pytest

from scripts.run.qbox_validation.xen import CHILD_PASS_MARKERS, REQUIRED, boot_evidence


CONSOLE = "\n".join((
    *REQUIRED[:3],
    "(d2) APOLLO_DOMC domain domid=2 role=domc unique=472 caps=0x5 cpupool=0 pool_cpus=0x1",
    "(d2) APOLLO_DOMC vcpu domid=2 vcpu=0 hard=0x1 effective=0x1 pcpu=0 online=1",
    "(d2) APOLLO_DOMC domain domid=1 role=domd unique=471 caps=0x0 cpupool=1 pool_cpus=0x6",
    "(d2) APOLLO_DOMC vcpu domid=1 vcpu=0 hard=0x2 effective=0x2 pcpu=1 online=1",
    "(d2) APOLLO_DOMC vcpu domid=1 vcpu=1 hard=0x4 effective=0x4 pcpu=2 online=0",
    "(d2) APOLLO_DOMC domain domid=3 role=domu unique=473 caps=0x0 cpupool=2 pool_cpus=0x8",
    "(d2) APOLLO_DOMC vcpu domid=3 vcpu=0 hard=0x8 effective=0x8 pcpu=3 online=1",
    "(d2) APOLLO_DOMC ready domid=2", "(d2) APOLLO_DOMC heartbeat domid=2",
    "(d3) APOLLO_DOMU ready domid=3 counter_hz=125000000 period_ms=20",
    "(d3) APOLLO_DOMU heartbeat domid=3 window=1 samples=100 p99_jitter_ns=50000 max_jitter_ns=90000 deadline_miss=1",
    "(XEN) " + REQUIRED[4], "(XEN) APOLLO_DOMD xenstore-ready domid=1",
    REQUIRED[5] + " tty=ttyS0 ipa=0x34010000 linux_irq=22 irq_before=0 irq_after=1 bytes=16",
    "(d3) " + REQUIRED[6] + " seq=0 intid=364 bytes=8 tx_irq=1 rx_irq=2",
    "(XEN) APOLLO_DOMD backend-ready domid=1 frontend=3 generation=2 rng=1 block_ro=1",
    "(d3) APOLLO_DOMU virtio_attach peer=1 generation=2 rc=0",
    "(d3) APOLLO_DOMU virtio_probe id=4 peer=1 ipa=0x2000000 intid=33 features_hi=0x3 features_lo=0x0",
    "(d3) APOLLO_DOMU virtio_probe id=2 peer=1 ipa=0x2000200 intid=34 features_hi=0x3 features_lo=0x20",
    "(d3) APOLLO_DOMU virtio_complete id=4 requests=1 irq_count=1 used=1 bytes=32 crc32=f466dd44",
    "(d3) APOLLO_DOMU virtio_complete id=2 requests=1 irq_count=1 used=1 bytes=512 crc32=cc7c46e9",
))


def test_four_pcpu_boot():
    result = boot_evidence(CONSOLE)
    assert result["passed"] and result["rt"]["deadline_misses"] == 1
    assert result["rt"]["samples"] == 100
    assert result["rt"]["pv_dropped"] is None


def test_child_waits_for_block_checksum(tmp_path):
    from scripts.run.qbox_apollo_runtime import missing_required_pass_markers

    console = tmp_path / "console.log"
    requirements = [[str(console), marker] for marker in CHILD_PASS_MARKERS]
    console.write_text(CONSOLE[:-1])
    assert missing_required_pass_markers(requirements)
    console.write_text(CONSOLE)
    assert not missing_required_pass_markers(requirements)


def test_interactive_xen_waits_for_guest_io(tmp_path):
    from scripts.run import run_qbox_apollo_fvp_full as runner

    args = runner.parse_args(["--xen-domains", "--out-dir", str(tmp_path)])
    (tmp_path / runner.CONSOLE_LOGS["si_cl0"]).write_text(
        "\n".join(runner.SI_CL0_REQUIRED_MARKERS.values()))
    (tmp_path / runner.CONSOLE_LOGS["si_cl1"]).write_text(
        "\n".join(runner.required_cl1_markers(args).values()))
    (tmp_path / runner.CONSOLE_LOGS["rse"]).write_text(
        "\n".join(m for markers in runner.CHILD_REQUIRED_MARKERS.values() for m in markers))
    primary = tmp_path / runner.CONSOLE_LOGS["primary_console"]
    for console, passed in [
        ("APOLLO_DOMC heartbeat", False),
        (CONSOLE[:-1], False),
        (CONSOLE, True),
    ]:
        primary.write_text(console)
        status = runner.synthesize_keep_running_child_status(args, [], child_returncode=None)
        assert status["marker_hits"]["xen_boot"]["domains_and_io"] == passed
        assert status["passed"] == passed


@pytest.mark.parametrize("old,new", [
    ("effective=0x4", "effective=0x2"), ("cpupool=2", "cpupool=0"),
    ("domid=3 role=domu", "domid=2 role=domu"), ("xenstore-ready domid=1", "xenstore-ready domid=2"),
    ("cc7c46e9", "cc7c46e8"), ("irq_after=1", "irq_after=0"),
    ("peer=1 generation=2", "peer=1 generation=1"), ("features_hi=0x3", "features_hi=0x1"),
    ("pool_cpus=0x6", "pool_cpus=unknown"), (REQUIRED[6], "uart2_error"),
    ("(d3) APOLLO_DOMU virtio_complete", "(d4) APOLLO_DOMU virtio_complete"),
    ("(d3) APOLLO_DOMU virtio_complete id=2", "(d3) APOLLO_DOMU virtio_quiesced peer=1 generation=2\n(d3) APOLLO_DOMU virtio_complete id=2"),
    ("max_jitter_ns=90000", "max_jitter_ns=12000"), ("counter_hz=125000000", "counter_hz=100000000"),
    ("period_ms=20", "period_ms=10"), ("samples=100", "samples=99"),
    ("pcpu=3", "pcpu=2"), ("pcpu=2 online=0", "pcpu=3 online=0"),
    ("cpus=2 online=0-1", "cpus=1 online=0"),
    ("unique=473", "unique=472"), ("inventory domains=3", "inventory domains=30"),
])
def test_incomplete_or_mismatched_domain(old, new):
    assert not boot_evidence(CONSOLE.replace(old, new))["passed"]


def test_forwarded_guest_console():
    assert boot_evidence(CONSOLE.replace("(d3) ", "(d2) APOLLO_DOMC guest_console domid=3 "))["passed"]


@pytest.mark.parametrize("drops,passed", [(0, True), (14080, False)])
def test_pv_console_health(drops, passed):
    console = CONSOLE.replace("period_ms=20", "period_ms=20 console=pv-ring").replace(
        "(d3) ", "(d2) APOLLO_DOMC guest_console domid=3 ")
    report = ("(d2) APOLLO_DOMC lifecycle completed role=domu domid=3 unique=473 "
              f"health=domid=3 window=1 rng=1 block=1 pv_dropped={drops}")
    result = boot_evidence(console + "\n" + report)
    assert result["passed"] is passed
    assert result["rt"]["console_transport"] == "pv-ring"
    assert result["rt"]["pv_dropped"] == drops


def test_pv_console_requires_current_guest_health():
    direct = CONSOLE.replace("period_ms=20", "period_ms=20 console=pv-ring")
    console = direct.replace("(d3) ", "(d2) APOLLO_DOMC guest_console domid=3 ")
    report = ("(d2) APOLLO_DOMC lifecycle role=domu present=1 id=3 unique=473 "
              "state=0x1 health=domid=3 window=2 rng=1 block=1 pv_dropped=0 phase=idle")
    wrong = "\n".join((report.replace("unique=473", "unique=474"),
                       report.replace("health=domid=3", "health=domid=4"),
                       report.replace("id=3 unique=", "id=4 unique="),
                       report.replace("present=1", "present=0"),
                       report.replace("(d2)", "(d3)"),
                       report.replace("(d2) ", "(d2) APOLLO_DOMC guest_console domid=3 ")))
    missing = boot_evidence("\n".join((console, wrong)))
    assert not missing["passed"] and missing["rt"]["pv_dropped"] is None
    recovered = boot_evidence("\n".join((console, wrong, report)))
    assert recovered["passed"] and recovered["rt"]["pv_dropped"] == 0
    assert recovered["rt"]["ready_forwarded_by_domc"]
    assert not boot_evidence("\n".join((direct, report)))["passed"]


def test_full_runner_xen_console():
    from scripts.run.run_qbox_apollo_fvp_full import parse_args

    args = parse_args(["--xen-domains"])
    assert not args.post_login_probe
    assert args.primary_login_prompt == "APOLLO_DOMD ready cpus=2"
    assert args.primary_shell_marker == "APOLLO_DOMC heartbeat"
    with pytest.raises(SystemExit):
        parse_args(["--xen-domains", "--post-login-probe"])
    assert parse_args([]).post_login_probe
