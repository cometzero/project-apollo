# SPDX-License-Identifier: MIT
"""SI build receipts for the two resets that enter an FWU trial."""

import pytest

from .test_runtime_cases import load_case


@pytest.mark.parametrize("missing", [None, "si_cl0", "si_cl1", "pfdi"])
def test_trial_requires_both_si_builds_after_the_bank_switch(missing):
    case = load_case("ap/security/test_fwu.py")
    logs = {"si_cl0": "[    0.000000] v2.14.0-1-g1234567-dirty\n",
            "si_cl1": "*** Booting Zephyr OS build v4.4.0-1-g1234567 ***\n"}
    if missing != "si_cl0":
        logs["si_cl0"] += "[    0.000000] v2.14.0-2-gabcdef0\n"
    if missing != "si_cl1":
        logs["si_cl1"] += "*** Booting Zephyr OS build v4.4.0-2-gabcdef0 ***\n"
    if missing == "pfdi":
        logs["si_cl0"] += "Error! PFDI monitor timeout for AP cluster 0 core 0\n"
    if missing:
        with pytest.raises(AssertionError):
            case._si_builds(logs, 2)
    else:
        assert case._si_builds(logs, 2) == ("v2.14.0-2-gabcdef0", "v4.4.0-2-gabcdef0")
