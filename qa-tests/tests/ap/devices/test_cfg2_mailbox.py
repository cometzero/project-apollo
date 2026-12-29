# SPDX-License-Identifier: MIT
"""Cfg2 non-secure SCMI and CL1 MHUv3 frames."""
import re

import pytest

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("devices"),
              pytest.mark.image("product-only")]


def test_cfg2_mailbox_bindings_and_interrupts(session_manager):
    run = session_manager.run_cmd
    devices = run("ap", "ls -1 /sys/bus/platform/drivers/*mhu*/", 120)
    assert set(re.findall(r"([0-9a-f]+)\.mailbox", devices)) == {
        "40030000", "40060000", "400c0000", "400f0000"
    }, devices
    output = run("ap", "grep mhuv3 /proc/interrupts", 120)
    # SCMI PBX uses polling. The reply and both HIPC frames use IRQs.
    for intid, frame in ((145, "mbx"), (152, "pbx"), (153, "mbx")):
        counters = re.search(
            rf"(?m)^\s*\d+:([ \d\t]+)GICv3\s+{intid}\s+Level\s+mhuv3-{frame}\b", output
        )
        assert counters and sum(map(int, counters[1].split())) > 0, output
