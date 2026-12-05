# Cfg4 SystemReady Devicetree 사전 준비 기록

2026년 12월 5일 사용자 요청으로 SystemReady 검증과 실험을 Cfg4 완료 기준에서 제외했다. 아래 표는 범위 변경 전의 준비 상태를 기록한 것이다. 당시 사용한 `build/fvp-boot` 로그 디렉터리는 현재 작업 경로에서 찾을 수 없다.

Arm Zena CSS v2.3은 Cfg4의 SystemReady Devicetree v3.1.2 지원을 명시한다. 공식 검증은 같은 Yocto 빌드 디렉터리에서 Debian, openSUSE, Rocky를 각각 UEFI로 설치하고 부팅한 뒤 세 배포판 로그를 ACS 이미지에 넣어 실행한다. Cfg4의 SystemReady DT에는 GPU와 ISP가 빠진다. [SystemReady 설계 및 제약](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/design/systemready_devicetree.md#L39) · [배포판 설치와 ACS의 순서](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/user_guide/reproduce.md#L4441)

## 범위 변경 전 기록

| 항목 | 공식 타깃 | 이번 실행 |
| --- | --- | --- |
| SystemReady 펌웨어 | `arm-systemready-firmware` | PASS (BitBake 0) · [결과](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/firmware-20261203-042200/result.json) · [BitBake 설정](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/firmware-20261203-042200/effective.json) · [펌웨어 SHA-256](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/firmware-20261203-042200/firmware.json) · [빌드 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/firmware-20261203-042200/build.log) |
| Debian 13.0.0 arm64 | `arm-systemready-linux-distros-debian` | NOT_RUN |
| openSUSE Leap 16.0 aarch64, Build 178.27 | `arm-systemready-linux-distros-opensuse` | NOT_RUN |
| Rocky Linux 10.2 aarch64 minimal | `arm-systemready-linux-distros-rocky` | NOT_RUN |
| SystemReady Devicetree ACS 3.1.2, BBSR, SCMI | `arm-systemready-devicetree-acs` | NOT_RUN |

`do_deploy`로 준비한 무인 설치 ISO와 대상 WIC의 결과는 다음과 같다. [Debian 13.0.0 arm64 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/media-debian-20261203-052818/result.json) · [openSUSE Leap 16.0 aarch64, Build 178.27 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/media-opensuse-20261203-053943/result.json)

펌웨어 구성에서 BitBake가 해석한 값은 `RD_ASPEN_VARIANT=cfg4`, `LINUX_DTS=1`, `PC_CPUS_COUNT=16`, `TESTIMAGE_AUTO=0`다. 모델을 실행하기 전 배포 파일 5개의 원본을 보존했다. [원본 펌웨어](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/firmware-20261203-042200/firmware)

AP 플래시의 FIP_A 바이트를 배포 FIP와 대조하고 TF-A HW_CONFIG를 추출했다. DT에 활성 CPU 노드 16개가 있으며 GPU·ISP 노드의 수는 0개다. [플래시 DT 검사](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/firmware-20261203-042200/dt-result.json) · [추출한 DTS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/firmware-20261203-042200/hw-config.dts)

설치 ISO 3개와 ACS 압축 이미지의 수신 및 레시피 SHA-256 대조는 모두 **PASS**다.

## 입력 및 판정 기준

단독 펌웨어 프로필은 `BUILD_UEFI_CAPSULE=1`을 설정한다. Debian 설치 프로필로 전환한 후 `do_deploy` 시점에 RSE ROM·초기 OTP·provisioning 파일은 동일했고 AP·RSE 플래시의 SHA-256은 달랐다. Debian 펌웨어에 포함된 HW_CONFIG의 SHA-256은 단독 펌웨어와 같은 `397360e6d280379be8d2a9c5be1f0a3ea5dd44ed34092cf80b811781a2fa5184`였으며 CPU 노드 16개가 활성 상태였다. [단독 펌웨어 구성](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/firmware-20261203-042200/local.conf) · [Debian 설치 구성](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/media-debian-20261203-052818/local.conf) · [부팅 전 플래시 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/media-debian-20261203-052818/before-install/standalone-comparison.json) · [Debian 플래시에서 추출한 DT 검사](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/media-debian-20261203-052818/before-install/dt-result.json)

| 수신 파일 | 수신 바이트 | 검증 기록 |
| --- | ---: | --- |
| Debian 13.0.0 arm64 DVD-1 | 3,997,184,000 | [원본 URL과 SHA-256](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/input-debian.json) |
| Leap 16.0 offline installer | 4,642,045,952 | [원본 URL과 SHA-256](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/input-opensuse.json) |
| Rocky 10.2 minimal | 2,397,044,736 | [vault URL과 SHA-256](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/input-rocky.json) |
| SystemReady DT ACS 3.1.2 WIC XZ | 185,203,744 | [원본 URL과 SHA-256](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/input-acs.json) |

- 설치 원본은 Arm 레시피가 고정한 ISO다. 레시피가 unattended 설치 설정을 추가하고 빈 대상 디스크를 만든다. 기본 대상은 `vda`, 설치 소스는 `vdb`다. 설치 후 `test_linux_sniff`가 설치된 OS에 로그인하고 `/etc/os-release`, `uname -a`, `lscpu`, `efibootmgr` 등 게스트 정보를 수집한다. 배포판별 설치·게스트 로그인 결과는 각각 확인한다. [배포판 구성](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/design/systemready_devicetree.md#L113) · [게스트 측 데이터 수집](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/yocto/meta-arm-systemready/lib/oeqa/utils/linux_sniff_utils.py#L44)
- Rocky 10.2 레시피에 기록된 다운로드 경로는 HTTP 404를 반환했다. Rocky 공식 vault가 같은 ISO의 길이 2,397,044,736바이트와 SHA-256 `1d1c21199df32f6d17eedb4f713ee0d089b49294401a364b640fcf4ffab45f35`를 게시한다. 다운로드 파일을 레시피의 SHA-256과 대조한다. [Rocky 공식 vault ISO](https://download.rockylinux.org/vault/rocky/10.2/isos/aarch64/Rocky-10.2-aarch64-minimal.iso) · [Rocky 배포 체크섬](https://download.rockylinux.org/vault/rocky/10.2/isos/aarch64/Rocky-10.2-aarch64-minimal.iso.CHECKSUM) · [Arm 릴리즈 레시피](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/yocto/meta-arm-systemready/recipes-test/arm-systemready-linux-distros/arm-systemready-linux-distros-rocky.bb#L210)
- ACS 릴리즈 태그는 `v26.03_DT_3.1.2`다. OEQA `test_acs`는 ACS 완료 출력, BBSR 재부팅·완료, SCMI 실행을 감시한다. 개별 검사 결과는 수집한 `merged_results.json`에서 판정한다. 공식 KAS의 `ENABLE_ACS_ANALYSIS` 기본값은 `0`이며, 실행 후 Arm의 비교 함수를 별도로 적용한다. [ACS 실행 검사](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/yocto/meta-arm-systemready/lib/oeqa/runtime/cases/arm_systemready_devicetree_acs.py#L41) · [KAS ACS 프로필](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/yocto/kas/arm-systemready-devicetree-acs.yml)
- Cfg4가 참조하는 릴리즈 기준 파일은 `baseline_cfg2.json`이다. ACS 이미지에 넣는 `waiver.json`에는 Standalone의 FVP ping과 network boot가 기재돼 있다. 설계 문서에는 DT 스키마와 SCMI 버전 차이, 일부 UEFI 프로토콜과 Secure Boot ImageLoadingTest 등의 추가 제약이 기록돼 있다. 관측된 실패에 대응하는 항목과 기준 파일과의 차이는 결과와 함께 기록한다. [기준 선택](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/yocto/meta-zena-css-bsp/dynamic-layers/meta-arm-systemready/recipes-test/arm-systemready-acs/arm-systemready-devicetree-acs-fvp-rd-aspen.inc#L9) · [이미지에 포함하는 waiver](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/yocto/meta-zena-css-bsp/dynamic-layers/meta-arm-systemready/recipes-test/arm-systemready-acs/files/fvp-rd-aspen/waiver.json)

## 재현과 결과 위치

전용 빌드 경로는 `/srv/arm/arm-auto-solutions/build-cfg4-systemready`다. 각 프로필이 같은 `tmp_systemready`와 `acs_distros_results/os-logs`를 사용하므로 ACS가 앞선 배포판의 결과를 복사할 수 있다. 모델 실행과 BitBake는 순차적으로 진행한다. [공식 ACS의 입력 수집](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/yocto/meta-arm-systemready/classes/arm_systemready_acs.bbclass#L50)

```bash
sr=build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready
python3 "$sr/inputs.py"
python3 -u "$sr/run.py"
```

실행 도구는 프로필별 시간 디렉터리에 BitBake 설정, UART, OEQA 로그와 결과를 보관한다. 이미 실행한 ACS를 깨끗한 초기 상태에서 다시 돌리려면 기준 결과를 보존한 뒤 릴리즈가 지정한 펌웨어 재배포와 ACS 이미지 재생성 절차를 따른다. [실행 도구](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/systemready/run.py) · [공식 ACS 재실행 절차](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/user_guide/reproduce.md#L4524)
