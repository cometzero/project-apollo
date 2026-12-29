# SPDX-License-Identifier: MIT
"""Exercise the SI0 FIQ exception frame and ERET in AArch64 EL2."""

from pathlib import Path
import shutil
import subprocess

import pytest


ARCH = (Path(__file__).resolve().parents[1] /
        "hsoc-stack/components/system_mgmt/scp-firmware/arch/arm/aarch64")


def test_fiq_preserves_interrupted_simd(tmp_path):
    cc = shutil.which("aarch64-linux-gnu-gcc")
    qemu = shutil.which("qemu-system-aarch64")
    if not cc or not qemu:
        pytest.skip("requires aarch64-linux-gnu-gcc and qemu-system-aarch64")

    # Inject a call at the FIQ vector boundary. AAPCS64 permits the callback
    # to overwrite v0, v31 and the upper half of v8, among others.
    source = tmp_path / "fiq.S"
    source.write_text("""
.text
.global _start
_start:
    mrs x0, CurrentEL
    cmp x0, #8
    b.ne failed
    mov x0, #0x41000000
    mov sp, x0
    msr cptr_el2, xzr
    isb
    mov x0, #0x3c9
    msr spsr_el2, x0
    adr x0, resume
    msr elr_el2, x0
    mov x1, #0x400000
    msr fpcr, x1
    mov x1, #1
    msr fpsr, x1
    movi v31.16b, #0x22
    movi v8.16b, #0x44
    fmov d0, #10.0
    b fiq_handler
resume:
    fcvtzu x0, d0
    cmp x0, #10
    b.ne failed
    umov w0, v31.b[15]
    cmp w0, #0x22
    b.ne failed
    umov w0, v8.b[15]
    cmp w0, #0x44
    b.ne failed
    mrs x0, fpcr
    cmp x0, #0x400000
    b.ne failed
    mrs x0, fpsr
    cmp x0, #1
    b.ne failed
    mov x2, #0
    b done
arch_exception_dump:
failed:
    mov x2, #1
done:
    adr x1, status
    str x2, [x1, #8]
    mov w0, #0x20
    hlt #0xf000
.balign 8
status: .quad 0x20026, 1
irq_global:
    movi v0.2d, #0
    movi v31.2d, #0
    mov v8.d[1], xzr
    msr fpcr, xzr
    msr fpsr, xzr
    ret
#include "arch_exceptions.S"
""")
    elf = tmp_path / "fiq.elf"
    subprocess.run([cc, "-nostdlib", "-static", "-Wl,-Ttext=0x40080000",
                    "-DARCH_FIQ_SAVE_FP_SIMD", "-I", ARCH / "src", "-I", ARCH / "include",
                    source, "-o", elf], check=True, timeout=30)
    subprocess.run([qemu, "-machine", "virt,virtualization=on", "-cpu", "cortex-a57",
                    "-nodefaults", "-nographic", "-semihosting-config", "enable=on,target=native",
                    "-kernel", elf], check=True, timeout=10)
