#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Keep the host GPU endpoint alive while attached to the QVP console."""
import os
from pathlib import Path
import signal
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/validation"))
from apollo_validation.qbox_network import platform_network_server  # noqa: E402


if __name__ == "__main__":
    log = ROOT / "build/qbox-apollo-qvp/opencl/network.jsonl"
    with platform_network_server(log, opencl=True) as network:
        command = [ROOT / "run_qbox_yocto.sh", "--machine", "apollo-qvp",
                   "--validation-http-port", str(network.host_port), *sys.argv[1:]]
        status = subprocess.call(command)
        # tmux switch-client and --no-attach both return immediately.
        if (status == 0 and not {"--dry-run", "--headless", "--help", "-h"}.intersection(sys.argv)
                and (os.getenv("TMUX") or "--no-attach" in sys.argv)):
            print("Host GPU service running. Press Ctrl-C here to stop it.", flush=True)
            try:
                signal.pause()
            except KeyboardInterrupt:
                pass
        sys.exit(status)
