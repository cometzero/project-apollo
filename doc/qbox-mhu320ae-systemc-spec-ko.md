# QBox MHU-320AE SystemC Component Spec

작성일: 2026-06-09
갱신일: 2026-12-29

상태: doorbell 기반 구현·부팅 검증 완료. 2026-10-23 FCE/AE 확장의
구현 및 실행 결과는 [AE 검증 기록](qbox-ae-gic720-mhu320-validation-ko.md) 참조.

관련 문서:

- `doc/qbox-mhu320ae-systemc-design-ko.md`
- `doc/qbox-mhu320ae-systemc-plan-ko.md`
- `doc/qbox-mhu320ae-systemc-tasks-ko.md`
- `doc/apollo-fvp-hardware-analysis-ko.md`
- `doc/apollo-qbox-hardware-ko.md`
- `doc/arm_zena_css_dev_guide/08-fixed-virtual-platform.md`
- `doc/arm_zena_css_dev_guide/09-programmers-model-for-zena-css.md`
- `doc/arm-zena-css-hardware-blocks.md`

## 목표

Arm Zena CSS FVP에서 Safety Island와 system management 통신에 사용되는
Arm MHU-320AE Message Handling Unit을 QBox SystemC/TLM component로 모델링한다.
목표는 Linux/Zephyr/TF-M/SCP-firmware가 보는 `arm,mhuv3` programming model,
PBX/MBX doorbell 상태, combined interrupt, SCMI shared-memory transport,
PFDI monitor, AP-SI/RSE doorbell bridge를 QEMU 없이 SystemC component에서
제공하는 것이다.

## 완료 목표

이번 구현의 완료 지점은 다음이며 2026-06-09 기준 모두 만족했다.

- Lua-visible component `mhu320ae`가 `hsoc-stack/tools/qbox-platform/systemc-components/mhu320ae/`
  아래에 생성되고 dynamic module로 빌드된다.
- 기존 MHUv3 compatibility path에 있던 reusable PBX/MBX register frame behavior와
  Apollo/RD-Aspen boot에 필요한 service hooks가 `mhu320ae`로 이동된다.
- AP SCMI MHU, RSE/AP secure doorbell, RSE/SI SCMI, AP/SI CL1 HIPC, CL1 PFDI
  경로의 default module type이 `mhu320ae`로 전환된다.
- Component test가 MHU-320AE 이름으로 존재하고 PBX/MBX register, interrupt,
  SCMI, reset, PFDI, doorbell bridge, RPMsg name-service path를 검증한다.
- Apollo full-system QBox boot에서 RSE, Safety Island CL0/CL1, TF-A,
  U-Boot, Linux login, post-login probe가 통과한다.

## 기준 IP와 근거

Zena CSS 개발 가이드는 FVP가 Safety Island에 Arm MHU-320AE Message Handling
Unit을 포함한다고 명시한다. Linux와 Zephyr에서 보이는 device-tree compatible은
`arm,mhuv3`이다. 따라서 QBox component 이름은 제품 IP 기준의 `mhu320ae`로
두고, programming model은 MHUv3-compatible PBX/MBX frame으로 노출한다.

## Cfg2 CMU1/CMU2

v2.3의 Cfg2는 CMU1(AP↔CL0 비보안 SCMI)과 CMU2(AP↔CL1 HIPC)의 양방향에서
`support_sender_tze`와 `support_receiver_tze`를 켠다. QVP의 해당 8개 끝점은
`cfg2_ns`를 사용한다. 기존 ATU 시작 주소와 크기는 유지하며 첫 64 KiB를
SSC/RSC로 사용한다. Linux와 Zephyr는 PBX/MBX를 직접 가리키고 SCP는 기존
BLK_ID 탐색을 통해 CL0의 `0x38010000`과 `0x38050000`을 찾는다.

아래의 크기는 DT의 reg 값이다. AP 송신은 CL1 수신과 연결된다.

| Path | Frame | Address | Size | IRQ |
| --- | --- | --- | --- | --- |
| AP SCMI TX | PBX | `0x40030000` | `0x30000` | SPI 112 |
| AP SCMI RX | MBX | `0x40060000` | `0x30000` | SPI 113 |
| AP-SI CL1 HIPC TX | PBX | `0x400c0000` AP view, `0x39050000` CL1 RX | `0x30000` | SPI 120 / CL1 SPI 41 |
| AP-SI CL1 HIPC RX | MBX | `0x400f0000` AP view, `0x39010000` CL1 TX | `0x30000` | SPI 121 / CL1 SPI 40 |
| CL1 PFDI monitor | PBX | `0x39200000` | `0x20000` | CL1 SPI 50 |
| RSE local CMU MHU2 | PBX/MBX | `0x501a0000`-class secure PPC view | `0x10000` each | TF-M IRQ 44/45 |

### AP에서 읽은 Cfg2 레지스터

Apollo FVP 11.32.5의 U-Boot에서 `md.l`로 CMU1과 CMU2의 데이터 프레임을
읽었다. 두 경로의 값은 동일하다. QVP도 이 값을 사용한다.

