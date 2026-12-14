# Arm Zena CSS v2.3의 Apollo 이식 계획

참조 워크스페이스는 `/srv/arm/arm-auto-solutions`, 제품 워크스페이스는 `/build/arm/arm-auto-solutions`다. 제품의 첫 이식 기준은 **RD-Aspen Cfg2, Baremetal, AP 4코어, Arm Automotive Solutions Demo**로 정한다. 이 구성은 이전 참조 환경과 같고 Safety Island CL1을 포함한다. 같은 Cfg2의 AP 16코어 구성도 별도 이미지로 검증했다. 제품에서는 `apollo-fvp`, `apollo-qvp` 순서로 같은 펌웨어 계약을 확인한다.

## Cfg2 참조 빌드와 부팅 검증

2026-12-02에 **v2.3의 공식 Cfg2 FVP 11.32.5에서 참조 이미지를 콜드 부팅하고 `PC Console`에 root로 로그인했다.** Linux가 AP CPU 4개를 온라인으로 표시했고 SI CL1에 remoteproc으로 연결됐다. 이 실행을 아래 Apollo 이식의 비교 기준으로 사용한다. 12월 5일 Apollo의 `build/`를 전체 삭제하면서 당시의 `build/fvp-boot/` 원본 로그도 이 체크아웃에서 삭제됐다. 아래 참조 시험표에는 12월 2일의 측정값을 보존했다.

기존 `/srv/arm/arm-auto-solutions/build` 전체를 삭제했다. 이 범위에는 `downloads`, `sstate-cache`, 기존 `tmp_baremetal`과 Apollo의 `apollo-qvp-xen-multiconfig`가 포함됐다. 참조 소스 두 개를 공식 `v2.3` 태그로 맞추고 외부 레이어와 kas 메뉴를 다시 생성했다. 호스트는 Ubuntu 24.04.3과 kas 4.8.1이다. 13.5 GiB RAM에 맞춰 이번 `build/conf/site.conf`에서 `BB_NUMBER_THREADS=6`, `PARALLEL_MAKE=-j4`, `BB_PRESSURE_MAX_MEMORY=1000`을 사용했다. [정리 기록](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/clean.log) · [선택한 kas 구성](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/menu-config.yaml) · [실제 BitBake 설정](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/effective-env.log)

| 검증 대상 | 결과 | 실제로 확인한 내용 |
|---|---|---|
| `virtual/kernel`, `firmware-fvp-rd-aspen` | PASS | 2,400개 태스크 성공. RSE ROM에 배치된 BL1 loader, BL1 main, DMA ICS가 원본과 일치한다. TF-A FIP 안에 BL2·BL31·BL32·BL33이 있다. SCP, Zephyr SI CL1, U-Boot, OP-TEE 및 서명 이미지를 배포했다. [펌웨어 레이아웃](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/firmware-layout.json) · [배포 파일 해시](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/core-deploy.json) |
| `aas-image:do_rootfs` | PASS | 6,777개 태스크 성공. `arm-auto-solutions` Wrynose, `fvp-rd-aspen`, `6.18.24-rt3-yocto-preempt-rt`와 패키지 726개를 조립된 rootfs에서 확인했다. [rootfs 검증](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/rootfs-result.json) |
| `aas-image` 배포 디스크 | PASS | 부팅에 사용한 최종 WIC는 1,903,671,296바이트, SHA-256은 `a18a6897f1476ef43affbbc61d476c43235e342a8fe2561cecbcc0ffb244852f`다. GPT의 256 MiB ESP에서 읽은 `EFI/BOOT/bootaa64.efi`와 `Image`가 각각 배포 EFI 부트로더 및 커널과 일치하며 두 번째 파티션은 ext4다. [부팅에 사용한 WIC 검증](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/deployed-wic.json) |
| 가이드의 `kas build .config.yaml` | PASS | Cfg2 11.32.5 설치 후 `fvp-rd-aspen-native:do_check_fvp`가 실행 파일과 `Crypto.so`를 검증했다. 8,830개 태스크가 모두 성공했다. 이 중 8,792개는 앞선 단계에서 완료되어 재실행할 필요가 없었다. [설치본 해시](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/installation.json) · [최종 빌드 로그](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/image.log) |
| 지정 FVP 11.32.5의 콜드 부팅 | PASS | RSE가 SCP를 통해 AP를 기동했고, SI CL1은 Zephyr 4.4.0을 실행했다. AP는 TF-A BL31과 OP-TEE 4.10.0, U-Boot 2026.07-rc1, EFI를 거쳐 Linux에 진입했다. [AP Secure 콘솔](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/pc-secure-console.txt) · [SI CL1 콘솔](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/si-c1-console.txt) |
| `PC Console` root 로그인 | PASS | 게스트에서 `id -u`는 `0`, 호스트는 `fvp-rd-aspen`, 커널은 `6.18.24-rt3-yocto-preempt-rt`, 배포판은 `arm-auto-solutions/wrynose`, 온라인 CPU는 `0-3`이었다. [로그인과 명령 출력](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/pc-console-login.txt) |
| 게스트와 플랫폼 종료 | PASS | root 셸의 `sync && poweroff` 후 Linux가 `reboot: Power down`을, RSE가 `System shutdown complete`를 출력했다. `runfvp`는 종료 코드 0을 반환했다. [AP UART](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/runfvp_log_nsec_uart.txt) · [RSE UART](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/runfvp_log_smd.rse_pl011_uart.txt) · [실행 결과](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/official-boot-result.json) |
| PFDI 모니터 | FAIL | SI CL1의 PFDI 서비스와 Linux의 진단 앱은 시작했으나 SCP 시간 약 10.423초에 AP 클러스터 0의 코어 0–3 각각에서 `PFDI monitor timeout`이 발생했다. 원인은 미확인이다. 제품 이식 시 heartbeat를 독립 시험 항목으로 둔다. [SCP UART](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/runfvp_log_si.cluster0_pl011_uart.txt) |
| 설치된 FVP 11.31.25의 호환 부팅 | FAIL | 수정 없는 v2.3 이미지 복사본으로 두 번 콜드 부팅했다. SCP 초기화와 SI CL1의 Zephyr 4.4.0 기동을 확인했다. 기본 실행 333초 동안 AP의 Secure·Non-secure UART는 모두 0바이트였고 Linux 로그인에 도달하지 못했다. [호환 부팅 결과](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/boot-20261202-rkvjcoto/compatibility-result.json) |

