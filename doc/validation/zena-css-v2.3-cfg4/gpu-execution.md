# Apollo QVP GPU 실행과 Cfg4 대조

## 시험 환경

Apollo QVP의 AP 4코어 Linux 6.18.24에서 Panthor DRM, Mesa의 Panfrost와
Rusticl을 실행했다. Linux 단독 부팅에서 `--csf-firmware`와 `--csf-groups`를
함께 지정하면 Cortex-M7이 실제 CSF 바이너리를 실행한다. QBox는 iterator와
셰이더 실행, MMU, 메모리 전송을 기능 수준에서 처리한다. 펌웨어 파일의
SHA-256은 `1a2b8525aff63d8cc9fde4fd51eac26b2011491b8a2d9a8b111c41b6ec76ae48`이다.
아래 진단 부팅은 `init=/bin/sh`에서 Panthor를 기동했다. RSE·SI부터의 부팅,
실물 GPU의 처리량과 전력, 안전 특성은 이 시험으로 판정하지 않는다.
이 부팅에서는 로그인 프롬프트가 나타나지 않아 [런처 상태](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/result.json)가
`FAIL`이다. 개별 GPU 시험은 AP의 반환값, 데이터 비교, IRQ와 오류 로그로 판정했다.

## 명령 경계 선점

