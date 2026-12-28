# Panthor v15 동적 타일러 힙 검증

[panthor-heap.c](panthor-heap.c)는 Apollo QVP Linux 게스트에서 Panthor DRM
UAPI로 힙을 만들고 같은 렌더 패스를 두 번 제출한다. 실행에는 native Panthor
이미지와 `/dev/dri/renderD128`이 필요하다. C++ 스케줄러와 Cortex-M7 그룹
스케줄러 양쪽에 같은 프로그램을 사용한다.

## 빌드와 실행

호스트 프로젝트 루트에서 AArch64 실행 파일을 빌드한다.

```bash
out=build/qbox-apollo-qvp/heap
mkdir -p "$out"
aarch64-linux-gnu-gcc -D__user= -Wall -Wextra -Werror -Os -s \
  -Ihsoc-stack/components/primary_compute/linux/include/uapi/drm \
  qa-tests/tools/tmex/panthor-heap.c -o "$out/panthor-heap"
```

게스트의 `/tmp/panthor-heap`에 복사한 뒤 AP 콘솔에서 실행한다.
이미지에 `tmex-qa`가 포함되어 있으면 `/usr/bin/panthor-heap`을 사용할 수 있다.

```sh
chmod +x /tmp/panthor-heap
/tmp/panthor-heap --preallocated
/tmp/panthor-heap
/tmp/panthor-heap --multi
/tmp/panthor-heap --incremental
/tmp/panthor-heap --split
/tmp/panthor-heap --fan
```

| 모드 | 최초 청크 | 상한 | 첫 제출 | 두 번째 제출 |
| --- | ---: | ---: | --- | --- |
| `--preallocated` | 2 | 2 | 커널이 연결한 초기 청크를 소비 | 첫 청크를 재사용 |
| 인자 없음 | 1 | 2 | Linux에 한 청크 추가 요청 | 첫 청크를 재사용 |
| `--multi` | 1 | 4 | 같은 명령에서 세 번 추가 할당 | 네 청크 모두 재사용 |
| `--incremental` | 1 | 1 | 세 draw 사이에서 두 번 부분 렌더링 | 같은 청크로 반복 |
| `--split` | 1 | 1 | 삼각형 목록 한 draw 도중 세 번 부분 렌더링 | 같은 청크로 반복 |
| `--fan` | 1 | 1 | 삼각형 팬 한 draw 도중 세 번 부분 렌더링 | 같은 청크로 반복 |
| `--exhausted` | 1 | 1 | Linux가 할당을 거부 | 제출하지 않음 |
| `--recover` | 1 | 2 | 한 번 할당 후 두 번째 요청 거부 | 같은 VM과 힙, 새 그룹에서 두 청크 재사용 |

청크당 128 KiB 중 64바이트는 헤더다. 기본 패스는 정점 4,104개에 대해
16바이트 위치와 16바이트 varying을 기록하므로 총 131,328바이트가
필요하다. 첫 청크의 데이터 공간 131,008바이트를 320바이트 초과한다.
`--multi`와 `--recover`의 첫 제출은 정점 12,312개로 393,984바이트를
기록하려고 한다. 세 청크의 데이터 공간보다 960바이트가 더 필요하다.

## 판정

정상 모드에서는 두 번 모두 DRM fence가 완료되고 그룹·큐 오류가 없어야 한다.
청크를 추가한 경우 매번 완료 목록에 이전 청크의 주소와 크기가 기록됐는지, 새 청크의 주소와
커서가 유효한지, 4×4 픽셀의 RGBA 값이 모두 기대값과 같은지 검사한다.
두 번째 제출 후 최초 청크가 다시 현재 청크가 되어야 한다.

- 초기 할당 시험의 종료 코드는 0이며 마지막 출력은
  `PASS Panthor tiler preallocation and reuse`이다.
- 동적 확장 시험의 종료 코드는 0이며 마지막 출력은
  `PASS Panthor tiler growth and reuse`이다.
- 다중 확장 시험의 종료 코드는 0이며 마지막 출력은
  `PASS Panthor tiler multi-chunk growth and reuse`이다.
  첫 제출이 A, B, C, D 순으로 사용했다면 최초 완료 목록은 C에서 A까지다.
  두 번째 제출은 D, C, B, A 순으로 사용하여 완료 목록은 B에서 D까지다.
