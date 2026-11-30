# SPDX-License-Identifier: MIT
from scripts.run.xen_console_view import console_lines


def test_demultiplex_cold_boot_and_recreated_guests():
    lines = [
        "U-Boot firmware",
        "(XEN) *** Serial input to DOM9 (type 'CTRL-a' three times to switch input)",
        "(d9) *** Booting Zephyr OS",
        "(d9) APOLLO_DOMC domain domid=12 role=domu unique=123",
        "(d12) *** Booting Zephyr OS",
        "(XEN) DOM6: Booting Linux on physical CPU 0",
        "(XEN) DOM6: earlycon: pl11",
        "(d9) APOLLO_DOMC started role=domd domid=20 unique=456",
        "(d9) APOLLO_DOMC guest_console domid=20 driver ready",
        "(d9) APOLLO_DOMC guest_console domid=32 Booting new guest",
        "(d9) APOLLO_DOMC started role=domu domid=32 unique=789",
        "(d9) APOLLO_DOMC guest_console domid=32 APOLLO_DOMU ready domid=32",
        "(d9) APOLLO_DOMC guest_console domid=32 heartbeat",
        "(d9) APOLLO_DOMC command=reboot domu 123 rc=0",
        "(XEN) d20v0 Unhandled SMC/HVC",
        "(XEN) Xen dom0less mode detected",
        "(d9) Reused ID in a fresh boot",
        "(d9) APOLLO_DOMU ready domid=9",
    ]
    for role, indexes in {
        "xen": [1, 14, 15],
        "domc": [2, 3, 7, 10, 13],
        "domu": [4, 9, 11, 12, 16, 17],
    }.items():
        assert list(console_lines(lines, role)) == [lines[i] for i in indexes]
    assert list(console_lines(lines, "domd")) == [
        "Booting Linux on physical CPU 0", "earlycon: pl11", "driver ready"]


def test_unidentified_guest_output_is_bounded():
    unknown = [f"(d6) banner {i}" for i in range(1000)]
    ready = "(d6) APOLLO_DOMC ready domid=6"
    result = list(console_lines([*unknown, ready], "domc"))
    assert result == [*unknown[-128:], ready]


def test_xen_keyhandler_version_banner_preserves_guest_console_routes(tmp_path):
    from scripts.run.xen_console_input import Uart

    transcript = [
        "(XEN) Xen dom0less mode detected",
        "(XEN) *** Serial input to DOM7 (type 'CTRL-a' three times to switch input)",
        "(d7) APOLLO_DOMC domain domid=7 role=domc unique=123",
        "(d7) APOLLO_DOMC started role=domd domid=8 unique=456 previous=0",
        "(XEN) *** Serial input to Xen (type 'CTRL-a' three times to switch input)",
        "(XEN) 'h' pressed -> showing installed handlers",
        "(XEN) Xen version 4.21.0",
        "(XEN)  key 'v' (ascii '76') => print version",
        "(XEN) Xen version 4.21.0",
        "(d7) APOLLO_DOMC guest_console domid=8 Linux reply",
    ]
    log = tmp_path / "qbox-primary-console.log"
    log.write_text("\n".join(transcript) + "\n")
    uart = Uart(tmp_path)
    uart.refresh()
    assert (uart.controller, uart.owner) == ("7", "Xen")
    assert uart.domains == {"domc": ("7", "123", False), "domd": ("8", "456", True)}
    assert list(console_lines(transcript, "domd")) == ["Linux reply"]
    with log.open("a") as stream:
        stream.write("(XEN) Xen dom0less mode detected\n")
    uart.refresh()
    assert (uart.domains, uart.controller, uart.owner) == ({}, None, None)


def test_guest_cannot_claim_another_console_after_binding():
    transcript = [
        "(XEN) d7 manages PIO /soc/serial@301c0000: 0x301c0000 IRQ 364 (permissions only)",
        "(d7) APOLLO_DOMC domain domid=5 role=domd unique=123",
        "(d7) APOLLO_DOMC domain domid=8 role=domu unique=456",
        "(d7) APOLLO_DOMD mentioned in control console",
        "(d8) APOLLO_DOMD lookalike",
        "(d8) APOLLO_DOMC guest_console domid=5 lookalike",
        "(d8) APOLLO_DOMC started role=domd domid=8 unique=456",
        "(XEN) DOM5: driver console",
        "(d7) APOLLO_DOMC guest_console domid=5 forwarded driver console",
    ]
    assert list(console_lines(transcript, "domd")) == ["driver console", "forwarded driver console"]
    assert list(console_lines(transcript, "domu")) == transcript[4:7]


