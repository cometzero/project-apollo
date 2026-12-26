# SPDX-License-Identifier: MIT
"""Cfg2 Product shutdown, including firmware completion and launcher exit."""
import json
import time

import pytest

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("power"),
              pytest.mark.image("product-only"), pytest.mark.destructive, pytest.mark.ppu_trace]


def _check_ppu_shutdown(trace):
    # PWPR OFF_LOCK, final WFI, reset, DYNAMIC_MIN W1C, static OFF, unlock, PWSR.
    sequence = ("power-on-reset asserted=true",
                "write offset=0x38 len=0x4 value=0x20",
                "read offset=0x8 len=0x4 value=0x1000",
                "write offset=0x1c len=0x4 value=0x1 pwsr=0x0")
    lines = trace.splitlines()
    for cpu in range(4):
        prefix = f"platform.si_cl0_ap_cluster0_core{cpu}_ppu "
        events = [line[len(prefix):] for line in lines if line.startswith(prefix)]
        # Cluster idle can release OFF_LOCK before WFI while Linux is stopping.
        locked = False
        for cursor, event in enumerate(events, 1):
            if event.startswith("write offset=0x0 "):
                locked = event == "write offset=0x0 len=0x4 value=0x1100"
            elif event.startswith("write offset=0x1c "):
                locked = False
            elif locked and event == "dynamic-power-off asserted=true":
                break
        else:
            pytest.fail(f"CPU{cpu} did not enter locked powerdown: {events[-24:]}")
        assert not any(event in ("power-on-reset asserted=false", "warm-resume asserted=true")
                       for event in events[cursor:]), (cpu, events[-24:])
        for expected in sequence:
            assert expected in events[cursor:], (cpu, expected, events[-24:])
            cursor = events.index(expected, cursor) + 1
        assert not any(event.startswith("read offset=0x8 ") and not event.endswith(" value=0x0")
                       for event in events[cursor:]), (cpu, events[-24:])


def test_linux_shutdown(session_manager, platform_driver):
    mgr = session_manager
    qbox = mgr.platform_config["type"] == "qbox"
    if qbox:
        trace = platform_driver.run_dir / "qbox-platform.log"
        start = trace.stat().st_size
    offsets = {port: len(mgr.read_log(port)) for port in ("ap", "secure", "rse", "si_cl0")}
    timeout = max(1450, mgr.platform_config["boot_timeout"])
    mgr._write("ap", b"poweroff\n", time.monotonic() + timeout)
    # Teardown also stops the model, so require its exit before the fixture runs.
    assert platform_driver.process.wait(timeout=timeout) == 0
    if qbox:
        board = json.loads((platform_driver.run_dir / "board-session.json").read_text())
        assert board["signal"] == 0, board
        with trace.open("rb") as stream:
            stream.seek(start)
            _check_ppu_shutdown(stream.read().decode(errors="replace"))
    else:
        for port in offsets:
            console = mgr.consoles[port]
            console.proc.wait(timeout=10)
            console._reader_thread.join(timeout=10)
            assert not console._reader_thread.is_alive(), port

    fresh = {port: mgr.read_log(port)[start:] for port, start in offsets.items()}
    assert "reboot: Power down" in fresh["ap"], fresh["ap"][-1000:]
    assert "System shutdown complete" in fresh["rse"], fresh["rse"][-1000:]
    assert "Starting TF-M BL1 main" not in fresh["rse"]
    assert "Unhandled exception" not in fresh["si_cl0"]
    assert "NOTICE:  BL2:" not in fresh["secure"]
    assert "ASSERT:" not in fresh["secure"]
