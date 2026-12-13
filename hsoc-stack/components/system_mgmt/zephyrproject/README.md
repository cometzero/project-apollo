# Apollo QVP/FVP Zephyr Project

The `zephyr-demos-cl1` recipe uses this workspace through `EXTERNALSRC`
for both `apollo-qvp` and `apollo-fvp`. All three repositories use the
`apollo-qvp-v4.4.0` branch.

- `zephyr/` tracks the release pin `684c9e8f32e4` plus two meta-zephyr
  and five Arm Zena CSS v2.3 patches.
- `zephyr_hsoc_src/` owns the Apollo CL1 boards, DTS, Kconfig and overlays.
- `zephyr_vmcu_src/` supplies the TC397 TriCore port. The `zephyr-vmcu`
  recipe applies `compat/zephyr-4.4.patch` only to a private kernel copy
  and builds separate UART and SPI firmware.
- `arm-zena-css/components/safety_island/zephyr/src/` provides shared
  drivers, libraries and subsystems. QVP applies the HIPC reattach patch
  to a private copy.
- Yocto unpacks the CAM application and modules under `${UNPACKDIR}/${BP}`.
  The FVP module order is documented in
  `zephyr_hsoc_src/config/apollo-cl1-modules.list`.

Build CL1 with `./yocto_build.sh --keep-conf --machine apollo-qvp zephyr-demos-cl1`.
Use `apollo-fvp` for the FVP board. Omit the recipe name to rebuild
the signed firmware and product image.

Apollo QVP CL1 integrates HIPC, zperf, PFDI and the PFDI agent in
`zephyr_hsoc_src/boards/hsoc/apollo_qvp_safety_island_c1/`: the board
`*_defconfig` owns software settings and the DTS owns shared memory,
mailbox connections and enabled devices. The QVP recipe adds only the CAM
configuration and devicetree overlay. FVP also uses HIPC, PFDI, zperf
and gPTP overlays.

The QVP board defaults to an enabled PFDI agent, matching the supported
`PFDI_MONITOR_SUPPORT=1` profile. That Yocto switch still controls other
firmware components; setting it to zero no longer disables the CL1 agent.
`PFDI_SI_CL1_PERIOD_MS` remains a Yocto timing override (3000 ms by default).
Applications using this QVP board inherit its integrated feature defaults
and require the Safety Island and OpenAMP modules.
