"""Provision a private Apollo Cfg2 OTP with the v2.3 RSE firmware."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import time


OTP_SIZE = 0x10000
MODEL = "FVP_Zena_CSS_Cfg2"
RELEASE = "11.32.zena_public+5"
SE = b"Transitioning to SE LCS"
VALIDATED = b"BL2 image validated successfully"
DECRYPTED = b"BL2 image decrypted successfully"
TERMINALS = (
    "css.smb.smd.terminal_uart",
    "css.smb.si.terminal_uart_si_cluster0",
    "css.smb.si.terminal_uart_si_cluster1",
    "css.ap_periph.terminal_ns_uart0",
    "css.ap_periph.terminal_sec_uart",
    "ros.terminal_0",
    "ros.terminal_1",
)


def is_provisioned_otp(path: Path) -> bool:
    """Check the v2.3 Cfg2 TCI lifecycle words and BL1 main hash field."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size != OTP_SIZE:
        return False
    image = path.read_bytes()
    if len(image) != OTP_SIZE:
        return False
    tp, cm1, cm2, dm = struct.unpack_from("<4I", image, 0xE0)
    offset, size = struct.unpack_from("<HH", image, 0x100)
    return (
        tp == 0xFFFF and bool(cm1 and cm2 and dm)
        and offset >= 0x120 and size >= 12 + 48 and offset + size <= OTP_SIZE
        and any(image[offset + 12 : offset + 12 + 48])
    )


def _require_blank(path: Path) -> None:
    if not path.is_symlink():
        if not path.exists():
            return
        if path.is_file() and path.stat().st_size in (0, OTP_SIZE) and not any(path.read_bytes()):
            return
    raise RuntimeError(f"refusing to replace existing nonblank or invalid OTP: {path}")


def provision_otp(
    output: Path, rom: Path, flash: Path, bundle: Path, *,
    fvp: Path | None = None, timeout: int = 120,
) -> None:
    """Publish a provisioned OTP into a caller-owned, exclusive instance path."""
    _require_blank(output)
    selected = fvp or os.environ.get("FVP_CSS_ZENA_CFG2") or shutil.which(MODEL)
    if not selected:
        raise RuntimeError(f"set FVP_CSS_ZENA_CFG2 to the installed {RELEASE} Cfg2 model")
    model = Path(selected).resolve()
    plugin = model.parent.parent / "plugins/Crypto.so"
    if not plugin.is_file():
        plugin = model.parent / "Crypto.so"
    if model.name != MODEL or not os.access(model, os.X_OK) or not plugin.is_file():
        raise RuntimeError(f"Cfg2 executable or matching Crypto.so unavailable at {model}")
    if not all(p.is_file() and p.stat().st_size for p in (rom, flash, bundle)):
        raise RuntimeError("provisioning requires the matching RSE ROM, flash and signed bundle")
    if timeout <= 0:
        raise RuntimeError("provisioning timeout must be positive")
    deadline = time.monotonic() + timeout
    try:
        with tempfile.TemporaryDirectory(prefix=".rse-otp-", dir=output.parent) as tmp:
            work = Path(tmp).resolve()
            # The model opens TCP UART listeners even with start_telnet disabled.
            isolated = ["unshare", "--user", "--net", "--", str(model)]
            # The FVP embeds host Python; QBox's Yocto libraries can shadow it.
            model_env = os.environ.copy()
            model_env.pop("LD_LIBRARY_PATH", None)
            version = subprocess.run(
                [*isolated, "--version"], capture_output=True, stdin=subprocess.DEVNULL,
                timeout=min(15, timeout), cwd=work, env=model_env,
            )
            if version.returncode:
                raise RuntimeError(f"cannot start the {RELEASE} model in a private network namespace")
            if RELEASE.encode() not in version.stdout + version.stderr:
                raise RuntimeError(f"install the {RELEASE} Cfg2 model for v2.3 OTP provisioning")
            candidate = work / "otp.img"
            candidate.touch(mode=0o600)
            # FVP flash writeback must never reach the deployed flash or session media.
            shutil.copyfile(flash, work / "flash.img")
            parameters = [
                *(f"{name}.start_telnet=0" for name in TERMINALS),
                "ros.virtio_net.enabled=0",
                "css.smb.rseil.DISABLE_GATING=1", "css.smb.rseil.VMADDRWIDTH=18",
                "css.smb.rseil.RESET_SYNDROME_INIT_VAL=0x80000000",
                "css.smb.hold_rse_cpu_in_reset=1",
                "css.smb.rseil.rse.sys_ctrl_regs.DMA_BOOT_EN_REG_RESET=1",
                f"css.smb.rseil.rse.rom.raw_image={rom.resolve()}",
                "css.smb.rseil.rse_flashloader.fname=flash.img",
                "css.smb.rseil.rse.lcm_nvm.raw_image=otp.img",
                "css.smb.rseil.rse.lcm_nvm.use_image_file=1",
                "css.smb.rseil.rse.lcm_nvm.read_from_file=1",
                "css.smb.smd.rse_pl011_uart.out_file=rse.log",
                f"css.smb.smd.rse_pl011_uart.shutdown_tag={DECRYPTED.decode()}",
            ]
            command = [*isolated, "--plugin", str(plugin), "--timelimit", str(timeout)]
            for value in parameters:
                command.extend(["-C", value])
            command.extend(["--data", f"css.smb.rseil.rse.sram1={bundle.resolve()}@0x20000"])
            result = subprocess.run(
                command, cwd=work, env=model_env, timeout=max(0, deadline - time.monotonic()), umask=0o077,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            if result.returncode:
                raise RuntimeError(f"Cfg2 provisioning exited with code {result.returncode}")
            uart = (work / "rse.log").read_bytes().splitlines()
            milestones = iter(line.strip() for line in uart)
            for marker in (SE, VALIDATED, DECRYPTED):
                if b"[INF] " + marker not in milestones:
                    raise RuntimeError(f"RSE did not confirm {marker.decode()}")
            if not is_provisioned_otp(candidate):
                raise RuntimeError("Cfg2 did not produce a valid provisioned 64 KiB OTP")
            _require_blank(output)
            candidate.chmod(0o600)
            candidate.replace(output)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Cfg2 OTP provisioning timed out") from exc
    except OSError as exc:
        raise RuntimeError(f"cannot provision Cfg2 OTP: {exc}") from exc
