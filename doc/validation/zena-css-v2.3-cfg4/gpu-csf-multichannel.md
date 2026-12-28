# Apollo QVP의 CSF 4채널과 iterator 검증

2026-12-27 · [이전 단일 채널 결과](gpu-csf-compare.md) · [FVP 측정 방법](gpu-debug.md) · [후속 과제](gpu-debug-todo.md)

**Apollo QVP에서 입력이 다른 두 행렬 연산을 함께 제출해 두 번 모두 정확한 결과를 얻었다.** 같은 시험에서 Arm Cfg4 FVP와 QVP 모두 CSG 0~3을 CSHWIF 0~3에 배정했다. 두 모델의 이벤트 순서와 개수에는 차이가 있다. [실측 CSV 522건](gpu-csf-multichannel.csv)

## 동시 제출 시험

두 프로세스가 각자의 OpenCL 문맥에서 행렬 곱을 제출했다. 첫 행렬의 첫 원소만 바꿔 출력 버퍼가 섞이면 검출할 수 있게 했다. [변경 전 QVP](../../../build/qbox-apollo-qvp/tmex-multi-20261227/before/linux-uart.log)에서는 한 작업만 연산에 도달하고 다른 작업은 Panthor의 `job timeout`으로 끝났다. 이때 런처의 `PASS`는 로그인 성공을 뜻한다.

변경 후 양쪽에서 매번 첫 번째 결과는 `[[50,60],[114,140]]`, 두 번째 결과는 `[[48,56],[114,140]]`이었다. 두 프로세스 모두 종료 코드 0을 반환했다. 다음 수치는 게스트가 기록한 Panthor 이벤트다. IRQ 열은 GIC 591에 연결된 Linux IRQ의 CPU별 카운터 합계다.

| 모델과 회차 | Linux IRQ | CSG / CS / CSHWIF 상태 변경 | 사용자 도어벨 | iterator 획득 / 반납 / 상태 변경 | 전체 |
|---|---|---|---:|---|---:|
| FVP 1 | 45번 8 → 50 | 20 / 22 / 26 | 2 | 6 / 6 / 32 | 114 |
| FVP 2 | 45번 50 → 87 | 20 / 22 / 26 | 2 | 6 / 6 / 32 | 114 |
| QVP 1 | 41번 24 → 48 | 20 / 22 / 26 | 2 | 6 / 6 / 26 | 108 |
| QVP 2 | 41번 48 → 70 | 20 / 24 / 28 | 2 | 9 / 9 / 43 | 135 |

각 회차의 첫 이벤트를 1로 센다. FVP 2회차와 QVP 두 회차에서는 CSG 2·3의 도어벨이 25·28번째에 모두 기록되고 32번째에 첫 iterator를 획득했다. 따라서 두 그룹이 동시에 대기하는 구간이 있었다. FVP 1회차의 두 번째 도어벨은 첫 획득 뒤에 도착했다. 모든 회차에서 각 iterator의 반납 후에 다음 획득이 발생했다.

QVP 2회차에는 CSG 2가 세 iterator를 반납하고 다시 획득했다. 해당 회차의 `REQ_RESOURCE` 트랩과 `RUN_COMPUTE`는 각각 두 건이며 AS1과 AS2에서 한 번씩 연산했다. 연산 횟수와 자원 배정 횟수를 구분해야 한다. 이후 [재획득과 시간 동기화 시험](gpu-csf-iterator.md)에서 연산 후 대기 중인 SYNC 트랩을 처리하기 위해 재획득한 사례를 확인했다.

## 단일 작업 비교

`opencl-helloworld` 결과는 모두 `1234`다. [기존 QVP](gpu-csf-qvp-events.csv)는 4종 33건, 이번 QVP는 7종 51건, [FVP 기준](gpu-csf-events.csv)은 7종 59건이었다. 시간과 사이클 필드를 제외하면 이번 QVP와 FVP의 첫 29건이 순서와 값까지 일치한다. 30번째에 QVP는 CSG 0의 상태 변경, FVP는 CSG 1의 type 0 iterator 상태 변경을 기록했다. 획득과 반납은 양쪽 모두 3건씩이다. FVP의 type 1·2에서 보인 추가 상태 전이가 이번 QVP 단일 작업에서는 발생하지 않아 상태 변경이 20건과 12건으로 갈렸다.

## M7이 채널과 iterator를 관리하는 방법