- QBox 로그에서 동적 확장 시험 구간의 `CS_TILER_OOM`과
  `tiler chunk granted`는 각각 한 번, `recycled tiler chunks`는 두 번이다.
  다중 확장 시험은 첫 제출에서 각각 세 번 요청하고 승인받아야 하며,
  두 번째 제출에는 신규 요청이 없어야 한다. 초기 할당 시험은 신규 청크를 요청하지 않는다.

## 증분 렌더링 검사

세 모드는 청크 한 개로 타일링한다. 사용자 그룹에서 예외 핸들러를 활성화하고
`SET_EXCEPTION_HANDLER`로 실제 Mesa v15 명령열을 등록한다. Linux가 추가
할당을 거부하면 핸들러가 이미 타일링한 부분을 렌더링한다. 첫 부분은 타일을
지우고, 이후 부분은 이전 색상을 불러온다. 각 패스는 서로 다른 영역을
그리므로 마지막 부분만 렌더링하거나 이전 색상을 잃으면 픽셀 검사가 실패한다.
원래 청크 주소와 커서, 빈 완료 목록, 예외 카운터, 저장된 SR33과 4×4 픽셀을
제출할 때마다 확인한다.

| 모드 | 각 제출의 카운터 | 저장된 SR33 | 마지막 출력 |
| --- | ---: | ---: | --- |
| `--incremental` | 2 | 3072 | `PASS Panthor tiler incremental rendering` |
| `--split` | 3 | 12312 | `PASS Panthor tiler split rendering` |
| `--fan` | 3 | 12312 | `PASS Panthor tiler fan rendering` |

`--split`에서는 한 삼각형에 96바이트가 필요하다. 청크 한 개에 완전한
삼각형 1,364개가 들어가므로 4,092개 정점씩 세 번, 나머지 36개 정점을
마지막에 처리한다. 등록한 핸들러가 실행될 때마다 QBox 로그에서
`tiler OOM handler`와 누적 정점 수를 확인할 수 있다.

`--fan`은 중심 정점과 바깥쪽 정점으로 4×4 화면을 네 삼각형으로 나눈다.
첫 패스에서 정점 4,094개를 처리하고, 다음 패스마다 중심 정점과 직전 패스의
마지막 정점을 다시 사용한다. 두 정점의 위치와 varying은 새 청크 공간을
차지하지만 인덱스를 다시 읽거나 정점 셰이더를 다시 실행하지 않는다.
예외 발생 시 누적 정점 수는 4,094개, 8,186개, 12,278개이고 마지막 패스에
새 정점 34개를 처리한다. 호스트 시험은 마지막 패스에 새 정점이 하나만 남을
때도 프리미티브 번호와 보간 색상을 유지하는지 검사한다.

## 할당 거부 검사

커널의 `CS_FATAL` 로그를 의도적으로 발생시키므로 정상 시험의 오류 로그를
확인한 뒤 별도로 실행한다.

```sh
/tmp/panthor-heap --exhausted
/tmp/panthor-heap --recover
```

두 모드 모두 첫 그룹에 `DRM_PANTHOR_GROUP_CREATE_USER_TILER_OOM_HANDLER_ENABLED`를
지정하되 증분 렌더링 핸들러를 등록하지 않는다. 커널이 청크 상한에 도달해
두 주소를 모두 0으로 응답하면 첫 번째 그룹의 제출이 중단되어야 한다.
`PANTHOR_GROUP_GET_STATE`에서 해당 그룹의 큐 0에 `OUT_OF_MEMORY`(0x60)
이벤트가 정확히 한 건 있어야 한다. 타임아웃, 다른 오류, 완료 목록에
추가된 청크나 렌더링된 픽셀이 있으면 실패한다.

- `--exhausted`는 청크를 하나도 추가하지 않고 종료 코드 0과
  `PASS Panthor tiler exhaustion`을 출력해야 한다.
- `--recover`는 승인된 두 번째 청크가 힙에 남은 상태에서 오류가 발생한
  그룹만 파기한다. 같은 VM과 힙에 새 그룹을 만들고 정점 수를 4,104개로
  줄여 다시 제출한다. 힙 상한은 여전히 2이고 신규 요청 없이 원래 첫
  청크가 현재 청크로 돌아와야 한다. 성공 시 종료 코드는 0이며 마지막
  출력은 `PASS Panthor tiler recovery after denial`이다.

