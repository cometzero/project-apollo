# Apollo QVP에서 Arm Zena CSS v2.3 Cfg4 GPU 데모 검증

## 검증 기준

Arm의 [Cfg4 공식 자동화 기록](automation.md) 41건 가운데 GPU를 대상으로 한 36건을 사용한다.
나머지 5건은 ISP 시험이다. FVP 수치는 기존 검증 보고서에서 가져왔다. 이번 실행은 QVP에서
수행했고 이전 FVP 빌드 경로에 있던 JUnit 파일은 현재 남아 있지 않다.

[QA 어댑터](../../../qa-tests/tests/ap/devices/test_tmex_cfg4_demos.py)는 동일한 sw-ref-stack 리비전 `13cdb120e04a`의
[Arm 테스트](../../../sw-ref-stack/test_automation/tests/test_baremetal_demos/)를 상속한다.
파라미터별 ID와 원본 명령, 시간 제한, 기대값을 유지한다. 잘못된 OpenCL 드라이버를
선택하는 시험에서는 종료 코드 255와 뒤이은 정상 연산을 모두 검사한다.
프로그램이 0으로 끝나도 Panthor의 CS_FATAL이나 Mesa 제출 오류가 발견되면 실패로 기록한다.

## 두 스케줄러의 검증 결과

**실제 M7과 기본 C++ 스케줄러에서 각각 36건을 통과했다.** 양쪽 모두 실패·오류·건너뜀은 0건이다.
[사례별 비교표](gpu-qvp-demos.csv)와 [실행 로그 대조 결과](../../../build/qbox-apollo-qvp/tmex-cfg4-20261227/verified.log)에서
36개 ID, 게스트 명령과 종료 코드가 모두 일치했다.

