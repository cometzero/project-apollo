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


@pytest.mark.parametrize("bad", [None, "rse", "secure", "ap", "late"])
def test_trial_reset_requires_a_fresh_unaccepted_bank_switch(bad):
    case = load_case("ap/security/test_fwu.py")

    class Console:
        platform_config = {"boot_timeout": 900}
        logs = dict.fromkeys(("ap", "secure", "rse", "si_cl0", "si_cl1"), "")
        writes = []

        def read_log(self, port):
            return self.logs[port]

        def _write(self, port, data, deadline):
            self.writes.append(data)
            if data == b"reboot\n":
                self.logs[port] = ("FWU: System booting in Regular State\nFWU: Updating 5 payload(s)\n"
                                   "Applying capsule fw.cap succeeded.\nReboot after firmware update.\n"
                                   "FWU: System booting in Trial State\nHit any key to stop autoboot")
                if bad == "late":
                    self.logs[port] += "\nFWU: ExitBootServices"
            elif data == b" ":
                self.logs[port] += "\n=> "
            else:
                state = "Trial" if bad == "ap" else "Regular"
                self.logs[port] += f"FWU: System booting in {state} State\napollo-qvp login:"
                for bank in ("000" if bad == "rse" else "010"):
                    self.logs["rse"] += f"Attempting to boot image {bank}\n"
                for bank in ("AAA" if bad == "secure" else "ABA"):
                    self.logs["secure"] += f"Booting with partition FIP_{bank}\n"
                self.logs["si_cl0"] = "[ 0.000000] v2.16.0\n" * 3
                self.logs["si_cl1"] = "*** Booting Zephyr OS build v4.4.0 ***\n" * 3

        def _capture(self, port, start, complete, deadline):
            return complete(self.logs[port][start:])

        def login_primary(self, start):
            assert self.logs["ap"][start:].startswith("apollo-qvp login:")

        def run_cmd(self, port, cmd, timeout):
            return "running"

    mgr = Console()
    if bad:
        with pytest.raises(AssertionError):
            case._reboot(mgr, [0, 1, 0], "fw.cap", 5, interrupt=True)
        if bad == "late":
            assert mgr.writes == [b"reboot\n"]
    else:
        case._reboot(mgr, [0, 1, 0], "fw.cap", 5, interrupt=True)
        assert mgr.writes == [b"reboot\n", b" ", b"reset\n"]
