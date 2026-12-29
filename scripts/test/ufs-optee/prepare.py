# SPDX-License-Identifier: MIT
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("validation requires Python assertions")

out = Path(os.environ["OUT"])
deploy = out / "deploy"
base = Path(os.environ["D"])
test = Path(os.environ["TD"])
sandbox = out / "sandbox"
original = Path(os.environ["R"]) / "build/tmp"
name = "nexios-image-apollo-qvp.qboxconf"
config = json.loads((base / name).read_text())
tmp = sandbox / "tmp"
deploy.mkdir()
tmp.mkdir(parents=True)
(tmp / "work").symlink_to(original / "work")
usr = Path(config["provider"]["bindir"]).resolve(strict=True).parent
assert usr.parent.name == "qbox-apollo-qvp-native"
private = tmp / usr.relative_to(original)
shutil.copytree(usr, private, symlinks=True)
lib = "libqemu-system-aarch64.so"
assert not (usr / "lib" / lib).exists()
shutil.copy2(out / "lib" / lib, private / "lib" / lib)
for field, value in config["provider"].items():
    config["provider"][field] = value.replace(str(usr), str(private))
config["sysroot"]["components_dir"] = str(tmp / "sysroots-components")
config["images"]["si_cl1_symbols"] = "zephyr-demos-cl1.elf"
for entry, path in config["images"].items():
    if not path or Path(path).name != path or path == "..":
        raise ValueError(f"Expected a deployment filename for {entry}")
    src = base / path
    if (
        entry
        in [
            "kernel",
            "ap_flash",
            "rse_flash",
            "rse_otp",
            "rse_rom",
            "provisioning_bundle",
            "dtb",
            "si0_ramfw",
            "si_cl1",
            "si_cl1_symbols",
        ]
        and (test / path).exists()
    ):
        src = test / path
    if entry == "ufs_rpmb":
        assert src.stat().st_size == 1049600 and not any(src.read_bytes())
    dst = deploy / path
    if dst.is_symlink() or dst.exists():
        raise FileExistsError(dst)
    if entry in ["rootfs_wic", "ufs_rpmb"]:
        subprocess.run(
            ["cp", "--reflink=auto", "--sparse=always", src, dst], check=True
        )
        dst.chmod(0o600)
    else:
        dst.symlink_to(src)
    assert dst.is_file(), dst
(deploy / name).write_text(json.dumps(config, indent=2))
wic = deploy / config["images"]["rootfs_wic"]
if "--final" in sys.argv:
    for entry in [
        "kernel",
        "ap_flash",
        "rse_flash",
        "rse_otp",
        "rse_rom",
        "provisioning_bundle",
        "dtb",
    ]:
        assert (deploy / config["images"][entry]).resolve().is_relative_to(test), entry
    assert (test / "ap-flash-image.img").read_bytes() != (
        base / "ap-flash-image.img"
    ).read_bytes()
    assert (test / "Image").read_bytes() != (base / "Image").read_bytes()
    assert "signature 1" in subprocess.check_output(
        ["sbverify", "--list", test / "Image"], text=True
    )
    for k in ("Image", "Image.unsigned"):
        vol = str(wic) + "@@1048576"
        subprocess.run(["mcopy", "-o", "-i", vol, test / k, "::/" + k], check=True)
        assert (
            subprocess.check_output(["mcopy", "-i", vol, "::/" + k, "-"])
            == (test / k).read_bytes()
        )
    print(
        "Test ESP matches signed kernel and unsigned companion. Firmware selection verified."
    )
