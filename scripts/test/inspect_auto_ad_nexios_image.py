#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Check the Arm v2.3 EFI disk layout and the systemd-boot root device."""

import argparse
import json
from pathlib import Path
import subprocess


def read(*args):
    return subprocess.check_output(args, text=True)


def inspect(wic):
    table = json.loads(read("sfdisk", "--json", wic))["partitiontable"]
    esp, root = table["partitions"]
    sector = table["sectorsize"]
    if (table["label"] != "gpt" or esp["name"] != "ESP" or root["name"] != "rootfs"
            or esp["type"].upper() != "C12A7328-F81F-11D2-BA4B-00A0C93EC93B"
            or esp["start"] * sector != 1024**2 or esp["size"] * sector != 256 * 1024**2
            or root["start"] != esp["start"] + esp["size"]):
        raise ValueError("unexpected GPT partition layout")
    for part, label, fs in ((esp, "boot", "vfat"), (root, "root", "ext4")):
        data = read("blkid", "-p", "-O", str(part["start"] * sector), "-o", "export", wic)
        if not {f"LABEL={label}", f"TYPE={fs}"}.issubset(data.splitlines()):
            raise ValueError(f"expected {label} ({fs})")
    image = f"{wic}@@{esp['start'] * sector}"
    entry = read("mtype", "-i", image, "::/loader/entries/boot.conf")
    files = read("mdir", "-b", "-/", "-i", image, "::/").lower().splitlines()
    required = {"::/boot.scr", "::/efi/boot/bootaa64.efi", "::/image"}
    for line in entry.splitlines():
        if line.startswith("devicetree "):
            required.add("::" + line.split(maxsplit=1)[1].lower())
    if not required.issubset(files) or any(f.startswith("::/efi/linux/") for f in files):
        raise ValueError("unexpected ESP contents")
    options, = [line.split()[1:] for line in entry.lower().splitlines() if line.startswith("options ")]
    if ("linux /Image" not in entry.splitlines()
            or [o for o in options if o.startswith("root=")] != ["root=partuuid=" + root["uuid"].lower()]):
        raise ValueError("boot entry does not select Image and the GPT root partition")
    return {"result": "PASS", "partitiontable": table, "entry": entry, "files": files}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wic", required=True, type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    try:
        result = inspect(args.wic)
    except (KeyError, ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"FAIL: {error}\n")
    if args.json:
        args.json.write_text(json.dumps(result, indent=2) + "\n")
    print("PASS: GPT, ESP, ext4 rootfs, systemd-boot entry")
