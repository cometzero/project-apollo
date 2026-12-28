# Panthor CSF 다중 스트림 게스트 시험

[panthor-streams.c](panthor-streams.c)는 Panthor DRM으로 같은 그룹의 스트림 쌍에
명령을 제출한다. Linux의 `CONFIG_DRM_PANTHOR_FW_SCHED`와
[다운스트림 UAPI](../../../hsoc-stack/components/primary_compute/linux/include/uapi/drm/panthor_drm.h)의
`DRM_PANTHOR_BO_FOR_SYNC_MEM`이 필요하다. Mesa v15 명령 인코딩과
[커널의 명령 래퍼](../../../hsoc-stack/components/primary_compute/linux/drivers/gpu/drm/panthor/panthor_sched.c)를
사용한다. 기본 시험은 CS0과 CS1의 DRM 동기화를 확인한다. `--overlap`은 연산 도중 다른
스트림이 실행되는지 검사한다. 이 시험들은 OpenCL 컴파일러를 거치지 않는다.

## 빌드와 실행

Product 이미지에서 `apollo-qvp-panthor-cts.inc` 또는
`apollo-qvp-panthor-khronos.inc`를 선택하면 `tmex-qa`가 다음 프로그램을
`/usr/bin`에 설치한다. 수동 빌드는 개발 중 바이너리만 교체할 때 사용한다.

