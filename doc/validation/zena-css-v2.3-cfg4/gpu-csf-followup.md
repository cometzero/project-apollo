# Apollo QVP의 큐 전환, 프로파일링과 CSF 예외 진단

2026-12-27에 Arm Zena CSS v2.3 Cfg4와 Apollo QVP를 비교했다.
[기존 62개 명령](gpu-cts-regression.csv)의 결과를 보존하고 변경된 경로만 다시 시험했다.

## 실행 조건

- [Vanilla FVP](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/report.md)는
  Cfg4 11.32.5의 4코어 Baremetal이다. 원본 디스크의 사본에 QVP와 같은 CTS
  실행 파일과 조회 도구를 추가했다. 게스트 전원 종료 후 호스트에서 모델에
  SIGTERM을 보냈다. [원본 해시 5건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/originals.check)을 다시 확인했다.
- QVP는 4코어 Linux 단독 부팅이다. Panthor와 Rusticl, arch15.14 M7 펌웨어,
  `--csf-groups`를 사용했다. 제품 이미지에 검사 도구가 필요할 때만 사본에 추가했다.
  아래 링크 중 `build/`에 있는 로그는 로컬 생성물이다.
- [빌드](../../../build/qbox-apollo-qvp/tmex-todo-20261227/image.log)는
  `apollo-qvp-panthor-cts.inc`를 적용한 `nexios-image`에서 9,968개 작업이 성공했다.
  [WIC와 펌웨어 해시](../../../build/qbox-apollo-qvp/tmex-todo-20261227/new.hashes)에서
  WIC는 `9e81a67e7e83`, 펌웨어는 `1a2b8525aff6`, Rusticl은 `5bce36889b76`이다.
  기존 이미지와 펌웨어 및 Rusticl 해시가 일치한다. 프로파일링 실행 파일은
  원본 `92a66aad7a2b`다. 진단용으로 빌드한 CTS 패치는 제외했다.

## 우선순위 전환

