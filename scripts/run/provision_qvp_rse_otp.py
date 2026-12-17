"""Validate the OTP produced by QBox running the v2.3 RSE firmware."""

import os
from pathlib import Path
import struct

OTP_SIZE = 0x10000
MILESTONES = (
    "[INF] Transitioning to DM LCS",
    "[INF] Transitioning to SE LCS",
    "[INF] BL2 image validated successfully",
    "[INF] BL2 image decrypted successfully",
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


def publish_otp(output: Path, candidate: Path, log: str) -> None:
    _require_blank(output)
    lines = iter(line.strip() for line in log.splitlines())
    for marker in MILESTONES:
        if marker not in lines:
            raise RuntimeError(f"QBox RSE did not confirm {marker}")
    if not is_provisioned_otp(candidate):
        raise RuntimeError("QBox produced an invalid RSE OTP")
    candidate.chmod(0o600)
    os.replace(candidate, output)
