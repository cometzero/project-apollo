# Apollo Project Map

## Active Configuration

The traditional Yocto build directory is initialized under `build/`:

- `build/conf/local.conf`
- `build/conf/bblayers.conf`
- `build/conf/templateconf.cfg`
- `hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/templates/{apollo-fvp,apollo-qvp}/`
- top-level `yocto_build.sh`

Resolve MACHINE, variant, CPU count, TMPDIR and release from the current
configuration and pinned sources. `./yocto_build.sh` selects `nexios-image`;
`--bsp` selects only the BSP image.

## Source Zones

| Zone | Ownership |
| --- | --- |
| `arm-zena-css/` | Reference architecture, firmware, FVP behavior, design docs |
| `sw-ref-stack/` | Shared automotive images, demos, tests, CI |
| `hsoc-stack/components/primary_compute/` | Linux, U-Boot, TF-A, OP-TEE |
| `hsoc-stack/components/system_mgmt/` | `rse-fw`, `mcuboot`, SCP-firmware and Zephyr workspace |
| `hsoc-stack/yocto/meta-hsoc-auto-solutions/` | Product/template/image policy |
| `hsoc-stack/yocto/meta-hsoc-bsp/` | BSP, firmware, kernel, signing policy |
| `hsoc-stack/tools/qbox/` | Reusable QBox core |
| `hsoc-stack/tools/qbox-platform/` | Apollo QBox platform overlay |
| `hsoc-stack/tools/qemu/` | QBox-local QEMU/libqemu |
| `hsoc-stack/tools/buildroot/` | Retained Buildroot source |
| `layers/` | Pinned external Yocto layers |

## Cfg2 Baremetal handoffs

- In `meta-hsoc-bsp/recipes-bsp/rse-fw/rse-fw-apollo-common.inc`,
  `EXTERNALSRC` selects `rse-fw` 2.2.2 and `MCUBOOT_PATH` selects the
  sibling checkout. `TFM_PLATFORM` selects `arm/rse/automotive_rd/<machine>`.
  Check `rse-fw/bl1_loader.bin`, `bl1_main.bin` and the combined provisioning
  message against the ROM and flash from the same deploy directory.
- SI CL0 runs SCP-firmware. For CL1 inspect both `zephyrproject/zephyr`
  and `zephyrproject/zephyr_hsoc_src`. The vMCU has its own application.
- Check Linux `arch/arm64/boot/dts/{arm/apollo-fvp,hsoc/apollo-qvp}.dts`
  and the corresponding `.dtsi`, the machine defconfig and TF-A HW_CONFIG.
  Follow U-Boot, systemd-boot, `/Image` and root PARTUUID on the WIC.
- For FVP launch metadata inspect `fvp-bindir`, `exe`, Crypto plugin,
  UART terminals and disk paths. For QVP inspect `provider`, `config`
  and `images` and trace the installed platform back to its Lua sources.

## Generated Evidence

- Yocto task and deploy state: `build/tmp/`
- Apollo deploy images: `build/tmp/deploy/images/{apollo-fvp,apollo-qvp}/`
- QBox full-system runtime: `build/qbox-apollo-qvp/yocto-<machine>-<timestamp>/`
- explicit FVP-comparison QBox runtime: `build/qbox-apollo-fvp/`
- FVP wrapper: `build/fvp-headless/` or `build/fvp-tmux/`
- Direct FVP runner: record the actual `--out-dir`
- QVP pytest: `results.json`, `report.md`, `report.html` and `junit.xml`
  under the selected run directory

## Vanilla comparison

When present, use `/srv/arm/arm-auto-solutions/` as the separate reference
checkout. Verify its revision and the selected Cfg2 build. Inspect
`build/tmp/deploy/images/fvp-rd-aspen/aas-image-fvp-rd-aspen.fvpconf`.
The reference suite is in `sw-ref-stack/test_automation/`. Resolve
`demo-baremetal` in
`arm-zena-css/yocto/meta-zena-css-bsp/recipes-test/test-automation/files/test-automation-mappings.json`.
Use its paths and marker together. Some shared cases live in the
virtualization directory. Exclude virtualization-only and SystemReady
cases. Compare collected IDs with `qa-tests/tests/` and record missing
coverage separately from runtime failures.

Generated evidence can be stale relative to source. Record the command and
timestamp that produced it before using it as proof.

## Validation Boundaries

- Static validation proves metadata, maps, syntax, or source structure.
- Targeted build validation proves one configured task or target.
- Image build validation proves the requested image completed.
- QBox runtime validation proves the selected virtual platform booted.
- FVP runtime validation is separate comparison evidence.
- Coverage audit proves only the assertions encoded by the audit script.