M7의 [pytest](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final17.probe#L866)는
141.38초, [부팅과 종료를 포함한 실행](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final17/result.json)은
223.16초 걸렸다. [명령별 결과](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final17/cases.json)에서
게스트 명령 112개 중 91개가 0, 의도한 오류 입력 20개가 1, 드라이버 오류 1개가 255를 반환했다.

| 항목 | 기존 FVP 보고서 | QVP M7 | QVP C++ | 게스트 검증 내용 |
|---|---:|---:|---:|---|
| Panthor DRM | 5/5 | 5/5 | 5/5 | 파티션 마스크, 초기화, 렌더 노드, 모듈과 debugfs |
| OpenCL | 29/29 | 29/29 | 29/29 | Rusticl GPU 선택, 1234, 배열과 행렬 결과, 잘못된 차원·인수 및 복구 |
| OpenGL ES | 1/1 | 1/1 | 1/1 | Panfrost 초기화, 256×256 빨강 픽셀 전수 검사, 큐브 프로그램 360회 반복 |
| Vulkan | 1/1 | 1/1 | 1/1 | PanVK의 TMEx 인식, 계산 결과 7·10·196 |

[CSF 실행 로그](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final17/qbox.log)에서
M7 핸드오프 한 번, RUN_COMPUTE 10건, 256×256 RUN_FRAGMENT2 한 건과
CSG 신호 트랩을 확인했다. [AP 콘솔](../../../build/qbox-apollo-qvp/tmex-todo-20261227/final17/linux-uart.log)에서
GIC 591의 인터럽트 수가 9에서 206으로 증가했다.

기본 C++ 스케줄러의 [pytest](../../../build/qbox-apollo-qvp/tmex-todo-20261227/default17.probe)는
138.39초, [부팅과 종료를 포함한 실행](../../../build/qbox-apollo-qvp/tmex-todo-20261227/default17/result.json)은
214.50초 걸렸다. [게스트 명령별 기록](../../../build/qbox-apollo-qvp/tmex-todo-20261227/default17/cases.json)에서
같은 결과를 얻었고 GIC 591의 인터럽트 수는 10에서 92로 증가했다.
[이 실행](../../../build/qbox-apollo-qvp/tmex-todo-20261227/default17/qbox.log)에는 M7 펌웨어 실행 옵션을 주지 않았다.

## 실행 경로

- [Apollo Panthor 설정](../../../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/include/apollo-qvp-panthor.inc)에서
  데모 목록을 OpenCL로 제한하던 설정을 제거했다. [Yocto 이미지 빌드](../../../build/qbox-apollo-qvp/tmex-cfg4-20261227/image.log)와
  [패키지 목록](../../../build/tmp/deploy/images/apollo-qvp/nexios-image-apollo-qvp.manifest)에서
  세 데모 패키지, Panthor 초기화와 Mesa 26.2.0-devel `3aae7f5923`을 확인했다.
  llvmpipe, softpipe와 소프트웨어 Vulkan 드라이버는 끈 상태다.
- AP 네 코어에서 Linux 6.18.24-rt3를 직접 부팅했다. RSE, SCP와 SI를 포함한
  전체 시스템 부팅 검증과 구분한다. 별도 WIC 복사본을 사용했다. 펌웨어는
  `arch15.14/mali_csffw.bin`이고 SHA-256은
  `1a2b8525aff63d8cc9fde4fd51eac26b2011491b8a2d9a8b111c41b6ec76ae48`이다.
  실제 M7 모드에서는 `--csf-firmware`와 `--csf-groups`로 실제 Cortex-M7 펌웨어가 그룹과 트랩을 처리하고
  QBox가 셰이더 실행과 GPU 가상 주소 변환, DMA를 담당했다.
- [시험 실행 방법과 추가 픽셀 검사](../../../qa-tests/tools/tmex/cfg4-demos.md)를 참조한다.
  원본 이미지의 데모 실행 파일은 수정하지 않았다.

## 수정 전후의 차이

| 관측 지점 | 수정 전의 최초 실패 | 반영 내용 |
|---|---|---|
| PanVK 채널 초기화 | [SR122 쓰기](../../../build/qbox-apollo-qvp/tmex-todo-20261227/vk10/qbox.log)에서 정지 | 채널마다 SR 128개를 제공하고 커널 전용 SR124~127을 뺀 나머지는 논리 스트림별로 보존한다. |
| M7과 AP의 레지스터 수 | AP에만 128개를 알렸을 때 [CS_INVALID_INSTRUCTION](../../../build/qbox-apollo-qvp/tmex-todo-20261227/vk11/linux-uart.log) | M7의 4개 CSHWIF 탐색 레지스터와 AM CS_FEATURES를 맞췄다. |
| Vulkan 계산 후 동기화 | [CS2의 SYNC_ADD64](../../../build/qbox-apollo-qvp/tmex-todo-20261227/vk13/qbox.log)에서 CSG 범위 거부 | 예약값을 거부하고 시스템 범위와 그룹 범위를 구별한다. [IRQ20과 M7의 AS0 쓰기](../../../build/qbox-apollo-qvp/tmex-todo-20261227/vk15/qbox.log)를 확인했다. |
| 그래픽 제출 | [HEAP_OPERATION 이후의 명령 수집](../../../build/qbox-apollo-qvp/tmex-todo-20261227/draw10/qbox.log) | HEAP_SET과 힙 상태 전이, RUN_IDVS2, FINISH_TILING, RUN_FRAGMENT2, FINISH_FRAGMENT를 연결했다. 단독 색상 지우기는 정점 단계 없이 처리한다. |
| 첫 판독 이후의 연속 그리기 | [삼각형 팬](../../../build/qbox-apollo-qvp/tmex-todo-20261227/draw14/qbox.log)과 [레지스터 경유 ATEST](../../../build/qbox-apollo-qvp/tmex-todo-20261227/draw16/qbox.log)에서 순차적으로 정지 | 삼각형 팬을 추가하고 비활성 ATEST 값을 일반 레지스터에 저장해 쓰는 셰이더를 처리한다. |
| 명령 개수 | 두 번째 판독 직전까지 12,446개로 종전 8,192개 한도 초과 | 첫 유효한 그리기 이후 한도를 32,768개로 한 번 확장한다. JUMP, 반복 또는 다음 그리기로 보충하지 않는다. |

위의 실패 재현과 명령 수집은 임시 모듈을 사용했다. 오류를 잡은 시점에 종료한 실행은 통과 건수에 포함하지 않는다.

## CSF 스트림 회귀

[별도 DRM 시험](../../../build/qbox-apollo-qvp/tmex-todo-20261227/slots17/slots.log) 13건이
모두 통과했다. Panthor는 CSG 슬롯 15개, 그룹당 CS 8개, SR 128개를 보고했다.
기본 CS0·CS1 대기 두 건과 전체 스트림 시험 여덟 건에서 32·64비트 대기와 재개를 검증했다.
나머지 세 건은 긴 연산의 마지막 출력이 기록되기 전에 다른 스트림의 동기화나 연산이
끝난 것을 확인했다. 마지막 시험에서는 두 그룹을 사용했다. GPU 인터럽트는 9회에서
116회로 늘었다. [게스트 종료](../../../build/qbox-apollo-qvp/tmex-todo-20261227/slots17/result.json)도 정상이다.
이 결과는 워크그룹 경계의 실행 전환에 해당한다.

## 실제 픽셀 확인

원본 `opengl-cube-demo`는 화면을 보이지 않는 pbuffer에 그린다.
[원본 프로그램의 출력](../../../build/qbox-apollo-qvp/tmex-todo-20261227/cube10/opengl-cube-demo.log)에는
360프레임 완료가 표시됐지만 [이 실행의 CSF 로그](../../../build/qbox-apollo-qvp/tmex-todo-20261227/cube10/qbox.log)에는
정점과 프래그먼트 명령이 없었다. 그래서 원본 합격 판정에 더해 임시 복사본에만
[두 각도에서 읽는 검사](../../../qa-tests/tools/tmex/cube-readback.patch)를 추가했다.

[게스트 결과](../../../build/qbox-apollo-qvp/tmex-todo-20261227/strict17/check.log)에서
배경과 중앙이 각각 RGB565 양자화 허용 범위 안에 들어왔다. 알파는 모두 255였다.

| Y축 회전 | 셰이더에서 예상한 중앙 RGB | 중앙 (400, 300) | 배경 (1, 1) |
|---|---|---|---|
| 0° | 38, 38, 38 | 41, 36, 41 | 16, 24, 41 |
| 180° | 61, 84, 115 | 57, 85, 115 | 16, 24, 41 |

[설치 모듈의 CSF 로그](../../../build/qbox-apollo-qvp/tmex-todo-20261227/strict17/qbox.log)에서
인덱스 6개로 그린 사각형 181건, 정점 4개의 삼각형 팬으로 지운 179건, 800×600
프래그먼트 작업 두 건을 확인했다. 두 번의 판독에 필요한 명령이 제출된 것이다.
원본 루프가 360회 각각 별도의 프레임버퍼에 기록됐다는 의미는 아니다.
[실행 종료 기록](../../../build/qbox-apollo-qvp/tmex-todo-20261227/strict17/result.json)은
`POWERED_OFF`, 종료 코드 0이다.

## 빌드와 호스트 시험

- [배포 파일 해시](../../../build/qbox-apollo-qvp/tmex-cfg4-20261227/release-hashes.txt)와
  [원본과 일치한 Arm 테스트 4개 및 공통 유틸리티 3개](../../../build/qbox-apollo-qvp/tmex-cfg4-20261227/arm-qa-identical.sha256)를 기록했다.
- [네이티브 모델 빌드](../../../build/qbox-apollo-qvp/tmex-todo-20261227/model-graphics17.log)는
  1,390개 작업을 완료했다. [설치 모듈](../../../build/qbox-apollo-qvp/tmex-todo-20261227/graphics17.modules)의
  `tmex_am.so` 해시 접두사는 `674482a92557`, `tmex_csf_mcu.so`는 `c453be2ceca4`다.
- [CTest](../../../build/qbox-apollo-qvp/tmex-todo-20261227/ctest-graphics17.log)는
  81건과 4건을 통과했다. [TMEx gtest](../../../build/qbox-apollo-qvp/tmex-todo-20261227/gtests-graphics17.log)
  116건은 이 가운데 한 실행 파일을 직접 실행한 결과이므로 CTest와 합산하지 않는다.
  [런처 및 QA 단위 시험](../../../build/qbox-apollo-qvp/tmex-cfg4-20261227/host11.log) 105건도 통과했다.
- [TMEx 배선과 DTB 선택](../../../build/qbox-apollo-qvp/tmex-cfg4-20261227/topology.log) 7건을 통과했다.
  이미지 빌드에는 sstate 미러와 로컬 해시 서버 병용, 이전 SCP 및 CL1 강제 실행에 관한 경고 세 건이 있었다.

## 적용 범위

- PanVK는 실행 중 Vulkan 적합성 미인증 경고를 출력했다. 이 보고서의 데모 및 경계값 시험과
  [Khronos OpenCL CTS 회귀](gpu-csf-followup.md)는 서로 다른 시험이다.
- 현재 모델은 그리기 목록을 스트림마다 호스트에 한정된 크기로 저장한다. 게스트 힙을 동적으로 늘리거나
  비어 있지 않은 완료 청크 목록을 회수하는 경로, OOM 후 재개는 구현하지 않았다.
  한 개의 비압축 RGBA8 또는 RGB565 표면에 단일 샘플로 그린다. AFBC,
  다중 샘플, 스텐실, 깊이 버퍼의 게스트 저장, 동차 좌표 클리핑 및 하드웨어 디더링은 검증 범위 밖이다.
- 전체 GPU ISA와 명령 중간 선점, 성능 및 실제 하드웨어의 유휴 전이 시점은 보장하지 않는다.
  [기본 유휴 이벤트 차이](gpu-csf-regression.md#2-csf-이벤트-차이)는 별도 과제다.
