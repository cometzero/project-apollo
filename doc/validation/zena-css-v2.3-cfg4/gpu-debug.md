# Arm Zena CSS v2.3 Cfg4 GPU 디버깅

2026-12-27 · RD-Aspen Cfg4 Baremetal · AP 4코어 · [QVP CSF 비교와 FVP turbo 시험](gpu-csf-compare.md) · [후속 TODO](gpu-debug-todo.md)

**AP의 Iris 중단점과 GDB로 Panthor를 추적하고, GenericTrace로 GPU 인터럽트와 DMI를 수집할 수 있다.** 가장 유용한 추가 관측 경로는 Linux tracefs다. `opencl-helloworld`를 세 번 실행해 모두 GPU 결과 `1234`를 받았고 세 번째 실행에서 [CSF 펌웨어 이벤트 59건](gpu-csf-events.csv)을 확보했다. Iris에서 CSF MCU와 셰이더 코어에 해당하는 실행 대상은 찾지 못했다. GPU MMIO 읽기·쓰기 이벤트는 목록에 있었으나 수신되지 않았다.

## OpenCL과 CSF 펌웨어 타임라인

동일한 fast 부팅에서 Rusticl이 `Mali-TMEx MC4 (Panfrost)`, 장치 유형 `GPU`를 선택했다. 세 실행 모두 종료 코드 0이다. 이후 Linux `Power down`, RSE `System shutdown complete`, FVP 종료 코드 0을 확인했다. [AP UART](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/console.log) · [RSE UART](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/runfvp_log_smd.rse_pl011_uart.txt) · [GPU 트레이스](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/gpu.trace) · [집계 대조](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/audit.log)

| 실행 | Linux IRQ 45 누적값 | FVP `IRQ_AW0` SET / CLEAR | GPU 트레이스 행 | 결과 |
|---|---|---|---|---|
| [GDB 제출 중단점](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/hello.txt) | 6 → 35 | 28 / 28 | 194~386 | PASS, 1234 |
| [CSHWIF 이벤트 단독](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/timeline.txt) | 35 → 66 | 30 / 30 | 387~548 | PASS, 1234, 상태 변경 12건 |
| [CSF 이벤트 7종](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/csf.txt) | 66 → 95 | 29 / 29 | 549~703 | PASS, 1234, 이벤트 59건 |

Linux의 공유 IRQ 처리 횟수와 모델의 신호 전환 횟수는 관측 위치와 구간 경계가 다르다. 두 숫자의 차이만으로 누락이나 중복을 판정할 수 없다. 세 번째 구간에서 나온 첫 100만 회 메모리 접근 통계는 DMI 사용 읽기 903,730회, 쓰기 96,063회, DMI 미사용 읽기 152회, 쓰기 55회였다. 모델 누적 통계이며 개별 커널의 사용량으로 환산할 수 없다. `INFO_GpuDmiFailed`는 DMI 획득 실패를 뜻하며 이 실행의 계산은 완료됐다.

### 59개 이벤트에서 확인한 범위

| 이벤트 접미사 | 건수 | 관측 |
|---|---:|---|
| `cs_user_db` | 1 | CSG 1, CS 0의 사용자 도어벨 |
| `cs_state_change`, `csg_state_change` | 10 + 10 | 그룹 0과 1, 스트림 0 |
| `cshwif_state_change` | 12 | CSHWIF 0과 CSG 0, CSHWIF 1과 CSG 1의 조합 |
| `cs_acquire_iter`, `cs_release_iter` | 3 + 3 | CSG 1, CS 0, iter 0에서 type 1 → 2 → 0 순으로 획득하고 같은 순서로 반납 |
| `iter_state_change` | 20 | iterator별 상태 변화 |

두 CSHWIF 번호를 관측했지만 같은 시간에 셰이더 두 개가 실행됐는지는 확인할 수 없다. [CSV](gpu-csf-events.csv)의 `linux_time_s`는 커널이 기록한 시각이다. `timestamp`와 `cycle_counter`는 펌웨어 이벤트에서 받은 원시 값이다. 열이 비어 있으면 해당 이벤트에 그 필드가 없다는 뜻이다. 숫자 상태의 의미를 임의로 정하지 않았다.

### 게스트에서 재현

