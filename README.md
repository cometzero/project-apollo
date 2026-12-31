# Apollo FVP and Apollo QVP

Both Baremetal templates use Arm Zena CSS v2.3 (Wrynose), RD-Aspen
`cfg2` and four Primary Compute CPUs by default. Select the machine
explicitly when switching between the Arm model and QBox.

| Machine | Model | Product launch metadata | Linux DTB |
| --- | --- | --- | --- |
| `apollo-fvp` | Arm FVP Zena CSS Cfg2 11.32.5 on x86_64 Linux | `nexios-image-apollo-fvp.fvpconf` | `apollo-fvp.dtb` |
| `apollo-qvp` | QBox with SystemC/TLM and libqemu | `nexios-image-apollo-qvp.qboxconf` | `apollo-qvp.dtb` |

Run one pair at a time from the workspace root. Both machines share
`build/conf/` and `build/tmp/`. Each deploys to its own directory under
`build/tmp/deploy/images/`.

```bash
./yocto_build.sh --machine apollo-fvp
./run_fvp.sh --machine apollo-fvp --headless --timeout 900

./yocto_build.sh --machine apollo-qvp
./run_qbox_yocto.sh --machine apollo-qvp --headless --exit-after-pass
```

For BSP, add `--bsp` to both commands of a pair. The metadata filename
then starts with `nexios-bsp-initramfs-`. Headless boot results cover the
selected launcher's checks. See [runtime tests](#cfg2-runtime-pytest)
for guest commands and per-case reports.

## Source Structure

The top-level repository pins most implementation sources as Git submodules.
Make source changes and commits at the repository that owns the file.

| Path | Responsibility |
| --- | --- |
| `arm-zena-css/` | Arm Zena CSS BSP, RD-Aspen guides, FVP integration, firmware, and Safety Island reference sources. |
| `sw-ref-stack/` | Automotive images, demos, tests, CI fragments, HIPC/PFDI integration, and shared metadata. |
| `hsoc-stack/components/primary_compute/` | Linux, U-Boot, TF-A, and OP-TEE source submodules. |
| `hsoc-stack/components/system_mgmt/` | RSE firmware (`rse-fw`), MCUboot, SCP-firmware and Zephyr (SI CL1 and vMCU). |
| `hsoc-stack/yocto/meta-hsoc-auto-solutions/` | Apollo distro, image, template, and QBox boot metadata. |
| `hsoc-stack/yocto/meta-hsoc-bsp/` | Apollo machine/BSP, firmware, kernel, signing, OP-TEE, WIC, and native-tool recipes. |
| `hsoc-stack/tools/qbox/` | Reusable QBox core, libqbox/libqemu integration, and SystemC/TLM/QEMU components. |
| `hsoc-stack/tools/qbox-platform/` | Apollo/RD-Aspen QBox overlay, Lua platforms, Zena/RSE models, and platform tests. |
| `hsoc-stack/tools/qemu/` | QBox-local QEMU/libqemu source. |
| `hsoc-stack/tools/buildroot/` | Retained Buildroot source; not part of the supported root build flow. |
| `scripts/` | Categorized build, run, debug, setup, analysis, and test helpers. |
| `qa-tests/` | Apollo QVP guest tests, fixtures and per-case reports. |
| `tests/` | Repository-local launcher and workflow tests. |
| `doc/` | Architecture notes, plans, runbooks, and verification reports. |

`build/conf/` is the active Yocto configuration. Other content under `build/`
is generated build or verification evidence and is not source.

## Clean Checkout

Initialize the root submodules and the nested dependencies required by Apollo:

```bash
git clone git@github.com:cometzero/project-apollo.git
cd project-apollo
scripts/setup/bootstrap_project.sh --jobs 8
```

Bootstrap applies the Apollo Xen patch series to the Xen 4.21.0 submodule
in `hsoc-stack/components/primary_compute/xen`. For an existing checkout,
run `scripts/setup/prepare_xen_source.sh` once before building the Xen profile.