## 모델 범위

[Linux 힙 할당기](../../../hsoc-stack/components/primary_compute/linux/drivers/gpu/drm/panthor/panthor_heap.c)가
청크를 소유한다. [GPU 모델](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_heap.h)은
제출한 VM의 GPU VA로 정점 데이터를 쓰고 프래그먼트 단계에서 다시 읽는다.
힙 확장 응답을 기다릴 때도 사용 중인 청크는 현재 청크의 헤더에서
연결된다. `FINISH_FRAGMENT`가 반환한 청크만 커널의 회수 목록에 들어간다.
그룹 종료 시 기존 작업은 폐기되며 해제한 주소 공간에 정리용 DMA를 보내지 않는다.
힙의 현재 청크 포인터, 개별 청크 헤더와 회수 목록은 서로 다른 GPU
주소에 있다. 링크를 바꾸는 여러 DMA 쓰기 도중에 그룹이 종료되거나
매핑 오류가 나면 일부 쓰기만 반영될 수 있다. 기존 목록에서 분리한 뒤
새 목록에 게시하고, DMA가 실패한 작업은 중단한다. 새 작업은 게스트의
현재 힙 구성을 다시 읽는다. 중간에 분리된 청크는 힙이 파기될 때까지
Linux가 소유하며 새 작업에 모두 재사용된다는 보장은 없다.
호스트의 [회귀 시험](../../../hsoc-stack/tools/qbox-platform/tests/components/tmex_am/tmex_heap_tests.h)은
초기 체인, 반환 목록, 추가 할당, 프래그먼트 반환의 링크 쓰기 직전과
직후에 각각 중단을 주입해 두 목록이 겹치거나 순환하지 않는지 검사한다.

위치와 varying을 연속 저장하는 패킷 배치는 이 기능 모델의 표현이다.
Arm 하드웨어 내부의 polygon list 배치나 압축률은 검증하지 않는다.

Cortex-M7 모드에서도 힙 부족 이벤트는 QBox가
[공개 AM 인터페이스](../../../hsoc-stack/components/primary_compute/linux/drivers/gpu/drm/panthor/am/panthor_fw_iface.h)에
전달한다. Linux가 GPU VM에 새 청크를 매핑하고 DB0으로 응답하면 중단한
`RUN_IDVS2`부터 재개한다. 실제 M7의 iterator OOM 인터럽트 경로는 미구현이다.

### 증분 렌더링의 범위

[Linux의 `group_process_tiler_oom()`](../../../hsoc-stack/components/primary_compute/linux/drivers/gpu/drm/panthor/am/panthor_sched.c)는
사용자 핸들러 플래그가 있고 이전 프래그먼트가 모두 끝난 상태에서
`-ENOMEM` 또는 `-EBUSY`를 받으면 시작과 끝 주소를 0으로 응답한다.
이 플래그 없이 할당 상한에 도달하고 대기 중인 프래그먼트가 없으면
Linux가 직접 그룹에 오류를 보고한다.

Mesa의 `src/gallium/drivers/panfrost/pan_csf.c`에서
`csf_oom_handler_init()`은 GPU에서 실행할 예외 핸들러를 만든다.
핸들러는 부분 프래그먼트 작업을 실행하고 카운터를 증가시킨 뒤
완료 청크를 반환하고 타일러 정보를 초기화한다. 중간 패스와 마지막
패스에는 이전 픽셀과 깊이 값을 불러오는 별도 프레임버퍼 설정이 필요하다.

시험의 명령열은 Mesa `3aae7f592319`의 v15 CS builder에서 CS 레지스터 128개,
커널 예약 4개로 생성한 640바이트다. 게스트 메모리에서 이 명령열을 읽고
SR 저장과 복원, 부분 프래그먼트 실행, 완료 청크 반환을 수행한다.
비어 있거나 잘못된 핸들러, 재귀 예외, 진행할 수 없는 분할은 오류로 처리한다.
삼각형 목록과 팬은 완전한 삼각형 경계에서 분할한다. 인덱스 버퍼의
프리미티브 재시작(`primitive restart`)은 지원하지 않는다. 이 검사는 타일 형식의
RGBA8 색상 보존을 다룬다. 깊이, 스텐실, MSAA 보존과 임의의 예외 처리 코드는
별도 검증이 필요하다.
