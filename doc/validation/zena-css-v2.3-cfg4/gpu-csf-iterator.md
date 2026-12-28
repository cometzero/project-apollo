# QVP의 iterator 재획득과 시간 동기화

2026-12-27에 Apollo QVP의 AP 4코어와 Linux 6.18.24를 사용했다. [4채널 시험](gpu-csf-multichannel.md)의 Panthor CTS 이미지, arch15.14 펌웨어와 행렬 입력을 유지했다. QVP는 `run_qbox_linux.sh --headless --copy-disk --csf-firmware "$fw" --csf-groups`로 실행했다. RSE와 SI는 모의 처리된다. FVP 수치는 기존 [Cfg4 11.32.5의 59개 이벤트](gpu-csf-events.csv)를 사용했다.

## 후반부 지연

[realtimelimiter](../../../hsoc-stack/tools/qbox/systemc-components/realtimelimiter/include/realtimelimiter.h)는 SystemC가 호스트 시각을 앞설 때 실행을 제한한다. 이전 코드는 두 번 연속 같은 시뮬레이션 시각을 읽을 때마다 호스트 검사 주기 `RTquantum_ms`에 100 ms를 더했다. 일시적으로 긴 작업 한 번이 이후 실행에 계속 영향을 줄 수 있었다. 이제 설정한 주기를 유지하며 소수 밀리초도 보존한다. `SCTimeout_ms`로 설정한 지연 감시는 유지했다.

[단위 시험](../../../hsoc-stack/tools/qbox/tests/sync/unit_tests/realtimelimiter_test.cc)은 SystemC 시각을 1 ns로 두고 1 ms 주기의 스레드를 30 ms 동안 실행한다. [이전 코드](../../../build/qbox-apollo-qvp/tmex-iter-20261227/original/test.log)는 종료 후 주기가 201 ms여서 실패했고 [수정 코드](../../../build/qbox-apollo-qvp/tmex-iter-20261227/current/test.log)는 1 ms를 유지했다.

### 도어벨부터 마지막 iterator 반납까지