11.31.25의 두 번째 실행에서 Iris로 RSE Cortex-M 상태를 세 번 읽었다. RSE BL2가 DSU Cluster0 NI-710AE `PIDR0`을 읽는 명령 `0x3102d2b0`에서 precise BusFault가 발생했다. `BFAR=0x72000fe0`, `CFSR=0x8200`, `HFSR=0x40000000`이었고, RSE는 HardFault 처리기 `0x3102670c`에서 루프를 돌았다. v2.3 소스에서 이 레지스터에 매핑한 물리 주소는 `0x140e20fe0`이다. 11.32.5에서는 같은 RSE BL2가 DSU Cluster0의 탐색을 완료하고 SCMI를 통해 AP를 기동했다. [11.31.25 Iris 예외 스택](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/boot-20261202-rkvjcoto/attempt-02-iris/rse-iris.json) · [실제 BL2 ELF의 명령](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/boot-20261202-rkvjcoto/attempt-02-iris/fault-instruction.txt) · [11.32.5 RSE UART](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/runfvp_log_smd.rse_pl011_uart.txt)

공식 모델을 `~/.local/opt/arm/fvp-zena-css/11.32.5`에 설치하고 빌드 셸의 `FVP_CSS_ZENA_CFG2`를 그 아래 `bin/FVP_Zena_CSS_Cfg2`로 설정했다. `kas build .config.yaml`이 배포한 `.fvpconf`와 가이드의 `runfvp -t tmux --verbose`를 사용했다. 실행용 설정에서 일곱 입력 파일의 경로를 SHA-256이 같은 독립 복사본으로 바꿨다. 별도 tmux 세션에서 UART를 실행별 로그로 수집했다. 모델 공급자, 플러그인, 하드웨어 설정값과 provisioning 주소는 배포 설정을 따랐다. [실행 명령](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/launch.sh) · [실행 입력과 해시](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/official-11.32.5-ipht9bvs/launch-inputs.json) · [v2.3 부팅 및 종료 가이드](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/v2.3/documentation/topics/user_guide/reproduce.md)

### Cfg2 AP 16코어 추가 검증

`/srv/arm/arm-auto-solutions/build-cfg2-16cpu`에서 `PC_CPUS_COUNT_DEFAULT=16`으로 같은 v2.3 데모를 빌드했다. 8,830개 태스크가 성공했고, SCP의 `SCP_PC_CONFIGURED_CORES_COUNT`와 TF-A의 `PLATFORM_CORE_COUNT`는 모두 16이었다. 최종 WIC의 EFI 부팅 항목과 실행 중인 Linux의 `/proc/cmdline`에서 각각 `maxcpus=16`을 확인했다. [빌드 결과](../../build/fvp-boot/zena-css-v2.3-cfg2-16cpu-20261202-9tdpal6k/build-evidence.json) · [부팅 입력과 EFI 항목](../../build/fvp-boot/zena-css-v2.3-cfg2-16cpu-20261202-9tdpal6k/launch-inputs.json)

공식 모델 11.32.5에서 Linux가 MPIDR 기준 4개 클러스터의 코어 4개씩을 기동했다. `PC Console`의 root 셸에서 `online`과 `present`는 모두 `0-15`, `/proc/cpuinfo`의 프로세서 수는 16이었다. 게스트 검사 프로세스가 `sched_setaffinity`로 코어를 하나씩 선택한 뒤 `/proc/self/stat` 필드 39를 읽었고, 실제 실행 CPU가 0부터 15까지 모두 요청값과 일치했다. [게스트 명령 출력](../../build/fvp-boot/zena-css-v2.3-cfg2-16cpu-20261202-9tdpal6k/pc-16cpu-proof.txt)

`sync && poweroff` 후 Linux가 `reboot: Power down`을, RSE가 `System shutdown complete`를 출력했고 `runfvp`는 종료 코드 0을 반환했다. PFDI 타임아웃은 `poweroff` 직전 SCP 콘솔에 0건이었고 종료 과정에서 AP 16코어에 각각 1건씩 기록됐다. SCP 시간은 29.625350–29.625890초였다. 타임아웃 원인은 미확인이다. [종료 직전 SCP 콘솔](../../build/fvp-boot/zena-css-v2.3-cfg2-16cpu-20261202-9tdpal6k/scp-before-poweroff.txt) · [최종 SCP UART](../../build/fvp-boot/zena-css-v2.3-cfg2-16cpu-20261202-9tdpal6k/runfvp_log_si.cluster0_pl011_uart.txt) · [16코어 검증 결과](../../build/fvp-boot/zena-css-v2.3-cfg2-16cpu-20261202-9tdpal6k/result.json)

## 참조 릴리스

