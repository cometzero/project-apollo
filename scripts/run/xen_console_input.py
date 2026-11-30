# SPDX-License-Identifier: MIT
"""Route tmux pane input through the shared Xen serial console."""
import fcntl
import os
from pathlib import Path
import re
import stat
import time


SERIAL_OWNER = re.compile(r"^\(XEN\) \*\*\* Serial input to (Xen|DOM\d+) \(type 'CTRL-a'")
PIO_MANAGER = re.compile(r"^\(XEN\) d(\d+) manages PIO /soc/serial@301[cd]0000: .* \(permissions only\)")
CONTROL = re.compile(r"^\(d(\d+)\) APOLLO_DOMC (.*)")
INVENTORY = re.compile(r"domain domid=(\d+) role=(domc|domd|domu) unique=(\d+)\b")
STARTED = re.compile(r"started role=(domd|domu) domid=(\d+) unique=(\d+)\b")
STOPPING = re.compile(r"(?:quiesce_requested generation=\d+|shutdown_requested|stopped)"
                      r" role=(domd|domu) (?:domid=\d+ )?unique=(\d+)\b")
ACK = re.compile(r"console_input role=(domd|domu) unique=(\d+) rc=(-?\d+)\b")
LOCK_TIMEOUT = 8


class Uart:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.file_id = None
        self.offset = 0
        self.reset()

    def reset(self):
        self.controller = self.owner = self.ack = None
        self.pending_ack = None
        self.boot = False
        self.owner_at = 0
        self.domains = {}
        self.seen = set()

    def observe(self, line):
        if line.startswith(("U-Boot 20", "(XEN) Xen dom0less mode detected")):
            self.reset()
            self.boot = line.startswith("(XEN) Xen dom0less mode detected")
        manager = PIO_MANAGER.match(line)
        if not self.controller and manager:
            self.controller = manager[1]
        owner = SERIAL_OWNER.match(line)
        if owner:
            # On Apollo the first Xen input target at cold boot is the controller.
            if self.boot and not self.owner and not self.controller and owner[1].startswith("DOM"):
                self.controller = owner[1][3:]
            self.owner = owner[1]
            self.owner_at = self.offset
        ctl = CONTROL.match(line)
        if not ctl:
            return
        sender, message = ctl.groups()
        if sender != self.controller:
            return
        if message.startswith("platform_reset "):
            self.reset()
        inventory = INVENTORY.match(message)
        started = STARTED.match(message)
        stopping = STOPPING.match(message)
        ack = ACK.match(message)
        if inventory:
            domid, role, unique = inventory.groups()
            if role not in self.seen:
                self.domains[role] = (domid, unique, False)
                self.seen.add(role)
        elif started:
            role, domid, unique = started.groups()
            self.domains[role] = (domid, unique, True)
            self.seen.add(role)
        elif stopping:
            role, unique = stopping.groups()
            if role in self.domains and self.domains[role][1] == unique:
                del self.domains[role]
        elif ack:
            self.ack = (self.offset, *ack.groups())

    def refresh(self):
        # Consume only complete, newly appended records, including after rotation.
        with (self.directory / "qbox-primary-console.log").open("rb") as stream:
            info = os.fstat(stream.fileno())
            identity = (info.st_dev, info.st_ino)
            if identity != self.file_id or info.st_size < self.offset:
                self.reset()
                self.file_id, self.offset = identity, 0
            stream.seek(self.offset)
            for raw in stream:
                if not raw.endswith(b"\n"):
                    break
                self.offset += len(raw)
                self.observe(raw.decode("utf-8", errors="replace"))

    def owner_stamp(self):
        return f"{self.file_id}:{self.owner_at}"

    def wait(self, ready, description):
        deadline = time.monotonic() + 8
        while True:
            self.refresh()
            if ready():
                return
            if time.monotonic() >= deadline:
                raise ValueError(f"timed out waiting for {description}")
            time.sleep(.04)

    @staticmethod
    def send(fd, data):
        # Give the selected vPL011 time to drain its hardware-sized RX FIFO.
        for offset in range(0, len(data), 6):
            chunk = data[offset:offset + 6]
            if os.write(fd, chunk) != len(chunk):
                raise OSError("short UART FIFO write")
            time.sleep(.04)

    def select(self, fd, lock, target):
        if not self.owner or lock.read() == self.owner_stamp():
            raise ValueError("serial input owner is unconfirmed")
        visited = set()
        while self.owner != target:
            if self.owner is None or self.owner in visited:
                raise ValueError(f"Xen did not offer serial input to {target}")
            visited.add(self.owner)
            before = self.owner_stamp()
            # If this pane exits mid-switch, other panes must wait for its reply.
            lock.seek(0)
            lock.truncate()
            lock.write(before)
            lock.flush()
            self.send(fd, b"\x01" * 3)
            self.wait(lambda: self.owner_stamp() != before, "Xen serial selection")

    def submit(self, role, data):
        with (self.directory / "xen-console-input.lock").open("a+") as lock:
            deadline = time.monotonic() + LOCK_TIMEOUT
            while True:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise ValueError("another pane is using the serial console")
                    time.sleep(.04)
            lock.seek(0)
            self.refresh()
            guest = self.domains.get(role)
            if role != "xen" and not guest:
                raise ValueError(f"no live {role} in DomC inventory")
            pv = guest and guest[2]
            target = "Xen" if role == "xen" else "DOM" + (self.controller if pv else guest[0])
            fd = os.open(self.directory / "primary-uart-input.fifo", os.O_WRONLY | os.O_NONBLOCK)
            try:
                if not stat.S_ISFIFO(os.fstat(fd).st_mode):
                    raise ValueError("primary UART input is not a FIFO")
                self.select(fd, lock, target)
                if self.domains.get(role) != guest:
                    raise ValueError(f"{role} instance changed while selecting serial input")
                if not pv:
                    self.send(fd, data)
                    return
                for offset in range(0, len(data), 64):
                    if self.pending_ack and self.pending_ack[1:] == (role, guest[1]) and not self.acknowledged():
                        raise ValueError("the previous PV input is still unacknowledged")
                    self.pending_ack = (self.offset, role, guest[1])
                    hexbytes = data[offset:offset + 64].hex()
                    self.send(fd, f"console {role} {guest[1]} {hexbytes}\r".encode())
                    self.wait(self.acknowledged, "DomC console acknowledgement")
                    self.pending_ack = None
                    if self.ack[3] != "0":
                        raise ValueError(f"DomC refused {role} input (rc={self.ack[3]})")
            finally:
                os.close(fd)

    def acknowledged(self):
        return (self.pending_ack and self.ack and self.ack[0] > self.pending_ack[0]
                and self.ack[1:3] == self.pending_ack[1:])