Do not use a blanket `git submodule update --init --recursive` as the default.
Some optional Zephyr HAL gitlinks have no URL entries and can stop recursive
initialization before the Apollo dependencies are ready. To repair a partial
checkout:

```bash
scripts/setup/bootstrap_project.sh --jobs 8 --force
```

## Build Overview

The root entrypoints are the stable user interface:

| Command | Result |
| --- | --- |
| `./yocto_build.sh` | Build the full `nexios-image`. |
| `./yocto_build.sh --bsp` | Build only the minimal Yocto BSP initramfs image. |
| `./yocto_build.sh --xen` | Build Xen from the local submodule and assemble its EFI image from the DomC, DomD and DomU multiconfig builds. See [guest targets and configuration sources](doc/plan/apollo-qvp-xen-dom0less-ko.md#게스트별-bitbake-multiconfig). |
| `./run_qbox_yocto.sh --xen` | Open the `xen` tmux window with the DomD BusyBox shell on the AP UART, Zephyr shells for DomC and DomU, and the Xen debug console. |
| `./run_qbox_yocto.sh` | Boot the Yocto full product image on QBox. |
| `./run_qbox_yocto.sh --bsp` | Boot the BSP initramfs with TC397 Zephyr and its shell pane in tmux. |
| `./run_qbox_yocto.sh --bsp --sil-kit` | Add the native SIL Kit CAN bridge, local registry and vehicle restbus. |
| `./run_qemu_linux.sh` | Boot the Apollo Yocto Linux image on standalone QEMU. |
| `./run_qemu_linux.sh --bsp` | Boot the BSP initramfs with its WIC on standalone QEMU. |
| `./yocto_build.sh --gem5` | Build the gem5 benchmark initramfs, kernel and simulator artifacts. |
| `./run_gem5_linux.sh --workload cache` | Run the Apollo Linux cache benchmark on gem5; see [architecture, build and run guides](doc/gem5/README.md). |
| `./run_gem5_linux.sh --checkpoint PATH` / `--resume PATH` | Save the booted gem5 initramfs once, then resume it with a selected workload. |
| `./run_fvp.sh` | Run the Yocto `apollo-fvp` product image in an interactive FVP tmux session. |
| `./run_fvp.sh --machine apollo-fvp --bsp` | Run the Apollo FVP BSP image. |
| `./run_test.sh` | Run the categorized FVP validation wrapper and preserve structured evidence. |

Run `COMMAND --help` for the complete option set. The sections below describe
the default contracts and the options that materially change behavior.

### Standalone QEMU Linux

Build the local `hsoc-stack/tools/qemu` standalone emulator using the current
Apollo Yocto configuration, then select the deployed image:

```bash
./yocto_build.sh --keep-conf qemu-apollo-native
./run_qemu_linux.sh
./run_qemu_linux.sh --bsp
```

The `apollo-qvp` QEMU machine supplies Cortex-A720AE CPUs, GICv3, PL011,
PL031 and virtio MMIO block/network/RNG at Apollo addresses. It generates
the device tree for these devices. QEMU loads the deployed kernel directly and uses an initramfs
for BSP runs only. QBox and SystemC are not runtime dependencies.
See [the standalone QEMU contract](doc/qemu-apollo-linux.md) for the map,
validation commands and unsupported peripherals.

## Yocto Build

The build uses the split OE-Core, BitBake and meta-yocto repositories.
Nine of the ten submodules under `layers/` follow the v2.3 release pins.
Apollo pins `meta-arm` to upstream `052c2cf333ec`. The `meta-arm` and
`meta-arm-toolchain` directories match the release revision `01c33e494636`.
The templates load
`layers/meta-arm` and `layers/meta-secure-core` directly. Apollo carries
the v2.3 Trusted Services, OP-TEE, fiptool and EDK2 changes in
`meta-hsoc-bsp`. The Apollo kernel metadata stages the module signing key.

On x86_64 Linux, the Apollo FVP Cfg2 build downloads and installs
11.32.5 in the native sysroot with Arm FVP EULA acceptance enabled.
It verifies the archive, executable and Crypto plugin. No host FVP
path is needed. Other variants and hosts use the installed model.

Apollo QVP Baremetal uses QBox for both provisioning and boot. Keep the
RSE ROM, flash and `combined_provisioning_message.bin` from the same
build together. On first use, the launcher starts QBox with a private
blank OTP and caches the resulting 64 KiB image after RSE authenticates
and decrypts BL2. Reuse the same state directory for subsequent boots.
The deployed OTP stays empty. See the [QVP runbook](doc/apollo-qvp-yocto-qbox-runbook.md).

When migrating a populated Walnascar checkout, a fresh build directory
keeps the previous artifacts available for comparison:

```bash
BUILD_DIR="$PWD/build/wrynose-qvp" ./yocto_build.sh --machine apollo-qvp --dry-run
```

The default QVP template is shown below. The FVP build selects its
sibling `apollo-fvp/` template.

```text
hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/templates/apollo-qvp/
```

The default build selects only the product image:

```bash
./yocto_build.sh
```

Equivalent BitBake target selection:

```text
MACHINE=apollo-qvp bitbake nexios-image
```

Build only the fast BSP validation image with:

```bash
./yocto_build.sh --bsp
```

This selects only `nexios-bsp-initramfs`. Both Baremetal images use GPT
with an EFI System Partition (label `boot`) and a writable ext4 partition
(label `root`). The partition templates are machine-specific.

| Machine | Disk | ESP offset and size | Rootfs offset |
|---|---|---|---|
| [apollo-fvp](hsoc-stack/yocto/meta-hsoc-bsp/files/wic/apollo-fvp-efi-disk.wks.in) | virtio | 1 MiB, 256 MiB | 257 MiB |
| [apollo-qvp](hsoc-stack/yocto/meta-hsoc-bsp/files/wic/apollo-qvp-efi-disk.wks.in) | UFS LU0, 4096-byte sectors | 1 MiB, 512 MiB | 513 MiB |

U-Boot executes `boot.scr` and starts `EFI/BOOT/bootaa64.efi`.
The systemd-boot entry in `loader/entries/boot.conf` loads `/Image`
and selects the root partition by PARTUUID. Use the matching DTB for TF-A
`HW_CONFIG` and Linux. Under `arch/arm64/boot/dts/` the FVP sources are
`arm/apollo-fvp.dts` and `.dtsi`. QVP uses `hsoc/apollo-qvp.dts` and
`.dtsi` and requires `PC_CPUS_COUNT=4`. The Baremetal boot path uses
separate EFI and kernel files without UKI or dm-verity.
Use a fresh WIC for this layout. Back up any persistent data from
older disks before replacing them. Firmware capsule updates use
a separate disk.

The active QVP deploy directory is:

```text
build/tmp/deploy/images/apollo-qvp/
```

The FVP machine uses its own deploy directory:

```text
build/tmp/deploy/images/apollo-fvp/
```

Before changing metadata or making a build claim, inspect:

```text
build/conf/local.conf
build/conf/bblayers.conf
build/conf/templateconf.cfg
```

For a build already initialized by the wrapper, enter the same environment for a targeted task:

```bash
source layers/openembedded-core/oe-init-build-env build
bitbake <recipe> -c <task>
```

The wrapper can run the same targeted tasks while preserving `build/conf`:

```bash
./yocto_build.sh virtual/kernel -c menuconfig
./yocto_build.sh virtual/bootloader -c cleansstate
```

For an Agent-run Apollo kernel defconfig update, enter the Yocto environment
and use the `$yocto-dev` skill helper:

```bash
workspace_dir="$PWD"
source layers/openembedded-core/oe-init-build-env build
MACHINE=apollo-qvp \
  "$workspace_dir/.codex/skills/yocto-dev/scripts/update_kernel_defconfig.sh" \
  CONFIG_IKCONFIG=y CONFIG_PROC_FS=y CONFIG_IKCONFIG_PROC=y
```

The helper resolves Kconfig dependencies in `${B}/.config`, verifies each
requested state, and updates the machine source defconfig. It accepts `y`,
`m`, and `n` and does not build an image.

Normal image builds through `yocto_build.sh` refresh `build/conf/` from the
selected template by default. Explicit target tasks preserve it automatically;
use `--keep-conf` to preserve it during a normal image build. The script writes
`build/conf/apollo-bitbake-resources.conf` and derives BitBake parallelism from
host memory. Override it with
`APOLLO_BUILD_THREADS`, `APOLLO_PARALLEL_MAKE`, or
`APOLLO_AUTO_RESOURCE_LIMITS=0`.

### `nexios-bsp-initramfs`

`nexios-bsp-initramfs` starts a BusyBox shell. A successful boot prints

```text
NEXIOS_BSP_INITRAMFS_READY machine=<machine>
nexios-bsp#
```

The Yocto recipe installs only the packages required for the current Apollo
FVP/QVP BSP checks:

| Package | Purpose |
| --- | --- |
| `base-files`, `base-passwd`, `busybox` | Minimal userspace, `/init`, shell, and basic commands. |
| `nexios-bsp-init` | BSP init, console/job-control setup, module loading, and self-test orchestration. |
| `kmod` | Kernel module loading and inspection. |
| `util-linux-mount`, `util-linux-lsblk` | Filesystem/configfs mounting and block-device inspection. |
| `iproute2-ip` | Network and RPMsg network inspection. |
| `perf` | Kernel timer/performance validation. |
| `kernel-module-arm-si-rproc` | Safety Island remoteproc support. |
| `kernel-module-virtio-rpmsg-bus` | Virtio RPMsg transport. |
| `kernel-module-rpmsg-net` | RPMsg network BSP path. |
| `kernel-module-pfdi-misc` | Linux PFDI misc-device interface. |
| `pfdi-bsp-app` | PFDI library, sample app, local agent, and test configuration. |

Firmware boots use the BSP WIC with `init=/init rw`. Direct kernel
launchers use `nexios-bsp-initramfs-<machine>.cpio.gz`. The build
also publishes machine-specific `.qboxconf` or `.fvpconf` launch metadata.

## Run QBox

### Interactive launchers

```bash
./run_qbox_yocto.sh
./run_qbox_yocto.sh --bsp
```

The Yocto launcher resolves the selected WIC,
firmware, QBox provider, native sysroot, and `.qboxconf` from the matching
machine deploy/work directories.

For QVP Baremetal, `do_image_wic` creates LU0. The dependent
[`do_image_ufs`](hsoc-stack/yocto/meta-hsoc-bsp/classes-recipe/image_types_ufs.bbclass)
task creates both boot LUs, the RPMB seed and the media manifest.
With `BUILD_UEFI_CAPSULE = "1"` it also runs Wic for the capsule LU.
Keep the WIC, `.ufs-boot0.img`, `.ufs-boot1.img`, `.ufs-rpmb.img`,
`.ufs.json`, optional `.ufs-capsule.img` and `.qboxconf` together.
The `.ufs.json` manifest lists LU sizes and partition offsets in 4 KiB
sectors. Use `sfdisk --sector-size 4096 --json <image>.wic` to inspect it.
Yocto also emits a QVP `.ufs-plan.bin` for the
[blank-device provisioning test](doc/ufs-factory.md).
The default selector is BootLU0. To exercise BootLU1 on a private disk copy,
run `./run_qbox_yocto.sh --ufs-boot-lu 1 --copy-disks`.

The launcher keeps private RPMB state under the selected RSE state directory.
Use a new `--rse-state-dir` for an independent device or after changing
the RPMB capacity. The launcher refuses to resize existing state. Resetting the RSE does
not erase RPMB. Keep this directory private because the model stores the
programmed key on the host. See [QVP UFS boot](doc/qbox-fvp-emulation-project.md#qvp-ufs-boot)
for the firmware handoff and test scope.

For `apollo-qvp`, interactive `--bsp` starts the standalone TC397 Zephyr
application and opens its interactive `vmcu-cli` shell in the `tc397` pane.
The BSP starts the AP UART peer automatically. The app reports state changes;
use `vmcu-cli status` and `safety status` for the SI CL0 PFDI report,
`heartbeat on|off` to test the 5-second report link, and `gpio status` to inspect
the board signals. AP management remains on a separate UART. F12 stops both emulators.
Run `./yocto_build.sh --bsp` to build the TC397 model and
[Zephyr firmware](doc/vmcu/zephyr-implementation.md) together with the BSP.
The launcher reads `zephyr-vmcu-tc397.elf` from the machine deploy directory
and the TriCore executable from the `qemu-apollo-native` deployment manifest;
it reports missing artifacts and does not build them implicitly. Use `--no-vmcu` for the
original UART2/3 loopback, or set `QBOX_TC397_QEMU` and `QBOX_TC397_FIRMWARE`
to select compatible artifacts. Headless/product launches retain their existing
companion behavior. See [SI CL0 safety wiring and validation](doc/vmcu/si0-safety-channel.md).

The BSP Yocto build also provides SIL Kit SDK, registry and participants; launch
with `--bsp --sil-kit`. The vehicle restbus accepts commands through the run's
`vehicle-can.in` FIFO and records traffic in `vehicle-can.jsonl`. The MCU shell
also provides `pmic rail|fault INDEX`, `recover start|status`, `power off|on|status`,
and `can status|restart`. Vehicle-issued power/recovery commands require
`--sil-kit-allow-actuation`. See [CAN and control services](doc/vmcu/can-and-services.md)
for message contracts, reproducible tests and AP-only power limits.

The convenience launcher uses the fixed full Safety Island topology, keeps
QBox alive after the login/pass marker, and disables the shared runner's
post-login probe. Its purpose is interactive boot/login work; use the
canonical Python runner when a full post-login qualification gate is required.

By default, a new QBox launch stops only managed QBox tmux sessions and
headless processes owned by the current Unix UID. It does not stop another
user's sessions or unrelated tmux sessions. Preserve existing QBox sessions
with:

```bash
./run_qbox_yocto.sh --multi-session
```

A duplicate explicit session name is still an error. `--dry-run` never performs
session cleanup.

### Headless and regression execution

Use the Yocto wrapper for structured QBox evidence:

```bash
./run_qbox_yocto.sh --headless --exit-after-pass
```

Expected evidence includes `result.json`, `summary.txt`, the QBox platform log,
and per-domain UART logs. A running process or tmux screen is not boot proof.

To check first-run provisioning, use a new state directory and repeat
the launch with the same directory. For a blank release OTP, check
`qbox-rse-provisioning.log` on the first run and
`rse_otp_auto_provision.action` in each `result.json` (`created`, then
`reused`). The cache key covers the ROM, flash and provisioning bundle.
Use `--no-persistent-rse-state` for isolated runs.

```bash
state=$(mktemp -d)
./run_qbox_yocto.sh --headless --exit-after-pass --rse-state-dir "$state"
./run_qbox_yocto.sh --headless --exit-after-pass --rse-state-dir "$state"
```

## Debug

### QBox GDB

The Yocto QBox launcher accepts one target:

```text
qbox rse si_cl0 si_cl1 tf-a u-boot linux
```

Examples:

```bash
./run_qbox_yocto.sh --bsp --debug linux
```

The interactive shell pane becomes the selected GDB session. The default interactive mode requires tmux.
Use `--debug-mode probe` or `--debug-mode server` for unattended runs.
Firmware/AP targets use the component entrypoint from the generated
`symbols.json`; host QBox debugging uses `gdbserver`.

### FVP Iris

FVP exposes Iris through the Yocto `lite-cornea` bridge. The current
`run_fvp.sh --debug` path accepts only `apollo-qvp` and expects an FVP
configuration. Standard v2.3 QVP builds emit only QBox metadata, and
the RSE debug lookup still expects the older TF-M ELF. Use the FVP
UART logs below for initial diagnosis. Never substitute the other
machine's firmware or symbols to satisfy a missing input.

## Run FVP and Tests

Build and launch an explicit FVP machine:

```bash
./yocto_build.sh --machine apollo-fvp
./run_fvp.sh
```

`run_fvp.sh` is interactive and writes `runfvp.cmd`, model output, tmux
supervisor state, ports, and per-UART logs under
`build/fvp-tmux/<machine>-<timestamp>/`. It does not create `result.json`.

The headless wrapper writes to `build/fvp-headless/<machine>-<timestamp>/`
by default. For a log-backed check with explicit output and no login:

```bash
python3 scripts/run/runfvp_log_boot.py \
  --machine apollo-fvp \
  --fvpconf build/tmp/deploy/images/apollo-fvp/nexios-image-apollo-fvp.fvpconf \
  --out-dir build/fvp-boot/apollo-fvp \
  --timeout 900 \
  --require all \
  --min-runtime 70 \
  --no-login
```

Inspect `result.json`, `summary.txt`, `fvp_stdout.log`, and the subsystem UART
logs before claiming a boot pass.

The higher-level validation wrapper selects categorized FVP suites:

```bash
./run_test.sh --list
./run_test.sh --category basic
./run_test.sh --test <name>
```

It writes a structured result under `build/tests/<timestamp>/` and exits with
`0` for PASS, `1` for FAIL, or `2` for BLOCKED.

## Cfg2 runtime pytest

The current [Apollo runtime suite](qa-tests/README.md) boots Arm FVP or QBox and checks AP, RSE,
SI CL0 and SI CL1 using UART logs, console commands and guest SSH:

```bash
python3 -m pytest -c qa-tests/pyproject.toml qa-tests/tests --image=bsp -v
python3 -m pytest -c qa-tests/pyproject.toml qa-tests/tests --platform=apollo-fvp --image=product -v
python3 -m pytest -c qa-tests/pyproject.toml qa-tests/tests --platform=apollo-qvp --image=product -v
```

Each invocation automatically writes domain/category reports, per-test
durations, failure logs and JUnit XML under `build/qbox-apollo-qvp/`
or `build/fvp-boot/`.
Read `report.html`, `report.md`, `results.json` and `junit.xml` in the
run directory. An interrupted session can leave partial reports.
For a vanilla Cfg2 comparison, use the Arm `demo-baremetal` mapping
and the `baremetal` marker. Keep virtualization and SystemReady results
outside the Baremetal report. Use `qa-tests/test_automation/cfg2_report.py` to compare runs.

Host tests remain separate: `python3 scripts/test/run_pytest.py -q`.
The existing profile/OEQA tooling now lives in `scripts/validation/`.

## Evidence and Troubleshooting

- Keep QVP runtime evidence under `build/qbox-apollo-qvp/`.
- Keep explicit FVP-comparison QBox evidence under
  `build/qbox-apollo-fvp/` by passing an explicit `--out-dir`.
- Keep FVP qualification evidence under `build/fvp-boot/`.
- Treat build success, dry-run output, an open tmux pane, and logs from an
  older artifact generation as insufficient runtime evidence.
- For boot failures, inspect file-backed logs first, identify the earliest
  failing domain/handoff, and only then attach GDB or Iris.

Detailed runbooks live under `doc/`, including:

- [Apollo QVP Yocto/QBox runbook](doc/apollo-qvp-yocto-qbox-runbook.md)
- [FVP Iris debugging](doc/fvp-iris-debugging-guide-ko.md)
- [FVP log-backed boot](doc/fvp-log-boot.md)
- [Source ownership map](doc/source-structure-ko.md)
