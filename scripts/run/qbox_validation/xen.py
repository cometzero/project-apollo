# SPDX-License-Identifier: MIT
"""Boot evidence for the four-core QVP split into DomC, DomD and DomU."""
import re


BLOCK_CRC32 = "cc7c46e9"
REQUIRED = (
    "Xen dom0less mode detected",
    "Brought up 4 CPUs",
    "APOLLO_DOMC inventory domains=3",
    "APOLLO_DOMC heartbeat domid=",
    "APOLLO_DOMD ready cpus=2 online=0-1 xen=1 evtchn=1 privcmd=1 gntdev=1 qemu=xenpvh",
    "APOLLO_DOMD uart3-loopback",
    "APOLLO_DOMU uart2_loopback",
    "APOLLO_DOMU heartbeat domid=",
    "APOLLO_DOMD backend-ready domid=",
    "APOLLO_DOMU virtio_complete id=4 ",
    "APOLLO_DOMU virtio_complete id=2 ",
)
# Wait for the last field before the child terminates the serial stream.
CHILD_PASS_MARKERS = (*REQUIRED, f"bytes=512 crc32={BLOCK_CRC32}")
ROLE_MASKS = {"domc": (1,), "domd": (2, 4), "domu": (8,)}


def number(row, key):
    try:
        return int(row[key], 0)
    except (ValueError, KeyError):
        return -1


def records(console, marker):
    return [dict(re.findall(r"(\w+)=([\w-]+)", line.split(marker, 1)[1]))
            for line in console.splitlines() if marker in line]


def xen_console_prefix(line):
    return re.search(r"\(d(\d+)\) ", line) or re.search(r"\(XEN\) DOM(\d+): ", line)


def frontend_log(console, domid):
    lines = []
    for line in console.splitlines():
        if "APOLLO_DOMU " not in line:
            continue
        owner = re.search(r"APOLLO_DOMC guest_console domid=(\d+) ", line) or xen_console_prefix(line)
        if owner and int(owner[1]) == domid:
            lines.append(line)
    return "\n".join(lines)


def io_evidence(console, backend, frontend):
    result = {}
    guest = frontend_log(console, frontend)
    starts = records(console, "APOLLO_DOMD backend-ready ")
    generations = {number(row, "generation") for row in starts
                   if number(row, "domid") == backend and number(row, "frontend") == frontend
                   and number(row, "rng") == 1 and number(row, "block_ro") == 1
                   and number(row, "generation") > 0}
    completions = []
    attached = False
    result["device_model"] = False
    for line in guest.splitlines():
        if "APOLLO_DOMU virtio_attach " in line:
            row, = records(line, "APOLLO_DOMU virtio_attach ")
            attached = (number(row, "peer") == backend and number(row, "generation") in generations
                        and number(row, "rc") == 0)
            result["device_model"] |= attached
        elif "APOLLO_DOMU virtio_quiesced " in line:
            attached = False
        elif attached:
            completions.extend(records(line, "APOLLO_DOMU virtio_complete "))
    result["uart3"] = any(
        number(row, "ipa") == 0x34010000 and number(row, "linux_irq") > 0
        and number(row, "irq_after") > number(row, "irq_before") >= 0 and number(row, "bytes") == 16
        for row in records(console, "APOLLO_DOMD uart3-loopback "))
    result["uart2"] = any(
        number(row, "intid") == 364 and number(row, "bytes") == 8
        and number(row, "rx_irq") > 0 and number(row, "tx_irq") > 0
        for row in records(guest, "APOLLO_DOMU uart2_loopback "))
    for device, ipa, irq, length in ((4, 0x02000000, 33, 32), (2, 0x02000200, 34, 512)):
        result[f"virtio{device}_probe"] = any(
            number(row, "id") == device and number(row, "peer") == backend
            and number(row, "ipa") == ipa and number(row, "intid") == irq
            and number(row, "features_hi") >= 0 and number(row, "features_hi") & 3 == 3
            and (device == 4 or number(row, "features_lo") >= 0 and number(row, "features_lo") & 32)
            for row in records(guest, "APOLLO_DOMU virtio_probe "))
        result[f"virtio{device}_completion"] = any(
            number(row, "id") == device and number(row, "bytes") == length
            and min(number(row, k) for k in ("requests", "irq_count", "used")) > 0
            and re.fullmatch(r"[0-9a-fA-F]{8}", row.get("crc32", ""))
            and (device == 4 or row["crc32"].lower() == BLOCK_CRC32)
            for row in completions)
    return result


def pv_drop_count(console, domid, unique, controller):
    if unique is None or unique <= 0 or controller is None:
        return None
    counts = []
    for line in console.splitlines():
        header, separator, _ = line.partition(" health=")
        if not separator or "APOLLO_DOMC guest_console " in header:
            continue
        owner = xen_console_prefix(header)
        if not owner or int(owner[1]) != controller:
            continue
        for row in records(header, "APOLLO_DOMC lifecycle "):
            if (row.get("role") != "domu" or number(row, "unique") != unique
                    or number(row, "domid" if "domid" in row else "id") != domid
                    or ("present" in row and number(row, "present") != 1)):
                continue
            health, = records(line, " health=")
            if (number(health, "domid") == domid and number(health, "window") > 0
                    and number(health, "pv_dropped") >= 0):
                counts.append(number(health, "pv_dropped"))
    return max(counts, default=None)