| offset | 레지스터 | PBX | MBX |
|---|---|---|---|
| 0x000 | BLK_ID | 0 | 1 |
| 0x010 | FEAT_SPT0 | 0x1111 | 0x101 |
| 0x014 | FEAT_SPT1 | 1 | 1 |
| 0x020 | DBCH_CFG0 | 0x1f | 0x1f |
| 0x030 | FFCH_CFG0 | 0x40401 | 0x40401 |
| 0x040 | FCH_CFG0 | 0x04000000 | 0x04000000 |
| 0xfc8 | IIDR | 0x2000 | 0x2000 |
| 0xfcc | AIDR | 0x20 | 0x20 |

FVP의 PBX와 MBX가 보고하는 FE/TZE 비트는 비대칭이다. PBX FIFO의
초기 여유 공간은 4바이트, 두 번째 채널은 0으로 관찰했다. QVP는 단일 32비트
전송, peek/pop, RA_EN, ACK와 combined IRQ를 지원한다. 전체 FIFO 전송 모드,
임계치·오류 복구 및 실제 전력 전환 타이밍은 검증 범위 밖이다.

비보안 AP에서 SSC/RSC를 직접 읽지 않는다. FVP는 이 접근을 거부한다.
QBox는 보안 속성이 명시된 비보안 요청을 거부하며, 속성이 없는 SI 요청은
식별 레지스터를 읽을 수 있다. SG 변경은 Secure 요청만 허용한다. 이는
RME나 전체 시스템의 보안 격리 검증을 의미하지 않는다.

### 2026-12-29 검증

- FVP Cfg2 11.32.5 U-Boot의 `md.l`과 QVP 전체 부팅 후 Linux의 정렬된
  32비트 MMIO 읽기를 비교했다. CMU1/CMU2의 PBX/MBX에서 위 8개 값이
  각각 일치했다(32/32). FVP 비보안 SSC 접근은 모델이 거부했다.
- 두 플랫폼 모두 Linux에서 SCMI v2.0을 협상했고 CL1을 attach하여
  `ethsi1`을 생성했다. SCMI 송신은 폴링하며, 수신과 CL1 송수신은
  GIC INTID 145, 152, 153에서 실제 인터럽트가 발생했다.
- QVP 제품 이미지에서 HIPC 양방향 ping(각 10/10), CPU 주파수 변경·복구,
  텔레메트리 검색·목록·샘플 읽기·종료를 검증했다. 두 번의 부팅에서
  `qa-tests` 4건씩 통과했다. 공통 MHU 검사 1건을 제외하면 총 7종이다.
- FIFO 전송과 MHU Fast Channel은 SystemC 단위 시험 범위다. Linux 단독 부팅의
  SI 대체 모델은 HIPC doorbell 및 RPMsg 경로만 제공한다.

원시 로그와 결과는 `build/qbox-apollo-qvp/mailbox-20261229/`의
`ub-2.log`, `ub-readonly.stdout`, `fvp-linux.log`, `comparison.json`,
`full/report.html`, `verify/report.html`에 있다. FVP 콘솔은 직접 수집했고
자동 실행기의 결과는 실패로 남아 있다.

### Cfg2 단일 구성으로 변경한 후 재검증

두 보드의 SCP와 펌웨어 이미지를 다시 빌드했다. FVP 11.32.5에서 U-Boot까지
실행했을 때 CMU0·1·3·7·9의 미지원 그룹 IRQ 레지스터 쓰기 경고가
5건에서 0건으로 줄었다. FVP U-Boot와 QVP Linux에서 다시 읽은 값도
32개 모두 일치했다. QVP 전체 부팅에서 INTID 145·152·153의 누적 횟수는
각각 69·202·45였다. 이 값은 한 번의 관측값이며 합격 기준은 0보다 큰 값이다.

위 증거 디렉터리의 `cfg2-only/`에 `ub/stdout`, `fvp-current.log`,
`comparison-current.json`, `qvp-irqs.log`를 보관했다. QVP Linux 단독
부팅은 `direct/result.json`에서 로그인까지 확인했다. 이 경로는 SCP를
대체하므로 실제 펌웨어 연동 검증은 전체 부팅 결과를 기준으로 한다.

`cfg2-only/full/report.html`에서는 7건 중 6건이 통과했다. 전체 샘플을
읽은 직후 `stlm tlm_0 get de_id=1`이 `EINVAL`을 반환했다. 같은 이미지로
재부팅한 `cfg2-only/recheck/full/report.html`에서는 HIPC 2건, 메일박스 1건,
텔레메트리 3건, CPU 주파수 변경·복구 1건이 모두 통과했다. 재실행 중
`scmi_tlm_access` 추적에서 오류가 재현되지 않아 첫 실패 원인은 미확정이다.
QBox CTest 81건, SCP MHU3 45건과 텔레메트리 관련 단위 시험 201건도 통과했다.

## 범위

- MHUv3 PBX/MBX register window, channel decode, feature/ID registers.
- Configurable channel count. Apollo CL1 uses 32 channels; generic AP/RSE paths
  keep the previous 128-channel default unless platform data overrides it.