| 항목 | 출시 소스와 적용 시 주의점 |
|---|---|
| 기준 태그 | 이식 전 v2.2 기준은 `arm-zena-css bf34d9e71f67`, `sw-ref-stack a42c7d9dee23`이다. 준비 브랜치에 고정한 v2.3은 각각 `aaaf6037cfc14133b34c08fe9422916bc475eea7`, `13cdb120e04aae2277cb072362b9eb0bd02352a9`이다. 두 저장소 모두 v2.2와 v2.3의 이력이 갈라진다. |
| Yocto | Walnascar에서 Wrynose로 전환한다. BitBake 2.18, OE-Core, meta-yocto가 독립 저장소다. `arm-auto-solutions` 배포판과 `meta-arm-bsp-extras`가 EWAOL/Cassini 기반 조합을 대체한다. 데모 대상은 `aas-image`, 일반 BSP 대상은 `core-image-minimal`이다. 데모는 RT 커널, 기본 BSP는 일반 커널을 선택한다. |
| 빌드와 모델 | kas 4.8.1과 Ubuntu 24.04를 사용한다. baremetal 배포 위치는 `build/tmp`, virtualization은 `build/tmp_virtualization`이다. FVP는 별도 설치한 `11.32.zena_public_5`이며 레시피가 변형·호스트 아키텍처·버전·실행 파일 및 `Crypto.so` SHA-256을 검사한다. |
| 부트와 보안 | SCP, RSE, TF-A, OP-TEE 및 OP-TEE용 Trusted Services 파티션이 ATfE 22.1.0을 사용한다. DICE/DPE가 기존 PSA Initial Attestation을 대체한다. 암호화된 BL31/32/33, 연속 및 부분 FWU, RSE·SI 이미지의 서명·배치를 기존 부트 플로에 대조한다. |
| 안전·통신·가상화 | CMN-S3AE/GIC-720AE/Cortex-R82AE RAS, AP GIC FMU, Linux 결함 코어 격리, SCMI Performance v4.1/QoS 및 System Telemetry가 추가됐다. Cfg2에서는 CAM, 가상화 HIPC, Xen FF-A/PSA 및 MPAM이 기존 Apollo 기능과 겹친다. |
| 변형별 범위 | Cfg4는 TMEx GPU와 Mali-C720AE ISP를 갖는 Vision Complex이며 baremetal을 지원한다. Cfg1의 PMC100 MBIST는 별도 라이선스 입력을 쓰는 선택 기능이다. FVP의 MPAM 검증은 레지스터 설정과 읽기까지다. 캐시 점유율·성능 격리는 해당 모델로 판정할 수 없다. DSU NI-710AE의 SI/DSU 접근 주체 구분, FVP의 MTE에도 릴리스 제한이 있다. |

공식 기능과 알려진 제약은 태그의 릴리스 노트를 따른다. 소스 재현에는 실행한 프로파일의 레시피와 kas lock을 사용한다. 특히 RSE와 SCP의 릴리스 노트 표에 적힌 SHA가 실제 레시피와 다르다. 아래 두 저장소는 레시피의 SHA와 각 upstream의 `aas_v2.3^{}`가 일치한다. [Zena 릴리스 노트](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/v2.3/documentation/topics/releasenotes.md) · [공통 릴리스 노트](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/v2.3/documentation/topics/release_notes/v2_3.md) · [공식 재현 가이드](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/v2.3/documentation/topics/user_guide/reproduce.md) · [MPAM 검증 범위](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/v2.3/documentation/topics/design/mpam.md)

## 브랜치를 시작할 리비전

`이전 기준..HEAD`는 현재 저장소에서 검토할 first-parent 커밋 범위다. 숫자는 다시 적용할 후보 수이며, 실제 반영 여부는 새 릴리스 패치를 올린 뒤 판단한다. 초기 조사 당시의 전체 SHA, 브랜치와 미커밋 파일 목록은 [제품 저장소 인벤토리](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/apollo-replay-inventory.json)에 있다.

| 저장소 또는 공급자 | v2.3의 원 소스 | Apollo에서 검토할 범위와 작업 |
|---|---|---|
| Linux RT | `61009d487b66b56d967a7d05e9ef15a05be8ca66`, kernel-cache `f94e250f9bd55d855b1a41e3cd72beebb3849ae3` | `878f4a23dbbd..c318c0c5f089` 72개와 `c318c0c5f089..fdc1c8fc9c15`의 in-tree 모듈·설정 커밋 7개. RT 6.18.5 제품 변경을 RT 6.18.24 위에서 선별한다. 일반 커널을 쓰는 BSP는 `b1ba5428513b52c2bd6acfd3ad0a910f699bc395`에서 별도로 검증한다. |
| U-Boot | `57460fde4ba84d67de4066ee1141e89e8139ed23` | `5020ac6ca336..312634600420` 8개. 선택된 공급자는 `devupstream:target`, PV는 `2026.04+git`이며 부팅 배너는 `U-Boot 2026.07-rc1`이다. 이식 기준은 왼쪽 소스 리비전과 공식 패치 19개다. |
| TF-A | `df543358efd1e2274c3424dcb28ad069d42013d5` | `a3c2fa3bb639..b79b52d05c2e` 12개. RD-Aspen 새 보드의 DICE, 전원 및 부트 코드를 먼저 받아 FVP/QVP의 차이를 재작성한다. |
| OP-TEE / Trusted Services | OP-TEE `4d0b6a60dabc7df0fd49d21e22cb38ce0046e10b`, TS `a5db25bc3f2892781a07620af5d6625900988281` | OP-TEE `61cb3c23a1e1..a2a275865d65` 1개는 `.gitignore` 변경이다. TS는 Yocto 레시피가 소유한다. 새 SP 구성, RAS·FWU·FF-A 통신과 UEFI capsule을 함께 확인한다. |
| RSE 펌웨어 | 새 `rse_fw`의 `278175cc0cf51d2bdd6aa42b68acb2e1545ad915` | 이전 `trusted-firmware-m`의 `d6ed990bb5f2..94c5d43ae48c` 17개에서 제품별 provisioning, 플래시 배치와 QBox 시작 조건을 추린다. 새 저장소에서 브랜치를 시작하고 `rse-fw`, `rse-fw-scripts-native`, TF-PSA-Crypto·MCUboot 등 recipe-pinned 의존성에 맞춘다. |
| SCP-firmware | 새 Arm automotive SCP 저장소의 `dd5219afc95f22b2c9aa09db84e9e05bc3e4fbaf` | `d8d435e792fd..f8c34b962598` 51개. RD-Aspen의 CMN, 클록, SCMI v4.1, 전원 도메인 초기화 위에 Apollo 플랫폼 등록과 QVP 전원 제어 차이를 옮긴다. |
| Zephyr / SI CL1 | 4.4.0 `684c9e8f32e4373a21098559f748f06915f950c9`, CAM v1.1.1 `967d8478cf8f01b1703f29c1f927ef106d78f48c` | Zephyr `69df4c76c5bb..992228a26f3f` 1개. 2.3의 SI용 Zephyr 패치 5개를 먼저 적용한다. `zephyr-cam.inc`가 정하는 CAM 앱 루트와 새 CMSIS 구성에서 보드·OpenAMP·gPTP·IRQ를 연결한다. 제품 앱 `zephyr_hsoc_src`는 해당 앱의 이력을 유지한다. |
| Xen / xen-tools | 둘 다 4.21 `1c72306b1f0b4dc533954f678361044f8083dccc` | `06af9ef22996..7b12c6964b53` 9개. release OE/Arm 패치 위에 제품 고유 5개를 재적용한다. `scripts/setup/prepare_xen_source.sh`의 구 리비전·패치 목록과 중복되는 적용 경로를 정리한다. |
| PFDI 사용자 공간 및 AutoSD | v1.2.1 `46021f2fb98d77115e8e2294afd00275f7c716d3` | 현재 `autosd/pfdi`는 v1.1 `ff9b4e4e73bf`다. `arm64_payload_build.sh`와 RPM 입력을 새 태그·커널 ABI에 맞추고 CLI/라이브러리와 드라이버 쌍을 시험한다. |

