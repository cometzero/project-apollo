# Panfrost GLES 멀티샘플 판독 시험

[msaa-readback.c](msaa-readback.c)는 Panthor 이미지의 GLES 3에서
다중 샘플을 한 픽셀로 합치는 두 경로를 검증한다. 기본 시험은
`GL_EXT_multisampled_render_to_texture`를 사용한다. 16×16 RGBA8
텍스처를 샘플 수가 다른 두 FBO에 연결한다. 다중 샘플 FBO에 그린 뒤
단일 샘플 FBO에서 `glReadPixels`를 호출해 리졸브와 실제 GPU 작업 제출을
유도한다.

## 빌드와 실행

Apollo QVP 이미지에 `tmex-qa`가 포함되면 `msaa-readback`이
`/usr/bin`에 설치된다. 새 시험 프로그램만 교체하려면 Apollo 루트에서
`opengl-demos`의 Yocto sysroot를 사용해 다음과 같이 빌드한다.

```bash
out=build/qbox-apollo-qvp/tmex-msaa
mkdir -p "$out"
sysroot=build/tmp/work/cortexa720-poky-linux/opengl-demos/1.0/recipe-sysroot
aarch64-linux-gnu-gcc --sysroot="$sysroot" -std=c11 -Os -s -Wall -Wextra -Werror \
  qa-tests/tools/tmex/msaa-readback.c -o "$out/msaa-readback" -lEGL -lGLESv2
```

직접 빌드한 파일은 게스트의 `/tmp/msaa-readback`에 실행 권한을 주고
복사한다. AP 콘솔에서 설치본 또는 직접 복사한 파일을 선택하고 각 실행의
종료 코드와 인터럽트 변화를 기록한다.

```sh
probe=/usr/bin/msaa-readback
# 직접 복사한 파일로 시험할 때만 probe=/tmp/msaa-readback 으로 변경한다.
unset PAN_MESA_DEBUG
for arg in --samples=4 --samples=2 --samples=8 --samples=16 \
           --depth=16 --depth=24 --depth=32 --sample-id --alpha --blit; do
    grep panthor-aw /proc/interrupts
    rc=0
    "$probe" "$arg" || rc=$?
    echo "$arg rc=$rc"
    grep panthor-aw /proc/interrupts
done
for bits in 16 24 32; do
    grep panthor-aw /proc/interrupts
    rc=0
    "$probe" --blit --depth="$bits" --reload || rc=$?
    echo "reload depth=$bits rc=$rc"
    grep panthor-aw /proc/interrupts
done
"$probe" --stencil
"$probe" --stencil --depth=32
"$probe" --stencil-only
```

## 판정과 범위

기본값은 4×이며 `--samples`에 `--depth`, `--sample-id`, `--alpha` 중
한 옵션을 추가할 수 있다.
`GL_SAMPLES`, `GL_SAMPLE_BUFFERS`, `GL_DEPTH_BITS`가 요청과 일치해야 한다.
시험은 세 번의 판독마다 256개 픽셀의 RGBA 성분을 모두 비교한다.
기본·깊이 시험은 R·B의 양자화 오차 1을 허용하고 G는 0, A는 255를 요구한다.

| 패스 | 입력 | 4× 기본값에서 기대하는 R |
| --- | --- | --- |
| `edge` | 빨간 삼각형의 경계가 한 픽셀의 절반을 덮음 | 내부 255, 경계 128, 외부 0 |
| `coverage` | 화면 전체에 `glSampleCoverage(1/N, GL_FALSE)` | 64 |
| `inverted` | 같은 마스크를 반전 | 191 |

4×에서는 대각선 경계를 사용한다. 2×·8×·16×는 Mesa `pan_samples.c`의
표본이 경계 위에 놓이지 않도록 수직 경계를 x = 8 + 15/32에 둔다.
깊이 옵션은 D16, D24X8 또는 D32F 멀티샘플 렌더버퍼를 연결한다. `edge`에서
깊이 0.25의 빨간 삼각형 다음에 깊이 0.75의 파란 삼각형을 그린다.
`GL_LESS` 비교를 통과하는 빈 샘플만 파란색이 되어야 한다.
깊이 저장 주소와 샘플별 데이터는 별도 호스트 단위 시험에서 검사한다.

