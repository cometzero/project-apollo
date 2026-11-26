#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Exercise guest shutdown, signed reconstruction and I/O on the deployed Apollo Xen WIC."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import select
import signal
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.debug.agent_debug_common import process_tree
from scripts.run.qbox_validation.xen import ROLE_MASKS, boot_evidence, frontend_log, io_evidence, number, records

UART_IRQ = {"domd": 365, "domu": 364}
UART_MFNS = {"domd": (0x301D0, 0x301DF), "domu": (0x301C0, 0x301CF)}
SERIAL_OWNER = re.compile(r"\*\*\* Serial input to (Xen|DOM\d+) \(type ")
FATAL = re.compile(r"(?:APOLLO_DOMC lifecycle blocked|Kernel panic - not syncing|Panic on CPU)[^\n]*")
# Zephyr's pinned AArch64 SDK uses Picolibc's errno values.
DOMC_ESTALE = 133
FIRMWARE = {
    "qbox-rse.log": "Starting TF-M BL1_1",
    "qbox-safety-island-cl0.log": "[TPS6594] power-ready",
    "qbox-safety-island-cl1.log": "*** Booting Zephyr OS build",
    "qbox-secure-console.log": "NOTICE:  BL31: v",
    "qbox-primary-console.log": "U-Boot 20",
}
RESET_PRIMARY = ("APOLLO_DOMC platform_reset reason=operator recovery=1 phase=idle", "'R' pressed -> rebooting machine",
                 "U-Boot 20", "Apollo Xen EFI", "Xen dom0less mode detected")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def matching(text, marker, **expected):
    return [r for r in records(text, marker) if all(r.get(k) == str(v) for k, v in expected.items())]


def uart_cursor(path):
    return path.stat().st_size if path.is_file() else 0


def complete_lines(path, offset=0):
    """Only consider lines wholly within this byte interval and terminated by LF."""
    try:
        with path.open("rb") as log:
            if offset:
                log.seek(offset - 1)
                if log.read(1) != b"\n":
                    log.readline()
            data = log.read()
    except FileNotFoundError:
        return ""
    end = data.rfind(b"\n")
    return data[:end + 1].decode(errors="replace").replace("\r", "")


def verified_boot(text):
    info = boot_evidence(text)
    info["recovery_verified"] = bool(matching(text, "APOLLO_DOMC recovery ", verified=1, rc=0))
    if not info["recovery_verified"]:
        info["missing"].append("DomC signed recovery verification")
        info["passed"] = False
    return info


def reset_evidence(primary, qvp, cursors):
    ordered = []
    rest = primary
    fresh = ""
    for marker in RESET_PRIMARY:
        _, found, rest = rest.partition(marker)
        if not found:
            break
        ordered.append(marker)
        if marker == RESET_PRIMARY[2]:
            fresh = rest
    info = verified_boot(fresh)
    info["ordered_primary"] = ordered
    if len(ordered) != len(RESET_PRIMARY):
        info["missing"].append(RESET_PRIMARY[len(ordered)])
    firmware = {}
    for name, marker in FIRMWARE.items():
        seen = marker in complete_lines(qvp / name, cursors[name])
        firmware[name] = {"after_byte": cursors[name], "marker": marker, "observed": seen}
        if not seen:
            info["missing"].append(f"{name}: {marker}")
    info["firmware"] = firmware
    info["passed"] = not info["missing"]
    return info


