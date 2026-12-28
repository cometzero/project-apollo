# Cfg4 GPU의 CSF 이벤트 비교와 FVP turbo 시험

2026-12-27 · [FVP 디버깅 절차](gpu-debug.md) · [남은 조사 항목](gpu-debug-todo.md)

이 문서의 QVP 수치는 단일 채널 구현에서 측정한 값이다. 후속 [4채널 모델과 iterator 검증](gpu-csf-multichannel.md)에 변경 후 결과를 정리했다.

## FVP와 QVP의 OpenCL 제출 경로

**Apollo QVP의 실제 Cortex-M7 펌웨어로 `opencl-helloworld`를 세 번 실행해 모두 `1234`를 받았다.** 매번 tracefs 7종을 활성화했고, 시간 필드를 제외한 33건의 순서와 값이 세 번 모두 같았다. FVP와 비교하면 그룹별 상태와 사용자 도어벨은 일치한다. 채널 배정이 달랐고 QVP에서는 iterator 3종이 관측되지 않았다.

| `panthor_csffw_tl_event_` 뒤의 이름 | [FVP 3회차](gpu-csf-events.csv) | [QVP 3회차](gpu-csf-qvp-events.csv) | 관측 |
|---|---:|---:|---|
| `csg_state_change` | 10 | 10 | 두 그룹 모두 1 → 5 → 3 → 0 → 6 |
| `cs_state_change` | 10 | 10 | CSG 0은 9 → b → 2 → 0, CSG 1은 9 → b → 9 → b → 2 → 0 |
| `cs_user_db` | 1 | 1 | CSG 1, CS 0 |
| `cshwif_state_change` | 12 | 12 | FVP는 채널 0과 1, QVP는 채널 0을 순차 사용 |
| `cs_acquire_iter`, `cs_release_iter` | 3 + 3 | 0 + 0 | FVP에서 각 type 1 → 2 → 0 |
| `iter_state_change` | 20 | 0 | QVP에 상태 기록 없음 |
| **합계** | **59** | **33** | 차이 26건은 모두 iterator 관련 |

이벤트 번호는 헤더를 제외하고 1부터 센다. 상태 값은 16진수다. **10번째**에 FVP는 CSG 1의 CSHWIF 1에서 상태 1을 기록한다. QVP는 CSG 0의 CSHWIF 0에서 상태 4를 기록하고 5 → 0을 거쳐 같은 채널을 CSG 1에 넘긴다. FVP에서 두 번호가 보이는 것만으로 두 연산이 병렬로 진행됐다고 판단할 수 없다.

### 실행 조건과 해석

