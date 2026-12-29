# SPDX-License-Identifier: MIT
"""Match fresh FFH interrupts and rasdaemon rows to Arm CPER records."""

from collections import Counter
import re
import struct
import time


def parse_cper(output):
    events = {}
    for event, message in re.findall(r"\{(\d+)\}\[Hardware Error\](.*)", output):
        events.setdefault(event, []).append(message)
    return {event: "\n".join(lines) for event, lines in events.items()}


def ras_snapshot(manager, *, cpu=False, after=None):
    """Read the IRQ counter and a row cursor, or rows since that cursor."""
    if cpu:
        irq, device = 89, "ffa00000"
        table, columns = "arm_event", "mpidr,affinity,error_info,length(context_info)"
    else:
        irq, device = 90, "181000"
        table, columns = "non_standard_event", "hex(sec_type),severity,hex(error)"
    query = (f"SELECT coalesce(max(id),0) FROM {table}" if after is None else
             f"SELECT {columns} FROM {table} WHERE id>{after} ORDER BY id")
    # A CE burst can still be committing rows while Linux has acknowledged every IRQ.
    command = (f"grep -F {device}.ras-ffh /proc/interrupts && "
               "sqlite3 -readonly -cmd '.timeout 30000' "
               f'/var/lib/rasdaemon/ras-mc_event.db "{query}"')
    output = manager.run_cmd("ap", command, 120)
    counts = re.findall(rf":\s+((?:\d+\s+){{4}})GICv3\s+{irq}\s+Edge\s+{device}\.ras-ffh\b", output)
    assert len(counts) == 1, output
    total = sum(map(int, counts[0].split()))
    if after is None:
        cursor = re.findall(r"(?m)^([0-9]+)$", output)
        assert len(cursor) == 1, output
        return total, int(cursor[0])
    return total, [line.split("|") for line in output.splitlines() if "|" in line]


def fresh_ras_rows(manager, before, count, *, cpu=False):
    irq, cursor = before
    deadline = time.monotonic() + 120
    while True:
        current, rows = ras_snapshot(manager, cpu=cpu, after=cursor)
        delta = current - irq
        if delta == len(rows) == count:
            return rows
        assert 0 <= delta <= count and len(rows) <= count and time.monotonic() < deadline, (
            f"expected {count} events, FFH IRQ delta {delta}, rasdaemon rows {rows}")
        time.sleep(1)


def node_event(row):
    """Decode the single DEN0085 error syndrome emitted by the Cfg2 SCP."""
    guid, severity, payload = row
    assert guid == "D5D432BF27B4254084958A9E5D4030E4", row
    data = bytes.fromhex(payload)
    revision, component, entries, offset = struct.unpack_from("<IB3xIH", data)
    assert (revision, entries) == (1, 1) and 80 <= offset <= len(data) - 56, row
    index, status = struct.unpack_from("<I20xQ", data, offset)
    return component, index, severity.lower(), status


def check_cpu_events(output, rows):
    events = parse_cper(output)
    assert len(events) == len(rows) == 14, (events.keys(), len(rows))
    expected = []
    for record in events.values():
        assert "Hardware error from ffa00000.ras-ffh" in record, record
        fields = []
        for label in ("(MPIDR)", "error affinity level", "error_info"):
            values = set(re.findall(re.escape(label) + r": (0x[\da-fA-F]+|\d+)\b", record))
            assert len(values) == 1, record
            fields.append(int(values.pop(), 0))
        expected.append(tuple(fields))
    assert all(int(row[3]) > 0 for row in rows), rows
    assert Counter(tuple(map(int, row[:3])) for row in rows) == Counter(expected), (rows, expected)
