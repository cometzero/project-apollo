# Arm Zena CSS v2.3과 Apollo FVP의 Linux 장치 트리

2026-12-16 기준 Cfg2 Baremetal 기본 4코어 구성을 비교했다.
참조 저장소는 `/srv/arm/arm-auto-solutions`이며 그 안의 `arm-zena-css`는
`aaaf6037cfc1`이다. 참조 빌드의 패치 적용 후 `rdaspen_fvp.dts`,
`rdaspen.dtsi`, `rdaspen-defs.dtsi`는 Apollo TF-A에 보존한 RD-Aspen 원본과 일치한다.

[Arm 머신 설정](../arm-zena-css/yocto/meta-zena-css-bsp/conf/machine/fvp-rd-aspen.conf)의
기본값은 `LINUX_DTS = "0"`이다. 이 경로에서는 FIP 안의 TF-A HW_CONFIG가
U-Boot을 거쳐 Linux에 전달된다. 부트로더는 전달 중 메모리와 chosen 등을
갱신할 수 있다. Apollo의 [별도 Linux DTB](../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/arm/apollo-fvp.dts)도
동일한 기본 구성으로 맞췄다. [TF-A](../hsoc-stack/components/primary_compute/trusted-firmware-a/fdts/apollo_fvp_fvp.dts)는
계속 빌드 시 코어 수를 반영한다. 별도 Linux DTB는 4코어 고정이다.

## 변경 전후

| 항목 | 기존 Apollo HW_CONFIG | 기존 Apollo Linux DTB | Arm v2.3 및 변경 후 두 DTB |
|---|---|---|---|
| 모델 | Apollo FVP | Apollo FVP | Zena CSS Fixed Virtual Platform |
| 첫 compatible | arm,apollo-fvp | arm,apollo-fvp | arm,zena-css-fvp |
| CPU / DSU PMU | 4 / 1 | 16 / 4 | 4 / 1 |
| GICR 영역 | 4 | 16 | 16 |
| L3 → SLC 및 L3 MPAM MSC | 있음 | 없음 | 있음 |
| SMD PL061, SPI 193 | 0x40750000 | 0x40750000 | 노드 없음 |
| PCIe4 ECAM | 0x10040000000, disabled | 동일 | 노드 없음 |
| 루트 포함 노드 / compatible 속성 수 | 91 / 74 | 135 / 103 | 89 / 72 |

GIC-A720AE의 multiview 구성에서 각 프레임을 개별 영역으로 기술한다.
16개 영역 중 기본 CPU 4개는 앞의 네 영역을 사용한다. Apollo 전용 GPIO와
PCIe 호스트를 기본 DT에서 제거했다. RSE의 GPIO 주소 변환과 FVP 모델은 유지했다.
기존 PCIe 실험 도구가 요구하는 호스트 노드는 이 DTB로 검사할 수 없다.

## AP 주소와 장치

아래 범위는 끝 주소를 포함하지 않는다. Arm과 변경 후 Apollo의 값은 모두 같다.
SPI 번호는 DT의 GIC_SPI 셀 값이다.

| 영역 | AP 주소 또는 범위 | 구성 |
|---|---|---|
| DRAM1 | 0x80000000–0xFF000000 | DT에 2032 MiB 기술, 상위 16 MiB 제외 |
| DRAM2 | 0x880000000–0xE00000000 | 22 GiB |
| Open DICE | 0x80008000–0x8000A000 | 8 KiB no-map |
| SI CL1 remoteproc | 0x100000–0x180000 | 각 128 KiB씩 리소스 테이블, vring 0·1, 버퍼 |
| SCMI 공유 SRAM | 0x180000–0x181000 | TX/RX 오프셋 0과 0x100, DVFS 0x13, 텔레메트리 0x1B |
| SI / AP RAS CPER | 0x181000 / 0xFFA00000 | 64 KiB / 1 MiB, SPI 58 / 57 |
| MHUv3 | 0x40030000, 0x40060000, 0x400C0000, 0x400F0000 | 각 192 KiB, SPI 112, 113, 120, 121 |
| GICD / ITS | 0x20800000 / 0x20840000 | 64 KiB / 256 KiB |
| GICR | 0x20880000–0x20C80000 | 16 × 256 KiB |
| PL011 / SBSA watchdog / 타이머 / PL031 | 0x1A400000 / 0x1A420000·0x1A430000 / 0x1A810000 / 0x300D0000 | 콘솔은 PL011, SPI 52 |
| VirtIO MMIO | 0x30020000, 0x30030000, 0x30040000, 0x30050000, 0x30060000, 0x30080000 | 각 64 KiB, SPI 257–261, 263 |
| CMN-S3 PMU / L3 MPAM | 0x100000000 / 0x141010000 | CMN SPI 17, L3 MSC 64 KiB |
| SMMUv3 | 0x1C0000000–0x1C8000000 | SPI 68, ITS 연결, PMCG 6개 |

