# Arm Zena CSS v2.3 Cfg4 FVP 빌드와 기능 검증

Arm Zena CSS v2.3의 RD-Aspen Cfg4는 Cortex-A720AE 기반 Primary Compute와 Safety Island CL0·CL1에 Vision Complex를 더한다. Vision Complex에는 TMEx GPU와 Mali-C720AE ISP가 있다. Arm의 v2.3 지원표는 baremetal `aas-image`에서 자동 검증, 보안 펌웨어 업데이트, ISP 스트리밍, OpenCL, OpenGL ES, Vulkan을 지원한다. Cfg4 가상화 데모는 지원표에서 제외된다. [v2.3 플랫폼 개요](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/v2.3/documentation/topics/overview.md) · [v2.3 사용자 가이드](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/v2.3/documentation/topics/user_guide/reproduce.md) · [지원표 대조 기록](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/release-scope.json)

이번 Cfg4 검증 범위는 AAS Demo의 4코어·16코어 부팅과 baremetal 기능이다. SystemReady Devicetree 배포판 설치·부팅 및 ACS 시험은 범위에서 제외했다.

Cfg4에는 SI CL1이 존재한다. 릴리스 지원표에서 HIPC, Critical Application Monitoring, SI CL1 PFDI 데모의 대상은 Cfg2이고, AP PFDI 데모의 대상은 Cfg1·Cfg2다. 부팅과 종료 중 SCP UART에 나타나는 PFDI 메시지는 해당 시점의 관측값으로 기록한다. [데모별 지원표](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/v2.3/documentation/topics/user_guide/reproduce.md)

## 모델과 빌드 입력

| 항목 | 사용한 값 |
|---|---|
| 모델 | Linux x86-64용 `FVP_Zena_CSS_Cfg4`, `Fast Models [11.32.zena_public+5 (Oct  3 2026)]` |
| 다운로드 검증 | 95,409,311바이트. Arm 배포 목록과 일치한 MD5 `38cbc8c548507fcbf6be126d2e43a40f`. 다운로드 파일 SHA-256 `fa60cde6fa8f0bfbf3f5530946c86c92fd7d9f39de7a7ec600011ecc677c2510` |
| 소스 | `arm-zena-css@aaaf6037cfc14133b34c08fe9422916bc475eea7`, `sw-ref-stack@13cdb120e04aae2277cb072362b9eb0bd02352a9` |
| Yocto | kas 4.8.1, BitBake 2.18 계열, `MACHINE=fvp-rd-aspen`, `RD_ASPEN_VARIANT=cfg4`, `DISTRO=arm-auto-solutions` |
| 게스트 | Baremetal AAS Demo. 기본 AP 4코어, 추가 부팅 시험 AP 16코어. Cfg4 Linux 메모리 인자 `mem=24544M` |
| GPU·ISP | `gpu-demos.yml`과 `isp-linux.yml`을 포함한다. 소프트웨어 렌더러 llvmpipe·softpipe·Vulkan swrast는 비활성화한다. ISP 카메라 입력은 `raw.frm`이다. |