기존 모델은 중간 우선순위로 복사를 마치고 낮은 우선순위로 전환할 때
[IRQ 19의 REQ_RESOURCE](../../../build/qbox-apollo-qvp/tmex-todo-20261227/monitor/qbox.log#L5285)에서 멈췄다.
M7이 `0x400330d4`를 `0x1c5`에서 `0x1c7`로 변경했으나 유휴 IRQ가 발생하지 않았다.
[FVP의 두 전환](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/handoff.csv)에서는
마지막 자원 반환 후 약 2.56 ms와 2.78 ms에 type 1이 상태 3에 진입했다.
두 경우 모두 다음 자원 획득 전에 MCU가 SLEEP을 거쳤다.

QVP에서는 실행 중인 iterator의 마스크 bit 1이 켜지고 바인딩이 하나도 없으면
유휴 이벤트를 기록한다. 미리 요청해 둔 경우에는 마지막 바인딩이 해제될 때
발생한다. 채널 저장과 리셋도 해제에 포함한다. 같은 마스크를 다시 쓸 때는
이벤트를 중복 생성하지 않는다. [시험용 계측](../../../build/qbox-apollo-qvp/tmex-todo-20261227/variant/qbox.log#L1037)에서
M7의 `0x400330dc` 읽기 값이 2로 바뀌었다. 비트 의미는 펌웨어 동작에서 추론했다.

| 시험 | Vanilla FVP | QVP의 기능별 재시험 |
|---|---|---|
| `queue_hint` | [PASS](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/hint.uart) | [PASS](../../../build/qbox-apollo-qvp/tmex-todo-20261227/props/hint.log) |
| 낮음 → 중간 → 높음 → 중간 → 낮음 | [5회 일치](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/lowfirst.uart) | [5회 일치](../../../build/qbox-apollo-qvp/tmex-todo-20261227/props/priority.log) |
| `execute_multipass` | [PASS](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/multipass.uart) | [PASS](../../../build/qbox-apollo-qvp/tmex-todo-20261227/props/multipass.log) |
| `profiling_timebase` | [PASS](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/timebase.uart) | [PASS](../../../build/qbox-apollo-qvp/tmex-todo-20261227/props/time.log) |
| 등록 전·등록·등록 후 시각 비교 | [32/32](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/clockcheck.uart) | [32/32](../../../build/qbox-apollo-qvp/tmex-todo-20261227/profile/clock.log) |

두 모델 모두 `cl_khr_priority_hints`를 시험했고 선택 확장인 `cl_khr_throttle_hints`는 지원하지 않았다.
QVP의 [Atomics 전체 13건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/props/atomics.log)도 통과했다.

## 커널 한도와 시각

Panthor의 `DRM_PANTHOR_DEV_QUERY_GPU_INFO`를 통해
[기존 QVP](../../../build/qbox-apollo-qvp/tmex-todo-20261227/profile/query.log),
[Cfg4](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/full.uart),
[변경 후 QVP](../../../build/qbox-apollo-qvp/tmex-todo-20261227/props/query.log)를 비교했다.

| 조회값 | 기존 QVP | Cfg4와 변경 후 QVP |
|---|---:|---:|
| THREAD_FEATURES | `0x01c01000` | `0x10c14000` |
| 코어당 스레드 상한 | 32 | 2,048 |
| 활성 스레드 단위 | 32 | 256 |
| 장치 작업 그룹 상한 | 256 | 256 |
| `read3d` 커널 작업 그룹 상한 | 32 | 2,048 |

Mesa의 Panthor 백엔드와 Rusticl이 코어의 자원 정보로 커널별 상한을 계산한다.
[변경 전](../../../build/qbox-apollo-qvp/tmex-todo-20261227/profile/limit.log)에
거부하던 지역 크기 256을 [변경 후](../../../build/qbox-apollo-qvp/tmex-todo-20261227/props/limit.log)에 수용했다.
2,048개 스레드를 물리적으로 동시에 실행한다는 의미는 없다.

기존 QVP에서 한 SystemC 양자 안에 AP가 시각을 여러 번 읽으면 값이 같았다.
이제 AP의 QEMU 가상 시각으로 MMIO와 작업 실행 시각을 계산하고 64비트 읽기는 한 번만 표본을 얻는다.
icount와 QEMU 인스턴스 정보가 없는 경로에는 SystemC 시각을 사용한다.
[FVP의 카운터](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/freq.uart)는 1 GHz,
QVP는 125 MHz다. 작업 단위 안의 시작·끝 시각이 같을 수 있어 프로파일링 수치로 실행 성능을 비교할 수 없다.

## 예외 덤프와 재기동

[명령 분석](../../../build/qbox-apollo-qvp/tmex-todo-20261227/dump-analysis.md)에 따라
CSHWIF의 `+0x130/138/140`에서 현재 CALL 또는 JUMP의 시작·끝·다음 명령 주소를 읽도록 했다.
트랩 때 읽기 포인터는 명령 하나만큼 증가한다. 채널 4개의 GPR 스냅샷, iterator 상태,
IRQ와 선택적 장치의 상태 읽기를 추가했다. 지원하지 않는 쓰기와 주소는 계속 거부한다.

[오류 주입](../../../build/qbox-apollo-qvp/tmex-todo-20261227/dump4.py)에는
별도 모듈에서만 M7에 보고하는 scoreboard 수를 16에서 8로 줄였다.
앞선 네 그룹은 통과했고 다섯 번째는 TIMEOUT, 도구 종료 코드는 1이었다.

1. [M7의 MemManage 예외](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fault5/groups.log#L12)는
   주소 `0xc`의 DACCVIOL이었다. 이전 모델은 덤프 중 다시 HardFault를 일으켰다.
2. [수정 후](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fault5/qbox.log#L1714)
   `0x40034130`과 `0x40034330`을 모두 읽고, 네 채널의 레지스터와 IRQ 상태를 수집했다.
   M7이 `GLB_ACK=0x80c848e`를 쓰고 전역 인터럽트를 보냈다.
3. [Linux의 GLB_FATAL_INFO](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fault5/groups.log#L189)는
   `0x816d68`이다. Panthor가 장치 코어 덤프를 생성했으며 suspend 중 idle 타이머 해제 오류도 남겼다.
   [재기동한 M7의 AS0 인계](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fault5/qbox.log#L2496)와
   게스트 전원 종료를 확인했다.
4. [두 번째 오류 주입](../../../build/qbox-apollo-qvp/tmex-todo-20261227/retry/fault.log)에서
   같은 예외를 일으키고 [재기동 후 새 DRM 그룹](../../../build/qbox-apollo-qvp/tmex-todo-20261227/retry/recovery.log)에
   WAIT32와 WAIT64를 제출했다. 두 시험 모두 통과하고 종료 코드 0을 반환했다.
   기존 작업 자동 재시도와 손실 없는 복구는 검증하지 않았다.

M7의 하드웨어 복귀 스택 네 칸은 비어 있다고 보고한다. CALL 스택은 C++ 실행기가 보관한다.
일부 선택적 상태 레지스터는 해당 장치나 오류가 없다는 값만 제공한다.

## 펌웨어 로그와 DMA

[부팅 후 확인](../../../build/qbox-apollo-qvp/tmex-todo-20261227/profile/before.log)에서
`panthor_fw_log_enable=Y`, verbosity 3, 마스크 `0xffffffff`였다.
평상시에는 로그 내용이 없었고 오류 주입 시 [예외와 스택](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fault5/groups.log)이 남았다.
[계측 모듈](../../../build/qbox-apollo-qvp/tmex-todo-20261227/profile/qbox.log)로 AS0의 M7 읽기,
AS1의 명령 인출, DMI 획득과 읽기·쓰기 재사용을 관측했다. GPU의 DMA 경로는 AP 라우터에
직접 연결되고 장치에 IOMMU 링크가 없다. 이 관측으로 시스템 SMMU 변환을 입증할 수 없다.

## 유휴 전이 비교

동일한 7종의 CSF 이벤트를 각각 수집했다. AP 스케줄러 이벤트는 제외했다.
[기존 단일 명령 비교](gpu-csf-regression.md#2-csf-이벤트-차이),
[FVP 큐 전환](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/events.log),
[설치된 QVP 모듈의 큐 전환](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/events.log)을 대조했다.

| 작업 | FVP | QVP | 차이 | FVP와 QVP의 획득·반납 |
|---|---:|---:|---:|---|
| [Hello World](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/hello.log) | 59 | 51 | 8 | 각각 3·3 |
| `queue_hint` | 167 | 143 | 24 | 각각 9·9 |
| 우선순위 복사 5회 | 227 | 195 | 32 | 각각 15·15 |

큐 전환 두 시험에서 차이가 난 종류는 `iter_state_change`뿐이다.
[QVP의 전환](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/handoff.csv)에서
type 1 상태 3과 MCU SLEEP은 나타나지 않았다. 자원 반환 IRQ를 추가한 것으로
FVP의 2 ms 유휴 저장·복구까지 재현했다고 볼 수 없다.
[AP 추적](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/hint-ap-sched.txt)에
`panthor_am_fw_toggle_ping_req`가 남았다. FVP의 짧은 전환 시험에서는 같은 요청이 없었다.

QVP에서도 게스트 전체를 보면 2 ms 타이머와 SLEEP 전이가 관측된다.
[전체 로그](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/qbox.log#L52)에서
IRQ6의 비교값 `0x3d000`은 125 MHz 기준 1.998848 ms에 해당한다.
[38회 만료](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/idle-timers.csv) 중
22회는 5줄 이내에 GLB_ACK bit 26 전환과 상태 필드 [14:12]의 값 2가 순서대로 나타났다.
[Panthor AM의 정의](../../../hsoc-stack/components/primary_compute/linux/drivers/gpu/drm/panthor/am/panthor_fw_iface.h#L356)에
따르면 각각 GLB_IDLE과 GLB_STATE_SLEEP이다. 로그 줄 간격은 시간 측정값이 아니다.

### 유휴 전이 추가 대조

같은 7종을 켜고 전역 quantum, AP의 실시간 제한 주기와 M7 실행 정책을 바꿔 보았다.
아래 네 QVP 실행에서 Hello World의 결과는 `1234`였고 두 전환 명령의 종료 코드는 0이었다.
각 실행에서 시각 비교 32회가 모두 순증가했다. 수치는 서로 다른 부팅에서 얻었다.

| 설정 | Hello World | 큐 힌트 | 우선순위 복사 | 자원 반납부터 다음 획득 사이 MCU SLEEP 관측 횟수 |
|---|---:|---:|---:|---|
| [Cfg4 FVP 기준](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/handoff.csv) | 59 | 167 | 227 | 큐 힌트 2/2, 복사 3/4 |
| [AP 실시간 제한 주기 0.1 ms](../../../build/qbox-apollo-qvp/tmex-todo-20261227/tick7/events.log) | 51 | 143 | 195 | [0/2, 0/4](../../../build/qbox-apollo-qvp/tmex-todo-20261227/tick7/handoff.csv) |
| [M7 multithread-freerunning](../../../build/qbox-apollo-qvp/tmex-todo-20261227/free7/events.log) | 51 | 143 | 195 | [0/2, 0/4](../../../build/qbox-apollo-qvp/tmex-todo-20261227/free7/handoff.csv) |
| [M7 COROUTINE, tlm2, 100 µs](../../../build/qbox-apollo-qvp/tmex-todo-20261227/co7/events.log) | 51 | 144 | 195 | [0/2, 0/4](../../../build/qbox-apollo-qvp/tmex-todo-20261227/co7/handoff.csv) |
| [전역 quantum 1 ms](../../../build/qbox-apollo-qvp/tmex-todo-20261227/q1test8/events.log) | 51 | 143 | 195 | [0/2, 0/4](../../../build/qbox-apollo-qvp/tmex-todo-20261227/q1test8/handoff.csv) |

[COROUTINE의 첫 큐](../../../build/qbox-apollo-qvp/tmex-todo-20261227/co7/hint.csv#L38)에서는
type 2의 상태 3과 4가 추가되고 `cs_state_change`가 한 건 줄었다. type 1의 저장·복구와
다음 획득 전 SLEEP은 보이지 않았다. 전역 quantum 100 µs와 AP 제한 주기 1 ms를 함께 쓴
[다른 설정](../../../build/qbox-apollo-qvp/tmex-todo-20261227/small7/linux-uart.log)에서는
Linux 로그인까지 진행했지만 MCU 부팅에 실패해 Panthor가 `-110`을 반환했다.
이 시험들의 설정은 제품에 적용하지 않았다.

[M7 레지스터 계측](../../../build/qbox-apollo-qvp/tmex-todo-20261227/observe8/qbox.log#L27576)을
[큐 힌트의 펌웨어 시각](../../../build/qbox-apollo-qvp/tmex-todo-20261227/observe8/handoff.csv)과 대조했다.
첫 번째 반납은 155.782527128초였다. 155.797739초에 M7은 `0x400360a0`에서
`0xffff`를 읽었다. 155.817193744초의 IRQ6은 100 ms에 해당하는 `0xbebc00`의 만료였다.
155.878287초에 [다음 비교값](../../../build/qbox-apollo-qvp/tmex-todo-20261227/observe8/qbox.log#L27625)
`0xf4000`을 설정해 약 8 ms 뒤 만료됐다. 큐 힌트 2구간과 우선순위 복사 4구간 모두
마지막 반납과 다음 획득 사이에 `0x40024018`에 `0x3d000`을 쓰지 않았다.
[여섯 구간의 기록](../../../build/qbox-apollo-qvp/tmex-fix-20261227/timers.csv)에서
`0x400360a0`의 값 `0xffff`를 처음 읽은 시점은 반납 후 15.212~90.634 ms였다.
같은 부팅의 [다른 구간](../../../build/qbox-apollo-qvp/tmex-todo-20261227/observe8/qbox.log#L30192)에서는
이 값이 기록됐다. 비교값의 관측만으로 펌웨어의 모든 소프트웨어 타이머 용도를 식별할 수는 없다.

## 펌웨어 응답 지연

[계측한 실행](../../../build/qbox-apollo-qvp/tmex-todo-20261227/stress/ping.csv)에서
마지막 도어벨 0, IRQ 2, AS0에서 펌웨어가 읽은 GLB_REQ, GLB_ACK 쓰기를 연결했다.
직전 ACK와 bit 8만 다르고 ACK가 요청과 완전히 일치한 39건을 확인했다.
SystemC 시각 기준 최댓값은 272.731 ms였다. 이때 도어벨과 IRQ는 109.113752209초,
M7의 요청 읽기와 ACK는 109.386483초였다. 지연은 IRQ 발생과 요청 읽기 사이에 집중됐다.
AP가 처음 요청한 시각이나 호스트의 경과 시간은 이 수치에서 알 수 없다.
이 실행은 스트림 시험, 20번, 43번 선별 시험을 포함한다.

## 2차원 자동 워크그룹과 이미지 경로

1. `read_image_float`는 64×64 영역의 지역 크기를 런타임에 맡긴다.
   [초기 모델](../../../build/qbox-apollo-qvp/tmex-todo-20261227/bulk/profiling.log)은
   작업 항목을 총 256개로 제한해 작업이 멈췄다.
   [추가 계측](../../../build/qbox-apollo-qvp/tmex-todo-20261227/auto/qbox.log)에서
   Rusticl이 64×32 그룹 두 개를 제출했고 다른 이미지 시험에서는 256×8도 사용했다.
   각 축을 256 이하, 곱을 2,048 이하로 확인하고 기존 명령·메모리 접근 한도를 유지했다.
   [계측 모델의 Profiling](../../../build/qbox-apollo-qvp/tmex-todo-20261227/auto/profiling.log)은
   33건이 모두 통과했다.
2. 같은 이미지와 같은 명령 `test_cl_get_info CL_UNORM_INT8 2D`에서
   [AFBC를 켠 기존 기본값](../../../build/qbox-apollo-qvp/tmex-todo-20261227/profile/baseline.log)은
   `CL_sRGBA`에서 멈췄다. 모델이 처리하지 못하는 그래픽스 명령은 `HEAP_OPERATION`이다.
   [AFBC를 끄면](../../../build/qbox-apollo-qvp/tmex-todo-20261227/profile/noafbc.log)
   21개 세부 시험이 모두 통과했다.
   [QVP 전용 설정](../../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-graphics/opencl/opencl-demos.bbappend)은
   로그인 시 Rusticl 프로필에서 `PAN_MESA_DEBUG=noafbc`를 기본으로 둔다.
   비어 있지 않은 사용자 값은 유지한다. 직접 실행하는 서비스는 해당 프로필을 불러와야 한다.
   이 시험 이후 [그래픽스 힙 전이](gpu-qvp-demos.md)를 구현했다. AFBC 압축과 게스트 힙의 동적 확장은 미지원이다.

## 3D 작업 크기와 명령 수 제한

3번 API의 `work_group_suggested_local_size_3D`에서 소수 크기를 처리할 때
[281×64×64 입력](../../../build/qbox-apollo-qvp/tmex-todo-20261227/detail/qbox.log#L3188)을
562개 그룹으로 나누어 제출했다. 1×64×32인 각 그룹에서 작업 항목당 약 120개 명령을 처리했다.
[546개 그룹 처리 후](../../../build/qbox-apollo-qvp/tmex-todo-20261227/detail/qbox.log#L3464)
다음 구간에서 총 134,217,728개 명령을 소진해 BAD_SHADER를 반환했다.
[게스트](../../../build/qbox-apollo-qvp/tmex-todo-20261227/detail/wg.log)는 작업 시간 초과를 기록했다.

[실행기](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_csf.h#L80)에서
전체 허용량을 작업 항목 수의 128배로 계산한다. 기존 최솟값 2^27과 최댓값 2^30,
항목별 상한 32,768개는 그대로 두었다. 구간을 재개할 때 남은 명령 수를 복원한다.
[같은 입력](../../../build/qbox-apollo-qvp/tmex-todo-20261227/retest/qbox.log#L3196)의
허용량은 147,324,928개다. [계측 모델의 재시험](../../../build/qbox-apollo-qvp/tmex-todo-20261227/retest/wg.log)에서
홀수·짝수·소수와 전역 오프셋을 조합한 6개 경로가 모두 통과했다. CTS JSON에는 한 건으로 기록된다.
[회귀 시험](../../../hsoc-stack/tools/qbox-platform/tests/components/tmex_am/tmex_aw_tests.h#L429)은
이 크기와 67,108,864개 항목에서 허용량을 확인하고 재개 후 소진 시 중단되는지도 검사한다.

## 제품 모듈과 게스트 재검증

- [QBox 재빌드](../../../build/qbox-apollo-qvp/tmex-todo-20261227/model-v6.log)에서
  [플랫폼 81건과 동기화 4건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/ctest-v6.log)이 통과했다.
  [TMEx 실행 파일](../../../build/qbox-apollo-qvp/tmex-todo-20261227/gtests-v6.log)의 92건은
  내부 세부 시험이므로 플랫폼 시험과 합산하지 않는다.
  [호스트 pytest](../../../build/qbox-apollo-qvp/tmex-todo-20261227/host-v6.log)는 96건이 통과했다.
- 3D 명령 수 수정 전의 [설치 모듈](../../../build/qbox-apollo-qvp/tmex-todo-20261227/v3.modules)에서
  [부팅과 DRM 시험](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final.probe)을 실행했다.
  WAIT32와 WAIT64에서 펜스 대기·재개, 작업 도중 별도 스트림의 메모리 읽기와 연산,
  그룹 15개 교체가 통과했다. 네이티브 OpenCL 데모 실행 전후 GIC 591은 116에서 172로 증가했다.
- 같은 게스트에서 [qa-tests 선별 시험](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/summary.json)
  8개 묶음, 18건이 통과했다. 큐 우선순위, 프로파일링, 2D 이미지 속성, 원자 연산,
  커널 인자 교체, 벡터 비교, SPIR-V 반올림과 half 읽기를 포함한다.
  [개별 시각](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/clock.log)도 32회 다시 확인했다.
- [이미지 속성 전체 명령](../../../build/qbox-apollo-qvp/tmex-todo-20261227/bulk/images.log)은
  AFBC를 끈 첫 빌드에서 1D와 2D를 통과하고 3D 읽기 중 340초로 TIMEOUT이었다.
  이 명령은 앞서 Profiling의 작업 시간 제한을 경험한 게스트에서 실행했다.
  3D 형식이 계속 바뀌었으며 이 구간에서 이전의 미지원 힙 명령은 관측되지 않았다.

[세부 시험 결과 CSV](gpu-cts-followup.csv)는
명령별 JSON과 선별 시험을 구분한다. 같은 시험이 중복되므로 행을 합산해 적합성을 계산할 수 없다.

| 명령 | 판정 | 확인 범위 |
|---|---|---|
| [3 API](../../../build/qbox-apollo-qvp/tmex-todo-20261227/api/api.log) | TIMEOUT | `kernel_arg_changes`, `queue_hint` 통과. 3D 지역 크기 추천에서 종료 코드 124, 540초 |
| [10 Atomics](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/atomics-all.log) | PASS | 13/13 |
| [11 Profiling](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/profiling-all.log) | PASS | 33/33 |
| [19 이미지 속성 선별](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final/images-3d.log) | PASS | `CL_UNORM_INT8`의 3D 21/21. 2D 21/21은 위 QA 선별 시험에 포함 |
| [20 이미지 커널 메서드](../../../build/qbox-apollo-qvp/tmex-todo-20261227/stress/methods.log) | TIMEOUT | 계측 모듈에서 1D와 2D 통과. 3D 쓰기 중 300초 도달, 종료 코드 124 |
| [43 vstore_half](../../../build/qbox-apollo-qvp/tmex-todo-20261227/stress/store.log) | TIMEOUT | 축소 옵션 없이 단독 실행, 140초, 종료 코드 124 |

위 300초 및 140초 재시험에서는 M7 HardFault나 FW ping timeout을 다시 관측하지 않았다.
두 시험 모두 CTS 결과 JSON을 받기 전에 제한 시간에 도달했다.

### 3D 명령 한도 조정 후

[제품 모듈](../../../build/qbox-apollo-qvp/tmex-todo-20261227/v4.modules)로
[3번 API 전체](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fullretry/api.log#L549)를 다시 실행했다.
기본 데이터와 원본 실행 파일을 유지했다. 제한은 1,200초였으며
[부팅부터 전원 종료까지](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fullretry/result.json) 496초가 걸렸다.
종료 코드 0, JSON은 **PASS 115, SKIP 5, FAIL 0**이다. 하위 검사 2,143건이 통과했다.
건너뛴 항목은 `get_context_info_mult_devices`, `sub_group_dispatch`,
`set_command_queue_property`, `pipe_properties_queries`, `set_default_device_command_queue`다.

[20번의 3D 단독 시험](../../../build/qbox-apollo-qvp/tmex-todo-20261227/second/methods.log)은
도어벨과 ACK를 추적한 별도 모듈에서 `CL_UNORM_INT8`의 읽기와 쓰기 21건을 통과했다.
이어 `half/test_half -w '-[4096]' vstore_half`로 입력 범위를 줄였을 때
[FW ping 시간 초과](../../../build/qbox-apollo-qvp/tmex-todo-20261227/second/linux-uart.log#L907)와
장치 코어 덤프가 발생했다. 판정은 **ERROR**다. 리셋 요청 후 2분 넘게 콘솔과 모델 로그의
진행이 없어 해당 사본의 실행을 종료했다. [런처의 PASS](../../../build/qbox-apollo-qvp/tmex-todo-20261227/second/result.json)는
Linux 로그인에만 해당한다.

[실패 당시 로그](../../../build/qbox-apollo-qvp/tmex-todo-20261227/second/qbox.log#L2641)에서
171.772494초에 도어벨 0과 IRQ 2 요청이 관측됐다. 이후 채널 1은 연산을 마치고 IRQ 19 트랩에 도달했다.
192.401043초에 도어벨 0이 다시 울렸고 194.284227초에 다음 M7 요청 읽기가 나타났다.
첫 도어벨부터 22.512초 동안 요청 읽기가 관측되지 않았다. 이 값은 성공한 ping의 왕복 시간이 아니다.
ACK의 bit 27이 켜졌고 기존과 같은 덤프 레지스터 미구현 메시지는 없었다.
[커널의 제한값](../../../sw-ref-stack/yocto/meta-arm-auto-solutions/recipes-kernel/linux/arm-auto-solutions-kmeta-extra/features/mali-gpu/mali-gpu-panthor.cfg#L19)은 20초다.

[두 신규 QA 묶음](../../../build/qbox-apollo-qvp/tmex-todo-20261227/verify4/summary.json)은
같은 제품 모듈에서 별도 부팅으로 검증했다. `images-methods-3d`와 `api-workgroup-3d` 모두 통과했다.
`qa-tests`의 TMEx 선별 대상은 27개 묶음 81건이다. 위의 8개 묶음과 여기의 2개 묶음은 전체 중 일부다.

## M7 응답과 실행 시각 동기화

[3D 이미지와 FP16을 연속 실행한 제품 모듈](../../../build/qbox-apollo-qvp/tmex-todo-20261227/mixed/store.log#L232)에서
먼저 M7 SysTick watchdog이 PC `0x00814742`에서 작동했다. Linux에 GLB_FATAL과 FW ping 시간 초과가 남았다.
Mesa가 `panfrost_batch_submit failed: 22`를 출력했는데도 CTS가 종료 코드 0과 `pass`를 반환했다.
이 결과는 **ERROR**로 기록했다. [QA 판정 코드](../../../qa-tests/tests/ap/devices/test_tmex_gpu_control.py#L276)는
캡처한 출력에 Panthor 시간 초과, 펌웨어 치명 오류, Mesa 제출 실패가 있으면 성공 판정을 거부한다.
[실제 출력 재검사](../../../build/qbox-apollo-qvp/tmex-todo-20261227/replay.log)에서 정상 결과 2건을 수용하고
오류가 섞인 2건은 거부했다. 콘솔에 전달되지 않은 커널 로그까지 이 검사만으로 식별할 수는 없다.

[같은 축소 입력을 먼저 실행](../../../build/qbox-apollo-qvp/tmex-todo-20261227/aged/store.log)한
계측 게스트에서는 `vstore_half`가 통과했다. 이어 [imagedim_pow2](../../../build/qbox-apollo-qvp/tmex-todo-20261227/aged/pow.log#L207)는
8192×8192에서 두 번 리셋됐고 420초에 종료 코드 124로 **TIMEOUT**이었다.
CTS JSON은 이때도 `pass`였다. 두 부하에서 관측한 시간 초과가 모두 같은 원인인지는 확정할 수 없다.

[8192×4096 처리 중](../../../build/qbox-apollo-qvp/tmex-todo-20261227/aged/qbox.log#L72495)
SystemC 시각 379.589334초에 도어벨을 울렸다. 1 µs 뒤 M7은 `0x40020000`을 읽었지만
[다음 요청 읽기](../../../build/qbox-apollo-qvp/tmex-todo-20261227/aged/qbox.log#L84022)는 407.157844초였다.
연산 처리 중 AP의 가상 시계가 SystemC보다 앞서면서 M7의 다음 MMIO 접근이 늦어졌다.
이 구간에서 SystemC 기준 도어벨부터 ACK까지 27.570초였다.
AP 시각과 차이가 있어 Linux가 기다린 20초와 직접 비교할 수 없다.

[실행기 수정](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_am.h#L377)으로
채널을 한 차례씩 처리한 후 AP가 SystemC보다 10 ms 이상 앞섰으면 한 양자만큼 10 ms 대기한다.
시각 차이가 작거나 AP 시각을 쓸 수 없는 경로에서는 기존 1 µs를 유지한다.
Linux의 ping 제한과 M7 펌웨어는 변경하지 않았다.

시각 차이가 10 ms보다 작을 때도 매번 보정한 중간 구현은
[8192×1024](../../../build/qbox-apollo-qvp/tmex-todo-20261227/speed5/qbox.log#L15466)의
시각 차이를 9.56 ms로 줄였다. 첫 구간부터 마지막 구간을 시작할 때까지 AP 가상 시각으로
19.74초가 걸렸다. 수정 전 6.74초보다 길었다. 이 실험은 8192×4096을 처리한 뒤
[비교용으로 중단](../../../build/qbox-apollo-qvp/tmex-todo-20261227/speed5/end-of-experiment)했다.
같은 중간 구현의 제품 모듈에서 [3D](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product5/methods.log),
[축소 FP16 저장](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product5/store.log),
[Profiling 33건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product5/profiling.log)은 순서대로 통과했다.

### 대형 이미지 재검증

10 ms 이상 차이가 벌어질 때만 보정하는 코드에 시각 계측을 추가했다.
새로 부팅한 게스트에서 [imagedim_pow2](../../../build/qbox-apollo-qvp/tmex-todo-20261227/speed6/pow.log)는
각 축 1~8192의 2의 거듭제곱 조합 **196/196 PASS**다. 제한은 1,250초로 늘렸다.
[부팅부터 종료까지](../../../build/qbox-apollo-qvp/tmex-todo-20261227/speed6/result.json) 524초였고
M7 재기동, ping 시간 초과와 장치 코어 덤프가 없었다. 이전 420초 안에 끝나는지는 확인하지 않았다.

| 이미지 | 수정 전 AP 최대 선행 시간 | 수정 후 AP 최대 선행 시간 | 수정 후 AP 실행 구간 |
|---|---:|---:|---:|
| 8192×1024 | 6,741 ms | 10.009 ms | 8.38초 |
| 8192×4096 | 27,236 ms | 13.864 ms | 35.80초 |
| 8192×8192 | 54,479 ms, 재시도 56,525 ms | 10.091 ms | 71.34초 |

[크기별 기록](../../../build/qbox-apollo-qvp/tmex-todo-20261227/quantum.csv)의 실행 구간은
첫 번째와 마지막 연산 조각의 시작 시각 차이다. AP 가상 시각을 사용했다.
도어벨 0, IRQ 2, M7 요청 읽기, ACK 쓰기가 차례로 관측되고 직전 ACK와 요청의 차이가
bit 8 하나이며 응답이 요청과 일치한 경우만 비교했다. SystemC 기준 도어벨부터 ACK까지의 최댓값은
[수정 전 35건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/aged/ping.csv)에서 27,569.780 ms,
[수정 후 38건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/speed6/ping.csv)에서 190.041 ms였다.
두 표본은 각각의 게스트 전체 구간에서 추출했고 수정 전에는 FP16도 먼저 실행했다.

### FP16 연속 실행과 watchdog

[이전 설치 모듈 v6](../../../build/qbox-apollo-qvp/tmex-todo-20261227/v6.modules)에서
[DRM 13건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product6/slots.log)과
[3D 21건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product6/methods.log)을 통과했다.
이어 축소한 [vstore_half](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product6/store.log#L42)는
**ERROR**다. PC `0x00814fe8`에서 SysTick watchdog이 작동한 후 GLB_FATAL, ping 시간 초과,
장치 코어 덤프와 M7 재기동이 발생했다. CTS는 종료 코드 0과 `pass`를 반환했다.
[QA가 오류를 검출](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product6.probe)해 이후 Profiling은
**NOT_RUN**으로 남겼다. [부팅과 실행 결과 대조](../../../build/qbox-apollo-qvp/tmex-todo-20261227/audit6.log)

두 예외 PC를 [M7 명령과 대조](../../../build/qbox-apollo-qvp/tmex-todo-20261227/watchdog.s#L826)했다.
`0x00814fe8`은 R6의 다음 항목을 읽어 R9와 비교하는 반복문 안에 있다.
그 뒤 `0x00815082`에서 호출한 루틴 안에 앞선 예외의 PC `0x00814742`가 있다.
당시 LR은 `0x00815087`이었다. 두 경우 모두 스케줄러의 목록 순회 중에 예외가 관측됐다.

| 채널 1의 같은 트랩 직후 | 관측 |
|---|---|
| [설치 모듈](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product6/qbox.log#L10214) | `RUN_COMPUTE` PC `0x7fffff6e0080` 직후 IRQ19 `0x33005c5e00000001`. 이어 IRQ6과 치명 오류 ACK가 나타나고 완료값 쓰기가 보이지 않는다. |
| [AS0 계측 모듈](../../../build/qbox-apollo-qvp/tmex-todo-20261227/lists/qbox.log#L72508) | `0x10000360 → 0x10008360 → 0x02000950`을 읽었다. 같은 PC와 트랩 뒤 `0x100001000`에 `0x55`를 쓰고 EXTRACT가 `0x2a80`으로 전진했다. [축소 저장 시험](../../../build/qbox-apollo-qvp/tmex-todo-20261227/lists/store.log)은 통과했다. |

계측을 추가한 실행에서는 오류가 재현되지 않았고 [후속 Profiling](../../../build/qbox-apollo-qvp/tmex-todo-20261227/lists/profiling.log)도
33건을 통과했다. 목록 손상이나 특정 연산의 오답으로 단정할 수 없다.
이후 [명령 캐시 재검증](#fp16-저장과-명령-캐시-재검증)에서 같은 작업의 메모리 접근과 대기 횟수를 측정했다.

### 남아 있는 장치 정보 차이

[동일한 DRM 조회](../../../build/qbox-apollo-qvp/tmex-todo-20261227/fvp/full.c)를 사용했다.
아래 값은 Linux가 사용자 공간에 보고한 수치다.

| 항목 | FVP | QVP |
|---|---:|---:|
| 그룹당 스트림 | 8 | 8 |
| 스케줄러 그룹 슬롯 | 4,096 | 15 |
| 스트림 레지스터 | 128 | 96 |
| CSIF scoreboard 수 | 16 | 8 |
| `AS_PRESENT` | `0xff` | `0xffff` |
| `MMU_FEATURES` | `0x82830` | `0x103030` |
| `CSIF features` | `0x50` | `0x40` |

QVP의 16개 물리적 scoreboard 선택 슬롯과 각 슬롯의 카운터 8개는 서로 다른 필드다.
이 보고서의 오류 주입에서는 선택 슬롯의 수만 줄였다. 하드웨어 레지스터 ABI 전체,
전체 시스템 RSE·SI 부팅과 Khronos 적합성은 확인 범위 밖이다.

## 스트림 8개와 그룹 간 전환

[DRM 시험 도구](../../../qa-tests/tools/tmex/README.md)를 AArch64 정적 실행 파일로
빌드했다. [게스트 기록](../../../build/qbox-apollo-qvp/tmex-todo-20261227/stress/slots.log)의
SHA-256 접두사는 `851465b373a5`로 호스트와 일치했다. 이 시험은 제품과 동일한
채널·실행 코드에 도어벨, AS0 요청과 ACK 계측을 추가한 별도 모듈에서 실행했다.

| 실행 | 확인한 조건 | 결과 |
|---|---|---|
| 기본, `--overlap`, `--compete` | 기존 대기와 두 종류의 작업 전환 | PASS |
| `--all-streams` | CS0·1, 2·3, 4·5, 6·7마다 WAIT32·64의 대기, 펜스 두 개와 오류 필드 확인 | 8/8 PASS |
| `--cross-group` | 같은 VM의 낮은 우선순위 그룹 5와 중간 우선순위 그룹 6의 연산 | PASS |

그룹 6은 짧은 연산을 마친 직후 그룹 5의 두 번째 값 1과 아직 쓰지 않은 마지막 값
`0xffffffff`를 관측했다. 그룹 5가 끝났을 때 마지막 값은 `0x80000`이었다.
두 펜스가 신호를 보내고 두 그룹의 오류 상태가 모두 0이었으며 524,417개 출력이 일치했다.
동시에 8개 스트림을 실행하거나 셰이더 명령 안에서 강제로 중단하는 동작은 시험하지 않았다.

## FP16 저장과 명령 캐시 재검증

`vstore_half`의 한 셰이더는 연속된 64비트 명령 256개를 사용했다.
[명령 캐시](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_shader.h)의
기존 128개 항목에는 전반부와 후반부가 같은 위치에 들어갔다. 다음 작업 항목을 실행할 때
두 구간을 다시 읽었다. [GPU 작업 스레드](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_am.h)는
명령을 포함해 DMA 접근 16,384회마다 SystemC에서 10 ms를 기다리므로 이 충돌은 대기 횟수도 늘렸다.

| `0x7fffffe41700`의 첫 4,096개 작업 항목 | [128개 계측](../../../build/qbox-apollo-qvp/tmex-todo-20261227/narrow7/qbox.log#L7150) | [256개 계측](../../../build/qbox-apollo-qvp/tmex-todo-20261227/observe8/qbox.log#L12709) |
|---|---:|---:|
| 해석한 명령 | 1,249,280 | 1,249,280 |
| 명령 읽기 | 1,048,576 | 256 |
| 전체 DMA 접근 | 1,097,763 | 49,443 |
| 10 ms 대기 | 67회 | 3회 |
| 대기로 경과한 SystemC 시간 | 670 ms | 30 ms |

[128개 단독 실행](../../../build/qbox-apollo-qvp/tmex-fix-20261227/narrow7.csv)의 84개 디스패치와
[256개 계측 실행](../../../build/qbox-apollo-qvp/tmex-fix-20261227/observe8.csv)의 첫 84개를 대조했다.
각 쌍의 코드 주소, X 크기, 첫 구간의 실행 명령 수와 명령 범위가 일치했다.
총 대기는 8,892회에서 1,628회로 줄었다. [512개 계측 실행](../../../build/qbox-apollo-qvp/tmex-fix-20261227/wider7.csv)의
67~150번째도 합계가 1,628회였다. 계측 중에는 세 실행 모두 정상 완료했다.
따라서 캐시 충돌은 확인했으나 이전 SysTick 예외의 유일한 원인으로 확정할 수 없다.

제품에는 이 셰이더가 들어가는 **256개**를 적용했다. 기존 주소 태그와 필요한 명령만 읽는 동작,
펌웨어, 드라이버와 모델의 시간 설정을 유지했다. 256개를 넘는 명령열에서는 충돌이 남을 수 있다.
[회귀 시험](../../../hsoc-stack/tools/qbox-platform/tests/components/tmex_am/tmex_aw_tests.h#L447)은
두 번 실행했을 때 명령 읽기가 [기존 512회](../../../build/qbox-apollo-qvp/tmex-fix-20261227/gt-old.log)에서
[수정 후 256회](../../../build/qbox-apollo-qvp/tmex-fix-20261227/gt-new.log)로 줄고,
다른 주소가 같은 위치를 차지하면 원래 명령을 다시 읽는지 검사한다.

[Yocto 빌드](../../../build/qbox-apollo-qvp/tmex-todo-20261227/model-cache8.log) 후
[설치된 모듈](../../../build/qbox-apollo-qvp/tmex-todo-20261227/cache8.modules)로 각각 새로 부팅했다.
플랫폼은 4코어 AP Linux 단독, 실제 M7 펌웨어와 `--csf-groups`다. 게스트는 검사 도구를 넣은 WIC 사본을 썼다.
기존 대형 작업용 도우미는 Panthor `job_timeout_ms`를 쓸 수 있고 300,000 미만일 때만
시험 중에 300,000으로 설정하고 종료 시 복원한다. 연속 시험의 CTS 명령과 QA의 축소 저장에 적용했다.
아래 판정에는 종료 시점까지의 UART 및 QBox 로그와 M7 인계 횟수를 포함한다.

| 실행 | 결과 |
|---|---|
| [이전 실패 순서](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product8.probe) | [DRM 13건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product8/slots.log), [CL_UNORM_INT8 3D 21건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product8/methods.log), [축소 vstore_half](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product8/store.log), [Profiling 33건](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product8/profiling.log) 모두 PASS |
| [QA 함수 6개 그룹](../../../build/qbox-apollo-qvp/tmex-todo-20261227/qa8/summary.json) | 3D, 축소 저장 2종, Profiling 선별 3종, device timer 2종, FP16 읽기 2종, 큐 우선순위 총 11건 PASS |

[두 실행의 감사 결과](../../../build/qbox-apollo-qvp/tmex-fix-20261227/audit.log)에서 각 부팅의 M7 인계는 1회였고
watchdog, GLB_FATAL, ping 시간 초과 및 코어 덤프가 없었다. 두 게스트 모두 정상 종료했다.
저장 시험은 `-w '-[4096]'`로 입력을 축소했다. 이 결과는 43번 전체 입력과 장시간 안정성을 보장하지 않는다.

## FP16 저장의 반올림

기본 저장 시험을 통과한 모듈에서 [43번의 모든 이름을 실행](../../../build/qbox-apollo-qvp/tmex-todo-20261227/half8/linux-uart.log#L754)하자
`vstore_half_rtz`에서 [채널이 정지](../../../build/qbox-apollo-qvp/tmex-todo-20261227/half8/qbox.log#L16122)했다.
같은 시험을 [개별 계측](../../../build/qbox-apollo-qvp/tmex-todo-20261227/rtz8/qbox.log#L293)해
작업 항목 0, 셰이더 PC `0x7fffffffc1f0`의 명령 `0x00b200130000c081`에서
`BAD_SHADER`가 발생하는 것을 확인했다. 두 게스트는 오류를 확인하고 중단했다.
이때 남은 명령 예산은 134,217,713개였다. 앞서 관측한 M7 SysTick 예외와 구별된다.

이 명령은 `FADD.f32`로 음의 0을 더하고 하위 16비트에 0 방향으로 반올림한 결과를 쓴다.
기존 해석기는 packed FP16 연산에서만 방향 지정 반올림을 허용했다.
[명령 처리](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_shader.h#L421)를
바꿔 `FADD.f32`와 `FMA.f32`의 h0·h1 목적지도 기존 `half_sum`으로 반올림하고 나머지 절반을 보존한다.
이 변경에는 Mesa, 컴파일러, Linux 또는 CSF 바이너리 수정이 없다.

- [단위 시험](../../../hsoc-stack/tools/qbox-platform/tests/components/tmex_am/tmex_float_tests.h#L121)은
  0 방향 절삭, 음수 오버플로, 음의 0, 양·음의 무한대 방향과 반대쪽 16비트 보존을 확인한다.
  [수정 전](../../../build/qbox-apollo-qvp/tmex-fix-20261227/before-rtz.log) 실패했고
  [수정 후](../../../build/qbox-apollo-qvp/tmex-fix-20261227/after-rtz.log) 통과했다.
- [별도 호스트 검사](../../../build/qbox-apollo-qvp/tmex-fix-20261227/midpoints.cc)는
  0부터 최대 유한값까지 각 양의 FP16 구간과 마지막 오버플로 구간에서 양·음 부호,
  ¼·½·¾ 지점 및 네 반올림 모드를 조합했다. 실제 실패한 명령의 반올림 비트만 바꿔
  [761,856건](../../../build/qbox-apollo-qvp/tmex-fix-20261227/midpoints.log)을 통과했다.
  이 검사는 모든 FP32 비트열이나 NaN 페이로드를 열거하지 않는다.
- [Yocto 네이티브 모듈 재빌드](../../../build/qbox-apollo-qvp/tmex-todo-20261227/model-directed9.log)가 성공했다.
  [CTest](../../../build/qbox-apollo-qvp/tmex-todo-20261227/ctest-directed9.log) 81건과 4건,
  [TMEx 직접 실행](../../../build/qbox-apollo-qvp/tmex-todo-20261227/gtests-directed9.log) 93건,
  [호스트 pytest](../../../build/qbox-apollo-qvp/tmex-fix-20261227/host9.log) 98건을 통과했다.
  CTest와 TMEx 직접 실행에는 중복이 있다.

[새 설치 모듈](../../../build/qbox-apollo-qvp/tmex-todo-20261227/directed9.modules)의 `tmex_am.so` 해시 접두사는
`35698d6a4b16`이다. 실제 M7 그룹 모드에서 이전에 멈춘
[`vstore_half_rtz`](../../../build/qbox-apollo-qvp/tmex-todo-20261227/stores9/linux-uart.log#L793)와
[정렬 저장 `vstorea_half_rtz`](../../../build/qbox-apollo-qvp/tmex-todo-20261227/aligned9/linux-uart.log#L736)가
모두 통과했다. 각 시험은 기본 입력의 4,096배 간격으로 블록을 골랐다.

두 호스트 실행기가 시험 도중 SIGTERM으로 종료됐다. QBox 두 프로세스와 게스트 시험은 계속 실행됐다.
동일한 UART에 다시 연결해 원래 보낸 명령과 실행 식별자를 대조하고 각 명령의 종료 코드 및
CTS 결과를 수집했다. 호스트 실행기 종료 코드 143과 게스트 시험 결과를 따로 기록했다.

[명령별 결과](../../../build/qbox-apollo-qvp/tmex-fix-20261227/cases9.csv)와
[로그 대조](../../../build/qbox-apollo-qvp/tmex-fix-20261227/verified9.log)에서 두 게스트 모두
Linux 전원 종료까지 확인했다. 종료 과정에서 호스트 모니터가 프로세스 정보를 읽지 못해
QBox 자체 종료 코드는 확인할 수 없다. 7개 묶음 20건이 통과했다. CTS 43에 등록된 이름 13개 중
읽기 두 건과 roundTrip은 기본 입력, 저장 열 건은 축소 입력이다. 추가로 프로파일링 3건,
3D 이미지 1건(하위 21건), 기기 타이머 2건, 큐 우선순위 1건이 포함된다.

별도 [재실행](../../../build/qbox-apollo-qvp/tmex-fix-20261227/repeat9.log)은
[정상 종료](../../../build/qbox-apollo-qvp/tmex-todo-20261227/product9/result.json)했다.
DRM 스트림 13건(교차 실행 3건 포함), 3D 이미지 하위 21건, 비정렬 저장 기본 반올림과
RTZ 두 건(축소 입력), 프로파일링 33건이 통과했다. 이 결과는 그래픽 명령 추가 전 모듈에 해당한다.