모델의 `ros.dram_size=0x600000000`은 24 GiB다. DT의 두 메모리 뱅크는
합계 24560 MiB다. [aas-image.bb](../sw-ref-stack/yocto/meta-arm-auto-solutions/recipes-core/images/aas-image.bb)를
상속한 제품은 Cfg2에서 `mem=4064M`으로 Linux 메모리를 제한한다.
커널과 예약 영역을 빼면 사용자 공간의 가용 메모리는 더 작다.

[플래시 상세 맵](apollo-flash-map-v2.3-ko.md)의 AP와 RSE 배포 이미지를 다시 비교했다.
AP 4,771,840바이트와 RSE 4,943,872바이트 각각에서 주 GPT의 파티션 이름과
시작·끝 LBA가 대응하는 Arm 이미지와 일치했다. 펌웨어 내용은 서로 다를 수 있다.

## 검증 방법과 결과

- 두 배포 디렉터리의 `aas-image-fvp-rd-aspen.fvpconf`와
  `nexios-image-apollo-fvp.fvpconf`에서 모델 파라미터 59개를 비교했다.
  45개가 그대로 일치하고 나머지 14개는 UART 출력, 펌웨어, 디스크 경로다.
  두 모델은 `FVP_Zena_CSS_Cfg2` 11.32.zena_public+5다. ELF 인터프리터의
  Yocto 설치 경로가 다르며 두 파일의 `.text` 섹션은 일치한다.
- `./yocto_build.sh --machine apollo-fvp --keep-conf nexios-image nexios-bsp-initramfs`의
  8,965개 태스크가 성공했다. 기존 기본 머신 설정은 유지했다.
- `fiptool unpack --hw-config`로 Arm 일반 FIP와 Apollo의 일반·캡슐 FIP에서
  꺼낸 세 DTB 및 Apollo Linux 배포본 `apollo-fvp.dtb`가 모두 11,677바이트로 일치했다.
  SHA-256은 `a8cfdf7075cc06ba0029e959bf5b18ecdafa5ad4b3a6c8a2c8e39f9b0733493b`이다.
- [회귀 테스트](../tests/test_apollo_fvp_pcie_dts_contract.py)는 로컬 TF-A의 RD-Aspen,
  Apollo TF-A, Linux 소스를 각각 컴파일해서 비교한다. GPIO, systemd-boot,
  PCIe 프로파일 도구 테스트를 포함해 42개가 통과했다.

## Linux 부팅 비교

Arm은 참조 배포 경로의 기존 `runfvp_log_nsec_uart.txt`와 `runfvp_log_sec_uart.txt`를
사용했다. Apollo는 이번에 만든 제품 WIC로 부팅했다.
`build/qbox-apollo-qvp/fvp-dt-v23/fvp-boot/`의 `summary.txt`에서 RSE, SI CL0,
SI CL1, TF-A, U-Boot/Linux가 모두 통과했고 로그인 후 검사까지 422.919초가 걸렸다.

| 관측 항목 | Arm 참조 로그 | Apollo 제품 |
|---|---|---|
| Linux CPU와 GICR | 4개, 0x20880000부터 0x40000 간격 | 동일 |
| 커널 명령행 | maxcpus=4, mem=4064M | 동일, 루트 PARTUUID는 다름 |
| 초기 가용 / 전체 메모리 | 3981144 / 4161536 KiB | 3980480 / 4161536 KiB |
| SMMUv3 / PMCG | IAS·OAS 52비트 / 6개 등록 | 동일 |
| SCMI / SI CL1 | v2.0 / remoteproc 연결, ethsi1 | 동일 |
| VirtIO vda / vdb | 3718108 / 65537 섹터 | 3104644 / 65537 섹터 |

Apollo의 로그인 후 `/proc/device-tree`에서 두 DRAM 뱅크의 reg, 루트 compatible
세 값, GICR 영역 16개를 확인했다. CPU 0–3이 온라인이고 `/proc/iomem`의
상위 System RAM은 0x880000000–0x8FEE70000이다. 루트는 ext4 읽기·쓰기,
실패한 systemd 유닛은 0개였다. 두 로그 모두 UEFI PK·KEK·db·dbx 미정의,
SMMGW 로깅 서비스 탐색 실패 및 SEPROXY -140 메시지가 있었다.
별도 BSP 부팅, 캡슐 업데이트 실행과 개별 장치의 전체 기능 시험은 수행하지 않았다.

## Apollo QVP 적용

[QVP 머신](../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/apollo-qvp.conf)은
[apollo-qvp.dts](../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo-qvp.dts)에서
4코어 전용 `apollo-qvp.dtb`를 생성한다.
[apollo-qvp.dtsi](../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo-qvp.dtsi)는
QVP용 SoC 정의를 독립적으로 유지한다. MHU 주소와 SCMI 타임아웃은 QBox에 맞춘다.
Yocto는 같은 DTB를 TF-A HW_CONFIG와 QBox 실행 설정에 사용한다.
`PC_CPUS_COUNT`가 4가 아니면 DTB 선택을 중단한다.