RSE와 SCP는 Arm Automotive Solutions 그룹의 `rse_fw.git`와 `scp-firmware.git`에서 각각 `aas_v2.3` 태그를 가져온다. SCP는 `gitsm` 레시피이므로 해당 커밋의 하위 모듈도 초기화한다. RSE의 TF-PSA-Crypto·MCUboot 등은 `rse-fw-src.inc`가 각 SHA를 별도로 고정한다. [RSE 릴리스 소스](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/rse_fw/-/tree/278175cc0cf51d2bdd6aa42b68acb2e1545ad915) · [SCP 릴리스 소스](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/scp-firmware/-/tree/dd5219afc95f22b2c9aa09db84e9e05bc3e4fbaf) · [RSE 의존성 lock](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/v2.3/yocto/meta-zena-css-bsp/recipes-bsp/rse-fw/rse-fw-src.inc)

QBox `c9d8055cdb4e`, libqemu `f24544a55636`, qbox-platform `4eb5bed63b92`, meta-hsoc-bsp `ba79cf376a4d`, meta-hsoc-auto-solutions `90bf38b0cddc` 및 `zephyr_hsoc_src c4ca6ebf3719`는 제품 고유 이력이다. 이 저장소들은 각각 현재 제품 HEAD에서 이식 브랜치를 만들고, 위의 릴리스 변경 중 자신이 소유한 인터페이스를 적용한다. Buildroot, gem5, vMCU 및 나머지 AutoSD 도구는 이 릴리스가 소스 리비전을 지정하지 않는다.

실제 Cfg2 참조 빌드에서 Linux RT의 `do_patch` 직후 원 SHA 위에 45개 커밋이 쌓였다. 이식용 브랜치에서 제품 변경을 얹기 전 대조할 tree는 `0a95b79627ba1c4531aab30bedc4c215f851ed84`다. 이 Linux 기준은 데모 프로파일에 해당한다. [커널 patch tree 검증](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/kernel-patch-tree.json)

BitBake가 실제 적용한 U-Boot 19개 패치의 소스 tree는 `efaf927aea5b`, TF-A 본체 82개는 `ca4f4b2619db`, mbedTLS 하위 모듈 1개는 `22eb569398e2`였다. 세 값 모두 아래 이식 시험의 출발점과 일치한다. [참조 빌드와 패치 대조](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/firmware-patch-tree.json)

### 실제 패치 대조 결과

| 대상 | 임시 Git 인덱스에서 확인한 내용 | 제품 이식 때 필요한 판단 |
|---|---|---|
| U-Boot | 릴리스 패치 19개 후 제품 커밋 8개 중 7개 자동 적용. `2e160407e1d8`은 `board/armltd/vexpress64/Makefile`에서 충돌한다. | 새 RTL/FPGA 플래그와 Apollo Cfg2 capsule 선택을 함께 유지한다. 중복 capsule C 구현은 식별자 세 개를 치환하면 릴리스와 동일하므로 양쪽 defconfig의 선택을 확인하고 공통 구현을 사용한다. |
| TF-A | 릴리스 본체 82개와 mbedTLS 하위 모듈 패치 1개 후 12개 중 11개 자동 적용. `059ccacc6471`의 `.gitignore`를 수동 병합했다. | 충돌 없이 옮겨지는 Apollo 보드 복사본에서 `dice.mk`가 누락된다. Cfg2 DICE, FVP suspend 후 RAS 복원, `system_reset2`, QVP SCMI shutdown을 각각 확인한다. |
| Xen | OE 패치 6개와 Arm 패치 61개를 적용한 source tree는 `07566df6c6bc`다. 기존 ncurses·pygrub·NOCPUID 관련 4개가 릴리스에 포함됐고, 남은 5개는 순서대로 적용되어 tree `3a3c3374f27c`가 됐다. | `758eeaaaed42`, `33f5446b17e9`, `228e2d532dc2`, `132c8ee451a3`, `7b12c6964b53` 순으로 도메인 권한/수명주기·vPL011 요구를 검증한다. |

위 검사는 소스와 패치 순서에 대한 결과다. 제품 펌웨어 실행과 Xen 세 도메인 부팅은 후속 검증 항목이다. [U-Boot·TF-A 재현 기록](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/firmware-dry-port.json) · [Xen 패치와 트리 비교](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/xen-dry-port.json)

## 제품 저장소에 반영할 순서

