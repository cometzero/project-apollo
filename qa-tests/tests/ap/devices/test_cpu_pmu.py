"""Check Cortex-A720AE PMUv3 counting and the QVP overflow PPI."""

import re

import pytest

from test_automation.checks.profiles import run_ap_command

pytestmark = [pytest.mark.image("any"), pytest.mark.domain("ap"), pytest.mark.category("devices")]


@pytest.mark.parametrize("event", ["cycles", "instructions"])
def test_per_cpu_counters(platform_base_obj, event):
    mgr = platform_base_obj.mgr
    stat = run_ap_command(platform_base_obj, "grep '^cpu[0-9]' /proc/stat")
    cpus = set(re.findall(r"^cpu(\d+)\s", stat, re.MULTILINE))
    assert cpus, stat

    rc, output = mgr.execute_command_with_prompt_capture(
        mgr.get_port("ap"), f"LC_ALL=C perf stat -a -A -x, -e {event} -- sleep 1 2>&1",
    )
    # QEMU exposes INST_RETIRED only in precise icount mode.
    if event == "instructions" and rc == 255 and "The instructions event is not supported." in output:
        pytest.skip("INST_RETIRED unavailable on this QEMU configuration")
    assert rc == 0, output
    counted = re.findall(rf"^CPU(\d+),[1-9]\d*,,{event},", output, re.MULTILINE)
    assert set(counted) == cpus, output


def _overflow_count(platform):
    output = run_ap_command(platform, "grep -w arm-pmu /proc/interrupts")
    match = re.search(r":\s+((?:\d+\s+)+)GICv3\s+23\s+Level\s+arm-pmu", output)
    assert match, output
    return sum(map(int, match[1].split()))


def test_cycle_overflow_ppi(platform_base_obj):
    run_ap_command(platform_base_obj, "test -d /sys/bus/event_source/devices/armv9_cortex_a720ae")
    before = _overflow_count(platform_base_obj)
    output = run_ap_command(
        platform_base_obj,
        "( data=$(mktemp) || exit 1; trap 'rm -- \"$data\"' EXIT; "
        'LC_ALL=C perf record -o "$data" -e cycles -c 5000000 -- '
        "dd if=/dev/zero of=/dev/null bs=1M count=16 2>&1 )",
        timeout=300,
    )
    assert re.search(r"\([1-9]\d* samples?\)", output), output
    assert _overflow_count(platform_base_obj) > before
