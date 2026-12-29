# SPDX-License-Identifier: MIT
"""Use only the current SCP CLI response for each SBISTC iteration."""
import re

import pytest

pytestmark = [pytest.mark.domain("si_cl0"), pytest.mark.category("safety"),
              pytest.mark.image("product-only")]


def check_sbistc_records(output):
    # The CLI injects every configured FMU node, including offline cores.
    expected = [f"{kind}_CORE{cpu} detected (FMU dev 1, node {base + cpu})"
                for kind, base in (("EQ_FAIL", 210), ("DEADLCK", 190))
                for cpu in range(16)]
    detected = re.findall(r"\[SBISTC\] SBISTC_(\w+ detected \(FMU dev \d+, node \d+\))", output)
    assert sorted(detected) == sorted(expected)
    assert re.search(r"\b32 Tests 0 Failures 0 Ignored\b", output), output
    assert re.search(r"\bOK\b", output), output


@pytest.mark.parametrize("count", [1, 3], ids=["once", "stress"])
def test_sbistc(session_manager, monkeypatch, count):
    port = session_manager.get_port("scp")
    cmd = "test sbistc"
    monkeypatch.setitem(session_manager.command_completion_patterns, (port, cmd),
                        r"\bOK\b|CONSOLE ERROR:|Failures [1-9]")
    for _ in range(count):
        output = session_manager.run_cmd(port, cmd, timeout=120)
        check_sbistc_records(output)


def test_sbistc_invalid_command(session_manager):
    rc, output = session_manager.execute_command_with_prompt_capture("scp", "test invalid_cmd", 120)
    assert rc == 1 and re.search(r"CONSOLE ERROR:\s+E_PARAM", output), output