1. **제품 기준과 참조 태그를 고정했다.** 루트 `work/apollo-qbox-upgrade-20261201`의 `eed90793e235`에서 `work/arm-zena-css-v2.3`을 분기했다. 이 커밋에는 Linux in-tree 모듈, 두 제품 Yocto 레이어, AutoSD 변경 및 Xen `7b12c6964b53`가 포함돼 있다. 준비 브랜치에서 두 참조 저장소를 위 표의 공식 v2.3 태그로 고정했다.
2. **Wrynose 레이어로 전환했다.** 제품은 `sw-ref-stack/yocto/kas/repos.pinned.yml`의 리비전 10개 중 9개를 그대로 사용한다. `meta-arm`은 upstream `052c2cf333ec`로 고정했다. Apollo가 사용하는 `meta-arm/`과 `meta-arm-toolchain/`은 릴리스 리비전 `01c33e494636`과 동일하다. `meta-security` 리비전 `3b3a25cf5d2d`의 dm-verity 이미지 클래스와 initramfs 구성은 `meta-hsoc-auto-solutions`에 포함했다. 빌드 진입점은 독립 OE-Core·BitBake를 사용한다. FVP·QVP·Xen 템플릿은 `meta-yocto/meta-poky`와 `meta-arm-bsp-extras`를 포함한다. 세 템플릿은 `layers/meta-arm`과 `layers/meta-secure-core`를 직접 사용한다. Arm v2.3의 Trusted Services 브랜치 선택, RAS 도구 및 OP-TEE 연동, fiptool과 EDK2 호스트 빌드 변경은 `meta-hsoc-bsp`에서 관리한다. 커널 모듈 서명 키는 Apollo 커널 메타데이터가 공유 빌드 디렉토리에 배치한다. [릴리스 레이어 lock](../../sw-ref-stack/yocto/kas/repos.pinned.yml)
3. **컴포넌트마다 릴리스에서 새 브랜치를 만든다.** 위 표의 원 SHA에서 `apollo/zena-v2.3` 같은 새 분기를 생성한다. 같은 프로파일의 `bitbake -e <recipe>`에서 다중 `SRCREV`, `SRC_URI`, 패치 순서와 하위 저장소를 확정하고, 제품 변경 전 tree를 참조 빌드의 `do_patch` 결과와 대조한다. BitBake가 레이어 패치를 적용하는 fetch 모드와 `externalsrc` 모드에서 패치 적용 주체를 하나로 정한다. 그 위에 표의 후보를 기능 단위로 옮기고 `git range-diff <old-base>..<old-tip> <release-patched>..HEAD`로 누락·흡수·재작성을 기록한다. 이후 `git merge-base --is-ancestor <release-raw> HEAD`와 빌드·기능 검사를 통과한 HEAD를 제품 gitlink로 고정한다.
4. **펌웨어 인계 지점부터 연결한다.** `meta-hsoc-bsp/recipes-bsp`의 TF-M 작업 디렉터리 참조를 `rse-fw`의 sysroot와 `rse-fw-scripts-native`로 옮긴다. Cfg2에서 RSE의 ROM·OTP/flash, SCP, TF-A BL2/31, OP-TEE/TS, U-Boot 및 SI CL1 이미지를 새 레시피의 주소·크기·서명 규칙으로 묶는다. 각 도메인의 UART로 RSE provisioning/ready, SCP의 AP release, TF-A/OP-TEE 인계, U-Boot의 UEFI 슬롯 선택, SI CL1 CAM 준비를 순서대로 확인한다. [참조 펌웨어 조립 레시피](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/v2.3/yocto/meta-zena-css-bsp/recipes-bsp/images/firmware-fvp-rd-aspen.bb)
5. **제품 커널·이미지를 이식한다.** `auto-ad-nexios.conf`와 `nexios-image.bb`의 EWAOL/Cassini 의존을 새 distro·이미지 feature에 매핑하고 A/B UKI, dm-verity/rootrw, 계정·서비스, capsule·롤백 및 BSP initramfs 동작을 유지한다. QVP/FVP defconfig와 Linux/OOT 이력은 아래 표대로 합친다. `run_fvp.sh`, `run_qbox_yocto.sh`, QBox provider와 AutoSD 도구는 실제 `DEPLOY_DIR_IMAGE`·provider 산출물을 사용하도록 정리한다. 기존 제품이 별도 `TMPDIR`을 유지할 경우에도 그 값은 실제 BitBake 설정에서 확인한다.
6. **FVP를 기준으로 QBox와 Xen을 검증한다.** 먼저 제품 `apollo-fvp`에서 BSP와 제품 이미지의 부트를 재현한다. QBox, libqemu, qbox-platform은 새 펌웨어가 실제 사용하는 MMIO·IRQ·SCMI 메시지 차이를 추적해 모델·Lua·테스트를 함께 갱신한다. 이후 `apollo-qvp`의 같은 부트 체인, Xen DomC/DomD/DomU, AutoSD RPM 및 부팅을 확인한다. Cfg4 Vision이나 라이선스가 필요한 MBIST는 각각 별도의 변형·입력·시험 증거를 붙인다.

### Apollo Wrynose 빌드 검증

QVP·FVP에서 `nexios-image`와 `nexios-bsp-initramfs`의 BitBake 의존성 그래프를 생성했다. Xen 구성에서는 14,096개 레시피를 오류 없이 파싱했다. `apollo-xen-guests:do_deploy`는 DomC·DomU의 Zephyr 배포와 DomD의 Linux initramfs 완료 태스크에 의존한다. [QVP 그래프](../../build/wrynose-validation/graph-qvp.log) · [FVP 그래프](../../build/wrynose-validation/graph-fvp.log) · [Xen 그래프](../../build/wrynose-validation/xen/task-depends.dot)