- [채널 모델](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_channel.h)은 CSHWIF마다 링 포인터, 당시 레지스터 96개, 트랩 원인과 마스크를 따로 보관했다. [PanVK 적용 후](gpu-qvp-demos.md) 레지스터는 128개다. 제어 뱅크는 `0x40034000`부터 0x200 간격, 레지스터 뱅크는 `0x40038000`부터 0x400 간격이다. 시험 당시 공유 scoreboard 슬롯은 8개였다. 이후 [그룹 교체 시험](gpu-csf-regression.md#그룹-교체)에서 16개로 늘렸다. IRQ 3은 다른 채널에서 사용 중인 슬롯을 제외하고 보고한다.
- [명령 처리기](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_scheduler.h)는 Mesa의 `REQ_RESOURCE 0x220000000000000f`를 만나면 실행 위치와 레지스터를 저장하고 채널 IRQ 18~21로 M7을 호출한다. M7이 자원을 배정하면서 먼저 쓰는 `0x41000000`에서 재개하면 뒤따르는 SYNC 이벤트를 잃는다. 이제 트랩 원인과 이벤트를 모두 확인한 뒤 재개한다.
- [M7 격리 시험](../../../build/qbox-apollo-qvp/tmex-multi-20261227/irq.out)에서 IRQ 12·14·16에 대해 각각 `0x400310dc`, `0x400320dc`, `0x400330dc`를 읽었다. [Lua 배선](../../../hsoc-stack/tools/qbox-platform/platforms/apollo/apollo-tmex-csf.lua)과 [SystemC 모델](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_am.h)에 이 대응을 반영했다. 펌웨어는 시작 완료를 폴링하고 저장·정지 완료는 마스크된 IRQ로 확인한다. 이때는 세 번째 뱅크의 바인딩으로 연산을 허용했다. 이후 [자원 마스크 분리 시험](gpu-csf-regression.md)으로 연산 뱅크가 첫 번째임을 확인하고 수정했다.
- [AM 인계](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_aw.h) 시 그룹 모드에서 M7이 게시한 버전을 유지한다. 두 플랫폼의 Panthor 모두 `v2.2.0.0`과 Instrumentation `0x71`을 보고했다. Features는 FVP `0x50`, QVP `0x40`이다.

레지스터 의미는 해당 arch15.14 펌웨어의 접근 순서에서 추정했다. 이 측정 당시 QVP는 그룹마다 stream 0을 지원했고 한 worker가 연산을 순차 처리했다. 명령 경계에서 저장할 부분 연산이 없으므로 저장 상태는 비어 있다. 실제 셰이더의 병렬 실행, 연산 도중 선점, 전력·시간 특성, 보호 큐, `SYNC_WAIT`는 당시 검증 범위 밖이었다. 이후 [다중 스트림과 선점 시험](gpu-csf-regression.md)을 추가했다.

## 재현 조건

FVP는 Arm v2.3의 RD-Aspen Cfg4 11.32.5에서 AP 4코어, `vc.gpu.mode=fast`, `vc.gpu.turbo_threads=0`으로 부팅했다. Apollo QVP는 기존 Panthor CTS Product 이미지와 새로 빌드한 `qbox-apollo-qvp-native`로 [Linux 단독 실행](gpu-csf-compare.md#qvp-재현)을 사용했다. `--csf-firmware FILE --csf-groups`를 함께 지정했다. QVP의 RSE와 SI는 모의 처리된다. 두 게스트에서 확인한 `mali_csffw.bin` SHA-256은 `1a2b8525aff63d8cc9fde4fd51eac26b2011491b8a2d9a8b111c41b6ec76ae48`이다.

[tracefs 7종 수집 절차](gpu-debug.md#게스트에서-재현)의 `opencl-helloworld` 자리에 다음을 넣고 두 차례 실행한다.

```sh
matrix() {
    opencl-matrix-multiply -row_a 2 -row_b 4 -col_a 4 -col_b 2 \
        -mat_a "$1,2,3,4,5,6,7,8" -mat_b 1,2,3,4,5,6,7,8
}
out=$(mktemp -d)
matrix 1 >"$out/a" 2>&1 & a=$!
matrix -1 >"$out/b" 2>&1 & b=$!
ra=0
rb=0
wait "$a" || ra=$?
wait "$b" || rb=$?
cat "$out/a" "$out/b"
printf 'RC_MATRIX=%s,%s\n' "$ra" "$rb"
rm "$out/a" "$out/b"
rmdir "$out"
```


## 검사와 실행 근거

- [Yocto 빌드](../../../build/qbox-apollo-qvp/tmex-multi-20261227/provider.log)와 [플랫폼 CTest](../../../build/qbox-apollo-qvp/tmex-multi-20261227/check.log) 81/81 통과. 첫 실행에서 기존 단일 포트를 조회한 Lua 검사가 실패해 7개 IRQ 연결을 검증하도록 수정했다. QBox core 테스트는 이 빌드 설정에서 비활성화돼 있다.
- [런처와 QA 단위 검사](../../../build/qbox-apollo-qvp/tmex-multi-20261227/pytest.log) 83/83 통과. [주소·IRQ 매핑 검사](../../../build/qbox-apollo-qvp/tmex-multi-20261227/map.json) 98개 통과.
- [FVP UART](../../../build/qbox-apollo-qvp/tmex-multi-20261227/fast/console.log), [RSE 종료](../../../build/qbox-apollo-qvp/tmex-multi-20261227/fast/runfvp_log_smd.rse_pl011_uart.txt), [FVP 실행 상태](../../../build/qbox-apollo-qvp/tmex-multi-20261227/fast/rc), [원본 입력 해시 검사](../../../build/qbox-apollo-qvp/tmex-multi-20261227/originals.check).
- [QVP에 로드된 모듈](../../../build/qbox-apollo-qvp/tmex-multi-20261227/module-maps.log), [M7과 채널](../../../build/qbox-apollo-qvp/tmex-multi-20261227/final/qbox.log), [Linux UART](../../../build/qbox-apollo-qvp/tmex-multi-20261227/final/linux-uart.log), [종료 상태](../../../build/qbox-apollo-qvp/tmex-multi-20261227/final/result.json), [결과 대조](../../../build/qbox-apollo-qvp/tmex-multi-20261227/verify.log).
- 별도 게스트 두 대에서 [test_tmex_native_panthor](../../../qa-tests/tests/ap/devices/test_tmex_gpu_control.py#L178)를 UART 실행기에 연결해 호출했다. Hello, 벡터 검산, 서로 다른 행렬 두 건을 순차 실행했다. [M7 그룹 모드](../../../build/qbox-apollo-qvp/tmex-multi-20261227/qa.probe)는 IRQ 8 → 67, [기본 C++ 모드](../../../build/qbox-apollo-qvp/tmex-multi-20261227/default.probe)는 9 → 39로 모두 통과했다. 전체 OpenCL CTS는 이번에 실행하지 않았다.
