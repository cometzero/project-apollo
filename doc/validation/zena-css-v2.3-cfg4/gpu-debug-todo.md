# Cfg4 GPU 디버깅 후속 TODO

2026-12-28 · [Cfg4 실측과 재현 방법](gpu-debug.md) · [Apollo QVP 모델 범위](../../qbox-fvp-emulation-project.md#experimental-panthor-profile)

먼저 4코어 Baremetal에서 같은 입력을 FVP와 QVP에 넣고 처음 달라진 출력을 보존한다. 양쪽의 커널, Mesa 패치, CSF 파일 해시, 드라이버 설정, 스케줄러 종류를 함께 기록한다. QVP의 기본 C++ 스케줄러와 Linux 단독 부팅의 `--csf-firmware FILE --csf-groups` 결과를 분리한다.

## 1. 원인 분리에 필요한 관측

- [x] **FVP 기준 확보**. AP의 Panthor 초기화와 제출 중단점, GPU IRQ, 단일 CSHWIF 이벤트 12건, CSF 이벤트 7종 59건을 확인했다. 세 실행 모두 결과는 `1234`였다. [실측 CSV](gpu-csf-events.csv)
- [x] **단일 채널 QVP의 CSF 타임라인 비교**. 실제 M7 그룹 모드에서 7종을 켜고 `opencl-helloworld`를 세 번 실행했다. 매번 4종 33건, 결과 `1234`였다. FVP 59건과 대조해 10번째 이벤트에서 처음 달라지는 것을 확인했다. [실측 비교](gpu-csf-compare.md) · [QVP CSV](gpu-csf-qvp-events.csv)
- [x] **두 그룹과 iterator**. [4채널 비교](gpu-csf-multichannel.md)에서 양쪽 모두 그룹 4개, 동시 대기한 연산 두 개와 7종 이벤트를 확인했다. 두 차례씩 행렬 결과와 자원 반납을 검증했다.
- [x] **iterator 재획득과 지연**. [재획득 순서와 호스트 주기 검증](gpu-csf-iterator.md)에서 다른 채널의 자원 요청과 대기 중인 SYNC 트랩이 겹친 사례를 확인했다. 중복 바인딩과 시뮬레이션 정체 후 검사 주기가 누적되는 문제를 수정했다.
- [x] **단일 작업 상태 전이 비교**. [FVP와 QVP 대조](gpu-csf-regression.md#2-csf-이벤트-차이) 결과 8건은 type 1·2 각각의 유휴 저장·복구였다. FVP에서 유휴 대기 시간을 1초로 늘리면 양쪽의 51건이 일치했다.
- [ ] **QVP 유휴 감지**. [기본 설정](gpu-csf-followup.md#유휴-전이-비교)에서 큐 힌트는 167 대 143, 복사 5회는 227 대 195였다. QVP에서 10 µs로 줄이거나 AP의 큐 해제를 10초 늦춰도 단일 작업은 51건이었다. [동기화 설정별 시험](gpu-csf-followup.md#유휴-전이-추가-대조)에서도 자원 반납과 다음 획득 사이의 MCU SLEEP은 보이지 않았다. M7의 타이머 처리와 그룹 종료 요청의 순서를 구분한다.
- [ ] **FVP 관측 경로 분리**. AP 물리 MMIO 읽기 실패와 CPU 3 RCU 정체는 별도 세션에서 재현 여부를 판정한다. 성공한 7종 구성에서 한 번에 한 가지 조건만 바꾼다. Iris 응답, 네 AP의 PC 변화, UART 진행, IRQ 증가를 모두 확인하기 전에는 두 원인을 연결하지 않는다.
- [ ] **레지스터 트레이스 범위**. `INFO_ReadRegister`·`INFO_WriteRegister`가 실제 값을 보내는 구간을 확인한다. 수신이 없으면 드라이버의 읽기 직후 명령에서 반환 레지스터를 수집해 비교한다. 이벤트 미수신만으로 장치가 MMIO를 수행하지 않았다고 결론 내릴 수 없다.
- [x] **대형 이미지의 QVP 시각 지연**. [AP와 SystemC 동기화 후](gpu-csf-followup.md#대형-이미지-재검증) `imagedim_pow2`의 196개 크기를 통과했다. 계측 실행에서 AP 최대 선행 시간은 13.864 ms, 분리해 측정한 ping 38건의 최댓값은 190.041 ms였다. 드라이버 제한 20초는 유지했다.
- [ ] **FVP의 FW ping 대조**. FVP의 `panthor_fw_ping_work`에서 요청과 완료 시점의 AS0 공유 페이지, 도어벨 0, IRQ 설정·해제를 대조한다. 디버거 정지 시간을 제외하고 같은 시간 기준으로 지연 구간을 나눠야 한다. [QVP 재현 기록](../../../build/qbox-apollo-qvp/tmex-cts-62/report-ko.md)
- [x] **FP16 저장 중 과도한 DMA 대기**. [명령 캐시 충돌 수정과 회귀 검증](gpu-csf-followup.md#fp16-저장과-명령-캐시-재검증) 후 설치 모듈에서 [이전 watchdog 발생 순서](gpu-csf-followup.md#fp16-연속-실행과-watchdog)를 끝까지 통과했다. 축소 저장 회귀 시험을 QA에 추가했다.
- [x] **다섯 번째 그룹 정체**. M7이 이전 scoreboard를 반환하기 전에 새 슬롯이 필요했다. [15개 DRM 그룹](gpu-csf-regression.md#그룹-교체)에서 16개 슬롯을 보고하고 할당해 교체를 검증했다.
- [x] **M7의 예외 덤프 읽기와 오류 전달**. [8슬롯 오류 주입](gpu-csf-followup.md#예외-덤프와-재기동)에서 네 채널의 덤프, GLB_FATAL, Linux 장치 코어 덤프와 M7 재기동을 확인했다.
- [x] **예외 후 새 작업**. [재기동 후](gpu-csf-followup.md#예외-덤프와-재기동) 새 DRM 그룹에서 WAIT32·64를 모두 통과했다.
- [ ] **예외 후 복구**. suspend 중 유휴 타이머 해제 오류와 하드웨어 복귀 스택은 미해결이다. 기존 작업의 복구 여부를 검증한다.
- [x] **CSF 로그와 DMA**. [로그 제어값과 AS0·AS1 실측](gpu-csf-followup.md#펌웨어-로그와-dma)에서 DMI 획득 및 재사용을 확인했다. 현재 GPU 연결에는 시스템 SMMU가 개입하지 않는다.

## 2. OpenCL CTS 오답 분석

| 상태 | QVP의 이전 증상 | 디버깅과 완료 조건 |
|---|---|---|
| [x] CTS 3 중 1건 | `kernel_arg_changes`에서 연속 제출 정체 | [최상위 CALL마다 연산 횟수를 초기화](gpu-csf-regression.md#3번-api의-연속-제출)했다. 선별 실행과 API 재시험에서 해당 항목을 통과했다. |
| [x] CTS 3 중 1건 | `queue_hint`의 중간 → 낮은 우선순위 전환 정체 | [마지막 바인딩이 해제된 iterator의 유휴 IRQ](gpu-csf-followup.md#우선순위-전환)를 구현했다. FVP와 QVP에서 복사 5회와 큐 힌트 시험을 통과했다. |
| [x] CTS 3 중 1건 | 3D 지역 크기 추천 중 명령 수 한도 소진 | [명령 한도 계산 수정](gpu-csf-followup.md#3d-작업-크기와-명령-수-제한) 후 소수 입력과 전역 오프셋을 포함한 6개 경로를 통과했다. |
| [x] CTS 7 중 2건 | `char8` any/all에서 [Unhandled ALU op ine](../../../build/qbox-apollo-qvp/tmex-cts-62/groups/7/log) | [FVP 재현과 QVP 수정](gpu-csf-regression.md#1-opencl-cts-7의-char8-오류). 8·16원소 축약을 불리언 변환 전에 분해했다. |
| [x] CTS 10 | `atomic_and`·`atomic_or`·`atomic_xor` 오답 | [시프트 입력 선택을 수정](gpu-csf-regression.md#10번-atomics의-비트-마스크)하고 원래 명령으로 13건을 모두 통과했다. |
| [x] CTS 11 | `execute_multipass`에서 지역 크기 256 요청 거부 | [Cfg4의 스레드 정보](gpu-csf-followup.md#커널-한도와-시각)를 반영해 원본 CTS를 통과했다. |
| [x] CTS 11 | `profiling_timebase`의 시각 중복 | [AP 가상 시각으로 변경](gpu-csf-followup.md#커널-한도와-시각)하고 FVP와 QVP에서 각각 32회 시각 순서를 확인했다. |
| [x] CTS 43 중 2건 | `vload_half`·`vloada_half`가 `0x0001`을 0으로 변환 | QVP에서 DX11의 FP16 비정규수 보존을 수정하고 두 시험을 통과했다. |
| [x] CTS 43 저장 RTZ | `vstore_half_rtz`에서 `BAD_SHADER`로 채널 정지 | [h0·h1 목적지 반올림](gpu-csf-followup.md#fp16-저장의-반올림)을 적용하고 정렬·비정렬 RTZ 저장을 축소 입력으로 확인했다. |
| [x] CTS 52 중 4건 | SPIR-V `half` → `short`에서 RTE·RTP·RTN 오답 | QVP에서 목적지 h0·h1 변환을 수정했다. RTZ를 포함한 네 시험을 통과했다. |

[이전 QVP 진단](../../../build/qbox-apollo-qvp/tmex-cts-62/groups.csv)과 [수정 후 선별 검증](gpu-csf-iterator.md#fp16)을 구분한다. [FVP 대조](gpu-csf-regression.md#1-opencl-cts-7의-char8-오류)에서도 6개를 통과했다. 그룹 전체 판정은 아래 회귀 결과를 따른다.

## 3. 회귀 및 모델 범위

- [x] **FVP turbo의 OpenCL 실행 확인**. Cfg4 11.32.5에서 `turbo_threads=0`으로 두 정수 부하를 비교했다. [실측 40건과 분석](gpu-csf-compare.md#측정-결과)
- [ ] **FVP 다중 스레드 호환성**. `turbo_threads=4`는 기본 Stream ID 인코딩에서 Panthor 초기화 중 FVP가 중단됐다. 지원되는 조합을 Arm 릴리스별로 확인한 후 같은 인코딩에서 부팅, OpenCL readback, SMMU Stream ID 유지 여부를 확인한다. [오류 원문](gpu-csf-compare.md#4스레드에서-확인한-실행-제한)
- [x] **다중 스트림과 선점**. [DRM 시험](gpu-csf-regression.md#3-대기와-선점)에서 같은 CSG의 CS0·CS1, `SYNC_WAIT32/64`, 워크그룹 경계에서 양보 후 재개와 최종 결과를 확인했다.
- [x] **CS2~CS7과 서로 다른 CSG의 연산 전환**. [추가 DRM 시험](gpu-csf-followup.md#스트림-8개와-그룹-간-전환)에서 네 쌍의 대기·재개와 다른 그룹의 짧은 연산이 먼저 끝나는 동작을 확인했다.
- [x] **명령 경계 선점**. [단일 워크그룹 관찰](gpu-execution.md#명령-경계-선점)에서 같은 레인이 저장한 중간값과 마지막 값, 두 스트림의 출력과 완료 상태를 대조했다.
- [ ] **실행 범위**. 셰이더 ISA의 modifier·반올림·이미지 필터 조합을 검증한다. 보호 큐는 [RD-Aspen의 보호 렌더링 제약](../../../arm-zena-css/documentation/topics/design/gpu.md) 때문에 별도 검증 기준을 마련할 때까지 보류한다. [현재 QVP 제약](../../../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#firmware-scheduling-with-four-compute-channels)
- [x] **다중 문맥과 100개 큐**. [9번](gpu-csf-regression.md#9번-다중-문맥과-큐)에서 문맥 127개 생성, 5회 반복, 100개 큐의 커널 3,200건 실행을 확인했다. 두 GPU 동시 실행은 건너뛰었다.
- [x] **CTS 성공 오판 방지**. [실패 로그 재검사](gpu-csf-followup.md#m7-응답과-실행-시각-동기화)에서 CTS JSON이 `pass`여도 캡처된 Panthor 치명 오류, 시간 초과와 Mesa 제출 실패를 거부하도록 했다.
- [ ] **부하와 안정성**. 다중 문맥 병렬 부하와 20~23번 이미지 전체 형식, 43번 전체 입력을 검증한다. [3D와 축소 저장 시험](gpu-csf-followup.md#fp16-저장과-명령-캐시-재검증)은 통과했다. 장시간 반복 시 watchdog이 재발하면 IRQ6·IRQ19 순서와 M7 스케줄러 목록을 함께 기록한다. Linux 단독 부팅에서 제외한 SI 동작은 전체 부팅에서 검증한다.
- [x] **GPU 전체 목록 회귀**. [62개 명령](gpu-cts-regression.csv)을 모두 실행했다. [회귀 기준 결과](gpu-csf-regression.md#62개-그룹의-결과)는 PASS 9, FAIL 2, ERROR 2, TIMEOUT 33, SKIP 10, UNSUPPORTED 6이다.
- [x] **세 명령 재시험**. [수정한 모듈](gpu-csf-regression.md#6-후속-수정과-재시험)에서 3번 API는 TIMEOUT, 10번 Atomics는 PASS, 11번 Profiling은 FAIL이다. 전체 회귀 결과와 분리했다. 이후 [재검증](gpu-csf-followup.md)에서 Profiling 33건과 Atomics 13건을 통과했다. [3D 명령 한도 조정 후](gpu-csf-followup.md#3d-명령-한도-조정-후) API 전체에서 115건이 통과하고 5건은 건너뛰었다.
- [x] **대형 이미지에서 M7 응답 지연**. [수정 후 실행](gpu-execution.md#대형-이미지와-m7-타이머)에서 OpenCL `imagedim_pow2` 196개 크기를 리셋 없이 마쳤다.
- [ ] **미완료 CTS**. [기존 실패와 중단 분석](gpu-csf-regression.md#5-회귀-중-발견한-문제)과 [수정 후 재시험](gpu-csf-followup.md)을 구분한다. 전체 회귀에서는 종료 코드, 결과 파일, 커널 오류를 함께 확인한다. 미실행·생략·지원하지 않는 항목을 따로 기록한다.


## 4. Cfg4 GPU 데모

- [x] **그래픽 명령과 메모리**. [실행 경로와 실패 분석](gpu-qvp-demos.md)에서 힙 전이, IDVS, 프래그먼트, RGBA8·RGB565 쓰기와 픽셀 판독을 확인했다.
- [x] **PanVK 동기화**. SR122~123 보존, M7의 128개 레지스터 탐색과 CSG 범위 신호를 연결하고 게스트 Vulkan 연산 결과를 확인했다.
- [x] **동적 힙**. [청크 재사용과 할당 거부](gpu-execution.md#타일러-힙)를 검사했다. 상한 4개에서 세 번의 추가 할당과 회수, 상한 2개에서 할당 거부 후 같은 힙으로 재제출을 확인했다.
- [x] **멀티샘플**. [RGBA8 리졸브와 깊이 재로딩](gpu-execution.md#멀티샘플)에서 2·4·8·16배 복사와 4배 D16·D24X8·D32F 복원을 확인했다.
- [x] **AFBC 기본 경로**. [16×16 선형·타일 헤더와 픽셀](gpu-execution.md#afbc와-프레임-판독)을 ABGR8888, RGB565로 비교했다. QVP에서 4건을 통과했다.
- [x] **증분 렌더링**. [청크 한 개로 재개](gpu-execution.md#추가-할당을-거부한-뒤-렌더링-계속하기)에서 Mesa의 예외 처리 명령을 실행해 여러 요청 사이와 한 요청 내부의 분할을 검증했다.
- [x] **앞면과 뒷면의 스텐실**. [4배 D24S8, D32F와 S8, X24S8](gpu-execution.md#앞면과-뒷면의-스텐실)의 패스 간 보존을 확인했다.
- [x] **색상 형식과 저장소**. [12형식과 다섯 가지 버퍼 조합](gpu-execution.md#멀티샘플-색상-형식)에서 15,360픽셀이 일치했다.
- [ ] **범용 렌더링**. FVP의 RGB565 판독 차이, 추가 AFBC 압축 조합, 동차 좌표 클리핑과 디더링 정합성을 확인한다.
