import pytest

from test_automation.checks.profiles import execute_profile

pytestmark = [pytest.mark.domain('ap'), pytest.mark.category('devices'), pytest.mark.image("product-only")]


@pytest.mark.destructive
def test_platform_devices_and_network_transport(platform_base_obj, record_property):
    if platform_base_obj.target == "fvp":
        # The QBox guestfwd HTTP endpoint is absent on Arm user networking.
        output = platform_base_obj.mgr.run_cmd("ap",
            "set -e; test $(basename $(readlink -f /sys/class/net/eth0/device/driver)) = virtio_net; "
            "ip route show default; ip -o -4 addr show; test -c /dev/watchdog0; "
            "hwclock -r; dd if=/dev/hwrng of=/dev/null bs=16 count=1")
        assert "default via " in output and "inet " in output, output
        assert platform_base_obj.mgr.run_cmd("ssh", "uname -n") == "apollo-fvp"
    else:
        execute_profile(platform_base_obj, 'platform-devices', record_property)
