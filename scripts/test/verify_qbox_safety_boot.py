# SPDX-License-Identifier: MIT
"""Run explicitly with pytest. Each case boots a private QVP twice."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zlib

import pytest

from scripts.run import qbox_apollo_runtime as runtime

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "build/tmp/deploy/images/apollo-qvp"
CONF = DEPLOY / "nexios-image-apollo-qvp.qboxconf"
REGULAR = "FWU: System booting in Regular State"
CHECK = "performing ATU cfg check"
READY = "PFDI service ready (4 CPUs)"


def failure_pc(elf, cluster):
    function = "soc_prep_hook" if cluster else "arm_main"
    code = subprocess.check_output(
        ["aarch64-linux-gnu-objdump", f"--disassemble={function}", elf], text=True
    )
    if cluster:
        assert "<crc32_ieee>" in code
        instruction = r"14000000\s+b\s+\1\s"
    else:
        assert "<platform_init_hook>" in code
        instruction = r"d4200020\s+brk\s+#0x1\b"
    pc, = re.findall(r"^\s*([0-9a-f]+):\s+" + instruction, code, re.M)
    return "0x" + pc


def fault_overlay(case, out):
    conf = json.loads(CONF.read_text())
    board = Path(conf["provider"]["data_dir"]) / conf["config"]
    lua = f"dofile({json.dumps(str(board))})\nplatform.si_cl0_scr.trace = true\n"
    if case == "atu":
        # Only the CL0 check's last cluster utility read sees an unmapped ATU.
        lua += """
platform.host_si_atu.translation_socket.priority = 10
platform.si_test_atu = {
    moduletype = "rse_atu", trace = true,
    translation_socket = {address = 0xc17ffffc, size = 4, priority = 0,
        relative_addresses = false, bind = "&si_cl0_router.initiator_socket"},
    initiator_socket = {bind = "&system_router.target_socket"},
    log_level = 0,
}
"""
        pc = None
    else:
        cluster = int(case == "crc1")
        name = "zephyr-demos-cl1" if cluster else "si0_ramfw"
        elf = DEPLOY / f"{name}.elf"
        pc = failure_pc(elf, cluster)
        # Trace the failure block without stopping the guest at its first instruction.
        trace = f"-d exec -dfilter {pc}+1 -D {out / 'failure-pc.log'}"
        lua += f"platform.si_cl{cluster}_qemu_inst.qemu_args = {json.dumps(trace)}\n"
        if case == "scr":
            lua += "platform.si_cl0_scr.cl0_config_0 = 0x01201716\n"
        else:
            image = (DEPLOY / f"{name}.bin").read_bytes()
            crc = int.from_bytes(image[-4:], "little")
            # Zephyr excludes 48 bytes of padding before the appended word.
            end = -52 if cluster else -4
            assert crc and crc == zlib.crc32(image[:end])
            symbols = subprocess.check_output(["nm", elf], text=True)
            addr, = re.findall(r"^([0-9a-f]+) \w image_crc_placeholder$", symbols, re.M)
            base = 0x140000000 if cluster else 0x120000000
            assert int(addr, 16) == base + len(image) - 4
            # QEMU RAM mappings need page alignment. Keep the prefix intact,
            # present a zero CRC only on the SI side, and leave RSE RAM intact.
            offset = (len(image) - 4) & ~4095
            prefix = out / "prefix.bin"
            prefix.write_bytes(image[offset:-4])
            lua += f"""
