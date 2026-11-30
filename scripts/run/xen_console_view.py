# SPDX-License-Identifier: MIT
"""Show one Apollo Xen console from the multiplexed AP UART on stdin."""
import argparse
from collections import deque
import re
import shutil
import sys
import termios
import threading
import unicodedata

if __package__:
    from .xen_console_input import PIO_MANAGER, SERIAL_OWNER, STOPPING, Uart
else:
    from xen_console_input import PIO_MANAGER, SERIAL_OWNER, STOPPING, Uart


GUEST = re.compile(r"^(?:\(d(\d+)\) |\(XEN\) DOM(\d+): ?)")
RELAY = re.compile(r"^APOLLO_DOMC guest_console domid=(\d+) ")
TAG = re.compile(r"^APOLLO_(DOMC|DOMD|DOMU)\b")
INVENTORY = re.compile(r"^APOLLO_DOMC domain domid=(\d+) role=(domc|domd|domu)\b")
STARTED = re.compile(r"^APOLLO_DOMC started role=(domd|domu) domid=(\d+)\b")


def console_lines(lines, role, *, on_reset=None, strip_envelope=False):
    ids = {}
    controller = None
    # Boot banners can precede the role announcement. The raw UART keeps all lines.
    pending = deque(maxlen=128)

    def bind(dom_role, domid):
        if ids.get(dom_role) == domid:
            return
        for other_role in tuple(ids):
            if ids[other_role] == domid:
                del ids[other_role]
        ids[dom_role] = domid
        for _ in range(len(pending)):
            owner, saved = pending.popleft()
            if owner != domid:
                pending.append((owner, saved))
            elif dom_role == role:
                yield saved

    for line in lines:
        guest = GUEST.match(line)
        if not guest:
            if line.startswith(("U-Boot 20", "(XEN) Xen dom0less mode detected")):
                ids.clear()
                pending.clear()
                controller = None
                if on_reset:
                    on_reset()
            manager = PIO_MANAGER.match(line)
            selected = SERIAL_OWNER.match(line)
            if manager:
                controller = manager[1]
            elif not controller and selected and selected[1].startswith("DOM"):
                controller = selected[1][3:]
            if controller:
                yield from bind("domc", controller)
            if role == "xen" and line.startswith("(XEN)"):
                yield line
            continue

        domid = guest[1] or guest[2]
        payload = line[guest.end():]
        from_controller = domid == controller
        relay = RELAY.match(payload) if from_controller else None
        if relay:
            domid = relay[1]
            payload = payload[relay.end():]
        if domid not in ids.values():
            # Self-announcements help display early boot until DomC publishes inventory.
            tag = TAG.match(payload)
            if tag and tag[1].lower() not in ids:
                yield from bind(tag[1].lower(), domid)
            elif "domd" not in ids and payload.startswith(("Booting Linux on physical CPU ", "Linux version ")):
                yield from bind("domd", domid)

        if not relay and from_controller:
            inventory = INVENTORY.match(payload)
            started = STARTED.match(payload)
            stopping = STOPPING.match(payload)
            if on_reset and ((stopping and stopping[1] == role) or (started and started[1] == role)):
                on_reset()
            if inventory:
                yield from bind(inventory[2], inventory[1])
            elif started:
                yield from bind(started[1], started[2])

        if role == "domd" or strip_envelope:
            line = payload
        if ids.get(role) == domid:
            yield line
        elif domid not in ids.values():
            pending.append((domid, line))


PROMPTS = {
    "domc": re.compile(r"domc:~\$ ?"),
    "domd": re.compile(r"domd:[^\r\n]* # ?|> ?"),
    "domu": re.compile(r"domu:~\$ ?"),
}


