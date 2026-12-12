# Apollo QVP Yocto/QBox Runbook

Updated 2026-12-06

This runbook covers building the Apollo QVP baremetal image, launching its
Yocto-built QBox provider and checking the guest. The
[v2.3 migration report](plan/arm-zena-css-v2.3-migration-ko.md#apollo-baremetal-이식-검증)
records the machines, firmware and UART evidence for the tests performed.

## Scope

Apollo QVP is a first-class Yocto `MACHINE` with QVP deploy-visible names. The
initial QBox platform still uses transition compatibility names where existing
QBox and RD-Aspen/FVP infrastructure has not been renamed.

Canonical names:

| Item | Name |
| --- | --- |
| Yocto machine | `apollo-qvp` |
| Recommended build directory | `build/` |
| Deploy image root | `build/tmp/deploy/images/apollo-qvp` |
| QBox run config | `nexios-image-apollo-qvp.qboxconf` |
| QBox image class | `qboxboot` |
| libqemu native recipe | `qbox-libqemu-native` |
| Apollo QVP QBox provider recipe | `qbox-apollo-qvp-native` |

## Setup

Initialize the shared Apollo build directory:

```bash
export TEMPLATECONF=$PWD/hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/templates/apollo-qvp
source layers/openembedded-core/oe-init-build-env build
```

The QVP template sets `MACHINE ??= "apollo-qvp"` and keeps the baremetal
`TMPDIR` layout. The shared `build/conf/local.conf` can also be overridden
with `MACHINE=apollo-qvp bitbake ...` or `./yocto_build.sh --machine
apollo-qvp`. The template keeps BitBake disk monitoring enabled with
`STOPTASKS` thresholds for `${TMPDIR}`, `${DL_DIR}`, `${SSTATE_DIR}`, and
`/tmp`.

Return to the repository root before using the wrapper commands:

```bash
cd "$OLDPWD"
```

## Build

Build the Apollo QVP image from the repository root:

```bash
./yocto_build.sh --machine apollo-qvp
```

The expected deploy image root is:

```text
build/tmp/deploy/images/apollo-qvp/
```

The four-core QVP deployment includes these files.

- `nexios-image-apollo-qvp.*`
- `apollo-qvp-saturn-v-4cpus.dtb`
- `rse-rom-image.img`, `rse-flash-image.img` and `rse-otp-image.img`
- `combined_provisioning_message.bin` and `ap-flash-image.img`
- `efi-capsule-update-disk-image-apollo-qvp.img`

The product WIC uses a 320 MiB EFI System Partition to hold both UKIs, their
slot entries and the standalone kernel images. Root slots are addressed by
the GPT names `rootro_a` and `rootro_b`.

## SCMI System Telemetry on Baremetal

The v2.3 demo installs `stlm`. Linux discovers protocol `0x1b` on
the AP SCMI mailbox and creates `/dev/scmi/tlm_0`. The SCP advertises
one 16 KiB shared-memory window and two 64-bit events. Run these commands
as root on the guest console:

```sh
stlm
stlm tlm_0
stlm tlm_0 set all telemetry=enable tstamp=enable
stlm tlm_0 set instance telemetry=enable secs=1000 exp=-3
sleep 2
stlm tlm_0 get all
sleep 2
stlm tlm_0 get all
stlm tlm_0 set instance telemetry=disable
stlm tlm_0 set all telemetry=disable tstamp=disable
stlm tlm_0
```

Check for protocol version `0x10000`, SHMTI ID 0, `sensor_max` (DE 0)
and `sensor_avg` (DE 1). Each timestamp should advance between reads and
the maximum should be at least the average for the same sample. The final
inventory should show telemetry and timestamps disabled. Record the model,
kernel and firmware used alongside the UART output.

On Cfg2 FVP 11.32.5, the Apollo 6.18.5-rt3 kernel and Apollo-FVP SCP passed
the v2.3 discovery, inventory and enable/read/disable tests. This run used
the reference hardware DT and AAS root filesystem. The guest `stlm` matched
the binary in the Apollo image. Consecutive samples reported a maximum and
average of 216/123 and 244/131. Both timestamps advanced, and the final
inventory showed collection disabled.

The four-core Apollo QBox guest also passed all three v2.3 tests with its
own signed firmware, UKI and root filesystem. Two consecutive samples
reported 246/122 and 237/121. Linux registered the PL061 at 0x40750000
and confirmed a valid dm-verity root on slot A. The platform check
reported CL1 RPMsg attachment failure and PFDI timeouts.
[Guest verification](plan/arm-zena-css-v2.3-migration-ko.md#apollo-baremetal-이식-검증)

## QBox Native Sysroot/qboxconf

Build the QBox host-side native provider and generate the image `.qboxconf`
from an initialized `build/` BitBake shell:

```bash
MACHINE=apollo-qvp bitbake qbox-libqemu-native -c populate_sysroot
MACHINE=apollo-qvp bitbake qbox-apollo-qvp-native -c populate_sysroot
MACHINE=apollo-qvp bitbake nexios-image -c do_write_qboxboot_conf
```

The canonical QBox run config is:

```text
build/tmp/deploy/images/apollo-qvp/nexios-image-apollo-qvp.qboxconf
```

The deploy contract is the generated `.qboxconf` plus the native sysroot
provider. The deploy tree carries the run configuration; host executables,
libraries, modules, and data stay in native sysroot components.

| Field or path | Purpose |
| --- | --- |
| `provider.name` | Native provider recipe, currently `qbox-apollo-qvp-native`. |
| `provider.bindir` | Native sysroot component directory containing `platforms-vp`. |
| `provider.libdir` | Native sysroot component directory containing `libqbox.so` and libqemu libraries. |
| `provider.module_dir` | Native sysroot component directory containing QBox module `.so` files. |
| `provider.data_dir` | Native sysroot component directory containing QBox Lua platform data. |
| `sysroot.components_dir` | Yocto native sysroot components root. |
| `sysroot.recipe_sysroot_native` | Provider recipe native sysroot used by the runner. |
| `exe` | Relative executable path, currently `platforms-vp`. |
| `config` | Relative Lua entrypoint, currently `platforms/apollo/apollo-qvp.lua`. |
| `images` | Deploy image artifact names consumed by the runner. |

## Run

Run Apollo QVP through the Yocto deploy tree, generated `.qboxconf`, and
native sysroot provider:

```bash
./run_qbox_yocto.sh
```

For a file-backed dry run:

```bash
./run_qbox_yocto.sh --headless --dry-run
```

일반 실행은 QBox 시작 전에 deploy artifact 전체를 해시하지 않는다. 동일 초기
상태 FVP/QBox 비교처럼 실행 전 byte identity가 필요한 qualification에서만 다음
옵션을 추가한다.

```bash
./run_qbox_yocto.sh --headless --record-initial-state
```

이 옵션은 `OUT_DIR/initial-state.json`에 RSE/AP flash, OTP, provisioning
bundle, rootfs WIC와 EFI disk의 크기 및 SHA-256을 기록한다. 현재 rootfs WIC는
sparse 파일이어도 논리 크기 전체를 읽으므로 QBox 프로세스 시작 전에 수십 초가
걸릴 수 있다. 자동화에서는 `RUN_QBOX_RECORD_INITIAL_STATE=1`로 같은 동작을
요청할 수 있다.

v2.3 Baremetal 이미지의 `rse-otp-image.img`는 0바이트다. 첫 실행 전에
`FVP_CSS_ZENA_CFG2`를 공식 Cfg2 11.32.5 실행 파일의 절대 경로로 설정한다.
런처가 같은 빌드의 RSE ROM, flash, `combined_provisioning_message.bin`을
모델에 전달해 실행용 OTP를 생성한다. 같은 입력과 상태 디렉터리로 다시 실행하면
생성한 OTP를 재사용한다. 배포 디렉터리의 OTP는 빈 파일로 유지한다.

QVP의 RSE BL2는 SI CL0를 기동한 후 시스템 타이머로 최대 30초 동안 SCP의
SCMI Power Domain 응답을 기다린다. RSE UART의 `SCP ready. Power domain
protocol version = 0x20000`과 이어지는 `AP BL2 pre load complete`로 이
인계를 확인한다. CL0 UART에서도 `SCP started`를 확인할 수 있다.

`run_qbox_yocto.sh`는 기본적으로 다음 위치의 RSE Protected Storage 상태를
재사용한다.

```text
build/qbox-apollo-fvp/state/yocto-apollo-qvp/rse-flash-image.img
```

`--multi-session`이나 대시보드를 사용하면 기본 위치가 `$OUT_DIR/state`로
바뀐다. 출력 경로가 달라져도 상태를 재사용하려면 같은 `--rse-state-dir`을
지정해 순차 실행한다. 동시에 실행하는 모델은 각각 다른 상태 경로를 사용한다.

v2.3 Baremetal에서 플래시와 `rse-flash-image.img.runtime-otp`를 같은 잠금으로
관리한다. TF-M은 보호 저장소를 갱신하면서 OTP의 롤백 방지 카운터도 올린다.
이전 실행의 플래시와 최초 프로비저닝 시점의 OTP를 조합하면 카운터가 맞지
않아 EFI 변수를 다시 저장하게 된다. 프로비저닝 캐시인 `.otp/`는 초기값으로
유지하고 실행 중에는 별도 파일에 기록한다. `rse-flash-state.json`의
`runtime_otp`가 이 파일의 경로다. RSE의 Strata 모델도 완료된 쓰기를
즉시 파일 매핑에 반영한다. 이전에는 1,024건씩 모아 기록하는 동안 모델을
종료하면 플래시가 OTP보다 이전 상태로 남을 수 있었다.

상태를 백업하거나 이동할 때는 모델을 종료한 뒤 상태 디렉터리를 통째로
복사한다. 이전 형식은 첫 실행에서 실행용 OTP를 한 번 생성한다. 이미 쌍으로
관리하던 OTP가 누락되거나 검증에 실패하면 부팅을 중단한다. 이 경우 일치하는
백업을 복원한다. `--reset-rse-state`는 저장된 상태까지 초기화한다.

source RSE flash의 SHA-256 또는 크기가 바뀌더라도 저장소 schema, PS/ITS layout,
RSE OTP identity가 호환되면 새 firmware 영역과 기존 PS/ITS를 자동 병합한다.
`result.json`의 `rse_flash_state.action`은 이 경우 `storage-preserved`다. schema,
layout 또는 OTP identity가 바뀌면 state를 새 이미지에서 다시 생성한다. 구형
sidecar metadata는 compatibility fingerprint가 없으므로 한 번 refresh된다.

명시적으로 초기화하거나 일회성 pristine 상태를 사용할 때는 다음 옵션을 사용한다.

```bash
./run_qbox_yocto.sh --reset-rse-state
./run_qbox_yocto.sh --no-persistent-rse-state
./run_qbox_yocto.sh --rse-state-dir /path/to/state
```

U-Boot의 FWU Regular State까지 확인하고 종료하려면 다음과 같이 실행한다.
일반 부팅과 `--uboot-only` 모두 AP의 기본 스케줄링은 `MULTI`다.
명시한 AP 스케줄링 설정이 있으면 그 값을 사용한다.
v2.3에서는 AP가 FIP 인증서와 암호화된 이미지를 순서대로 처리한다.
`qbox-secure-console.log`에서 BL2의 이미지 ID와 BL31 인계를 확인할 수 있다.

```bash
./run_qbox_yocto.sh --headless --uboot-only --exit-after-pass
```

RSE boot flash의 기본 backend는 같은 QEMU CFI01 MemoryRegion을 RSE CPU와 외부
TLM initiator가 공유하는 `qemu-cfi-local`이다. 비교나 rollback이 필요할 때만
runner 뒤에 다음 옵션을 전달한다.

```bash
./run_qbox_yocto.sh --headless --uboot-only -- \
  --rse-flash-backend systemc-strata
```

새 erased PS/ITS의 cold 경로를 검증할 때는 persistent state를 명시적으로
초기화한다.

```bash
./run_qbox_yocto.sh --headless --exit-after-pass --uboot-only \
  --reset-rse-state
```

`result.json`의 `rse_flash_state.action`이 초기화를 나타내는지 확인하고, 다음
reuse 실행에서 PS/ITS before/after hash가 같아야 한다.

The QVP runtime output root should use:

```text
build/qbox-apollo-qvp/
```

Runtime success requires generated QBox evidence, not only a successful build.
Do not report QVP runtime success until `result.json`, `summary.txt`, and the
per-UART logs exist under the QVP runtime output directory.

## Compatibility Aliases

These names are allowed only as transition details:

- `apollo_fvp_full_system`: current QBox aggregate CMake target used by
  `qbox-apollo-qvp-native` through `QBOX_APOLLO_BUILD_TARGET`.
- `apollo-qvp.lua`: canonical QVP Lua entrypoint. A `.qboxconf`-declared
  compatibility Lua path is acceptable only while the config records it.
- `fvp-rd-aspen`: inherited machine override, native machine name, firmware
  recipe include, and existing RD-Aspen QBox environment prefix. QVP runtime
  scripts do not automatically fall back to FVP-named deploy artifacts; use an
  explicit command-line override when a compatibility artifact is intentional.
- `apollo-fvp`: historical source/configuration reference only. QVP deploy
  names must remain `apollo-qvp` or `qbox-apollo-qvp`.

Compatibility aliases must not replace QVP deploy-visible names.

## Blocker Classification

Use these statuses in reports:

| Status | Meaning |
| --- | --- |
| `blocked_disk_space_stoptasks` | BitBake stopped scheduling tasks when the available space or inode count fell below a configured `STOPTASKS` threshold. Record the affected filesystem and the observed value from that run. |
| `runtime_blocked_missing_artifacts` | Required QVP image files, `.qboxconf`, native sysroot provider files, or runtime logs are missing. |
| `runtime_unverified` | Build or deploy evidence exists, but no QVP `result.json` and UART logs have been inspected. |
| `compatibility_alias_in_use` | A documented alias such as `apollo_fvp_full_system` or `fvp-rd-aspen` is still present as an implementation detail. |

Current verification notes:

- Build and deploy evidence belongs under the shared `build/` directory.
- Native QBox provider artifacts belong in Yocto sysroot components; deploy
  contains the `.qboxconf` run configuration and image artifacts.
- QVP runtime success still requires generated `result.json`, `summary.txt`,
  and per-UART logs under `build/qbox-apollo-qvp/`.

To refresh the QBox provider and run config directly:

```bash
source layers/openembedded-core/oe-init-build-env build
MACHINE=apollo-qvp bitbake qbox-libqemu-native -c populate_sysroot
MACHINE=apollo-qvp bitbake qbox-apollo-qvp-native -c populate_sysroot
MACHINE=apollo-qvp bitbake nexios-image -c do_write_qboxboot_conf
./run_qbox_yocto.sh --headless --dry-run
```

Only run a bounded boot after the image artifacts, `.qboxconf`, native provider
artifacts, and dry-run command are valid.