| 프로그램 | 게스트에서 확인할 동작 |
| --- | --- |
| `panthor-streams --instruction` | 한 워크그룹 안에서 동일한 레인의 두 저장 사이에 경쟁 스트림 실행 |
| [`panthor-heap`](heap.md) | Linux 청크 추가, 반환과 재사용, 할당 거부와 증분 렌더링 |
| [`msaa-colors`](msaa.md#색상-형식-검사) | 색상 형식 12개와 텍스처·렌더버퍼 간 복사 |
| [`msaa-readback`](msaa.md) | 2·4·8·16배 커버리지, 깊이, 알파, 샘플 ID, 명시적 리졸브 |
| [`afbc-readback`](afbc-readback.c) | DMA-BUF의 AFBC 헤더와 GLES로 판독한 128×128 픽셀 |
| [`tmex-opencl-matrix`](opencl_matrix.py) | OpenCL CTS GPU 62개 명령의 개별 로그, JSON과 판정표 |

Apollo 저장소 루트에서 다음 명령으로 AArch64 실행 파일을 만든다.
`-D__user=`는 커널 소스의 UAPI 헤더에 남아 있는 주소 공간 표기를 제거한다.

```sh
out=build/qbox-apollo-qvp/tmex-probe
mkdir -p "$out"
aarch64-linux-gnu-gcc -static -s -std=gnu11 -O2 -Wall -Wextra -Werror \
    -D__user= -Ihsoc-stack/components/primary_compute/linux/include/uapi/drm \
    qa-tests/tools/tmex/panthor-streams.c -o "$out/panthor-streams"
```

QVP에서는 `apollo-qvp-panthor.dtb`가 포함된 이미지를 사용한다.
`./run_qbox_linux.sh --copy-disk`로 C++ 스케줄러를 실행한다.
M7 펌웨어 검증은 같은 명령에 `--csf-firmware <mali_csffw.bin 경로> --csf-groups`를
추가하고 게스트와 같은 펌웨어를 지정한다. 각 게스트로 바이너리를 복사한 뒤
실행 권한이 있는 디렉터리에서 아래 명령을 실행한다. 다른 render 노드를
사용하면 프로그램의 첫 번째 인자로 경로를 지정한다.

```sh
grep panthor-aw-irq /proc/interrupts
timeout 50 ./panthor-streams
rc=$?
grep panthor-aw-irq /proc/interrupts
echo "PROBE_RC=$rc"
```

## 결과 판정

1. CS0은 시작 카운터를 1 증가시키고 `SYNC_WAIT32` 또는 `SYNC_WAIT64`에서
   대기한다. CS1 제출 직전에 `armed=1 done=0 pending=1 blocked=1`이어야 한다.
2. CS1이 `SYNC_ADD32` 또는 `SYNC_ADD64`로 값을 올린다. 비교 조건은 각각
   `> 0`, `> 0xffffffff`다. CS0은 재개 후 완료 카운터를 1 증가시킨다.
3. 양쪽 DRM 펜스가 모두 신호를 보내고 `armed=1 done=1`이며 오류와 그룹
   장애가 없어야 한다. `gate`는 32비트에서 `0x1`, 64비트에서 `0x100000000`이다.
   두 번 모두 `PASS`이면 프로그램이 0을 반환한다. 스트림 슬롯이 2개 미만이면
   77, 시험 실패 시 1, 외부 `timeout` 만료 시 124가 반환된다.

게스트 출력과 함께 QVP의 GIC 591 인터럽트 증가량을 기록한다. M7 실행은
`qbox.log`에서 `M7 group scheduler active`와 두 스트림의 WAIT·ADD 트랩도 확인한다.

## 8개 스트림의 동기화

`timeout 120 ./panthor-streams --all-streams`로 그룹 하나에 큐 8개를 생성한다.
CS0·1, CS2·3, CS4·5, CS6·7 순으로 위 절차를 반복한다. 짝수 번호가 소비자,
홀수 번호가 생산자다. 각 시험에 독립적인 동기화 주소와 명령 버퍼를 쓴다.
모든 쌍에서 WAIT32와 WAIT64가 통과해야 한다. 슬롯이 8개 미만이면 77을 반환한다.
이 시험에서 한 번에 대기하는 소비자는 하나다.

## 다른 그룹의 연산 제출

`timeout 240 ./panthor-streams --cross-group`은 같은 VM에 우선순위가 낮은
그룹과 중간인 그룹을 만든다. 중간 우선순위 그룹의 CS1이 대기한 뒤
낮은 우선순위 그룹의 CS0이 연산 자원을 요청하고 CS1을 깨운다. `--compete`와 같은
출력 검증에 두 그룹의 상태 확인을 추가한다. 두 펜스가 신호를 보내도
`interleaved=0`이면 긴 연산 중에 두 번째 연산을 완료한다는 조건은 실패다.
이 시험만으로 같은 셰이더 명령 도중에 문맥이 교체됐다고 판정할 수 없다.

## M7 연산 도중 다른 스트림 실행 확인

`--csf-firmware`와 `--csf-groups`를 함께 설정한 QVP 게스트에서 실행한다.

```sh
timeout 50 ./panthor-streams --overlap
echo "OVERLAP_RC=$?"
```

1. CS0은 `REQ_RESOURCE.Compute` 비트만 요청한다. `RUN_COMPUTE` 한 번으로
   524,289개 워크그룹을 실행한다. 각 그룹의 워크 아이템 하나가 전역 X 좌표를
   자신의 출력 워드에 다섯 번 쓴다. 반복 쓰기는 QBox가 DMA를 처리하는 동안
   AP에 CS1 제출 기회를 준다. 마지막 한 그룹은 4,096개 단위 실행의 경계를 넘는다.
2. AP가 두 번째 출력에서 1을 읽으면 CS1 작업을 제출한다. CS1은
   `LOAD_MULTIPLE`로 CS0의 두 번째와 마지막 출력을 읽고 `STORE_MULTIPLE`로
   별도 버퍼에 기록한다. `CS1_saw=(0x1,0xffffffff)`이면 앞부분이 처리된 시점에도
   마지막 워드에는 초기값이 남아 있었다.
3. 두 DRM 펜스가 모두 완료되고 그룹 오류가 없어야 한다. CS0의 최종 출력
   524,289개를 전부 대조한다. `final=(0x1,0x80000)`, `errors=0`,
   `interleaved=1 PASS`, 반환값 0이 통과 조건이다. CS1이 늦게 제출돼
   양쪽 출력이 모두 완성된 경우에는 실행 교차를 입증할 수 없어 실패한다.

이 시험은 워크그룹 경계에서 CS0의 연산을 멈추고 CS1의 메모리 접근과
동기화 명령을 처리한 후 CS0을 재개할 수 있는지 검사한다. 셰이더 명령 단위
선점, 두 셰이더의 동시 실행, 물리 GPU의 지연 시간은 측정하지 않는다.

## 동일 그룹의 두 연산 작업 교차 실행

```sh
timeout 240 ./panthor-streams --compete
echo "COMPETE_RC=$?"
```

`--compete`에서는 같은 그룹의 CS1이 대기한 뒤 CS0이 연산 자원을 요청하고
`SYNC_ADD32`로 CS1을 깨운다. CS1은 16,385개 워크그룹을 완료한 뒤 CS0의
출력을 읽는다. CS1이 먼저 실행되더라도 한 번의 실행 기회로 끝나지 않는다.
두 값을 읽은 시점에 CS0이 시작되지 않았거나 마지막 저장까지 마쳤으면 실패한다.

`--compete`에서는 두 스트림이 각각 `REQ_RESOURCE.Compute` 비트만 요청한다.
게스트의 `CS1_saw`는 CS1의 메모리 접근 시점을 보여 준다. 짧은 셰이더까지
먼저 끝났는지는 해당 실행 구간의 호스트 `qbox.log`에서 확인한다. 아래의
`run_dir`에는 `run_qbox_linux.sh`가 출력한 실행 디렉터리를 지정한다.

```sh
grep 'RUN_COMPUTE pc=' "$run_dir/qbox.log"
```

현재 명령 버퍼에서 CS1의 `pc=0x1000190` 완료가 CS0의 `pc=0x1000078` 완료보다
앞서야 한다. 두 출력의 합계는 540,674개이며 `errors=0`이어야 한다.
다른 OpenCL 작업과 함께 실행할 때는 해당 그룹과 실행 구간을 먼저 구분한다.

## 한 워크그룹 안에서 명령 경계 선점 확인

게스트에서 `panthor-streams --instruction`을 실행한다. CS1은 대기 준비를
알리고 `SYNC_WAIT32`에 들어간다. CS0이 대기를 해제하고 워크그룹 하나를
제출한다. 레인 16개는 각자 6,501개의 값을 16워드 간격으로 저장한다.
경쟁 큐는 16,385개의 결과를 모두 쓴 뒤 CS0의 두 번째 행과 마지막 행을
읽는다. 마지막으로 두 DRM fence가 신호 상태가 될 때까지 기다린다.
`panthor-streams --instruction --cross-group`은 같은 검사를 낮은 우선순위
그룹의 CS0과 중간 우선순위 그룹의 CS1 사이에서 수행한다.

- 같은 레인 `i`의 중간값은 `(16+i, 0xffffffff)`여야 한다. 두 값이 모두
  초기값이거나 이미 두 저장이 모두 끝났으면 실패한다.
- 완료값은 `(16+i, 104000+i)`다. 두 작업의 120,401개 출력과 그룹 상태,
  동기화 객체의 오류 워드까지 확인한다.
- 한 워크그룹의 실행 중에 다른 명령이 처리됐다는 증거다. 선점 지연과
  물리 GPU의 동시 실행 폭은 측정하지 않는다.

## AFBC 헤더와 픽셀 비교

게스트에서 Mesa의 디버그 옵션을 지정하지 않은 상태로 실행한다.

```sh
afbc-readback
afbc-readback --tiled
afbc-readback --rgb565
afbc-readback --rgb565 --tiled
afbc-readback --gradient
afbc-readback --gradient --tiled
```

각 시험은 GBM에 한 가지 16×16 AFBC modifier를 요청하고 실제로 받은 값과
오프셋을 검사한다. `--tiled`는 헤더의 타일 배치를 선택한다. CPU 접근
동기화 후 서로 다른 두 헤더를 관찰하고, 두 색의 경계와 나머지 픽셀을
`glReadPixels`로 확인한다. 동일한 색도 구현에 따라 다른 표현으로 인코딩할
수 있으므로 헤더의 바이트 일치만으로 결과를 판단하지 않는다.

`--gradient`는 ABGR8888의 첫 4×4 서브블록에 회색 계조를 그린다.
헤더의 길이 코드가 0(앞 블록 반복) 또는 1(압축하지 않은 데이터)이면
실패한다. `AFBC gradient bytes=`에 기록한 길이와 헤더 하위 6비트가
일치해야 하고, 16,384개 픽셀의 판독 결과도 일치해야 한다.

## 네 채널에서 15개 그룹 재배정 확인

[panthor-groups.c](panthor-groups.c)는 QVP의 Mali-TMEx MC4 코어 마스크
`0x1010101`을 사용한다. Apollo 루트에서 빌드한 뒤 위와 같은 M7 게스트로
실행 파일을 복사한다. 이 예시는 게스트의 glibc에 동적 링크한다.

```sh
out=build/qbox-apollo-qvp/tmex-probe
mkdir -p "$out"
aarch64-linux-gnu-gcc -s -Os -std=gnu11 -Wall -Wextra -Werror \
    -D__user= -Ihsoc-stack/components/primary_compute/linux/include/uapi/drm \
    qa-tests/tools/tmex/panthor-groups.c -o "$out/panthor-groups"
```

게스트에서는 다른 GPU 작업을 중지한 상태에서 실행한다.

```sh
grep panthor-aw-irq /proc/interrupts
timeout 90 ./panthor-groups
rc=$?
grep panthor-aw-irq /proc/interrupts
echo "GROUPS_RC=$rc"
```

한 VM에 그룹 15개를 차례로 만들고 마지막 제출이 끝날 때까지 모두 유지한다.
각 그룹의 단일 큐는 고유한 동기화 워드에 `SYNC_ADD32`로 1을 더한다.
각 DRM 펜스가 5초 안에 완료되고 해당 워드가 1, 오류 필드가 0이어야 한다.
그룹별 `PASS` 15건과 종료값 0, GIC 591 카운터 증가를 확인한다.
그룹 슬롯이 15개 미만이거나 CS 슬롯이 없으면 종료값은 77이다.
네 개의 물리 채널이 찬 뒤 다섯 번째 그룹부터 채널 교체가 필요하다.
`qbox.log`에 미구현 레지스터 접근이나 M7 오류가 없는지도 확인한다.
이 시험에서는 셰이더와 OpenCL 런타임을 사용하지 않는다.
