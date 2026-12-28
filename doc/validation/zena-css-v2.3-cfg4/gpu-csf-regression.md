# TMEx의 벡터 비교, CSF 상태 전이와 연산 선점

2026-12-27. Arm Zena CSS v2.3의 vanilla RD-Aspen Cfg4 11.32.5와 Apollo QVP에서 시험했다.
QVP는 AP 4코어의 Linux 단독 부팅으로 Panthor DRM과 실제 arch15.14 M7 펌웨어를 사용했다.
기본 C++ 스케줄러의 결과는 따로 표기했다. FVP는 원본 디스크를 복사하고 같은 CTS 실행 파일을 넣었다.
RSE·SI 전체 부팅, 렌더링과 하드웨어 성능은 이 시험의 범위 밖이다.

[회귀 결과 표](#62개-그룹의-결과) · [후속 재시험](#6-후속-수정과-재시험) · [큐·프로파일링·덤프 재검증](gpu-csf-followup.md) · [명령별 CSV](gpu-cts-regression.csv) · [남은 과제](gpu-debug-todo.md)

## 1. OpenCL CTS 7의 char8 오류

두 장치 모두 GPU ID가 `0xf0e0c`이고 Rusticl은 `Mali-TMEx MC4 (Panfrost)`를 선택했다.
아래 세 실행에서 같은 CTS 2025.04.14 실행 파일로 `test_relationals relational_any CL_DEVICE_TYPE_GPU`를 실행했다.
커널 캐시를 끄고 `BIFROST_MESA_DEBUG=shaders`로 각 실행의 마지막 NIR을 수집했다.

| 플랫폼과 사용한 Rusticl | 라이브러리 SHA-256 앞 12자리 | 결과 |
|---|---|---|
| [Vanilla Cfg4](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/char8.txt) | `9d56b3abfcfd` | char8에서 종료 139 |
| [QVP의 기존 이미지](../../../build/qbox-apollo-qvp/tmex-next-20261227/compare/apollo.txt) | `c3eb46e55f7b` | char8에서 종료 139 |
| [QVP에 FVP 라이브러리 로드](../../../build/qbox-apollo-qvp/tmex-next-20261227/compare/vanilla.txt) | `9d56b3abfcfd` | char8에서 종료 139 |
| [QVP의 시험용 Rusticl](../../../build/qbox-apollo-qvp/tmex-next-20261227/confirm/trial.txt) | `73a2f3d8118b` | any와 all 각각 char8·char16 포함 PASS |

오류 직전 [NIR](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/fvp.last.nir)은 개행과 끝 공백을 정규화한 결과 3,755바이트다.
세 파일의 SHA-256은 `2b6c8f387aec33effdaefed501d71303644f9fb630421a74347002d317bf553d`로 일치했다.
`%42`와 `%46`에 1비트 결과를 만드는 `ine`가 남아 명령 선택 단계에서 `Unhandled ALU op ine`가 발생했다.
앞선 벡터 폭의 GPU 제출은 성공했다. 실패한 char8 셰이더는 GPU가 실행할 명령을 생성하기 전에 중단됐다.

Mesa의 `src/panfrost/compiler/bifrost/bifrost_nir.c`에서 `bi_vectorize_filter()`는 기존에 2·3·4원소의
`ball_*`과 `bany_*`만 폭 1로 분해했다. 8·16원소의 입력과 결과가 모두 1비트일 때는 필터가 0을 반환한다.
이 경우 `pan_nir_lower_bool_to_bitsize()` 뒤에야 `nir_lower_alu_width()`가 비교를 생성해
Panfrost의 `ine_pan` 변환 시점을 놓친다. [수정 패치](../../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-graphics/mesa/files/0003-panfrost-lower-wide-boolean-reductions.patch)는
기존 비교 축약 처리에 8과 16을 추가한다. QVP Panthor 프로필의 Mesa에만 적용한다.

FVP에서 [디버그 옵션 없이 다시 실행](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/bare.txt)해도
종료 코드 139와 같은 오류가 나왔다. 두 플랫폼의 `test_relationals` 해시는
`68497d2b43dbe9920fd508c3e74fa31d86e7dabdd83f30c5b13ef9d33677d71d`였다.
[같은 CTS의 FVP FP16 시험](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/half.txt)은
`vload_half`·`vloada_half` 2개와 SPIR-V half → short 반올림 RTE·RTZ·RTP·RTN 4개가 통과했다.
이 6개는 QVP에서 [변환 명령을 수정한 사례](gpu-csf-iterator.md#fp16)다.

## 2. CSF 이벤트 차이

[기존 FVP 59건](gpu-csf-events.csv)과 [QVP](../../../build/qbox-apollo-qvp/tmex-next-20261227/states/normal.trace)를
비교했다. 같은 7종의 이벤트를 시간·사이클을 제외한 모든 필드로 대조하면 처음 29건이 일치한다.
`cs_release_iter`까지는 두 모델에서 세 번씩 획득하고 반납한다. 30번째부터 QVP가 CSG 0 종료로 먼저 진행한다.
발생 횟수의 차이 8건은 모두 `iter_state_change`에 속한다.

| 이벤트 | FVP | QVP |
|---|---:|---:|
| CSG 상태 | 10 | 10 |
| CS 상태 | 10 | 10 |
| CSHWIF 상태 | 12 | 12 |
| 사용자 도어벨 | 1 | 1 |
| iterator 획득 / 반납 | 3 / 3 | 3 / 3 |
| iterator 상태 | 20 | 12 |

type 0의 상태 번호는 양쪽 모두 `2 → 1 → 6 → 0`이다.
type 1과 2는 각각 FVP에서 `2 → 1 → 3 → 4 → 2 → 1 → 6 → 0`,
QVP에서 `2 → 1 → 6 → 0`으로 진행했다. FVP에서는 마지막 CSHWIF 전환 2.412 ms 뒤
type 0이 6으로 전환하고 type 1·2가 추가 저장·복구 경로를 거친다.
QVP에서는 `panthor_stop_group`이 먼저 관측되고 종료 처리 중 세 iterator가 함께 정리된다.
각 플랫폼의 펌웨어 타임스탬프는 순서를 해석하는 데 썼다. 양쪽의 연산 속도를 비교할 수 있는 수치는 아니다.

QVP는 [기본 상태](../../../build/qbox-apollo-qvp/tmex-next-20261227/idle/power.txt)에서
`enable_idle_timer with soi yoi`가 기록됐다. Panthor의 `idle_hysteresis_ns`를
2,000,000 → 1,000,000,000 → 10,000 → 2,000,000으로 바꿔도 모두 51건이었다.
[비교 집계](../../../build/qbox-apollo-qvp/tmex-next-20261227/states.csv)와 각 시험의 원본 추적을 대조했다.

### FVP의 유휴 대기 시간 대조

같은 FVP 세션에서 [2 ms](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/hello.csv)와
[1 s](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/high.csv)로 바꿔 실행하고
[시스템 설정을 복원](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/fast/console.log#L1089)했다.
두 실행 모두 결과는 `1234`다. 첫 실행은 기존 59건과, 두 번째는 QVP 9회 각각의 51건과
시간·사이클을 뺀 모든 필드와 순서가 일치한다. 2 ms 설정에서 CSHWIF 상태 2 이후
약 2.437 ms에 type 0 상태 6이 관측됐다. 1초 설정에서는 CSG 종료까지 약 42 ms밖에 걸리지 않았다.

[큐 해제를 10초 늦춘 QVP](../../../build/qbox-apollo-qvp/tmex-next-20261227/hold/held.trace)에서도
마지막 CSHWIF 전환부터 CSG 종료까지 약 10.42초가 걸렸고 51건이었다.
따라서 FVP의 추가 전이는 유휴 대기 시간이 끝나야 나타나는 경로와 관련된다.
QVP에서 AP의 큐 해제를 늦추는 것만으로 재현할 수 없었다.
QVP의 M7이 유휴 상태를 감지하고 저장에 진입하는 정확한 레지스터 조건은 미확인이다.
수치 일치를 위해 이벤트를 합성하거나 기본 유휴 시간을 바꾸지 않았다.

## 3. 대기와 선점

[Panthor DRM 시험](../../../qa-tests/tools/tmex/README.md)은 두 큐가 있는 하나의 CSG를 사용한다.
CS0이 시작 카운터를 1로 올리고 대기할 때 완료 카운터는 0이며 fence는 미완료여야 한다.
CS1이 신호를 보낸 뒤 두 fence가 완료되고 카운터가 정확히 1이 돼야 한다.

| 경로 | WAIT32의 신호 | WAIT64의 신호 | GIC 591 | 결과 |
|---|---|---|---|---|
| [Vanilla Cfg4](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/streams.txt) | 1 | `0x100000000` | 106 → 124 | PASS |
| [QVP M7](../../../build/qbox-apollo-qvp/tmex-next-20261227/preempt/m7.log) | 1 | `0x100000000` | 10 → 27 | PASS |
| [QVP 기본 C++](../../../build/qbox-apollo-qvp/tmex-next-20261227/preempt/cpp.log) | 1 | `0x100000000` | 10 → 17 | PASS |

FVP의 CS0은 두 번 모두 상태 `0xa`를 거쳤다. FVP에서의 비교 범위는 두 WAIT 시험이다.
[QVP M7 로그](../../../build/qbox-apollo-qvp/tmex-next-20261227/preempt/m7/qbox.log)에 IRQ 18의 WAIT 트랩
`0x27`·`0x35`, IRQ 19의 ADD 트랩 `0x25`·`0x33`, CS1 전용 EXTRACT `0x24000040`이 기록됐다.
M7이 신호 판정과 EXTRACT 발행을 담당한다. 단일 스트림의 지연된 도어벨은 EXTRACT 뒤에 재전달한다.
여러 스트림이 공유하는 도어벨은 형제 스트림의 신호를 막지 않도록 즉시 전달하고 미완료 꼬리마다 재확인한다.

M7 모드의 연산은 최대 4,096개 work-item씩 실행한다. 워크그룹의 모든 배리어를 마친 뒤
다음 그룹 번호, 명령과 CALL 스택, 레지스터, 디스크립터, 시각, 남은 실행 한도를 보존한다.
다른 실행 가능한 채널에 기회를 주고 정지·저장 요청이나 그룹 종료를 확인한 뒤 재개한다.
단일 워커가 번갈아 실행한다. 워크그룹 내부 명령 단위 선점과 여러 셰이더의 물리적 병렬 실행은 지원하지 않는다.

### 자원 요청으로 확인한 연산 뱅크

Mesa `src/panfrost/genxml/v15.xml`의 `CS REQ_RESOURCE` 필드에서 Compute, Fragment,
Tiler를 하나씩 켰다. M7은 [요청별 채널 기록](../../../build/qbox-apollo-qvp/tmex-next-20261227/stream/dispatch/qbox.log)에 다음과 같이 응답했다.
이 표는 채널 0 기준이다. CSF 타임라인의 `iterator_type` 숫자와 요청 비트의 순서는 별도로 다뤘다.

| 요청 | CSHWIF 오프셋 | 뱅크 | 연산 허용 |
|---|---|---|---|
| Compute `0x1` | `0x28` | `0x40031000` | 허용 |
| Fragment `0x2` | `0x2c` | `0x40032000` | 거부 |
| Tiler `0x4` | `0x30` | `0x40033000` | 거부 |

이전 코드는 Tiler 바인딩으로 연산을 허용했다. 일반 Mesa의 `0xf` 요청에서는 세 뱅크를 모두 획득해 문제가 드러나지 않았다.
연산용 뱅크만 요청한 [수정 후 추적](../../../build/qbox-apollo-qvp/tmex-next-20261227/stream/final/m7/check-trace.json)에서는
CS0의 131,073개 그룹이 32번 양보하고 CS1이 중간 결과 `(0x1, 0xffffffff)`를 관측했다.
완료 시 첫 값과 마지막 값은 `(0x1, 0x20000)`이었고 전체 출력 오류는 0개였다.


### 공유와 재개 반복 검증

한 CSG에서 JASID가 같은 두 스트림은 연산 뱅크를 함께 할당받을 수 있다.
다른 CSG나 다른 주소 공간의 중복 할당은 거부한다.
또한 `EMPTY`가 발생하고 M7이 해당 이벤트를 확인하는 사이에 새 명령을 추가할 수 있다.
꼬리 포인터가 바뀌고 RUN 상태가 유지되면 이벤트 확인 직후 처리 대기열에 다시 넣는다.
[실측](../../../build/qbox-apollo-qvp/tmex-next-20261227/stream/final/replay/qbox.log#L6895)에서
이전에는 별도의 START가 없어 정지했던 작업이 재개됐다.

초기 131,073개 워크그룹의 반복 시험 중 한 번은 CS1이 늦어 중간 상태를 관측하지 못했다.
최종 [검증용 프로그램](../../../qa-tests/tools/tmex/panthor-streams.c)은 524,289개 워크그룹을 사용하고,
`--compete`는 CS1의 짧은 연산을 마친 뒤 CS0의 첫 값과 마지막 값을 읽는다.
[계측한 QVP의 결과](../../../build/qbox-apollo-qvp/tmex-next-20261227/stream/final/replay/qa-final.json)는
WAIT32, WAIT64, `--overlap`, `--compete` 각각 5회 중 5회 통과했다.
10개 장기 작업 모두 4,096개마다 128회 양보했다. `--compete`에서는
[CS1의 128개 그룹이 끝난 뒤 CS0이 재개](../../../build/qbox-apollo-qvp/tmex-next-20261227/stream/final/replay/qbox.log#L14666)됐고
총 524,417개 출력이 일치했다. 서로 다른 CSG 간 연산 선점과 명령 단위 선점은 확인하지 않았다.

### 그룹 교체

CTS 9의 다중 문맥 시험에서 QVP가 멈춰서 [DRM만 사용하는 시험](../../../qa-tests/tools/tmex/panthor-groups.c)으로 분리했다.
한 VM에서 15개 그룹을 생성한 뒤 각 그룹이 서로 다른 워드에 1을 더하고 fence가 완료되는지 검사한다.
그룹은 마지막 제출이 끝날 때까지 해제하지 않는다.

처음에는 네 CSHWIF가 그룹과 스트림에 각각 한 슬롯씩, 총 8개의 scoreboard를 사용했다.
다섯 번째 그룹을 배치할 때 이전 그룹을 저장한 직후에도 슬롯 한 개는 반납 IRQ를 기다리고 있었다.
[기존 M7 추적](../../../build/qbox-apollo-qvp/tmex-next-20261227/evict/baseline-m7/qbox.log#L1991)에서
약 3.3초 후 덤프 도중 읽은 `0x40034330`은 이 정체 이후의 증상이다.

| [실험 조건](../../../build/qbox-apollo-qvp/tmex-next-20261227/evict/evidence.csv) | 구현 슬롯 | MCU의 `0x30000` 상위 바이트 | 완료 |
|---|---:|---:|---:|
| 기존 모델 | 8 | 8 | 4/15 |
| 저장 공간을 늘리고 [15:8]만 변경 | 16 | 8 | 4/15 |
| 저장 공간과 상위 바이트를 함께 변경 | 16 | 16 | 15/15 |

QVP는 `0x10010844`를 보고한다. 채널은 4개, 슬롯당 카운터는 8개로 유지했다.
[할당 순서](../../../build/qbox-apollo-qvp/tmex-next-20261227/evict/sb16-run/qbox.log#L633)는
새 쌍 할당 `0x805` 이후 기존 슬롯 4의 반납 IRQ였다.
[QA 실행](../../../build/qbox-apollo-qvp/tmex-next-20261227/evict/qa-groups.log)에서
15개 그룹이 완료됐고 GIC 591이 10에서 64로 증가했다.
해당 펌웨어에서 동작하는 구성이며 실리콘 용량과 덤프 레지스터의 의미는 미확인이다.

## 4. 회귀 기준 빌드와 검증

`apollo-qvp-panthor-cts.inc`를 포함한 [검증 설정](../../../build/qbox-apollo-qvp/tmex-next-20261227/cts.conf)에서
[이미지](../../../build/qbox-apollo-qvp/tmex-next-20261227/image.log) 9,968개 태스크와
[회귀 기준 네이티브 모델](../../../build/qbox-apollo-qvp/tmex-next-20261227/model.log) 1,390개 태스크가 성공했다.
[CTest](../../../build/qbox-apollo-qvp/tmex-next-20261227/check-final.log)는 플랫폼 81건과 동기화 4건 모두 통과했다.
플랫폼 시험 중 하나인 [tmex_am-tests](../../../build/qbox-apollo-qvp/tmex-next-20261227/gtests.log)를
직접 실행해 12개 suite, 86건 통과도 확인했다. [호스트 Python 검사](../../../build/qbox-apollo-qvp/tmex-next-20261227/pytest.log)는
런처와 QA 단위 시험 86건이다.

[이미지와 라이브러리](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/hashes),
[QBox 모듈](../../../build/qbox-apollo-qvp/tmex-next-20261227/final.modules)의 SHA-256 앞 12자리다.

| 대상 | 값 |
|---|---|
| nexios-image WIC | `15ee4c0436a8` |
| libRusticlOpenCL.so.1 | `5bce36889b76` |
| mali_csffw.bin | `1a2b8525aff6` |
| tmex_am.so | `7f7b936f66de` |
| tmex_csf_mcu.so | `bfec58d578a5` |

### 별도 검증용 이미지

위 WIC의 사본에 DRM 시험 두 개만 설치하고 `run_qbox_linux.sh`로 실행했다.
[회귀 기준 M7 게스트](../../../build/qbox-apollo-qvp/tmex-next-20261227/validation.probe)에서
WAIT32·64, `--overlap`과 `--compete`가 통과했다. 두 연산 시험의 출력 오류는 모두 0개였다.
15개 그룹이 모두 완료됐고 GIC 591은 72에서 125로 증가했다.
Hello, Simple Example, 양수·음수 입력의 Matrix Multiply도 통과했다.
이때 GIC 591은 126에서 181로 증가했다.
[CTS 8건](../../../build/qbox-apollo-qvp/tmex-next-20261227/validation/summary.json)은
관계 연산 2건과 FP16 6건을 기본 입력 크기로 실행한 결과다. 게스트는 [정상 종료](../../../build/qbox-apollo-qvp/tmex-next-20261227/validation/result.json)됐다.

[기본 C++ 게스트](../../../build/qbox-apollo-qvp/tmex-next-20261227/cpp-final.probe)에서도
두 WAIT, 같은 데모와 [CTS 8건](../../../build/qbox-apollo-qvp/tmex-next-20261227/cpp-final/summary.json)이 통과했다.
데모의 GIC 591은 31에서 61로 증가했다. 연산 중 스트림 전환과 15개 그룹 시험은 M7에서 수행했다.

FVP는 게스트가 `reboot: Power down`에 도달한 후 호스트 모델의 종료가 늦어져 전용 모델 프로세스에 SIGTERM을 보냈다.
[정지 로그](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/fast/fvp.log)와
[원본 이미지 해시](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/originals.check)를 확인했다.
디스크에서 다시 읽은 로그와 결과 파일 7개의 해시도 [게스트 출력과 일치](../../../build/qbox-apollo-qvp/tmex-next-20261227/fvp/uart-guest.check)했다.

### GPU 전체 목록

원본 WIC를 게스트마다 복사하고 `--csf-firmware`와 `--csf-groups`를 사용했다.
[OpenCL CTS 2025.04.14의 원본 목록](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/manifest.csv)에서
CPU 전용인 CL_FILTER_LINEAR 세 명령을 제외했다. [실행기](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/shards.py)는
게스트에서 목록의 해시, 장치명, Rusticl 경로와 해시를 확인하고
`CL_DEVICE_TYPE=CL_DEVICE_TYPE_GPU`로 각 실행 파일의 디렉터리에서 원래 인자를 전달했다.
처음에는 최대 6대가 명령을 나눠 실행했다. 마지막 15개 그룹은 동시 실행을 2대로 제한했다. 한 게스트에서 여러 명령을 연속 실행하므로 앞선 부하의 영향이 남을 수 있다.

게스트 명령 제한은 기본 300초, 7번 1,800초, 9번 3,600초, 43·52번 900초다.
Panthor의 `job_timeout_ms`는 명령 동안 최소 300,000으로 설정했다.
시간 제한과 실행 중단은 별도로 기록했다. 긴 로그는 앞뒤와 오류 일부를 보존했다.
그룹별로 JSON의 pass·fail·skip을 세었다. JSON 미생성 시 개별 시험의 통과 건수는 알 수 없다.
회귀 결과는 시간 제한을 둔 명령별 진단이며 Khronos 적합성을 판정하지 않는다.

실행이 중단됐을 때 [완료된 13개 그룹](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/interrupted/partial.csv)을 보존했다.
7·9·12·19·47·53번의 미완료 실행은 따로 보관하고 이미지와 모듈 해시를 대조한 뒤 처음부터 다시 실행했다.
두 번째로 호스트가 재부팅된 뒤 [완료된 47개 그룹](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/interrupted2/partial.csv)을 확인하고 9·29~33번과 미실행 9개 그룹을 재개했다.
이때 회귀용 이미지와 모듈 해시를 다시 확인했다. 병렬 실행 수를 줄이면서 종료한 게스트 두 대는 시험을 할당받기 전이었다.
중단된 [9번의 첫 장기 실행](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/sweep9/linux-uart.log)에는
`test_multiples`의 Panthor 작업 시간 초과 두 건이 기록됐다. 이 시도의 종료 코드와 JSON은 없어 최종 집계에 포함하지 않았다.

17번은 장치 분할을 16회 건너뛰고 JSON에 pass 9건을 기록했다.
54·56번도 mipmap 기능을 건너뛰고 pass를 기록했다. CSV에는 JSON 원본 집계와 기능 지원 여부를 따로 기록한다.

### 62개 그룹의 결과

[그룹별 명령, 결과와 로그 경로](gpu-cts-regression.csv)를 기준으로 집계했다.
[집계 스크립트](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/classify.py)는 종료 코드와 JSON을 함께 검사한다.
표의 단위는 CSV에 있는 실행 명령 하나다. 후속 수정에 대한 재시험은 이 표에 합산하지 않았다.

| 판정 | 이전 120초 진단 | 이번 회귀 | 이번 회귀의 의미 |
|---|---:|---:|---|
| PASS | 4 | 9 | 종료 코드 0, 실행한 항목 중 JSON 실패 없음 |
| FAIL | 1 | 2 | 10번 Atomics와 11번 Profiling에서 JSON 실패 확인 |
| ERROR | 3 | 2 | 20·43번에서 게스트 중단 |
| TIMEOUT | 38 | 33 | 제한 시간 내 명령이 끝나지 않음 |
| SKIP | 10 | 10 | 그룹의 모든 항목을 건너뜀 |
| UNSUPPORTED | 6 | 6 | 장치 분할·GL 공유·SPIR 1.2·mipmap 미지원 |
| 미실행 | 0 | 0 | 62개 명령을 전부 시도함 |

이전 PASS 4개는 다시 통과했다. 5·6·9·51·52번도 PASS로 바뀌었다.
두 실행은 시간 제한, 병렬도 및 모델이 달라 개선 폭을 코드 변경에만 귀속할 수 없다.
52번은 JSON에 pass 231건과 skip 3건을 남겼다. 40번은 16건 중 double 8건을
실행하지 않고 pass로 보고했다. 6번도 FP64를 생략했다. 9번의 장치 조건은 아래에 따로 기록했다.

TIMEOUT 중 8·13·14번은 300초 뒤 종료 유예 구간까지 진행해 종료 코드 137을 반환했다.
나머지는 124를 반환했다. 이미지 시험에서 `channel execution failed`도 관측했으므로
모든 시간 초과를 연산 속도로 설명할 수 없다. 직접적인 증거가 없는 경우 CSV의 마지막 출력은
당시 진행 위치만 나타낸다. 미완료 그룹에서 출력된 개별 성공 메시지는 전체 성공으로 세지 않았다.

## 5. 회귀 중 발견한 문제

### 3번 API의 연속 제출

[첫 실행](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/groups/3/log)은 `kernel_arg_changes`에서 300초를 넘겼다.
[CSG1의 링](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/sweep6/qbox.log#L6663)에
`0x780`부터 `0x1a80`까지 128바이트 작업 38개가 들어왔다. 앞의 네 작업 뒤 다섯 번째 연산이 거부됐다.
Linux의 [prepare_job_instrs()](../../../hsoc-stack/components/primary_compute/linux/drivers/gpu/drm/panthor/panthor_sched.c#L969)는
각 작업에 사용자 명령을 호출하는 CALL과 완료 신호를 넣는다.
기존 모델은 여러 작업에 연산 네 번의 제한을 한꺼번에 적용했다.

[기존 구현](../../../build/qbox-apollo-qvp/tmex-next-20261227/evict/batch/orig.log)에서 재현한 뒤
[명령 처리기](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_scheduler.h)에서
최상위 CALL마다 연산 횟수를 초기화했다. 중첩 호출과 트랩 복귀 시에는 횟수를 유지한다.
전체 명령 8,192개 제한은 유지했다. [38개 작업과 중첩 호출 시험](../../../build/qbox-apollo-qvp/tmex-next-20261227/evict/batch/patched.log)이 통과했다.
[시험용 M7 구성](../../../build/qbox-apollo-qvp/tmex-next-20261227/batch-trial.probe)에서도
`kernel_arg_changes`가 100개 연산을 제출하고 결과를 모두 확인했다.

### 7번 Relationals의 남은 시간 제한

[전체 명령](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/groups/7/log)은
`char8`과 `char16`을 처리하고 `shuffle_function_call`에서 1,800초 제한에 도달했다.
벡터 축약 두 사례를 통과했지만 전체 그룹의 JSON 결과는 생성되지 않았다.

### 9번 다중 문맥과 큐

[최종 실행](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/groups/9/log)은
단일 GPU에서 200개까지 문맥 생성을 시도해 127개를 생성하고 추가 반복 5회를 마쳤다.
이 사례의 CTS 소스 `test_multiple_contexts.cpp`는 최대 200개, 최소 1개로 호출한다.
[Panthor의 풀당 그룹 상한](../../../hsoc-stack/components/primary_compute/linux/drivers/gpu/drm/panthor/panthor_device.h#L1070)은 128개다.
상한과 실제 동시 생성 수는 구분해야 한다. 2·3·4개 문맥 시험과 100개 큐에서
커널 3,200건을 실행한 시험이 통과했다. 명령은 종료 코드 0, JSON은 pass 7건이다.
`two_devices`는 장치 하나만 발견해 건너뛴 후 pass로 기록했다. 두 GPU의 동시 실행은 미검증이다.

### 10번 Atomics의 비트 마스크

[원본 명령](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/groups/10/log)에서 13건 중
`atomic_and`·`atomic_or`·`atomic_xor`가 실패했다. [세 항목을 분리](../../../build/qbox-apollo-qvp/tmex-next-20261227/atomic.json)해도 같은 오답이 나왔다.
셰이더의 `LSHIFT_AND.i32`와 `LSHIFT_OR.i32`는 `0x1f1e1d1c.b3`와 `0x01000000.b3`에서
각각 31과 1을 선택해 작업 번호의 하위 5비트로 마스크를 만든다.
[셰이더 실행기](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_shader.h)는
첫 입력의 선택 필드를 무시하고 32비트 전체를 사용했다.
32비트 시프트와 논리 연산을 결합한 9개 명령에서 첫 입력을 선택한 후 시프트하도록 수정했다.

[실제 디스크에서 읽은 캐시 24개](../../../build/qbox-apollo-qvp/tmex-next-20261227/atomic-review/replay.csv)를
호스트에서 재생했다. 수정 전 최종값은 20개, 갱신 전 반환값은 24개에서 틀렸다.
전역 XOR의 최종값은 잘못된 마스크가 짝수 번 반복돼 일치했다.
수정 후 24개 모두 최종값과 반환값이 일치했다. 이 수치는 호스트의 셰이더 재생 건수다.

### 11번 Profiling

[첫 실행](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/groups/11/log)에서 33건 중
`execute_multipass`만 실패했다. CTS의 `profiling/execute_multipass.cpp` 105~128행은
전역 크기 256×128×32와 장치의 최대 작업 그룹 크기 및 각 차원의 상한에서 지역 크기 256×1×1을 계산한다.
같은 `read3d` 커널을 빌드한 [별도 조회 프로그램](../../../build/qbox-apollo-qvp/tmex-next-20261227/limit.c)에서
[장치 상한 256, 커널 상한 32](../../../build/qbox-apollo-qvp/tmex-next-20261227/post/read3d.log)를 확인했다.
각 차원의 상한은 모두 256이며 강제 크기는 없다.
Rusticl의 `api/kernel.rs` 792~797행은 커널 상한을 초과한 요청을 제출 전에 거부한다.
CTS의 180행에서 호출한 `clEnqueueNDRangeKernel`은 `CL_INVALID_WORK_GROUP_SIZE`를 반환했다.
단독 실행에서도 재현했다. CTS와 장치가 광고하는 상한은 그대로 유지했다.

[재시험](../../../build/qbox-apollo-qvp/tmex-next-20261227/post/profiling.log)에서는
`profiling_timebase`도 실패했다. [단독 실행 5회](../../../build/qbox-apollo-qvp/tmex-next-20261227/timing/timebase.json) 중
1회 통과했고 4회 실패했다. [첫 번째로 실패한 비교](../../../build/qbox-apollo-qvp/tmex-next-20261227/timing.probe#L154)는
`deviceTimeBeforeQueue < eventQueue`가 3회, `eventQueue < deviceTimeAfterQueue`가 1회다.
실행마다 결과가 달라 연속 제출이나 비트 마스크 수정에서 비롯된 회귀로 단정할 수 없다.

[별도 계측 프로그램](../../../build/qbox-apollo-qvp/tmex-next-20261227/clockcheck.c)에서 빈 커널을
사용자 이벤트 뒤에 대기시키고, 등록 전·등록·등록 후·제출·종료·완료 확인 후 시각을 순서대로 기록했다.
[32회 실측](../../../build/qbox-apollo-qvp/tmex-next-20261227/timestamps/clockcheck.log)에서
등록 전·등록·등록 후 세 값이 모두 같은 경우가 24회, 앞쪽 두 값만 같은 경우가 3회,
뒤쪽 두 값만 같은 경우가 2회였다. 두 부등식이 모두 성립한 경우는 3회였다.
이 세 시각이 역전된 경우는 없었다. 이 계측은 CTS 결과와 별개다.

Rusticl의 `api/device.rs`와 `core/queue.rs`는 두 경로에서 모두 `get_timestamp()`를 사용한다.
Panfrost는 `DRM_PANTHOR_DEV_QUERY_TIMESTAMP_INFO`의 `current_timestamp`를 나노초로 환산한다.
[QBox의 MMIO 처리](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_am.h#L609)는
`sc_time_stamp()`를 읽고 [GPU 카운터](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_aw.h#L79)는
이를 125 MHz 틱으로 변환한다. 보고된 해상도는 8 ns지만 같은 시뮬레이션 시각에 여러 번 읽으면 같은 값이 나온다.
각 접근에서 AP의 로컬 시간과 SystemC 시간이 실제로 어떻게 진행했는지는 추가 계측이 필요하다.

### 19번 이미지 조회의 명령 처리

[명령 추적](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/sweep10/qbox.log)에
`unhandled CS opcode 0x31`이 남았다. Mesa v15의 `HEAP_OPERATION`이며 모델은 이 명령에서 멈춘다.
그래픽스 힙 동작은 이번 연산 모델에 구현하지 않았다.

### 20번과 43번의 M7 중단

[20번](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/sweep13/linux-uart.log)에서
Linux는 FW ping 시간 초과와 리셋 요청을 기록했고 [덤프 중](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/sweep13/qbox.log)
`0x40034130`을 읽을 때 M7이 멈췄다.
[43번 첫 실행](../../../build/qbox-apollo-qvp/tmex-next-20261227/product/sweep3/qbox.log#L904)에서는
24개 연산 뒤 CS1의 EXTRACT가 INSERT와 같은 `0xc80`까지 진행했다.
[IRQ6 일곱 번](../../../build/qbox-apollo-qvp/tmex-next-20261227/evict/sweep3-timing.csv) 이후 같은 덤프 주소에서 멈췄다.
이때 UART에는 ping 시간 초과가 없었다.
[연속 제출 수정 후 재시험](../../../build/qbox-apollo-qvp/tmex-next-20261227/batch-trial/linux-uart.log#L753)에서는
`vload_half`·`vloada_half`·`roundTrip` 통과 후 `vstore_half`에서 ping 시간 초과가 기록됐다.
[마지막 연산](../../../build/qbox-apollo-qvp/tmex-next-20261227/batch-trial/qbox.log#L17916) 뒤
IRQ19의 SYNC_ADD64 트랩을 거쳐 덤프에서 중단됐다.
세 실행이 같은 이유로 덤프에 진입했는지는 미확인이다.

## 6. 후속 수정과 재시험

연속 제출과 시프트 입력 선택을 수정한 후 [QBox 네이티브 빌드](../../../build/qbox-apollo-qvp/tmex-next-20261227/model-after.log)에서
1,390개 작업이 모두 성공했다. 로컬 해시 동등성 서버와 sstate 미러를 함께 쓴다는 경고가 한 건 있었다.
[설치된 모듈](../../../build/qbox-apollo-qvp/tmex-next-20261227/after.modules)의 SHA-256 앞 12자리는
`tmex_am.so`가 `5a40a2605d9a`로 바뀌고 `tmex_csf_mcu.so`는 `bfec58d578a5`로 유지됐다.
배포 WIC와 게스트 펌웨어는 62개 명령을 실행할 때와 같다.

- [CTest](../../../build/qbox-apollo-qvp/tmex-next-20261227/check-after.log) 두 묶음 81건과 4건,
  [TMEx 단위 시험](../../../build/qbox-apollo-qvp/tmex-next-20261227/gtests-after.log) 88건이 통과했다.
  새 회귀 시험은 `DispatchLimitFollowsKernelJobs`와 `ShiftWidening`이다.
- [호스트 pytest](../../../build/qbox-apollo-qvp/tmex-next-20261227/pytest-after.log) 87건과
  [정적 구성 검사](../../../build/qbox-apollo-qvp/tmex-next-20261227/map-after.json) 98건이 통과했다.
- [M7과 Panthor DRM](../../../build/qbox-apollo-qvp/tmex-next-20261227/after.probe)에서 WAIT32·64와
  `--overlap`·`--compete`가 통과했다. 두 연산 시험은 각각 `interleaved=1`, 출력 오류 0개였다.
  15개 그룹이 완료되며 GIC 591이 68에서 119로 증가했다. Hello의 결과는 `1234`였고
  Simple Example과 Matrix Multiply 두 입력도 통과했다. 데모 동안 인터럽트가 119에서 177로 증가했다.
- [선별 CTS 9건](../../../build/qbox-apollo-qvp/tmex-next-20261227/after/summary.json)은
  `kernel_arg_changes`, 관계 연산 2건, FP16 6건이다.
  다른 게스트에서 [Atomics 4건](../../../build/qbox-apollo-qvp/tmex-next-20261227/timing/atomics.json)도 통과했다.
  이 4건은 아래 Atomics 전체 명령과 겹친다.

### 원래 인자로 다시 실행한 세 명령

| 그룹 | 전체 회귀 시점 | 후속 수정 후 | 관측 |
|---|---|---|---|
| [3 API](../../../build/qbox-apollo-qvp/tmex-next-20261227/api-retest/api.log) | TIMEOUT | TIMEOUT, 124 | `kernel_arg_changes`와 `kernel_arg_multi_setup_random` 통과. `queue_hint`의 `cl_khr_priority_hints` 출력 후 300초 제한 도달 |
| [10 Atomics](../../../build/qbox-apollo-qvp/tmex-next-20261227/post/atomics.log) | FAIL, 10/13 통과 | PASS, 13/13 통과 | AND·OR·XOR 오답 해소 |
| [11 Profiling](../../../build/qbox-apollo-qvp/tmex-next-20261227/post/profiling.log) | FAIL, 32/33 통과 | FAIL, 31/33 통과 | `execute_multipass`와 `profiling_timebase` 실패 |

API 재시험은 새 디스크 사본에서 실행했다. Atomics와 Profiling은 또 다른 사본에서 이 순서로 실행했다.
API의 300초는 명령 전체의 제한이다. `queue_hint`는 아래에서 별도 게스트로 분리했다.
[CSV](gpu-cts-regression.csv)의 `status`는 전체 회귀 결과이며 `retest_*`에만 이번 세 명령의 결과를 기록했다.
API는 JSON이 없어 개별 통계가 0으로 표시된다. 재시험 열이 비어 있는 59개 명령은 후속 수정 후 다시 실행하지 않았다.

### 큐 우선순위와 자원 요청

CTS의 `api/test_queue_hint.cpp`는 높은 우선순위, 중간 우선순위, 낮은 우선순위의 순서로
각각 큐를 만들고 벡터 복사 결과를 읽는다. Mesa `pan_csf.c`는 우선순위를 DRM 그룹에 전달한다.
Panthor AM의 [그룹 설정](../../../hsoc-stack/components/primary_compute/linux/drivers/gpu/drm/panthor/am/panthor_sched.c#L622)은
[CSG_CONFIG 하위 4비트](../../../hsoc-stack/components/primary_compute/linux/drivers/gpu/drm/panthor/am/panthor_fw_iface.h#L217)에
높음 2, 중간 1, 낮음 0을 기록한다.

| 실행 | 자원 요청까지 진행한 마지막 큐 | 마지막 요청 직전의 EXTRACT / INSERT |
|---|---|---|
| [API 전체 재시험](../../../build/qbox-apollo-qvp/tmex-next-20261227/api-retest/qbox.log#L9847) | CSG4, IRQ18, 낮음 | `0x80 / 0x100` |
| [queue_hint 단독](../../../build/qbox-apollo-qvp/tmex-next-20261227/hint/qbox.log#L158) | CSG2, IRQ20, 낮음 | `0x80 / 0x100` |
| [낮은 우선순위부터 시작](../../../build/qbox-apollo-qvp/tmex-next-20261227/lowfirst/qbox.log#L177) | CSG1, IRQ19, 낮음 | `0x80 / 0x100` |

[별도 복사 프로그램](../../../build/qbox-apollo-qvp/tmex-next-20261227/priority.c)에서
낮음 → 중간 → 높음 → 중간 → 낮음으로 큐를 만들고 매번 서로 다른 정수 1,024개를 복사했다.
처음 네 큐의 값이 전부 일치했다. 같은 CSG1의 낮은 우선순위 요청도
[첫 실행에서는 연산을 시작하고 EXTRACT가 전진](../../../build/qbox-apollo-qvp/tmex-next-20261227/lowfirst/qbox.log#L62)했다.
따라서 낮은 우선순위의 실행 자체는 가능하다.

[단독 CTS](../../../build/qbox-apollo-qvp/tmex-next-20261227/hint/hint.log)도 300초 제한에 도달했다.
[별도 프로그램](../../../build/qbox-apollo-qvp/tmex-next-20261227/lowfirst/priority.log)은 마지막 낮은 우선순위 큐에서
Panthor가 `job timeout`을 기록했고 115초 제한으로 종료됐다. 둘 다 종료 코드는 124다.
세 실행 모두 마지막 `REQ_RESOURCE 0xf` 트랩(`0x220000000000000f`) 뒤에 `RUN_COMPUTE`가 없었다.
[이 명령의 자원 할당](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_scheduler.h#L242)은
M7이 처리한다. 중간 우선순위 다음에 낮은 우선순위를 요청하는 순서에서
기존 iterator의 반환, 새 바인딩, 트랩 해제 순서를 대조할 필요가 있다.
앞서 확인한 유휴 상태 전이 차이와 같은 원인인지는 미확인이다.