모델 실행 파일과 Crypto 플러그인은 Cfg4 설치 디렉터리에서 함께 제공된다. 각 시험은 새 디스크와 플래시 사본을 사용한다. [Arm 배포 목록](https://developer.arm.com/-/cdn-downloads/permalink/FVPs-Automotive/Arm-Zena-CSS-FVP/_rel_.json) · [다운로드 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/download-verified.json) · [설치 및 바이너리 해시](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/installation.json) · [4코어 kas 설정](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/menu-config.yaml)

Yocto의 `do_check_fvp`가 설치본의 모델과 릴리스를 확인했다. 빌드 sysroot에 배치한 실행 파일은 ELF 인터프리터 경로가 바뀌어 전체 파일 해시가 달라진다. 두 실행 파일의 `.text` 해시, 실행 시 표시하는 버전, `Crypto.so` 해시는 각각 일치했다. [BitBake 검사 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/yocto-model-check.log) · [설치본과 sysroot 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/model-staging.json)

이 호스트에서 사용한 모델과 이미지는 다음 위치에 있다. 각 실행에는 해당 이미지의 배포 디렉터리에 있는 `.fvpconf`와 펌웨어가 함께 필요하다.

| 구성 | 빌드 산출물 |
|---|---|
| Cfg4 모델 | [설치한 FVP 실행 파일](/home/cometzero/.local/opt/arm/fvp-zena-css/11.32.5-cfg4/bin/FVP_Zena_CSS_Cfg4) · [환경변수 설정](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/env.sh) |
| AAS Demo 4코어 | [WIC](/srv/arm/arm-auto-solutions/build-cfg4/tmp/deploy/images/fvp-rd-aspen/aas-image-fvp-rd-aspen.wic) · [모델 설정·펌웨어 경로](/srv/arm/arm-auto-solutions/build-cfg4/tmp/deploy/images/fvp-rd-aspen/aas-image-fvp-rd-aspen.fvpconf) |
| AAS Demo 16코어 | [WIC](/srv/arm/arm-auto-solutions/build-cfg4-16cpu/tmp/deploy/images/fvp-rd-aspen/aas-image-fvp-rd-aspen.wic) · [모델 설정·펌웨어 경로](/srv/arm/arm-auto-solutions/build-cfg4-16cpu/tmp/deploy/images/fvp-rd-aspen/aas-image-fvp-rd-aspen.fvpconf) |

## 기능별 보고서

아래 결과는 2026년 12월 3일 실행 기록이다. 원본 로그를 가리키는 `build/fvp-boot/` 경로는 12월 5일 커밋 시점의 작업 트리에 없다.

| 대상 | 이번 실행 결과 |
|---|---|
| [공식 자동 검증](automation.md) | **41/41 PASS.** JUnit 1,250.965초, 실패·오류·건너뜀 각 0건. BitBake 반환값 0 |
| [보안 펌웨어 업데이트](secure-firmware-update.md) | **전체·부분 갱신 각각 PASS.** 전체는 B 뱅크 5개 승인, 부분은 SCP·FIP·SI CL1 버전 상승 및 RSE BL2·TF-M 버전 유지 확인. 연속 A→B→A 갱신의 최종 결과 미확인 |
| [ISP 스트리밍](isp-streaming.md) | **공식 5/5·캡처 PASS.** 1920×1080 BGR 프레임 10개의 크기·해시 일치. 카메라 트리거 11회에 C720 IRQ 11회 |
| [OpenCL](opencl.md) | **공식 29/29·데모 3종 PASS.** Rusticl이 TMEx GPU를 선택하고 `1234`, 벡터 검산 성공, 행렬 `50 60 / 114 140` 반환 |
| [OpenGL ES](opengl-es.md) | **공식 1/1·데모 3종 PASS.** EGL 오프스크린 렌더링, 빨간 픽셀 `(255,0,0,255)`, 360프레임 큐브 확인 |
| [Vulkan](vulkan.md) | **공식 1/1·데모 2종 PASS.** PanVK가 TMEx를 선택하고 compute 결과 `[0]=7, [1]=10, [63]=196` 반환 |
| [Panthor](panthor.md) | **공식 5/5 PASS.** GPU ID `0xf0e0c`, CSF v2.2.0.0 로드, 파티션 0의 마스크 `0xF/0xFFFF`, DRM minor 0과 render node 확인 |
| [AP 16코어](ap16.md) | **빌드·부팅 PASS.** 4클러스터 × 4코어에서 CPU별 프로세스 실행, 실패 유닛 0개, Linux·RSE 정상 종료. 종료 요청 후 PFDI timeout 16건 |

2026-12-27에 별도 실행한 [Iris·lite-cornea GPU 디버깅](gpu-debug.md), [QVP CSF 비교와 FVP turbo 시험](gpu-csf-compare.md), [CSF 4채널 및 iterator 검증](gpu-csf-multichannel.md), [iterator 재획득과 시간 동기화 검증](gpu-csf-iterator.md), [CSF 유휴 전환·선점과 CTS 회귀 검증](gpu-csf-regression.md), [큐·프로파일링·덤프 재검증](gpu-csf-followup.md), [명령별 결과 CSV](gpu-cts-regression.csv), [후속 TODO](gpu-debug-todo.md)는 위 공식 시험 집계에서 제외했다.

[Apollo QVP GPU 실행 모델과 Khronos 시험](gpu-execution.md)은 두 스트림의 명령 경계 선점,
타일러 청크 할당과 회수, AFBC, 멀티샘플 및 대형 이미지 실행을 별도로 다룬다.

## 4코어 이미지 빌드 결과

**PASS.** 2026년 12월 2일 23:51:24부터 12월 3일 03:20:14까지(KST) `aas-image`를 빌드했다. BitBake가 작업 10,578개를 성공 처리했으며 이 중 8,136개는 재실행할 필요가 없었다. 실제 TF-A 빌드에 `PLATFORM_CORE_COUNT=4`, SCP 구성에 `SCP_PC_CONFIGURED_CORES_COUNT=4`가 들어갔다. [빌드 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/build.log) · [펌웨어에 전달된 코어 수](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/firmware-cpu-counts.json)

생성된 WIC는 2,645,061,632바이트이고 SHA-256은 `25592631a929a83d392a615086eb2f809be1d57e5f8068e459ff3dda01963922`이다. EFI 시스템 파티션에서 직접 읽은 `boot.conf`에 `maxcpus=4 mem=24544M`가 들어 있다. 같은 파티션의 `/Image`와 Yocto가 배포한 커널의 SHA-256은 `cb65eee80e1c58be2f7b78a8f5a011e36b4e5cd94580a76b3121cd9cbf840c4f`로 일치했다. 이미지에는 패키지 1,022개가 설치됐다. [이미지·펌웨어 해시와 EFI 항목](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/image.json) · [GPU·ISP 관련 패키지](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision-packages.txt) · [커널에 빌드된 드라이버](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/kernel-drivers.json)

U-Boot 레시피 버전은 `2026.04+git`이며 Cfg4 레시피는 커밋 `57460fde4ba8`을 고정한다. 이 소스에서 생성한 `uboot.release`와 실제 AP UART가 표시한 버전은 모두 `2026.07-rc1`이었다. [레시피·빌드 출력·UART 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/uboot-version.json)

## 4코어 게스트 부팅

**부팅과 root 로그인 PASS.** U-Boot가 `FIP_A`에서 Linux를 시작했고 커널이 CPU 4개를 활성화했다. 로그인한 게스트에서 UID 0, 호스트 `fvp-rd-aspen`, OS `Arm Automotive Solutions 1.0.0`, 커널 `6.18.24-rt3-yocto-preempt-rt`, 아키텍처 `aarch64`를 확인했다. CPU 온라인 범위는 `0-3`, `MemTotal`은 24,548,768 KiB였다. 실제 커널 명령행에도 `maxcpus=4 mem=24544M`가 있었다. [게스트가 반환한 값](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/guest.json) · [U-Boot와 Linux 콘솔](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/logs/fvp_rd_aspen_20261203-032033/terminal_ns_uart0_5004.log)

| 도메인 | 같은 부팅에서 관측한 펌웨어 동작 |
|---|---|
| RSE | 빈 OTP로 부팅해 프로비저닝을 수행했다. BL2가 SCP 준비를 확인하고 SCMI를 통해 AP 전원을 켠 뒤 TF-M `v2.2.2`가 시작됐다. [RSE UART](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/logs/fvp_rd_aspen_20261203-032033/terminal_uart_5000.log) |
| SI CL0 | SCP `aas_v2.3`가 GIC 멀티뷰와 전원 관리를 초기화했다. Linux 보조 CPU 기동 시점에 SCP가 AP 코어별 전원 켜짐을 기록했다. [SCP UART](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/logs/fvp_rd_aspen_20261203-032033/terminal_uart_si_cluster0_5001.log) |
| SI CL1 | Zephyr `v4.4.0`이 CPU 0에서 시작해 보조 CPU 1~3의 기동과 PFDI 서비스 준비를 기록했다. [Zephyr UART](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/logs/fvp_rd_aspen_20261203-032033/terminal_uart_si_cluster1_5002.log) |
| AP 보안 펌웨어 | TF-A `v2.15.0` BL2가 `FIP_A`에서 BL31을 실행했다. OP-TEE `4.10.0-68-g4d0b6a60d-dev`가 primary CPU를 초기화하고 normal world로 넘겼다. [AP 보안 UART](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/logs/fvp_rd_aspen_20261203-032033/terminal_sec_uart_5003.log) |

**정상 종료 PASS.** ISP·GPU 실행 후 `poweroff`를 요청했고 Linux의 `reboot: Power down`, RSE의 `System shutdown complete`, FVP 프로세스 자체 종료 코드 `0`을 확인했다. SCP UART에서 요청 직전까지 PFDI timeout은 0건이었다. 요청한 뒤 AP 클러스터 0의 코어 0~3에서 각각 1건씩, 총 4건을 기록했다. 따라서 전체 수명주기에 걸친 PFDI 무오류 기준은 충족하지 않았다. [정상 종료 기록](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/shutdown.json) · [종료 전후 PFDI UART 오프셋과 메시지](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/pfdi-at-poweroff.json)

## 같은 호스트에서 이미지 빌드

4코어와 16코어는 빌드 디렉터리를 분리한다. 두 프로필은 같은 다운로드와 sstate 캐시를 재사용하므로 BitBake를 순차 실행한다. kas 메뉴로 다시 생성할 때는 `Arm Automotive Solutions Demo → RD-Aspen Cfg4 → Baremetal`에서 Primary Compute CPU 수와 `Run Test Automation validation`을 선택한다. [4코어 설정 파일](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/local.conf) · [16코어 설정 파일](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/ap16/menu-config.yaml)

```sh
export FVP_CSS_ZENA_CFG4="$HOME/.local/opt/arm/fvp-zena-css/11.32.5-cfg4/bin/FVP_Zena_CSS_Cfg4"
export KAS_WORK_DIR=/srv/arm/arm-auto-solutions
export KAS_BUILD_DIR="$KAS_WORK_DIR/build-cfg4"
cd "$KAS_WORK_DIR"
kas build --target aas-image "$KAS_BUILD_DIR/.config.yaml"
```
