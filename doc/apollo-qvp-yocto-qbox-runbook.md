# Apollo QVP Yocto/QBox Runbook

Updated 2026-12-12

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

### Baremetal RSE and MCUboot

For an existing checkout, initialize the two firmware submodules from
the project root. The standard bootstrap script already does this for
new clones.

```bash
git submodule update --init -- hsoc-stack/components/system_mgmt/{rse-fw,mcuboot}
```

Use `apollo-qvp-v2.2.2` for RSE and `apollo-qvp-aas-v2.3` for MCUboot.
The superproject pins the exact commits. Switch to the branch in a
submodule before editing it. Leave the nested RSE submodules uninitialized.

| Path under `hsoc-stack/components/system_mgmt` | Repository | Upstream base |
|---|---|---|
| `rse-fw` | `cometzero/rse-fw` | Arm `rse_fw` tag `aas_v2.3` at `278175cc0cf5` |
| `mcuboot` | `cometzero/mcuboot` | MCUboot `tfm-2.3.0` at `3f229571c5aa` |

The QVP and FVP Baremetal `rse-fw` recipe uses `externalsrc` for the RSE source
and passes the adjacent MCUboot checkout to the same CMake build through
`MCUBOOT_PATH`. Both trees contribute to the BitBake compile signature.
The Apollo ports and the nine MCUboot patches are in Git. BitBake
fetches the other seven pinned repositories and patches them under
`${UNPACKDIR}`. Xen and `rse-fw-scripts-native` retain their release sources.

Select `arm/rse/automotive_rd/apollo-qvp` or `arm/rse/automotive_rd/apollo-fvp`
through `MACHINE`. Both ports derive from the v2.3 `css-aspen` platform.
QVP enables boot DMA, SCMI readiness polling and buffered Strata writes.
FVP keeps boot DMA off and acknowledges AP suspend notifications while
the RSE remains active.

After editing either tree, check the firmware and then build the full
image so the signed images, provisioning data and flash contents are
assembled together.

```bash
./yocto_build.sh --keep-conf --machine apollo-qvp rse-fw -c deploy
./yocto_build.sh --keep-conf --machine apollo-qvp
```

For FVP, replace `apollo-qvp` with `apollo-fvp` in both commands.
Check `TFM_PLATFORM`, `PLATFORM_HAS_BOOT_DMA`, `CMAKE_HOME_DIRECTORY` and
`MCUBOOT_PATH` in `build/tmp/work/apollo_qvp-poky-linux/rse-fw/*/build/CMakeCache.txt`
or the corresponding `apollo_fvp-poky-linux` directory to confirm the port and source paths.

### Yocto environment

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
- `apollo-qvp.dtb`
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

### QBox에서 RSE OTP 생성

v2.3 Baremetal의 기본 SE 부팅에는 FVP 설치나 환경변수 설정이 필요 없다.
배포된 `rse-otp-image.img`는 0바이트로 유지한다. 런처는 같은 빌드의 RSE ROM,
flash, `combined_provisioning_message.bin`을 사용해 다음 순서로 부팅한다.

1. 유효한 캐시가 없으면 QBox를 CM 상태와 Virgin TP 모드로 시작한다.
   임시 디렉터리에 64 KiB의 빈 OTP와 플래시 사본을 둔다.
2. RSE 펌웨어가 프로비저닝 메시지를 처리한다. SAM 설정 요청은 DMA-350
   트리거 4에서 응답하고, LCM은 보안 프로비저닝 진입과 수명 주기 전환에
   필요한 리셋을 요청한다. 무결성 검사기는 SRAM과 OTP의 0비트 수를 계산한다.
3. 런처는 `qbox-rse-provisioning.log`에서 DM 전환, SE 전환, BL2 검증,
   BL2 복호화 순서를 확인하고 OTP 크기, 수명 주기 필드와 BL1 해시 영역을
   검사한다. 실패한 사본은 캐시에 반영하지 않는다.