def test_route_each_input_to_confirmed_owner_and_pv_instance(tmp_path, monkeypatch):
    import fcntl
    import os
    import threading

    import pytest
    from scripts.run.xen_console_input import Uart

    log = tmp_path / "qbox-primary-console.log"
    fifo = tmp_path / "primary-uart-input.fifo"
    os.mkfifo(fifo)

    def record(line):
        with log.open("a") as stream:
            stream.write(line + "\n")

    def owner(value):
        record(f"(XEN) *** Serial input to {value} (type 'CTRL-a' three times to switch input)")

    record("(XEN) Xen version 4.21.0")
    record("(XEN) d7 manages PIO /soc/serial@301c0000: 0x301c0000 IRQ 364 (permissions only)")
    record("(d7) APOLLO_DOMC role domid=7 control=1 hardware=0 xenstore=1")
    record("(d7) APOLLO_DOMC domain domid=7 role=domc unique=123")
    record("(d7) APOLLO_DOMC domain domid=8 role=domd unique=1234")
    record("(d7) APOLLO_DOMC domain domid=9 role=domu unique=12345")
    uart = Uart(tmp_path)
    with fifo.open("r+b", buffering=0) as reader:
        with pytest.raises(ValueError, match="unconfirmed"):
            uart.submit("domu", b"help\r")
        owner("DOM7")
        record("(d9) APOLLO_DOMC role domid=9 control=1 hardware=0 xenstore=1")
        record("(d9) APOLLO_DOMC started role=domd domid=42 unique=123 previous=0")
        uart.submit("domc", b"status\r")
        assert reader.read(7) == b"status\r"
        destinations = iter(("DOM8", "DOM9", "Xen", "DOM7"))
        writes = []

        def simulate(fd, data):
            writes.append(data)
            if data == b"\x01" * 3:
                owner(next(destinations))
            if data.startswith(b"console "):
                record("(d7) APOLLO_DOMC console_input role=domu unique=333 rc=0")

        monkeypatch.setattr(uart, "send", simulate)
        uart.submit("domd", b"uname\r")
        uart.submit("domu", b"help\r")
        uart.submit("xen", b"h")
        assert writes == [b"\x01" * 3, b"uname\r", b"\x01" * 3, b"help\r", b"\x01" * 3, b"h"]

        record("(d7) APOLLO_DOMC quiesce_requested generation=1 role=domu unique=12345")
        record("(d7) APOLLO_DOMC domain domid=9 role=domu unique=12345")
        with pytest.raises(ValueError, match="no live domu"):
            uart.submit("domu", b"stale\r")
        record("(d7) APOLLO_DOMC started role=domu domid=15 unique=333 previous=12345")
        record("(d7) APOLLO_DOMC domain domid=15 role=domu unique=333")
        uart.submit("domu", b"status\r")
        assert writes[-2:] == [b"\x01" * 3, b"console domu 333 7374617475730d\r"]

        with (tmp_path / "xen-console-input.lock").open("a+") as busy:
            fcntl.flock(busy, fcntl.LOCK_EX)
            monkeypatch.setattr("scripts.run.xen_console_input.LOCK_TIMEOUT", 0)
            with pytest.raises(ValueError, match="another pane"):
                uart.submit("domc", b"status\r")
            monkeypatch.setattr("scripts.run.xen_console_input.LOCK_TIMEOUT", 2)
            release = threading.Timer(.08, fcntl.flock, args=(busy, fcntl.LOCK_UN))
            release.start()
            try:
                uart.submit("domc", b"help\r")
            finally:
                release.join()
            assert writes[-1] == b"help\r"
        record("U-Boot 2026.01 starting again")
        with pytest.raises(ValueError, match="no live domc"):
            uart.submit("domc", b"status\r")


def test_unconfirmed_switch_cannot_send_to_previous_owner(tmp_path, monkeypatch):
    import os

    import pytest
    from scripts.run.xen_console_input import Uart

    (tmp_path / "qbox-primary-console.log").write_text(
        "(XEN) *** Serial input to DOM9 (type 'CTRL-a' three times to switch input)\n")
    fifo = tmp_path / "primary-uart-input.fifo"
    os.mkfifo(fifo)
    uart = Uart(tmp_path)

    def timeout(*args):
        raise ValueError("no acknowledgement")

    monkeypatch.setattr(uart, "wait", timeout)
    with fifo.open("r+b", buffering=0) as reader:
        with pytest.raises(ValueError, match="no acknowledgement"):
            uart.submit("xen", b"h")
        with pytest.raises(ValueError, match="unconfirmed"):
            Uart(tmp_path).submit("xen", b"h")
        os.set_blocking(reader.fileno(), False)
        assert reader.read(10) == b"\x01" * 3


