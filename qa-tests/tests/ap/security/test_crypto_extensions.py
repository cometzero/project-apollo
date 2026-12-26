# SPDX-License-Identifier: MIT
"""Check functional AES support without inferring simulated timing fidelity."""
import pytest

from test_automation.checks.profiles import run_ap_command

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("security"),
              pytest.mark.image("product-only")]


def test_crypto_extension_aes(platform_base_obj):
    output = run_ap_command(platform_base_obj,
        "grep -w aes /proc/cpuinfo >/dev/null && "
        "head -c 16 /dev/zero | openssl enc -aes-128-ecb -nosalt -nopad -K 00000000000000000000000000000000 "
        "| od -An -tx1")
    assert "".join(output.split()) == "66e94bd4ef8a2c3b884cfa59ca342b2e", output
