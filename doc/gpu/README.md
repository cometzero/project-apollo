# Apollo QVP GPU 잔여 이슈

2026년 12월 28일 10시 41분 KST에 구현과 시험을 중단했다. 이 문서는
Arm Zena CSS v2.3 Cfg4의 GPU 기능을 Apollo QVP에 이식한 작업을 다룬다.
QVP는 AP 4코어 Linux 6.18.24 단독 부팅, Panthor DRM, Mesa Panfrost·Rusticl을
사용했다. 비교 대상은 RD-Aspen Cfg4 FVP 11.32.5다.

**최신 소스 전체의 제품 이미지 검증과 Khronos 적합성 검증은 미완료다.**
현재 소스에는 이전 게스트 시험 뒤에 추가된 기능이 있다. 아래 표에서
이전 QVP 실행, 최신 호스트 시험, FVP 관측 결과를 구분했다.

## 재개 순서

| 우선순위 | 남은 작업 | 완료 조건 |
|---|---|---|
| 1 | 최신 모델과 시험 프로그램을 같은 Yocto 이미지에 반영 | QBox 모듈·DTB·WIC·펌웨어·패키지 목록의 버전과 해시를 기록하고 새 이미지에서 Arm GPU 36건과 Apollo 실행 시험을 재검증 |
| 2 | 힙 분할, AFBC 깊이·스텐실, 배열 텍스처의 게스트 확인 | 아래 기능별 예상값과 실제 DMA·IRQ·픽셀을 대조하고 두 스케줄러에서 오류나 재실행이 없는지 확인 |
| 3 | OpenCL 시간 초과 지점 분리 및 잔여 그룹 실행 | 2~6번 재시험, 7번 처음부터 재실행, 8~62번 실행 후 종료 코드·JSON·커널 로그를 함께 기록 |
| 4 | GLES 실행기와 Vulkan 패키지 검증 | 새 이미지의 EGL 열거, GLES blit 완료, Vulkan 장치 및 연산 시험 통과 후 원본 전체 목록의 결과와 누락 건수 확인 |
| 5 | FVP 차이와 CSF 예외 복구 분석 | 같은 입력·펌웨어에서 차이가 시작되는 첫 명령, 메모리 내용, 요청·응답과 인터럽트 순서 확인 |

공유 BitBake 빌드는 한 번에 하나만 실행한다. QVP와 FVP를 합쳐 동시 실행은
최대 두 대로 유지한다. [이전 Arm GPU 데모 기록](../validation/zena-css-v2.3-cfg4/gpu-qvp-demos.md)의
36/36은 Panthor 5건, OpenCL 29건, OpenGL ES 1건, Vulkan 1건이다.
최신 변경 이후 이 36건의 재검증은 남아 있다.

## 기능별 검증 상태

