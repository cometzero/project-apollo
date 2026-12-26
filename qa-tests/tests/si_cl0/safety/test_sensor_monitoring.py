import re
import time

import pytest

from scripts.run.qbox_validation.reuse_si import SMCF_PROMPT, _smcf_run_complete
from test_automation.checks.profiles import execute_profile

pytestmark = [pytest.mark.domain('si_cl0'), pytest.mark.category('safety'), pytest.mark.image("any")]

SMD = "MGI_SMD_SMCF_MGI"
SOURCES = {SMD: "Sensor", **{f"MGI_AP_CLUSTER_MGI_{i}": "AMU" for i in range(4)}}
START = f"[SMCF_SERVICE] Values for MGI {SMD} MLI 0 (Sensor)"
HEADER = re.compile(r"\[SMCF_SERVICE\] Values for MGI (\w+) MLI (\d+) \((\w+)\)")
VALUE = re.compile(r"\[SMCF_SERVICE\] Value\[(\d+)\] data = 0x([0-9a-fA-F]+)\s*$")


def _sample_cycle(text):
    samples = {}
    name = None
    for line in text.splitlines():
        if header := HEADER.search(line):
            name, mli, kind = header.groups()
            assert name not in samples and mli == "0" and SOURCES.get(name) == kind, line
            samples[name] = []
        elif value := VALUE.search(line):
            index, data = value.groups()
            assert name is not None and int(index) == len(samples[name]), line
            samples[name].append(int(data, 16))
    assert samples.keys() == SOURCES.keys(), list(samples)
    for name, values in samples.items():
        assert len(values) == 12 and max(values) <= 0xff, (name, values)
    return samples


def _check_qvp_window(text):
    # QVP dumps the complete catalog even when Ctrl-E arrives during a dump.
    prefix, *cycles = text.split(START)
    assert not HEADER.search(prefix) and len(cycles) >= 3, prefix[-500:]
    for body in cycles:
        assert list(_sample_cycle(START + body)) == list(SOURCES)


def test_box_1_telemetry_sources(session_manager, monkeypatch, record_property):
    mgr = session_manager
    port = mgr.get_port("si_cl0")
    monkeypatch.setitem(mgr.command_completion_patterns, (port, "test smcf"), SMCF_PROMPT)

    def toggle():
        output = mgr.run_cmd(port, "test smcf", 120)
        assert _smcf_run_complete(output), output
        state, = re.findall(r"\[TEST_SMCF\] Set SMCF print to (on|off)\b", output)
        return state

    cursor = len(mgr.read_log(port))
    restore_off = toggle() == "on"
    if not restore_off:
        cursor = len(mgr.read_log(port))
        assert toggle() == "on"
    try:
        # The third SMD header closes the second complete cycle.
        rc, text = mgr._capture("si_cl0", cursor, lambda log: (0, log)
                                if log.count(START) >= 3 else None, time.monotonic() + 180)
        assert rc == 0, f"SMCF headers: {text.count(START)}, rc={rc}\n{text[-1000:]}"
        _, first, second, _ = text.split(START, 3)
        a, b = _sample_cycle(START + first), _sample_cycle(START + second)
        for name in SOURCES:
            changes = sum(x != y for x, y in zip(a[name], b[name]))
            record_property(name, changes)
            assert changes, f"{name} did not refresh: {a[name]}"
    finally:
        if restore_off:
            assert toggle() == "off"
    if restore_off and mgr.platform_config["type"] == "qbox":
        _check_qvp_window(mgr.read_log(port)[cursor:])


@pytest.mark.destructive
def test_smcf_sampling_and_repeated_integration(platform_base_obj, record_property):
    execute_profile(platform_base_obj, 'smcf', record_property)