root로 로그인한 뒤 별도 tracefs 인스턴스에서 아래 명령을 실행한다. `panthor_fw_log_enable=N`에서도 동작했다. `panthor_trace.c`의 `panthor_fw_trace_reg_mask()`가 펌웨어 추적을 켜고 `panthor_fw.c`의 `fw_trace_fn()`이 타임라인 버퍼를 읽는다. 이 경로는 텍스트 fwlog와 독립적으로 시험할 수 있다.

```sh
(
  set -e
  . /etc/profile.d/opencl_rusticl_config.sh
  I=/sys/kernel/debug/tracing/instances/cfg4csf-$$
  mkdir "$I"
  trap 'echo 0 > "$I/tracing_on"; echo 0 > "$I/events/panthor_unstable/enable"; rmdir "$I"' EXIT
  echo 0 > "$I/tracing_on"
  for e in cs_user_db cs_state_change csg_state_change cshwif_state_change \
           cs_acquire_iter cs_release_iter iter_state_change
  do
    echo 1 > "$I/events/panthor_unstable/panthor_csffw_tl_event_$e/enable"
  done
  echo 1 > "$I/tracing_on"
  grep panthor-aw-irq /proc/interrupts
  echo begin > "$I/trace_marker"
  opencl-helloworld
  sleep 1
  echo end > "$I/trace_marker"
  echo 0 > "$I/tracing_on"
  grep panthor-aw-irq /proc/interrupts
  cat "$I/trace"
)
```

처음에는 `cshwif_state_change` 하나로 확인할 수 있다. 첫 OpenCL 실행에는 Rusticl 초기화 시간이 추가된다. 연산과 드라이버의 기존 검증 범위는 [OpenCL](opencl.md)과 [Panthor](panthor.md)에 정리돼 있다.

## 재현 기준