| 기능 | 확보한 근거 | 남은 이슈와 재현 조건 |
|---|---|---|
| 동적 힙 확장 | 128 KiB 청크에서 시작해 Linux가 추가 청크 세 개를 승인했다. 재사용과 할당 거부 후 오류 `0x60`, 같은 VM에서 다음 제출을 확인했다. 삼각형 목록은 한 요청에서 세 번 분할해 재개했다. | 최신 삼각형 팬 분할은 호스트 시험까지 통과했다. 게스트에서 `panthor-heap --fan`을 실행해 4,094·8,186·12,278번째 정점 뒤의 예외, 제출마다 `OOM counter=3 saved-SR33=12312`, 두 번의 제출과 픽셀 일치를 확인한다. |
| 명령 단위 선점 | QVP의 단일 워크그룹에서 다른 스트림이 같은 레인의 중간 저장을 읽었다. 그룹 간 시험은 3회 모두 출력 120,401개, 오류 0건이었다. | 최신 소스에서 `panthor-streams --instruction`과 `--instruction --cross-group`을 다시 실행한다. 긴 작업 도중 저장·원자 연산의 중복과 채널 재할당 후 PC·레지스터 복구를 확인한다. 현재 모델은 명령 경계에서 실행권을 넘기며 실제 하드웨어의 선점 지연과 동시 실행은 검증하지 않았다. |
| 멀티샘플링 | QVP에서 2·4·8·16배 resolve, 4배 D24S8·D32F와 S8·스텐실 전용 경로를 확인했다. 색상 12형식과 저장소·슬롯 조합 5종에서 60/60, 총 15,360픽셀이 일치했다. | 이전 모델은 색상과 깊이·스텐실을 함께 복원하는 두 개의 프레임 전처리 명령에서 멈췄다. 수정 후 호스트 재생을 마쳤다. 게스트에서 1배와 4배에 `--retain`을 적용해 세 패스를 모두 확인한다. 슬롯 선택은 단일 RT0으로 처리하며 여러 타깃에 동시에 쓰는 동작은 미검증이다. |
| AFBC 색상 | QVP에서 ABGR8888·RGB565 선형·타일 헤더와 ABGR8888 계조를 판독했다. FVP와 공통인 9개 모드에서 헤더 240개와 관측한 본문 5,747바이트가 일치했다. | FVP에서는 RGB565 두 배치에서 검정 픽셀이 나왔다. 비압축 경로도 함께 대조한다. RGB565 비균일 블록의 가변 길이 압축, 16×16 split 압축, 추가 단색 3종의 QVP·FVP 비교가 남았다. |
| AFBC 깊이·스텐실 | 단일 샘플 S8·D16·D24·D24S8·D32F 쓰기와 X24S8 읽기를 호스트에서 시험했다. 3바이트 D24의 비교 데이터는 FVP 색상 캡처에서 파생했다. | 게스트에서 32×32, 128×128 크기로 다시 실행한다. ZS 쓰기의 블록 형식 12·13, 읽기의 압축 모드와 실제 픽셀을 대조한다. Mesa가 선택한 형식을 기록한다. 멀티샘플 깊이·스텐실에는 U-interleaved 경로를 유지한다. |
| 배열·밉맵 | 배열 레이어, 샘플 번호, 명시적 LOD와 밉 레벨 간 보간을 구현했다. 최신 이미지 연산 호스트 시험 28/28 통과. | `texelFetch`, `imageLoad/Store`, `textureLod`와 3레이어 × 4샘플의 실제 Panthor 실행이 남았다. 진단 프로그램은 현재 빌드 산출물에만 있다. 암시적 미분을 이용한 밉 선택과 이방성 필터링은 지원 범위 밖이다. |

구현 위치는 [스케줄러](../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_scheduler.h),
[타일러](../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_tiler.h),
[AFBC](../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_afbc.h),
[프레임버퍼](../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_framebuffer.h),
[이미지 연산](../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_image.h)이다.
자세한 측정값은 [QVP 실행과 FVP 비교](../validation/zena-css-v2.3-cfg4/gpu-execution.md)에 있다.

### CSF와 FVP에서 구분할 항목

- 실제 Arm CSF M7 바이너리의 기동과 그룹 스케줄링을 확인했다. 타일러 힙 부족은
  모델이 Linux CS 인터페이스로 직접 전달한다. MCU 내부 iterator IRQ 경로는 남아 있다.
- 유휴 진입·해제 이벤트 수 차이와 suspend 중 타이머 해제 오류를 재현한다.
  오류 후 새 작업 성공과 중단됐던 기존 작업의 복귀를 따로 판정한다.
  보호 큐와 모든 셰이더 modifier·반올림 조합도 미검증이다.
- FVP의 추가 진단 14건은 11건 통과, 3건 실패였다. RGB565 두 건과
  큐브 첫 프레임 배경 판독이 실패했다. 공식 데모와 추가 픽셀 검사는 판정 기준이 다르다.
  `turbo_threads=4`의 초기화 문제와 Iris 관측 제한은
  [CSF 디버깅 목록](../validation/zena-css-v2.3-cfg4/gpu-debug-todo.md)에 정리돼 있다.

## Khronos 회귀 중단 지점

### OpenCL CTS 2025.04.14

