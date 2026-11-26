from pathlib import Path
import subprocess
import sys
import time

import pytest

from scripts.validation.verify_apollo_xen_lifecycle import Console, Launcher, check_pio, fresh_io, rt_while_driver_stopped
from scripts.validation import verify_apollo_xen_lifecycle as lifecycle


def test_complete_uart_lines_and_command_barrier(tmp_path):
    log = tmp_path / "uart.log"
    con = Console(log, None, None, 1, {})
    assert con.read() == ""
    log.write_bytes(b"first\r\n(d1) APOLLO_DOMC com")
    start = con.mark()
    assert con.read() == "first\n"
    with log.open("ab") as stream:
        stream.write(b"mand=status rc=0\r\nnew\r\r\nunfinished")
    assert con.read(start) == "new\n"
    assert con.read().endswith("command=status rc=0\nnew\n")


def test_exact_pio_ranges_for_cold_and_reconstructed_guest():
    domains = {"domc": {"domid": "1"}, "domd": {"domid": "8"}, "domu": {"domid": "3"}}
    dump = "".join(
        f"(XEN) Rangesets belonging to domain {i}:\n(XEN)     Interrupts {{ {irq} }}\n"
        f"(XEN)     I/O Memory {{ {mem} }}\n(XEN) NODE affinity for domain {i}: [0]\n"
        for i, irq, mem in ((1, "364-365", "301c0-301df"), (8, "", "301d0-301df"), (3, "364", "301c0-301cf")))
    assert check_pio(dump, domains, {"domd"})["domd"]["Interrupts"] == ""
    with pytest.raises(RuntimeError, match="Interrupts"):
        check_pio(dump, domains, set())
    with pytest.raises(RuntimeError, match="I/O Memory"):
        check_pio(dump.replace("301d0-301df", "301d0-301ff"), domains, {"domd"})
    split = dump.replace("301d0-301df", "301d(d3) APOLLO_DOMU heartbeat domid=3\n0-301df")
    assert check_pio(split, domains, {"domd"})["domd"]["I/O Memory"] == "301d0-301df"


def test_platform_reset_requires_fresh_firmware_on_every_console(tmp_path, monkeypatch):
    monkeypatch.setattr(lifecycle, "verified_boot", lambda text: {"passed": True, "missing": []})
    for name, marker in lifecycle.FIRMWARE.items():
        (tmp_path / name).write_text(marker + "\n")
    con = Console(tmp_path / "qbox-primary-console.log", None, None, 1, {})
    cursors = con.firmware_cursors()
    raw = "\n".join(lifecycle.RESET_PRIMARY)
    for name, marker in lifecycle.FIRMWARE.items():
        if name != "qbox-rse.log":
            with (tmp_path / name).open("a") as f:
                f.write(marker + "\n")
    missed = lifecycle.reset_evidence(raw, tmp_path, cursors)
    assert not missed["passed"] and not missed["firmware"]["qbox-rse.log"]["observed"]
    with (tmp_path / "qbox-rse.log").open("a") as f:
        f.write(lifecycle.FIRMWARE["qbox-rse.log"] + "\n")
    assert lifecycle.reset_evidence(raw, tmp_path, cursors)["passed"]
    reordered = "\n".join(reversed(lifecycle.RESET_PRIMARY))
    assert not lifecycle.reset_evidence(reordered, tmp_path, cursors)["passed"]


def test_frontend_progress_and_backend_irq_are_bound_to_their_owners():
    domains = {"domd": {"domid": "8"}, "domu": {"domid": "4"}}
    record = "APOLLO_DOMD uart3-loopback ipa=0x34010000 linux_irq=14 irq_before=1 irq_after=2 bytes=16"
    assert fresh_io(f"(d1) APOLLO_DOMC guest_console domid=8 {record}", domains, 2)["uart3"]
    assert not fresh_io(f"(XEN) DOM7: {record}", domains, 2)["uart3"]
    text = "".join(
        f"(d1) APOLLO_DOMC guest_console domid=4 APOLLO_DOMU heartbeat domid=4 window={n} "
        f"samples=100 p99_jitter_ns=1 max_jitter_ns=2 deadline_miss=0\n"
        f"(d1) APOLLO_DOMC guest_console domid=4 APOLLO_DOMU uart2_loopback "
        f"seq={n} intid=364 bytes=8 rx_irq=1 tx_irq=1\n" for n in (1, 2))
    assert rt_while_driver_stopped(text, 4)
    assert not rt_while_driver_stopped(text.replace("window=2", "window=1"), 4)
    assert not rt_while_driver_stopped(text.replace("guest_console domid=4", "guest_console domid=5"), 4)


def test_owned_nested_session_cleanup(tmp_path):
    pidfile = tmp_path / "grandchild"
    command = ("import os,pathlib,subprocess,sys,time;"
               "child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'],start_new_session=True);"
               "pathlib.Path(sys.argv[1]).write_text(str(child.pid));time.sleep(60)")
    proc = subprocess.Popen([sys.executable, "-c", command, str(pidfile)], start_new_session=True)
    launcher = Launcher(proc)
    try:
        for _ in range(100):
            if pidfile.is_file() and pidfile.read_text():
                break
            time.sleep(0.02)
        child = int(pidfile.read_text())
        launcher.watch(force=True)
        assert child in launcher.handles
    finally:
        launcher.stop()
    assert proc.poll() is not None
    assert not Path(f"/proc/{child}").exists() or Path(f"/proc/{child}/stat").read_text().split()[2] == "Z"