def test_pv_ack_timeout_does_not_duplicate_input(tmp_path, monkeypatch):
    import os

    import pytest
    from scripts.run.xen_console_input import Uart

    (tmp_path / "qbox-primary-console.log").write_text(
        "(XEN) Xen dom0less mode detected\n"
        "(XEN) *** Serial input to DOM4 (type 'CTRL-a' three times to switch input)\n"
        "(d4) APOLLO_DOMC started role=domu domid=12 unique=456 previous=0\n")
    fifo = tmp_path / "primary-uart-input.fifo"
    os.mkfifo(fifo)
    uart = Uart(tmp_path)

    def timeout(*args):
        raise ValueError("no acknowledgement")

    monkeypatch.setattr(uart, "wait", timeout)
    with fifo.open("r+b", buffering=0) as reader:
        with pytest.raises(ValueError, match="no acknowledgement"):
            uart.submit("domu", b"help\r")
        with pytest.raises(ValueError, match="still unacknowledged"):
            uart.submit("domu", b"help\r")
        os.set_blocking(reader.fileno(), False)
        assert reader.read(100) == b"console domu 456 68656c700d\r"


def test_real_prompts_redraw_with_edit_and_wait_for_guest_on_enter():
    import io
    from scripts.run.xen_console_view import ShellTerminal

    for role, prompt in [("domd", "domd:/home/root #"), ("domc", "domc:~$ "), ("domu", "domu:~$ ")]:
        output = io.StringIO()
        terminal = ShellTerminal(role, output)
        terminal.receive("booting\n")
        assert not terminal.prompt
        terminal.receive(prompt + "\r\n")
        command = b'echo "$HOME" | wc -c'
        for ch in command:
            terminal.key(bytes([ch]))
        terminal.receive("heartbeat counters\n")
        assert output.getvalue().endswith(prompt.rstrip() + " " + command.decode())
        assert terminal.key(b"\n") == command + b"\r"
        terminal.receive("7\n")
        assert not terminal.prompt
        terminal.receive(prompt + "\n")
        assert terminal.key(b"\r") == b"\r"
        assert not terminal.prompt


def test_linux_continuation_prompt_and_control_keys():
    import io
    from scripts.run.xen_console_view import ShellTerminal

    terminal = ShellTerminal("domd", io.StringIO())
    terminal.receive(">\n")
    terminal.key(b"a")
    terminal.key(b"c")
    for byte in b"\x1b[Db":
        terminal.key(bytes([byte]))
    assert terminal.key(b"\n") == b"abc\r"
    terminal.receive(">\n")
    assert terminal.key(b"\x03") == b"\x03"
    terminal.receive("domd:/ #\n")
    assert terminal.key(b"\x04") == b"\x04"


def test_linux_command_preserves_utf8_paths_and_tabs():
    import io
    from scripts.run.xen_console_view import ShellTerminal

    terminal = ShellTerminal("domd", io.StringIO())
    command = 'ls\t"한글"'
    for char in command:
        terminal.key(char.encode())
    assert terminal.key(b"\n") == command.encode() + b"\r"


def test_restored_shell_prompt_cleared_on_lifecycle_and_firmware_reset():
    import io
    from scripts.run.xen_console_view import ShellTerminal

    terminal = ShellTerminal("domu", io.StringIO())
    records = iter([
        "(XEN) Xen dom0less mode detected\n",
        "(XEN) *** Serial input to DOM1 (type 'CTRL-a' three times to switch input)\n",
        "(d1) APOLLO_DOMC started role=domu domid=12 unique=456\n",
        "(d1) APOLLO_DOMC guest_console domid=12 domu:~$ \n",
        "(d1) APOLLO_DOMC guest_console domid=12 periodic output\n",
        "(d1) APOLLO_DOMC stopped role=domu domid=12 unique=456\n",
        "U-Boot 2026.01\n",
    ])
    lines = console_lines(records, "domu", on_reset=terminal.reset, strip_envelope=True)
    terminal.receive(next(lines))
    terminal.key(b"x")
    terminal.receive(next(lines))
    assert terminal.output.getvalue().endswith("domu:~$ x")
    assert list(lines) == []
    assert (terminal.prompt, terminal.edit) == ("", "")