[62개 GPU 그룹별 결과 CSV](opencl-cts-20261228.csv)는 이번 실행에서
`PASS` 1, `TIMEOUT` 5, `STOPPED` 1, `NOT_RUN` 55다.
그룹별 제한은 900초였다. CSV의 빈 종료 코드와 빈 카운터는 값이 수집되지 않은 경우다.

| 번호 | 그룹 | 중단 시 관측 | 후속 확인 |
|---|---|---|---|
| 1 | Compute Info | 종료 코드 0, 하위 사례 3개 통과·2개 생략 | 그룹 통과와 하위 생략을 구분 |
| 2 | Basic | `ushort` 벡터의 `hi` 출력 도중 시간 초과 | 벡터 진행률과 커널별 실행 시간 |
| 3 | API | `kernel_arg_changes` 통과 뒤 `kernel_arg_multi_setup_random` | 연속 제출과 큐·인자 변경 진행률 |
| 4 | Compiler | `get_program_build_info` 통과 뒤 `large_compile` | 컴파일 시간과 GPU 제출 이후 대기 구분 |
| 5 | Common Functions | `fmin` 통과 뒤 `fminf` | 입력별 처리량과 결과 비교 |
| 6 | Geometric Functions | 8/8 통과를 출력하고 JSON 저장 성공 후 프로세스 시간 초과 | 결과 저장 이후 종료·자원 해제와 외부 제한을 함께 추적 |
| 7 | Relationals | `relational_select_unsigned` 진행 중 사용자 요청으로 중단 | 전체 그룹 재실행 |
| 8~62 | 나머지 55개 | 이번 회귀에서 시작하지 않음 | 20~23번 이미지와 43번 FP16 전체 입력 포함 |

마지막 출력은 원인을 확정하는 근거가 아니다. 7번은 게스트 요약 파일이 갱신되기 전에
종료돼 원본에는 `NOT_RUN`으로 남았다. UART의 `BEGIN 7`과 종료 기록 부재를
확인해 이 문서의 CSV에는 `STOPPED`로 표시했다. 이전
[62개 그룹 회귀](../validation/zena-css-v2.3-cfg4/gpu-cts-regression.csv)와 이번 결과는 합산하지 않았다.

### OpenGL ES CTS와 Vulkan CTS

| 대상 | 상태 | 다음 확인 |
|---|---|---|
| GLES 2 셰이더, GLES 3.1 멀티샘플 텍스처 | 선택 시험 2건 `PASS` | 각각 종료 코드 0과 QPA의 테스트·세션 종료를 확인했다. 새 이미지에서 재검증한다. |
| GLES 3 `multisampled_to_singlesampled_blit_color_config_test` | `TIMEOUT`, 종료 코드 124 | 1,800초에 복사 기록 155개가 남았고 QPA 종료가 누락됐다. QA의 제한을 10,800초로 변경했으나 재실행 전이다. |
| GLES 3.1 전체 실행기 | 구성 열거 도중 `STOPPED` | 기존 surfaceless 대상은 EGL 구성을 찾지 못해 255로 종료했다. 별도 nullws 진단판은 호환 구성 20개를 찾고 `--summary` 69개 세션 중 6번째에서 중단됐다. 실행한 시험은 0개다. 정식 Yocto 재빌드와 실제 `cts-runner --type=es31` 실행이 필요하다. |
| Vulkan CTS 1.4.5.2 | 빌드 `STOPPED`, 개별 시험 2건 `SKIP`, 전체 `NOT_RUN` | AArch64 설정을 확인하고 Ninja 1,381단계 중 165번째에서 빌드를 중단했다. 기존 이미지에 `deqp-vk`가 없다. 장치와 SSBO 복사부터 검증한다. `vk-default.txt`가 포함하는 96개 파일에 2,870,190개 사례가 있다. |

