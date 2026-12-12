# SPDX-FileCopyrightText: <text>Copyright 2026 Arm Limited and/or its
# affiliates <open-source-office@arm.com></text>
#
# SPDX-License-Identifier: MIT

"""Check BL2 discovery and APU programming in the current QBox RSE log."""
import pytest

from scripts.run.qbox_apollo_runtime import RELEASE_BL1_MAIN, RELEASE_NCI_BANKS

pytestmark = [pytest.mark.domain("rse"), pytest.mark.category("boot"), pytest.mark.image("any")]

APU_NAMES = {"SYSCTRL": "Sysctrl", "Peripheral Block": "Peripheral", "SMD": "SMD"}
UNEXPECTED_NI710AE_ERRORS = (
    "[ERR] BL2: NCI discovery program failed",
    "[ERR] [NI710AE]",
    "APU subfeature not found",
    "Invalid child node type",
    "Invalid subfeature type",
    "Child pointer out of NCI range",
    "Subfeature entry out of NCI range",
    "Subfeature offset out of NCI range",
)


@pytest.fixture
def rse_log_text(platform_base_obj):
    mgr = platform_base_obj.mgr
    text = mgr.read_log(mgr.get_port("rse"))
    if "Starting TF-M BL1_1" in text and RELEASE_BL1_MAIN not in text:
        pytest.skip("Legacy BL1_1 firmware does not emit v2.3 NI710AE discovery logs")
    assert "[NI710AE]" in text, "rse: missing NI710AE discovery log"
    return " ".join(text.split())


def _check_bank(text, bank, offset=0):
    messages = [f"[NI710AE] Starting NI710AE element: {bank}",
                f"[NI710AE] Starting NCI discovery: {bank}"]
    if bank in APU_NAMES:
        messages.append(f"NCI {APU_NAMES[bank]} APU programming successful")
    messages.append(f"[NI710AE] NCI discovery programming successful: {bank}")
    for message in messages:
        start = text.find(message, offset)
        assert start >= 0, f"rse: missing or out-of-order log: {message}"
        offset = start + len(message)
    return offset


def test_ni710_nci_discovery_sequence(rse_log_text):
    offset = 0
    for bank in RELEASE_NCI_BANKS:
        offset = _check_bank(rse_log_text, bank, offset)


@pytest.mark.parametrize("bank", RELEASE_NCI_BANKS)
def test_ni710_nci_instance_logs(rse_log_text, bank):
    _check_bank(rse_log_text, bank)


def test_ni710_no_unexpected_errors(rse_log_text):
    for message in UNEXPECTED_NI710AE_ERRORS:
        assert message not in rse_log_text, f"rse: NI710AE failure: {message}"
