# SPDX-License-Identifier: MIT
import os
import shlex
import subprocess
from pathlib import Path

if not __debug__:
    raise RuntimeError("validation requires Python assertions")

out = Path(os.environ["OUT"])
obj = "libsystem.a.p/hw_ufs_ufs.c.o"
dst = str(out / "ufs.o")
src = Path(os.environ["SE"]) / "hw/ufs/ufs.c"
cmd = shlex.split((out / "ninja-paths").read_text().replace(obj, dst))
assert cmd[-1].endswith("/hw/ufs/ufs.c") and cmd[-3] == dst
cmd[-1] = str(src)
subprocess.run(cmd, check=True)
target = "libqemu-system-aarch64.so"
lines = Path("build.ninja").read_text().splitlines()
key = "build " + target + ": c_LINKER_RSP "
idx = next(i for i, x in enumerate(lines) if x.startswith(key))
inputs = lines[idx][len(key) :].split(" |")[0]
assert inputs.count(obj) == 1 and lines[idx + 1].startswith(" LINK_ARGS = ")
args = lines[idx + 1].split("LINK_ARGS = ")[1].replace("$$", "$")
rsp = out / "qemu.rsp"
lib = out / "lib"
lib.mkdir(exist_ok=True)
rsp.write_text(f"-o {lib / target} {inputs.replace(obj, dst)} {args}\n")
subprocess.run([cmd[0], "-m64", "@" + str(rsp)], check=True)
