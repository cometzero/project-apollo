"""Verify SCMI Performance LEVEL_SET and LEVEL_GET on the QVP product image."""

import pytest

from test_automation.checks.profiles import run_ap_command

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("power"),
              pytest.mark.image("product-only"), pytest.mark.destructive]


def test_scmi_fast_channels(platform_base_obj):
    # SI CL0 polls shared memory every 40 ms. Read back the reported level
    # instead of scaling_cur_freq, which can reflect the request immediately.
    output = run_ap_command(
        platform_base_obj,
        '(set -e; cd /sys/devices/system/cpu/cpufreq/policy0; '
        'saved=$(cat scaling_governor); low=$(cat scaling_min_freq); high=$(cat scaling_max_freq); '
        'test "$low" -lt "$high"; t=/sys/kernel/tracing/instances/apollo_scmi_$$; mkdir "$t"; '
        """trap 'echo "$saved" >scaling_governor; rmdir "$t"' EXIT; """
        'echo 1 >"$t/events/scmi/scmi_fc_call/enable"; '
        'echo 1 >"$t/events/scmi/scmi_xfer_begin/enable"; '
        'for gov in powersave performance; do '
        'if test "$gov" = powersave; then target=$low; else target=$high; fi; '
        'echo "$gov" >scaling_governor; '
        'for i in $(seq 1 20); do actual=$(cat cpuinfo_cur_freq); '
        'test "$actual" = "$target" && break; sleep 0.05; done; '
        'echo "$gov target=$target actual=$actual"; test "$actual" = "$target"; done; '
        'echo 0 >"$t/tracing_on"; grep "pt=13 msg_id=0[78]" "$t/trace")',
    )
    for msg in ("07", "08"):
        assert f"scmi_fc_call: pt=13 msg_id={msg}" in output, output
        assert f"scmi_xfer_begin: pt=13 msg_id={msg}" not in output, output
