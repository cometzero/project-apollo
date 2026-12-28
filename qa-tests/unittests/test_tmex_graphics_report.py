# SPDX-License-Identifier: MIT
"""Run with VK-GL-CTS scripts/log on PYTHONPATH."""

import csv
import io
import sys

import pytest

from tools.tmex import graphics_report


pytest.importorskip("log_parser", reason="requires the matching VK-GL-CTS scripts/log")

CASE = """#beginTestCaseResult dEQP-VK.info.device
<TestCaseResult><Result StatusCode="Pass">ok, done</Result></TestCaseResult>
#endTestCaseResult
"""
SESSION = f"#beginSession\n{CASE}#endSession\n"


@pytest.mark.parametrize("text,statuses", [
    (SESSION, ["Pass"]),
    (SESSION + SESSION.replace("Pass", "NotSupported"), ["Pass", "NotSupported"]),
    (SESSION.replace("#endSession", ""), ["Pass", "INCOMPLETE"]),
    (SESSION.split("#endTestCaseResult")[0], ["INCOMPLETE"]),
    (SESSION.replace(CASE, ""), ["NOT_RUN"]),
    (SESSION + "#beginSession\n#endSession\n", ["Pass", "NOT_RUN"]),
    (SESSION.replace("#beginSession", ""), ["ERROR", "ERROR"]),
    ("#endTestCaseResult\n", ["ERROR"]),
    ("#beginSession\n#beginTestCaseResult a\n#terminateTestCaseResult Timeout\n#endSession\n", ["Timeout"]),
])
def test_export_complete_and_interrupted_sessions(text, statuses, tmp_path, monkeypatch, capsys):
    log = tmp_path / "test.qpa"
    log.write_text(text)
    monkeypatch.setattr(sys, "argv", ["graphics_report.py", str(log)])
    assert graphics_report.main() == int(statuses != ["Pass"])
    rows = list(csv.DictReader(io.StringIO(capsys.readouterr().out)))
    assert [row["status"] for row in rows] == statuses
    if "Pass" in statuses:
        assert rows[0]["case"] == "dEQP-VK.info.device"
        assert rows[0]["details"] == "ok, done"