def rt_evidence(console, domid, unique=None, controller=None):
    guest = frontend_log(console, domid)
    ready = next((r for r in records(guest, "APOLLO_DOMU ready ") if number(r, "domid") == domid), {})
    prefix = f"APOLLO_DOMC guest_console domid={domid} APOLLO_DOMU ready domid={domid} "
    forwarded = any(prefix in line and (owner := xen_console_prefix(line))
                    and int(owner[1]) == controller for line in guest.splitlines())
    windows = {}
    for row in records(guest, "APOLLO_DOMU heartbeat "):
        sequence = number(row, "window")
        if (number(row, "domid") == domid and sequence > 0 and number(row, "samples") == 100
                and number(row, "max_jitter_ns") >= number(row, "p99_jitter_ns") >= 0
                and number(row, "deadline_miss") >= 0):
            windows[sequence] = row
    return {
        "counter_hz": number(ready, "counter_hz"), "period_ms": number(ready, "period_ms"),
        "console_transport": ready.get("console"), "ready_forwarded_by_domc": forwarded,
        "pv_dropped": pv_drop_count(console, domid, unique, controller),
        "windows": len(windows), "samples": sum(number(w, "samples") for w in windows.values()),
        "missing_windows_through_last": max(windows, default=0) - len(windows),
        "max_window_p99_jitter_ns": max((number(w, "p99_jitter_ns") for w in windows.values()), default=None),
        "max_jitter_ns": max((number(w, "max_jitter_ns") for w in windows.values()), default=None),
        "deadline_misses": sum(number(w, "deadline_miss") for w in windows.values()) if windows else None,
    }


def boot_evidence(console):
    missing = [marker for marker in REQUIRED if marker not in console]
    inventory = records(console, "APOLLO_DOMC inventory ")
    if not inventory or number(inventory[-1], "domains") != len(ROLE_MASKS):
        missing.append("three domains in Xen inventory")
    domains = {}
    vcpus = {}
    for line in console.splitlines():
        if "APOLLO_DOMC domain domid=" in line:
            fields = dict(re.findall(r"(\w+)=([\w-]+)", line))
            if fields.get("role") in ROLE_MASKS:
                domains[fields["role"]] = fields
        elif "APOLLO_DOMC vcpu domid=" in line:
            fields = dict(re.findall(r"(\w+)=([\w-]+)", line))
            vcpus[number(fields, "domid"), number(fields, "vcpu")] = fields
    observed = {}
    for role, masks in ROLE_MASKS.items():
        domain = domains.get(role, {})
        domid = number(domain, "domid")
        rows = [vcpus.get((domid, index), {}) for index in range(len(masks))]
        observed[role] = {"domain": domain, "vcpus": rows}
        if (domid <= 0 or number(domain, "unique") <= 0 or number(domain, "cpupool") < 0
                or number(domain, "pool_cpus") != sum(masks)
                or number(domain, "caps") != (5 if role == "domc" else 0)):
            missing.append(f"{role} pool or capabilities")
        for index, (row, mask) in enumerate(zip(rows, masks)):
            if any(number(row, key) != mask for key in ("hard", "effective")):
                missing.append(f"{role} vCPU{index} affinity")
            if number(row, "pcpu") != mask.bit_length() - 1:
                missing.append(f"{role} vCPU{index} pCPU placement")
        if role == "domd":
            identity = rf"APOLLO_DOMD xenstore-ready domid={domid}\b"
        else:
            identity = rf"APOLLO_{role.upper()} ready domid={domid}\b"
        if not re.search(identity, console):
            missing.append(f"{role} guest identity")
    for field in ("domid", "unique", "cpupool"):
        if len({number(domain, field) for domain in domains.values()}) != len(ROLE_MASKS):
            missing.append(f"three distinct {field} values")
    io = io_evidence(console, number(domains.get("domd", {}), "domid"),
                     number(domains.get("domu", {}), "domid"))
    missing.extend(name for name, passed in io.items() if not passed)
    domu = domains.get("domu", {})
    rt = rt_evidence(console, number(domu, "domid"), number(domu, "unique"),
                     number(domains.get("domc", {}), "domid"))
    if rt["counter_hz"] != 125_000_000 or rt["period_ms"] != 20 or not rt["windows"]:
        missing.append("DomU 125 MHz counter, 20 ms period and 100-sample window")
    transport = rt["console_transport"]
    if transport is not None and transport != ("pv-ring" if rt["ready_forwarded_by_domc"] else "consoleio"):
        missing.append("DomU reported console transport and serial source")
    if transport == "pv-ring" and rt["pv_dropped"] != 0:
        missing.append("DomU PV console XenStore report with pv_dropped=0")
    return {"passed": not missing, "missing": missing, "domains": observed, "io": io, "rt": rt}