4. 실제 부팅은 SE 상태에서 새 QBox 프로세스로 시작한다. 최초 OTP와
   롤백 카운터가 갱신되는 실행용 OTP는 별도로 관리한다.

`result.json`의 `rse_otp_auto_provision.action`에서 새로 생성한 경우
`created`, 재사용한 경우 `reused`를 확인한다. `elapsed_s`는 이 단계의
호스트 경과 시간이며 Linux 부팅 시간과 별개다. 캐시 키는 ROM, flash,
프로비저닝 메시지의 SHA256으로 결정한다. 기존에 생성한 유효한 캐시도
재사용한다. 새로운 경로를 `--rse-state-dir`로 지정하면 기존 상태를
덮어쓰지 않고 첫 실행을 검증할 수 있다. `--no-persistent-rse-state`는
매번 프로비저닝한다. Xen은 사전 프로비저닝된 OTP를 사용한다.

QVP의 RSE BL2는 SI CL0를 기동한 후 시스템 타이머로 최대 30초 동안 SCP의
SCMI Power Domain 응답을 기다린다. RSE UART의 `SCP ready. Power domain
protocol version = 0x20000`과 이어지는 `AP BL2 pre load complete`로 이
인계를 확인한다. CL0 UART에서도 `SCP started`를 확인할 수 있다.

`run_qbox_yocto.sh`는 기본적으로 다음 위치의 RSE Protected Storage 상태를
재사용한다.

