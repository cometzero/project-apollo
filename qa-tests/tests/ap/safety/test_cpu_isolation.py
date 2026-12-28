# SPDX-License-Identifier: MIT
"""Exercise rasdaemon CPU fault isolation in an isolated Product boot."""

import pytest

from test_automation.checks.profiles import run_ap_command


pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("safety"),
              pytest.mark.image("product-only"), pytest.mark.destructive]


def test_rasdaemon_isolates_corrected_cpu(platform_base_obj):
    """A corrected error on CPU1 must offline CPU1 at threshold one."""
    output = run_ap_command(platform_base_obj, r'''set -eu
    drop=/run/systemd/system/rasdaemon.service.d/zz-apollo-cpu-isolation.conf
    before=$(cat /sys/devices/system/cpu/online)
    test "$before" = 0-3 && test ! -e "$drop" || exit 1
    cleanup() {
        status=$?
        echo 1 > /sys/devices/system/cpu/cpu1/online || status=1
        rm -f "$drop"
        systemctl daemon-reload || status=1
        systemctl restart rasdaemon.service || status=1
        printf '__APOLLO_CPU_ISOLATION_RESTORED__ cpu1=%s\n' "$(cat /sys/devices/system/cpu/cpu1/online)"
        exit "$status"
    }
    trap cleanup EXIT
    mkdir -p "${drop%/*}"
    cat > "$drop" <<'EOF'
[Service]
Environment="CPU_ISOLATION_ENABLE=yes"
Environment="CPU_CE_THRESHOLD=1"
Environment="CPU_ISOLATION_LIMIT=1"
Environment="CPU_ISOLATION_CYCLE=24h"
EOF
    systemctl daemon-reload
    systemctl restart rasdaemon.service
    journalctl -u rasdaemon.service -n 30 --no-pager | grep -F 'Cpu fault isolation is enabled'
    started=$(date --iso-8601=seconds)
    python3 -c 'import os; os.sched_setaffinity(0, {1}); os.execvp("ts-ras-inject", ["ts-ras-inject", "CorrectableCpuError"])'
    for _ in $(seq 1 60); do
        test "$(cat /sys/devices/system/cpu/cpu1/online)" = 0 && break
        sleep 1
    done
    after=$(cat /sys/devices/system/cpu/online)
    online=$(cat /sys/devices/system/cpu/cpu1/online)
    journal=$(journalctl -u rasdaemon.service --since "$started" --no-pager)
    printf '%s\n' "$journal" | grep -Eiq 'cpu: 1|cpu 1'
    printf '__APOLLO_CPU_ISOLATION__ before=%s after=%s cpu1=%s\n' "$before" "$after" "$online"
    test "$(systemctl is-active rasdaemon.service)" = active''', timeout=600)
    assert "__APOLLO_CPU_ISOLATION__ before=0-3 after=0,2-3 cpu1=0" in output, output
    assert "__APOLLO_CPU_ISOLATION_RESTORED__ cpu1=1" in output