QVP의 기본 4코어 DTB는 FVP의 89개 노드에 PCIe RC와 EPC를 더한 91개 노드다.
PCIe 호스트는 기본 활성화되며 EPC는 `QBOX_APOLLO_PCIE_EP_LOOPBACK=true`일 때 연결된다.
GPIO, I²C, SPI, I²S·오디오, DMA, DesignWare UART는
기본 Linux 장치 트리에서 제외했다. Saturn-V와 16코어 Linux DTS는 제거했고 QBox 모델은 유지했다.
SCMI 공유 SRAM은 FVP와 같이 루트의 `/sram@180000`에 위치한다.

| 항목 | FVP | QVP | 이유 |
|---|---|---|---|
| 모델 / 첫 compatible | Zena CSS Fixed Virtual Platform / arm,zena-css-fvp | Apollo QVP / arm,apollo-qvp | 소프트웨어에서 플랫폼 구분 |
| SCMI MHU TX / RX | 0x40030000 / 0x40060000 | 0x40030000 / 0x40060000 | CMU1 TZE, SPI 112 / 113 |
| CL1 MHU TX / RX | 0x400C0000 / 0x400F0000 | 0x400C0000 / 0x400F0000 | CMU2 TZE, SPI 120 / 121 |
| SMMUv3 combined SPI | 68 | 68 | 상승 에지, GIC INTID 100 |
| PCIe | Cfg2 기본 DT에 없음 | GPEX RC, 테스트용 EPC | QVP 전용 장치 |
| SCMI 응답 대기 | 드라이버 기본값 | 1000 ms | 에뮬레이션 지연 허용 |

QBox의 [메모리 모델](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/memory.lua),
TF-A 및 OP-TEE에서 두 번째 DRAM 뱅크를 기존 0x20000000000의 2 GiB에서
0x880000000의 22 GiB로 변경했다. Linux의 기본 `mem=4064M`은 유지한다.

PCIe 추가 전 4코어 일반·캡슐 FIP의 HW_CONFIG와 배포된 `apollo-qvp.dtb`의
SHA-256은 `de2ebab9ceeea1baddedc9286698f7da8f4fd87768a1745f525931e3d9f102b2`이다.
이전 4코어 DTB와 노드와 속성을 비교한 결과 차이는 0건이다.

### QVP 파일명 변경 전 검증 결과

- Yocto 제품·BSP 빌드 9,714개 태스크 성공, QBox 플랫폼 77개 및 호스트
  회귀 테스트 143개 통과. AP 메모리 맵 검사에서 DRAM2 주소와 크기가 일치했다.
- QBox 제품 이미지 두 차례 부팅 후 SSH로 확인했다. 첫 부팅의 U-Boot는
  총 24 GiB를 보고했고 Linux는 0x880000000–0x8FEE70000을 두 번째
  System RAM으로 사용했다. GIC LPI 속성 테이블은 0x880220000에 할당됐다.
  CPU 0–3이 온라인이며 WFI, cpu-sleep, cluster-sleep이 등록됐다.
- 첫 SSH 검사에서 잘못된 SCMI sysfs 경로를 조회했다. 두 번째 부팅에서
  `/sys/bus/scmi_protocol/devices/` 아래 장치 5개를 확인했다.
  SI CL1은 attached, RPMsg ethsi1은 생성됐고 실패한 systemd 유닛은 0개였다.
  실제 DT의 노드는 89개이며 기존 GPIO, PCIe, I²C, SPI 노드가 없었다.
  로그는 `build/qbox-apollo-qvp/qvp-dt-v23/`의 `qvp-guest.log`와
  `recheck/qvp-guest.log`에 있다.
- 기존 QVP에서도 관찰된 FF-A 알림 설정 오류 -95는 남아 있다.
  CMN·MPAM·PMCG의 기능, 22 GiB 전 영역, BSP·16코어 및 독립 QEMU
  부팅은 검증하지 않았다. 직접 부팅은 EFI가 제공하던 인자를 DTB 복사본에
  추가하는 단계까지 검사했다.

### 4코어 전용 DTS 정리 후 검증

- `nexios-image`와 `nexios-bsp-initramfs`의 9,714개 태스크가 성공했다.
  두 실행 설정 모두 `apollo-qvp.dtb`와 CPU 4개를 선택했다.
- QBox 플랫폼 테스트 77개와 호스트 테스트 248개가 통과했다.
  과거 F2/F3 PCIe 검증 자료가 없어 재현 테스트 1개를 건너뛰었다.
- QBox 제품 이미지 부팅 후 SSH에서 CPU 0–3, DT 노드 89개, SCMI 장치 5개,
  SI CL1 attached, ethsi1, 실패 유닛 0개를 확인했다.
  로그는 `build/qbox-apollo-qvp/qvp-dt-4core/qvp-guest.log`에 있다.
- Xen 호스트 DT는 별도 컴파일로 UART2·3 참조를 확인했다. Xen 및 BSP 부팅은 수행하지 않았다.