platform.si_cl{cluster}_sram.target_socket.priority = 10
platform.si_test_crc = {{
    moduletype = "gs_memory", dmi_allow = false, init_mem = true,
    load = {{bin_file = {json.dumps(str(prefix))}, offset = 0}},
    target_socket = {{address = {base + offset:#x}, size = 4096, priority = 0,
        bind = "&si_cl{cluster}_router.initiator_socket"}},
    log_level = 0,
}}
"""
    (out / "fault.lua").write_text(lua)
    return pc


def boot(out, recovery):
    fault = out / "fault"
    run = out / "recovery" if recovery else fault
    args = [
        ROOT / "run_qbox_yocto.sh", "--machine", "apollo-qvp", "--qboxconf", CONF,
        "--multi-session", "--headless", "--foreground-runtime", "--exit-after-pass",
        "--uboot-only", "--timeout", "300", "--no-vmcu", "--copy-disks",
        "--out-dir", run, "--rse-state-dir", out / "state",
    ]
    if recovery:
        disks = fault / "input-images"
        args += ["--ap-flash", fault / "writable-images/ap-flash-image.img",
                 "--rootfs", disks / "nexios-image-apollo-qvp.wic",
                 "--efi-capsule-disk", disks / "efi-capsule-update-disk-image-apollo-qvp.img"]
    else:
        args += ["--conf", out / "fault.lua", "--rootfs", DEPLOY / "nexios-image-apollo-qvp.wic"]
    with (out / f"{run.name}.log").open("wb") as log:
        rc = subprocess.call(args, cwd=ROOT, env=dict(os.environ, IMAGE_BASENAME="nexios-image"),
                             stdout=log, stderr=subprocess.STDOUT)
    result = json.loads((run / "result.json").read_text())
    assert rc in (0, 1) and result["passed"] == (rc == 0)
    action = "reused" if recovery else "created"
    for key in ("rse_flash_state", "rse_otp_auto_provision"):
        assert result[key]["action"] == action
    return result


def check(run, case, pc, result):
    logs = runtime.read_console_logs(run)
    signed = runtime.release_boot_marker_hits(logs)["rse_boot"]
    assert signed["signed_image_4"] and signed["signed_image_3"]
    assert "SI CL0 is released out of reset" in logs["rse"]
    cl0 = (run / "qbox-safety-island-cl0.log").read_text(errors="replace")
    cl1 = (run / "qbox-safety-island-cl1.log").read_text(errors="replace")
    platform = (run / runtime.PLATFORM_STDOUT_LOG).read_text(errors="replace")
    regular = REGULAR in logs["primary_console"]
    if case == "recovery":
        assert result["passed"] and regular and CHECK in cl0 and READY in cl1
        assert "PFDI monitor timeout" not in cl0 and "Unhandled exception" not in cl0
        assert "OoR tests on primary core succeeded" in logs["secure_console"]
        for cpu in range(1, 4):
            assert f"OoR tests on core {cpu} succeeded" in logs["secure_console"]
        return
    if case == "atu":
        assert "si_test_atu translate_read logical=0xc17ffffc physical=0x0 len=0x4 status=error reason=unmapped" in platform
        assert CHECK in cl0 and "Unhandled exception: Synchronous exception" in cl0
        assert re.search(r"ESR_EL2\s*:\s*0x0*96000010\s+FAR_EL2:\s*0x0*c17ffffc\b", cl0)
        assert result["blocker"] == "atu_translation_error:platform.si_test_atu:0xc17ffffc"
        assert not result["passed"] and not regular
        return
    trace = (run.parent / "failure-pc.log").read_text()
    assert re.search(rf"^Trace 0: .*\[[^/]+/0*{pc[2:]}/", trace, re.M)
    value = "1201716" if case == "scr" else "1201717"
    assert f"si_cl0_scr read offset=0x0 len=0x4 value=0x{value}" in platform
    if case == "crc1":
        assert READY not in cl1 and CHECK in cl0
        for cpu in range(4):
            assert f"PFDI monitor timeout for SI cluster 1 core {cpu}" in cl0
        print(f"CL1 CRC stopped locally, AP Regular State={regular}")
        assert regular and result["passed"]
    else:
        assert "SCP is not ready. Abort" in logs["rse"] and not signed["signed_image_2"]
        assert result["blocker"] == "rse_scp_not_ready"
        assert not result["passed"] and not regular and CHECK not in cl0


@pytest.mark.parametrize("case", ["crc0", "crc1", "scr", "atu"])
def test_safety_boot(case):
    out = Path(tempfile.mkdtemp(dir=ROOT / "build/qbox-apollo-qvp", prefix=f"safety-{case}-"))
    print(out)
    pc = fault_overlay(case, out)
    fault = boot(out, False)
    recovery = boot(out, True)
    check(out / "fault", case, pc, fault)
    check(out / "recovery", "recovery", None, recovery)
