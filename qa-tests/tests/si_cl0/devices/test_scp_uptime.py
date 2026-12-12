# SPDX-FileCopyrightText: <text>Copyright 2026 Arm Limited and/or its
# affiliates <open-source-office@arm.com></text>
#
# SPDX-License-Identifier: MIT

"""Read the SCP clock twice through the framed SI CL0 console."""
import re
import time

import pytest

pytestmark = [pytest.mark.domain("si_cl0"), pytest.mark.category("devices"), pytest.mark.image("any")]

UPTIME = re.compile(r"System Uptime:\s*(\d+):([01]\d|2[0-3]):([0-5]\d):([0-5]\d)\.(\d{2})\b")


def _read_uptime(manager):
    rc, output = manager.execute_command_with_prompt_capture(
        manager.get_port("si_cl0"), "uptime", timeout=30,
    )
    assert rc == 0, f"SCP uptime failed (rc={rc}): {output}"
    readings = UPTIME.findall(output)
    assert len(readings) == 1, f"Expected one SCP uptime: {output}"
    return tuple(map(int, readings[0]))


def test_scp_uptime_advances(platform_base_obj):
    first = _read_uptime(platform_base_obj.mgr)
    time.sleep(10)
    second = _read_uptime(platform_base_obj.mgr)
    assert second > first, f"SCP uptime did not advance: {first} -> {second}"