한 번 부팅한 뒤 Hello, 행렬 두 건의 동시 제출 4회, Hello 순서로 실행했다. 각 행은 두 행렬 중 첫 `cs_user_db`부터 마지막 `cs_release_iter`까지의 차이다. [M7이 읽은 SystemC 시각](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_csf_mcu/include/tmex_csf_mcu.h#L141)을 ms로 환산했다. 이 구간은 제출과 스케줄링을 포함한다. 호스트 부팅 시간이나 하드웨어의 셰이더 속도를 측정하지 않았다.

| 회차 | 수정 전 ms | 최종 ms | 최종 획득 / 반납 | 최종 Panthor IRQ 누계 |
|---|---:|---:|---|---|
| 1 | 1269.205 | 745.915 | 6 / 6 | 26 → 49 |
| 2 | 1076.587 | 1001.749 | 6 / 6 | 49 → 70 |
| 3 | 8173.358 | 1005.639 | 6 / 6 | 71 → 93 |
| 4 | 8822.797 | 1120.021 | 6 / 6 | 94 → 115 |

[회차별 측정 CSV](gpu-csf-iterator.csv)에서 `base`는 기존 모듈에 레지스터 출력을 추가한 진단 실행이다. `fixed1`과 `fixed100`은 자동 증가를 제거하고 호스트 주기를 각각 1 ms, 0.1 ms로 둔 진단 실행이다. `final`은 최종 Yocto 모듈과 기본 10 ms 설정을 사용했다. SystemC의 전역 quantum은 이 네 실행 모두 10 ms다. 로그 출력과 호스트 부하가 다르므로 절대 성능 비교에는 사용할 수 없다. 전역 quantum 변경과 별도 동기화 정책을 시험하다 중단한 세 세션은 집계에서 제외했다.

[최종 실행](../../../build/qbox-apollo-qvp/tmex-iter-20261227/final.check)에서 IRQ가 각 측정 구간마다 증가했다. 채널 4개, 이벤트 7종, iterator별 획득·반납 순서와 종료 상태를 검사했다. 행렬은 매번 `50,60,114,140`과 `48,56,114,140`을 반환했다. 앞뒤 Hello가 각각 `1234`를 반환해 총 10개 제출과 10개 `RUN_COMPUTE`가 일치했다. Hello의 이벤트는 전후 모두 51개였다. FVP의 type 1·2에 나타난 추가 저장·복구 전이는 여전히 재현되지 않았다.

## 같은 iterator를 두 번 얻은 이유

[레지스터 추적](../../../build/qbox-apollo-qvp/tmex-iter-20261227/empty/qbox.log#L1494)과 [게스트 이벤트](../../../build/qbox-apollo-qvp/tmex-iter-20261227/empty/dual.csv)를 대조했다. 다음은 재획득이 발생한 한 사례다.

1. CSG 2에서 AS2의 `RUN_COMPUTE`를 실행한 후 IRQ 20에 `SYNC_ADD` 트랩 `0x33005c5e00000001`이 남았다.
2. M7이 채널 3의 `REQ_RESOURCE`를 먼저 읽었다. 채널 2에 park 명령 4를 쓰고 세 바인딩을 해제한 뒤 iterator 저장 명령 6을 썼다.
3. M7이 채널 2의 바인딩 세 개를 복구했다. [재개 후 읽은 값](../../../build/qbox-apollo-qvp/tmex-iter-20261227/empty/qbox.log#L1741)은 대기 중인 SYNC 트랩이었다. 이후 AS0 동기화 객체가 갱신됐다.
4. 획득과 반납은 각각 9건이었다. 두 작업에서 실제 연산은 AS1과 AS2 각 1건이었다. 재획득을 강제로 억제하면 펌웨어의 동기화 처리에 영향을 줄 수 있다.

이 사례는 [후속 시험](gpu-csf-regression.md)에서 Tiler로 식별된 뱅크의 반납 시점에 대한 상태 비트 가설을 시험한 임시 모듈에서 관측했다. 기존 빌드에서 관측한 모든 재획득의 원인이 같다고 단정할 수 없다. `0x330d0`의 비트 1과 비트 8을 각각 가정한 [첫 시험](../../../build/qbox-apollo-qvp/tmex-iter-20261227/empty.check)과 [두 번째 시험](../../../build/qbox-apollo-qvp/tmex-iter-20261227/idle.check) 모두 Hello에서 여전히 51건을 기록했다. 최종 모델에는 이 비트를 임의로 설정하는 동작을 넣지 않았다.

[채널 모델](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_channel.h)은 한 뱅크의 동시 바인딩을 거절한다. 채널 저장·초기화 시 해당 채널의 바인딩을 지우고, iterator 저장·정지 시 해당 뱅크의 바인딩을 지운다. 반납 후 재획득은 허용한다.

## FP16

### CTS 52에서 정수로 변환하기 전의 손실

Mesa 26.2.0-devel `3aae7f5923`의 `src/panfrost/compiler/kraid/isa-v15.xml`에서 `FADD.f32`와 `FMA.f32`의 목적지 폭은 `dest_width_narrow`다. h0와 h1은 각각 하위와 상위 16비트다. [첫 명령 추적](../../../build/qbox-apollo-qvp/tmex-iter-20261227/spv2/qbox.log#L23)에서 `FROUND.f32` 바로 뒤에 `0x00b200100000c080`이 나왔다. `FADD.f32`로 음의 0을 더하면서 h0에 반정밀도 결과를 쓰는 명령이다.

기존 [셰이더 처리기](../../../hsoc-stack/tools/qbox-platform/systemc-components/tmex_am/include/tmex_shader.h)는 FP32 결과 `0x44c7e000`을 레지스터 전체에 썼다. 뒤의 `F16_TO_F32`는 하위 `0xe000`을 읽어 −512로 변환했다. 1599를 FP16으로 저장하면 `0x663f`다. 수정한 모델은 h0·h1을 지정한 경우 해당 절반만 변환해 쓰고 나머지 절반을 보존한다. RTZ 경로에서는 이 명령을 거치지 않았다.

| SPIR-V 시험 | 수정 전 첫 입력 비트 | 기대값 | 수정 전 결과 | 수정 후 |
|---|---|---:|---:|---|
| RTE | `0x663f` | 1599 | −512 | PASS |
| RTZ | `0xecea` | −5032 | −5032 | PASS |
| RTP | `0x6e93` | 6732 | 512 | PASS |
| RTN | `0xefe0` | −8064 | 0 | PASS |

[대조군 입력 해시와 오답](../../../build/qbox-apollo-qvp/tmex-iter-20261227/spv2/spirv.txt)과 [수정 모듈 결과](../../../build/qbox-apollo-qvp/tmex-iter-20261227/trial.probe#L167)는 같은 WIC의 개인 복사본과 초기 seed 0을 사용했다. 각 모드에서 원본 OpenCL CTS 2025.04.14의 `test_conformance/spirv_new/test_decorate.cpp`가 생성한 65,536개 입력을 비교한다. 최초 진단에서 실행 디렉터리를 기준으로 잘못 지정한 `spirv_bin`은 [파일 로드 실패](../../../build/qbox-apollo-qvp/tmex-iter-20261227/spv/spirv.txt)로 분류했다. 실제 경로는 `/usr/bin/opencl_test_conformance/spirv_new/spirv_bin`이다.

### CTS 43에서 FP16 비정규수 보존

[이전 출력](../../../build/qbox-apollo-qvp/tmex-cts-62/groups/43/log#L32)에서 정렬 여부와 관계없이 `0x0001`이 0으로 바뀌었다. Mesa의 `src/gallium/drivers/panfrost/pan_cmdstream.c`에 있는 `panfrost_ftz_mode()`와 `src/panfrost/genxml/v15.xml`에 따라 Shader Program의 18~17번 비트를 구분했다.

| 값 | 모드 | FP32 비정규수 | FP16 비정규수 |
|---|---|---|---|
| 0 | Preserve | 보존 | 보존 |
| 1 | DX11 | 부호를 유지한 0 | 보존 |
| 2 | Always | 부호를 유지한 0 | 부호를 유지한 0 |
| 3 | Abrupt | 미지원 | 미지원 |

[명령 단위 검사](../../../hsoc-stack/tools/qbox-platform/tests/components/tmex_am/tmex_float_tests.h)에서 `0x0001`과 `0x8001`이 DX11 모드에서 각각 FP32 `0x33800000`과 `0xb3800000`으로 변환됐다. Always에서 음의 0과 최소 정상값 보존을 확인했다. [게스트 선행 시험](../../../build/qbox-apollo-qvp/tmex-iter-20261227/half/half.txt)은 `vload_half`와 `vloada_half` 모두 통과했다.

게스트에서 아래 명령으로 두 묶음을 선택할 수 있다.

```sh
export RUSTICL_ENABLE=panthor
. /etc/profile.d/opencl_rusticl_config.sh
cd /usr/bin/opencl_test_conformance
half/test_half vload_half vloada_half CL_DEVICE_TYPE_GPU
spirv_new/test_spirv_new --spirv-binaries-path spirv_new/spirv_bin \
    decorate_fp_rounding_mode_rte_half_short decorate_fp_rounding_mode_rtz_half_short \
    decorate_fp_rounding_mode_rtp_half_short decorate_fp_rounding_mode_rtn_half_short CL_DEVICE_TYPE_GPU
```

## 최종 검증

[Yocto 빌드](../../../build/qbox-apollo-qvp/tmex-iter-20261227/provider-final.log)에서 기존 Panthor CTS Product 이미지에 사용할 `qbox-apollo-qvp-native`를 다시 빌드했다. sstate 미러와 로컬 해시 서버를 함께 쓰는 경고 1건이 있었다. 게스트 이미지와 펌웨어는 바꾸지 않았다. [로드 경로](../../../build/qbox-apollo-qvp/tmex-iter-20261227/module-maps.log)와 [모듈 해시](../../../build/qbox-apollo-qvp/tmex-iter-20261227/native-sha256.txt)를 보존했다. 네 실행 모두 게스트의 `mali_csffw.bin` SHA-256은 `1a2b8525aff63d8cc9fde4fd51eac26b2011491b8a2d9a8b111c41b6ec76ae48`였다.

[게스트 시험 함수](../../../qa-tests/tests/ap/devices/test_tmex_gpu_control.py)를 Linux 단독 부팅의 UART 실행기에 연결해 호출했다. 데모는 Hello, 벡터 검산과 서로 다른 두 행렬이다. CTS는 [선택 절차](../../../qa-tests/PORTING-v2.3.md#qvp-panthor에서-khronos-opencl-cts-실행)의 `half-loads`와 `spirv_new-half-short`로 재현할 수 있다. 장치명, 종료 코드와 개별 JSON 결과를 대조했다.

| 스케줄러 | 실행 | 결과 | 근거 |
|---|---|---|---|
| M7 그룹 | Hello 2회, 두 행렬 동시 제출 4회 | 10/10, 획득·반납 각 30건 | [검사 결과](../../../build/qbox-apollo-qvp/tmex-iter-20261227/final.check) |
| M7 그룹 | 데모 4건, 반올림 4건 | 8/8, 데모 IRQ 8 → 64 | [UART 결과](../../../build/qbox-apollo-qvp/tmex-iter-20261227/qa.probe) |
| M7 그룹 | 정렬·비정렬 half 로드 2건 | 2/2, `RUN_COMPUTE` 44건 | [UART 결과](../../../build/qbox-apollo-qvp/tmex-iter-20261227/m7half.probe) |
| 기본 C++ | 데모 4건, 반올림 4건, half 로드 2건 | 10/10, 데모 IRQ 8 → 40 | [UART 결과](../../../build/qbox-apollo-qvp/tmex-iter-20261227/default.probe) |

- [종료·오류 검사](../../../build/qbox-apollo-qvp/tmex-iter-20261227/audit.log)에서 네 게스트가 모두 `POWERED_OFF`로 종료했다. QBox의 미구현 접근과 HardFault, Linux의 FW ping 및 작업 시간 초과는 관측되지 않았다. 셰이더 worker는 여전히 한 번에 한 작업을 처리한다.
- [CTest](../../../build/qbox-apollo-qvp/tmex-iter-20261227/check.log)에서 플랫폼 81/81, QBox core `sync/unit_tests` 4/4가 통과했다. [TMEx 단독 검사](../../../build/qbox-apollo-qvp/tmex-iter-20261227/quick.log)의 79개는 플랫폼 검사에 포함되는 내부 사례다. [런처·QA 단위 검사](../../../build/qbox-apollo-qvp/tmex-iter-20261227/pytest.log)는 85/85, [주소·IRQ 매핑 검사](../../../build/qbox-apollo-qvp/tmex-iter-20261227/map.json)는 98/98을 통과했다.
- 이번에 FVP를 다시 부팅하지 않았다. 해당 [vanilla Cfg4 이미지의 manifest](/srv/arm/arm-auto-solutions/build-cfg4/tmp/deploy/images/fvp-rd-aspen/aas-image-fvp-rd-aspen.manifest)에는 `opencl-demos`가 포함되고 `opencl-cts`는 없다. 여섯 시험의 QVP 결과만으로 CTS 43·52 전체나 OpenCL 적합성을 판정하지 않는다. [후속 과제](gpu-debug-todo.md)에 FVP 비교와 Mesa `char8` 컴파일 오류를 남겼다.
