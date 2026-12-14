# Apollo QVP용 sw-ref-stack v2.3 테스트 이식과 SCP 검증

4코어 Baremetal Product에서 1차 이식한 15개 검사와 기존 12개 검사가 모두 통과했다.
최초 실패했던 SCP `uptime`은 [펌웨어 변경](#scp-펌웨어-후속-이식)으로 해결했다.
[SCMI 응답 지연](#간헐적인-scmi-응답-지연)은 남아 있다.

## 권장 구성

Apollo의 런타임 진입점은 [qa-tests](README.md)의 pytest로 유지한다.
Arm v2.3의 테스트별 사전 조건, 명령, 합격 조건과 복구 절차를 가져와
기존 QBox 콘솔과 보고서에 연결한다. upstream과 Apollo 모두
`test_automation` 패키지와 `--platform`, `--config`, `--build-dir` 옵션을
정의한다. 같은 Python 환경에서 두 플러그인을 로드하면 충돌하므로
기준선 수집은 독립 환경에서 수행한다.

| 항목 | Arm v2.3 | Apollo QVP |
|---|---|---|
| 소스 | [sw-ref-stack](../sw-ref-stack/test_automation) `13cdb120e04a` | [공통 API 9개](upstream.json)와 QBox 전용 플러그인 |
| 플랫폼 | `fvp_rd_aspen`, 테스트 내부에서 `rd_aspen` 검사 | `qbox_apollo_qvp`, machine `apollo-qvp` |
| 빌드 경로 | `--build-dir`에 이미지 배포 디렉터리 전달 | Yocto TOPDIR인 `build` 전달. [LocalQBox](test_automation/targets/qbox/controller.py)가 `tmp/deploy/images/apollo-qvp`에서 provider, 펌웨어, WIC 확인 |
| 이미지 선택 | `demo-baremetal`과 `bsp-baremetal`의 경로 및 marker 조합 | `--image=product`는 `nexios-image`, `--image=bsp`는 `nexios-bsp-initramfs`. `image` marker로 적용 범위 제한 |
| 콘솔 | FVP 명령행, Telnet 세션, pexpect | [QBoxNetworkManager](test_automation/targets/qbox/networking.py)의 AP UART·SSH, SI CL0 CLI와 CL1 셸. RSE와 secure UART는 로그 판정 |
| 수명 주기 | 세션을 직접 재연결하는 테스트 존재 | [pytest fixture](test_automation/pytest_plugin.py)가 부팅·로그인·종료를 소유. 파괴적 검사는 다음 테스트 전에 새 부팅 |
| 결과 | Arm 전용 runner의 preflight와 JUnit | 세션별 `results.json`, `report.md`, `report.html`, `junit.xml`, 명령·UART·프로세스 종료 기록 |

`qa-tests`의 기존 기준점 `a42c7d9dee23`에서 가져온 공통 파일 9개 중
8개는 v2.3과 바이트 단위로 같다. [Device](test_automation/utils/device.py)에
추가된 `supports_scp_readiness`의 기본값은 False다. 기존 QBox 세션은
AP 로그인 후 테스트를 시작하므로 SCP만 준비된 시점의 독립 판정은 다음 단계다.
로그인 실패는 setup ERROR로 기록하고 firmware 로그는 원인 분석에 보존한다.

## 기준선과 이식 순서

[Arm 매핑](../arm-zena-css/yocto/meta-zena-css-bsp/recipes-test/test-automation/files/test-automation-mappings.json)의
경로와 marker를 [v2.3 pytest 플러그인](../sw-ref-stack/test_automation/test_automation/test_automation_plugin.py)에
적용해 `--collect-only`로 확인했다. FVP 전용 실행 파일 및 이미지 검증은 이 수집에서 제외했다.

| 선택 | 수집된 pytest 항목 | 해석 |
|---|---:|---|
| `demo-baremetal` | 324 | Baremetal 디렉터리 311개, BSP 12개, Virtualization 1개 |
| `bsp-baremetal` | 31 | BSP 디렉터리 30개, Baremetal 1개 |
| Apollo 이식 전 | 28 | 두 이미지에 같은 28개가 수집됨. 공통 25개, Product 전용 3개 |

Arm 양쪽에서 겹치는 node ID가 13개로 합집합은 342개다.
파라미터와 실행 시점 SKIP이 포함되며 Baremetal 수집에만 ISP와 Mali 관련 41개가 있다.
[기존 대응표](COVERAGE.md)의 profile 한 건은 여러 assertion을 묶어서 실행한다.
따라서 수집 건수 비율로 기능 적용률을 계산하지 않는다.

| 우선순위 | 대상 | 이식 기준과 완료 조건 |
|---|---|---|
| 1차 | RSE 정상 부팅과 측정 | BL1 main, 이미지와 슬롯 일치, SCMI 통신, BL2 측정 제출을 RSE UART에서 확인한다. AP 인증 후 BL31 전환은 secure UART에서 별도 확인한다. 직접적인 BL33 측정값 비교는 범위 밖이다. |
| 1차 | NI-710AE | SYSCTRL, Peripheral Block, DSU 0~3, SMD의 탐색 순서와 각 완료 로그, 해당 APU 설정, 오류 부재를 확인한다. 로그만으로 접근 차단 동작을 입증할 수 없다. |
| 1차 | SCP uptime | SI CL0에 `uptime`을 두 번 보내고 각 명령의 새 응답에서 시간이 증가해야 한다. 호스트와 모델 시간의 비율은 판정하지 않는다. |
| 1차 | SCMI System Telemetry | Product의 `stlm`으로 장치와 DE 구성을 검사하고 두 샘플의 타임스탬프 증가, 최댓값과 평균의 관계, 수집 종료를 확인한다. |
| 후속 1 | 기존 AP/SI 검사 | CPUfreq, idle, PFDI, SMCF, RAS, Trusted Services의 기존 profile별 assertion을 v2.3과 대조한다. 4코어 고정 조건을 제거하고 16코어 이미지로 별도 검증한다. |
| 후속 2 | 네트워크 및 서비스 | HIPC는 양끝에서 송수신과 카운터를 확인한다. gPTP, BlueChi, 컨테이너, CAM은 설치 패키지와 서비스 및 상대 노드 준비를 먼저 확인한다. |
| 후속 3 | 상태 변경 및 결함 주입 | FWU, 재부팅, UEFI, DICE, 보안 카운터, GIC·CMN·R82AE RAS는 케이스별 디스크·플래시·OTP 복제와 재부팅 전후 동일 상태 보존, 실제 오류 전파 증거가 필요하다. |
| 별도 구성 | BSP, Xen, Cfg4, TFTF, TBB | 각 이미지와 플랫폼 구성을 갖춘 후 선택한다. Apollo 모델의 기능 지원을 확인할 때까지 ISP·Mali 등은 실적에 포함하지 않는다. |

원본 테스트의 FVP 전용 `mgr.sessions`, `_get_log_path`, `sendcontrol`은
QBox의 현재 실행 로그와 명령 API로 대체한다. 로그 조회는 발신 UART를 구분하고
명령 성공에는 종료 상태와 실제 응답을 모두 요구한다. 기능 미지원은 사유를
명시해 SKIP하고 실행에 필요한 파일·부팅·전송·정리 오류는 그대로 보고한다.
Yocto OEQA와 `scripts/validation`의 기존 진입점은 각각 유지한다.

## 1차 이식 내역과 재현

아래 원본 경로는 [Arm 테스트 디렉터리](../sw-ref-stack/test_automation/tests) 기준이다.
이미 존재하는 두 RSE 검사를 갱신하고 15개를 추가했다. NI-710AE는 순서 1개,
인스턴스 7개, 오류 검사 1개로 원본과 동일한 단위를 유지한다.

| v2.3 원본 | QVP 구현 | 차이 |
|---|---|---|
| [RSE 부팅](../sw-ref-stack/test_automation/tests/test_bsp_demos/test_00_rse.py) | [정상 부팅과 측정](tests/rse/boot/test_rse_boot.py) | v2.3의 RSE·TF-A 판정은 [기존 실행기](../scripts/run/qbox_apollo_runtime.py)를 재사용한다. 구형 BL1_1/BL1_2 검사도 유지한다. |
| [RSE 암호화](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_rse_fw_encryption.py) | [RSE 펌웨어 복호화](tests/rse/boot/test_rse_boot.py) | 기본 슬롯 0의 EC-P256, 키 일치와 로드 로그를 검사한다. 빌드 시점의 이미지 크기 검사는 제외했다. |
| [mbed TLS](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_mbed_tls.py) | [TF-A 라이브러리 초기화](tests/ap/boot/test_tfa_boot.py) | 현재 실행의 secure UART에서 확인한다. FVP 전원 재인가 절차는 실행하지 않는다. |
| [NI-710AE](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_ni710_nci_discovery.py) | [NCI 탐색](tests/rse/boot/test_ni710_nci_discovery.py) | QBox의 RSE 로그를 사용한다. |
| [SCP uptime](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_scp_uptime.py) | [SI CL0 CLI](tests/si_cl0/devices/test_scp_uptime.py) | 각 명령의 응답에서 한 번씩 읽고 일·시·분·초·백분초를 비교한다. |
| [System Telemetry](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_system_telemetry.py) | [AP의 stlm](tests/ap/devices/test_system_telemetry.py) | [QVP 설정](configs/qbox.yaml)을 사용한다. 실패해도 인스턴스와 DE 비활성화를 모두 시도하고 정상 경로에서는 최종 상태를 다시 조회한다. |

프로젝트 루트에서 Product 이미지가 배포된 상태로 다음 명령을 실행한다.
첫 번째 명령으로 호스트 회귀 검사를 실행한다. 두 번째는 SCP 후속 이식 검증에서
CPU 주파수 검사를 마지막에 추가한 4코어 QBox 세션이다. 세 번째는 코어 상태를
변경하므로 별도 부팅에서 실행한다.

```bash
python3 -m pytest -c pytest.ini -q qa-tests/unittests tests/test_qbox_release_boot_markers.py \
  tests/test_qbox_{pfdi_probe,pfdi_service_commands,validation_cpufreq,cpufreq_boundary_commands}.py \
  tests/test_qbox_{pfdi_timeout,pfdi_load,si_cl1_pfdi_probe}.py \
  tests/test_measure_scp_idle.py tests/test_bsp_smcf_si_pfdi_oeqa.py
python3 -m pytest -c qa-tests/pyproject.toml qa-tests/tests/*/boot \
  qa-tests/tests/ap/devices/test_linux_shell.py \
  qa-tests/tests/ap/devices/test_system_telemetry.py \
  qa-tests/tests/si_cl0/devices/test_scp_uptime.py \
  qa-tests/tests/si_cl1/devices/test_kernel_shell.py \
  qa-tests/tests/ap/network/test_ssh.py \
  qa-tests/tests/ap/power/test_cpu_frequency.py \
  --image=product --boot-timeout=900 -v --tb=short
python3 -m pytest -c qa-tests/pyproject.toml qa-tests/tests/ap/devices/test_cpu_topology.py \
  --image=product --boot-timeout=900 -v --tb=short
```

배포된 빈 OTP로 시작하는 경우 기존 자동 프로비저닝에 필요한 FVP 설정도
준비해야 한다. 런처는 실행별 복제 디스크와 임시 RSE 상태를 사용한다.
자동 프로비저닝에 사용한 모델과 실제 검사를 수행한 QBox의 결과를 구분한다.

## 4코어 Product 최초 검증 기록

기준 이미지는 `nexios-image-apollo-qvp-20261212120022`이고 SCP는
`2284cbb47397`이다. 이식 전의 28개 node ID를 유지했다. 이식 후 공통 37개와
Product 전용 6개 중에서 신규 15개와 기존 11개를 실행했다.

| 검사 | 최초 실행 결과 | 관측 내용 |
|---|---|---|
| 이식 전 기능 확인 | 8 PASS | AP·SI 부팅, Linux 명령과 SSH |
| 신규 RSE 및 AP 부팅 | 11 PASS | NI-710AE 9개, RSE 기본 슬롯 복호화 1개, TF-A mbed TLS 1개 |
| 신규 System Telemetry | 3 PASS | `tlm_0`에서 `sensor_max/sensor_avg`는 241/138에서 201/110으로 바뀌었다. 두 DE의 타임스탬프가 132401370096에서 133423435536으로 증가했다. 최종 조회에서 인스턴스, DE 및 타임스탬프가 모두 비활성화됐다. |
| 신규 SCP uptime | 1 FAIL | 10초 간격의 두 CLI 명령이 모두 완료됐지만 응답은 둘 다 `00:00:00:00.00`이었다. |
| 같은 세션의 기존 검사 | 11 PASS | 부팅 8개, AP UART, SI CL1 셸, SSH. 세션 정리 후 잔여 PID 0개 |
| 호스트 회귀 | 385 PASS | `qa-tests/unittests` 및 기존 릴리즈 부팅 판정 검사 |
| BSP 선택 조건 | 3 SKIP | Product 전용 텔레메트리 검사는 부팅 전에 제외됐다. BSP 이미지는 실행하지 않았다. |

최초 실패 원인은 [SCP CLI](../hsoc-stack/components/system_mgmt/scp-firmware/debugger/src/cli/cli_commands_core.c)가
0으로 초기화한 구조체를 [기본 시간 함수](../hsoc-stack/components/system_mgmt/scp-firmware/debugger/src/cli/cli_platform_time.c)에
넘겼을 때 함수가 값을 채우지 않은 것이다. 당시 배포한 `si0_ramfw.elf`의
`cli_platform_get_time`은 `ret` 명령 하나였다. Arm SCP `aas_v2.3`의
`5f9added43b8`은 `fwk_time_current()`의 나노초 값을 일·시·분·초·백분초로
변환한다. 이 원본 함수는 Apollo 헤더를 사용한 호스트 경계 검사 11개를 통과했다.

최초 실행의 PASS는 선택한 QBox 동작에 한정된다. 아래에서는 펌웨어 변경 후의 결과를 별도로 기록한다.

## SCP 펌웨어 후속 이식

Apollo QVP Baremetal의 SI CL0를 대상으로 [Arm 2.16.0 레시피](../arm-zena-css/yocto/meta-zena-css-bsp/recipes-bsp/scp-firmware/scp-firmware_2.16.0.bb)가
고정한 `aas_v2.3` 커밋 `dd5219afc95f`와 Apollo `2284cbb47397`을 비교했다.
공통 조상 `07181be79ae9` 이후 Arm 쪽 301개 커밋 중 85개는 Apollo 이력과 패치 ID가
일치했다. 나머지는 경로 이동과 여러 커밋을 합친 경우까지 고려해 최종 파일과 실제
빌드 대상을 비교했다. Arm의 `rdaspen` 변경은
[Apollo QVP 설정](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/Firmware.cmake)과
실제로 연결된 모듈에 맞췄다. 레시피의 [externalsrc 설정](../hsoc-stack/yocto/meta-hsoc-bsp/recipes-bsp/scp-firmware/scp-firmware-apollo-common.inc)과 [QVP 빌드 옵션](../hsoc-stack/yocto/meta-hsoc-bsp/recipes-bsp/scp-firmware/scp-firmware-apollo-qvp.inc)은 유지했다.

| 영역 | Arm 변경 예시 | Apollo에 적용한 내용 |
|---|---|---|
| CLI와 시간 | `5f9added43b8`, `14b4b5c2776a`, `adbd3607c74b`, `7539810c6bc0` | 실제 SCP 경과 시간 변환, UART 수신 우선 처리, 32비트 타이머 레지스터 쓰기. QVP의 125 MHz 입력과 `CNTINCR=1`에 맞춰 카운터 값을 환산한다. |
| SCMI Performance | `a5777deefed4`, `8bdcc614f74d`, `2d4350efbac5`, `fbf695c2e121` | v4 레벨 인덱스와 확장 이름, 알림, v4.1 QoS 및 OSPM 권한 검사. 클러스터 4개와 상위 CPU 도메인을 사용하고 초기 예산은 2 GHz 지속 운전 기준이다. |
| 전원 도메인 | `965532cae347`, `633cfb05c8f6` | AP, 선택적 SI CL1, SYSTOP 순으로 PD와 PPU를 구성한다. 클록과 PFDI의 참조 인덱스도 함께 바꿨다. PPU 초기화 실패 시 메모리를 해제하고 QVP 지연 전원 인가를 유지한다. |
| 재부팅 | `164ec67b2582`, `050b12fcd3f1` | 일반 warm reset도 기존 QVP 알람과 세대 번호를 이용해 비동기로 응답을 확인한다. SCMI가 보낸 알림을 중복 전송하지 않고, watchdog과 vMCU가 시작한 복구는 기존 기한 및 완료 검사를 거친다. cold reset 알림 API는 요청 전달까지만 처리한다. |
| AArch64 인터럽트 | `7909b58716ee`, `8b15594c25cd`, `6c9c709508f9` | FIQ 진입 직후 ELR과 SPSR을 먼저 보존하고, 유효한 INTID만 처리한다. SPI 우선순위는 지정된 한 바이트만 쓴다. 시스템 레지스터 쓰기는 64비트 피연산자를 사용한다. |
| 인터럽트와 CMN | `924dea772032`, `ef8c0b018cd5`, `2374b67a9247` | GICR 전원과 WAKER를 Group 0 접근 전에 설정한다. HN-I와 HN-S의 RAS 노드 조회 API를 추가했다. QVP의 CMN RAS 2.0 레지스터 쓰기는 비활성 상태다. |
| 공통 코드 | `0202e38d220e`, `ed4baf96458e`, `e4f9a4938526` | 예기치 않은 SCMI 알림 처리, trace 카운터 래핑, 빈 모듈 초기화, 센서와 전력 제한 등의 타입 오류를 수정했다. |

### 기존 동작과 적용 경계

- SCMI Telemetry, SMCF 서비스, MHU3 TZE 프레임 선택은 기존 Apollo 구현을 유지했다.
  일반 SCMI 명령에는 기존 인터럽트 기반 메일박스를 사용한다. 이식 당시에는 QVP의 폴링 Fast Channel을 껐다.
- [AP GIC 설정](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_gicx00_multiview.c)은
  INTID 32부터 991까지를 View 1에 배정한다. Arm이 추가한 CMN PMU, SMMU PMCG 및 DSU PMU도 이 범위에 있다.
- [AArch64 인터럽트 처리](../hsoc-stack/components/system_mgmt/scp-firmware/arch/arm/aarch64/src/arch_gic.c)는
  Apollo의 기존 `arch_interrupt_set_intr_priority` 호출 규약을 유지한다.
  [임계 구역](../hsoc-stack/components/system_mgmt/scp-firmware/arch/arm/aarch64/include/arch_interrupt.h)은
  진입 시 저장한 DAIF의 FIQ 마스크를 복원하며 QVP의 WFI 대기 경로도 그대로 사용한다.
- AP CPU의 기존 CPER 경로는 유지했다. Arm의 추가 GIC·CMN·R82AE 오류 주입 및 복구에는
  FMU의 오류 레코드, 별도의 SCP 알림 인터럽트와 Linux 소비자까지 대응해야 한다.
  현재 [AP DTS](../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/arm/apollo-fvp.dtsi)의
  `arm,ras-ffh`는 SPI 57 하나를 사용한다. 추가 RAS 경로와 Cfg4 GPU·ISP, RTL·FPGA 전용 초기화는 이식하지 않았다.
- Product 커널의 `CONFIG_ARM_SCMI_RAW_MODE_SUPPORT`가 꺼져 있고 이미지에
  `scmi-raw-tool-rs`가 없다. QoS 명령은 별도의 Raw 시험 이미지에서 검증한다.
  Linux cpufreq 검사는 운영체제가 사용하는 정책과 OPP를 검증한다.

### 카운터와 전원 전환 검증

기존 SCP는 32비트 구현 정의 레지스터에 64비트로 썼다.
[QBox 타이머](../hsoc-stack/tools/qbox-platform/systemc-components/host_gtimer/src/host_gtimer.cc)는
이 쓰기를 무시하므로 소스에 적힌 `8`이 실제 증가량이 아니었다.
첫 비교 이미지에서 쓰기 폭을 수정하고 Arm 설정을 그대로 사용하자 CL0가
`CNTINCR=8 nominal=1000000000 Hz configured=1000000000 Hz`를 출력했다.
Linux는 여전히 125 MHz를 보고했고 SCMI probe가 30 ms 안에 응답을 받지 못해
`-ETIMEDOUT`으로 종료됐다. 로그인 대기 중 이 실행을 중단했고 테스트 본문은 실행되지 않았다.

[QVP 공유 카운터](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/system_mgmt/system.lua)의
초기 증가량은 1이고 [AP](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/cpu.lua)와
[SI CL0](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/si_cl0/cpu.lua)의
`CNTFRQ`는 125 MHz다. [QVP 펌웨어](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_gtimer.c)도
이에 맞췄다. SCP의 `apollo-fvp` 및 `rdaspen` 설정은 자체 증가량을 반영해 주파수를
계산한다. 과거 FVP 측정 조건은 [카운터 비교 기록](../doc/qbox-fvp-timer-counter-comparison-ko.md)에 남겨 두었다.

같은 비교 이미지에서 AP 코어 1~3은 전원 ON 이전에 PFDI 초기 알람이 만료됐다.
코어 1의 타임아웃은 SCP 시각 13.490464초, 첫 전원 ON은 14.289519초였다.
보조 코어는 전원 전환 알림을 구독한 뒤 ON에서 첫 OoR 감시를 시작하도록 바꿨다.
[기존 시간 제한](../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/include/apollo-qvp-qbox-timing.inc)은 유지했다.

### SCMI Performance와 Linux 주파수 정책

[Arm의 DVFS 설정 변경](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_dvfs.c)으로
지속 주파수는 2.0 GHz다. [Linux SCMI Performance 드라이버](../hsoc-stack/components/primary_compute/linux/drivers/firmware/arm_scmi/perf.c)는
지속 주파수보다 높은 OPP에 `turbo`를 지정한다. 기존 주파수 검사는
`scaling_available_frequencies`에 2.5 GHz가 있어야 한다고 가정했다.
첫 125 MHz 세션에서는 기존 26개 검사가 모두 통과했고, 추가한 주파수 검사는
2.5 GHz를 일반 최소 주파수로 요구한 단계에서 실패했다.

[게스트 명령](../scripts/run/qbox_cpufreq_commands.py)과 [판정 코드](../scripts/run/qbox_cpufreq_probe.py)는
기존 세 OPP 구성과 부스트 분리 구성을 구별한다. 후자의 경우 모든 policy에서
`scaling_boost_frequencies=2500000`과 `boost=0`을 요구한다. 일반 주파수와 부스트
중 어느 쪽에도 2.5 GHz가 없으면 실패한다. 부스트는 켜지 않는다.

CL0에 남은 `0x13:0x4`의 `-1`은 `PERFORMANCE_DESCRIBE_LEVELS`에 대한
`SCMI_NOT_SUPPORTED`다. [펌웨어의 해당 명령 처리](../hsoc-stack/components/system_mgmt/scp-firmware/module/scmi_perf/src/scmi_perf_protocol_ops.c)는
주파수 목록이 없는 QoS 전용 상위 도메인에 이 값을 반환한다. UART에 요청의
도메인 ID가 없어 이 응답을 특정 도메인으로 확정할 수는 없다.

### QVP Performance Fast Channels 재검증 (2026-12-14)

[QVP Yocto 설정 및 전환 계측 결과](../doc/plan/apollo-v2.3-baremetal-gap-ko.md)를 참고한다.
일반 Product에서 다음 명령으로 주파수 레벨 전송 경로를 확인한다.

```bash
python3 -m pytest -c qa-tests/pyproject.toml --image=product \
    qa-tests/tests/ap/power/test_scmi_fast_channels.py
```

[Arm v2.3 Performance 시험](../sw-ref-stack/test_automation/tests/test_scmi_perf)은
별도 `nexios-image`에 `scmi-raw-tool-rs`와 `fvp-rd-aspen-raw-scmi.cfg`를 적용했다.
이 설정은 일반 cpufreq와 공존하지 않는다. QVP의 `platform_base_obj`를 사용하고
`platform_name`에는 기대 도메인 구성을 선택하기 위해 `rd_aspen`을 전달했다.
SCP가 보고한 Performance 버전은 4.1이고 일반 Linux의 협상 결과는 4.0이다.
기존 이미지의 첫 시험에서 알림 검사 중 Raw 요청이 만료되어 18개만 통과했다.
Fast Channels 활성화 후 별도 Raw 이미지로 도메인 구성, 전력 예산, 우선순위,
알림과 경계값을 포함해 두 차례 모두 20개가 통과했다. 최종 실행 기록은 `qos-confirm`에 있다. Raw 요청은 여전히 mailbox를 사용하므로
이 결과만으로 지연 원인이 해소됐다고 판단할 수 없다.

로컬 재현 자료는 `build/qbox-apollo-qvp/scmi-perf-1214/` 아래 `raw.conf`,
`raw.yaml`, `armqa.sh`, `arm_qos.py`에 있다.

일반 이미지 배포 후 보관한 Raw WIC를 사용하는 로컬 재시험 명령은 다음과 같다.

```bash
X=$PWD/build/qbox-apollo-qvp/scmi-perf-1214
bash "$X/armqa.sh" --config="$X/raw.yaml" --run-dir="$X/qos-$(date +%s)"
```

### 간헐적인 SCMI 응답 지연

이식 전 QVP 기준 세션에서 Linux 로그인 전에 `Failed to change cpu frequency: -110`이
네 번 발생했다. 125 MHz 수정 후 중간 이미지에서도 첫 주파수 검사 중 한 번,
같은 이미지의 재실행에서 텔레메트리 종료와 주파수 검사 시작 사이에 한 번 발생했다.
최종 이미지에서도 텔레메트리 종료와 주파수 검사 시작 사이에 한 번 발생했다.
Linux의 30 ms 응답 기한이 지난 뒤 `Message for 874 type 0 is not expected!`가
기록됐다. 콘솔에 기록된 순서만으로 지연을 일으킨 명령을 특정할 수는 없다.
sysfs 검사 통과만으로 모든 SCMI 요청이 기한 내 완료됐다고 판단할 수 없다.
게스트와 SCP의 응답 제한은 변경하지 않았다.

### 4코어 Product 재검증

`./yocto_build.sh --keep-conf --machine apollo-qvp`로 펌웨어를 다시 서명하고
`nexios-image-apollo-qvp-20261212133950.wic`를 빌드했다. 배포된
`si0_ramfw.bin`의 SHA-256은
`44f781a78b81fd8848e29c23597cff49ca2d9350c4ce02e0fc37cbbb64704ea6`이다.
`si0_ramfw.elf`의 `cli_platform_get_time`에서 `fwk_time_current` 호출을 확인했다.
`fiq_handler`에서 EL2 복귀 상태를 먼저 저장하고 `arch_interrupt_set_intr_priority`에서
`strb`로 한 바이트를 쓰는 것도 확인했다.

| 검사 | 결과 | 근거와 범위 |
|---|---|---|
| Yocto | PASS | 9,588개 작업 성공. 이 중 9,549개는 재실행이 필요 없었다. 로컬 hash equivalence와 sstate mirror 조합 경고 1개 |
| SCP CTest | 145 PASS | framework 27, module 83, product 35. 자정 경계, UART 입력, QoS 예산, 전원 OFF 상태의 PFDI 시작, SCMI 기원 RSE 응답을 포함한다. |
| vMCU 호스트 검사 | 5 PASS | PFDI 상태, SI SPI, safety, 제어 요청, RSE 비동기 응답을 확인했다. |
| 인터럽트 처리 호스트 검사 | PASS | GICv3 및 GICv2 분기에서 메모리로 대체한 레지스터를 사용해 인접 우선순위 보존, spurious INTID, 콜백과 EOI 순서를 확인했다. |
| 호스트 pytest | 488 PASS | QA 실행기, 부팅 마커, cpufreq, PFDI 및 SCP 회귀 검사. Paramiko의 TripleDES 폐기 예정 경고 2개 |
| 독립 펌웨어 교차 빌드 | PASS | Apollo QVP 16코어, Apollo FVP, RD-Aspen의 SI0 RAM 펌웨어 컴파일·링크 및 CRC 생성 |
| QVP 4코어 Product | 27 PASS | RSE 12, AP 11, SI CL0 2, SI CL1 2. FAIL·ERROR·SKIP 0개, 종료 후 잔여 PID 0개 |
| SI CL0 | PASS | `CNTINCR=1`, 125 MHz. `uptime`이 `00:00:02:20.90`에서 `00:00:02:31.01`로 10.11초 증가했다. |
| AP 부팅과 PFDI | PASS | Linux CPU 4개 활성화, TF-A OoR 4코어 성공. CL0에서 보조 코어 ON 이후 감시가 시작됐다. 이 세션에서 PFDI 타임아웃은 없었다. |
| SCMI와 CPU 주파수 | PASS | Linux가 프로토콜 `0x13` 버전 `0x40000`으로 협상했다. 일반 1.8·2.0 GHz, 부스트 2.5 GHz 비활성, 상·하한 보정, `schedutil`과 기존 한계값 복원을 확인했다. |
| SCMI 응답 기한 | 미해결 | 최종 Product 기본 검사 중 게스트 로그에 주파수 전환 실패 `-110`이 한 번 기록됐다. |
| 별도 QVP 핫플러그 | 2 PASS | 4코어 토폴로지와 공유 캐시, CPU 1~3 오프라인 전환 및 `0-3` 복구를 확인했다. 이 세션은 SCMI 시간 초과와 잔여 PID 모두 0개다. |

[핫플러그 검사](tests/ap/devices/test_cpu_topology.py)에서 AP는 세 코어 모두에 대해
`psci: CPU… killed`와 `Booted secondary processor`를 출력했다.
CL0에서도 TF-A 초기 검사와 Linux 기동을 거친 뒤 별도로 세 코어의 감시를 중지하고
재개했다. SCP 시각으로 CPU 1은 113.451344초에 중지하고 113.823283초에 재개했다.
CPU 2는 113.597434초와 113.897427초, CPU 3은 113.712947초와 113.966335초였다.

실행 증거는 로컬 `build/qbox-apollo-qvp/scp-v23-9tubIaZV/`에 있다.
`irq-image.log`, `after.sha`, `changed-scp.sha256`에서 빌드와 입력 파일을 확인할 수 있다.
`irq/`는 최종 기본 검사이며 `hotplug/`는 별도 코어 전원 검사다. 각 실행의
`report.md`와 `target/run-0001/`에 있는 UART 로그, `commands.jsonl`,
`target-cleanup.json`을 함께 확인한다. `v2.3-qvp-mapping.csv`는 Arm 원본 342개
항목과 1차 이식 대상을 대조한 자료다.

이 결과는 2.5 GHz 부스트 실행, 물리적 전력·성능, 재부팅과 오류 복구의
종단 간 동작까지 보증하지 않는다. BSP, FVP, 16코어 게스트 부팅은 이 검증에서 제외했다.


## Cfg2 Product 추가 시험

기본 빌드의 `apollo-qvp` 배포 이미지를 사용한다. 저장소 루트에서 다음 순서로
실행하면 각각 새 QBox 세션을 사용한다. FWU는 한 세션 안에서 게스트를 재부팅하므로
실행 중 배포 디렉터리를 교체하지 않는다. CAM은 한 세션에서 ptp4l 재시작 후 스트림을 시험한다.
스트림 시험도 시작 전에 CL1의 SLAVE 상태를 확인한다. 첫 연결이 멈추면 이후 시험에
상태가 남으므로 첫 실패에서 중단한다. 결과와 한계는 [4단계 기록](../doc/plan/apollo-v2.3-baremetal-gap-ko.md)을 참고한다.

```sh
python3 -m pytest -c qa-tests/pyproject.toml --image=product -v \
    qa-tests/tests/ap/security/test_dice_attestation.py
python3 -m pytest -c qa-tests/pyproject.toml --image=product -v \
    qa-tests/tests/si_cl0/safety/test_ras_injection.py
python3 -m pytest -c qa-tests/pyproject.toml --image=product -v \
    qa-tests/tests/si_cl1/safety/test_cam.py -x
python3 -m pytest -c qa-tests/pyproject.toml --image=product -v \
    qa-tests/tests/ap/security/test_fwu.py
```

| 시험 | 검증 방식과 한계 |
|---|---|
| [DICE](tests/ap/security/test_dice_attestation.py) | TF-A cold boot, DT 예약 영역, 드라이버, BCC 두 번 추출 및 바이트 비교, 서버 연결 거절을 확인한다. 읽기 전용 제품 이미지를 유지하기 위해 시험 프로세스의 mount namespace 안에서만 `/root`를 tmpfs로 덮는다. BCC 원문은 UART에 남기지 않는다. 호스트에 `cbor2`가 있으면 루프백에서 BCC 전체를 받아 Arm 데모의 형식 검사를 통과한 경우에만 예제 키를 보내 평문을 확인한다. 인증서 서명의 유효성은 검증하지 않는다. |
| [CAM](tests/si_cl1/safety/test_cam.py) | 양방향 ICMP와 ptp4l 중지·재시작에 따른 CL1 상태를 확인한다. 스트림 4개를 보정하고 CSD를 배포한 뒤 연결과 위반을 새 CL1 로그로 판정한다. |
| [GIC·R82AE·CMN](tests/si_cl0/safety/test_ras_injection.py) | SI CL0 CLI에서 입력 오류와 실제 오류 처리를 구분한다. CMN Root는 Linux에 전파되지 않아야 하며 NS는 새 CPER 하나에서 SCP 상태값과 심각도가 일치해야 한다. 시스템 리셋을 유발하는 오류는 제외했다. |
| [부분 FWU](tests/ap/security/test_fwu.py) | 전용 WIC·캡슐 디스크·플래시·OTP를 확인하고 같은 서명 캡슐을 두 번 적용한다. RSE 뱅크, TF-A FIP, U-Boot Trial·Regular, Linux systemd와 ESRT를 확인한다. |

CAM 대기 시간은 호스트의 시험 제한과 게스트의 판정 기한으로 구분한다.
호스트는 CL1 명령과 연결 종료를 각각 300초, gPTP 포트 전환을 600초,
게스트의 배포 및 예제 실행을 각각 900초까지 기다린다. 게스트의 스트림 설정은
초기화에서 시작, 시작에서 첫 이벤트까지 각각 120초를 허용하고 후속 이벤트에는
보정값에 60초를 더한다. 정상 단일·다중 연결은 이벤트 32개·8개와 각각 4개의
종료 메시지를 요구한다. 논리·시간 위반은 0번 스트림에서 해당 오류가 한 번 발생해야 한다.

QVP에서는 RSE가 접근하는 `host_si_cl0_sram`·`host_si_cl1_sram`과 SI의
`si_cl0_sram`·`si_cl1_sram`이 각각 다른 메모리다.
[CL0](../hsoc-stack/tools/qbox-platform/platforms/apollo/vp/si_cl0/boot.lua)와
[CL1](../hsoc-stack/tools/qbox-platform/platforms/apollo/vp/si_cl1/boot.lua)의
로더가 전원 인가 시 로컬 SRAM에 바이너리를 다시 쓴다. FWU가 성공해도
갱신된 SI 코드의 실제 실행 여부는 이 시험만으로 판단할 수 없다.
