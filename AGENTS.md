# Apollo workspace

Target Arm Zena CSS v2.3 (Wrynose), RD-Aspen Cfg2 Baremetal. Both Apollo
templates default to four AP CPUs. QVP requires four. Use the native Arm
model for `apollo-fvp` and QBox with SystemC/TLM/QEMU for `apollo-qvp`.
Prefer functional hardware models over driver-only shims; distinguish functional
compatibility from physical, timing or FVP parity.

## Ownership

The root repository pins nested Git repositories. Edit and commit at the owning
repository boundary; preserve unrelated changes.

- `arm-zena-css/`: externally managed, read-only reference; never commit here.
- `sw-ref-stack/`: shared reference images, demos and test automation.
- `layers/`: external Yocto layers; patch only when explicitly in scope.
- `hsoc-stack/components/primary_compute/`: Linux, U-Boot, TF-A, OP-TEE.
- `hsoc-stack/components/system_mgmt/`: `rse-fw`, `mcuboot`, `scp-firmware` and
  `zephyrproject/{zephyr,zephyr_hsoc_src,zephyr_vmcu_src}`. Trace v2.3 RSE
  through the `rse-fw` recipe and its `MCUBOOT_PATH`.
- `hsoc-stack/yocto/meta-hsoc-{bsp,auto-solutions}/`: owned BSP/product metadata.
- `hsoc-stack/tools/qbox/`: reusable QBox core.
- `hsoc-stack/tools/qbox-platform/`: Apollo overlay and platform models.
- `hsoc-stack/tools/qemu/`: active QEMU/libqemu source.
- `scripts/`, `tests/`, `doc/`: root tooling, tests and implementation evidence.
- `qa-tests/`: guest pytest suite, platform fixtures and case reports.
- `build/conf/`: local build inputs; other `build/` content is generated.
- Buildroot is retained source, not the supported root build workflow.
- `qbox-platform/patch-qbox/` holds archived candidates; normal builds must not
  automatically apply them to the checked-out QBox source.

## Build and runtime

`./yocto_build.sh` builds `nexios-image`; `--bsp` builds
`nexios-bsp-initramfs`. Confirm the requested machine and effective
`build/conf/{local.conf,bblayers.conf,templateconf.cfg}` for build/runtime work;
do not infer current configuration from this document. Serialize shared BitBake
builds and avoid changing their inputs while a build is running.

Build with `./yocto_build.sh --machine <machine> [--bsp]`. Match the WIC,
DTB, firmware and launcher metadata in `build/tmp/deploy/images/<machine>/`.
Check the machine-specific WKS and TF-A HW_CONFIG when changing boot media.

- `apollo-fvp` uses `.fvpconf` and `./run_fvp.sh --machine apollo-fvp --headless`.
  The x86_64 Cfg2 recipe installs FVP 11.32.5 in the native sysroot.
- `apollo-qvp` uses `.qboxconf`. Keep the QVP build and OTP provisioning
  independent of FVP. Test a fresh state directory and reuse it on a second
  run when changing provisioning. Preserve the empty deployed OTP.

`./run_qbox_yocto.sh [--bsp]` is a boot/login launcher. It disables the shared
post-login probe, including headless use; use the canonical Python runner for
full post-login qualification. Launchers replace only current-UID managed QBox
sessions/processes; `--multi-session` preserves existing sessions.

Keep vanilla `fvp-rd-aspen`, Apollo FVP and QVP evidence separate.
For Cfg2 Baremetal QA, select the Arm Baremetal mapping and exclude
virtualization and SystemReady. Record per-case results and distinguish
setup errors, unsupported features, skips and unexecuted tests. For boot failures, identify
the earliest failing domain from logs before GDB/Iris escalation.

## Context and evidence

Consult relevant sections of `doc/arm_zena_css_dev_guide/` for hardware maps,
interrupts and firmware handoffs. Task-specific procedures live in
`.codex/skills/`; load only relevant references, not a fixed document bundle.

Prefer ready codebase-memory indexes for relationship discovery. Verify coverage
before exhaustive claims; use direct source inspection when incomplete.
`scripts/update_codebase_indexes.sh --list` is the canonical mapping. Explicit
refreshes run sequentially; never refresh large Linux indexes alongside builds
or another memory-intensive index. Routine refreshes do not delete projects.

Use focused checks first. Hardware behavior changes need active traffic/IRQ or
driver evidence, not just compilation. Keep generated QVP evidence under
`build/qbox-apollo-qvp/`; retain explicit FAIL/SKIP/UNSUPPORTED and fidelity gaps.
For model changes update the relevant platform README and
`doc/qbox-fvp-emulation-project.md` when their documented behavior/status changes.