[실행 방법](../../../qa-tests/tools/tmex/README.md#한-워크그룹-안에서-명령-경계-선점)에
따라 두 CS를 같은 그룹에 제출했다. 한쪽은 워크그룹 하나에서 레인마다
6,501개의 값을 저장한다. 다른 쪽이 연산을 마치고 같은 레인의 두 위치를
읽는 순간과 두 fence가 신호 상태가 된 순간을 비교했다.

| 관찰 시점 | 레인 0의 두 번째 값 | 레인 0의 마지막 값 |
|---|---|---|
| CS1에서 읽은 값 | `0x10` | `0xffffffff` |
| 두 스트림 완료 후 | `0x10` | `0x19640` |

[계측 빌드](../../../build/qbox-apollo-qvp/tmex-20261228/feature12/pre.log)에서
3회, [계측을 뺀 빌드](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/pre.log)에서
5회 각각 두 스트림 출력 120,401개가 모두 일치했다. 앞선
[초기 시험](../../../build/qbox-apollo-qvp/tmex-20261228/pow2.probe)은
경쟁 스트림의 연산이 먼저 끝나 5회 모두 선점을 관찰하지 못했다.
두 스트림을 GPU 동기화 객체로 연결하고 경쟁 스트림이 여러 번 실행 기회를
받아야 끝나도록 입력 크기를 늘렸다. 중간값과 최종값 검사 기준은 유지했다.

선점은 실행 중인 명령의 메모리 효과가 끝난 뒤 다음 명령을 시작하기 전에
일어난다. 한 레인의 연속 실행 상한은 512개 명령이며 한 번의 실행에는
총 131,072개 명령 상한도 적용한다. 중단 시점의 PC, 레지스터, 레인,
동기화 상태와 남은 실행량을 보존한다. 선점된 원자적 저장을 재실행하지
않는지, MSAA 프래그먼트와 정점의 중간 상태가 유지되는지는 별도
[호스트 시험](../../../hsoc-stack/tools/qbox-platform/tests/components/tmex_am/tmex_preempt_tests.h)으로 검사한다.

### 그룹 간 경쟁

같은 VM에서 두 그룹의 우선순위를 각각 낮음과 중간으로 설정했다.
중간 우선순위의 CS1을 먼저 제출하고, 낮은 우선순위의 CS0이 연산 자원을
요청한 뒤 CS1을 깨웠다. CS1은 16,385개 작업을 마친 다음 CS0의 두 번째
출력과 마지막 출력을 읽는다. [시행별 결과](../../../build/qbox-apollo-qvp/tmex-20261228/feature20/competition.csv)에
두 출력, IRQ 591 누계와 두 작업의 출력 개수를 기록했다.

| 조건 | 두 출력의 관측값 | 통과 |
|---|---|---:|
| 같은 그룹에서 GPU가 깨움 | `0x1, 0xffffffff` | 2/2 |
| 다른 그룹에서 GPU가 깨움 | `0x1, 0xffffffff` | 5/5 |
| 다른 그룹에서 AP가 첫 저장을 보고 깨움 | `0x1, 0x80000` | 0/5 |

세 조건 모두 fence가 완료됐고 540,674개의 최종 출력은 정확했다. AP가
`DRM_IOCTL_PANTHOR_SYNC_UPDATE`를 호출한 비교안은 CS1이 읽을 때 CS0이
이미 완료돼 실패했다. 이 비교안도 포함한 [실험 전체](../../../build/qbox-apollo-qvp/tmex-20261228/feature20.probe)는
실패다. [게스트 도구](../../../qa-tests/tools/tmex/panthor-streams.c)에서는
GPU의 `SYNC_ADD32`로 대기를 해제한다. 위 두 그룹 시험에는 524,289개
워크그룹을 사용했다. 한 워크그룹 안의 선점 결과는 앞 절에서 따로 다뤘다.

후속 [두 그룹의 명령 경계 시험](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/dual.log)은
긴 작업을 16레인 워크그룹 하나로 바꿨다. 세 번 모두 레인 0의 두 번째
저장과 마지막 저장 사이에 다른 그룹의 연산이 완료됐다.
[명령 추적](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/qbox.log)에는
CS256이 레인 0에서 512개 명령 후 멈춘 시점과 다음 1,024개 누적 시점
사이에 CS1의 `RUN_COMPUTE` 완료가 기록됐다. 출력 불일치는 0/120,401이었다.
이 실행의 [런처 판정](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/result.json)은
`FAIL`이다. [UART](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/linux-uart.log)의
마지막 두 종료 메시지가 `Powering off.reboot: Power down`으로 붙어 있었다.
이후 런처에서 해당 조합과 프로세스 종료 직전의 마지막 UART 기록을 처리하도록 수정했다.

## 타일러 힙

[다중 청크 시험](../../../qa-tests/tools/tmex/heap.md)은 Linux가 만든 128 KiB 청크
하나로 시작한다. 첫 제출에서 `CS_TILER_OOM`을 세 번 전달하고 각각 Linux가
반환한 새 청크를 연결했다. 두 번째 제출은 반환된 청크를 재사용했다.
두 제출의 fence, 오류 상태와 픽셀을 함께 확인했다.
[장치 로그](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/qbox.log)와
[게스트 결과](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/multi.log)를 대조했다.
할당 요청은 공개된 CS 인터페이스로 전달하며 펌웨어 내부의 비공개 iterator
인터럽트 동작이나 Mesa의 증분 렌더링은 이 시험의 검증 대상에서 제외했다.

[상한 1개](../../../build/qbox-apollo-qvp/tmex-20261228/feature15/oom.log)와
[청크 하나를 추가한 뒤 상한 2개에 도달한 경우](../../../build/qbox-apollo-qvp/tmex-20261228/feature15/recover.log)
모두 Linux에서 큐 0의 `OUT_OF_MEMORY` 예외 `0x60`을 확인했다. 후자의 경우
첫 제출에서 완료 청크나 출력 픽셀이 생기지 않았다. 같은 VM과 힙을 유지하고
그룹만 다시 만든 뒤 작은 작업을 제출하자 원래 청크와 추가 청크를 모두
사용했고 두 번째 fence는 오류 없이 완료됐다.

### 추가 할당을 거부한 뒤 렌더링 계속하기

Mesa의 v15 CS builder에서 생성한 640바이트 예외 처리 명령열을 게스트
메모리에서 읽어 실행했다. 청크를 하나만 허용하고 Linux가 새 청크 주소로
0을 반환할 때마다 앞부분을 그린 뒤 청크를 회수했다. 후속 패스는 타일
배치의 RGBA8 색상을 다시 불러온다. 같은 힙으로 각 시험을 두 번 제출했다.

| 시험 | 제출당 예외 처리 횟수 | 보존된 SR33 | IRQ 591 누계 |
|---|---:|---:|---:|
| [세 그리기 요청 사이에서 재개](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/incr.log) | 2 | 3,072 | 43 → 51 |
| [한 그리기 요청을 나눠 재개](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/split.log) | 3 | 12,312 | 55 → 66 |

단일 요청에서 4,092번째, 8,184번째, 12,276번째 정점 뒤에 예외 처리를
실행했다. 마지막 36개 정점까지 그린 뒤 4×4 출력과 원래 청크 주소,
완료 목록, 복원한 레지스터를 검사했다. 요청 내부 분할은 삼각형 목록에
적용한다. 이 힙 시험에서 깊이와 스텐실 보존은 확인하지 않았다.

## AFBC와 프레임 판독

Cfg4 FVP 11.32.5는 RD-Aspen의 4코어 이미지를 복제하고 동일한 진단 도구를
추가했다. `vc.gpu.mode=fast`, `vc.gpu.turbo_threads=0`을 사용했다. [AP 로그](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/terminal.log)에서
QVP와 CSF 바이너리 해시가 같고 두 장치가 모두 인터페이스 2.2.0.0을 보고했다.
이 비교는 Arm의 기본 GPU 데모와 별도로 추가한 진단이다.

[AFBC 검사](../../../qa-tests/tools/tmex/afbc-readback.c)는 GBM으로 modifier 한 가지를
요청하고 EGL로 가져온 후 붉은 바탕에 폭 4픽셀의 파란 띠를 그린다.
DMA-BUF 헤더를 확인한 뒤 128×128 전체를 RGBA로 읽어 원래 색과 대조했다.

| 형식 | 헤더 배치 | QVP 초기 실행 | FVP |
|---|---|---|---|
| ABGR8888 | 선형 | [PASS](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/af.log) | [PASS](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/afbc-readback1.log) |
| ABGR8888 | 타일 | [PASS](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/aft.log) | [PASS](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/afbc-readback2.log) |
| RGB565 | 선형 | [PASS](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/af5.log) | [FAIL](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/afbc-readback3.log) |
| RGB565 | 타일 | [PASS](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/aft5.log) | [FAIL](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/afbc-readback4.log) |

FVP는 첫 16×16 블록에 길이가 6바이트(ABGR8888) 또는 4바이트(RGB565)인
하위 블록 7개와 직전 하위 블록을 반복하는 항목 9개를 기록했다.
초기 QVP는 원시 픽셀과 직전 블록 복사를 사용했다. FVP의 RGB565 두 건 모두
좌표 (0, 0)에서 예상한 빨강과 달리 `0,0,0,255`가 나왔고 GL 오류는 없었다.

같은 패턴을 비압축 선형 RGB565와 AFBC 두 배치로 생성했다. CPU에서 매핑한
메모리와 `glReadPixels`의 `GL_RGBA/GL_UNSIGNED_BYTE`,
`GL_RGB/GL_UNSIGNED_SHORT_5_6_5` 두 결과를 비교했다. 다음은 판독 방식별
불일치 픽셀 수다. 검사 대상은 각각 16,384픽셀이다.

| 대상 | 비압축 선형 | AFBC 선형 헤더 | AFBC 타일 헤더 |
|---|---:|---:|---:|
| [QVP](../../../build/qbox-apollo-qvp/tmex-20261228/feature16/rgb.log) | 0 / 0 | 0 / 0 | 0 / 0 |
| [FVP](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/rgb565.log) | 512 / 512 | 16,384 / 16,384 | 16,384 / 16,384 |

FVP의 비압축 버퍼에는 파란 띠의 첫 좌표 (4, 0)부터 `0x001f` 대신 `0`이
들어 있었다. AFBC 타일 헤더는 단색 빨강 `0xf800`을 포함하지만 두 방식으로
판독한 첫 픽셀은 모두 검정이었다. 비압축 쓰기와 AFBC 읽기 양쪽에서
차이가 있다. 이 결과만으로 Mesa와 FVP 내부의 원인을 분리할 수 없다.

큐브 데모에는 0번과 180번에서 GPU 결과를 읽는 진단을 더했다.
[QVP에서 360프레임을 완료](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/strict.log)했다.
배경은 두 번 모두 `16,24,41,255`였고 중앙은 `41,36,41,255`에서
`57,85,115,255`로 변했다. 360개 전체 프레임의 화소 일치는 검사하지 않았다.
[같은 진단을 실행한 FVP](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/check1.log)는
첫 프레임 배경색이 `0,0,0,255`여서 종료 코드 255로 중단됐다.
원래 Arm 시험은 `Demo finished successfully`를 검사한다.

### 압축 데이터 대조

Cfg4의 [단색 16종](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/solid.log)과
4×4 영역 안에서 값이 바뀌는 32가지 패턴을 이용했다. 원본 GPU가 할당한
버퍼에서 헤더와 실제 본문을 읽은 뒤 호스트의 독립 버퍼에 옮겼다. 본문을
가리키는 첫 워드의 오프셋은 새 버퍼 기준으로 바꿨다.

| FVP 입력 | 512픽셀 판독 결과 |
|---|---|
| [ABGR8888, YTR](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/gradient.log) | 512개 일치 |
| [ABGR8888, YTR 해제](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/plain.log) | 선형·와이드·타일 각각 512개 일치 |
| [R8, GR88](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/channels.log) | 각각 512개 일치 |
| [RGB565 그리기](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/grad565.log)와 [업로드](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/grad565_upload.log) | 각각 394개 불일치 |

[호스트 재생](../../../build/qbox-apollo-qvp/tmex-20261228/colors/fvp-channels/result.log)에서
온전한 368개 블록의 94,208픽셀이 일치했다. R8과 GR88을 포함해 다시 압축한
384개 블록의 헤더가 일치했다. 본문은 368개 블록 전체가 일치했고,
나머지 RGB565 와이드 16개는 첫 4바이트만 수집해 그 범위만 비교했다.
[기존 측정](../../../build/qbox-apollo-qvp/tmex-20261228/afbc/compressed-evidence.md)의
R8·GR88 읽기 검사에 두 형식의 쓰기 검사를 추가했다.
비균일한 RGB565의 가변 길이 압축은 이 검사로 검증할 수 없다.

실제 QVP에서도 [R8과 GR88](../../../build/qbox-apollo-qvp/tmex-20261228/feature26/channels.log),
[ABGR8888 YTR](../../../build/qbox-apollo-qvp/tmex-20261228/feature26/gradient.log),
[색상 변환 없는 세 가지 배치](../../../build/qbox-apollo-qvp/tmex-20261228/feature26/plain.log),
[단색 세 가지 배치](../../../build/qbox-apollo-qvp/tmex-20261228/feature26/solid.log)를
실행했다. [양쪽 게스트의 9개 모드 대조](../../../build/qbox-apollo-qvp/tmex-20261228/colors/evidence.md)에서
헤더 240개와 관측한 본문 5,747바이트가 오프셋을 포함해 일치했다.

QVP에서도 첫 하위 블록에 0부터 15까지의 회색 계조를 기록했다.
[선형](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/grad.log)과
[타일](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/gradt.log) 헤더 모두
해당 4×4 블록의 본문이 14바이트였다. 원시 데이터는 64바이트다.
두 경우 모두 128×128 픽셀 전체를 판독해 불일치가 없음을 확인했다.

FVP는 AP의 `reboot: Power down`을 확인한 뒤 호스트에서 중지했다.
[통계](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/stats.json)를 저장한 다음
종료 중인 모델에 [SIGTERM](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/shutdown.log)을
보내 프로세스 반환값은 143이었다. 원본 WIC와 플래시, OTP, ROM의
SHA-256 다섯 개는 실행 전과 같았다.

## 멀티샘플

RGBA8 타깃에 대해 [멀티샘플 시험](../../../qa-tests/tools/tmex/msaa.md)을 수행했다.
명시적 `glBlitFramebuffer` 시험은 16×16 픽셀을 모두 비교한다.
첫 패스에서 삼각형 경계의 빨강은 네 설정 모두 128이었다.

| 샘플 수 | 샘플 1개만 선택한 빨강 | 마스크 반전 후 빨강 | 결과 |
|---:|---:|---:|---|
| 2 | 128 | 128 | [PASS](../../../build/qbox-apollo-qvp/tmex-20261228/feature12/blit2.log) |
| 4 | 64 | 191 | [PASS](../../../build/qbox-apollo-qvp/tmex-20261228/feature12/blit.log) |
| 8 | 32 | 223 | [PASS](../../../build/qbox-apollo-qvp/tmex-20261228/feature12/blit8.log) |
| 16 | 16 | 239 | [PASS](../../../build/qbox-apollo-qvp/tmex-20261228/feature12/blit16.log) |

4배 설정의 [알파 커버리지](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/alpha.log)와
[샘플 ID](../../../build/qbox-apollo-qvp/tmex-20261228/feature13/sid.log) 검사도 통과했다.
[FVP 대조 14건](../../../build/qbox-apollo-qvp/tmex-20261228/fvp/fast/cases.csv)에서는
기본 샘플 수 4건, 깊이 2건, 알파·샘플 ID·명시적 4배 복사 3건이 모두
통과했다. AFBC와 큐브를 더한 합계는 11건 통과, 3건 실패다.

초기 [D16 재로딩 시험](../../../build/qbox-apollo-qvp/tmex-20261228/feature12/linux-uart.log)은
첫 패스를 통과하고 두 번째 패스의 깊이 복원 단계에서 멈췄다. Mesa가 발행하는
pre-frame 1의 드로우와 `ZS_EMIT`을 실행하도록 수정했다. 검증은 매 패스에서
멀티샘플 색상을 복사하고 판독해 렌더 패스를 구분한다. 처음 기록한 깊이를
복원하지 않으면 두 번째 패스의 먼 파랑이 가까운 빨강을 덮어쓴다.
[D16](../../../build/qbox-apollo-qvp/tmex-20261228/feature16/d16.log),
[D24X8](../../../build/qbox-apollo-qvp/tmex-20261228/feature16/d24.log),
[D32F](../../../build/qbox-apollo-qvp/tmex-20261228/feature16/d32.log) 모두
세 패스에서 각각 256픽셀을 비교해 불일치 0건을 확인했다.

### 앞면과 뒷면의 스텐실

처음에는 [D24S8을 사용하는 그리기 명령](../../../build/qbox-apollo-qvp/tmex-20261228/stencilcap2/qbox.log)이
중단됐다. 앞면·뒷면별 비교, 쓰기 마스크와 스텐실 연산을 샘플마다 처리하고
깊이와 스텐실이 별도 메모리 평면에 놓이는 경우를 추가했다.

| 4배 멀티샘플 타깃 | IRQ 591 누계 | 3패스 × 256픽셀 |
|---|---:|---|
| [D24S8](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/sten.log) | 71 → 88 | PASS |
| [D32F와 S8](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/stenf.log) | 89 → 106 | PASS |
| [S8만 사용](../../../build/qbox-apollo-qvp/tmex-20261228/feature21/steno.log) | 106 → 127 | PASS |

세 형식 모두 앞면 기록과 뒷면 선택 후의 내부·경계·외부 값은 각각
255·128·0이었다. 앞면 선택 후에는 0·128·255로 반전됐다.
[후속 캡처](../../../build/qbox-apollo-qvp/tmex-20261228/stencil/verification.md)에서
스텐실 전용 렌더버퍼는 Mesa가 X24S8 형식으로 배치했다. D32F와 조합한
S8은 별도 평면이었다. 두 번의 패스 전환에서 저장한 레이어 32개,
26,624바이트가 호스트 재생 결과와 일치했다. 별도로 계산한 깊이 4,096개와
스텐실 6,144개에서도 차이가 없었다.

### 멀티샘플 색상 형식

16×16 텍스처의 네 영역을 다른 색으로 지우고 4배 멀티샘플을 단일 샘플로
복사해 256픽셀을 검사했다. [이전 모델](../../../build/qbox-apollo-qvp/tmex-20261228/feature22/linux-uart.log)은
RGBA4에서 쓰기 형식을 해석하지 못했다. 렌더 타깃, 텍스처, 타일 저장과
리졸브에 같은 형식 변환을 적용했다.

| 게스트 선택 위치 | 일치한 형식 | 일치한 픽셀 | IRQ 591 누계 |
|---|---:|---:|---:|
| [슬롯 0 텍스처 → 텍스처](../../../build/qbox-apollo-qvp/tmex-20261228/feature25/colors.log) | 12/12 | 3,072 | 10 → 53 |
| [슬롯 3 텍스처 → 텍스처](../../../build/qbox-apollo-qvp/tmex-20261228/feature25/all3.log) | 12/12 | 3,072 | 66 → 107 |
| [슬롯 7 렌더버퍼 → 텍스처](../../../build/qbox-apollo-qvp/tmex-20261228/feature26/rbo1.log) | 12/12 | 3,072 | 62 → 104 |
| [슬롯 7 텍스처 → 렌더버퍼](../../../build/qbox-apollo-qvp/tmex-20261228/feature26/rbo2.log) | 12/12 | 3,072 | 105 → 146 |
| [슬롯 7 렌더버퍼 → 렌더버퍼](../../../build/qbox-apollo-qvp/tmex-20261228/feature26/rbo3.log) | 12/12 | 3,072 | 8 → 61 |

대상은 R8, RG8, RGBA8, SRGB8_ALPHA8, RGBA4, RGB5_A1, R11F_G11F_B10F,
RG16F, R16F, RGB8, RGB10_A2와 RGB565다. Mesa가 선택된 색상 버퍼를
RT0 하나에 연결했다. 여러 렌더 타깃에 한 번에 쓰는 기능은 이 검사로
판정할 수 없다.

## 대형 이미지와 M7 타이머

기존 실행에서는 AP가 doorbell 0을 울린 뒤 M7이 타이머 IRQ 6을 반복해서
처리하고 전역 요청 확인을 지연했다. Linux의 20초 펌웨어 응답 제한을 넘었다.
[M7 연결 설정](../../../hsoc-stack/tools/qbox-platform/platforms/apollo/apollo-tmex-csf.lua)에서
실제 펌웨어의 그룹 스케줄링을 선택한 경우 M7과 타이머를 같은 SystemC
스레드에서 실행하도록 `COROUTINE`, `tlm2`, `icount_mips_shift=3`을 적용했다.

| OpenCL `imagedim_pow2` | 결과 |
|---|---|
| 수정 전 | [168번째 크기에서 리셋](../../../build/qbox-apollo-qvp/tmex-20261228/pow1/qbox.log) |
| 수정 후 | [196개 크기 모두 완료](../../../build/qbox-apollo-qvp/tmex-20261228/pow2/imagedim-check.log), 최대 8192×8192 |
| 전역 요청과 응답 | [114개 구간](../../../build/qbox-apollo-qvp/tmex-20261228/pow2/ping.csv)의 최대 지연 약 970 ms |

이 진단은 기존 이미지의 `noafbc` 설정에서 실행했다. 별도 DRM 작업 제한
`job_timeout_ms`는 대형 작업 동안 300,000으로 조정한 뒤 원래 값 60,000으로
복구했다. Linux의 20초 펌웨어 응답 제한은 그대로 유지했다. 전체 Basic
그룹과 같은 부팅에서 실행한 선점 시험의 판정은 분리했다.
