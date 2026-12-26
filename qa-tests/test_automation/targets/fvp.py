# SPDX-License-Identifier: MIT
"""Apollo Cfg2 FVP with private writable media and live UART sessions."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from types import SimpleNamespace

from scripts.run import runfvp_log_boot as boot
from .qbox.controller import LocalQBox
from .qbox.networking import AP_SHELL, QBoxNetworkManager
from .registry import DriverBundle, register_platform


ROLES = {"default": "ap", "tf-a": "secure", "rse": "rse",
         "scp": "si_cl0", "safety_island_c1": "si_cl1"}


class LiveConsole(boot.ConsoleCapture):
    def _reader(self):
        # Firmware prompts can lack a newline. Preserve them for fresh-slice matching.
        while chunk := os.read(self.proc.stdout.fileno(), 4096):
            self._file.buffer.write(chunk)
            self._file.flush()


class FvpManager(QBoxNetworkManager):
    def log_path(self, port):
        return self.log_dir / f"fvp-{self._domain(port)}.log"

    def _capture(self, domain, cursor, complete, deadline):
        if domain == "si_cl1":
            check = min(deadline, time.monotonic() + 10)
            rc, output = super()._capture(domain, cursor, complete, check)
            if rc != 124 or check == deadline:
                return rc, output
            # Zephyr sometimes prints the PFDI result without its next prompt.
            # Request a fresh prompt without repeating the operation.
            if output.startswith("pfdi ") and output.endswith("\n"):
                self._write(domain, b"\n", deadline)
        return super()._capture(domain, cursor, complete, deadline)

    def _write(self, domain, payload, deadline):
        console = self.consoles.get(domain)
        if not console or console.proc.poll() is not None:
            raise ConnectionError(f"FVP {domain} UART disconnected")
        if time.monotonic() >= deadline:
            raise TimeoutError(domain)
        # The FVP SCP UART drops the tail of bursts longer than its RX FIFO.
        if domain == "si_cl0" and len(payload) > 8:
            cursor = len(self.read_log(domain))
            while len(payload) > 8:
                chunk, payload = payload[:8], payload[8:]
                console.proc.stdin.write(chunk.decode())
                console.proc.stdin.flush()
                echo = chunk.lstrip(b"\x05").decode()
                rc, fresh = self._capture(domain, cursor,
                    lambda text: (0, text) if echo in text else None, deadline)
                if rc:
                    raise TimeoutError(f"SCP UART echo missing (rc={rc})")
                cursor += len(fresh)
        console.proc.stdin.write(payload.decode())
        console.proc.stdin.flush()


class LocalFvp(LocalQBox):
    def init(self):
        self.deploy_dir = self.build_dir / "tmp/deploy/images/apollo-fvp"
        base = "nexios-bsp-initramfs" if self.image == "bsp" else "nexios-image"
        self.conf = self.deploy_dir / f"{base}-apollo-fvp.fvpconf"
        self.model = boot.load_fvpconf(self.conf)
        if not shutil.which("telnet"):
            raise FileNotFoundError("telnet is required for FVP UART capture")
        self.rootfs = self.deploy_dir / f"{base}-apollo-fvp.wic"
        disk = self.model["parameters"]["ros.virtio_block0.image_path"]
        if not self.rootfs.samefile(disk):
            raise ValueError(f"FVP WIC does not match {self.rootfs}")
        if self.model["exe"] != "FVP_Zena_CSS_Cfg2":
            raise ValueError(f"Expected Cfg2 in {self.conf}")
        self.terminals = {boot.short_terminal_name(self.model["consoles"][role]): domain
                          for role, domain in ROLES.items()}
        if len(self.terminals) != len(ROLES):
            raise ValueError("Duplicate FVP terminal")
        errors = boot.runtime_configuration_errors(self.model)
        if errors:
            raise ValueError("; ".join(errors))
        self.manager.consoles = {}

    def start(self):
        if self.is_running():
            raise RuntimeError("FVP already running")
        self._generation += 1
        self.run_dir = self.output_root / f"run-{self._generation:04d}"
        self.run_dir.mkdir(mode=0o700, parents=True)
        self.ssh_port = self._select_ssh_port()
        self.manager.bind(self.run_dir, self.ssh_port, self.is_running)
        args = boot.enable_terminal_telnet_args(self.model)
        args.extend(boot.copy_writable_flash(self.model, self.run_dir))
        params = self.model["parameters"]
        self.media = {}
        for key, src in params.items():
            if key.endswith(".out_file"):
                args.extend(["--parameter", f"{key}={self.run_dir / Path(src).name}"])
        for key in (*boot.FVP_WRITABLE_DISK_PARAMETERS, "css.smb.rseil.rse.lcm_nvm.raw_image",
                    "css.smb.rseil.rse_flashloader.fnameWrite", "ros.flash_loader.fnameWrite"):
            path = self.run_dir / "writable-images" / Path(params[key]).name
            if (not path.is_file() or path.is_symlink() or path.stat().st_nlink != 1
                    or f"{key}={path}" not in args or path in self.media.values()):
                raise ValueError(f"Missing private image for {key}")
            self.media[key] = path
        args.extend(["--parameter", f"ros.virtio_net.hostbridge.userNetPorts={self.ssh_port}=22"])
        command = boot.build_runfvp_command(SimpleNamespace(
            runfvp_bin=self.workspace_root / "layers/meta-arm/scripts/runfvp",
            runfvp_verbose=False, fvpconf=self.conf, extra_fvp_args=[]), args)
        (self.run_dir / "launch-spec.json").write_text(json.dumps(command, indent=2))
        self.stdout = self.run_dir / "fvp_stdout.log"
        with self.stdout.open("w") as log:
            # UART discovery needs runfvp's port announcements before its buffer fills.
            self.process = subprocess.Popen(command, cwd=self.workspace_root, start_new_session=True,
                                            env={**os.environ, "PYTHONUNBUFFERED": "1"},
                                            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        self.manager.connect()

    def wait_ready(self, timeout_s=None):
        deadline = time.monotonic() + (timeout_s or self.config["boot_timeout"])
        consoles = self.manager.consoles
        while len(consoles) < len(ROLES):
            if not self.is_running() or time.monotonic() >= deadline:
                raise RuntimeError(f"FVP UART discovery failed, see {self.stdout}")
            for match in boot.PORT_RE.finditer(self.stdout.read_text(errors="replace")):
                term, port = match.groups()
                domain = self.terminals.get(term)
                if domain and domain not in consoles:
                    console = LiveConsole(term, int(port), self.manager.log_path(domain),
                                          {}, threading.Lock(), time.monotonic())
                    consoles[domain] = console
                    console.start()
            time.sleep(.1)
        prompt = (r"NEXIOS_BSP_INITRAMFS_READY|nexios-bsp#" if self.image == "bsp"
                  else AP_SHELL + r"|apollo-fvp login:")
        if not self.manager.wait_for_prompt_in_log("ap", prompt, max(.1, deadline - time.monotonic()), regex=True):
            raise RuntimeError(f"FVP AP boot failed, see {self.run_dir}")

    def stop(self):
        self.manager.disconnect()
        if self.process:
            boot.stop_process_group(self.process)
        for console in getattr(self.manager, "consoles", {}).values():
            console.stop()
        self.manager.consoles = {}
        if self.run_dir:
            (self.run_dir / "cleanup.json").write_text(json.dumps({"running": self.is_running()}))


@register_platform("fvp")
def make_fvp_bundle(platform_dict, cfg=None):
    manager = FvpManager(platform_dict, config=cfg)
    return DriverBundle(driver=LocalFvp(platform_dict, manager), manager=manager,
                        login_primary=lambda mgr, data: mgr.login_primary())