- `--sample-id`는 `GL_OES_sample_variables`로 프래그먼트 셰이더가
  `gl_SampleID / 16.0`, `gl_SamplePosition.x`, `gl_SamplePosition.y`를
  R·G·B에 각각 기록하도록 한다. 전체, 첫 표본, 첫 표본을 제외한 마스크별로
  Mesa의 표본 배열에서 계산한 RGB 평균과 비교한다.
- `--alpha`는 `GL_SAMPLE_ALPHA_TO_COVERAGE`를 켜고 입력 알파를
  0, 0.5, 1로 바꾼다. QVP의 균등 임곗값에서 기대하는 R은 0, 128, 255이며
  A는 255, 191 또는 192, 255다. 실제 GPU의 표본 선택이나 디더링 방식은
  다를 수 있다.
- `--blit`은 별도 RGBA8 멀티샘플 렌더버퍼에서 단일 샘플 텍스처로
  `glBlitFramebuffer`와 `GL_NEAREST`를 사용해 리졸브한다. 이 경로는
  `GL_EXT_multisampled_render_to_texture`가 필요 없고 다른 옵션과 조합할 수 있다.
  Mesa는 리졸브 프래그먼트 셰이더의 `TEX_FETCH`로 각 샘플을 읽어 평균을
  계산한다. 같은 텍스처에 두 번째로 출력할 때 QVP에서 관찰한
  `Pre Frame 0 = INTERSECT`는 이전 색상을 읽는 별도 셰이더를 실행한다.
  첫 패스만 성공해도 나머지 두 패스가 실패하면 해당 시험은 실패다.
- `--reload`는 4×에서 `--blit`과 `--depth=16`, `--depth=24`,
  `--depth=32` 중 하나를 지정한다. 깊이 렌더버퍼를 세 패스에서 공유하고
  첫 패스에서만 깊이를 1로 지운다. 매번 색상은 검정으로 지우고
  그리기 후 `glFinish`와
  리졸브, 판독을 수행한다. QVP는 다음 패스에서 Mesa가 제출한
  `Pre Frame 1 = PREPASS_ALWAYS` 셰이더로 저장된 샘플별 깊이를 읽는다.
  마지막 패스에서 G는 두 번째 패스의 `glScissor` 영역 바깥에서만 255가 된다.

| 패스 | 깊이 | `glScissor(x, y, width, height)` | 채널 | 0 / 중간값 / 255인 픽셀 수 |
| --- | --- | --- | --- | --- |
| `near-red` | 0.25 | (2, 3, 12, 10) | R | 191 / 10 / 55 |
| `far-blue` | 0.75 | (1, 2, 14, 12) | B | 143 / 10 / 103 |
| `outer-green` | 0.875 | 전체 화면 | G | 168 / 0 / 88 |

## Apollo QVP 관찰값

2026-12-28 Linux 단독 부팅의 디버그 모듈에서 Panthor와 Mesa
`26.2.0-devel (git-3aae7f5923)`으로 `--blit --samples=N`을 확인했다.
각 설정에서 세 패스 모두 256개 픽셀의 RGBA가 일치했고 종료 코드는 0이었다.
아래 IRQ는 그 실행 당시 누적 카운터다.

| N | 경계 R | 한 샘플 R | 반전 마스크 R | Panthor IRQ |
| --- | --- | --- | --- | --- |
| 2 | 128 | 128 | 128 | 67 → 78 |
| 4 | 128 | 64 | 191 | 9 → 25 |
| 8 | 128 | 32 | 223 | 78 → 90 |
| 16 | 128 | 16 | 239 | 90 → 101 |

