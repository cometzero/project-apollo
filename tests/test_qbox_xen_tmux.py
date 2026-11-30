# SPDX-License-Identifier: MIT
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import pytest


LAUNCHER = Path(__file__).resolve().parents[1] / "scripts/run/run_qbox_apollo_fvp_full_tmux.sh"


@pytest.mark.skipif(not shutil.which("tmux"), reason="tmux is required")
@pytest.mark.parametrize("layout,inputs", [("fvp-like", True), ("tiled", True), ("fvp-like", False)])
def test_xen_window_owns_ap_uart_and_guest_output(tmp_path, layout, inputs):
    # Emit console data through the normal supervisor without starting QBox.
    python = tmp_path / "python"
    python.write_text("""#!/bin/sh
case "$1" in
    */run_qbox_apollo_fvp_full.py)
        printf '%s\\n' '(XEN) XEN_SAMPLE' '(d1) APOLLO_DOMC DOMC_SAMPLE' \\
            '(d2) APOLLO_DOMD DOMD_SAMPLE' '(d3) APOLLO_DOMU DOMU_SAMPLE' \\
            >> "$OUT_DIR/qbox-primary-console.log"
        exit 0 ;;
esac
exec python3 "$@"
""")
    python.chmod(0o755)
    with tempfile.TemporaryDirectory() as socket_dir:
        env = dict(os.environ, TMUX_TMPDIR=socket_dir, OUT_DIR=str(tmp_path / "out"),
                   PYTHON=str(python), COLUMNS="100", LINES="30", TMUX_BIN="tmux",
                   TMUX_UART_INPUT_FIFOS=str(int(inputs)))
        env.pop("TMUX", None)

        def tmux(*args):
            return subprocess.check_output(["tmux", *args], env=env, text=True, timeout=10)

        tmux("-f", "/dev/null", "new-session", "-d", "-s", "anchor")
        try:
            subprocess.run([LAUNCHER, "--session", "test-xen", "--tmux-layout", layout,
                            "--multi-session", "--no-attach", "--", "--xen-domains"],
                           check=True, capture_output=True, env=env, timeout=20)
            assert tmux("list-windows", "-t", "test-xen", "-F", "#{window_name}").splitlines() == [
                "qbox", "xen"]
            assert tmux("display-message", "-p", "-t", "test-xen",
                        "#{window_name}:#{pane_title}").strip() == "xen:primary_compute | AP UART (DomD)"
            board = tmux("list-panes", "-t", "test-xen:qbox", "-F", "#{pane_title}").splitlines()
            assert "rse" in board and not any("primary" in title for title in board)
            rows = tmux("list-panes", "-t", "test-xen:xen", "-F", "#{pane_title}\t#{pane_id}")
            panes = dict(row.split("\t") for row in rows.splitlines())
            roles = ["xen", "domc", "domd", "domu"]
            assert panes.keys() == {"primary_compute | AP UART (DomD)", "xen", "domc", "domu"}
            for role in roles:
                pane = panes["primary_compute | AP UART (DomD)" if role == "domd" else role]
                start = tmux("display-message", "-p", "-t", pane, "#{pane_start_command}")
                assert ("--input-dir" in start) == inputs
                deadline = time.monotonic() + 5
                while True:
                    output = tmux("capture-pane", "-p", "-t", pane)
                    if f"{role.upper()}_SAMPLE" in output or time.monotonic() > deadline:
                        break
                    time.sleep(0.05)
                assert [r for r in roles if f"{r.upper()}_SAMPLE" in output] == [role], output
        finally:
            tmux("kill-server")
