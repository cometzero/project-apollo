---
name: yocto-dev
description: Change Apollo Yocto metadata or diagnose its BitBake, packaging and image failures.
---

# Apollo Yocto

Confirm effective machine, template and layers from build/conf for the requested
build. Product/distro policy belongs in meta-hsoc-auto-solutions; BSP, firmware,
kernel and signing metadata in meta-hsoc-bsp. Keep external layers unchanged
unless explicitly in scope, and permanent product policy out of local.conf.

Inspect final provider/override values and the first failing log.do_*/run.do_*.
Use a targeted task before image builds. Preserve QA, licensing, package
ownership and patch Upstream-Status; do not clean downloads/sstate/TMPDIR as
routine troubleshooting. Serialize shared builds.

Apollo kernel configuration sources are apollo_qvp_defconfig and
apollo_fvp_defconfig; do not add Apollo configuration .scc/.cfg fragments.
For those changes read [kernel defconfig](references/kernel-defconfig.md).
For task-specific packaging/fetch/systemd guidance read only the relevant
section of [workflows](references/workflows.md).

Root yocto_build.sh builds the product; --bsp selects nexios-bsp-initramfs.
Check `build/tmp/deploy/images/<machine>/` for the selected WIC, DTB,
firmware and launcher metadata. Cfg2 Baremetal uses machine-specific
`files/wic/<machine>-efi-disk.wks.in` in meta-hsoc-bsp and an ext4
root partition. FVP uses a 256 MiB ESP. QVP uses a 512 MiB ESP on a
4 KiB sector WIC. Check `do_image_ufs` for BootLU0/1, the blank RPMB
seed, optional capsule WIC and `.ufs.json` on QVP.
Verify `boot.scr`, the EFI loader, `/Image`
and the root PARTUUID. UKI and dm-verity are outside this boot path.

Check `apollo-fvp` for `.fvpconf` and the x86_64 native Cfg2 model.
For `apollo-qvp`, preserve the shared RD-Aspen overrides while keeping
`fvpboot` and the FVP provider out of the image. Verify `.qboxconf`.
Runtime claims require matching runtime artifacts.