같은 날 `--blit --depth=N --reload`로 수행한 4× 재로드 시험에서
세 형식 모두 세 패스의 256개 픽셀이 일치했고 종료 코드는 0이었다.
게스트에서 캡처한 각 샘플 레이어의 데이터는 호스트 모델로 셰이더와
디스크립터를 재생해 확인했다. 형식별로 두 번의 패스 전환에서
다음 패스가 읽은 데이터가 직전 패스의 저장값과 일치했다.

| N | 깊이 형식 | 레이어당 크기 | 비교한 레이어 수 | Panthor IRQ |
| --- | --- | --- | --- | --- |
| 24 | D24X8 | 1,024바이트 | 8 | 6 → 17 |
| 16 | D16 | 512바이트 | 8 | 17 → 30 |
| 32 | D32F | 1,024바이트 | 8 | 30 → 41 |

### 스텐실

`--stencil`은 D24S8, `--stencil --depth=32`는 D32F와 S8,
`--stencil-only`는 깊이 없는 `GL_STENCIL_INDEX8`을 요청한다.
세 경우 모두 4배 멀티샘플에서 첫 패스의 앞면이 기록한 스텐실을
뒷면과 앞면의 서로 다른 비교 조건으로 읽는다. 각 패스의
`glBlitFramebuffer` 이후 내부·경계·외부의 기대값은 차례대로
255·128·0, 255·128·0, 0·128·255다. Mesa의 실제 저장 형식과
재생 결과는 [스텐실 시험 기록](../../../doc/validation/zena-css-v2.3-cfg4/gpu-execution.md#앞면과-뒷면의-스텐실)에 있다.

`--retain`은 앞 패스의 색상도 유지한다. 첫 번째와 두 번째 프레임
셰이더가 함께 필요한 경우 색상이나 스텐실을 잃으면 판독값이 달라진다.
`--samples=1`에서는 경계가 부분적으로 덮이지 않으므로 경계값은 차례대로
0, 0, 255다. 크기 32와 128은 단일 샘플로만 실행한다.

```sh
msaa-readback --samples=4 --stencil --retain
msaa-readback --samples=1 --stencil --retain --size=32
msaa-readback --samples=1 --reload --blit --depth=24 --size=128
```

Panfrost가 단일 샘플 버퍼에 AFBC를 선택할 수 있다. 픽셀의 일치 여부와
실제 저장 형식은 따로 확인한다. QBox에서 ZS 쓰기 디스크립터의 블록
형식 12·13은 각각 선형·타일 헤더다. 읽기 디스크립터에는 3바이트
D24와 4바이트 D24S8에 서로 다른 압축 모드가 사용된다.

### 색상 형식 검사

`msaa-colors`는 네 사분면에 서로 다른 색을 기록하고 4배에서 단일
샘플로 복사한다. `all`은 정규화 정수, sRGB와 부동소수점을 포함한
12개 형식이다. 두 번째 인자는 색상 슬롯, 마지막 인자는 렌더버퍼를
사용하는 쪽을 나타낸다. 비트 0은 원본, 비트 1은 목적지다.
비트가 꺼진 쪽은 텍스처를 사용한다.

```sh
msaa-colors all 0 0
msaa-colors all 3 0
msaa-colors all 7 1
msaa-colors all 7 2
msaa-colors all 7 3
```

각 실행에서 `bad=0 pixels=256`인 형식이 12개여야 한다.
Panfrost는 선택된 버퍼를 RT0으로 처리하므로 동시 다중 렌더 타깃의
출력은 이 시험으로 확인할 수 없다.

## 결과 판정

- Apollo QVP의 통과 근거는 `Mali-TMEx MC4 (Panfrost)` 렌더러, 각 실행의
  `MSAA PASS` 또는 `MSAA COLORS PASS`와 종료 코드 0, GPU 인터럽트 증가 및 Panthor 오류가 없는 로그다.
- 종료 코드 77은 요청한 확장이나 샘플 수가 지원되지 않는 경우다.
  GL 조회 오류는 실패로 판정한다.
- 이 시험만으로 AFBC 저장 형식이나 전체 GLES 적합성을 판정하지 않는다.