```text
build/qbox-apollo-fvp/state/yocto-apollo-qvp-rse-fw-v23/rse-flash-image.img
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
복사한다. 이미 쌍으로 관리하던 OTP가 누락되거나 검증에 실패하면 부팅을
중단한다. 이 경우 일치하는 백업을 복원한다.

기존 기본 경로 `build/qbox-apollo-fvp/state/yocto-apollo-qvp/`는 그대로 둔다.
v2.3용 경로를 처음 사용하면 새 상태를 생성한다. 이전 형식의 상태를
`--rse-state-dir`로 직접 지정하면 `rse_flash_state_incompatible`으로 중단한다.
이전 PS와 ITS를 바이트 단위로 새 구조에 합치지 않는다. 필요한 데이터가 있다면
기존 환경에서 서비스 API로 내보낸 뒤 새 환경에서 가져온다.

v2.3에서 PS와 ITS는 RSE 플래시 오프셋 `[0x03007000, 0x03107000)`을 공유한다.
상태 형식은 3이며 호환성 식별자는 `apollo-qvp-cfg2-rse-fw-aliased-its-v1`이다.
동일한 OTP와 저장소 형식에서 배포 이미지가 변경되면 이 1 MiB만 새 이미지에
복사한다. 이때 `rse-flash-state.json`의 `action`은 `storage-preserved`이다.
동일 형식이라도 OTP 지문이 다르면 `refreshed`로 재생성한다.
`--reset-rse-state`는 지정한 상태를 초기화하므로 필요한 데이터는 먼저 백업한다.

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

부팅 시간을 비교할 때는 실행 디렉터리의 `rd-aspen-result.json`에서
`progress_marker_first_hits`의 `elapsed_s`를 사용한다. `rse_first_image_slot`은
RSE 런타임 인계, `ap_bl2_start`는 AP 보안 콘솔의 첫 `NOTICE:  BL2: v` 출력,
`ap_bl31_handoff`는 AP BL2의 인증·복호화 완료 후 BL31 인계,
`primary_login_prompt`는 Linux 로그인 프롬프트가 처음 나타난 시점이다.
AP BL2는 `0x82000`의 공유 SRAM에서 실행된다. Peripheral NI-710AE는
고정 APUID에 대해 SRAM 전체의 Secure·Non-secure 읽기와 쓰기가 모두
허용될 때만 직접 AP 경로에 DMI를 부여한다. 그 외에는 각 요청의 권한을
검사한다. APU 설정 변경과 리셋은 다음 SystemC 델타에 DMI를 무효화한다.
Baremetal QVP용 TF-A는 AES 라운드 키의 32비트 정렬을 활용해 명령어 수를 줄인다.
현재 설정으로 펌웨어와 네이티브 QBox를 함께 빌드하고 일반 부팅을 시작하려면
다음 명령을 사용한다.

```bash
./yocto_build.sh --keep-conf --machine apollo-qvp
./run_qbox_yocto.sh
```

#### U-Boot 배너에서 Linux 첫 출력까지

2026-12-12에 4코어 Baremetal `apollo-qvp`로 측정했다. 아래는 실행별로
`U-Boot 2026` 배너부터 `Booting Linux on physical CPU`까지 호스트에서
UART를 50 ms 간격으로 관측한 구간 시간이다. 모두 슬롯 A로 부팅했다.
앞 세 열은 새 RSE 플래시를 사용했고 마지막 열은 직전 실행의 플래시와
실행용 OTP를 함께 복사해 사용했다. 각 열은 1회 측정값이며 호스트 부하에 따라 달라진다.

| 구간 | 변경 전 | 인덱스 갱신만 변경 | 최종 설정 첫 부팅 | 최종 설정 상태 재사용 |
|---|---:|---:|---:|---:|
| U-Boot → FWU Regular State | 12.86초 | 9.85초 | 10.25초 | 0.71초 |
| FWU → systemd-boot 호출 직전 | 2.51초 | 2.56초 | 2.51초 | 2.62초 |
| systemd-boot 호출 직전 → ExitBootServices | 12.71초 | 9.29초 | 4.02초 | 4.17초 |
| ExitBootServices → Linux 첫 출력 | 3.16초 | 3.16초 | 3.17초 | 4.12초 |
| **전체** | **31.24초** | **24.87초** | **19.95초** | **11.62초** |

U-Boot의 EFI 변수 호출을 별도로 계측했다. 새 플래시에서는 `Boot0000`,
`Boot0001`, `BootOrder` 두 번과 `PlatformLang` 저장에 약 11초가 걸렸다.
이어 U-Boot가 `LoaderEntryOneShot`을 영구 저장하고 systemd-boot가 읽고
삭제하면서 RSE의 보호 저장소를 다시 두 번 갱신했다.

- QVP Baremetal의 SMM Gateway는 비활성 인덱스를 PSA `set`으로 바로
  교체한다. 기존 활성 인덱스는 유지하고 쓰기에 성공한 뒤에만 전환한다.
- Apollo 제품용 U-Boot 스크립트는 같은 부팅에서 소비할 슬롯을 휘발성
  EFI 변수로 전달한다. 기존 영구 변수의 속성을 바꿀 수 없는 경우를 위해
  첫 쓰기가 실패하면 기존 NV 속성으로 재시도한다. 두 쓰기가 모두 실패하면
  해당 항목을 실행하지 않는다. 기본 슬롯과 대체 슬롯의 처리 방식은 같다.

U-Boot에서 Linux 첫 출력까지 Strata 통계의 `total_accesses` 증가량은
새 상태에서 약 99.3만 건에서 55.5만 건으로 줄었다. 상태를 재사용하자
약 4천 건만 발생했고, 플래시에 데이터를 다시 쓰지 않았다. 통계는 1,000건
단위로 수집했다. 이 구간의 측정에는 프로비저닝과 디스크 복사가 포함되지 않는다.
자동 부팅 중단 대기 2초, FWU 확인, systemd-boot와 dm-verity는 유지했다.

이전 상태 재사용·추적 실행에서 같은 구간은 28.99초였다. 아래 이전 측정
기록과 이번 측정은 통계 수집 주기와 호스트 부하가 달라 비교 시 주의가 필요하다.
최종 설정으로 단독 실행한 두 경우 모두 AP 4코어, dm-verity, CL1의
`RPMSG Endpoint: ATTACHED`, `ethsi1` 및 로그인 프롬프트를 확인했다.
로그인 후 기능 시험은 수행하지 않았다.

별도 재사용 시험에서는 Linux 첫 출력까지 11.32초가 걸렸다. 이 시점 이후에
두 번째 QVP를 함께 실행했고 첫 번째 QVP에서 `si-cl1: probe failed with error -19`와
SCMI 응답 시간 초과가 발생했다. 로그인 프롬프트는 출력됐으나 RPMsg 연결에
실패했다. 같은 초기 상태로 단독 실행한 결과가 표의 마지막 열이다.

슬롯 B는 WIC 사본의 `misc` 슬롯 값과 CRC를 바꿔 검증했다. U-Boot가 B를
선택하고 Linux가 `root=PARTLABEL=rootro_b`로 부팅했다. 별도 사본에서 A의
EFI 별칭을 제거한 경우에도 대체 슬롯 B로 로그인까지 진행했다.
기존 NV 속성의 `LoaderEntryOneShot`을 미리 설정한 시험에서는 첫 쓰기에
`invalid parameter`가 한 번 출력됐다. NV 속성으로 재시도한 뒤 선택한 A의
`rootro_a`로 부팅했다. 이때 갱신된 상태로 다음 부팅에서 FWU Regular State까지
확인했으며 RSE 플래시 쓰기는 0바이트였다.

#### 이전 측정 기록 — U-Boot에서 Linux 로그인까지

4코어 Baremetal QVP에서 `./run_qbox_yocto.sh --headless --multi-session --exit-after-pass --copy-disks`로
부팅했다. 각 실행에 전용 `--out-dir`과 `--rse-state-dir`을 지정했다.
아래 시간은 2026-12-12에 호스트에서 `platforms-vp` 시작 후 UART를
50 ms 간격으로 관측한 값이다. 디스크 준비와 최초 OTP 생성 시간은 제외했다.

| 모델 시작부터 각 단계까지 | 변경 전 | 변경 후 기본 설정 | 변경 후 RSE 상태 재사용·추적 |
|---|---:|---:|---:|
| U-Boot 배너 | 14.66초 | 15.41초 | 14.95초 |
| FWU Regular State | 49.69초 | 26.67초 | 27.56초 |
| ExitBootServices | 77.47초 | 41.25초 | 40.67초 |
| Linux 첫 출력 | 80.73초 | 45.52초 | 43.94초 |
| initramfs `/init` | 86.72초 | 51.57초 | 47.98초 |
| dm-verity SHA-256 | 104.66초 | 68.98초 | 60.99초 |
| systemd 환영 메시지 | 115.27초 | 74.51초 | 66.43초 |
| Linux 로그인 프롬프트 | 190.94초 | 120.04초 | 117.19초 |

U-Boot 배너에서 로그인 프롬프트까지 176.29초에서 104.63초로 약 40.6% 단축됐다.
변경 전에는 로그인까지 진행했으나 CL1 연결에 실패했다. 변경 후 두 실행은
모두 슬롯 A에서 AP CPU 4개와 dm-verity SHA-256, `remoteproc` 연결,
`RPMSG Endpoint: ATTACHED`, `ethsi1` 생성과 로그인 프롬프트를 확인했다.
각 조건은 한 번씩 측정했다. 변경 전에는 플래시 통계와 호스트 CPU 표본을
수집했다. 실행마다 호스트 부하와 추적 조건이 달라 개별 수정의 기여도는
전체 시간 차이만으로 구분할 수 없다.

- RSE의 QVP 전용 CFI 드라이버는 256바이트 페이지 안의 연속된 워드를
  한 번에 프로그램한다. 바이트 단위의 양 끝 처리, 상태 검사와 읽기 모드
  복원은 유지한다. 5,000회 단위로 집계한 `ExitBootServices` 시점의
  누적 플래시 접근은 약 377.5만 회에서 102.5만 회로 줄었다. 이 수치는
  새 RSE 상태로 플래시 통계를 수집한 EFI 정렬 수정 전의 비교 실행에서 얻었다.
- QVP의 `systemd-stub`은 UKI 내부 arm64 커널을 2 MiB 경계에 적재한다.
  기존 4 KiB 단위 할당에서는 이미지 구성에 따라 Linux EFI stub의 64 KiB
  정렬 검사에 실패했다. 2 MiB는 현재 커널의 `MIN_KIMG_ALIGN`을 충족해
  정렬 문제로 인한 커널 재배치를 피할 수 있다.
- Linux와 사용자 공간 실행 중에는 QEMU의 포인터 인증 연산에 CPU 시간이
  집중됐다. libqemu는 QARMA3의 16개 셀을 병렬 치환하고, 두 QARMA 방식
  모두 열 혼합 연산을 64비트 단위로 계산한다. 역방향 라운드에는 순방향에서
  계산한 tweak을 재사용한다. 기존 구현과 QARMA3·5 각각 100만 건을 비교했고
  AArch64 게스트에서 `PACGA`의 상위 32비트도 확인했다.
- CL1은 AP의 attach 요청을 받으면 384 KiB 공유 영역을 지우고 리소스
  테이블을 복원한 뒤 메모리 배리어를 거쳐 ACK를 보낸다. 정렬과 크기를
  빌드 시 검사하고 64비트 저장 명령을 사용해 쓰기 횟수를 393,216회에서
  49,152회로 줄였다. QVP의 `arm_si_rproc` 모듈은 ACK를 최대 2초까지
  기다린다. 응답을 받는 즉시 다음 단계로 진행한다. MHU 도어벨의
  요청(`0x8`)부터 ACK(`0x4`)까지 걸린 모델 시간은 변경 전 진단 실행에서
  5.96초, 변경 후 상태 재사용 실행에서 0.70초였다. 기존 100 ms 한도에서는
  AP가 응답을 받기 전에 probe가 `-19`로 종료됐다.

이 검증은 QBox 부팅 판정 범위다. 로그인 이후의 안전 진단이나 FVP 및
실리콘 성능 검증은 포함하지 않는다. 보안 콘솔의 SMMGW 로깅 서비스 탐색
실패와 SEPROXY 삭제 응답 `-140`은 변경 전후에 남아 있다.

#### AP 공유 SRAM과 RSE 플래시 최적화 후 U-Boot 측정

2026-12-12에 4코어 Baremetal QVP에서 AP `MULTI`로 측정했다. 시간은
`platforms-vp` 시작부터 각 UART 메시지를 처음 확인할 때까지의 호스트
경과 시간이다. 디스크 복사와 OTP 프로비저닝은 제외했다. 세 실행 모두
`--headless --multi-session --exit-after-pass --copy-disks --uboot-only`로
실행했고, 각각 독립된 실행 디렉터리와 RSE 상태 사본을 사용했다.

| 실행 조건 | AP BL2 | BL31 인계 | U-Boot 배너 | FWU Regular State |
|---|---:|---:|---:|---:|
| 플래시 통계와 NI 추적, 새 상태 | 10.82초 | 14.34초 | 15.00초 | 47.52초 |
| 기본 설정, 새 상태 | 10.93초 | 14.20초 | 14.90초 | 48.39초 |
| 기본 설정, 첫 실행의 RSE 상태 재사용 | 10.86초 | 15.19초 | 15.74초 | 51.55초 |

NI 추적에서 APUID 0이 `0x0–0xfffff`에 대한 DMI를 받았다. 같은 DMI 설정으로
RSE 플래시 드라이버를 바꾸기 전에는 FWU까지 147.03초가 걸렸다. QVP용
TF-M은 4 KiB 섹터 삭제에 CFI 블록 삭제 명령을 사용한다. 정렬된 구간은
32비트 단위로 읽고 쓰며, 앞뒤의 비정렬 구간은 바이트 단위로 처리한다.
5,000건 단위로 기록한 RSE 플래시 누적 접근 횟수는 FWU 시점 기준으로
약 966.5만 건에서 238만 건으로 줄었다.

세 실행 모두 RSE 측정 부팅, SI CL1의 4코어 PFDI 서비스 준비, BL31·BL32·BL33
적재와 FWU Regular State를 확인했다. 이 구간에서 PFDI 타임아웃은 없었다.
보안 콘솔에는 기존 SMMGW 로깅 서비스 탐색 실패와 SEPROXY 삭제 응답
`-140`이 남았다. 이 시험은 U-Boot에서 종료하므로 Linux와 RPMsg 검증은
포함하지 않는다.

#### AP 공유 SRAM 최적화 이전의 RSE부터 AP BL2까지의 부팅 시간

2026-12-12에 4코어 Baremetal을 `./run_qbox_yocto.sh --headless`로
실행했다. AP와 SI CL0·CL1은 모두 `MULTI`를 유지했다. 아래 수치는 모델
프로세스 시작부터 각 UART 메시지를 처음 관측할 때까지의 호스트 경과 시간이다.
OTP 프로비저닝과 디스크 복사 시간은 제외했다. 세 실행은 각자 새 플래시
사본과 같은 빌드에서 생성한 OTP 캐시를 사용했다.

| 관측 지점 | 변경 전 | 1차 | 2차 | 3차 |
|---|---:|---:|---:|---:|
| RSE `Platform init done` | 34.24초 | 1.15초 | 1.16초 | 1.14초 |
| RSE `SCP ready` (SI CL0 응답) | 71.87초 | 9.85초 | 9.16초 | 9.07초 |
| SI CL1 `PFDI service ready` | 72.25초 | 10.33초 | 9.54초 | 9.98초 |
| AP BL2 버전 출력 | 89.62초 | 17.75초 | 17.04초 | 17.17초 |
| AP BL2 `Booting with partition FIP_A` | 89.98초 | 18.08초 | 17.36초 | 17.50초 |

RSE에서 이미지 4·3·2·0의 키 해시와 슬롯, BL2 측정, NI-710AE 7개 뱅크
설정을 확인했다. 세 실행은 FIP 선택 후 SIGTERM으로 종료해 전체 실행 결과에
`qbox_platform_failed:-15`가 기록됐다. 별도 DMA 추적 실행에서는 4개 복사 완료와
SCMI 전원 알림 구독까지 확인했다. 이 실행을 28초까지 연장하자 기존 AP 코어
1~3의 PFDI 모니터 타임아웃이 다시 나타났다. 이 측정은 Linux 로그인과
PFDI 정상 동작을 검증하는 시험을 포함하지 않는다.

같은 조건에서 TF-A가 동일한 메모리 영역과 테이블 레벨의 변환 속성을
재사용하도록 변경했다. AP BL2 버전 출력까지 15.25초, 14.65초, 15.30초가
걸려 평균이 17.32초에서 15.07초로 줄었다. 세 번 모두 SI CL1의
`PFDI service ready (4 CPUs)`와 AP BL2의 FIP_A 선택을 확인하고 종료했다.
별도 AP 실행 추적에서 첫 BL2 로그까지 `xlat_desc()` 호출은 2,305회에서
15회로 줄었다. 변경 전후 BL2 오브젝트에 같은 메모리 맵을 입력한
AArch64 단독 시험에서 변환 테이블 15개와 테이블별 영역 수가 일치했다.

#### 초기 부팅 최적화 이전의 전체 부팅 측정

2026-12-12에 같은 호스트에서 4코어 `apollo-qvp` 두 개를 동시에 시작해
펌웨어 변경 효과를 측정했다. 두 실행은 같은 QBox, AP `MULTI`, 같은 디스크와
BL32·BL33 암호문을 사용했다. 재생성한 FIP에서 서명된 BL2와 BL31의 해시는
달랐다. 따라서 전체 로그인 시간은 두 배포 펌웨어 간 측정값이고, BL32 적재
시간은 같은 암호문을 처리한 구간의 측정값이다. U-Boot와 Linux 행은 모델 프로세스 시작부터
해당 UART 메시지가 처음 나타날 때까지의 호스트 경과 시간이다. BL32 행은
BL2가 해당 이미지를 읽기 시작해 적재 완료 메시지를 출력할 때까지다.

| 측정 구간 | 기존 펌웨어 | 수정 펌웨어 |
| --- | ---: | ---: |
| BL32 적재(AES-GCM 복호화 포함) | 27분 23초 | 16분 53초 |
| U-Boot FWU Regular State | 68분 19초 | 55분 17초 |
| Linux 로그인 | 70분 20초 | 57분 25초 |

양쪽 Linux에서 CPU 4개와 dm-verity SHA-256을 확인했다. 각 조건은 한 번씩
측정했다. 최종 Yocto 패키지를 같은 호스트에서 별도로 실행했을 때는
기본 `MULTI`로 U-Boot Regular State까지 40분 15초, Linux 로그인까지
42분 8초가 걸렸다. 호스트 부하와 동시 실행 수는 절대 시간에 영향을 준다.
두 비교 실행과 최종 실행에서 CL1 remoteproc probe 오류 `-19`와 PFDI timeout이
발생했다. 전체 시스템 검증에 필요한 `RPMSG Endpoint: ATTACHED`는 관측되지 않았다.
최종 실행은 로그인 후 200초 동안 더 관찰한 뒤 종료했다. 이 기간에 SI CL0의
`duplicate_event()` assertion은 발생하지 않았다.

초기 최적화 전 4코어 release 펌웨어에서 AP `COROUTINE`을 적용한
`--uboot-only --exit-after-pass` 실행은 U-Boot FWU Regular State까지
13분 57초가 걸렸다.

동일한 가속 설정으로 서명된 전체 Linux를 실행한 실험에서는 CPU 4개와
systemd 기동 후 SI CL0 펌웨어의 이벤트 풀 128개가 고갈됐다.
`duplicate_event()`가 `FWK_E_NOMEM`으로 멈추고 네 AP 코어가 BL31에서
각각 PFDI 응답을 기다려 로그인이 진행되지 않았다. 이벤트를 누적시킨
발행자는 이 시험에서 식별하지 못했다.

v2.3 Baremetal에서는 RSE BL2의 DMA-350이 플래시를 읽을 수 있도록
런처가 `systemc-strata`를 RSE 시스템 버스에 연결한다. 이전 펌웨어의
`qemu-cfi-local`은 CPU 전용이라 부팅 DMA에 사용할 수 없다.
읽기 전용 RSE ROM에는 QEMU ROMD를 적용하고 쓰기는 TLM에서 거부한다.
MCUboot는 기존 RAM 버퍼에서 AES-CTR을 64 KiB씩 처리한다.
AP BL2는 정렬된 GPT 데이터를 `memcpy16`으로 읽고 `CRC32X`로 검사한다.

새 erased PS/ITS의 cold 경로를 검증할 때는 persistent state를 명시적으로
초기화한다.

```bash
./run_qbox_yocto.sh --headless --exit-after-pass --uboot-only \
  --reset-rse-state
```

`result.json`의 `rse_flash_state.action`이 초기화를 나타내는지 확인하고, 다음
실행의 `action=reused`와 `storage_regions.its.before_sha256`이 직전 종료 시
`after_sha256`과 일치하는지 확인한다. 게스트가 기록하면 실행 중 해시는 달라질 수 있다.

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
