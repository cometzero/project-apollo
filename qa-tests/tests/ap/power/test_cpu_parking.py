import pytest

pytestmark = [pytest.mark.domain('ap'), pytest.mark.category('power'), pytest.mark.image("any")]


@pytest.mark.skip(reason='mbpp: requires 16 AP CPUs, current Cfg2 images use four')
def test_mbpp_cpu_parking_profiles():
    pass