class Launcher:
    """Retain pidfds for our launcher and its separately-sessioned QBox children."""
    def __init__(self, process):
        self.process = process
        self.handles = {}
        self.next_scan = 0

    def watch(self, force=False):
        if self.process.poll() is not None or (not force and time.monotonic() < self.next_scan):
            return
        self.next_scan = time.monotonic() + 2
        descendants, _ = process_tree(self.process.pid)
        for pid in descendants - self.handles.keys():
            try:
                self.handles[pid] = os.pidfd_open(pid)
            except ProcessLookupError:
                pass

    def stop(self):
        self.watch(force=True)
        try:
            if self.process.poll() is None:
                # The foreground launcher forwards SIGTERM to its runtime supervisor.
                self.process.terminate()
                try:
                    self.process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    self.watch(force=True)
            for fd in self.handles.values():
                if not select.select([fd], [], [], 0)[0]:
                    try:
                        signal.pidfd_send_signal(fd, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
            self.process.wait(timeout=5)
            pending = set(self.handles.values())
            deadline = time.monotonic() + 5
            while pending and time.monotonic() < deadline:
                done, _, _ = select.select(list(pending), [], [], max(0, deadline - time.monotonic()))
                pending.difference_update(done)
            require(not pending, "QBox descendants survived cleanup")
        finally:
            for fd in self.handles.values():
                os.close(fd)


class Console:
    def __init__(self, path, fifo, launcher, timeout, result):
        self.path = path
        self.fifo = fifo
        self.launcher = launcher
        self.timeout = timeout
        self.result = result

    def mark(self):
        return uart_cursor(self.path)

    def read(self, offset=0):
        return complete_lines(self.path, offset)

    def firmware_cursors(self):
        return {name: uart_cursor(self.path.parent / name) for name in FIRMWARE}

    def until(self, offset, check, label, timeout=None, poll_firmware=False):
        self.result["stage"] = label
        deadline = time.monotonic() + (timeout or self.timeout)
        last = None
        while True:
            self.launcher.watch()
            text = self.read(offset)
            if poll_firmware or text != last:
                if failure := FATAL.search(text):
                    raise RuntimeError(f"{label}: {failure.group()}")
                if check(text):
                    return text
                last = text
            status = self.launcher.process.poll()
            if status is not None:
                raise RuntimeError(f"{label}: launcher exited {status}")
            if time.monotonic() >= deadline:
                raise TimeoutError(f"timeout waiting for {label}")
            time.sleep(0.25)

    def send(self, data):
        # Pace input so the virtual PL011 can drain its 16-byte receive FIFO.
        print(f"> {data!r}", flush=True)
        for i in range(0, len(data), 6):
            chunk = data[i:i + 6]
            require(select.select([], [self.fifo], [], 3)[1], "management FIFO stalled")
            require(os.write(self.fifo, chunk) == len(chunk), "short management FIFO write")
            time.sleep(0.04)

    def command(self, line):
        start = self.mark()
        self.send(line.encode("ascii") + b"\r")
        return start

    def select(self, target):
        owners = SERIAL_OWNER.findall(self.read())
        require(owners, "missing Xen serial input owner")
        owner = owners[-1]
        visited = set()
        while owner != target:
            require(owner not in visited, f"serial console {target} unavailable, visited {sorted(visited)}")
            visited.add(owner)
            start = self.mark()
            self.send(b"\x01" * 3)
            reply = self.until(start, SERIAL_OWNER.search, "serial console selection")
            owner = SERIAL_OWNER.findall(reply)[-1]

    def status(self):
        start = self.command("status")
        reply = self.until(start, lambda text: matching(text, "APOLLO_DOMC command=status ", rc=0), "DomC status")
        domains = {}
        for row in records(reply, "APOLLO_DOMC domain "):
            state = number(row, "state")
            # Xen stable GETDOMSTATE returns DYING or DEAD for lingering references.
            if state >= 0 and state & 0xC:
                continue
            role = row.get("role")
            require(role in ROLE_MASKS and role not in domains, f"unexpected inventory row {row}")
            domains[role] = row
        return domains, records(reply, "APOLLO_DOMC vcpu ")


def topology(domains, vcpus, expected):
    require(set(domains) == set(expected), f"expected {sorted(expected)} roles, observed {sorted(domains)}")
    for key in ("domid", "unique", "cpupool"):
        values = [number(d, key) for d in domains.values()]
        minimum = 0 if key == "cpupool" else 1
        require(min(values) >= minimum and len(set(values)) == len(values), f"invalid {key}: {values}")
    for role, d in domains.items():
        masks = ROLE_MASKS[role]
        require(number(d, "state") == 1 and number(d, "online_vcpus") == len(masks), f"{role} offline: {d}")
        require(number(d, "pool_cpus") == sum(masks) and number(d, "caps") == (5 if role == "domc" else 0),
                f"{role} pool or capabilities: {d}")
        rows = [v for v in vcpus if v.get("domid") == d["domid"]]
        require(len(rows) == len(masks), f"{role} vCPU count: {rows}")
        for i, mask in enumerate(masks):
            row = next((v for v in rows if number(v, "vcpu") == i), {})
            require(number(row, "hard") == number(row, "effective") == mask and number(row, "online") == 1
                    and number(row, "pcpu") == mask.bit_length() - 1, f"{role} vCPU{i} placement: {row}")


def range_values(value, base):
    ranges = []
    for item in value.split(",") if value.strip() else []:
        parts = item.strip().split("-")
        require(1 <= len(parts) <= 2, f"malformed Xen range {item!r}")
        a, b = int(parts[0], base), int(parts[-1], base)
        require(0 <= a <= b, f"invalid Xen range {item!r}")
        if ranges and ranges[-1][1] + 1 == a:
            ranges[-1] = (ranges[-1][0], b)
        else:
            ranges.append((a, b))
    return ranges


def check_pio(dump, domains, dynamic):
    # Xen prints ranges in fragments. Remove interleaved guest records before reassembling them.
    text = re.sub(r"(?:\(d\d+\) |\(XEN\) (?:DOM\d+: |APOLLO_DOM[DCU] ))[^\n]*\n", "", dump)
    result = {}
    for role, d in domains.items():
        domid = number(d, "domid")
        section = re.search(rf"Rangesets belonging to domain {domid}:\s*(.*?)NODE affinity for domain {domid}:",
                            text, re.S)
        require(section, f"{role} domain {domid} missing from Xen rangeset dump")
        want_mem = (UART_MFNS["domu"][0], UART_MFNS["domd"][1]) if role == "domc" else UART_MFNS[role]
        want_irq = [(364, 365)] if role == "domc" else [(UART_IRQ[role], UART_IRQ[role])]
        if role in dynamic:
            # Arm bind_pt_irq authorizes the caller and routes the SPI. The boot DT also populated guest irq_caps.
            want_irq = []
        result[role] = {"domid": domid}
        for label, base, expected in (("I/O Memory", 16, [want_mem]), ("Interrupts", 10, want_irq)):
            row = re.search(rf"{label}\s*\{{([^}}]*)\}}", section[1])
            require(row, f"{role} missing {label} rangeset")
            observed = range_values(row[1], base)
            require(observed == expected, f"{role} domain {domid} {label}: {observed}, expected {expected}")
            result[role][label] = row[1].strip()
    return result


def pio_permissions(con, domains, dynamic):
    con.select("Xen")
    start = con.mark()
    con.send(b"q")
    dump = con.until(start, lambda t: "Notifying guest " in t, "Xen PIO rangesets")
    con.select("DOM" + domains["domc"]["domid"])
    return check_pio(dump, domains, dynamic)


def unchanged(before, after, roles):
    for role in roles:
        require(all(before[role].get(key) == after[role].get(key) for key in ("domid", "unique", "cpupool")),
                f"unexpected identity or pool change for surviving {role}")


def rt_while_driver_stopped(text, domid):
    guest = frontend_log(text, domid)
    windows = {number(w, "window"): w for w in matching(guest, "APOLLO_DOMU heartbeat ", domid=domid)
               if number(w, "window") > 0 and number(w, "samples") == 100
               and number(w, "max_jitter_ns") >= number(w, "p99_jitter_ns") >= 0 and number(w, "deadline_miss") >= 0}
    uart = {number(r, "seq"): r for r in records(guest, "APOLLO_DOMU uart2_loopback ")
            if number(r, "seq") >= 0 and number(r, "intid") == 364 and number(r, "bytes") == 8
            and number(r, "tx_irq") > 0 and number(r, "rx_irq") > 0}
    if len(windows) >= 2 and len(uart) >= 2:
        return {"windows": list(windows.values()), "uart2": list(uart.values())}
    return None


def fresh_io(text, domains, generation):
    backend, frontend = (number(domains[r], "domid") for r in ("domd", "domu"))
    # Only the current model's readiness can authorize front-end completions in this interval.
    lines = []
    driver = re.compile(rf"(?:\(XEN\) DOM{backend}: |\(d{backend}\) |APOLLO_DOMC guest_console domid={backend} )")
    for line in text.splitlines():
        if "APOLLO_DOMD backend-ready " in line and not matching(
                line, "APOLLO_DOMD backend-ready ", domid=backend, frontend=frontend, generation=generation):
            continue
        if "APOLLO_DOMD uart3-loopback " in line and not driver.search(line):
            continue
        lines.append(line)
    return io_evidence("\n".join(lines), backend, frontend)


def measure(con, role, operation, before, generation, result):
    old = before[role]
    ident = {"role": role, "domid": old["domid"], "unique": old["unique"]}
    event = {"role": role, "operation": operation, "old": old, "previous_generation": generation}
    result["events"].append(event)
    start = con.command(f"{operation} {role} {old['unique']}")
    part = con.until(start, lambda t: matching(t, "APOLLO_DOMC stopped ", **ident), f"{operation} {role}: stopped")
    reason = 1 if operation == "reboot" else 0
    require(matching(part, "APOLLO_DOMC quiesced ", generation=generation, fe=2, be=1), "missing three quiesce acknowledgements")
    require(matching(part, "APOLLO_DOMC shutdown_observed ", **ident, reason=reason), f"{role} shutdown reason")
    if role == "domu":
        drained = records(frontend_log(part, number(old, "domid")), "APOLLO_DOMU uart2_quiesced ")
        require(any(number(r, "intid") == 364 and number(r, "ier") == 0 and number(r, "mcr") >= 0
                    and not (number(r, "mcr") & 0x10) and number(r, "lsr") & 0x61 == 0x60
                    and number(r, "drained") >= 0 for r in drained), "DomU UART2 handoff")
        event["uart2_quiesced"] = drained
    event["shutdown_reason"] = reason
    survivors = set(before) - {role}
    if operation == "stop":
        off_start = con.mark()
        current, cpus = con.status()
        topology(current, cpus, survivors)
        unchanged(before, current, survivors)
        if role == "domd":
            u = number(current["domu"], "domid")
            text = con.until(off_start, lambda t: rt_while_driver_stopped(t, u), "DomU timer and UART2 while DomD is stopped")
            event["rt_while_domd_off"] = rt_while_driver_stopped(text, u)
        con.command(f"start {role}")

    completed = con.until(start, lambda t: matching(t, "APOLLO_DOMC lifecycle completed ", role=role),
                          f"{role}: reconstructed guest health")
    after, vcpus = con.status()
    topology(after, vcpus, ROLE_MASKS)
    unchanged(before, after, survivors)
    new = after[role]
    require(new["unique"] != old["unique"] and new["cpupool"] == old["cpupool"], f"{role} recovery identity or pool")
    ids = {"domid": new["domid"], "unique": new["unique"]}
    require(matching(completed, "APOLLO_DOMC lifecycle completed ", role=role, **ids), f"{role} health identity")
    generation += 1
    require(matching(completed, "APOLLO_DOMC device_model ", domd=after["domd"]["domid"],
                     domu=after["domu"]["domid"], generation=generation, rc=0), "new device-model binding")
    require(matching(completed, "APOLLO_DOMC recovered ", **ids, sve_bits=0), "signed aarch64 reconstruction")
    require(matching(completed, "APOLLO_DOMC uart_route ", role=role, domid=new["domid"], irq=UART_IRQ[role], rc=0),
            f"{role} physical UART route")
    marker = f"APOLLO_DOMC recovered domid={new['domid']} unique={new['unique']}"
    required = {"device_model", "virtio4_probe", "virtio2_probe", "virtio4_completion", "virtio2_completion",
                "uart3" if role == "domd" else "uart2"}

    def io_ready(text):
        _, found, current = text.partition(marker)
        if found:
            event["io"] = fresh_io(current, after, generation)
            return all(event["io"].get(name) for name in required)
        return False

    event.update(new=new, generation=generation, vcpus=vcpus, required_io=sorted(required))
    con.until(start, io_ready, f"{role}: fresh UART, grants, completions and IRQ at generation {generation}")
    replay = con.command(f"reboot {role} {old['unique']}")
    con.until(replay, lambda t: matching(t, "APOLLO_DOMC command=reboot ", rc=-DOMC_ESTALE), "stale identity rejection")
    current, cpus = con.status()
    topology(current, cpus, ROLE_MASKS)
    unchanged(after, current, after)
    event["stale_request_rejected"] = True
    print(f"{role} {operation}: {old['domid']} -> {new['domid']}, generation {generation}", flush=True)
    return after, generation


def boot(con, timeout, result):
    def evidence(text):
        result["boot"] = verified_boot(text)
        return result["boot"]["passed"]
    return con.until(0, evidence, "boot", timeout)


def exercise(con, args, result):
    initial = boot(con, args.boot_timeout, result)
    con.select("DOM" + result["boot"]["domains"]["domc"]["domain"]["domid"])
    domains, vcpus = con.status()
    topology(domains, vcpus, ROLE_MASKS)
    result["pio_initial"] = pio_permissions(con, domains, set())
    ready = matching(initial, "APOLLO_DOMD backend-ready ", domid=domains["domd"]["domid"],
                     frontend=domains["domu"]["domid"], rng=1, block_ro=1)
    require(ready and number(ready[-1], "generation") > 0, "initial backend generation")
    generation = number(ready[-1], "generation")
    for operation in ("stop", "reboot"):
        for role in args.roles:
            domains, generation = measure(con, role, operation, domains, generation, result)
    result["pio_after_recovery"] = pio_permissions(con, domains, set(args.roles))
    if args.platform_reset:
        cursors = con.firmware_cursors()
        start = con.command("platform-reboot")

        def reset_ready(text):
            result["platform_reset"] = reset_evidence(text, con.path.parent, cursors)
            return result["platform_reset"]["passed"]

        con.until(start, reset_ready, "RSE, SI, BL31, U-Boot, Xen and three guests after reset",
                  args.boot_timeout, poll_firmware=True)


def run(args, out, result):
    cmd = [str(ROOT / "run_qbox_yocto.sh"), "--xen", "--headless", "--foreground-runtime", "--multi-session",
           "--copy-disks", "--no-persistent-rse-state", "--keep-running-after-pass", "--timeout", "0",
           "--out-dir", str(out / "qvp")]
    fifo = out / "management.fifo"
    result.update(argv=cmd, launcher_log="launcher.log", console_log="qvp/qbox-primary-console.log")
    env = dict(os.environ, QBOX_RDASPEN_PRIMARY_UART_READ_FILE=str(fifo))
    with ExitStack() as resources:
        os.mkfifo(fifo, 0o600)
        resources.callback(fifo.unlink, missing_ok=True)
        fd = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        resources.callback(os.close, fd)
        log = resources.enter_context((out / "launcher.log").open("w"))
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        launcher = Launcher(proc)
        resources.callback(launcher.stop)
        result["launcher_pid"] = proc.pid
        con = Console(out / result["console_log"], fd, launcher, args.step_timeout, result)
        exercise(con, args, result)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out_dir", type=Path, help="fresh evidence directory")
    parser.add_argument("--roles", nargs="+", choices=tuple(UART_IRQ), default=list(UART_IRQ),
                        help="guest roles to exercise, default: both")
    parser.add_argument("--platform-reset", action="store_true", help="also reset this isolated platform and qualify its next boot")
    parser.add_argument("--boot-timeout", type=int, default=600, metavar="SECONDS")
    parser.add_argument("--step-timeout", type=int, default=180, metavar="SECONDS")
    args = parser.parse_args(argv)
    if min(args.boot_timeout, args.step_timeout) <= 0 or len(args.roles) != len(set(args.roles)):
        parser.error("timeouts must be positive and each role can be selected once")
    out = args.out_dir.resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        parser.error(str(exc))

    result = {"passed": False, "roles": args.roles, "platform_reset_requested": args.platform_reset,
              "stage": "launch", "events": []}
    def interrupt(_signum, _frame):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGTERM, interrupt)
    try:
        run(args, out, result)
        result.update(passed=True, stage="complete")
    except (Exception, KeyboardInterrupt) as exc:
        result["blocker"] = str(exc) or "interrupted"
        for name in ("qvp/result.json", "qvp/rd-aspen-result.json"):
            path = out / name
            if path.is_file():
                try:
                    details = json.loads(path.read_text())
                    result.setdefault("launcher_results", {})[name] = details.get("blocker")
                except (OSError, ValueError):
                    pass
    finally:
        signal.signal(signal.SIGTERM, previous)
        (out / "lifecycle.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"passed": result["passed"], "stage": result["stage"], "blocker": result.get("blocker"),
                      "result": str(out / "lifecycle.json")}), flush=True)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
