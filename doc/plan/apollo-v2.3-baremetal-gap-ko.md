# Arm Zena CSS v2.3과 Apollo Baremetal 적용 차이

## 1·2단계 적용 결과 (2026-12-14)

아래 최초 조사 이후 두 플랫폼의 4코어 Cfg2 제품 이미지를 다시 빌드하고 부팅했다.

- **FVP** — [defconfig](../../hsoc-stack/components/primary_compute/linux/arch/arm64/configs/apollo_fvp_defconfig#L323)에 ARM_CMN, ARM_SMMU_V3_PMU, ARM_SPE_PMU를 켰다.
  [Arm의 장치 목록](../../sw-ref-stack/test_automation/test_automation/configs/baremetal_config.yaml#L135) 10개가 모두 등록됐다.
  4개 CPU에서 cycles와 instructions가 증가했다. SPE 데이터 0.607 MB를 디코딩해 l1d-access 약 6천 샘플을 확인했다.
  CONTEXT 패킷이 없어 스레드별 귀속은 부정확할 수 있다.
- **FVP 측정 한계** — DSU 이벤트 0x2a·0x2b, CMN 이벤트 3개, SMMU PMCG 6개의 transaction 값은 0이었다.
  직접 디스크 읽기에서도 CMN과 첫 PMCG는 0이었으며 게스트의 IOMMU 그룹 수는 0이었다.
  따라서 해당 경로의 실제 계수는 미확인이다. DSU l3d_cache 별칭은 제공되지 않았다.
  [Arm 사용자 가이드](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L3499)는 이 예제가 FPGA에서 측정됐다고 명시한다.
- **QVP** — [공통 DT](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo-qvp.dtsi)에 Cortex-A720AE PMU를 PPI 7, level-high로 연결했다.
  4·16코어 DTB를 검사했고 4코어에서 [회귀 시험](../../qa-tests/tests/ap/devices/test_cpu_pmu.py)을 실행했다.
  코어별 cycles와 INTID 23 오버플로가 통과했다. 재시험에서 샘플 9개와 인터럽트 9회를 확인했다.
  instructions는 [정밀 icount 조건](../../hsoc-stack/tools/qemu/target/arm/cpregs-pmu.c#L94) 때문에 기본 MULTI 모드에서 미지원이다.
- 로컬 증거는 `build/qbox-apollo-qvp/perf-fvp-1214/{run,recheck}`와 `build/qbox-apollo-qvp/perf-qvp-1214/{runtime,recheck}`에 있다.

## 최초 조사 기준

2026-12-14 기준 루트 `9003042ae011`, arm-zena-css `v2.3` (`aaaf6037cfc1`), sw-ref-stack `v2.3`.
[릴리스 변경 목록](../../arm-zena-css/documentation/topics/releasenotes.md#L17)과
[지원 구성 표](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L144)를 기준으로 조사했다.
실제 비교 대상은 `nexios-image`, Cfg2, AP 4코어, Linux 6.18.24-rt3이다.
Cfg4 ISP/GPU, 가상화, Arm SystemReady는 제외했다. MPAM 데모는
[가상화 BSP의 xl 명령을 사용](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L6184)하므로 Baremetal 결함에 포함하지 않았다.
Cfg1 전용 사항은 별도 표기했다. 16코어에는 결과를 일반화하지 않는다.

## 1. 수정이 필요한 차이

| 기능 | Apollo FVP | Apollo QVP |
|---|---|---|
| Cortex-A720AE PMUv3 | DT와 Linux의 7개 카운터 등록 로그 확인 | CPU의 PMU 인터럽트는 PPI INTID 23에 연결돼 있다. 배포 DTB에는 CPU PMU 노드가 없고 Linux의 PMUv3 기능 탐지 후 PMU 등록 로그도 없다. |
| CPU SPE, CMN-S3AE PMU, MMU-720AE PMCG | DT에 SPE 1개, CMN 1개, PMCG 6개가 있으나 커널 드라이버 3개가 꺼져 있다. | 동일한 드라이버 3개가 꺼져 있고 DTB에도 노드가 없다. QBox에서 각 장치의 이벤트와 인터럽트 동작을 먼저 확인해야 한다. |
| DSU-120AE PMU | 드라이버와 DT 노드 4개가 있다. 4코어 실행에서 각 노드가 활성화됐는지는 미확인이다. | 드라이버와 4코어용 DT 노드 1개가 있다. 현재 이미지에서 카운터 증가를 확인하지 않았다. |
| AP GIC FMU | SCP의 SI ATU에 `0xD0570000` 매핑이 있다. | 해당 영역을 명시적으로 생략했다. SI 자체 GIC FMU와 AP GIC FMU는 별개다. |
| Cortex-R82AE RAS | CL0·CL1 core/complex에 대한 FMU 등록이 있다. | SI cluster-utility 오류 레코드 뱅크가 없어 SCP 등록을 생략했다. ELF에 주입 함수가 있어도 알림·복구가 완성되지 않는다. |

### Linux 성능 모니터

[Arm perf 요구사항](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L3407)은 CPU PMU, SPE, DSU, CMN과 SMMU를 구분한다.
[Arm 공통 설정](../../sw-ref-stack/yocto/meta-arm-bsp-extras/recipes-kernel/linux/arm-bsp-extras-kmeta/cfg/arm-platforms/common-system.cfg#L33)의
활성 옵션과 두 빌드의 최종 `.config`를 대조하면 다음 세 항목이 공통으로 빠져 있다.

```text
CONFIG_ARM_SPE_PMU=y
CONFIG_ARM_CMN=y
CONFIG_ARM_SMMU_V3_PMU=y
```

[Apollo 커널 레시피](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-kernel/linux/linux-yocto-apollo-common.inc#L50)는
외부 kmeta를 제거하고 자체 defconfig와 선택한 fragment를 사용한다.
[기존 FVP DT](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/arm/apollo-fvp.dtsi#L639)와
[FVP defconfig](../../hsoc-stack/components/primary_compute/linux/arch/arm64/configs/apollo_fvp_defconfig#L323)부터 맞추는 편이 가장 작다.
QVP는 [CPU 인터럽트 연결](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/cpu.lua#L46)과
[DSU 정의](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo.dtsi#L596)를 기준으로 CPU PMU부터 검증한다.
실행 시 `/sys/bus/event_source/devices`, `perf list`, 부하 전후의 `perf stat`과 SPE 레코드를 각각 확인한다.
`perf` 패키지는 양쪽에 이미 설치되어 있다.

### QVP RAS와 FMU

- [FVP ATU](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-fvp/si0_ramfw/config_si0_platform.c#L156)와
  [QVP ATU](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_si0_platform.c#L176)가 다르다.
  [QVP FMU 설정](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_fmu.c#L149)은 여전히 ATW11을 참조한다.
  해당 창의 실제 대상, AP GIC FMU 모델과 부모 FMU 경로를 함께 확인해야 한다.
- [FVP R82AE 등록](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-fvp/si0_ramfw/config_ras_handlers.c#L47)과
  [QVP 생략 사유](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_ras_handlers.c#L238)를 대조했다.
  먼저 모델에 오류 레코드와 FMU 통지를 구현하고 SCP 등록을 복원한다.
- GIC-720AE와 CMN-S3AE의 SCP 처리 함수는 양쪽 ELF에 있다. 현재 두 DTB 모두 RAS FFH 노드 2개와 SPI 57·58이 있다.
  QVP에서 [CMN 모델](../../hsoc-stack/tools/qbox-platform/systemc-components/host_cmn_cyprus/include/host_cmn_cyprus.h)의 노드 탐색과
  [AP CPU RAS 모델](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/si_cl0/safety.lua#L201)만으로 CMN 및 GIC 자체 오류 전달을 입증할 수 없다.
  [GIC](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L2293)와
  [CMN](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L2377)은 주입, IRQ/FMU, SCP 처리, Linux CPER 또는 문서가 요구하는 복구 결과를 개별 확인해야 한다.

## 2. 구성은 반영됐고 동작 검증이 남은 항목

| v2.3 기능 | 현재 근거 | 남은 확인 |
|---|---|---|
| SCMI Performance 4.1과 QoS | 두 SCP ELF에 QoS 도메인이 있다. [FVP](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-fvp/si0_ramfw/Firmware.cmake#L31)는 Fast Channels를 켜고 [QVP](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/Firmware.cmake#L31)는 의도적으로 mailbox를 사용한다. | QVP 재시험에서 SCP `0x13:0x7 E_TIMEOUT`과 Linux cpufreq `-110` 2건이 기록됐다. 두 현상의 인과관계는 미확정이다. [Arm 성능 프로토콜 테스트](../../sw-ref-stack/test_automation/tests/test_scmi_perf)로 버전, 도메인, QoS 명령을 분리 검증한다. |
| [System Telemetry](../../arm-zena-css/documentation/topics/design/system_telemetry.md#L83) | 양쪽 커널에 SCMI telemetry가 있고 rootfs에 `stlm`이 있다. [이전 QVP 시험](../../qa-tests/PORTING-v2.3.md)에 샘플 증가 기록이 있다. | 현재 두 이미지의 1초 간격 `sensor_max` 및 `sensor_avg` 변화와 원상복구를 재확인한다. 참조 모델도 시험용 데이터다. |
| [CPU 격리](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L2586) | 양쪽에 rasdaemon과 `ts-ras-inject`가 있다. 배포 설정의 `CPU_ISOLATION_ENABLE=no`는 Arm 기본값이다. | 별도 시험에서만 활성화하고 오류 임계값 도달 후 online CPU 집합과 복원 결과를 확인한다. |
| [CAM](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L4940) | 양쪽에 cam-tool, cam-app-example이 있고 CL1 콘솔에 서비스 설정이 출력된다. | RPMsg 연결 후 정상 이벤트, 기한 위반, 연결 해제와 재접속을 검증한다. QVP 첫 부팅은 RPMsg 연결이 지연돼 차단됐고 재시험은 성공했다. |
| [DICE와 RKP](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L6537) | 양쪽 RSE에 `TFM_PARTITION_DPE=ON`, TF-A에 `DICE_PROTECTION_ENVIRONMENT=1`, 커널에 OPEN_DICE, DT에 예약 메모리, rootfs에 `/root/dice-bcc-client.py`가 있다. | BCC 전달과 호스트 서버의 데모 키 반환·복호화는 별개다. 두 단계 모두 최신 이미지에서 확인이 필요하다. |
| [BL31/32/33 암호화](../../arm-zena-css/documentation/topics/design/boot_process.md#L374) | 두 TF-A 빌드의 세 ENCRYPT 옵션이 1이고 AES-GCM과 세 암호화 산출물, Linux 부팅을 확인했다. | 가속기 사용 경로와 QVP의 하드웨어 수준 동등성은 부팅만으로 확정할 수 없다. |
| [부분 및 연속 FWU](../../arm-zena-css/documentation/topics/design/secure_firmware_update.md#L48) | 양쪽 FAT 디스크에 fw.cap과 partial-fw.cap이 있다. 배포 캡슐 바이트와 일치하며 부분 업데이트 대상은 SCP-FW, FIP, SI-CL1이다. | 복제한 플래시와 OTP를 유지한 상태에서 연속 2회 갱신, RSE 불변, Trial에서 Regular로 전환을 확인한다. |
| NI-710AE | 두 CL0 로그에 NCI 탐색과 APU 설정 성공이 있다. [QVP 호스트 7개 뱅크](../../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#L1262)가 구현돼 있다. | 접근 허용·거부 및 FMU 통지를 재검증한다. [Arm의 DSU 발신 ID 제한](../../arm-zena-css/documentation/topics/releasenotes.md#L256)과 AP GIC FMU 매핑 누락은 구분한다. |

## 3. 버전과 범위

- [Arm 의존성 표](../../arm-zena-css/documentation/topics/releasenotes.md#L90)의 RSE, SCP, TF-A, OP-TEE, U-Boot, Linux PREEMPT_RT, Zephyr revision이 각 Apollo HEAD의 조상임을 `git merge-base --is-ancestor`로 확인했다. U-Boot 문서 표기는 2026.04, 실제 콘솔은 2026.07-rc1이며 기준 SHA `57460fde4ba8`은 포함돼 있다.
- Wrynose, `build/tmp`, Apollo 배포판 `auto-ad-nexios`를 사용한다. 두 플랫폼의 SCP·TF-A ELF, RSE tfm_s.axf와 Trusted Services SP 3개(SE Proxy, SMM Gateway, RAS Inject Bridge)에서 Clang/LLD 22.1.0을 확인했다. OP-TEE OS는 양쪽 core 오브젝트에서 Clang 22.1.0을 확인했다. 호스트 Ubuntu 버전은 대상 기능으로 평가하지 않았다.
- [PMC100 MBIST](../../arm-zena-css/documentation/topics/design/mbist.md#L15)는 Cfg1 전용 선택 기능이며 별도 라이선스 레이어와 소스가 필요하다. 현재 Cfg2에는 적용 대상이 아니다. SBISTC와 구분한다.

## 4. 증거와 후속 순서

이번 조사는 기존 산출물과 로그를 읽었다. 새 빌드, 오류 주입, 플래시 변경은 수행하지 않았다.
로컬 증거는 재빌드 시 바뀔 수 있다.

- `build/tmp/work/apollo_{fvp,qvp}-poky-linux/` 아래 linux-yocto-rt 최종 설정, nexios-image rootfs, SCP ELF와 CMakeCache, TF-A run.do_compile, RSE CMakeCache
- `build/tmp/deploy/images/apollo-{fvp,qvp}/` 아래 manifest, DTB, 캡슐 디스크와 JSON. DTB는 dtc로 역변환하고 FAT는 mdir로 읽었다.
- `build/qbox-apollo-qvp/atfe-1214/` 아래 fvp-login, qvp, qvp-retry의 콘솔과 판정 파일. FVP는 로그인 후 remoteproc attached, QVP는 재시험에서 로그인 프롬프트와 RPMsg 연결을 확인했다.

1. FVP 성능 드라이버 세 개를 켜고 PMU 별 실측 기준을 확보한다. FVP에서 RAS·QoS 기준 결과도 기록한다.
2. QVP CPU PMU를 연결하고 SCMI 지연을 계측한다. SPE·CMN·PMCG는 모델별 지원 범위를 확인한 뒤 DT에 반영한다.
3. QVP AP GIC FMU와 R82AE 오류 경로를 복원하고 CMN 오류 처리를 검증한다.
4. [Arm Baremetal 테스트](../../sw-ref-stack/test_automation/tests/test_baremetal_demos) 중 GIC, CMN, R82AE, CAM, DICE와 연속 FWU에 해당하는 시험을 Apollo에서 재현한다. 이미지가 변경되는 시험은 각각 독립된 복사본에서 수행한다.