class ShellTerminal:
    """Keep the last guest prompt and the local edit visible below asynchronous log records."""
    def __init__(self, role, output):
        self.role, self.output = role, output
        self.lock = threading.Lock()
        self.prompt = self.edit = ""
        self.cursor = 0
        self.escape = b""
        self.history = deque(maxlen=64)
        self.history_offset = 0

    def redraw(self):
        # Keep the editable line on one physical row, even in a narrow split.
        width = max(1, shutil.get_terminal_size().columns - 1)
        row = (self.prompt + self.edit).expandtabs()
        cursor = len((self.prompt + self.edit[:self.cursor]).expandtabs())
        cells = [0 if unicodedata.combining(c) else 1 + (unicodedata.east_asian_width(c) in "WF")
                 for c in row]
        start = end = cursor
        left = back = 0
        while start and left + cells[start - 1] <= width:
            start -= 1
            left += cells[start]
        while end < len(row) and left + back + cells[end] <= width:
            back += cells[end]
            end += 1
        visible = row[start:end]
        self.output.write("\r\x1b[2K" + visible + (f"\x1b[{back}D" if back else ""))
        self.output.flush()

    def reset(self):
        with self.lock:
            self.prompt = self.edit = ""
            self.cursor = self.history_offset = 0
            self.escape = b""
            self.history.clear()
            self.redraw()

    def receive(self, line):
        with self.lock:
            text = line.rstrip("\r\n")
            if PROMPTS[self.role].fullmatch(text):
                self.prompt = text.rstrip(" ") + " "
            else:
                self.output.write("\r\x1b[2K" + text + "\n")
            self.redraw()

    def key(self, key):
        with self.lock:
            if self.escape or key == b"\x1b":
                self.escape += key
                if self.escape in (b"\x1b", b"\x1b[", b"\x1bO"):
                    return
                if len(self.escape) < 16 and key in b"0123456789;":
                    return
                key, self.escape = self.escape, b""
            if key == b"\x04" and self.edit:
                self.edit = self.edit[:self.cursor] + self.edit[self.cursor + 1:]
                self.redraw()
                return
            if key in (b"\r", b"\n", b"\x03", b"\x04"):
                if key in (b"\x03", b"\x04") and self.role != "domd":
                    self.edit = ""
                    self.cursor = 0
                    self.redraw()
                    return
                if key in (b"\r", b"\n"):
                    data = self.edit.encode() + b"\r"
                    if self.edit:
                        self.history.append(self.edit)
                else:
                    data = key
                    self.output.write("^C" if key == b"\x03" else "^D")
                self.output.write("\n")
                self.output.flush()
                self.prompt = self.edit = ""
                self.cursor = self.history_offset = 0
                return data
            if key in (b"\x1b[A", b"\x1b[B"):
                delta = 1 if key.endswith(b"A") else -1
                self.history_offset = min(len(self.history), max(0, self.history_offset + delta))
                self.edit = self.history[-self.history_offset] if self.history_offset else ""
                self.cursor = len(self.edit)
            elif key == b"\x01":
                self.cursor = 0
            elif key == b"\x05":
                self.cursor = len(self.edit)
            elif key == b"\x1b[D":
                self.cursor = max(0, self.cursor - 1)
            elif key == b"\x1b[C":
                self.cursor = min(len(self.edit), self.cursor + 1)
            elif key in (b"\x7f", b"\b") and self.cursor:
                self.edit = self.edit[:self.cursor - 1] + self.edit[self.cursor:]
                self.cursor -= 1
            elif key == b"\x15":
                self.edit = self.edit[self.cursor:]
                self.cursor = 0
            else:
                char = key.decode()
                if len(char) != 1 or (not char.isprintable() and char != "\t"):
                    return
                self.edit = self.edit[:self.cursor] + char + self.edit[self.cursor:]
                self.cursor += 1
            self.redraw()


def keyboard(tty, role, uart, terminal):
    while char := tty.read(1):
        key = char.encode()
        data = terminal.key(key) if terminal else key
        if not data or (role == "xen" and not 32 <= data[0] <= 126):
            continue
        try:
            uart.submit(role, data)
        except (OSError, ValueError) as error:
            message = f"[{role} input] {error}"
            if terminal:
                terminal.receive(message)
            else:
                print(message, file=sys.stderr, flush=True)


def interactive_view(stream, role, directory):
    terminal = None if role == "xen" else ShellTerminal(role, sys.stdout)
    with open("/dev/tty", encoding="utf-8", newline="\n") as tty:
        fd = tty.fileno()
        saved = termios.tcgetattr(fd)
        mode = termios.tcgetattr(fd)
        mode[3] &= ~(termios.ICANON | termios.ECHO | termios.ISIG)
        mode[6][termios.VMIN], mode[6][termios.VTIME] = 1, 0
        try:
            termios.tcsetattr(fd, termios.TCSANOW, mode)
            threading.Thread(target=keyboard, args=(tty, role, Uart(directory), terminal), daemon=True).start()
            if terminal is None:
                sys.stdout.writelines(console_lines(stream, role))
            else:
                for line in console_lines(stream, role, on_reset=terminal.reset, strip_envelope=True):
                    terminal.receive(line)
        finally:
            termios.tcsetattr(fd, termios.TCSANOW, saved)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("xen", "domc", "domd", "domu"))
    parser.add_argument("--input-dir", help="QBox run directory containing the interactive primary UART FIFO")
    args = parser.parse_args()
    if args.input_dir:
        interactive_view(sys.stdin, args.role, args.input_dir)
    else:
        sys.stdout.writelines(console_lines(sys.stdin, args.role))