전체 실행 전 로그 저장 공간을 별도로 산정한다. 이전 GLES 이미지의 게스트
여유 공간은 약 1.1 GiB였다. `NotSupported`, `SKIP`, 중단, 누락과 실패를 따로 기록하고
공식 [Khronos 적합성 승인](https://www.khronos.org/conformance/adopters)과 구분한다.

## 재현과 증거

1. [Khronos 이미지 설정](../../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/include/apollo-qvp-panthor-khronos.inc)을
   단독 GPU 프로필로 선택한다. 기존 GLES 이미지에는 최신 nullws와 Vulkan 패키지가 반영되지 않았다.
2. [QA 실행 절차](../../qa-tests/PORTING-v2.3.md#opengl-es와-vulkan-cts)와
   [Panthor 진단](../../qa-tests/tools/tmex/README.md)에 따라 QVP에서 기본 C++와 M7 경로를 분리한다.
   [힙](../../qa-tests/tools/tmex/heap.md)과 [멀티샘플](../../qa-tests/tools/tmex/msaa.md) 진단에서
   렌더러, 종료 코드, IRQ 591 증가, GPU 오류와 실제 픽셀을 함께 수집한다.
3. 중단 그룹은 게스트에서 아래와 같이 분리한다. `--timeout 0`은 그룹별 제한을 해제한다.
   상위 실행기의 제한과 로그 저장 위치를 별도로 관리한다.

```sh
tmex-opencl-matrix /root/cts-retry 2 3 4 5 6 7 --timeout 0
tmex-opencl-matrix /root/cts-rest $(seq 8 62) --timeout 0
```

그래픽 결과는 호스트에서 동일한 VK-GL-CTS 소스의 파서를 사용한다.
[CSV 변환기](../../qa-tests/tools/tmex/graphics_report.py)는 파일에 남은 사례만 집계한다.
전체 목록에서 실행하지 않은 사례는 원본 mustpass 목록과 별도로 대조한다.

```sh
PYTHONPATH="$CTS_SOURCE/scripts/log" python3 qa-tests/tools/tmex/graphics_report.py \
    "$LOGDIR"/*.qpa > graphics-results.csv
```

### 중단 시점의 로컬 증거

시험 중에는 루트 `b788f0c9f659`, qbox-platform `941bb5771b84`, meta-hsoc-bsp
`cb5bd32a36f1` 위에 미커밋 변경이 있었다. 시험을 중단한 뒤 GPU 구현과 QA 도구를
`apollo-qvp-v2.3`의 루트 커밋 `03ddb1c64653`에 모았다. 이 커밋의 서브모듈 포인터로
구현 종료 시점의 GPU 소스를 확인할 수 있다. 이전 게스트 시험에 사용한 바이너리는
각 실행 기록의 빌드 정보와 해시로 구분한다.
아래 경로는 `build/qbox-apollo-qvp/tmex-20261228/` 기준이며 빌드 디렉터리를 정리하면 사라진다.

| 경로 | 근거 |
|---|---|
| `feature13/`, `feature15/`, `feature21/`, `feature25/`, `feature26/` | 이전 게스트의 힙·선점·AFBC·멀티샘플 판독과 IRQ |
| `joint2/asan.log`, `joint3/asan.log`, `arrays/v5/unit.log`, `qa19.log` | 이전 통합 ASan·UBSan 204/204, 후속 통합 검사 컴파일 중단, 최신 이미지 연산 28/28, QA 단위 107/107 |
| `fan/unit.log`, `fan/edges.log`, `zs2/verification.md`, `colors2/project.log` | 팬 분할과 AFBC 깊이·스텐실 호스트 검증 |
| `arrayprobe/`, `colors2/split16`, `fvp/detail/` | 게스트 및 FVP 추가 대조용 진단 자료. 해당 대조는 미실행 |
| `graphics1/cases.json`, `graphics1/observed.csv`, `vk-b2.log`, `vk-cases.csv` | 그래픽 선택 시험, 중단된 Vulkan 빌드, 원본 사례 수 |
| `matrix1/recovery/cts-matrix-all/`, `feature29/recovery/vkgl-summary/` | 중단 후 별도 파일시스템 복사본에서 저널만 재생해 회수한 부분 결과 |
| `matrix1/result.json`, `feature29/result.json` | 두 QVP 모두 `STOPPED`, 종료 코드 130. 게스트 정상 종료 판정은 없다. |