- PBX `DBCW_SET`, `DBCW_INT_ST`, `DBCW_INT_CLR`, `DBCW_INT_EN`, `DBCW_CTRL`
  behavior.
- MBX `DBCW_ST`, masked status, clear, mask set/clear, combined interrupt
  behavior.
- Combined DBCH interrupt status words and SystemC signal output.
- Pair-isolated PBX to MBX routing by `pair`.
- SCMI Base, Power Domain, System Power, and PFDI monitor protocol responses
  used by the existing Apollo/RD-Aspen firmware stack.
- AP/SI CL1 doorbell bridge behavior needed for HIPC resource table seeding,
  RPMsg name-service injection, and synthetic TX completion.
- Trace hooks and log files compatible with existing `mhuv3-trace.log` tools.
- 2026-10-23 확장: configurable 32/64-bit fast channel, 그룹별 IRQ,
  read-clear 및 latest-value 의미, pair/reset 격리.
- 선택적 SRAS/RRAS error record, CE/UC insertion 및 W1C acknowledge.
- 별도 `zena_device_fmu` MHU profile의 보호 메커니즘 설정, injection,
  criticality, parent FMU 전파 및 lock/key 규약.
- SCP MHU3 드라이버의 그룹 IRQ 지원 여부 확인 및 doorbell 초기화.

## 비범위

- Full MHU-320AE TRM parity for every optional register and safety/RAS feature.
- Linux/Zephyr/TF-M의 새 FCE API.
- Modeling analog timing or interconnect arbitration delay.

## 기능 요구사항

### FR1. SystemC/TLM component

`mhu320ae`는 pure SystemC/TLM dynamic module로 빌드되어야 한다. Lua platform은
`moduletype = "mhu320ae"`로 component를 생성한다.

### FR2. MHUv3-compatible register identity

Linux `arm-mhuv3-mailbox`와 Zephyr `arm,mhuv3` driver가 사용하는 ID,
feature, DBCH config, PBX/MBX doorbell register 동작을 제공해야 한다.

### FR3. Pair-isolated doorbell routing

동일한 `pair` 값을 가진 PBX/MBX만 서로 신호를 전달한다. 이름이 있는 pair가
없으면 global fallback을 사용하지 않는다.

### FR4. SCMI and PFDI transport

SCMI shared-memory request를 channel range에 따라 decode하고 Base, Power
Domain, System Power, PFDI monitor response를 작성한다. Response 후 configured
ACK bit를 paired MBX에 signal한다.

### FR5. Runtime observability

Trace file은 기존 `mhuv3-trace.log` 소비 도구와 호환되어야 한다. Component
이름은 `mhu320ae`여도 event token은 `mhu_trace`를 유지할 수 있다.

### FR6. Fast Channel Extension

PBX payload write는 같은 pair의 MBX payload와 pending bit를 갱신한다.
미수신 payload를 덮어쓰면 최신 값 하나를 유지한다. MBX payload read는
해당 채널의 pending을 지우며 그룹/combined IRQ도 갱신한다. 64-bit 채널은
정렬된 64-bit 및 두 번의 32-bit 접근을 지원한다. Cfg2 CMU1/2는 32-bit 채널 하나를 폴링한다.
Cfg2에서는 채널 0만 제공하며 채널 32를 사용하던 SI0 진단을 제외했다.
SCP는 `MBX_FCH_CFG0.FCGI_SPT`가 0이면 `MBX_FCH_CTRL`과
`MBX_FCG_INT_EN`에 접근하지 않는다. SCMI 성능 제어는 별도의
`fch-polled` 모듈로 공유 메모리를 폴링한다.

### FR7. Functional safety programming model

RAS를 켠 endpoint는 기능과 record 수를 광고하고 CE count, overflow,
W1C 및 error summary를 일관되게 제공한다. RAM ERRINS는 payload를
훼손하지 않는 소프트웨어 진단이며 물리 ECC 검출 또는 FMU hardware event와
동일시하지 않는다. FMU에는 Secure access, one-shot KEY, criticality,
record queue, interrupt enable, reset과 parent acknowledge 의미를 적용한다.

## 검증 기준

- `cmake --build build/local-apollo-fvp/work/qbox-platform --target mhu320ae mhu320ae-tests platforms-vp`
  성공.
- `ctest --test-dir build/local-apollo-fvp/work/qbox-platform -R 'mhu320ae' --output-on-failure` 성공.
- `scripts/run/run_qbox_apollo_fvp_full.py --skip-build --si-mode live-cl1
  --post-login-probe`에서 integrated CL1 Zephyr, AP HIPC/RPMsg, PFDI
  marker가 통과.
- `scripts/run/run_qbox_apollo_fvp_full.py --skip-build --si-mode live-cl0-cl1
  --post-login-probe`에서 full-system marker와 post-login probe가 통과.
- Runtime result JSON에 `mhu_backend = "systemc-mhu320ae"` 또는 동등한
  fidelity label이 기록된다.
