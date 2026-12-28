# SPDX-License-Identifier: MIT
import pytest

from .test_runtime_cases import Manager, load_case

case = load_case("si_cl0/safety/test_r82ae_records.py")


def test_secondary_record_needs_a_specific_cli_rejection(monkeypatch):
    response = ("R82AE CL1 core 1 node 4 pfg_record 5 has no runtime PFG control (PFGF=0x0)\n"
                "parse_cli_params failed\nCONSOLE ERROR: E_PARAM")
    manager = Manager([(1, response), (1, response.replace("record 5", "record 4"))])
    case.test_r82ae_unsupported_injection(manager, monkeypatch, 4, 5, "ce")
    with pytest.raises(AssertionError):
        case.test_r82ae_unsupported_injection(manager, monkeypatch, 4, 5, "ce")


@pytest.mark.parametrize("field,invalid", [
    ("ERI", "FHI"), ("0x81", "0xa1"), ("complex=1", "complex=0"),
    ("record_id=4", "record_id=5"), ("0x60100012", "0x60300012"),
    ("0x60100012", "0x20100012"),
])
def test_shared_record_requires_new_ueu_and_cluster_eri(monkeypatch, field, invalid):
    response = ("[FMU] ERI fault received: Device: 0x25, Node 0x81, SM 0x10\n"
                "R82AE fault: cluster_id=1 core_id=0 base=0x28820000 complex=1\n"
                "R82AE fault: node_id=4 record_id=4 status=0x60100012\n")
    manager = Manager([(0, response), (0, response.replace(field, invalid))])
    case.test_r82ae_uncorrected(manager, monkeypatch, 4, "ueu", 1)
    with pytest.raises(AssertionError):
        case.test_r82ae_uncorrected(manager, monkeypatch, 4, "ueu", 1)
