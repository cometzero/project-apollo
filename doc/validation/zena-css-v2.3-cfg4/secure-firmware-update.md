# Secure Firmware Update 검증

Arm Zena CSS RD-Aspen v2.3의 Cfg4용 UEFI Capsule-on-Disk는 baremetal에서 지원하며, Cfg4 가상화 구성은 공식 지원 범위에서 제외된다. 검증 대상은 Cfg4 FVP 11.32.5, AP 4코어, Yocto `aas-image`다. 전체 갱신과 부분 갱신은 같은 산출물에서 각각 시작한다. 기본 `demo-baremetal-cfg4`의 41개 GPU·ISP 테스트와 별개로 릴리즈가 제공하는 두 FWU 테스트를 실행한다. [릴리즈 사용 가이드](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/user_guide/reproduce.md#L5472) · [릴리즈 FWU 검증 명세](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/documentation/topics/run_time_integration_tests.md#L1970)

## 검증 결과

| 검사 | 결과 | 근거 |
| --- | --- | --- |
| 전체 갱신 테스트 수집 | PASS, 정확히 1건 | [pytest 수집 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/collect-full-8cytxtda/pytest.log) |
| 부분 갱신 테스트 수집 | PASS, 정확히 1건 | [pytest 수집 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/collect-partial-rwwxz5uj/pytest.log) |
| Cfg4 배포 캡슐 서명 및 디스크 파일 일치 | PASS, 전체 7/7·부분 5/5 서명 | [OpenSSL 검증 및 U-Boot 공개 인증서](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/capsule-verification.json) |
| 연속 갱신 테스트 수집 | PASS, 정확히 1건 | [보충 테스트 수집 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/collect-consecutive-sasaehmh/pytest.log) |
| 전체 갱신 후 Trial 및 Regular 부팅 | PASS, 1/1, 3,375.114초, pytest 종료 0 | [JUnit](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/full-q9kb194l/junit.xml) · [실제 UART·플래시·모델 인자](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/full-q9kb194l/runtime-evidence.json) |
| 부분 갱신 후 Trial 및 Regular 부팅, ESRT | PASS, 1/1, 3,304.880초, pytest 종료 0 | [JUnit](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/partial-cv_cikrx/junit.xml) · [실제 UART·ESRT·플래시](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/partial-cv_cikrx/runtime-evidence.json) |
| 연속 부분 → 전체 갱신과 두 뱅크 승인 | 최종 결과 미확인 | [보충 시험 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/consecutive-14q1hjzs/pytest.log) |

전체 갱신에서 U-Boot는 `fw.cap`의 실제 페이로드 5개를 적용했다. 이후 두 차례 부팅에서 RSE가 이미지 1을, TF-A가 `FIP_B`를 선택했다. U-Boot의 Trial과 다음 부팅의 Regular를 각각 확인했고 Linux는 두 번 모두 4개 CPU를 활성화하고 systemd `running`에 도달했다. 기본·백업 FWU Metadata v2에서 B의 상태는 `0xfe`에서 `0xfc`로, 승인 비트가 설정된 GUID 수는 0개에서 5개로 바뀌었다. 두 복제본의 CRC32는 단계별로 각각 `0x35037794`, `0x6331f674`였다. 최종 `FIP_B`의 2,048,900바이트 SHA-256은 캡슐에 서명된 FIP의 `7b70bb7d7595405e518d0bea7e46d20e54d5d1f9869c4317467f9f5e73002e38`와 일치했고 `FIP_A`는 공장 해시를 유지했다. [FWU Metadata v2 상태 변화](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/full-q9kb194l/flash-metadata-timeline.jsonl) · [시험 전후 이미지 해시](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/full-q9kb194l/final-media.json)

독립 부분 갱신에서는 `partial-fw.cap`의 실제 페이로드 3개를 적용했다. B Trial과 다음 B Regular 부팅에서 RSE 이미지 1, TF-A `FIP_B`, Linux systemd `running`을 모두 관찰했다. B의 승인된 GUID 수는 0에서 5로 바뀌었고, ESRT에서는 선택된 3개의 버전만 올랐다. [승인 단계별 두 복제본](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/partial-cv_cikrx/flash-metadata-timeline.jsonl) · [게스트 ESRT와 실제 플래시 해시](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/partial-cv_cikrx/runtime-evidence.json)

| 독립 부분 갱신 ESRT | 공장 A 버전 | 승인된 B 버전 | B 최저 지원 버전 | B 마지막 시도 버전·상태 |
| --- | --- | --- | --- | --- |
| BL2 | 1.9.0 | 1.9.0 | 1.9.0 | 0 · 0 |
| TFM_S | 2.2.2 | 2.2.2 | 2.2.2 | 0 · 0 |
| SCP-FW | 2.16.0 | 2.17.0 | 2.16.0 | 2.17.0 · 0 |
| FIP | 2.15.0 | 2.16.0 | 2.15.0 | 2.16.0 · 0 |
| SI-CL1 | 4.4.0 | 4.5.0 | 4.4.0 | 4.5.0 · 0 |

표의 버전은 RSE의 `CONVERT_FWU_VERSION` 규칙에 따라 Linux에서 읽은 32비트 값을 major 8비트, minor 8비트, revision 16비트로 해석한 값이다. 상태 0은 성공이고, 이번에 갱신하지 않은 BL2와 TFM_S의 마지막 시도 버전 필드는 공장 값 0을 유지했다. [Aspen ESRT 버전 형식](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/rse_fw/-/blob/278175cc0cf51d2bdd6aa42b68acb2e1545ad915/platform/ext/target/arm/rse/automotive_rd/css-aspen/fwu/fwu_esrt.h#L42)

부분 시험의 첫 cold reset 중 05:50 KST에 FVP가 호스트 I/O를 기다렸으며 Linux I/O PSI의 전체 대기 10초 평균은 71.76%였다. 05:52에 TF-A가 다시 진행했고 AP UART에서 대상 페이로드 3개를 확인했다. 공식 시험의 시간 제한을 유지했다. 호스트 시각·프로세스 CPU ticks·PSI는 시간순 기록에, 게스트 TF-A PMF counter는 Secure UART에 남겼다. [호스트 초기 관측](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/partial-cv_cikrx/host-io-initial.json) · [호스트 시계열](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/partial-cv_cikrx/host-io.jsonl) · [게스트 UART](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/partial-cv_cikrx/console-history)

## 배포 캡슐과 U-Boot 공개 인증서

| EFI 파티션 파일 | 크기(B) | 실제 이미지 | 검증한 서명 | 파일 SHA-256 |
| --- | ---: | ---: | ---: | --- |
| `fw.cap` | 4,510,202 | 5 | 7/7 | `a4be683bb2f6ef3c912472fcd4160ad14d0816ca44008f641241ffc44d3100e4` |
| `partial-fw.cap` | 4,157,494 | 3 | 5/5 | `56cdcb3fc49b26533e2ab7b4ec36a17d625a1c85a326a0e333455eede1791078` |

FAT 파티션에서 추출한 두 파일은 독립 배포한 `.uefi.capsule` 파일과 바이트 단위로 일치했다. OpenSSL 3.6.1로 모든 FMP 항목의 PKCS#7 서명을 검증했다. 검증에 사용한 X.509 공개 인증서의 DER SHA-256은 `2fbe4d504fa199561afce428906b77d9d112269fd7474ca408adf7bb19f29241`이며, 배포한 U-Boot 바이너리에서 동일한 DER 바이트열을 오프셋 448716에 한 번 확인했다. 기준 이미지를 만든 계정은 UID 1000이다. 초기 OTP는 0바이트이며, 14개 사본 모두 SHA-256은 원본과 같고 inode는 달랐다. 기준 사본을 0400, 보관 디렉터리를 0700으로 설정했다. [서명 검증 기록](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/capsule-verification.json) · [기준 이미지 목록·해시·권한](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/inventory.json)

## 갱신되는 펌웨어

공장 AP Flash GPT의 `FIP_A`는 오프셋 28,672에서 시작하며 배포된 `fip_with_bl2.bin`과 2,048,900바이트가 일치한다. `FIP_B`의 오프셋 2,387,968부터 같은 길이의 데이터는 모두 0이다. GPT의 기본·백업 FWU Metadata v2 레코드는 각각 오프셋 20,480과 24,576에 있다. 두 레코드는 440바이트가 일치하며 CRC32는 `0x98f3f30c`다. 초기 상태는 활성 A(0), 이전 B(1), A 승인(`0xfc`), B 무효(`0xff`)다. 다섯 GUID 모두 A에서 `accepted=1`이다. [공장 플래시·뱅크 해시와 메타데이터](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/factory-flash.json) · [릴리즈 FWU Metadata v2 구조](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/rse_fw/-/blob/278175cc0cf51d2bdd6aa42b68acb2e1545ad915/platform/ext/target/arm/rse/automotive_rd/css-aspen/fwu/fwu_metadata_v2.h#L77)

| 컴포넌트 | 대상 | EFI 펌웨어 클래스 GUID | 전체 `fw.cap` | 부분 `partial-fw.cap` |
| --- | --- | --- | --- | --- |
| `BL2` | RSE BL2 | `4b312051-850a-5b17-a3cf-2995baa4bed4` | 갱신 | 유지 |
| `TFM_S` | RSE 런타임 | `b181e748-c362-55e6-852c-662d1544f414` | 갱신 | 유지 |
| `SCP-FW` | Safety Island CL0의 SCP 펌웨어 | `771ceff3-f186-5d56-80cb-15a2a06dfe81` | 갱신 | 갱신 |
| `FIP` | AP Firmware Image Package | `5d904717-0904-53cd-b240-df7c91ef4918` | 갱신 | 갱신 |
| `SI-CL1` | Safety Island CL1 펌웨어 | `46083fc9-3d43-5766-a583-ae8e0a199a85` | 갱신 | 갱신 |

두 캡슐의 맨 앞과 뒤에는 U-Boot에 갱신의 시작과 끝을 알리는 `DUMMY_START`, `DUMMY_END`가 있다. 이 경계 항목을 포함하면 전체 캡슐에는 FMP 항목 7개, 부분 캡슐에는 5개가 들어간다. 실제로 Secure Flash에 전달하는 이미지는 각각 5개와 3개다. [캡슐 생성 설정](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/yocto/meta-zena-css-bsp/recipes-bsp/images/uefi-capsule-fvp-rd-aspen.inc#L64) · [U-Boot의 경계 항목 처리](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/yocto/meta-zena-css-bsp/recipes-bsp/u-boot/files/fvp-rd-aspen/0005-fwu_arm_psa-Add-staging-ABIs.patch#L674)

## Capsule-on-Disk와 뱅크 승인

1. Linux가 두 번째 VirtIO 디스크의 첫 파티션(`/dev/vdb1`)에서 캡슐을 읽어 시스템 디스크의 EFI System Partition(`/dev/vda1`)에 있는 `/EFI/UpdateCapsule/`로 복사한다. `sync` 후 cold reboot를 요청한다.
2. U-Boot가 각 이미지 서명을 내장 공개 인증서로 검사하고 FF-A FWU ABI를 통해 Trusted Services의 SE Proxy에 전달한다. SE Proxy는 PSA FWU 요청을 RSE에 중계한다. RSE가 비활성 Secure Flash 뱅크에 이미지를 기록하고 버전 및 보안 카운터를 검사한다.
3. 갱신이 끝나면 RSE가 이미지 1을 시도하고 TF-A BL2가 `FIP_B`를 선택한다. 이때 U-Boot는 `Trial State`를 출력한다. U-Boot가 EFI `ExitBootServices()` 시점에 새 이미지를 승인하고, Linux에서 `systemctl is-system-running --wait`가 `running`을 반환하는지 검사한다.
4. Linux에서 한 번 더 재부팅한다. 이번 부팅에서도 RSE 이미지 1 및 `FIP_B`가 선택되고, U-Boot는 `Regular State`에 진입해야 한다. Linux 셸과 systemd의 `running`까지 도달해야 한 시나리오가 끝난다. [Arm FWU 설계](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/design/secure_firmware_update.md#L100) · [승인 이벤트 구현](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/yocto/meta-zena-css-bsp/recipes-bsp/u-boot/files/fvp-rd-aspen/0010-fwu_arm_psa-Add-FWU-acceptance-mechanism.patch#L268)

부분 갱신은 EFI System Resource Table(ESRT)의 각 GUID에 대해 갱신 직전과 Regular 재부팅 후의 `fw_version`, `lowest_supported_fw_version`, `last_attempt_version`, `last_attempt_status`를 대조한다. 갱신 대상 3개에는 버전 증가, 양수인 최저 지원 버전, 현재 버전과 일치하는 시도 버전, 성공 상태 `0`이 필요하다. 제외한 RSE 컴포넌트 2개는 네 값 모두 같아야 한다. [ESRT 판정 구현](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/test_automation/tests/utils/fwu_utils.py#L182)

부분 캡슐에서 빠진 BL2와 TFM_S도 새로운 활성 뱅크에서 부팅해야 한다. RSE는 누락된 컴포넌트를 기존 활성 뱅크에서 갱신 뱅크로 복사한 뒤 `active_index`를 바꾼다. 승인 시점에는 선택된 이미지들의 `accepted` 플래그와 활성 뱅크 상태를 기록한다. [RSE 설치·승인 구현](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/rse_fw/-/blob/278175cc0cf51d2bdd6aa42b68acb2e1545ad915/platform/ext/target/arm/rse/automotive_rd/css-aspen/fwu/tfm_bootloader_fwu_abstraction.c#L255)

## 동일 시스템에서의 연속 업데이트

v2.3 릴리즈는 다음 갱신을 막던 RSE Address Translation Unit(ATU) 매핑 충돌을 수정했다. Aspen 펌웨어에서는 정해진 슬롯 번호를 직접 구성하던 경로를 공통 ATU 매핑 라이브러리로 옮겨 매핑의 할당과 해제를 추적한다. 배포 레시피가 고정한 RSE 커밋은 `278175cc0cf5`다. [v2.3 수정 내역](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/releasenotes.md#L88) · [RSE ATU 매핑 수정](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/rse_fw/-/commit/2b2727f4f8a27255140ff0e63596ce80d78a44e7)

RSE는 새 이미지 버전이 현재 최저 지원 버전보다 낮거나 이미지 보안 카운터가 OTP보다 낮으면 거부한다. 카운터가 같으면 현재 최저 지원 버전을 유지한다. EDK2 캡슐 생성용 manifest에 기입한 버전·카운터 `1`은 이 검사에서 사용하는 내부 이미지 버전과 구분해야 한다. [RSE 설치 판정](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/rse_fw/-/blob/278175cc0cf51d2bdd6aa42b68acb2e1545ad915/platform/ext/target/arm/rse/automotive_rd/css-aspen/fwu/fwu_esrt.c#L292) · [EDK2 필드의 용도](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/yocto/meta-zena-css-bsp/recipes-bsp/images/uefi-capsule-fvp-rd-aspen.inc#L131)

릴리즈 레시피는 이 데모를 위해 초기 펌웨어보다 minor 버전이 하나 높은 서명 이미지를 만든다. 두 캡슐은 각각 같은 v2.3 빌드에서 생성한 구성요소의 전체 집합과 부분집합이다. [SCP·FIP·SI-CL1 데모 이미지 생성](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/yocto/meta-zena-css-bsp/recipes-bsp/images/firmware-fvp-rd-aspen.bb#L131) · [RSE 런타임 데모 버전 생성](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/rse_fw/-/blob/278175cc0cf51d2bdd6aa42b68acb2e1545ad915/secure_fw/CMakeLists.txt#L352)

연속 갱신 보충 시험은 공장 이미지의 전용 사본과 하나의 FVP 프로세스를 사용한다. A 뱅크에서 정식 `partial-fw.cap`을 적용해 B를 승인한 다음, 같은 시스템에서 정식 `fw.cap`을 적용해 A를 다시 승인한다. 두 캡슐이 공유하는 SCP, FIP, SI-CL1 이미지의 SHA-256을 대조한다. 첫 번째 갱신에서는 이 세 GUID의 버전만 상승해야 한다. 두 번째 갱신에서는 이번에 처음 교체하는 BL2 및 TFM_S의 버전만 더 상승하고 나머지 ESRT 값이 유지되어야 한다. 각 단계가 끝날 때 Linux의 systemd 상태, RSE 이미지 번호, TF-A FIP 이름, U-Boot Trial 및 Regular 출력을 확인한다. [연속 갱신 보충 테스트](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/test_consecutive.py)

## 재현 명령

워크스페이스 루트에서 다음을 실행한다. `prepare`는 Cfg4 배포 이미지와 실제 입력 디스크의 캡슐 내용을 비교하고 OpenSSL로 분리된 PKCS#7 서명을 검증한다. 각 테스트가 사용할 플래시, OTP, WIC, 캡슐 디스크는 같은 기준 이미지에서 서로 다른 inode로 복사한다. 모델이 출력하는 UART의 TCP 포트에 프로젝트의 pytest 플러그인이 호스트 `telnet`과 `pexpect`로 접속한다. [실행 도구](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/run.py) · [캡슐 검증 도구](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/capsule_proof.py)

```sh
FWU_RUN=build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/run.py
"$FWU_RUN" prepare
"$FWU_RUN" full
"$FWU_RUN" partial
"$FWU_RUN" consecutive
```

`full`, `partial`, `consecutive`가 각각 출력하는 실행 디렉터리에서 `invocation.json`으로 pytest 노드, 모델·Crypto SHA-256, CPU 수와 환경을 확인한다. `pytest.log`에는 실제 FVP 명령행이, `logs/`에는 UART 및 게스트 명령 출력이 남는다. `result.json`에는 pytest 종료 코드와 JUnit 개별 판정이 들어간다.

FVP가 cold reset 때 내보내는 AP Flash 사본은 gzip 형식일 수 있다. `inspect_runtime.py`는 파일의 magic을 확인하고 압축을 풀어 논리 GPT 오프셋에서 FIP 해시와 FWU Metadata v2를 읽는다. `flash-metadata-timeline.jsonl`은 같은 CRC 유효 레코드가 주·백업 파티션에 기록된 시점의 상태 변화를 보존한다. [플래시·UART 증거 추출기](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/fwu/inspect_runtime.py)

두 공식 테스트가 다루는 범위는 유효한 서명으로 배포된 캡슐의 적용과 승인이다. 손상된 캡슐 거부, 부팅 실패 주입에 따른 이전 뱅크 복귀, 물리 OTP의 내구성은 별도 검증 항목이다. [공식 테스트 구현](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/test_automation/tests/test_baremetal_demos/test_fwu.py#L46)
