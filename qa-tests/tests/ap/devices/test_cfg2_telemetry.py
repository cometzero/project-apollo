# SPDX-License-Identifier: MIT
"""Cfg2 Baremetal CPU and uncore perf probes."""
import re

import pytest

from test_automation.checks.profiles import run_ap_command

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("devices"),
              pytest.mark.image("product-only")]


@pytest.fixture(scope="module")
def devices(platform_bundle):
    return platform_bundle.manager.run_cmd("ap", "ls -1 /sys/bus/event_source/devices").splitlines()


def test_cfg2_pmu_inventory(platform_base_obj, devices):
    assert {"armv9_cortex_a720ae", "arm_dsu_0"} <= set(devices), devices
    assert "armv9_cortex_a720ae PMU driver" in platform_base_obj.mgr.read_log("ap")
    assert "perf version" in run_ap_command(platform_base_obj, "perf --version")


def test_restricted_pmus(platform_base_obj, devices):
    assert not any(re.search("ni.?710|gic.?720", d, re.I) for d in devices)
    rc, output = platform_base_obj.mgr.execute_command_with_prompt_capture(
        "ap", "grep -a -R -l -E 'arm,(ni|gic).*pmu' /sys/firmware/devicetree/base")
    assert rc == 1, output


def test_invalid_perf_event_recovery(platform_base_obj):
    rc, output = platform_base_obj.mgr.execute_command_with_prompt_capture(
        "ap", "perf stat -e this_event_must_not_exist -- true")
    assert rc != 0 and re.search("event syntax error|unknown", output, re.I), output
    output = run_ap_command(platform_base_obj, "perf stat -x, -e cycles -- sleep 1")
    assert re.search(r"(?m)^[1-9]\d*,,cycles,", output), output


@pytest.mark.parametrize("pmu", ["arm_cmn_0", *[f"smmuv3_pmcg_1c0{x}0"
                         for x in ("03", "12", "1a", "22", "2a", "32")]])
def test_cfg2_uncore_perf(platform_base_obj, devices, pmu):
    assert pmu in devices, devices
    events = (["dtc_cycles", "hns_cache_fill_all", "hns_cache_miss_all"]
              if pmu == "arm_cmn_0" else ["transaction"])
    flags = " ".join(f"-e {pmu}/{event}/" for event in events)
    output = run_ap_command(platform_base_obj, f"perf stat -a -x, {flags} -- perf bench mem memcpy", 300)
    for event in events:
        assert re.search(rf"(?m)^\d+,,{pmu}/{event}/,", output), output


def test_cfg2_spe(platform_base_obj, devices):
    assert "arm_spe_0" in devices, devices
    assert "probed SPEv" in platform_base_obj.mgr.read_log("ap")
    output = run_ap_command(platform_base_obj,
        "set -e; d=$(mktemp -d); trap 'rm -f \"$d/data\" \"$d/report\"; rmdir \"$d\"' EXIT; "
        'perf record -o "$d/data" -e arm_spe_0/branch_filter=1,ts_enable=1,load_filter=1,'
        'jitter=1,store_filter=1,min_latency=0/ -- perf bench mem memcpy; '
        'test -s "$d/data"; perf report --stdio -i "$d/data" >"$d/report"; test -s "$d/report"; '
        'perf script --itrace=M -F event,ip -i "$d/data" >"$d/report"; '
        'grep -m 1 "memory:" "$d/report"', 600)
    assert "Captured and wrote" in output, output
    assert re.search(r"memory:\s+(?:0x)?[0-9a-f]*[1-9a-f][0-9a-f]*\b", output, re.I), output


def test_cmn_dma_traffic(platform_base_obj):
    # DMI may bypass the mesh for CPU copies. Direct block reads exercise DMA.
    events = ("dtc_cycles", "hns_cache_fill_all", "hns_cache_miss_all")
    flags = " ".join(f"-e arm_cmn_0/{event}/" for event in events)
    output = run_ap_command(platform_base_obj,
        "disk=/dev/vda; test -b $disk || disk=/dev/sda; "
        f"perf stat -a -x, {flags} -- dd if=$disk of=/dev/null bs=4096 count=256 iflag=direct", 300)
    for event in events:
        assert re.search(rf"(?m)^[1-9]\d*,,arm_cmn_0/{event}/,", output), output


def test_pmcg_stream_filter(platform_base_obj):
    pmu = "smmuv3_pmcg_1c0030"
    event = f"{pmu}/transaction,filter_enable=1,filter_stream_id=1/"
    output = run_ap_command(platform_base_obj,
        f"perf stat -a -x, -e '{{{event},{event}}}' -- perf bench mem memcpy", 300)
    counts = re.findall(rf"(?m)^(\d+),,{pmu}/transaction[^/]*/,", output)
    assert len(counts) == 2 and counts[0] == counts[1], output


def test_spe_buffer_ppi(platform_base_obj):
    def irq_count():
        output = run_ap_command(platform_base_obj, "grep -w arm_spe_pmu /proc/interrupts")
        match = re.search(r":\s+((?:\d+\s+)+)GICv3\s+21\s+Level\s+arm_spe_pmu", output)
        assert match, output
        return sum(map(int, match[1].split()))

    before = irq_count()
    # A small AUX ring forces service before perf stops the event.
    run_ap_command(platform_base_obj,
        'set -e; data=$(mktemp); trap \'rm -f "$data"\' EXIT; '
        'perf record -m ,4 -c 1024 -e arm_spe_0/ts_enable=1/ -o "$data" -- perf bench mem memcpy',
        600)
    assert irq_count() > before


def _event_count(output, event):
    match = re.search(rf"(?m)^(\d+),,{re.escape(event)},", output)
    assert match, output
    return int(match[1])


def test_cpu_cache_events(platform_base_obj):
    output = run_ap_command(platform_base_obj,
        "perf stat -x, -e instructions,cycles,cache-references,cache-misses "
        "-- perf bench mem memcpy", 300)
    for event in ("instructions", "cycles"):
        assert _event_count(output, event) > 0, output
    accesses = _event_count(output, "cache-references")
    misses = _event_count(output, "cache-misses")
    # The default Cfg2 FVP disables cache state modelling.
    if platform_base_obj.target != "fvp":
        assert 0 < misses < accesses, output


def test_dsu_cache_events(platform_base_obj):
    refill = "arm_dsu_0/event=0x002a/"
    access = "arm_dsu_0/event=0x002b/"
    output = run_ap_command(platform_base_obj,
        f"perf stat -x, -e {refill} -e {access} -- "
        "dd if=/dev/zero of=/dev/null bs=1M count=128", 500)
    refills = _event_count(output, refill)
    accesses = _event_count(output, access)
    if platform_base_obj.target != "fvp":
        # Reusing a 1 MiB buffer should generate hits in the 4 MiB L3.
        assert 0 < refills < accesses, output