별도 빌드 디렉터리에서 QVP의 `nexios-bsp-init` 소스를 풀고 `fiptool-native 2.14.1`을 컴파일했다. 생성한 호스트 도구가 공식 Cfg2 참조 이미지의 `fip_with_bl2.bin`에서 BL2·BL31·BL32·BL33을 포함한 15개 항목을 읽었다. FVP 구성에서는 `fvp-rd-aspen-native:do_check_fvp`가 Cfg2 11.32.5의 실행 파일과 Crypto 플러그인을 확인했다. [QVP 컴파일](../../build/wrynose-validation/compile-fiptool.log) · [FIP 내용](../../build/wrynose-validation/fiptool-info.log) · [FVP 모델 검사](../../build/wrynose-validation/check-fvp.log)

Apollo Baremetal은 v2.3과 같이 빈 OTP를 배포한다. QVP 런처가 첫 실행에 같은 빌드의 ROM·RSE flash·provisioning bundle을 공식 Cfg2 모델에 전달해 64 KiB OTP를 생성하고, 이후 같은 입력에 대해 저장된 OTP를 재사용한다. [실행 방법](../apollo-qvp-yocto-qbox-runbook.md)

### Apollo Baremetal 이식 검증

2026년 12월 6일 Apollo 4코어 QBox가 슬롯 A에서 Linux를 부팅했다. RSE 기동부터 로그인 프롬프트까지 53분 31초가 걸렸다. root 셸에서 SCMI 텔레메트리 릴리스 시험 3개를 실행한 뒤 전원을 껐고, Linux와 RSE 양쪽의 종료 로그를 확인했다. [게스트 실행 및 판정](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/boot-telemetry-verification.json)