- 참조 체크아웃은 `/srv/arm/arm-auto-solutions`의 `arm-zena-css@aaaf6037cfc1`, `sw-ref-stack@13cdb120e04a`다. [GPU 설계](../../../arm-zena-css/documentation/topics/design/gpu.md)와 [v2.3 실행 가이드](../../../arm-zena-css/documentation/topics/user_guide/reproduce.md)를 기준으로 삼았다.
- `build-cfg4/conf/local.conf`는 `MACHINE=fvp-rd-aspen`, `RD_ASPEN_VARIANT=cfg4`, `PC_CPUS_COUNT_DEFAULT=4`다. 배포된 `aas-image-fvp-rd-aspen.fvpconf`의 실행 파일과 Crypto 플러그인을 사용했다. AP/RSE flash, OTP, WIC, capsule disk와 UART 출력은 별도 디렉터리에 두고 SSH 포워딩을 해제했다. UART와 Iris는 루프백에서만 열었다.
- 모델은 `FVP_Zena_CSS_Cfg4` 11.32.zena_public+5 (11.32.5), SHA-256 앞 12자 `64e42cabd4a1`이다. 홈에 설치된 동명 모델은 `c0cf94d0f1f0`으로 파일 해시가 다르다. 버전과 `--list-params` 출력은 일치했다. [입력 해시](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/input.sha256) · [OpenCL 세션 실행 인자](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/args.txt)
- Apollo의 [lite-cornea 레시피](../../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-devtools/lite-cornea/lite-cornea-native_git.bb)가 빌드한 `cornea`는 [Linaro lite-cornea](https://github.com/Linaro/lite-cornea) `eebf9124814b`다. [루트 런처](../../../run_fvp.sh)의 `--debug`는 `apollo-qvp`로 제한돼 있어 참조 FVP를 직접 실행했다. Apollo의 커널·펌웨어는 섞지 않았다.

## GPU 파라미터

참조 `.fvpconf`에는 `vc.gpu.*` 재정의가 없다. 다음 7개는 모두 초기화 시 결정되며 `-C vc.gpu.<이름>=<값>`으로 지정한다. [실행 파일의 GPU 관련 112개 항목](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/gpu-params.txt)

| 이름 | 기본값 | 범위와 해석 |
|---|---|---|
| `mode` | `fast` | `fast`, `turbo`. 기준 실행은 fast다. |
| `turbo_threads` | 0 | 0~64. 4를 지정하면 GPU 초기화 메시지와 Iris 값은 일치하지만 이후 Stream ID 인코딩과 충돌한다. [실행 결과](gpu-csf-compare.md) |
| `slices` | 4 | 1~8. 기준 실행에서 4를 읽었다. 변경 시 자원 할당 마스크도 검토해야 한다. |
| `revision` | `r0p0` | 하드웨어 리비전. 초기화 메시지에서 `Mali_MagniAE-r0p0`를 확인했다. |
| `labeller_encoding_spec` | `ExtendedID[7:0]=StreamID[7:0]` | GPU 트랜잭션의 StreamID 인코딩 |
| `altmodel` | 빈 문자열 | 대체 모델 라이브러리 경로. 호환 라이브러리와 ABI는 미확인이다. |
| `altcmdline` | 빈 문자열 | 지정하면 `mode`를 무시한다. 공개된 내부 명령 목록은 확인하지 못했다. |

그 밖에 `vc.gpu_label` 2개, `vc.gpu_smmu` 54개, `vc.gpu_smmu_normalizer` 1개, `ros.clk_control.gpu_scc` 48개가 있다. normal/protected NSAID는 모두 0이다. SMMU 오류를 추적하는 `all_error_messages_through_trace`는 기본 0이고 normalizer의 `diagnostics`는 0~4다. [SMMU 트레이스 소스](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/smmu-events.txt) 중 `smmu_initial_transaction`은 [거래 ID와 StreamID 등](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/smmu-initial-fields.txt)을 제공한다. 활성 변환과 페이지 테이블 워크 여부는 별도 트래픽으로 판정해야 한다.

## Iris와 트레이스 사용법

아래 경로는 이 워크스페이스 루트 기준이다. 새 세션마다 포트를 확인한다. `.fvpconf`에는 플래시 쓰기 경로인 `fnameWrite`도 있으므로 원본을 복제할 때 읽기·쓰기 경로를 함께 옮긴다.

```bash
B=/srv/arm/arm-auto-solutions/build-cfg4
FB="$B/tmp/sysroots-components/x86_64/fvp-rd-aspen-native/usr/bin"
F="$FB/FVP_Zena_CSS_Cfg4"
L="$PWD/build/tmp/sysroots-components/x86_64/lite-cornea-native/usr/bin/cornea"
G=component.RD_ASD.vc.gpu
P=17145
"$F" --version
"$F" --list-params | grep '^vc\.gpu\.'
"$F" --list-instances | grep 'RD_ASD.vc.gpu '
"$F" --plugin "$FB/ListTraceSources.so" --cyclelimit 1 > trace-sources.txt
"$F" --plugin "$FB/GenericTrace.so" -l | grep '^TRACE.GenericTrace\.'
```

기존 Cfg4 실행 인자에 다음 옵션을 추가한다. `-I`는 Iris 서버를 기동하고 정지 상태로 기다린다. 부팅 초기에 중단점을 설치하려면 `-R`을 생략한다. `-p`는 포트를 출력하고 `-i`는 반복할수록 Iris 로그가 늘어난다. `-A`는 원격 접속 허용이므로 사용하지 않았다. 디버그 서버가 켜지면 `--cyclelimit` 등의 제한은 무시되므로 호스트에서 실행 기한을 둔다. [모델 도움말](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/help.txt)

```bash
-I --iris-port 17145 -p \
--plugin "$FB/GenericTrace.so" \
-C 'TRACE.GenericTrace.trace-sources=RD_ASD.vc.gpu.*' \
-C TRACE.GenericTrace.trace-file=gpu.trace \
-C TRACE.GenericTrace.trace-file-limit=134217728 \
-C TRACE.GenericTrace.print-timestamp=1 \
-C TRACE.GenericTrace.flush=1 -C TRACE.GenericTrace.verbose=1
```

`trace-file-limit`에 도달하면 시뮬레이션이 중단된다. 긴 실행에서는 `INFO_Irq`, `INFO_WriteRegister` 등 필요한 소스만 쉼표로 나열한다. `print-timestamp`는 호스트 시간이다. 모델 시간은 별도 실행에서 확인한 `-C TRACE.GenericTrace.simulated-timestamp=1`로 기록한다. 디버거 정지와 매 이벤트 flush가 있는 실행으로 성능을 평가하지 않는다.

```bash
"$L" -p "$P" child-list "$G"
"$L" -p "$P" register-list "$G"
"$L" -p "$P" register-read "$G" slices
"$L" -p "$P" event-sources "$G"
"$L" -p "$P" event-fields "$G" INFO_WriteRegister
"$L" -p "$P" event-fields "$G" INFO_Irq
```

Iris에서는 이름 앞에 `component.`가 필요하다. GenericTrace에서는 `RD_ASD.`로 시작한다. [12개 이벤트](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/gpu-event-sources.txt)는 다음 네 종류로 나뉜다.

| 관측 대상 | 소스 | 판단할 수 있는 내용 |
|---|---|---|
| MMIO | `INFO_ReadRegister`, `INFO_WriteRegister` | 오프셋, 이름, 값, 쓰기 전후 값. 실제 기록되는 이름과 범위를 먼저 확인한다. |
| 리셋과 IRQ | `INFO_Reset`, `INFO_AccessInReset`, `INFO_Irq` | 리셋 시작·종료, 리셋 중 접근, IRQ 이름과 SET/CLEAR |
| 메모리 | `INFO_GpuDmiAcquired`, `INFO_GpuDmiFailed`, `INFO_GpuDmiRevoked`, `INFO_GpuStatsMemoryAccess` | 직접 메모리 접근 권한·범위·회수, 100만 접근 단위 통계 |
| 잘못된 접근 | `WARN_AccessToUnimplementedRegister`, `WARN_ReadToWriteOnlyRegister`, `WARN_WriteToReadOnlyRegister` | 미구현 레지스터, 쓰기 전용 읽기, 읽기 전용 쓰기 |

## AP에서의 실측과 재현

### Linux 진입

참조 이미지의 Linux는 `6.18.24-rt3-yocto-preempt-rt`이며 `CONFIG_DEBUG_INFO=y`, `CONFIG_RANDOMIZE_BASE=n`, `CONFIG_DRM_PANTHOR=m`이다. 빌드 디렉터리의 `arch/arm64/boot/Image`와 배포된 `Image-fvp-rd-aspen.bin`을 바이트 단위로 대조했다.

첫 부팅에서 리셋 시점의 기본 공간으로 지정한 `start_kernel` 중단점은 [미적중](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/iris-boot.log)이었다. Linux가 실행 중일 때 [AP PC_MEMSPACE](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/pause.log)는 1로 `Hyp`에 해당했다. 같은 이미지로 `vc.gpu.mode=turbo`, `vc.gpu.turbo_threads=4`를 지정한 별도 부팅에서 주소 공간을 `Hyp`로 지정하자 [Iris 중단점](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/turbo/iris-boot.log)과 [GDB](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/turbo/gdb-start.log) 모두 CPU0의 `start_kernel`에서 `0xffff8000812a09a8`을 보고했다. `init/main.c:913`, PC, SP, X0~X2와 명령어를 읽었다. 상위 프레임 언와인드는 중간에 중단됐다. 이 디버깅 실행은 여기서 종료했다. 이후 [OpenCL 비교 시험](gpu-csf-compare.md)에서 같은 4스레드 설정은 Panthor 초기화 중 중단됐다.

이미 정지한 모델에서 아래 순서로 재현한다. 포트와 `vmlinux`는 매 실행의 값을 사용한다. 이 빌드에서 AP CPU0의 이름은 `component.RD_ASD.css.app00.cluster.cpu0`이다.

```bash
K=$B/tmp/work/fvp_rd_aspen-poky-linux/linux-yocto-rt/6.18.24+git/linux-fvp_rd_aspen-preempt-rt-build
S=$B/tmp/work-shared/fvp-rd-aspen/kernel-source
AP=component.RD_ASD.css.app00.cluster.cpu0
M=$PWD/build/qbox-apollo-qvp/cfg4-iris-20261227/manifest.json
python3 scripts/debug/local_debug_iris.py --port "$P" --manifest "$M" \
  --break linux:start_kernel --memory-space Hyp --run --timeout 550
gdb-multiarch -nx -q -batch "$K/vmlinux" \
  -ex "set substitute-path /usr/src/kernel $S" \
  -ex 'set remote noack-packet off' \
  -ex "target remote | $L --port $P gdb-proxy $AP" \
  -ex 'info registers pc sp x0 x1 x2' -ex 'info line *$pc' \
  -ex 'x/6i $pc' -ex 'bt 5' -ex disconnect
```

[로컬 매니페스트](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/manifest.json)가 없으면 아래 예시를 참고해 실행 전에 만든다. `iris_python`을 설치본의 `Iris/Python` 절대 경로로 바꾸고, 빌드를 바꾸면 `$K/System.map`의 `start_kernel`로 주소도 갱신한다. 이 검증은 수동 Iris/GDB 세션이며 루트 런처의 자동 probe 판정과 구분한다.

```json
{
  "iris_python": "/path/to/FVP/Iris/Python",
  "components": {
    "linux": {
      "target": "component.RD_ASD.css.app00.cluster.cpu0",
      "symbols": {"start_kernel": "0xffff8000812a09a8"}
    }
  }
}
```

### Panthor 모듈과 Linux 디버깅 옵션

모듈의 메모리 할당 시작과 `.text` 시작은 다를 수 있다. 첫 실행에서 [do_init_module](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-probe.log)로 얻은 할당 시작은 `0xffff800079819000`, 실제 `.text`는 `0xffff80007981a420`이었다. 할당 시작을 사용한 첫 초기화 중단점은 빗나갔다. 이 차이 `0x1420`은 빌드마다 달라질 수 있다. 게스트에서 아래 값을 읽어 [심볼 재배치 결과](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/offline.log)와 대조한다.

```sh
cat /sys/module/panthor/sections/.text
grep -wE 'panthor_gpu_init|panthor_ioctl_group_submit|panthor_ioctl_xgs_queue_submit|panthor_gpu_irq_raw_handler' /proc/kallsyms
cat /sys/module/panthor/parameters/panthor_fw_log_enable
ls -l /sys/kernel/debug/dri/0/fwlog/
cat /sys/kernel/debug/dri/0/job_timeout_ms
grep '^panthor' /sys/kernel/debug/tracing/available_events
grep 'panthor-aw-irq' /proc/interrupts
```

- GDB에서는 `add-symbol-file <panthor.ko 경로> <.text 주소>`를 사용한다. 모듈 초기화 이전에 멈추려면 `do_init_module`의 X0에서 `struct module`을 읽고, 동일 빌드의 섹션 배치로 재배치한 중단점을 설정한다. AP 4개에 걸고 실제 적중한 CPU에 붙는다.
- [첫 실행의 UART](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/console.log)에서 `650900000.gpu`, GPU ID `0xf0e0c`, shader mask `0x1010101`, CSF interface `v2.2.0.0`, firmware git `49d01358e9fd`를 확인했다. `mali_csffw.bin` SHA-256은 `1a2b8525aff63d8cc9fde4fd51eac26b2011491b8a2d9a8b111c41b6ec76ae48`로 [이전 QVP 입력](../../../build/qbox-apollo-qvp/tmex-cts-62/firmware-before.sha256)과 같다.
- `panthor_fw_log_enable=N`이고 커널도 로그 패치를 생략했다. `fwlog/{log,verbosity,enable_mask,auto_emit_ms}`가 보이는 것만으로 펌웨어 로깅 활성화를 판단할 수 없다. 참조 커널 `panthor_fw.c`에서 이 옵션은 0444이므로 다음 부팅에서 모듈 로드 시 설정해야 한다. `job_timeout_ms`의 실측값은 60000이고 빌드 설정의 `DRM_PANTHOR_PING_TIMEOUT_MS`는 20000이다.
- tracefs에서 `panthor_unstable` 109종, `panthor_unstable_arbitration` 16종, `panthor_unstable_system` 2종을 열거했다. 다음 조사에서는 `panthor_fw_toggle_reqs`와 `panthor_fw_update_reqs`를 추가해 펌웨어 요청과 상태 변화의 순서를 비교할 수 있다.

### Panthor 초기화와 OpenCL 제출

별도 fast 실행에서 GPU 물리 주소를 직접 읽지 않고 AP의 드라이버 자료 구조를 확인했다. `panthor`의 할당 시작은 `0xffff800079857000`, 재배치한 `.text`는 `0xffff800079858420`이었다. 초기화 때 예측한 주소를 로그인 뒤 `/sys/module/panthor/sections/.text`와 대조했다. 게스트의 모듈 로드 순서가 달라져 첫 실행의 절대 주소를 재사용할 수 없었다.

| 관측 지점 | 실행 결과 | 확인한 데이터 |
|---|---|---|
| [모듈 로드](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/driver-probe.log) | CPU0, `do_init_module` | X0의 모듈 이름과 할당 시작 주소 |
| [GPU 초기화](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/gdb-probe.log) | CPU2, `0xffff80007986fbb8`, `panthor_gpu.c:370` | `panthor_device_init` → `panthor_gpu_init`. `gpu_id_hi=0x0f0e0c05`, `gpu_id=0xf0000000`, 파싱한 `arch_id=0xf0e0c` |
| [OpenCL 작업 제출](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/gdb-submit.log) | CPU1, `0xffff800079861738`, `panthor_drv.c:1344` | `drm_ioctl_kernel` → `panthor_ioctl_group_submit`. `group_handle=1`, `queue_submits.count=1`, `stride=0x28` |

드라이버 함수 **진입 직후** 아래 값을 읽었다. 최적화된 코드에서 함수 중간에 멈추면 X0와 X1이 이미 변경될 수 있다.

```gdb
# panthor_gpu_init
p/x ((struct panthor_device *)$x0)->gpu_id
p/x ((struct panthor_device *)$x0)->gpu_info.gpu_id_hi
p/x ((struct panthor_device *)$x0)->gpu_info.gpu_id
p ((struct panthor_device *)$x0)->ram_is_direct_mapped
# panthor_ioctl_group_submit
p/x *(struct drm_panthor_group_submit *)$x1
```

`ram_is_direct_mapped=true`의 의미는 참조 커널 `panthor_props.c:348`의 `check_ram_direct_map()`에 따라 IOMMU 도메인이 없거나 identity 도메인이라는 것이다. 이 값만으로 두 경우를 구분하거나 GPU 내부 MMU의 변환 동작을 판정할 수 없다.

## GPU 직접 디버깅의 한계

- [실행 대상 22개](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/targets.txt)는 A720AE 16개, R82AE 5개, RSE M55 1개다. Linux에 활성화한 AP 수는 4개다. `RD_ASD.vc.gpu`는 `SW: no`인 주변장치다. [자식](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/gpu-child-list.txt)은 버스 연결 4개이며 [레지스터 목록](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/gpu-register-list.txt)에는 설정값 7개만 있다. [GPU memory-spaces](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/gpu-memory-spaces.txt)는 지원되지 않는다.
- [플러그인 없이 재시험](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/isolated/results.txt)해도 `cornea event-log`로 `INFO_Irq`, `INFO_ReadRegister`, `INFO_Reset` 스트림을 생성하지 못했다. [Iris Python](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/watch.log)에서도 IRQ 구독은 `E_not_implemented`였다. 목록 조회 성공과 이벤트 수신 여부를 구분한다.
- GPU에 직접 `gdb-proxy`를 연결하면 PC 0이 출력된다. [프록시 분기](https://github.com/Linaro/lite-cornea/blob/eebf9124814b7fad02920989d9d635891e22c1e1/src/main.rs#L521-L538)는 X30이 없으면 T32를 선택한다. [T32 읽기](https://github.com/Linaro/lite-cornea/blob/eebf9124814b7fad02920989d9d635891e22c1e1/src/gdb/t32.rs#L149-L179)는 일치하는 R15가 있어야 PC를 채운다. 따라서 이 출력은 MCU 정지 위치의 증거가 될 수 없다.
- 첫 세션에서 AP의 `Physical Memory (Non Secure)`를 통해 AW0를 부작용 없이 읽도록 요청한 [5개 주소](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/mmio-ready.log)는 모두 읽기에 실패했다. 이후 Iris가 정상 응답하지 않았고, Linux에서 별도 tracefs 인스턴스로 `panthor_unstable` 전체를 켜는 중 CPU 3의 RCU 정체가 발생해 세션을 종료했다. 두 관측의 인과관계는 미확인이다. 이 세션에서는 OpenCL을 실행하지 않았다.
