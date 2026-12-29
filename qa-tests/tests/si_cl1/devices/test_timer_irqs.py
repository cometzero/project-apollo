# SPDX-License-Identifier: MIT
"""Exercise the CL1 MMIO timer and WS0 independently of the architectural PPI."""
import os
import re
import time

import pytest

pytestmark = [pytest.mark.domain("si_cl1"), pytest.mark.category("devices"),
              pytest.mark.image("product-only")]


def check_expiries(output, intid, cause):
    events = re.findall(r"SI_IRQ intid=(\d+) hits=(\d+) cause=(\d+) clear=(\d+) pending=(\d+)\b",
                        output)
    assert events == [(str(intid), n, str(cause), "0", "0") for n in ("1", "2")], output


def check_routes(stream, intid, timeout=15):
    # The runtime drains platform stdout independently of the Zephyr UART.
    deadline = time.monotonic() + timeout
    pattern = re.compile(rf"si_gic_multiview route intid={intid} view=(\d+) level=(\d+)\n")
    trace = ""
    while True:
        trace += stream.read().decode(errors="replace")
        edges = pattern.findall(trace)
        if len(edges) >= 4 or time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    assert edges == [("2", "1"), ("2", "0")] * 2, edges


@pytest.mark.parametrize("source,intid,cause", [("timer", 33, 5), ("ws0", 36, 3)])
def test_cl1_expiry(session_manager, platform_driver, source, intid, cause, record_property):
    if session_manager.platform_config["type"] != "qbox":
        pytest.skip("si_irq is an Apollo QVP CL1 shell diagnostic")
    enabled = os.getenv("QBOX_APOLLO_FULL_SI_GIC_MULTIVIEW_TRACE") in ("1", "true", "yes")
    if enabled:
        path = platform_driver.run_dir / "qbox-platform.log"
        start = path.stat().st_size
    output = session_manager.run_cmd("si_cl1", f"si_irq {source}", 240)
    check_expiries(output, intid, cause)
    if enabled:
        with path.open("rb") as stream:
            stream.seek(start)
            check_routes(stream, intid)
    record_property("si_gic_route", "View2 only" if enabled else "NOT_RUN")
