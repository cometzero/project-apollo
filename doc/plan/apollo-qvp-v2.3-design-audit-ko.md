# Arm Zena CSS v2.3 설계 문서 기준 Apollo QVP 구현·검증 차이

2026-12-29 기준. 루트 `273d4a0d07b1`, Arm Zena CSS `v2.3 / aaaf6037cfc1`, sw-ref-stack `v2.3 / 13cdb120e04a`.

**1~6단계에서 CL1 기동, SMCF, SSU, SBISTC, AP TFP, NI-710AE와 SI GIC를 보완했다.** [1·2단계 시험](#follow-up), [3단계 SSU 결과](#ssu-results), [4단계 SBISTC 결과](#sbistc-results), [5단계 TFP 결과](#tfp-results), [6단계 NI·SI GIC 결과](#si-ni-results)를 초기 조사와 구분했다. [7A 단계](#safety-boot-results)에서 안전 부팅과 PFDI 실패 처리를 검증하고 AP OoR 실패 ID 전달을 수정했다. [7B 단계](#fwu-reset-results)에서 전체·부분 갱신, 이전 버전 거절, 수락 전 복귀와 AP 단독 리셋을 검증했다. [7C 단계](#ras-fmu-results)에서는 SI GIC 진단 뒤 CL1의 PFDI 보고가 중단되는 원인을 수정하고 Linux 오류 기록을 대조했다.

## 초기 조사 기준과 근거

[설계 디렉터리](../../arm-zena-css/documentation/topics/design)의 Markdown 27개 중 SystemReady 전용 문서 1개를 제외했다. 아래 26개 가운데 MPAM은 이 릴리스에서 Xen 경로만 설명하므로 판정 대상에서 뺐다. 나머지 25개는 공통·Cfg2 관련 23개와 Cfg4 전용 2개다. 개요와 통합 문서도 포함한 문서 수다. Xen 관련 절과 SystemReady 시험은 제외했다.

- [머신 설정](../../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/apollo-qvp.conf#L8), `build/conf` 및 배포된 `nexios-image-apollo-qvp.qboxconf`에서 `apollo-qvp`, `auto-ad-nexios`, AP 4코어, [Saturn-V](../../hsoc-stack/tools/qbox-platform/platforms/apollo/apollo-qvp-saturn-v.lua), `apollo-qvp.dtb`를 확인했다. 제품 이미지의 GPU CONTROL과 NATIVE는 모두 0이다. CL1은 Zephyr 4.4 SMP 4코어다.
- **구현 차이**는 활성 코드에서 설계와 다른 동작 또는 빠진 경로를 확인한 경우다. **검증 공백**은 대응 코드나 시험은 있지만 현재 구성에서 해당 결과까지 확인할 자료가 부족한 경우다. **과거**는 앞선 빌드의 보고다. **선택**은 다른 구성이나 별도 자료가 필요한 항목이다.
- 초기 조사는 소스, 배포물의 형식·일치 여부, 기존 실행 로그, pytest 수집을 사용했다. 이 절의 실행과 배포물은 후속 수정 전 자료다. 실행 후 커밋된 소스와 개별 실행 바이너리의 완전한 동일성은 확인하지 못했다. 하드웨어 안전 진단률이나 실제 시간 정밀도를 판정하지 않는다.

### 같은 실행에서도 판정 범위가 다르다

아래 경로는 `build/qbox-apollo-qvp/` 기준이다. 선택된 pytest는 `report.md`, 플랫폼 전체는 `target/run-0001/summary.txt`로 판정했다. MGI 수치는 CL0 로그의 MGI 0 시작·정지 **메시지 수**다.

| 실행 | 선택한 pytest | 전체 실행기 | MGI 0 시작 / 정지 | 관찰 |
|---|---|---|---:|---|
| `mailbox-20261229/cfg2-only/full` | 6 PASS, 1 FAIL | PASS | 1,787 / 1,786 | `stlm`이 DE 조회에서 rc=255, Invalid argument를 반환했다. |
| `mailbox-20261229/cfg2-only/recheck/full` | 7 PASS | PASS | 1,762 / 1,761 | MHU IRQ, HIPC 스택·양방향 ping, CPUFreq, System Telemetry 3건. GIC 최종 변경 이전 기록이다. |
| `gic-v23/qvp-qa` | 7 ERROR | BLOCKED | 1 / 0 | 실행기가 종료됐다. 개별 GIC 기능 실패로 집계하지 않는다. |
| `gic-v23/qvp-final` | 9 ERROR | BLOCKED | 988 / 987 | ethsi1과 ttyAMA0 대기 만료, 로그인 실패. |
| `gic-v23/qvp-standard` | 9 PASS | **BLOCKED** | 1,494 / 1,494 | AP GIC 2, PMU 4, MHU 1, 토폴로지·hotplug 2가 통과했다. CL1 서비스 준비 표식 4개가 없다. |
| `gic-v23/qvp-nvme-retry` | 3 PASS | PASS | 1,181 / 1,180 | GIC 2, MHU 1은 위 9개와 중복이다. CL1 준비와 PTP 서비스 시작이 확인됐다. |

초기 제품용 `pytest --collect-only` 결과는 334건이다. 여기에는 선택형 TMEx 123건과 호스트 OpenCL 2건 등도 있다. 위 여섯 실행에 등장한 고유 node ID는 15개다. 이전 검증의 전체 목록이나 구현률 계산에 이 숫자를 사용하지 않는다. [QA 이식 기록](../../qa-tests/PORTING-v2.3.md)과 [이전 제품 결과](apollo-v2.3-baremetal-gap-ko.md#L121)는 별도 근거다.

### 배포물에서 추가로 확인한 내용

| 대상 | 이번 검사에서 확인한 값 | 남은 판정 |
|---|---|---|
| TF-A와 Linux | `trusted-firmware-a/fip.bin` 안의 HW_CONFIG와 `apollo-qvp.dtb`가 12,975바이트로 일치했다. SHA-256은 `ada0422c71ec8d86f666fd7c5bf325ff438b89806e86232d5256f6616954b7f8`이다. [HIPC 예약 영역 4개와 phandle](../../qa-tests/tests/si_cl1/network/test_cfg2_memory.py#L11)도 일치했다. | 실행 중 DT 변경분과 캡슐 교체 뒤 HW_CONFIG 인계 |
| TF-A·RSE 이미지 | [BL31·32·33 암호화 헤더](../../qa-tests/tests/ap/boot/test_cfg2_tfa.py#L21)와 설정이 일치했다. testdata가 열거한 런타임·SCP·AP BL2·CL1 기본 및 갱신용 8개에 MCUboot flags `0x24`, SEC_CNT, 24바이트 ENCKW TLV가 있었다. 배포 OTP는 0바이트다. | 각 이미지의 실제 인증·복호화와 갱신 후 부팅은 별도 검증한다. 8개에 RSE 자체 BL2는 포함하지 않았다. |
| SI 무결성 | CL0 CRC32 `0xcfe04583`, CL1 `0xfefb4045`가 각 파일 마지막 값과 일치했다. [CL1 계산 구간](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/soc/arm/fvp_aemv8r/aarch64/soc.c#L13)은 ELF의 `__bootparams_start - __rom_region_start`인 `0x68500`바이트다. 두 이미지 모두 `qvp-standard` 입력 사본과 일치했다. | RAM 적재 뒤 CRC 불일치 시 실행 차단 |

<a id="follow-up"></a>

## 1·2단계 후속 빌드 및 시험

대상은 `apollo-qvp` Cfg2 Baremetal 4코어 `nexios-image`다. 최종 바이너리 시험은 `verified/` 아래로 구분했다. `build/qbox-apollo-qvp/cl1-smcf-20261229-1351/`에 실행별 `report.md`, `results.json`, `target/run-0001/` 아래의 UART와 서비스 상태를 보관했다. 게스트는 WIC 사본과 별도 RSE 상태를 사용했다. 배포된 OTP는 수정하지 않았다. 검증 후 중간 빌드의 임시 WIC 사본 14개를 정리했다.

### 최종 제품 검증

**기본 새 OTP, 기본 OTP 재사용, NVMe 추가 구성에서 각각 3회 연속 통과했다.** 같은 CL0·CL1·RSE 플래시 원본과 WIC를 사용한 9회에서 고유 pytest 33개, 반복 포함 132건이 통과했다. 실행기 판정도 9회 모두 PASS였다. 해당 실행에 FAIL·ERROR·SKIP은 없었다.

최종 이미지의 전체 실행은 10회로, 첫 `verified/nvme`의 15 PASS·1 FAIL을 합치면 147 PASS·1 FAIL이다. 첫 NVMe에서 `test_gptp_master`는 `systemctl`의 `enabled` 앞에 UART로 출력된 `hrtimer: interrupt took 20988560 ns` 때문에 실패했다. [gPTP 시험](../../qa-tests/tests/ap/network/test_cfg2_services.py)은 이제 한 줄 전체가 `enabled`인지 검사한다. `enabled-runtime`은 거부하며 별도로 `pmc`에서 MASTER를 확인한다. 같은 16건을 다시 실행한 `nvme-4`는 전부 통과했다. 아래 표는 조건별 연속 통과분이다.

| verified 하위 경로 | OTP | pytest PASS | CPU0 OFF 통지 | SMCF 갱신 오류 | 시작 시 호스트 1분 부하 | 시험 경과 초 |
|---|---|---:|---:|---:|---:|---:|
| `release` | 새로 생성 | 23 | 8447 | 0 | 9.07 | 1039 |
| `release-2` | 새로 생성 | 12 | 2641 | 0 | 12.15 | 377 |
| `release-3` | 새로 생성 | 12 | 2693 | 0 | 10.32 | 344 |
| `reuse` | 재사용 | 21 | 3273 | 0 | 11.20 | 419 |
| `reuse-2` | 재사용 | 12 | 2667 | 0 | 12.62 | 315 |
| `reuse-3` | 재사용 | 12 | 2847 | 0 | 9.57 | 307 |
| `nvme-2` | 새로 생성 | 12 | 2832 | 0 | 9.42 | 368 |
| `nvme-3` | 새로 생성 | 12 | 2823 | 0 | 11.67 | 373 |
| `nvme-4` | 새로 생성 | 16 | 3439 | 0 | 7.50 | 454 |

- 실행마다 CL1 준비 표식 4개, SCP의 CL1 코어별 감시 4개, remoteproc 연결, RPMsg 채널, OVS VLAN 200, PTP 기동, AP·CL1 양방향 ping, 동기와 링크 복구를 확인했다. 서비스 상태를 수집한 시점에 systemd 실패 유닛은 없었다. CL1 PFDI 명령은 119개씩 총 1,071개로, 예상 오류를 확인하는 명령도 포함한다. PFDI 감시 시간 초과는 관찰하지 못했다.
- 9회에서 CPU0 OFF 통지 31,662회 동안 MGI 0~4는 부팅마다 각 1회 시작, 정지 0회였다. 전체 CL0 로그에 캐시 갱신 오류가 없었다. UART 로그의 통지 수와 실시간 물리 측정값은 구분한다.
- `release`에서 CAM 7개 시나리오, 5개 MGI 소스별 값 변화, System Telemetry 4건을 확인했다. `reuse`에서 UDP 1,024~1,472바이트, 최대 4스트림, 2,500바이트 전송 뒤 복구, 양방향 TCP·UDP를 확인했다. AP→CL1 8 MiB 전송은 `reuse` 45.40초, `nvme-4` 42.84초이며 9회 모두 MHU 큐 초과와 kick 전송 실패 기록이 없었다. 소요 시간은 호스트 부하에 따라 달라진다.
- 호스트 부하는 `/proc/loadavg`의 1분 값, 경과 시간은 pytest 전체 실행의 벽시계 시간이다. 게스트 시간 기준인 `iperf` 및 SystemC의 샘플 주기와 구분했다. 시험 세트의 크기가 달라 OTP별 부팅 속도 비교에 사용할 수 없다.
- 원본 근거는 `verified/matrix-checks.json`, 각 실행의 `report.html`, `results.json`, `target/run-0001/summary.txt`, `commands.jsonl`, `services.txt`, `qbox-*.log`에 있다. QBox 두 대까지 병렬로 실행했고 NVMe 구성에는 별도 128 MiB 디스크를 연결했다. 게스트 검증은 AP·RSE·SI CL0·CL1이 포함된 제품 경로이며 TC397 vMCU는 실행하지 않았다.

### 원인과 변경

- **AP 장치 등록**. 수정 전 `baseline`은 6 PASS, 3 FAIL이다. AP 로그 758행에서 `ethsi1` 대기가 끝나 PTP가 실패한 뒤 777행에서 RPMsg가 채널을 생성했다. AP master와 CL1 client 시험이 함께 실패했다. QVP의 [linuxptp](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-connectivity/linuxptp/linuxptp_4.4.bbappend)는 장치 등록 시 시작한다. [OVS](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/systemd/systemd-ovs-arm-auto-solutions.bbappend)는 이 장치를 기다린다. `ethsi1`과 [콘솔 ttyAMA0](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/systemd/systemd-serialgetty.bbappend)만 장치 대기 시간을 10분으로 늘렸다.
- **CL1 로그**. `diag-nvme`에서 Zephyr 셸과 gPTP SLAVE가 동작해도 시작 로그가 누락됐다. [셸](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/subsys/shell/shell_log_backend.c)은 출력 상태를 설정한 다음 백엔드를 활성화하고 [로거](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/subsys/logging/log_core.c)는 연결 상태를 원자적으로 기록한 뒤 스레드를 깨운다. 공유 Zephyr 코드에 적용된다. `RPMSG Endpoint: ATTACHED` 뒤에도 AP의 첫 메시지를 받기 전에는 송신이 실패할 수 있어 스택·ping·gPTP를 별도로 검사한다.
- **SMCF 전원 도메인**. `baseline`에서 CPU0 OFF 2,603회와 MGI 0~4 각각의 정지 2,603회가 일치했다. [전원 트리](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_power_domain.c#L156)의 마지막 항목이 SYSTOP이다. [서비스](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/smcf_service/src/mod_smcf_service.c#L876)는 DMA용 ATU 설정 이후의 첫 CPU0 ON에서 수집을 시작하고 CPU0 구독을 해제한다. 이후에는 SYSTOP에만 반응한다. 중간 빌드 `fresh`에서 CPU0 OFF 4,757회 동안 모두 정지 0회였으나 첫 `stlm` 활성화는 실패했다.
- **SCMI 주기 변환**. `diag-nvme`의 CL0 로그에서 같은 `rate=0x7d1d`, DE 2개가 585.331407초에는 0 ms, 610.357872초에는 1,000 ms로 계산됐다. [주기 변환](../../hsoc-stack/components/system_mgmt/scp-firmware/module/scmi_telemetry/src/mod_scmi_telemetry.c#L1385)은 D0을 쓰고 PPU 처리 코드는 V0을 쓴다. [FIQ 진입부](../../hsoc-stack/components/system_mgmt/scp-firmware/arch/arm/aarch64/src/arch_exceptions.S#L187)에서 QVP SI0에 한해 Q0~Q31, FPCR, FPSR을 보존한다. [EL2 재현 시험](../../tests/test_scp_fiq_context.py)은 레지스터를 덮어쓰는 콜백과 ERET을 사용한다. 보존 전 실패, 보존 후 통과했다. 당시 중단한 FIQ의 종류는 특정하지 못했다. FIQ당 추가 스택은 528바이트이며 최대 사용량은 측정하지 않았다.
- **8 MiB TCP 부하**. 중간 이미지 `reuse`에서 89.12초에 8 MiB가 출력됐지만 `iperf`의 종료 코드는 124였다. MHUv3 송신 큐 초과가 1,888건 발생했다. [Linux SI remoteproc](../../hsoc-stack/components/primary_compute/linux/drivers/remoteproc/arm_si_rproc.c)은 virtqueue별 미완료 알림을 1개로 제한한다. 그동안 도착한 kick은 완료 시 한 번 더 보낸다. 비동기 전송에는 채널의 고정 `vq_id` 주소를 전달한다. attach·detach와 커널 공용 큐 크기는 그대로다. [전송 시험](../../qa-tests/tests/si_cl1/network/test_hipc_network.py)은 QVP의 해당 전송에만 600초를 허용하며 종료 코드와 수신 완료, 큐 오류를 검사한다.
- **UART 종료 코드**. `reuse`의 `iperf`와 `reuse-2`의 링크 복구 중 `sleep 6`에서는 명령 종료 코드 바로 뒤에 커널 출력이 붙었다. 전자는 실제 124를 수신한 뒤 실행기를 중단했고 후자는 실제 0임에도 300초 대기 만료로 실패했다. [QBox 실행기](../../qa-tests/test_automation/targets/qbox/networking.py)는 종료 코드 뒤에 명시적인 구분자를 붙인다. 현재 명령의 고유 표식과 구분자가 모두 필요한 조건에서 0과 124를 재현했다.
- **CL1 셸 송신**. 중간 이미지 `final/release-2`는 `pfdi run 1`에서 성공 통계 뒤 셸 프롬프트가 없었고, `final/reuse`는 `pfdi run 3`의 명령 에코 이후 응답이 없었다. 각각 11 PASS·1 FAIL과 22 PASS·1 FAIL이다. [Zephyr 셸 UART](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/subsys/shell/backends/shell_uart.c)의 TX 인터럽트 처리 중 빈 버퍼 판정과 `tx_busy` 해제 사이에 다른 코어가 송신을 요청할 수 있다. 실패 순간의 인터리빙은 확인하지 못했다. [QVP 보드](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr_hsoc_src/boards/hsoc/apollo_qvp_safety_island_c1/apollo_qvp_safety_island_c1_defconfig)에만 `CONFIG_SHELL_BACKEND_SERIAL_FORCE_TX_BLOCKING_MODE=y`를 설정해 셸 출력을 동기식으로 전환했다. RX 인터럽트와 지연 로그는 유지했다. 명령 재전송이나 임시 프롬프트 요청 없이 판정한다.

### 시험별 근거

- QVP CL1 셸 송신 설정까지 반영한 `uart-build.log`의 Yocto 증분 빌드는 9,260개 태스크 성공, 기존 강제 configure 관련 경고 2개다. QBox와 libqemu는 기존 네이티브 빌드 디렉터리를 재사용했다. 서명과 RSE 플래시 생성을 다시 수행했다. `verified/release.sha256`에서 최종 CL0, CL1, RSE 플래시, WIC의 SHA-256 앞 12자리는 각각 `11d3e3a927d8`, `80b90434c263`, `a2a8f0000170`, `edf71144bd6c`이다. 루트 파일시스템의 서명된 `arm_si_rproc.ko` 해시 앞 12자리는 `a3b53f862628`이다. 임시 SCMI 진단 출력은 제거했다.
- **모델·단위 시험**. [SystemC](../../hsoc-stack/tools/qbox-platform/tests/components/host_smcf_mgi/sampling.cc)는 125 MHz에서 8,000,000주기마다 SMD의 DMA 6회와 IRQ를 확인하고 비활성화 뒤 추가 DMA가 없는지 검사했다. QBox 네이티브 시험 81건, SCP 서비스 64건과 SMCF 데이터 90건, EL2 시험 1건, Zephyr native_sim의 `log_backend_init` 1건이 통과했다. QA 호스트 시험은 565 PASS, 별도 VK-GL-CTS 로그가 필요한 1건은 SKIP이다.
- **고정 입력 진단**. `diag-nvme`의 재활성화 후 SMD 입력 `0x03020100,0x07060504,0x0b0a0908`에서 SCP가 출력한 115묶음 모두 0~11이었다. `SCMI_TLM_GET_SHMTI_LIST`로 찾은 공유 메모리의 TDCF 두 프레임은 시작·끝 시퀀스가 각각 218, 284로 일치했고 두 DE의 시각은 791971127704에서 832293188048로 증가했다. 두 시점 모두 TDCF와 Linux `stlm`이 최댓값 11, 정수 평균 5를 반환했다. CLI와 TDCF를 순차로 읽었으므로 같은 프레임의 시각 일치 여부는 검증하지 않았다. 이 진단 실행은 첫 활성화·CL1 로그·ping 문제로 7 PASS, 3 FAIL이었다. AP PFDI에도 네 코어의 타임아웃이 기록됐다.
- **읽기 거부**. 커널 변경 전 이미지의 `release` 23 PASS와 `nvme` 16 PASS에도 각각 22회와 2회 `FWK_E_DATA`가 있었다. [공유 버퍼 읽기](../../hsoc-stack/components/system_mgmt/scp-firmware/module/smcf/src/smcf_data.c#L603)는 복사 전후의 식별자와 유효성을 검사해 10회 안에 일관된 데이터를 읽지 못하면 거부한다. [서비스 시험](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/smcf_service/test/mod_smcf_service_unit_test.c)은 실패한 읽기에서 캐시·시각·시퀀스를 보존하고 다음 정상 알림에서 갱신되는 것을 확인했다. 거부된 읽기 수로 유실된 DMA 프레임 수를 추정할 수 없다.
- **범위**. SYSTOP OFF→ON은 SCP 단위 시험에서만 모의했다. 기존 FVP `gic-v23/fvp-qa`와 `fvp-final` 모두 MGI 0 시작 1회, 정지 0회이고 CPU0 OFF 자체가 없었다. QVP와 같은 idle 조건의 FVP 대조, 모든 게스트 DMA·IRQ의 무손실, 물리 센서 정확도는 입증하지 않았다.

## 권장 순서와 완료 조건

1·2단계에는 초기 조사 근거와 확인 절차를 남겼다. 3단계에는 수정한 모델과 검증 결과를 기록했다.

### 1. CL1 준비와 ethsi1 지연을 먼저 재현한다

`qvp-standard`의 `qbox-safety-island-cl1.log`에는 네 코어의 OoR과 셸까지 나온다. [실행기가 확인하는](../../scripts/run/run_qbox_apollo_fvp_full.py#L148) `PFDI Agent setup complete`, `PFDI service ready`, `si_net_init: Network interface configured`, `RPMSG Endpoint: ATTACHED`는 빠졌다. AP 로그 746행에서 virtio6가 등록됐고 758~759행에서 ethsi1 대기 만료와 PTP 의존성 실패가 발생했다. 764행에서 ethsi1 채널이 생성됐다. CL1 로그 누락만으로 서비스가 정지했다고 단정할 수 없다.

1. 동일 바이너리와 복제 WIC를 쓰고 기본 장치에서 새 OTP와 재사용 OTP를 각각 반복한다. 이후 NVMe 한 가지 조건만 바꾼다. 호스트 부하와 모델 시각은 분리해 기록한다.
2. 각 실행에서 CL1 UART 수집 상태, PFDI 코어별 보고, remoteproc attach, RPMsg endpoint, ethsi1 등록, ptp4l 기동의 순서를 맞춘다. CL1 UART와 실제 Linux 장치 상태를 함께 확인한다.
3. [HIPC](../../qa-tests/tests/si_cl1/network/test_hipc_network.py), [gPTP](../../qa-tests/tests/ap/network/test_cfg2_services.py), [CAM](../../qa-tests/tests/si_cl1/safety/test_cam.py), [CL1 PFDI](../../qa-tests/tests/si_cl1/safety/test_cluster_pfdi.py)를 같은 제품 구성에서 순차 검증한다. 제안 기준은 조건마다 3회 연속으로 필수 표식 충족, 실패 유닛 0, 양방향 통신, gPTP 동기 및 복귀, 감시 누락 0이다. 대기 시간을 조정하기 전에 어느 단계가 늦었는지 확정한다.

### 2. SMCF 전원 조건을 확인하고 텔레메트리 연속성을 검증한다

[설계](../../arm-zena-css/documentation/topics/design/smcf.md#L59)는 PD_SYSTOP ON 이후 샘플링을 시작한다. [SCP 서비스](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/smcf_service/src/mod_smcf_service.c#L992)는 수정 전 정적 인덱스 `PD_STATIC_DEV_IDX_SYSTOP`을 직접 구독했다. [실제 SYSTOP 번호](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/include/si_pd_layout.h#L18)는 AP와 SI 도메인 수를 더해야 한다. 현재 0번은 CPU0이다.

- `qvp-standard`의 CL0 로그 280~291행에는 CPU0 OFF·ON 전후로 MGI 0~4가 모두 정지·재시작한다. 전체 로그에서 CPU0 OFF 통지는 1,493회였다. 재시험에서도 OFF 1,180회와 MGI 0 정지 1,180회를 확인했다. 샘플 유실 건수나 stlm 실패와의 인과는 아직 알 수 없다.
- [기존 부팅 제약](../qbox-fvp-emulation-project.md#L178)상 모니터 DMA용 ATU 준비도 필요하다. SYSTOP ON과 ATU 준비를 모두 확인하고, CPU0만 idle에 들어갈 때는 수집이 계속되는지 확인한다. [rdaspen SCP](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/rdaspen/module/smcf_service/src/mod_smcf_service.c)에도 같은 구독 방식이 있어 FVP에서 동일 조건을 먼저 대조한다.
- [고정 샘플](../../hsoc-stack/tools/qbox-platform/tests/components/host_smcf_mgi/sampling.cc)에서 **SCP가 해석한 32비트 값** 12개가 0~11이면 [계산 결과](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/telemetry_client/src/telemetry_client_metrics.c)는 max 11, avg 5다. 이 값을 SHMTI와 Linux까지 비교한다. 한 DE만 중지했을 때 나머지 DE와 원본 샘플은 계속 진행해야 한다.

<a id="ssu-results"></a>

### 3. SSU 외부 출력과 상태 전이

[SSU 설계](../../arm-zena-css/documentation/topics/design/ssu.md#L29)와 [레지스터 설명](../arm_zena_css_dev_guide/09-programmers-model-for-zena-css.md#L20858)을 기준으로 확인했다. 기존 모델은 오류 상태를 지우면 ERRC에서도 SAFE로 바뀌고 ERRN과 ERRC 모두 리셋 원인으로 기록했다. [수정한 모델](../../hsoc-stack/tools/qbox-platform/systemc-components/zena_ssu/include/zena_ssu.h)은 내부 상태, 4비트 ESM 값, 리셋 요청을 분리한다. [배선 및 출력 표](../qbox-fvp-emulation-project.md#cfg2-cl0-ssu-상태와-리셋)에 각 경로를 정리했다.

| 입력 | Apollo FVP Cfg2 11.32.5의 CL0 레지스터 | QVP 모델에서 확인한 동작 |
|---|---|---|
| 초기화와 `sw_safe` | TEST → SAFE | ESM 1 → 2, 리셋 요청 없음 |
| Root FMU 1번 비치명 입력 | `NCR_EN=0`이면 SAFE 유지, 허용 시 ERRN과 `ERR_STATUS=0x40001001` | 내부 ERRN, ESM은 SAFE 유지. 소프트웨어가 ERRN을 보고하면 ESM 4 |
| FMU 승인과 SSU W1C | FMU 레코드와 SSU 레코드는 각각 지운다. SSU 레코드는 0, FSM은 ERRN | FMU 입력 직후 첫 `sw_safe`는 ERRN 유지, 두 번째는 SAFE. 소프트웨어가 직접 설정한 ERRN은 한 번에 SAFE |
| Root FMU 0번 치명 입력 | ERRC, W1C 뒤 `sw_safe`와 `sw_errn` 모두 ERRC 유지 | 즉시 ESM 8. [RGM](../../hsoc-stack/tools/qbox-platform/systemc-components/zena_reset_ctrl/include/zena_reset_ctrl.h#L216)은 원인을 기록하고 비트 24에 따라 AP 리셋을 제어 |
| 시스템 리셋 | TEST, 오류 레코드 0 | [Root FMU 다음에 SSU 초기화](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/fabric/reset.lua). AP 단독 리셋 배선에는 SSU가 없다 |

- **레지스터**. [Iris 시험](../../scripts/test/probe_ssu_iris.py)의 16개 지점이 모두 일치했다. 일회용 Apollo FVP를 `--iris-server --iris-port <port>`로 정지 상태에서 시작하고 `python3 scripts/test/probe_ssu_iris.py --iris-python <Iris/Python> --port <port>`를 실행한다. 모델 전체를 리셋하므로 사용 중인 세션은 피한다.
- **모델**. Yocto `qbox-apollo-qvp-native` 빌드 1,390개 태스크 성공, 플랫폼 CTest 81/81. [SSU](../../hsoc-stack/tools/qbox-platform/tests/components/zena_ssu/zena_ssu-tests.cc), [FMU](../../hsoc-stack/tools/qbox-platform/tests/components/zena_fmu/zena_fmu-tests.cc), 리셋 제어기, NI-710AE 연동, 런타임 스냅샷 시험은 각각 세 번 더 통과했다. 호스트 Lua·진단 검사 29/29, 전체 맵 검사 98/98다.
- **게스트 진단**. Apollo FVP와 QVP의 기존 4코어 `nexios-image`를 각각 부팅했다. [SCP 진단](../../qa-tests/tests/si_cl0/safety/test_safety_diagnostics.py)은 양쪽 모두 pytest 1건, 내부 Unity SSU 1/1과 FMU 21/21 통과다. CL0에서 읽은 SSU 상태는 SAFE → ERRN → SAFE → ERRC → ERRC였다. 마지막 값은 소프트웨어가 다시 SAFE를 요청한 결과다.
- **게스트 오류 주입**. ERRC가 다음 시험에 남지 않도록 플랫폼별로 두 번째 부팅을 사용했다. [CMN 및 SI GIC 주입](../../qa-tests/tests/si_cl0/safety/test_ras_injection.py)은 양쪽에서 각각 11/11 통과했다. CMN HN-S NS 정정 오류 1건과 SI GIC 정정 오류 5건에서 ERRN, SI GIC 비정정 오류 5건에서 ERRC를 읽었다. CMN 및 SI GIC SPI 비정정 사례에서는 Linux의 새 CPER도 확인했다. 기본 진단과 합쳐 플랫폼당 pytest 12건이며 실패, 건너뜀, 실행 오류는 없다.
- **판정 한계**. FVP Iris에서 ESM 외부 핀을 관측하지 못했다. ESM과 AP 리셋 신호는 SystemC 시험 결과다. 별도 탐색에서 `ERR_CTRL.ED=0`을 읽은 뒤에도 FVP가 FMU 입력을 수용했다. QVP는 [개발자 가이드의 ED 정의](../arm_zena_css_dev_guide/09-programmers-model-for-zena-css.md#L20716)에 따라 FMU 입력을 차단한다. 키 없이 `SYS_CTRL`을 쓴 경우에도 FVP는 `ERR_STATUS=0x200`을 반환했고 기존 QVP 모델은 V와 SERR도 설정한다. 두 조건은 기본 설정 `ED=1`과 올바른 키를 사용한 16개 비교에서 제외했다.

원본 증거는 `build/qbox-apollo-qvp/ssu-20261229-170729/`에 보관했다. `input.sha256`에 실행물 해시를 기록했다. QVP WIC는 `edf71144bd6c`, SSU 모듈은 `7f64de760257`, FVP WIC는 `5733f9af818a`로 시작한다. 두 플랫폼은 각자 배포된 펌웨어를 사용했다. 이번에 다시 빌드한 대상은 QVP 네이티브 모델이다. `iris-ssu.log`, `do_check.log`, `ctest-focus.log`와 `fvp/`, `qvp/`, `fvp-ras/`, `qvp-ras/` 각각의 `results.json`, `target/run-0001/` 아래 CL0 UART를 대조했다. `compare.log`에 양쪽의 상태 순서가 있다. QVP 실행기 `summary.txt`의 `safety_diagnostics_probe`는 `requested=false`로 별도 프로브를 실행하지 않았다. pytest가 UART로 직접 실행한 `test ssu`와 `test fmu`는 `commands.jsonl`에 남는다.

<a id="sbistc-results"></a>

### 4. SBISTC 코어별 watchdog과 FMU 경로

[설계 문서](../../arm-zena-css/documentation/topics/design/sbistc.md#L62)의 코어별 `FREQ × 32` 주기를 [apollo_sbist](../../hsoc-stack/tools/qbox-platform/systemc-components/apollo_sbist/include/apollo_sbist.h)에 구현했다. [AP 배선](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/safety.lua#L131)은 클러스터마다 4개 코어를 연결한다. AP cold reset 및 시스템 리셋에서 만료 예약을 취소한다.

#### Apollo FVP Cfg2 11.32.5 측정

일회용 FVP를 정지하고 Iris의 AP CPU0 `Physical Memory (Secure)`에서 `0x140100000 + cpu × 0x10000`에 64비트로 접근했다. 초기 `FREQ=160`, `STATUS=0`, `SIDR=0x41000000`이다. 각 코어의 FCTLR에 `(FREQ << 32) | STATUS`를 기록한 뒤 모델을 실행·정지하며 마지막 실행 상태와 최초 FAIL 사이의 시뮬레이션 시간 구간을 구했다. 호스트 경과 시간은 사용하지 않았다.

| CPU | FREQ | 시작 STATUS | FVP 만료 관측 구간(ms) | QVP 계산값(ms) |
|---|---:|---:|---:|---:|
| 0 | 250000 | 1 | 63.89506 ~ 64.99934 | 64 |
| 1 | 500000 | 2 | 127.67203 ~ 128.55303 | 128 |
| 2 | 750000 | 1 | 190.22467 ~ 193.96199 | 192 |
| 3 | 1000000 | 2 | 252.85091 ~ 256.47065 | 256 |

네 구간 모두 125 MHz에서 한 단위당 256 ns로 계산한 값과 일치한다. 같은 FREQ로 `1 ↔ 2`를 전환하거나 FPIR를 기록하면 원래 만료 시각이 유지된다. FREQ 변경은 재시작, STATUS 0·3·5는 중단이다. 만료 시 `STATUS=4`, `FFMIR=1`이 되며 FREQ와 FPIR는 유지된다.

[CL0 SCP 매핑](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_sbistc.c#L61)과 대조했다. CL0 CPU0에서 bank 1의 `0x2a520010 + 0x40 × node`를 읽으면 만료 시 DEADLCK 노드 `190 + cpu`와 EQ_FAIL 노드 `210 + cpu`가 모두 유효해진다. 소프트웨어가 직접 4를 기록하면 EQ_FAIL만 발생한다. QVP는 `device_fault_socket`으로 정규 입력을 펄스 형태로 전달하고 승격 정책은 SCP 설정에 따른다.

#### 시험별 판정

- **모델**. [SystemC 연동 시험](../../hsoc-stack/tools/qbox-platform/tests/components/apollo_sbist/apollo_sbist-tests.cc)에서 만료 직전·경계·직후, 독립·동시 만료, 갱신, 중단, 재시작, 리셋, CPU15 매핑을 확인했다. 기본 bank 1 상태는 `0x60001001`, 승격 설정 후에는 `0x40081001`이다. 각 입력의 카운터는 한 번 증가한다. Root FMU record 0과 SSU ERRC(8), 상태 승인 후 재발하지 않는 동작까지 확인했다.
- **빌드와 회귀**. Yocto `qbox-apollo-qvp-native` 1,390개 태스크 성공, 플랫폼 CTest 81/81 통과다. SBISTC·FMU·SSU·통합 시험은 각 3회 추가 통과했다. 호스트 배선·PFDI 52건과 맵 98건도 통과했다. QA 호스트 시험은 567건 통과, 별도 VK-GL-CTS 로그가 필요한 시험 1건 SKIP이다.
- **Apollo FVP·QVP 게스트 비교**. Cfg2 4코어 `nexios-image`에서 각각 pytest 4/4와 PFDI 세부 검사 7/7이 통과했다. [SCP CLI 시험](../../qa-tests/tests/si_cl0/safety/test_sbistc.py)은 단일 실행과 3회 반복에서 매번 32개 노드가 한 번씩 처리되는지 확인하고 잘못된 명령의 E_PARAM을 검사했다. 각 플랫폼에서 직접 주입 128건이 확인됐다. 구성된 노드에는 비활성 코어 번호도 포함된다.
- **PFDI 강제 오류**. [AP 시험](../../qa-tests/tests/ap/safety/test_primary_pfdi.py)은 이전 CLI 기록을 배제하고 새 UART 로그를 확인했다. 양쪽 모두 TF-A가 CPU0~3에서 직접 FAIL을 기록했다. SCP에서 EQ_FAIL 210~213 각 1건, DEADLCK 0건, SSU ERRC 4건을 확인했다. 양쪽 펌웨어 모두 `Stub firmware detected`를 출력하므로 이 결과는 오류 전달 경로에 한정한다.
- **QVP 전체 시스템의 watchdog 만료**. 제품 펌웨어를 그대로 사용하고 별도 부팅에서 시험용 TLM 생성기를 AP 라우터에 연결했다. U-Boot 진입과 SCP의 FMU 구독을 확인한 뒤 CPU0부터 CPU3까지 순서대로 `FREQ=250000`과 STATUS 1 또는 2를 기록했다. 63,999,999 ns에서 4개 모두 실행 중이었고 64,000,000 ns에서 FAIL과 FFMIR 1을 관측했다. SCP가 190~193 및 210~213을 한 번씩 처리하고 SSU ERRC를 8회 기록했다. 코어에 따라 두 오류의 로그 순서가 달라 노드별 발생 횟수로 판정했다. 오류 처리 후 Linux 로그인 프롬프트까지 도달했다. 이 부팅에서는 추가 로그인 후 시험을 실행하지 않았다.

원본 증거는 `build/qbox-apollo-qvp/sbistc-20261229-173907/`에 있다. `iris/long.log`, `iris/switch.log`, `iris/sweep4.log`에 관측값을, `input.sha256`에 실행물 해시를 기록했다. `tlm/`은 이 시험에서만 사용한 생성기와 Lua 설정이다. `qvp-watchdog/qbox-platform.log`와 `qvp-watchdog/qbox-safety-island-cl0.log`에서 타이머와 SCP 기록을 대조할 수 있다. QVP와 FVP는 기존 제품 WIC와 펌웨어를 사용했다. 새 QVP 모듈의 SHA-256은 `cae3c3510b34`로 시작한다.

비교 시험은 `qa-tests/`에서 아래와 같이 실행한다. 두 플랫폼을 독립적으로 부팅한다. 이번 실행의 보고서는 증거 디렉터리 안의 `qvp/report.md`와 `fvp-pfdi/report.md`에 있다.

```sh
for machine in apollo-qvp apollo-fvp
do
    python3 -m pytest --platform="$machine" --image=product --boot-timeout=1800 -v \
        tests/si_cl0/safety/test_sbistc.py tests/ap/safety/test_primary_pfdi.py
done
```

**판정 한계**. FVP에서 리셋 후 실행을 재개한 별도 시험은 Iris 정지 요청이 시간 초과됐다. QVP의 리셋 중 타이머 취소는 SystemC에서 확인했다. FREQ 0은 QVP에서 다음 delta에 만료되도록 모델링했고, FVP에서는 실행 재개 후 만료된 상태까지만 관측했다. 물리적 신호 폭, 클러스터 E_CPU_CSR 별도 관측 창과 실제 STL 고장 검출률은 검증하지 않았다.

<a id="tfp-results"></a>

### 5. AP Transient Fault Protection 오류 전달

[TFP 표](../../arm-zena-css/documentation/topics/design/tfp.md#L79)는 IERR 0~12를 DSIDE부터 AXIS_BRIDGE까지로 설명한다. [TF-A](../../hsoc-stack/components/primary_compute/trusted-firmware-a/plat/arm/board/automotive_rd/platform/apollo_qvp/ras/apollo_qvp_ras.c#L22)와 [SCP](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/ras_handlers/src/ap_ras_handler.c#L20)는 모두 4를 빼서 4~16을 해석한다. 예를 들어 원시값 12는 문서에서 AXIS_BRIDGE이고 두 펌웨어에서는 RENAME이다. [RD-Aspen TF-A](../../hsoc-stack/components/primary_compute/trusted-firmware-a/plat/arm/board/automotive_rd/platform/rdaspen/ras/rdaspen_ras.c#L23)도 같은 오프셋을 쓴다.

**부호화 판단**. [v2.3 원본 패치](../../arm-zena-css/yocto/meta-zena-css-bsp/recipes-bsp/trusted-firmware-a/files/fvp-rd-aspen/0016-feat-rdaspen-Add-implementation-of-Transient-Fault-P.patch#L56)에도 오프셋 4가 있다. 실제 TFP 오류를 관측하기까지 QVP는 원시 5비트를 그대로 전달하고 펌웨어의 기존 4~16 해석을 유지한다. TF-A와 SCP는 SERR와 IERR를 각각 한 바이트로 읽어 상위 비트가 있는 값이 유효한 코드로 잘못 분류되지 않도록 했다.

**Apollo FVP Cfg2 11.32.5**. Iris에서 AP0의 `MIDR_EL1=0x410fd890`과 레코드 1의 `ERXFR=0x10a9a2`, `ERXPFGF=0x40000062`를 읽었다. BL31 이후 `ERXCTLR=0x20000010d`로 ED·UI·FI·CFI·TFPEN이 켜져 있었다. U-Boot에서 일반 UC를 설정하자 `ESR_EL1=0xbe000211`이 관측됐다. 정지 시점에 AP와 CL0가 읽은 상태는 모두 `0x12`로 V가 0이었다. 상태 레지스터에 값을 직접 써도 유효한 TFP 레코드를 생성할 수 없었다. 이 결과로 실물의 IERR 오프셋을 판정할 수 없다.

**QVP 동작**. [QEMU](../../hsoc-stack/tools/qemu/target/arm/helper.c#L4787)는 코어 레코드 1의 UC 만료 시점에만 선택한 자극을 적용한다. ED와 TFPEN이 켜지면 V=1, UE=1, UET=0, SERR=`0x1a`와 IERR를 기록하고 SError를 올린다. FI가 켜져 있으면 [PPI 17](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/cpu.lua#L49)로 연결된 FHI도 올린다. [QBox](../../hsoc-stack/tools/qbox-platform/systemc-components/apollo_cpu_ras/include/apollo_cpu_ras.h)는 AP가 상태를 지운 뒤에도 SCP가 W1C할 때까지 원래 레코드를 유지한다. TF-A의 기존 진단은 상태를 지운 뒤 다시 읽어 원인을 놓쳤다. FHI에서는 해제 전의 값을 검사하고 SError가 먼저 처리되면 AP 리셋 요청 전에 검사한다.

#### 시험별 판정

결과 위치는 `build/qbox-apollo-qvp/tfp-20261229-1811/`이다. [재현 명령](../../qa-tests/PORTING-v2.3.md#cfg2-tfp)과 함께 변경 전 `before.sha256`, 첫 빌드 `after.sha256`, 재빌드 `updated.sha256`, PFDI 수정 후 `final.sha256`을 보관했다.

| 구간 | 관측 결과 | 근거 |
|---|---|---|
| Apollo FVP | 일반 UC와 제어 비트 관측. 자연 발생 TFP의 코드 매핑 미확정 | `iris/{core,bootctl,uc2,status,mirror,raw}.log` |
| A720AE EL3 | [TCG 시험](../../hsoc-stack/tools/qemu/tests/tcg/aarch64/system/a720ae-ras-uc.S)에서 일반 UC와 원시 0~31의 상태, ESB·SError 및 W1C 확인. ED 또는 TFPEN 단독 설정 시 억제. 입력 -2와 32 거부 | `tcg.log`, `sweep.log` |
| FHI 출력 | QTest로 실제 TCG 실행의 `ras-fault-interrupt` 관측. FI=1이면 주입·해제·재주입에 따라 상승·하강·상승, FI=0이면 전이 0건 | `irq.py`, `irq.log` |
| SystemC | [코어 2의 SI 레코드](../../hsoc-stack/tools/qbox-platform/tests/components/apollo_cpu_ras/apollo_cpu_ras-tests.cc#L120)에 0·4·12·16·17·31 전달. 바이트 읽기, AP 해제 후 보존, 클러스터 IRQ와 SCP 해제 확인 | `ctest.log` |
| TF-A·SCP 진단 함수 | 각 소스의 진단 함수를 호스트로 분리해 IERR 256개, TFP 이외 SERR 255개, V=0 한 건씩 검사. 각 512건 통과 | `decoder.py`, `decoder.log` |
| 빌드·호스트 | Yocto 2,633개 태스크와 후속 TF-A·SCP 배포 각 2,081개 태스크 성공. 플랫폼 81/81, CPU RAS·FMU·SSU 각 3회, SI0 25건, 호스트 102건, 맵 98건 통과. QA 575건 통과, VK-GL-CTS 도구 부재로 그래픽 1건 SKIP | `build.log`, `fw2.log`, `fw3.log`, `fw4.log`, `native-check.log`, `scp-host-tests.log`, `root-tests-clean.log`, `full-map-validation.json`, `qa-validated3.log` |
| 실제 부팅 입력 | 최종 두 실행 모두 RSE 플래시 `0x5c000`의 서명된 SCP와 AP 플래시 `0x7000`의 FIP가 배포본과 일치. 각각 DM·SE 전환을 거쳐 독립된 64 KiB OTP를 생성했고 배포 OTP는 0바이트 유지 | `flash-final.log` |

**첫 게스트 실행**. 두 실행 모두 일반 CE·DE, 반복 10회, 복합 주입과 저널 검사를 마쳤다. 치명적 오류 이후 복구 조건을 만족하지 못해 중단했다. 이 실행은 PASS 집계에서 제외한다.

- `tfp/`에서 주입 명령은 성공했지만 오류 레코드와 SError 없이 기존 셸로 돌아왔다. QVP는 PSCI CPU ON에서 RAS를 설정하지만 전원 차단형 유휴 상태에서 돌아올 때는 복원하지 않았다. [FVP와 같은 복귀 처리](../../hsoc-stack/components/primary_compute/trusted-firmware-a/plat/arm/board/automotive_rd/platform/apollo_qvp/apollo_qvp_bl31_setup.c#L121)를 추가해 CSS 복귀 후 OFF였던 코어만 다시 설정한다.
- `generic/`은 CPU1의 `0x60000000` 및 SCP 해제, RSE 응답까지 도달했다. OFF 통지는 0·2·3·3 순이었고 CPU1의 PFDI 감시가 만료됐다. SCP의 `Warm reset complete` 메시지 이후 BL2가 시작되지 않았다. [SCP 복구 처리](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/si0_platform/src/mod_si0_platform.c#L1369)에서 물리 PWSR 확인 뒤 기존 watchdog 경로와 같은 정책 요청 및 PPU 강제 OFF 완료 보고를 사용한다. 이 API는 대기 중인 정상 종료 요청을 취소하고 전원 도메인에 상태를 다시 보고한다.

**검증 중 수정**. [DT 시험](../../tests/test_qvp_ras_dt.py)은 삭제된 Saturn 보드 대신 4코어 `apollo-qvp.dts`를 컴파일해 AP와 SI의 CPER 영역과 SPI 57·58을 확인한다. 첫 TFP 실행은 전달 인자 뒤로 `--out-dir`이 이동해 디스크 복사본과 로그가 별도 디렉터리에 생성됐다. [세션 실행기](../../scripts/run/qbox_board_session.py)는 해당 옵션을 `--` 앞에 두도록 수정하고 회귀 시험을 추가했다. SSH 감시 타이머가 채널을 닫았을 때 종료 코드 125로 오판하는 경우도 기한을 먼저 검사해 124로 기록하도록 고쳤다. 관련 시간 초과 시험 두 건은 8회 연속 통과했다.

**두 번째 실행**. `tfp-fixed/`와 `generic-fixed/` 모두 CPU1에서 의도한 원시값을 관측했고 AP가 다시 기동했다. TF-A가 네 코어의 OoR 성공을 기록했지만 SCP는 네 건 모두 `Received OoR PFDI status … after Onl PFDI status`로 거부했다. 이 시점에서 두 시험을 중단하고 `pre-pfdi.log`에 실패를 남겼다. RAS만 [공통 초기화 경로](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/si0_platform/src/mod_si0_platform.c#L1301)를 건너뛰고 있었다. RSE 응답 이후 각 코어에 [기존 PFDI 재시작 API](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/pfdi_monitor/src/mod_pfdi_monitor.c#L332)를 적용했다. QA는 새 부팅의 TF-A 네 코어 결과와 SCP 거부·시간 초과를 함께 검사한다.

#### 최종 QVP Product 시험

기존 4코어 Cfg2 제품 WIC를 사용하고 모델과 TF-A·SCP, 플래시를 다시 빌드했다. `qa-tests`에서 위 재현 명령에 `--boot-timeout=2700`을 지정하고 두 세션을 병행했다. 아래 시간은 프로비저닝, 오류 주입, 웜 리셋과 재로그인을 포함한 호스트 실행 시간이다.

| 시험 | 판정 | 주입 코어와 오류 상태 | 결과 파일 |
|---|---|---|---|
| 일반 UC | PASS, 936.41초 | CPU3. SCP `0x60000000 → 0`, TFP 진단 없음 | `generic-final/report.html` |
| TFP IERR 16 | PASS, 955.73초 | CPU0. TF-A와 SCP 모두 `0x6000101a`, `AXIS_BRIDGE` 각 1회. SCP 해제 후 0 | `tfp-final/report.html` |

두 실행 모두 CE·DE, CE 10회 반복, 복합 주입과 rasdaemon 저널 검사를 통과했다. 각각 TF-A에서 PPI 17 수신 14회를 확인했다. 치명적 오류는 SError로 EL3에 도달했고 `ESR_EL3=0xbe000211`이었다. TFP 자체의 추가 PPI 수신은 관측되지 않았다. FI에 따른 FHI 출력은 위 QTest에서 확인했다.

SCP의 SSU ERRC 진입과 W1C, RSE의 BL2 재적재 통지, AP의 웜 리셋 증후군, 네 코어 OoR 성공 및 전원 켜짐 통지를 확인했다. 재기동 후 SCP의 PFDI 보고 거부와 AP 감시 만료는 두 실행 모두 0건이다. U-Boot와 Linux를 거쳐 각각 두 번째 로그인과 셸 명령까지 성공했다. 실행별 `target/run-0001/`에서 아래 UART 행을 확인할 수 있다.

| 실행 | `qbox-secure-console.log` | `qbox-safety-island-cl0.log` | `qbox-primary-console.log` |
|---|---|---|---|
| 일반 UC | 251~266 | 16935~16962 | 2346 주입 성공, 2400 Linux, 3307 재로그인 |
| TFP | 251~268 | 17265~17293 | 2356 주입 성공, 2410 Linux, 3347 재로그인 |

두 세션의 하위 실행기 `result.json`에는 `qbox_platform_failed:-15`가 남는다. 재로그인 뒤 마지막 두 완료 명령까지 반환 코드 0을 받은 뒤 pytest가 지속 실행 세션을 SIGTERM으로 종료했다. `board-session.json`은 signal 15와 STOPPED, `target-cleanup.json`은 PASS와 잔여 PID 0개를 기록했다. `verification.log`에 대조 결과를 남겼다.

실제 플립플롭 패리티 검출, 물리적 오류 검출률과 인터럽트 도착 순서는 이 기능 시험의 판정 대상에서 제외한다.

<a id="si-ni-results"></a>

### 6. NI-710AE 요청자와 SI GIC 경로

#### 요청자 식별 근거

[Arm 설계](../../arm-zena-css/documentation/topics/design/ni710ae_apu.md#L217)와
[RSE APU 표](../../hsoc-stack/components/system_mgmt/rse-fw/platform/ext/target/arm/rse/automotive_rd/apollo-qvp/ni_710ae_nci_apu_config.c#L35)는
SI_MIN 32와 SI_MID 34를 정의한다. AP Expansion과 Peripheral의 공유 SRAM은 두 ID를 모두 명시한다.
[SCP Primary NI](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_ni_710ae.c#L102)에서
CL0 MM은 ASNI 0, CL1 MM은 ASNI 2다. 설치된 Cfg2 FVP의 `salus_ic_elem_pri_mid.yaml`
541, 932~941, 1323~1324, 1475~1476행에서 두 MM 마스터가 같은 MA·PA ATU를 사용하며
`ni710AE_smd.yaml` 378행에서 SI 인입이 하나인 것을 확인했다. FVP 내부의 APUID 결합식은 실측하지 못했다.

[공유 SI ATU 경로](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/fabric/host_ni710ae.lua#L99)를 유지했다.
CL1의 네 CPU가 제공하는 요청 도메인 5는 SMD와 Peripheral 양쪽에서 34로, CL0 도메인 4와 도메인이 없는 SI 트래픽은 기존 32로 판정한다.
서로 다른 클러스터의 CPU 번호는 중복될 수 있다. RSE 62, AP 0, SMB 16은 그대로다. DSU 4곳은
[설계상 탐색 전용](../../arm-zena-css/documentation/topics/design/ni710ae_apu.md#L371)이다.

#### 모델과 펌웨어

- [APU 게이트](../../hsoc-stack/tools/qbox-platform/systemc-components/host_ni710ae_apu_gate/include/host_ni710ae_apu_gate.h)와
  [NCI](../../hsoc-stack/tools/qbox-platform/systemc-components/host_ni710ae_nci/include/host_ni710ae_nci.h)는 공유 HIPC DMI를 내주기 전에 같은 정책 잠금 안에서 매 4 KiB 페이지의 두 ID 권한을 모두 확인한다.
  거부 기록은 정책에 사용한 APUID를 보존한다. 기존에는 상위 트랜잭션의 요청자 ID로 덮어썼다.
- [컴포넌트 시험](../../hsoc-stack/tools/qbox-platform/tests/components/host_ni710ae_nci/cfg2.cc#L287)은
  PRID0가 기본 권한을 제공하는 SMD SRAM의 초기 설정과 명시 목록만 허용하도록 바꾼 설정을 구분한다.
  MIN 또는 MID만 허용했을 때의 읽기·쓰기, 주소 경계, Secure/Non-secure, 디버그 접근, FMU 기전 10과 정책 변경·리셋에 따른 매핑 회수 및 재획득을 검사한다.
- [CL1 배선](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/si_cl1/system.lua#L52)과
  [SCP View 배정](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_gicx00_multiview.c#L74)에 맞춰
  [Zephyr 셸 명령](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr_hsoc_src/boards/hsoc/apollo_qvp_safety_island_c1/si_irq.c)을 추가했다.
  사용 중인 장치나 이미 pending 상태인 IRQ는 거부한다. 각 만료 뒤 ISR이 장치를 끄고 시험 종료 시 비교값과 오프셋을 복원한다.
  [기존 합성 시험](../../hsoc-stack/tools/qbox-platform/tests/platforms/apollo-si-gic-ae-test.cc)은 View 변경과 pending 회귀에 사용한다.

#### 실행 기록

근거 디렉터리는 `build/qbox-apollo-qvp/si-ni-20261229-1923/`이다.
기존 4코어 QVP Product WIC를 유지하고 `zephyr-demos-cl1`, `firmware-apollo-qvp`, `qbox-apollo-qvp-native`를 빌드했다.
CL1을 재구성한 빌드는 884개 태스크, 펌웨어 및 네이티브 모델 빌드는 2,633개 태스크가 성공했다.
SCP와 CL1의 강제 재구성 경고가 남았다. 서명 입력은 배포 CL1과 같고 1 MiB 서명 이미지가 RSE 플래시 오프셋 `0x15c000`과 일치한다.

| 검사 | 결과 | 근거 |
| --- | --- | --- |
| Lua 구성 및 전체 맵 | 102 PASS, 맵 98개 통과 | `layout.log`, `full-map-validation.json` |
| QBox 플랫폼 | CTest 81/81, 관련 9건은 각 3회 추가 통과 | `log.do_check.final`, `ctest-final.log` |
| QA 호스트 단위 시험 | 577 PASS, 1 SKIP. VK-GL-CTS 스크립트 없음 | `qa-selftest-final.log` |
| QVP Product | **16 PASS**, FAIL·ERROR·SKIP·NOT_RUN 각 0 | `recheck/report.html`, `recheck/results.json`, `recheck/junit.xml` |

#### 최종 QVP Product 결과

[실행 방법](../../qa-tests/PORTING-v2.3.md#cfg2-si-cl1-타이머와-워치독)에 따라 빈 OTP에서 시작했다.
호스트 기준 293.64초는 프로비저닝부터 시험 종료까지 걸린 시간이다. 아래 로그는 `recheck/target/run-0001/`에 있다.

| 검사 | 판정 | 관측값 |
| --- | --- | --- |
| [RSE NI 탐색 및 설정](../../qa-tests/tests/rse/boot/test_ni710_nci_discovery.py) | 9 PASS | 7뱅크, 순서, 예상 밖 NCI 오류 부재 |
| [CL1 타이머](../../qa-tests/tests/si_cl1/devices/test_timer_irqs.py) | PASS | INTID 33 두 번. `CNTP_CTL=5`에서 0으로 해제. 두 번 모두 pending 0 |
| CL1 워치독 | PASS | INTID 36 두 번. `WCS=3`에서 0으로 해제. 두 번 모두 pending 0 |
| [HIPC](../../qa-tests/tests/si_cl1/network/test_hipc_network.py) | 4 PASS | 서비스 기동, 두 NI 게이트, Linux RPMsg 스택, 양방향 ping 각 10/10. CL1의 10회 송신 구간 9,113 ms |
| [CL1 셸](../../qa-tests/tests/si_cl1/devices/test_kernel_shell.py) | PASS | IRQ 시험 이후에도 Zephyr 버전 조회 성공 |

`qbox-platform.log`에서 SMD와 Peripheral이 모두 32를 허용했다. 102915~102916행에서는 두 게이트가
CL1의 `0x120000` 접근에 34를 사용했다. HIPC DMI의 물리 범위는 양쪽 모두 `0x100000–0x17ffff`이며
32·34의 Secure 읽기와 쓰기를 함께 검사했다. 실제 거부 조건은 독립 모델 시험에서만 만들었다.

`qbox-safety-island-cl1.log` 121~125행의 ISR 기록과 `qbox-platform.log`의 137,118개 SPI 전이를 대조했다.
INTID 33은 172701~172782행, 36은 173760~174426행에서 각각 View2 상승·하강 두 쌍만 관측됐다.
두 INTID의 View1 백엔드 출력은 0건이다. WS1 리셋, FVP에서의 인터럽트 실행과 물리적 지연 시간 비교는 제외했다.

pytest가 시험을 마친 뒤 세션을 SIGTERM으로 종료했다. `target-cleanup.json`은 PASS, 잔여 PID는 0개다.
배포 OTP는 0바이트로 유지했다. `verification.log`에 CL1과 플래시 해시, NI·IRQ 로그 대조 및 16건의 판정을 남겼다.

#### 재현 중 발견한 사항

- `qvp/report.md`에서 13 PASS, 2 FAIL이었다. CL1 ISR은 두 장치에서 두 번씩 실행됐지만 다른 SPI가 먼저 32,768개 로그를 채워 View 판정이 실패했다.
  AP의 반복 DMI 요청도 Peripheral NI의 4,096개 로그 중 3,813개를 차지했다. SPI 추적 한도를 1,048,576개로 늘리고 첫 허용 기록은 APU·요청자별로 따로 관리한다.
  수정한 네이티브 모델은 추가 빌드 1,390개 태스크와 위 CTest를 통과했다.
- `final/report.md`는 15 PASS, 1 FAIL이었다. UART에 타이머 ISR 두 건이 출력된 시점에
  [런너](../../scripts/run/qbox_apollo_runtime.py#L4801)가 아직 별도 파이프의 SPI 로그를 파일에 쓰지 않았다.
  종료 후 같은 플랫폼 로그의 206162~206163행과 206247~206248행에서 INTID 33의 상승·하강 두 쌍을 확인했다.
  시험은 명령 직전 파일 오프셋부터 최대 15초간 완전한 전이 네 건을 기다린다. `trace-replay.log`에서
  첫 실행의 누락된 전이를 거부하고 두 번째 실행의 완전한 전이를 인식했다. 기존 실행 판정은 유지했다.
- `transport/`는 SI ATU DMI를 끄고 U-Boot 진입을 시도한 진단 실행이다. CL0가 전원 레일 2를 읽을 때
  [PMIC 조회](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/si0_platform/src/mod_si0_platform.c#L970)에서
  `FWK_E_TIMEOUT(-7)`이 발생한 뒤 동기 예외와 RSE의 `SCP is not ready`가 이어졌다. CL1 시험은 실행되지 않았다.
  `transport-solo/`에서는 같은 DMI 설정으로 단독 기동해 레일 9개, SMD의 34번 요청과 RPMsg 연결을 확인했다.
  `--platform-param platform.host_si_atu.enable_dmi=false`를 적용한 이 실행은 341.33초에 Linux 로그인 프롬프트까지 통과했다.
  이 실행에서 로그인 이후 명령은 실행하지 않았다. 두 진단 실행 모두 첫 허용 기록을 분리하기 전의 모델을 사용했다.
  최초 시간 초과의 원인은 확정하지 못했다. PMIC 기한과 실패 처리는 변경하지 않았다.

<a id="safety-boot-results"></a>

### 7A. 안전 부팅과 PFDI 실패 처리

**CL1이 멈춰도 AP에서 U-Boot가 실행될 수 있다.** [Arm의 RAM 무결성 검사](../../arm-zena-css/documentation/topics/design/safety_boot.md#L139)는 해당 SI 펌웨어가 손상된 상태로 실행되는 것을 막는다. CL1 실패 시 시스템 전체를 멈추는 정책까지 확인된 것은 아니다. CL1의 진행 여부는 AP 콘솔과 별도로 판정해야 한다.

#### SI 부팅과 복구

[QVP 전용 시험](../../scripts/test/verify_qbox_safety_boot.py)은 각 사례의 첫 부팅에만 Lua 설정을 추가한다. RSE에서 키 해시와 이미지 4·3의 선택 슬롯이 일치하고 CL0가 리셋에서 해제된 뒤의 동작을 본다. 배포 파일은 읽기 전용 입력으로 사용한다. 두 번째 부팅에서는 RSE 플래시·OTP를 재사용하고 첫 실행의 AP 플래시·WIC·EFI 디스크 사본을 이어받는다. 각 사례의 복구 기준은 CL0의 ATU 검사 진입, CL1의 4코어 PFDI 준비, AP 4코어 OoR 성공과 U-Boot Regular State다.

| 시험 | 오류를 확인한 근거 | 다른 도메인의 진행 |
|---|---|---|
| CL0 RAM CRC | 로컬에서 읽는 CRC를 0으로 두고 정상 SCR 값과 `arm_main`의 실패 분기를 확인했다. | RSE가 `SCP is not ready. Abort`를 출력했다. AP BL2 이미지 2 적재 전에 멈췄다. |
| CL0 SCR | 첫 설정값을 `0x01201717`에서 `0x01201716`으로 바꿨다. 실제 읽기와 같은 실패 분기를 확인했다. | CL0 CRC 실패와 동일한 단계에서 RSE가 중단했다. |
| CL1 RAM CRC | `soc_prep_hook`의 CRC 불일치 루프에 진입했다. Zephyr PFDI 서비스는 준비되지 않았다. | CL0가 네 코어의 부팅 보고 누락을 각각 기록했다. AP는 U-Boot Regular State까지 진행했다. |
| CL0 ATU | AP 전원 인가 후 cluster utility 영역의 마지막 읽기만 미설정 ATU로 보냈다. `ESR_EL2=0x96000010`, `FAR_EL2=0xc17ffffc`와 동기 예외를 확인했다. | TF-A BL2 실행 흔적은 남았다. RSE가 AP 상태를 읽지 못했고 U-Boot에 도달하지 않았다. |

CRC 시험은 QEMU가 페이지 단위로 RAM을 매핑하므로 로컬 마지막 페이지에 원본의 CRC 직전까지를 복사한다. RSE가 접근하는 SRAM과 서명된 입력은 변경하지 않는다. 이 구성의 실패 PC는 CL0 `0x12006583c`, CL1 `0x140006324`였다. 시험은 매번 ELF에서 위치를 구하고 해당 PC의 QEMU 실행 기록을 요구한다. 초기 중단점 방식의 CL1 재시험 한 건은 정지 로그가 없어 실패했다. 해당 기록은 `si-second.xml`에 남겼다. 최종 실행은 `final-crc0.xml`(CL0 CRC·SCR)과 `final-crc1.xml`(CL1 CRC·ATU)에 기록했다. 4개 시험에서 각각 고장과 복구를 검증했고 모두 통과했다. 이 중 CL0 CRC·SCR·ATU를 주입한 첫 부팅의 원래 판정은 `blocked`다.

#### AP와 CL1의 OoR

[TF-A 결과 저장](../../hsoc-stack/components/primary_compute/trusted-firmware-a/plat/arm/board/automotive_rd/platform/apollo_qvp/cpu_self_test.c#L86)에서 보조 코어가 상태를 먼저 쓰고 주 코어가 시험 ID를 먼저 읽을 수 있었다. CPU1 실패에 ID 7을 주입하니 실제 BL31이 초기값 `-1`을 출력했다. ID를 먼저 기록하고 상태를 release로 게시하도록 수정했다. 주 코어는 acquire로 상태를 읽고 결과가 준비된 경우에만 ID에 접근한다. 제품 BL31에서 `stlr`와 `ldapr`를 확인했다.

| 별도 시험용 펌웨어 | QVP 실행 결과 |
|---|---|
| AP CPU0 | TF-A 주 코어 OoR 실패와 `PANIC in EL3`, SCP의 CPU0 감시 중지, U-Boot 미진입을 확인했다. 실행기는 `ap_primary_pfdi_oor_failed`로 분류했다. |
| AP CPU1 | 수정 전 `failed at test -1`, 수정 후 `failed at test 7`을 기록했다. 두 경우 모두 SCP가 CPU1 감시를 중지했다. Linux는 `CPU1: failed to boot: -22`를 기록했고 CPU0·2·3으로 로그인 프롬프트에 도달했다. |
| CL1 CPU1 | Zephyr가 `OoR failed on CPU 1 (status -3)`를 보고했다. CPU1은 기동했고 다른 세 코어는 OoR을 통과했다. SCP는 CPU1 감시를 중지하고 이어지는 Onl 보고를 거절했다. AP는 U-Boot에 도달했다. |

AP 시험은 별도 TF-A 빌드에서 `PFDI_SOURCE`로 `cpu_self_test_run()`을 연결해 해당 CPU의 OoR만 `PFDI_FAULT_FOUND`로 반환했다. CL1은 별도 Zephyr 빌드의 `pfdi_lib_run()`에서 CPU1 OoR만 실패시켰다. 기존 Yocto 빌드의 서명 절차로 준비한 시험용 FIP 또는 CL1 이미지만 각 실행의 전용 플래시에 배치했다. 제품은 기존 weak 함수와 모의 진단 라이브러리를 사용한다. 물리적 결함 검출률은 평가하지 않았다.

#### Onl 보고 누락과 복구

[QVP 설정](../../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/include/apollo-qvp-qbox-timing.inc#L9)에서 진단 주기는 3초다. CL1 CRC 시험의 첫 부팅 보고 기한 10초와 첫 Onl 수신 이후의 감시 기한(AP 60초, CL1 120초)을 구분했다.

| 조건 | 관측 |
|---|---|
| CL1 CPU1 | 최초 Onl 전송 후 2~44번째 전송을 누락시켰다. CL0에서 해당 코어만 134.663초에 만료됐다. 이 값은 CL0의 부팅 후 시각이다. 45번째부터 전송을 재개하고 Linux 로그인에 도달했다. 전체 실행 판정은 `si_error:pfdi_monitor_timeout`으로 남았다. |
| AP CPU2 기본 설정, 수정 전 | `cpuidle.governor=menu`에서 2~24번째 보고를 생략했다. 첫 보고부터 25번째까지 호스트 관측 약 73초 동안 CPU2 OFF 기록이 757건에서 1,417건으로 늘었다. Linux 로그인에 도달했고 실행기는 통과했다. 보고 누락 중 해당 코어의 만료는 없었다. |
| AP CPU2 전원 유지 | 시험용 WIC의 `boot.conf`에만 `cpuidle.off=1`을 적용했다. 최초 보고 후 2~24번째 전송을 누락시켰다. Linux 로그인에 도달한 뒤 SCP가 CPU2의 만료만 기록했다. 호스트에서 관측한 최초 보고와 만료의 간격은 약 60초였다. 25번째부터 보고를 재개했다. 전체 판정은 `si_error:pfdi_monitor_timeout`이다. |
| AP CPU2 기본 설정, 1차 수정 후 | 같은 WIC와 CPU2 시험용 AP 플래시를 사용했다. 첫 보고 60초 뒤 CPU2만 만료됐고 72초 뒤 25번째 보고를 관측했다. 로그인 후 SSH로 읽은 CPU2 유휴 진입 누계는 WFI 1,001회, CPU sleep 33회, cluster sleep 2,262회다. 실행기는 `si_error:pfdi_monitor_timeout`으로 차단했다. |

[PPU](../../hsoc-stack/components/system_mgmt/scp-firmware/module/ppu_v1/src/mod_ppu_v1.c#L743)는 동적 유휴를 SLEEP, 실제 전원 차단을 OFF로 통지한다. 기존 SCP는 두 경우 모두 알람과 `online_seen`을 지웠다. 이때 AP가 복귀하면 이미 OoR를 끝낸 코어에도 부팅 기한 600초가 다시 주어져 60초 이내의 짧은 유휴가 반복될 때 Onl 누락을 놓쳤다.

[QVP AP 설정](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_pfdi_monitor.c#L163)에서만 수면 중 감시를 유지한다. [전원 상태 처리](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/pfdi_monitor/src/mod_pfdi_monitor.c#L611)는 유휴 진입과 중복 ON에서 기존 알람과 진행 중인 만료 이벤트를 보존한다. 전원 차단 이후에는 다시 보고를 받아야 한다. CL1의 수면 정책과 감시 시간은 유지했다.

`build/qbox-apollo-qvp/pfdi-fwu-20261229-2046/`의 `red.log`와 `scp-unit.log`에서 수정 전 실패와 수정 후 9건 통과를 비교할 수 있다. `vmcu.log`에는 재시작 세대와 이전 오류 보존 시험이 있다. `ap-online/`, `watch.log`, `idle-usage-2.log`는 실제 고장 주입 결과다. 보고 재개는 TF-A 전송 로그로 확인했다. SCP의 누적 오류가 자동으로 해제된다고 판단하지 않는다.

첫 수정은 CPU0의 첫 ON도 유휴 복귀처럼 취급했다. `partial/`에서 B 뱅크로 넘어갈 때 CL0 시각 768.076초에 최초 감시를 시작하고 778.091초에 CPU0가 만료됐다. CPU1~3의 OoR 기동은 약 795초였다. 이 시험은 첫 Trial에서 중단했다. `trial-before/`에서도 같은 오류가 났다. 첫 전원 인가에는 기존 부팅 경로를 사용하고 **OoR를 받은 다음부터** 동적 유휴 동안 감시 기한을 유지하도록 범위를 좁혔다. 타이머의 `start`는 이미 동작 중인 알람을 교체할 수 있다. `startup-red.log`에서 부팅 기한 600초 대신 처음 설정한 10초가 남아 있는 문제를 재현했고, `startup-fixed.log`의 9개 시험이 모두 통과했다.

`recheck/`에서 최종 SCP로 CPU2 누락 시험을 반복했다. `si0_ramfw.bin`의 SHA-256 앞 12자리는 `234c48c8fc22`다. 이전과 같은 시험용 AP 플래시를 사용했고 WIC에는 기본 `menu` 정책을 유지했다. 첫 보고 60초 후 CPU2만 만료됐고 72초 후 25번째 전송을 확인했다. CPU2 유휴 진입 누계는 WFI 1,273회, CPU sleep 69회, cluster sleep 3,173회였다. 부팅 판정은 의도한 `si_error:pfdi_monitor_timeout`이다.

[AP](../../tests/test_apollo_ap_oor.py)와 [CL1](../../tests/test_apollo_cl1_oor.py) 호스트 시험은 정상 및 CPU0~3 개별 실패를 검사한다. PSCI 전원 전환과 SCMI 상대편을 모사한다. [SCP 시험](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/pfdi_monitor/test/pfdi_monitor_faults_unit_test.c)은 실제 모니터에 타이머 만료 이벤트를 직접 전달했다. 다른 7개 코어의 감시가 유지되며 후속 정상 Onl로 감시를 재개해도 오류 기록이 남았다. AP는 OFF 후 명시적인 재시작 준비에서 기록을 지웠다. CL1의 성공 OoR 재보고는 시험에서 주입했다. Zephyr가 자동 재시도한다는 근거는 없다.

#### 재현과 기록

프로젝트 루트에서 Cfg2 QVP 제품을 빌드한 뒤 pytest 환경과 `aarch64-linux-gnu-objdump`를 사용한다. 게스트 시험은 사례별로 두 번 부팅한다.

```sh
python -m pytest -q tests/test_apollo_ap_oor.py tests/test_apollo_cl1_oor.py
python -m pytest -sv scripts/test/verify_qbox_safety_boot.py \
  --junitxml=build/qbox-apollo-qvp/safety-boot.xml
```

실행 기록은 `build/qbox-apollo-qvp/safety-boot-20261229-2008/`에 있다. `ap1/`과 `fixed-ap1/`은 AP CPU1 수정 전후이고 `fixed-ap0/`와 `cl1-oor/`는 각 OoR 오류 실행이다. `host.xml`은 호스트 pytest 113건, `scp-tests.log`는 기존 4건과 신규 3건을 포함한다. `product.log`의 `nexios-image` 9,260개 작업이 성공했다. SCP와 CL1의 이전 강제 구성 작업에 대한 경고가 각 1건 있었다. 최종 시험 전후 `product.sha256`의 배포 파일 8개가 일치했다. 배포 OTP는 0바이트다. 초기 실험에서 배포 WIC와 동일한 중복 사본만 정리했다.

실제 게스트 Onl 시험은 배포물과 분리한 사본에서 최초 보고를 전달한 뒤 지정한 횟수만큼 다음 전송을 생략했다. CL1은 `pfdi_post_run_hook()`, AP는 `scmi_pfdi_monitor_post_run()`에서 처리했다. 진단 주기와 SCP 기한은 그대로 두었다. `cl1-online/`, `ap-active/`, `ap-menu/`가 각각 CL1, AP 전원 유지, AP 기본 설정의 실행 기록이다. AP 두 건은 로그인과 25번째 보고를 모두 관측한 다음 실행을 종료했다. `watch.log`는 1초 간격으로 읽은 호스트 시각이다. 모델의 정밀 타이밍 측정으로 사용하지 않는다. 게스트의 전송 재개와 SCP 내부의 오류 해제는 각각 판정한다.

<a id="fwu-reset-results"></a>
### 7B. FWU와 AP 리셋

[Arm 설계](../../arm-zena-css/documentation/topics/design/secure_firmware_update.md#L104)에서 U-Boot는 캡슐을 인증하고 RSE는 세트 전체의 버전과 보안 카운터를 검사한다. Trial에서 U-Boot의 [ExitBootServices 처리](../../hsoc-stack/components/primary_compute/u-boot/lib/fwu_updates/fwu_arm_psa.c#L1227)가 수락을 요청한다. 수락 전 복귀 시험은 그 전에 U-Boot 프롬프트에서 `reset`으로 시스템을 재시작한다. 자동 실패 감지와 리셋을 결정하는 플랫폼 정책은 설계 범위 밖이다.

#### 발견한 문제와 수정

| 관측 | 수정 |
|---|---|
| `trial-before/`에서 전체 5개 갱신 뒤 B에서 수락 전에 리셋했다. RSE와 TF-A는 A로 복귀했다. Linux에서 다섯 항목 모두 원래 버전과 최저 버전을 유지했으나 마지막 시도 상태가 성공 0이었다. | [RSE ESRT](../../hsoc-stack/components/system_mgmt/rse-fw/platform/ext/target/arm/rse/automotive_rd/apollo-qvp/fwu/fwu_esrt.c#L351)는 Trial 동안 결과 확정을 미룬다. 다음 Regular 부팅에서 마지막 시험 뱅크와 실제 부팅 뱅크를 대조한다. |
| RSE가 버전 검사에서 거절한 뒤 실패 상태를 플래시에 쓰지 않았다. U-Boot는 설치 실패 뒤 취소가 성공하면 성공을 반환했다. | [RSE 설치 처리](../../hsoc-stack/components/system_mgmt/rse-fw/platform/ext/target/arm/rse/automotive_rd/apollo-qvp/fwu/tfm_bootloader_fwu_abstraction.c#L216)는 이전 후보의 임시 변경을 되돌리고 실패 항목의 시도 버전과 상태를 두 사본에 기록한다. [U-Boot](../../hsoc-stack/components/primary_compute/u-boot/lib/fwu_updates/fwu_arm_psa.c#L790)는 취소 후 원래 설치 오류를 반환한다. |
| `partial/`에서 TF-A가 B로 부팅하고 RSE의 부팅 인덱스가 1로 바뀌었으나 종료 후 AP 플래시의 두 사본은 모두 0이었다. | [런처](../../scripts/run/qbox_apollo_runtime.py#L4091)는 release 펌웨어의 쓰기 가능한 사본에 `QBOX_RDASPEN_FLASH_DEFER_FLUSH_INTERVAL=1`을 기본 적용한다. 호출자가 지정한 값은 보존한다. [기본 Lua 설정](../../hsoc-stack/tools/qbox-platform/platforms/apollo/vp/options/artifacts.lua#L12)은 1,024건마다 반영한다. 호스트 전원 장애에 대한 내구성은 검증하지 않았다. |
| `full-reject/`에서 정상 전체 캡슐부터 인증에 실패했다. Yocto가 12월 29일 갱신한 공개 인증서는 서명 목록 파일에 있었지만 U-Boot가 연결한 `efi_capsule_key.o`는 12월 15일 파일이었다. `partial-final/`은 같은 빌드라 중단했다. | [U-Boot Makefile](../../hsoc-stack/components/primary_compute/u-boot/lib/efi_loader/Makefile#L93)의 서명 목록 의존성을 실제 `.incbin` 소비자인 [efi_capsule_key.o](../../hsoc-stack/components/primary_compute/u-boot/lib/efi_loader/efi_capsule_key.S#L13)에 연결했다. 증분 재빌드에서 공개 인증서가 객체와 링크 결과에 포함됐다. `crt-before.xml`은 실패했고 `crt-final.xml`과 기존 FVP 배포물의 `crt-fvp.xml`은 통과했다. 이 검사는 인증서 포함 여부만 판정한다. |

#### 검증 방법과 근거

[FWU 시험](../../qa-tests/tests/ap/security/test_fwu.py)과 [거절 캡슐 준비 방법](../../qa-tests/PORTING-v2.3.md#fwu-복귀와-거절)을 사용한다. 각 시험은 전용 WIC, EFI 디스크, OTP, AP·RSE 플래시로 시작한다. 동일 시험의 리셋에서는 사본을 재사용한다. 매번 RSE 부팅 인덱스와 TF-A FIP, U-Boot 상태, 두 SI의 시작 횟수와 빌드 ID, systemd와 Linux ESRT를 대조한다. Regular 부팅 후 각 플래시의 메타데이터 두 사본은 CRC가 유효하고 서로 일치해야 한다. SCP·Zephyr의 배너가 같을 때 배너만으로 실행 이미지 버전을 판정할 수 없다.

실행 기록 디렉터리는 `build/qbox-apollo-qvp/pfdi-fwu-20261229-2046/`다. `product-esl.log`의 최종 제품 빌드 작업 9,260개가 성공했다. 이전 SCP·CL1 강제 설정에 대한 경고가 각 1건 있었다. `host.xml`은 관련 호스트 시험 103건이다. `fwu-red.log`와 `fwu-green.log`는 실제 C 함수를 분리하고 저장소와 취소 응답을 모사한 5개 확인 항목으로, 통과 수가 1개에서 5개로 바뀌었다.

`metadata.log`는 호스트 파일에서 두 사본의 CRC와 일치 여부를 확인한 뒤 상태 변화를 표본으로 기록했다. 64 KiB 실행 OTP의 카운터 영역은 이번 빌드의 구조체 배치에 따라 범위를 확인한 뒤 비트 수만 집계했다. 순서는 RSE BL2, TFM_S, AP BL2, CL0, CL1이다. [펌웨어 카운터 매핑](../../hsoc-stack/components/system_mgmt/rse-fw/platform/ext/target/arm/rse/automotive_rd/apollo-qvp/fwu/fwu_image_utils.c#L31)과 [BL2 이미지 ID](../../hsoc-stack/components/system_mgmt/rse-fw/platform/ext/target/arm/rse/automotive_rd/apollo-qvp/bl2_image_id.h#L18)를 적용했다. OTP 원문과 인증 자료는 보고서에 포함하지 않는다.

#### 전체 갱신과 한 항목 거절

`accept-reject/report.html`과 `accept-reject.xml`에서 `test_reject_old_bl2_fwu`가 통과했다. 첫 단계에서 정상 전체 갱신 시험과 같은 함수를 실행했다. 각 열은 Linux ESRT에서 읽은 값이다. 버전은 상위 바이트부터 major, minor, 하위 16비트 revision 순으로 표시한다.

| 구성요소 | 최초 A | 전체 갱신 B | B의 최저 버전 | 거절 뒤 마지막 시도 | 거절 뒤 상태 |
|---|---|---|---|---|---|
| RSE BL2 | 1.9.0 | 1.10.0 | 1.10.0 | 1.9.0 | 3 |
| RSE TFM_S | 2.2.2 | 2.3.2 | 2.2.2 | 2.3.2 | 0 |
| CL0 SCP-FW | 2.16.0 | 2.17.0 | 2.16.0 | 2.17.0 | 0 |
| AP FIP | 2.15.0 | 2.16.0 | 2.15.0 | 2.16.0 | 0 |
| CL1 Zephyr | 4.4.0 | 4.5.0 | 4.4.0 | 4.5.0 | 0 |

기존 서명본으로 RSE BL2만 1.9.0으로 바꾼 전체 캡슐을 추가 적용했다. B → B로 재시작했고 Trial에 다시 들어가지 않았다. 현재 버전과 최저 버전은 다섯 항목 모두 B와 일치했다. 나머지 네 항목의 마지막 시도 정보도 같았다. U-Boot의 거절 문구 `FWU_DENIED`와 Linux의 실제 버전 오류 3을 함께 확인했다. 검증한 범위는 이전 버전 한 항목으로 인한 세트 거절이다. 비활성 영역에 쓴 데이터가 모두 지워진다는 보장은 포함하지 않는다.

RSE BL2의 원본과 갱신 이미지에는 모두 보안 카운터 1이 들어 있다. 이 빌드의 BL1 ELF에서 확인한 버전과 카운터 오프셋은 각각 1,580과 1,588바이트다. 최초 프로비저닝 후 OTP는 `0/1/1/1/1`이었다. 전체 갱신의 Trial에서는 이를 유지했고 수락 후 `1/1/1/1/1`이 됐다. BL2 거절을 유발한 조건은 버전 하한이다. 별도의 카운터 하락 거절은 이 시험에 포함하지 않았다.

#### 연속 부분 갱신

`partial-banks/report.html`과 `partial-banks.xml`에서 `test_consecutive_partial_fwu`가 통과했다. 같은 부분 캡슐을 두 번 적용했다. 처음에는 A에서 B로, 두 번째에는 B에서 A로 전환했다. 캡슐을 처리하기 위한 재기동을 포함해 RSE 부팅 인덱스는 `0 0 1 1 1 0 0`, TF-A 파티션은 `A A B B B A A` 순이었다. 두 Trial과 두 Regular 모두 Linux에서 systemd가 `running`이었다.

CL0, AP, CL1은 첫 수락에서 각각 2.17.0, 2.16.0, 4.5.0으로 바뀌었다. 두 번째 수락에서도 동일 버전과 성공 0을 확인했다. RSE BL2와 TFM_S의 ESRT 네 필드는 최초 값과 같았다. [비대상 이미지 복사](../../hsoc-stack/components/system_mgmt/rse-fw/platform/ext/target/arm/rse/automotive_rd/apollo-qvp/fwu/tfm_bootloader_fwu_abstraction.c#L42)에서 기존 BL2도 새 뱅크에 복사돼 함께 수락된다. 첫 수락 시 BL2 카운터는 0에서 1로 바뀌고 두 번째에는 그대로였다. 부분 갱신에서 ESRT가 같더라도 모든 OTP 값이 같다고 추론할 수 없다.

#### 시스템 리셋과 AP 단독 리셋

| 최종 시험 | 실제 경로 | 게스트와 종료 후 확인 |
|---|---|---|
| `trial-reset/report.html` | 전체 갱신 중 Trial B의 U-Boot에서 자동 부팅을 멈추고 `reset`을 실행했다. RSE BL1과 두 SI가 초기 부팅을 포함해 각각 4번 시작했다. TF-A의 FIP는 A → A → B → A였다. | **PASS**. 마지막 부팅은 Regular A, Linux는 `running`이었다. 최초 버전과 최저 버전이 일치하고 실패한 다섯 시도의 상태가 모두 1로 바뀌었다. RSE의 부팅 인덱스는 0, 마지막 Trial 인덱스는 1이었고 AP 메타데이터의 B는 무효 상태였다. OTP는 `0/1/1/1/1`을 유지했다. |
| `warm-final/report.html` | [Linux 웜 리셋](../../qa-tests/tests/ap/power/test_ap_warm_reset.py)에서 RSE가 AP BL2를 다시 적재·검증했다. RSE BL1과 각 SI의 부팅 배너는 한 번씩이었다. CL0가 `Warm reset complete`를 출력했고 TF-A가 웜 리셋을 식별한 뒤 SCMI를 다시 초기화했다. | **PASS**. AP 네 코어가 OoR에 다시 성공했고 CL0의 보고 거절이 없었다. Linux 부팅 ID가 바뀌고 systemd는 `running`으로 돌아왔다. `brsi1`에서 CL1의 `192.168.1.1`로 보낸 ping 1개에 응답이 왔다. |

`accept-reject`, `partial-banks`, `trial-reset`, `warm-final` 네 세션의 최종 판정은 모두 PASS다. RSE BL1 시작 횟수는 각각 6·7·4·1회이고 TF-A의 코어별 OoR 성공은 24·28·16·8건이다. 각 세션 종료 후 강제 신호나 남은 프로세스는 없었다. `esl.sha256`의 배포 파일 15개가 시험 전후 일치했고 배포 OTP는 0바이트였다. `qa-selftest-esl.log`의 QA 단위 시험 583건이 통과했다. 별도 VK-GL-CTS 자료를 사용하는 1건은 SKIP됐다. FVP는 공개 인증서 포함 여부만 검사했다. 실제 게스트 판정은 Cfg2 QVP 4코어 Baremetal 제품 이미지에 한정한다.

<a id="ras-fmu-results"></a>

### 7C. RAS·FMU 오류 처리와 복구

[Arm RAS 설계](../../arm-zena-css/documentation/topics/design/ras.md), [FMU 설계](../../arm-zena-css/documentation/topics/design/fmu.md)와 [게스트 검증 조건](../../qa-tests/PORTING-v2.3.md#cfg2-si-gic-720ae-ras)을 기준으로 QVP Cfg2 Product 4코어를 실행했다. 경로는 `build/qbox-apollo-qvp/ras-fmu-20261229-2233/` 기준이다. 각 실행의 `report.html`과 `results.json`은 시험별 판정이며, `target/run-*/summary.txt`는 전체 실행기 판정이다.

#### SGI 진단 후 CL1이 응답하지 않은 원인

1. `baseline`의 66건 중 58건이 통과했다. SI GIC UE로 SSU가 ERRC가 된 뒤 CMN FHI를 주입하면 [SSU 처리기](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/module/ssu/src/mod_ssu.c#L346)가 비치명 오류에 대한 상태 유지 메시지를 출력한다. ERRN만 기다리던 8건이 실패했다. 현재 시험은 이번 부팅의 직전 상태가 ERRC일 때만 ERRC 유지 통지를 요구한다.
2. 별도로 SCP 시각 276.19초에 SGI ERR4 복구가 시작된 뒤 395.28~398.29초에 SI CL1 코어 1·3·0이 PFDI 보고 기한을 넘겼다. 수정 전 `recovery`에서 같은 현상을 재현했다. 별도 CL1 명령으로 CPU0은 응답했으나 CPU1~3의 `pfdi get-status`가 모두 `err=-116`이었다(`sgi-preflight.log`). 이 실행은 원인 확인 뒤 중단했다. CE 연속 시험 등 3건에서 SQLite의 쓰기 잠금과 조회가 겹쳐 실패한 기록도 남겼다.
3. [QBox의 ERRINSR 진단](../../hsoc-stack/tools/qbox-platform/systemc-components/gicx00_multiview/include/gicx00_multiview.h#L1465)은 GICT에 ERR4를 보고한다. [실제 모델의 SGI RAM DED 입력](../../hsoc-stack/tools/qbox-platform/systemc-components/gicx00_multiview/include/gicx00_multiview.h#L1834)은 해당 행의 분배 오류를 래치한다. 기존 SCP는 두 경우 모두 행 전체에서 SGI를 비활성화하고 초기 설정을 복원했다. CL1은 SCP 초기화 뒤에 [스케줄러 IPI용 SGI0](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/arch/arm/core/cortex_a_r/smp.c#L19)을 활성화한다.
4. [QVP SCP 복구 함수](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/ras_handlers/src/gic_720ae/gic_720ae_sgi_error_recovery.c#L60)는 [IRQ 처리 중 저장한 ICDERRR](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/ras_handlers/src/gic_720ae/gic_720ae_context.c#L341)에 해당 SGI 비트가 있는 PE만 복구한다. [회귀 시험](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/ras_handlers/test/test_sgi_recovery.c)은 정상 PE, 다른 SGI의 오류와 W1C 실패를 구분한다. PFDI 시간 제한은 유지했다.

#### 구현 계층별 근거

| 범위 | 결과 및 한계 |
|---|---|
| SCP 호스트 | `unit-red.log`에서 정상 PE를 건드리던 시험이 실패했고 수정 후 `unit-green.log`에서 SGI, FFH 큐, GIC View 매핑 3건 통과. 메모리로 흉내 낸 W1C 실패를 검사한다. |
| QBox 네이티브 모델 | `ctest.log` 14개 타깃 통과. FMU 3번째 승격·0·포화 임계값, W1C 및 중복 오류, [SGI DED → 하위·상위 FMU](../../hsoc-stack/tools/qbox-platform/tests/components/gicx00_multiview/gicx00_multiview-tests.cc#L1853), [SPI 105 차단과 재전달](../../hsoc-stack/tools/qbox-platform/tests/platforms/apollo-gic-ae-containment-test.S#L55), R82AE와 CMN 처리를 포함한다. |
| 제품 빌드 | `compile.log`의 SCP 빌드와 `product.log`의 nexios-image 9,260개 태스크 성공. 기존 SCP·Zephyr configure 강제 실행 이력 경고 2건. `after.sha256`에서 SCP는 `c6c55fb34a67`, WIC는 `ee6e980b0fcb`로 시작한다. 이전 배포와 비교해 SCP, RSE·AP 플래시, 캡슐 디스크가 바뀌었다. |
| 수정 전 CMN NS UEU | `cmn-reset`의 HN-S LDID 0이 ERRSTATUS `0x60100000`을 보고했다. 콜드 리셋 후 로그인과 SCP 명령은 PASS. 리셋 전 CPER는 첫 부분만 남아 `fatal_cper=partial`이다. |
| 수정 전 AP CPU | `cpu`에서 초기 SSU 상태의 CMN 1건과 CPU RAS 1건 통과. CPU 14건의 IRQ·CPER·DB 대조와 치명 오류 후 AP 재로그인을 확인했다. 마지막 부팅이 웜 리셋이므로 콜드 부팅 전용 실행기 판정은 BLOCKED(`qbox_platform_failed:-15`)였다. |

#### SPI CE 연속 주입에서 DB 기록이 누락된 원인

SCP를 수정한 `fixed` 실행에서 CL1 네 코어가 응답하고 PFDI 기한 초과가 사라졌다. AP SPI CE를 10회씩 두 번 주입했을 때 INTID 90은 매번 10회 증가했지만, `non_standard_event`의 새 행은 각각 6개와 5개였다. 첫 시도의 [rasdaemon](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-support/rasdaemon/rasdaemon_%.bbappend) 저널에 `sqlite3_step`의 `SQLITE_BUSY(5)`와 reset 오류가 네 쌍 있었다(`burst-journal.log`). 조회가 끝나기 전에 쓰기가 실패하면 해당 이벤트가 유실됐다.

- QVP의 [쓰기 연결](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-support/rasdaemon/files/0001-ras-record-wait-for-short-lived-SQLite-readers.patch)은 잠금 해제를 최대 5초 기다린다. 잠금이 계속되면 기존 오류를 보고한다. [QA 조회](../../qa-tests/test_automation/checks/ras.py)는 읽기 전용이며 주입 직전 IRQ 합계와 행 ID를 기준으로 증가량, GUID, 오류 레코드 번호, 심각도와 상태를 대조한다. 조회 재시도는 누락된 주입을 반복하지 않는다.
- 중간 실행 `fixed`는 55 PASS, 2 FAIL 후 중단했다. `diagnostics`는 2 PASS 뒤 이미지 재배포 중 `.qboxconf`가 없어 다음 두 시험의 기동이 ERROR였다. 이 수치는 최종 시험에서 제외했다.
- `ras-compile.log`, `ras-product.log`에서 rasdaemon과 제품 이미지를 다시 빌드했다. 9,260개 태스크가 성공했고 9,217개를 재사용했다. `db-code.log`에서 변경한 소스와 실행 파일의 SQLite 심볼을 확인했다. `final.sha256` 기준 WIC는 `74ad65744ebe`, `si0_ramfw.bin`은 `c6c55fb34a67`로 시작한다.
- 호스트의 `qa-selftest-final.log`는 586 PASS와 1 SKIP이다. SKIP은 별도 VK-GL-CTS 자료를 요구하는 그래픽 리포트 시험이다. `root-test.log`의 CPU RAS, DT와 SI GIC 관련 시험은 26건 통과했다.

#### 최종 제품 이미지의 게스트 관측

`final/report.html`의 70건과 `checks/report.html`의 4건 모두 PASS다. 총 74회 실행, 고유 pytest 항목은 73개다. HN-S Non-secure CE 한 항목을 SSU가 각각 ERRN과 ERRC인 두 조건에서 실행했다. 최종 실행에서 FAIL·ERROR·SKIP·미실행은 없었다.

| 세션과 자극 | 관측 결과 |
|---|---|
| `final` SI GIC | SPI·SGI·PPI·Target SPI·GICR의 CE와 UE 10건 통과. SGI 진단 직후 CL1 CPU0~3이 `pfdi get-status`에 모두 3,000 ms 주기로 동작 중이라고 응답했다. SCP 시각 324.14초에 복구를 시작한 뒤 기존 감시 기한 120초를 넘겨도 시간 초과가 없었다. |
| `final` AP GIC | 8개 CE와 4개 비치명 UE, SPI CE 연속 10회씩 두 번을 검증했다. SI GIC를 합쳐 INTID 90 증가량 42회, 새 DB 행 42개(정정 33, 복구 가능 9)가 일치했다. `final-journal.log`에는 두 연속 시험을 마친 시점까지 SQLite 잠금 오류가 없었다. |
| `final` FMU·R82AE | AP GIC FMU의 비치명 ERI 직접 주입 1건과 CL0·CL1 다섯 코어의 CE·DE 10건에서 INTID 90과 Linux의 새 RAS node 행 증가가 모두 0이었다. |
| `final` CMN | Root 37건은 SCP에서 처리하고 Linux에 전달하지 않았다. Non-secure 19건은 Linux의 IRQ·CPER·새 DB 행과 일치했다. 양쪽 모두 주입 후 SCP에서 다시 읽은 ERRSTATUS가 0이었다. SSU가 ERRC인 동안 비치명 오류로 등급이 낮아지지 않았다. |
| `final` 후속 IRQ | R82AE 미지원 조합 7개 거절과 [CL1 타이머·WS0](../../qa-tests/tests/si_cl1/devices/test_timer_irqs.py)의 INTID 33·36 처리 및 [AP GIC 전달](../../qa-tests/tests/ap/devices/test_cfg2_gic.py)을 확인했다. |
| `final` AP SPI UE | SCP 시각 1,282.88초에 ERR2가 콜드 리셋을 요청했다. RSE BL1 시작, SCP 시작, Linux 진입과 로그인이 초기 부팅을 포함해 각각 두 번이었다. 재로그인 후 SCP의 `einj -h`가 응답했다. 직전 UART에는 `{46}[Hardwar`까지만 남아 파싱할 수 있는 CPER가 없었다(`final.xml`의 `pre_reset_cper=not observed`). |
| `checks/target/run-0001` AP CPU | 초기 SSU 상태에서 CMN HN-S CE를 확인한 뒤, INTID 89의 14회 증가와 Linux CPER 14건 및 `arm_event` 14행의 MPIDR·affinity·error_info와 문맥 유무를 대조했다. 이후 치명 오류를 주입해 RSE BL1 한 번과 Linux 두 번, AP 웜 리셋과 재로그인을 확인했다. 두 pytest 항목은 PASS다. |
| `checks/target/run-0002` SCP 통합 진단 | `test ssu` 1건, `test fmu` 21건 모두 통과했다. GIC·MHU·NI-710AE의 FMU 주입, enable과 승격을 포함한다. 이 22건은 [pytest 한 항목](../../qa-tests/tests/si_cl0/safety/test_safety_diagnostics.py)에서 수행한 내부 진단이다. |
| `checks/target/run-0003` [CPU 격리](../../qa-tests/tests/ap/safety/test_cpu_isolation.py) | 시험용 서비스 설정에서 CE 임계값을 1로 지정했다. CPU1에 발생한 정정 오류로 온라인 집합이 `0-3`에서 `0,2-3`으로 바뀌었다. CPU1을 다시 온라인으로 전환하면서 SCP가 PFDI 감시를 재개했다. 임시 설정을 제거하고 rasdaemon을 재시작했다. |

CPU 웜 리셋의 보안 콘솔에는 `Warm reset syndrome detected, attestation will be skipped`가 남았다. [실행기](../../scripts/run/qbox_apollo_runtime.py#L298)는 이 조건에서 QA를 계속하며 콜드 부팅 성공으로 처리하지 않는다. `checks/target/run-0001/result.json`은 `cold_boot=false`이고 종료 시 전체 실행기 판정은 **BLOCKED**(`qbox_platform_failed:-15`)다.

비치명 오류 기록의 집계 기준은 `final.xml`의 `si_ffh_events`다. 증가량 0인 주입 48회, 1인 주입 41회, 10인 연속 주입 2회였다. 이 세션의 Linux SI FFH 기록 61개는 GIC 42개와 CMN 19개를 합한 값이다. 마지막 콜드 리셋의 CPER는 이 합계에서 제외했다.

#### 실행기와 남은 검증

- `final`, `checks`의 두 번째와 세 번째 실행기는 PASS다. 웜 리셋을 포함한 네 실행 모두 PFDI 감시 시간 초과가 0건이고 `target-cleanup.json`은 강제 신호 또는 남은 프로세스 없이 PASS다. `final-verified.log`에서 배포 파일 15개의 SHA-256이 시험 전과 일치했다. 배포 OTP는 0바이트다.
- `final`의 MGI 4와 `checks` 첫 실행의 MGI 0에서 SMCF 샘플 갱신 거부(`FWK_E_DATA`)가 각각 1회 발생했다. [공유 버퍼 읽기](../../hsoc-stack/components/system_mgmt/scp-firmware/module/smcf/src/smcf_data.c#L588)가 재시도 한도 안에 일관된 샘플을 얻지 못한 경우다. 이 기록만으로 DMA 프레임 유실 여부와 RAS의 인과 관계를 판정하지 않았다.
- 이번 게스트 결과는 QVP Cfg2 4코어 제품에 한정한다. 다음 검증 대상은 [SGI RAM DED 모델 입력](../../hsoc-stack/tools/qbox-platform/systemc-components/gicx00_multiview/include/gicx00_multiview.h#L1837)에서 실제로 분배 오류를 래치한 경우다. 복구 과정에서 해당 PE의 ICDERRR 해제, 정상 PE 설정 보존, CL1의 SGI0 재전달과 PFDI 보고를 같은 부팅에서 추적해야 한다.

## 설계 문서별 판정

문서 링크는 Arm v2.3 원문이다. 오른쪽 열은 추가 구현 또는 판정에 필요한 최소 시험을 제안한다.

### 통합과 신뢰 부팅

| 설계 | 확인된 범위 | 남은 작업 |
|---|---|---|
| [design_overview](../../arm-zena-css/documentation/topics/design/design_overview.md) | RSE에서 시작해 SI를 거쳐 AP Linux까지 기동했다. | **검증 공백**. 같은 실행에서 RSE·CL0·CL1·secure·AP 다섯 로그와 서비스 준비를 함께 판정한다. 1단계에 해당한다. |
| [integration](../../arm-zena-css/documentation/topics/design/integration.md) | BSP와 공유 BSP extras 레이어를 로드한다. 배포 testdata는 ATfE 22.1.0과 `TOOLCHAIN_VARIANT=atfe`를 기록했다. | **검증 공백**. [제품 빌드](../../yocto_build.sh)별 RSE·SCP·TF-A·OP-TEE·TS의 실제 컴파일 명령과 산출물 ID를 함께 보관한다. PMC100과 실제 STL은 별도 라이선스 구성이다. |
| [components](../../arm-zena-css/documentation/topics/design/components.md) | M55, SCP, CL1 SMP, AP, GIC View, MHU, TF-A FIP 및 UEFI 부팅 경로가 있다. | **구성 차이·검증 공백**. 기본 1클러스터 4코어에서 설계의 4클러스터 16코어 및 DCLS 동작을 추론할 수 없다. [6단계](#si-ni-results)에서 CL1의 타이머·WS0 ISR을 확인했다. [TF-A Tests CPU RAS](../../arm-zena-css/yocto/meta-zena-css-bsp/recipes-bsp/trusted-firmware-a/tf-a-tests-fvp-rd-aspen.inc) 전용 이미지의 QVP 기동을 따로 검증한다. |
| [boot_process](../../arm-zena-css/documentation/topics/design/boot_process.md) | RSE의 BL2 인증·복호화·측정 제출, CL1→CL0→AP BL2 적재, FIP_A, OP-TEE, U-Boot와 Linux 로그가 있다. | [7B 웜 리셋](#fwu-reset-results)에서 AP BL2 재적재와 SI 유지를 확인했다. TBB 거절과 UEFI 거절을 구분하는 [Secure Boot](../../qa-tests/tests/ap/security/test_uefi_secure_boot.py) 및 [종료](../../qa-tests/tests/ap/power/test_linuxshutdown.py)는 별도 시험이다. |
| [rse_image_encryption](../../arm-zena-css/documentation/topics/design/rse_image_encryption.md) | 기본·갱신용 8개 메타데이터와 정상 부팅을 확인했다. | **검증 공백**. [현재 자동 검사](../../qa-tests/tests/rse/boot/test_cfg2_image.py#L24)의 상세 암호화 TLV 검사를 런타임 한 개에서 여덟 개로 확대한다. 양쪽 뱅크의 인증 결과와 다음 단계 인계를 대응시킨다. |
| [dice_attestation](../../arm-zena-css/documentation/topics/design/dice_attestation.md) | [과거 DICE 6건](apollo-v2.3-baremetal-gap-ko.md#L173)이 통과했다. 현 로그에서 open-dice 예약 영역을 확인했다. | **검증 공백**. [데모](../../qa-tests/tests/ap/security/test_dice_attestation.py#L88)의 형식·평문 검사에 더해 BCC의 3개 계층, BL33까지의 측정 대응, 인증서 서명 유효성을 확인한다. Linux 측정은 설계에서 제외된다. |
| [secure_services](../../arm-zena-css/documentation/topics/design/secure_services.md) | SE Proxy·SMM Gateway 구성, Crypto·PS·ITS 시험 패키지, [과거 PS·ITS 영속성](../apollo-flash-map-v2.3-ko.md#L141)이 있다. | **검증 공백**. [PSA 결과](../../qa-tests/tests/ap/security/test_trusted_services.py)와 프로세스 재기동 후 SMM UEFI 변수 유지 여부를 각각 확인한다. [DPE 구성](../../arm-zena-css/documentation/topics/design/boot_process.md#L143)은 standalone IAT를 끄므로 IAT 미포함은 예상된 제외다. |
| [secure_firmware_update](../../arm-zena-css/documentation/topics/design/secure_firmware_update.md) | [7B 시험](#fwu-reset-results)에서 전체 갱신, 연속 부분 갱신, 이전 BL2를 포함한 세트 거절, Trial 복귀, ESRT와 OTP 카운터를 확인했다. | 거절 조건 중 보안 카운터만 낮은 이미지, 호스트 전원 장애 시 내구성은 미검증이다. |
| [cryptographic_extension](../../arm-zena-css/documentation/topics/design/cryptographic_extension.md) | [Apollo 시험](../../qa-tests/tests/ap/security/test_crypto_extensions.py#L11)은 AES 기능 벡터를 확인한다. | **시험 누락**. [Arm HTTPS 데모](../../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_cryptographic_extension.py)를 이식해 OpenSSL 양방향 데이터 일치와 확장 사용 여부를 확인한다. TCG 처리량은 실기 가속 배율로 해석하지 않는다. |
| [ni710ae_apu](../../arm-zena-css/documentation/topics/design/ni710ae_apu.md) | [RSE 7뱅크 탐색](../../qa-tests/tests/rse/boot/test_ni710_nci_discovery.py)과 CL0의 SI MHU·Secondary·Primary APU 설정 로그가 있다. | [6단계](#si-ni-results)에서 SI 요청자와 공유 DMI 판정을 구현했다. 게스트의 HIPC 접근과 컴포넌트의 권한 거부를 구분했다. FVP의 외부 APUID 결합식은 미확인이다. |

### 안전과 오류 처리

| 설계 | 확인된 범위 | 남은 작업 |
|---|---|---|
| [safety_boot](../../arm-zena-css/documentation/topics/design/safety_boot.md) | CRC가 일치하고 [SCP의 SCR·ATU 검증 코드](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_si0_platform.c#L266)가 있다. LBIST는 FVP도 모의 호출이다. | [7A 시험](#safety-boot-results)에서 CL0·CL1 CRC, SCR, ATU 오류와 복구를 확인했다. CL1 정지 중에도 AP는 계속 진행했다. |
| [mbist](../../arm-zena-css/documentation/topics/design/mbist.md#L15) | RSE의 [기본 훅](../../hsoc-stack/components/system_mgmt/rse-fw/platform/ext/target/arm/rse/automotive_rd/apollo-qvp/mbist/src/mbist_hal_bl2.c#L18)과 trigger 로그가 있다. | **선택**. 공개 Cfg2에서는 PMC-100 실제 메모리 검사를 요구하지 않는다. v2.3이 명시한 Cfg1용 라이브러리와 통합 레이어 확보 시 분리한다. |
| [ssu](../../arm-zena-css/documentation/topics/design/ssu.md) | [3단계](#ssu-results)에서 W1C 뒤 상태 보존, ESM 출력과 AP 리셋 분리를 검증했다. | FVP 외부 핀, ED 비활성 시의 동작 차이 및 APB 패리티는 별도 확인이 필요하다. |
| [sbistc](../../arm-zena-css/documentation/topics/design/sbistc.md) | 코어별 watchdog, DEADLCK 및 EQ_FAIL을 bank 1에 연결했다. | [4단계 결과](#sbistc-results). FVP 시간 구간과 SystemC 만료·리셋을 확인했다. |
| [fmu](../../arm-zena-css/documentation/topics/design/fmu.md) | [5개 뱅크와 SSU 배선](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/si_cl0/safety.lua#L70), [승격 임계값](../../hsoc-stack/tools/qbox-platform/tests/components/zena_fmu/zena_fmu-tests.cc#L286), [7C의 SCP 통합 진단과 소스별 주입](#ras-fmu-results)을 확인했다. | SGI RAM 이중 비트 오류의 분배 차단은 모델 시험 범위다. 게스트에서 실제 분배 오류가 래치된 뒤 복구와 SGI 재전달까지 확인하는 시험이 남았다. |
| [tfp](../../arm-zena-css/documentation/topics/design/tfp.md) | [5단계](#tfp-results)에서 원시 IERR 주입, FHI·SError 출력과 SI 레코드 전달을 구현했다. | **부호화 미확정**. FVP에서 실제 TFP를 주입할 수 있는 수단이나 해당 리비전의 확정 사양이 필요하다. |
| [ras](../../arm-zena-css/documentation/topics/design/ras.md) | [7C 시험](#ras-fmu-results)에서 GIC·CMN·CPU의 FFH IRQ와 Linux에 새로 저장된 레코드를 대조했다. [SPI CE 10회](../../qa-tests/PORTING-v2.3.md#cfg2-ap-gic-ffh)를 두 번 검증했다. | 치명 오류 후 리셋 직전에 출력이 중단될 수 있다. 재부팅 성공과 리셋 전 CPER 완전성은 별도로 판정한다. |
| [platform_fault_detection_interface](../../arm-zena-css/documentation/topics/design/platform_fault_detection_interface.md) | AP·CL1의 4코어 OoR 정상 로그와 CL1 PFDI 명령 119개, SCP 감시 결과를 확인했다. AP와 SI 모두 reference dummy backend다. | [7A 시험](#safety-boot-results)에서 코어별 OoR 실패 처리와 Onl 누락을 분리했다. 실제 STL은 선택 구성이며 Linux 단독 부팅에는 TF-A 경로가 없다. |
| [critical_application_monitoring](../../arm-zena-css/documentation/topics/design/critical_application_monitoring.md) | [CAM 7건](../../qa-tests/tests/si_cl1/safety/test_cam.py)이 통과했다. gPTP 유실·복귀, 단일·다중 연결, 논리·시간 위반을 확인했다. | 오류 후 재접속·재배포와 스트림 상태 오류를 별도 검증한다. |

### 전원·통신·모니터링과 구성별 선택 항목

| 설계 | 확인된 범위 | 남은 작업 |
|---|---|---|
| [hipc](../../arm-zena-css/documentation/topics/design/hipc.md) | VLAN 200, `brsi1`, `ethsi1` 소프트웨어 타임스탬프, `systemd-timesyncd` 비활성, 양방향 TCP·UDP, ping과 링크 복구를 확인했다. | 연결 초기에 AP의 첫 메시지가 오기 전과 링크가 내려간 동안의 RPMsg 진단을 정상 전송 중 오류와 구분한다. 장시간 처리량과 물리 시각 정밀도는 별도다. |
| [power_and_performance_control](../../arm-zena-css/documentation/topics/design/power_and_performance_control.md) | [현재 DTSI](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo-qvp.dtsi#L32)는 CPU·cluster sleep을 기술한다. [이전 Fast Channel](apollo-v2.3-baremetal-gap-ko.md#L21)에서 1.8·2.0 GHz 전환을 확인했다. | **검증 공백**. WFI 전용이라는 옛 기록을 현 구성에 적용하지 않는다. [idle](../../qa-tests/tests/ap/power/test_cpu_idle.py) state별 usage·time과 wake, [2.5 GHz·950 mV OPP](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_dvfs.c#L42) 진입·복구와 클록·전압 요청 순서를 확인한다. |
| [smcf](../../arm-zena-css/documentation/topics/design/smcf.md) | CPU0 idle 중 5개 MGI가 재시작하지 않는다. 8,000,000 REFCLK 주기와 DMA·IRQ는 모델 시험에서 검증했다. | 실제 SYSTOP 전원 전환과 게스트의 개별 프레임 처리율은 별도다. |
| [system_telemetry](../../arm-zena-css/documentation/topics/design/system_telemetry.md) | [stlm 4건](../../qa-tests/tests/ap/devices/test_system_telemetry.py)에서 1초 설정, 시각 증가, 개별 DE 중지·재개와 초기 상태 복구를 확인했다. | 갱신 주기의 지터와 DE 중지 중 모든 원시 샘플의 연속성은 별도다. 물리 센서 정확도, Event Group과 추가 갱신 주기는 FVP 기준 범위에 없다. |
| [gpu](../../arm-zena-css/documentation/topics/design/gpu.md) | **Cfg4 선택**. [이전 Panthor 데모](../validation/zena-css-v2.3-cfg4/gpu-qvp-demos.md)는 AP Linux 단독 36/36이다. | [남은 GPU 작업](../gpu/README.md)에 따라 최신 모듈·DTB·WIC를 맞춘 뒤 제품 부팅에서 36건을 다시 실행한다. 원본 데모와 픽셀 정확성, 전체 CTS는 별개다. |
| [isp](../../arm-zena-css/documentation/topics/design/isp.md) | **Cfg4 선택·미구현 후보**. [FVP 스트리밍 기록](../validation/zena-css-v2.3-cfg4/isp-streaming.md)은 있으나 QVP의 활성 Lua, [보드 DT](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo-qvp.dts), 제품 manifest에서 Mali-C720 실행 경로를 찾지 못했다. | 필요 시 별도 구성으로 `0x604000000` ISP, 예약 메모리, 카메라 트리거, DMA·IRQ부터 연결한다. V4L2 그래프, TPG, 1920×1080 RGB/BGR 프레임 해시를 차례로 비교한다. |
| [mpam](../../arm-zena-css/documentation/topics/design/mpam.md#L10) | **제외**. v2.3 데모는 Xen Dom0의 `xl` 경로를 사용한다. | 이번 Baremetal 과제에 포함하지 않는다. |

## 재검증 시 판정 원칙

[QA 절차](../../qa-tests/README.md#cfg2-baremetal)에 따라 각 실행의 `results.json`, `summary.txt`, UART, 사용한 이미지와 모델 해시를 함께 보존한다. 시험 본문 실패는 FAIL, 로그인·기동 실패는 ERROR, 실행기 필수 조건 누락은 BLOCKED로 구분한다. 선택하지 않은 시험은 해당 실행에서의 미선택으로 남긴다. 설계와 구현이 다른 항목은 우선 동일한 FVP 입력에서 관찰 가능한 상태를 수집하고, FVP가 노출하지 않는 신호는 별도 모델 시험으로 확인한다.
