# SPDX-License-Identifier: MIT
"""Compare per-case pytest evidence while retaining earlier failed attempts."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

MACHINES = ("apollo-fvp", "apollo-qvp")


def compare(directories):
    rows = defaultdict(lambda: defaultdict(list))
    runs = []
    images = set()
    baseline = False
    excluded = set()
    for index, directory in enumerate(directories, 1):
        result = json.loads((directory / "results.json").read_text())
        invocation = json.loads((directory / "invocation.json").read_text())
        name = invocation["platform"]
        machine = "apollo-qvp" if name == "qbox_apollo_qvp" else name
        if machine not in MACHINES:
            raise ValueError(f"Unknown platform: {name}")
        image = result.get("image") or invocation["image_override"]
        if image not in ("bsp", "product"):
            raise ValueError(f"Specify --image for run {directory}")
        images.add(image)
        runs.append(f"- [{index}. {machine} · {result['status']}]({(directory / 'report.html').resolve().as_uri()})")
        if index == 1:
            baseline = "--collect-only" in invocation.get("argv", [])
        for case in result["tests"]:
            key = case["nodeid"].removeprefix("qa-tests/")
            if baseline and index > 1 and key not in rows:
                excluded.add(key)
                continue
            row = rows[key]
            if case["status"] != "NOT_RUN":
                row[machine].append((case["status"], index, case["duration_s"]))
    if len(images) != 1:
        raise ValueError("Compare one image class at a time")
    counts = {machine: Counter() for machine in MACHINES}
    table = ["| Test | Apollo FVP | Apollo QVP |", "|---|---|---|"]
    for key, row in sorted(rows.items()):
        cells = [key.replace("|", "&#124;")]
        for machine in MACHINES:
            attempts = row[machine]
            counts[machine][attempts[-1][0] if attempts else "NOT_RUN"] += 1
            cells.append(" → ".join(f"{status} ({duration:.2f}s, #{run})"
                                     for status, run, duration in attempts) or "NOT_RUN")
        table.append("| " + " | ".join(cells) + " |")
    lines = [f"# Cfg2 Baremetal · {images.pop()}", "",
             "입력 순서대로 시도를 표시하고 마지막 판정을 집계합니다. "
             "수집 전용 결과는 목록에만 반영합니다. 시간은 pytest 설정과 정리를 포함합니다.", ""]
    for machine, totals in counts.items():
        lines.append(f"- {machine} " + ", ".join(f"{k} {v}" for k, v in sorted(totals.items())))
    if excluded:
        lines.append(f"\n첫 수집 목록 밖의 {len(excluded)}개 항목은 원본 보고서에만 표시합니다.")
    return "\n".join([*lines, "", *runs, "", *table, ""])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    print(compare(parser.parse_args().runs))