| 항목 | Arm Zena CSS v2.3 FVP | Apollo QVP |
|---|---|---|
| 부팅 | RD-Aspen Cfg4 11.32.5, `fast`, AP 4코어 | AP 4코어 Linux 단독, RSE·SI 모의 처리 |
| 커널 | 6.18.24-rt3-yocto-preempt-rt, 9월 16일 빌드 | 같은 릴리스 문자열, 12월 26일 빌드 |
| CSF interface / Features / Instrumentation | `2.2.0.0` / `0x50` / `0x71` | `2.0.1.0` / `0x40` / `0x71` |
| `panthor_fw_log_enable` | N | Y, [M7 그룹 부팅 설정](../../../scripts/run/run_qbox_linux.py#L459) |
| Panthor AW IRQ, 3회차 | Linux IRQ 45, 66 → 95 | Linux IRQ 41, 40 → 55 |

두 게스트는 `Mali-TMEx MC4 (Panfrost)` GPU를 선택했다. 배포 manifest의 `libopencl-mesa`는 모두 `26.2.0+devel+git0+3aae7f5923`이다. [QVP의 Mesa 레시피](../../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-graphics/mesa/mesa_26.2.0-devel+git.bbappend)는 네이티브 GPU 구성에 이미지 바인딩과 타임스탬프 패치를 추가한다. 이 시험은 두 플랫폼의 동작을 비교하며 이벤트 차이의 원인을 한 변수로 한정하지 않는다.

두 CSF 파일의 SHA-256은 `1a2b8525aff63d8cc9fde4fd51eac26b2011491b8a2d9a8b111c41b6ec76ae48`이다. QVP의 [AS0 인계](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_am.h#L561) 로그에 `0x2:0x82000000 connected=1 writes=0x7 handoff`가 보인다. 이어 [finish_boot](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_aw.h#L213)가 호출한 [scheduler.start](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_scheduler.h#L428)가 당시 공유 페이지에 자체 버전을 기록했다. 후속 구현에서는 M7 그룹 모드가 펌웨어 버전을 유지한다.

당시 M7은 그룹을 선택하고 QBox는 [채널 하나](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_channel.h#L9)에서 [Compute::dispatch](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_scheduler.h#L105)를 동기 실행했다. 세 실행 모두 AS1의 `RUN_COMPUTE`를 확인했다. 이후 확인한 iterator 경로는 [4채널 검증](gpu-csf-multichannel.md)에 정리했다.

### QVP 재현

네이티브 Panthor 이미지와 해당 이미지에 사용한 CSF로 실행한다. 게스트에서는 [동일한 tracefs 명령](gpu-debug.md#게스트에서-재현)을 세 번 반복한다. 각 실행의 IRQ 41 누적값은 7 → 24 → 40 → 55였다.

```sh
fw=build/tmp/work/apollo_qvp-poky-linux/nexios-image/1.0/rootfs/lib/firmware/arm/mali/arch15.14/mali_csffw.bin
sha256sum "$fw"
QBOX_APOLLO_NETDEV=type=user ./run_qbox_linux.sh --headless --copy-disk \
    --timeout 2500 --csf-firmware "$fw" --csf-groups
```

[FVP UART](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/driver-run/console.log) · [QVP UART](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/qvp/linux-uart.log) · [M7과 채널 로그](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/qvp/qbox.log) · [3회 대조](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/compare.log) · [QVP 종료 상태](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/qvp/result.json)

## FVP의 turbo 모드

`vc.gpu.mode`는 Cfg4 FVP가 GPU를 시뮬레이션하는 방식을 부팅 전에 선택한다. OpenCL 애플리케이션의 빌드 옵션이나 게스트의 GPU 클록 설정은 그대로다. 이 설정은 QBox에서 실행하는 Apollo QVP에는 적용되지 않는다. [모델이 열거한 파라미터](../../../build/qbox-apollo-qvp/cfg4-iris-20261227/gpu-params.txt)에서 기본값은 `fast`와 `turbo_threads=0`이다. `altcmdline`을 지정하면 `mode`가 무시된다.

### 측정 결과

**Cfg4 11.32.5에서 기본 Stream ID 설정을 유지하고 아래 옵션을 주면 정수 커널의 호스트 대기 시간이 줄었다.** 제품 기본값은 변경하지 않았다.

```sh
-C vc.gpu.mode=turbo -C vc.gpu.turbo_threads=0
```

| 정수 커널의 work-item 수 × 반복 횟수 | fast 중앙값 (범위) | turbo 중앙값 (범위) | fast / turbo | 시간 감소 |
|---|---:|---:|---:|---:|
| 16,384 × 32 | 0.678초 (0.666~0.827) | 0.430초 (0.409~0.560) | **1.58배** | 36.6% |
| 65,536 × 128 | 4.760초 (4.725~4.790) | 0.760초 (0.730~0.833) | **6.26배** | 84.0% |

- 최초 장치 초기화와 프로그램 빌드 등은 `fast` 146.891초, `turbo` 146.918초로 각각 1회 측정했다. 짧은 프로그램을 한 번 실행하면 이 준비 시간이 지배적이다. 한 프로세스에서 여러 번 제출할수록 커널 구간의 단축 효과가 커진다.
- 첫 번째는 fast → turbo 순으로 모드마다 작은 작업과 큰 작업을 5회씩 측정했다. 두 번째는 모드 순서와 부하 순서를 모두 뒤집었다. 큰 작업의 중앙값 비율은 각각 6.01배와 6.52배였다. 표는 각 조건 10회의 중앙값끼리 비교했다. 40회 모두 세 지점의 결과가 기대값과 일치했다. 예열과 최초 실행은 표에서 제외했다.
- [fast](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/fast/fvp.log#L222)와 [turbo](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/turbo/fvp.log#L226) 모두 GPU의 일부 주소에서 DMI 획득 실패 경고가 있었다. 호스트에서 스왑을 사용했고 fast에서 major page fault가 더 자주 관측됐다. UART 수신 직후 표본에서 major fault 증가가 없던 실행만 골라도 큰 작업의 중앙값은 fast 4.751초(6건), turbo 0.760초(10건)였다. 이 수치는 해당 호스트와 두 입력의 관측값이다.
- OpenCL 이벤트의 중앙값은 큰 작업에서도 fast 0.965ms, turbo 0.653ms였다. 위 표의 호스트 시간과 구별해야 한다. 모델은 시작 시 `Turbo mode enabled with 0 thread(s)`를 출력했다. 내부 스레드 배정이나 가속 원리는 확인하지 않았다.

[40회 측정 CSV](gpu-turbo-runs.csv) · [호스트 시간 집계](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/summary.log) · [fast 시간 기록](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/fast/marks.log) · [turbo 시간 기록](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/turbo/marks.log) · [fast UART](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/fast/console.log) · [turbo UART](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/turbo/console.log)

두 실행 모두 Linux에서 `Power down`, RSE에서 `System shutdown complete`를 확인했다. [원본 입력 12개 해시 재검사](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/originals.check)도 일치했다.

### 4스레드에서 확인한 실행 제한

`-C vc.gpu.mode=turbo -C vc.gpu.turbo_threads=4`는 [초기화 로그](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/turbo4/fvp.log#L225)에 `Turbo mode enabled with 4 thread(s)`를 남겼다. 이후 [Panthor 파티션 설정 도중](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/turbo4/console.log) FVP 프로세스가 아래 메시지와 함께 종료됐다. 모델 실행은 **ERROR**, OpenCL 커널은 **NOT_RUN**이다.

```text
Runtime failure: EE JIT threads are not supported with stream ID encoding
```

기본 `vc.gpu.labeller_encoding_spec`은 `ExtendedID[7:0]=StreamID[7:0]`이다. `vc.gpu_smmu.howto_identify`의 Stream ID 규칙도 이 비트를 참조한다. 스레드 수를 늘리기 위해 이 인코딩을 지우면 GPU 메모리 트랜잭션의 식별 조건이 달라질 수 있어 유지했다. 이 결과는 11.32.5 Cfg4의 해당 설정에서 확인했다.

### `fast`와 `turbo`의 측정 방법

두 모드 모두 `-C vc.gpu.turbo_threads=0`으로 고정하고 `-C vc.gpu.mode=fast`와 `-C vc.gpu.mode=turbo`를 비교했다. 호스트는 AMD Ryzen 7 PRO 4750G다. RD-Aspen 4코어 `aas-image`의 별도 WIC 복사본에 [측정 프로그램](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/clbench.c)만 추가했다. 원본 WIC는 동일하다. 재시도 때 WIC 복사본을 새로 만들어 복사본의 해시는 다르며, 게스트에서 확인한 프로그램과 CSF의 해시는 각각 일치한다. [최초 입력](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/inputs.sha256) · [재시도 입력](../../../build/qbox-apollo-qvp/tmex-csf-compare-20261227/turbo/input.sha256)

```c
__kernel void mix(__global uint *dst, uint n, uint seed)
{
    uint i = get_global_id(0), x = seed + i;
    for (uint j = 0; j < n; ++j) {
        x = x * 1664525u + 1013904223u;
        x ^= x >> 13;
    }
    dst[i] = x;
}
```

게스트에서 Rusticl을 설정한 뒤 1차 측정은 아래 순서로 실행한다. 2차 측정은 마지막 두 명령만 역순으로 실행한다. 작업 그룹 크기는 64다. 각 호출은 첫 실행을 예열에 사용한다. 매회 `seed = 1234 + run`을 넣고 첫 번째, 중간, 마지막 원소를 CPU의 계산값과 대조한다.

```sh
. /etc/profile.d/opencl_rusticl_config.sh
apollo-clbench 16384 32 1    # 최초 초기화와 캐시 준비
apollo-clbench 16384 32 5
apollo-clbench 65536 128 5
```

- 각 부하의 5회 반복 측정 동안에는 다른 FVP 프로세스를 일시 정지했다. Iris, GDB와 GenericTrace는 연결하지 않았다.
- 호스트에서 UART의 `B_RUN`과 `E_RUN` 수신 시각을 단조 시계로 기록했다. 구간은 `clEnqueueNDRangeKernel`부터 `clFinish`까지이며 드라이버와 UART 전달 지연이 포함된다. 초기화, 프로그램 빌드, 결과 읽기와 검사는 구간 밖이다.
- 게스트의 `CLOCK_MONOTONIC`과 OpenCL 이벤트의 `COMMAND_START`~`COMMAND_END` 차이는 별도 기록이다. 호스트 대기 시간이나 실물 GPU 성능으로 환산하지 않는다.
