import pytest

from scripts.run.qbox_pfdi_probe import PFDI_CPU_COUNT
from test_automation.checks.profiles import execute_profile

pytestmark = [pytest.mark.domain('ap'), pytest.mark.category('safety'), pytest.mark.image("any")]


@pytest.mark.destructive
def test_primary_pfdi_diagnostics_and_fault_propagation(platform_base_obj, record_property):
    # A previous SCP CLI sweep can leave all SBISTC markers in the boot log.
    manager = platform_base_obj.mgr
    port = manager.get_port("si_cl0")
    start = len(manager.read_log(port))
    execute_profile(platform_base_obj, 'pfdi', record_property)
    fresh = manager.read_log(port)[start:]
    for cpu in range(PFDI_CPU_COUNT):
        marker = f"[SBISTC] SBISTC_EQ_FAIL_CORE{cpu} detected (FMU dev 1, node {210 + cpu})"
        assert marker in fresh, marker
    assert "[SBISTC] SBISTC_DEADLCK_CORE" not in fresh, fresh
