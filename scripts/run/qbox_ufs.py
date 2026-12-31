# SPDX-License-Identifier: MIT
"""Prepare Apollo UFS media without ever programming the Yocto RPMB seed."""
import os
from pathlib import Path
import shutil
import tempfile


def prepare_ufs(boot0, boot1, rpmb, output, state, slot, dry_run=False):
    if slot not in ("0", "1"):
        raise ValueError("UFS Boot LU must be 0 or 1")
    images = Path(output) / "input-images"
    backing = Path(state) / "ufs-rpmb.img"
    env = {"QBOX_APOLLO_UFS_BOOT_LUN": str(int(slot) + 1)}
    for index, source in enumerate((boot0, boot1)):
        if not Path(source).is_file():
            raise ValueError(f"missing UFS BootLU{index}: {source}")
        dest = images / f"ufs-boot{index}.img"
        if not dry_run:
            images.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
        env[f"QBOX_APOLLO_UFS_BOOT{index}"] = str(dest.absolute())

    # Keep the four virtio slots usable without sharing LU0 or LU3.
    env["QBOX_APOLLO_VIRTIO_DIR"] = str(images.absolute())
    if not dry_run:
        size = 16 * 1024 * 1024
        for index in range(4):
            path = images / f"virtio-blk{index}.raw"
            try:
                with path.open("xb") as disk:
                    disk.truncate(size)
            except FileExistsError:
                if (path.is_symlink() or not path.is_file()
                        or path.stat().st_nlink != 1 or path.stat().st_size != size):
                    raise ValueError(f"unsafe virtio backing: {path}")

    seed = Path(rpmb)
    # QEMU stores two banks with a 512-byte header and 1..128 units each.
    payload = seed.stat().st_size - 2 * 512 if seed.is_file() else 0
    units, remainder = divmod(payload, 2 * 128 * 1024)
    if remainder or not 1 <= units <= 128:
        raise ValueError(f"invalid Apollo UFS RPMB seed: {seed}")
    if not dry_run and not backing.exists():
        backing.parent.mkdir(parents=True, exist_ok=True)
        # Publish a complete 0600 file only if another launch didn't win.
        with tempfile.NamedTemporaryFile(dir=backing.parent) as tmp:
            with seed.open("rb") as src:
                shutil.copyfileobj(src, tmp)
            tmp.flush()
            try:
                os.link(tmp.name, backing)
            except FileExistsError:
                pass
    if backing.is_symlink() or backing.exists() and (
        not backing.is_file() or backing.samefile(seed)
        or backing.stat().st_size != seed.stat().st_size
        or backing.stat().st_mode & 0o077
    ):
        raise ValueError(f"refusing unsafe or incompatible RPMB state: {backing}")
    env["QBOX_APOLLO_UFS_RPMB"] = str(backing.absolute())
    return env


if __name__ == "__main__":
    import shlex
    import sys

    for name, value in prepare_ufs(*sys.argv[1:-1], dry_run=sys.argv[-1] == "1").items():
        print(f"export {name}={shlex.quote(value)}")