| 항목 | 실행 결과 |
|---|---|
| Yocto 이미지 | 빈 `build/`에서 시작해 `MACHINE=apollo-qvp`, `DISTRO=auto-ad-nexios`로 `build/tmp`에 빌드했다. 최종 빌드는 9,589개 태스크가 성공했고 이 중 9,357개를 재사용했다. `20261205205546.wic`의 EFI 파티션은 320 MiB다. A/B 두 UKI의 서명과 두 root 슬롯의 dm-verity를 검증했다. [BitBake 로그](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/product-gpio-build.log) · [WIC 검증](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/apollo-v23-gpio-20261205205546/wic-validation.json) |
| NI-710AE 탐색 | QBox 4코어의 RSE BL2가 SYSCTRL, Peripheral, DSU 0~3, SMD를 순서대로 탐색했다. SYSCTRL·Peripheral·SMD의 APU 설정을 마쳤고 Arm v2.3의 탐색 검사 9개가 통과했다. 공식 Cfg2 11.32.5에서는 리셋 시 호스트 APU 23개의 제어값이 `0x8`, 각 APU의 8개 영역 레지스터가 모두 0이었다. [QBox 탐색 결과](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/ni710ae-discovery.json) · [FVP 리셋 레지스터](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/ni710ae/fvp-reset-regs.json) |
| SCMI 전원 상태 | QBox에서 AP 전원 인가 직후 RSE의 첫 조회 시점에는 SCP가 메일박스를 소유했다. 이어 동일한 메시지 헤더 `0x4405`로 성공 상태와 전원값 `0x20111`이 도착했다. 응답을 확인한 RSE는 TF-M으로 진입했다. [메일박스 및 UART 측정](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/ni710ae/scmi-readback.json) |
| 펌웨어 패키징 | 최종 RSE flash에 서명된 CL0·CL1은 복호화 후 SCP·Zephyr 빌드 원본과 일치했다. AP FIP A의 BL31·BL32·BL33는 모두 AES-GCM 암호화 헤더를 포함하며 각 평문의 SHA-256은 RSA-PSS로 서명된 콘텐츠 인증서와 일치했다. FIP B는 업데이트를 위한 2,359,296바이트의 빈 파티션이다. [RSE 펌웨어](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/apollo-v23-gpio-20261205205546/firmware-validation.json) · [AP FIP](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/apollo-v23-gpio-20261205205546/ap-fip-validation.json) |
| AP 인증 복호화 | Apollo TF-A BL2에 v2.3의 DPE 호출과 암호화 FIP 로드 경로를 이식했다. 최종 배포 FIP의 BL31·BL32·BL33을 각각 인증 복호화해 빌드 원본과 대조했다. 이미지마다 암호문과 태그를 한 비트씩 변경한 6건은 모두 거부됐다. [검증 결과](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/ap-fip-plaintext.json) |
| QBox 측정 부팅 | BL2가 BL31·OP-TEE·U-Boot를 메모리에 로드하고 BL31로 제어를 넘겼다. 공개 DPE 체인의 ES256 서명 3개를 체인 내 루트 공개키로 확인했다. 마지막 인증서의 FW_CONFIG, BL31, HW_CONFIG, BL32, BL33 측정값은 배포 FIP의 평문 SHA-256과 일치했다. [공개 체인 및 이미지별 측정값](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/ap-dpe-public-chain.json) |
| BL31의 SVE 초기화 | 기존 libqemu에서 `CPTR_EL3.EZ=1, TFP=1`일 때 BL31의 `MSR ZCR_EL3, X0`가 부동소수점 접근 예외(EC `0x07`)를 발생시켰다. Arm의 ZCR_EL3 접근 규칙은 EL3에서 EZ가 1이면 쓰기를 허용하고 0이면 EC `0x19`를 발생시킨다. [QBox 예외 기록](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-7vy9bck2/bl31-sve-result.json) · [Arm ZCR_EL3 의사 코드](https://www.df.lth.se/~getz/ARM/SysReg/AArch64-zcr_el3.html) |
| libqemu 트랩 회귀 시험 | 같은 ELF를 수정 전후의 QBox용 라이브러리로 실행했다. 수정 후 `cortex-a720ae`와 `max` 모두 FP를 차단해도 ZCR_EL1/2/3을 읽고 쓸 수 있었다. SVE와 FP를 모두 차단하면 ZCR 접근은 EC `0x19`, FADD는 EC `0x07`이었다. EL1에서 실행한 PTRUE와 ZCR_EL1 읽기도 각각 지정된 EL1, EL3으로 트랩됐다. [EL3 시험](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/ni710ae/zcr/result.json) · [교차 EL 시험](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/ni710ae/zcr/cross-el/result.json) |
| AP에서 SMD GPIO 접근 | BL31 수정 후 QBox에서 Linux 4코어가 온라인이 됐다. 초기 AMBA 탐색 중 PL061의 PID0(`0x40750fe0`) 읽기에서 동기 외부 어보트가 발생했다. 커널 DT는 이 GPIO를 선언했지만 당시 RSE BL2의 로그에는 AP ATU 영역 0~8만 있었다. Apollo Baremetal용 RSE에 `0x40750000 → 0x20000d0310000`의 4 KiB Non-secure 매핑을 추가했다. 새 부팅에서 RSE가 영역 9를 설정했고, AP 물리 주소공간에서 같은 PID0를 읽어 `0x61`을 얻었다. [ELF 매핑](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/rse-ap-atu-table.json) · [AP PID0 읽기](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/ap-pl061-pid0.json) · [커널·RSE 원인 기록](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-ppq9plla/ap-linux-amba-fault.json) |
| QBox Linux·스토리지 | 게스트에서 UID 0, `6.18.5-rt3-yocto-preempt-rt`, 온라인 CPU `0-3`, GPIO ID `00041061`과 드라이버 `pl061_gpio`를 읽었다. `/dev/mapper/rootfs`의 dm-verity 상태는 `V`였고 루트 해시는 최종 WIC와 일치했다. [게스트 명령과 반환값](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/guest-commands.jsonl) · [스토리지](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/guest-storage.json) |
| QBox SCMI 텔레메트리 | 실제 게스트의 `/dev/scmi/tlm_0`에서 이벤트 탐색·목록·활성화/읽기/비활성화가 통과했다. 두 샘플의 최댓값/평균은 246/122, 237/121이었고 두 이벤트 모두 타임스탬프가 증가했다. 마지막 조회에서 수집과 타임스탬프가 모두 비활성화됐다. [릴리스 시험](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/guest-verdict.json) |
| SI CL1 PFDI | QBox의 SCP가 CL1 네 코어의 온라인 메시지를 각각 수신했다. 이후 SCP 타이머의 25초 기한이 지나 네 코어가 모두 timeout을 기록했다. 같은 실행에서 Zephyr uptime이 음수에 해당하는 64비트 값으로 돌아갔다. 시간 역전이 발생한 정확한 명령은 확인되지 않았다. [코어별 메일박스·타이머·UART](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/ni710ae/pfdi-after-online.json) |
| FVP 텔레메트리 | 공식 Cfg2 11.32.5에 Apollo의 커널과 SCP, 참조 DT와 AAS 루트 파일시스템을 조합해 릴리스 시험 3개가 통과했다. 게스트에서 두 차례 읽은 최댓값/평균은 216/123과 244/131이었고 측정을 끈 뒤 두 이벤트가 비활성화됨을 확인했다. [게스트 출력과 타임스탬프](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/apollo-linux-scp-fvp/telemetry-summary.json) |

전체 플랫폼 검사는 실패했다. Linux에서 CL1 remoteproc의 probe가 `-19`를 반환해 RPMsg가 연결되지 않았고, SCP와 Linux에서 PFDI 타임아웃이 발생했다. OP-TEE는 초기 저장소 항목 삭제에서 `-140`을 기록했다. 종료 시 systemd는 남은 DM 장치 하나를 해제하지 못했다는 경고를 기록한 뒤 전원을 껐다. [콘솔](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/qbox-primary-console.log) · [검증 범위와 경고](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/boot-telemetry-verification.json)

실행은 `--keep-running-after-pass`로 시작했고 RSE의 전원 종료 확인 후 검증 프로세스를 종료했다. 원래 런처 결과에는 `qbox_platform_failed:-15`가 남아 있다. systemd의 OSC 제어 문자열 사이에 출력된 로그인 프롬프트를 런처가 지우던 문제를 수정했다. 같은 UART를 재판정해 로그인 검출, 이전 커널 패닉 검출, CL1·PFDI 실패를 각각 확인했다. [원래 결과](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/result.json) · [재판정](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/canonical-product-v23-c46ryrtq/boot-telemetry-verification.json)

### RSE·SCP의 첫 부팅 조건

- **ROM과 OTP.** v2.3 RSE ROM에는 `bl1_loader`가 `0x0`, `bl1_main`이 `0x5800`, DMA ICS가 `0x1f000`에 들어간다. Apollo QVP는 빈 OTP와 같은 빌드의 서명된 프로비저닝 번들을 배포한다. 첫 실행에서 생성한 64 KiB OTP로 RSE BL1이 실제 BL2를 인증하고 복호화했다. [첫 실행과 재사용 기록](../../build/qbox-apollo-qvp/baremetal-v23-telemetry-zTrXslGR/final-deployed-otp.json)
- **RSE에서 SCP로 AP 기동.** Cfg2 양쪽의 MHU·공유 SRAM 주소는 일치한다. QVP의 RSE BL2는 최대 30초 동안 응답을 기다리고 채널 소유권과 응답 헤더를 확인한다. 초기 탐색 중 SCP가 메일박스를 초기화한 경우에만 버전 요청 재전송을 허용한다.
- **전원과 IRQ.** 비동기 PSCI 응답 전에 QVP PPU가 전환을 받을 수 있는지, SYS0 인가 전에 TPS6594가 I²C 주소 `0x48`에서 초기화되는지 확인한다. SCMI Performance v4.1, MHU fast channel, SMCF의 SYSTOP 구독은 v2.3 구현을 사용한다. 선택형 vMCU의 UART·GPIO·SPI는 별도 프로파일에서 검증한다.

RSE 17개와 SCP 51개 커밋의 대응 소스, 상쇄되는 커밋 쌍, 새 파일명과 주소를 함께 기록했다. [RSE·SCP 이식 검토](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/rse-scp-port-review.json)

### Linux와 기존 in-tree 전환의 결합

기존 Linux 커밋 72개에서 v2.2의 공식 RAS 패치 14개를 하나로 묶은 `a48dfa0c9545`를 제외한다. 이 커밋이 바꾼 16개 파일은 기존 Arm 패치와 바이트 단위로 일치했고, v2.3 참조 커널에는 후속 RAS 패치가 이미 반영됐다. 정확히 서로 취소되는 5쌍(10개)도 생략한다. 남은 **61개**를 v2.3의 실제 `do_patch` 트리에 순서대로 3-way 적용했다. 61개 모두 내용이 있는 변경으로 적용됐고, 최종 tree `8c4261363e04fba5bdf96cae18c8840536f8679b`는 RAS 커밋만 생략하고 나머지 71개를 적용한 결과와 같다. 두 릴리스 사이에 같은 파일이 바뀐 SPI `8589c991a5fb`와 FF-A `71dda144e299`는 기능 시험에서 우선 확인한다. [72개 커밋·상쇄 쌍·트리 검증](../../build/fvp-boot/zena-css-v2.3-reference-20261202-m2RzomDt/linux-replay-review.json)

생략할 상쇄 쌍은 `466319da8d03`/`835b6096553b`, `87efb293d6b8`/`ca13373f75ee`, `927bee1972e2`/`b52cd43090c3`, `b3fbe31b59fc`/`c5926c30b6ad`, `780ad6e9f146`/`a5fa6c837539`다.

Linux 이식 브랜치는 다음과 같이 원 SHA에서 만들고 공식 패치까지 fast-forward한다. `port`에는 새 worktree 경로를 지정한다. 이후 `878f4a23dbbd..c318c0c5f089`의 first-parent 순서에서 위 11개 SHA를 제외해 제품 커밋을 적용한다.

```bash
set -eu
linux=/build/arm/arm-auto-solutions/hsoc-stack/components/primary_compute/linux
stock=/srv/arm/arm-auto-solutions/build/tmp/work-shared/fvp-rd-aspen/kernel-source
port=/srv/arm/apollo-linux-rt-v2.3
raw=61009d487b66b56d967a7d05e9ef15a05be8ca66
patched=$(git -C "$stock" rev-parse HEAD)
test "$(git -C "$stock" rev-parse "$patched^{tree}")" = 0a95b79627ba1c4531aab30bedc4c215f851ed84
git -C "$linux" fetch --no-tags "$stock" "$patched"
git -C "$linux" merge-base --is-ancestor "$raw" "$patched"
git -C "$linux" worktree add -b apollo/zena-v2.3-rt "$port" "$raw"
git -C "$port" merge --ff-only "$patched"
```

위 재적용 시험은 `c318c0c5f089`까지의 Linux 변경을 다뤘다. 그 이후의 in-tree 모듈·설정 커밋 7개(`c318c0c5f089..fdc1c8fc9c15`)도 이식한 뒤 아래 동작을 검증한다.

| 대상 | v2.3에서 가져올 동작 | 검증 |
|---|---|---|
| `arm_si_rproc` | 공통 스택 커밋 `76cdd761c2f8`의 mailbox 오류 반환 보존 | SI CL1 attach, 올바른 probe errno, remoteproc 재개 |
| `rpmsg_net` | `b5a426c48fe4`의 소프트웨어 타임스탬프·ethtool 지원 | `ethtool -T ethsi1`, HIPC VLAN 양방향 패킷, gPTP의 타임스탬프 |
| `pfdi_misc` | `9c7171c36a78`, `afea622c1556`의 CPU hotplug 수명 관리와 장치 이름 | CPU별 결과를 조회하고 CPU offline/online 전후 기존 fd와 새 fd의 동작을 확인 |
| `arm-ffa-user`, `gic720ae_test` | FF-A 5.0.2 원본 SHA는 동일하다. 헤더 ABI·선택 설치와 GIC 시험 프로파일을 유지 | `libts`와 실제 FF-A 세션, 선택형 GIC의 SGI/PPI/SPI 및 CPU hotplug |

새 커널이 이 다섯 모듈의 소스 소유자다. 해당 프로파일의 `modinfo`에서 `intree=Y`, 서명, vermagic를 확인하고 이미지에서 중복된 `updates/` 사본과 중복 provider가 없는지 검사한다. 새 Cfg4 ISP의 경우 릴리스가 `do_patch`에서 추가 커밋과 UAPI를 가져오므로 `externalsrc`에서 이를 명시적으로 재현한다. [v2.3 공통 드라이버](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/tree/v2.3/components/primary_compute/linux_drivers)

### 단계별 완료 판정

| 단계 | 통과를 판단할 산출물·동작 |
|---|---|
| 공급자와 소스 | 고정 SHA 및 patch tree, `bitbake-layers show-layers/show-appends`, QVP/FVP의 `bitbake -e`, 새 worktree에서 `virtual/kernel`·개별 펌웨어·BSP 이미지 빌드 |
| FVP 제품 | 같은 머신의 WIC·FVP 설정·서명된 펌웨어를 사용해 root 로그인, AP 4개, SI CL1 attach, HIPC 송수신, PFDI CPU별 진단, 정상 종료를 확인한다. A/B 부팅과 FWU의 update/accept/reboot는 별도 실행으로 확인한다. |
| QVP 제품 | QBox provider 선언과 libqemu 리비전을 대조하고 해당 플랫폼으로 BSP 및 제품을 부팅한다. 신규 RAS/FMU·SCMI telemetry·DICE·MPAM 기능은 실제 응답·IRQ·오류 보고나 지원 한계를 기능별로 남긴다. |
| Xen / AutoSD | Xen과 tools를 동일한 소스로 빌드한다. DomC/DomD/DomU의 CPU 배치·콘솔·VirtIO, 도메인 간 HIPC, FF-A/PSA·MPAM을 시험한다. 재시작과 DMA 격리는 전용 시험이 필요하다. AutoSD는 서명된 커널 모듈 RPM, ABI와 실제 게스트 부팅을 확인한다. |
