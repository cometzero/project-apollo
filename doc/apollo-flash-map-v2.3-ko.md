# Arm Zena CSS와 Apollo의 RSE·AP 플래시 비교

2026-12-15 기준 Cfg2 Baremetal 비교다. 표의 숫자는 별도 표시가 없으면
각 플래시 시작점에 대한 16진 바이트 오프셋이다. 끝 주소는 포함하지 않는다.

- Arm v2.2는 `arm-zena-css` 태그 `bf34d9e71f67`의 genimage 설정과 설계도 기준이다.
  v2.2 배포 바이너리는 검사하지 않았다.
- Arm v2.3은 `aaaf6037cfc1`의 [firmware.cfg](../arm-zena-css/yocto/meta-zena-css-bsp/recipes-bsp/images/files/fvp-rd-aspen/firmware.cfg)와
  [부팅 설계](../arm-zena-css/documentation/topics/design/boot_process.md#L43)를 확인했다.
  참조 이미지는 `/srv/arm/arm-auto-solutions/build/tmp/deploy/images/fvp-rd-aspen/`에서 읽었다.
- Apollo는 루트 `8c86cf1fabfc` 기준이다. 두 머신은 [공통 레시피](../hsoc-stack/yocto/meta-hsoc-bsp/recipes-bsp/images/firmware-apollo-common.inc)에서
  Arm 레시피와 설정을 가져온다. `build/tmp/deploy/images/{apollo-fvp,apollo-qvp}/`의 배포 이미지를 검사했다.
- 세 대상의 RSE 및 AP 이미지 6개에서 주 GPT와 백업 GPT의 헤더 및 엔트리 배열
  CRC32를 확인했다. 각 이미지에서 두 배열은 일치했다. 실행 중 변경된 플래시나
  영속 상태 파일은 이 배포본과 달라질 수 있다.

## 주소 공간

| 항목 | 기준 주소 | 범위 크기 | 해석 |
|---|---|---|---|
| RSE 보안 뷰 | `0xB0000000` | 64 MiB | QVP [RSE 모델](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/rse/boot.lua)과 RSE 펌웨어 |
| AP 외부 플래시 | `0x38000000` | 128 MiB | [QVP 모델](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/boot.lua)과 [TF-A](../hsoc-stack/components/primary_compute/trusted-firmware-a/plat/arm/board/automotive_rd/platform/apollo_fvp/include/platform_def.h#L255) |
| RSE에서 접근하는 AP 플래시 | ATU 경유 | 64 MiB | [RSE 드라이버 범위](../hsoc-stack/components/system_mgmt/rse-fw/platform/ext/target/arm/rse/automotive_rd/apollo-qvp/rse_memory_sizes.h#L20) |

TF-A는 AP 마지막 256 KiB(`0x3FFC0000`부터)를 MEM_PROT용으로 구분한다.
RSE의 AP 접근 범위 안에 두 FIP가 모두 들어간다. 아래 GPT 파일 길이는 모델 용량과 다르다.

## RSE flash

| 항목 | Arm v2.2 | Arm v2.3 | Apollo FVP | Apollo QVP | 슬롯 크기 |
|---|---:|---:|---:|---:|---:|
| GPT 및 앞쪽 여백 | 0 | 0 | 0 | 0 | 4400 |
| reserved_1 | 4400 | 4400 | 4400 | 4400 | C00 |
| Private FWU 1 / 2 | 5000 / 6000 | 5000 / 6000 | 5000 / 6000 | 5000 / 6000 | 각각 1000 |
| RSE BL2 A | 7000 | 7000 | 7000 | 7000 | 20000 |
| RSE Runtime A | 27000 | 27000 | 27000 | 27000 | 40000 → 35000 |
| SI CL0 A | 67000 | 5C000 | 5C000 | 5C000 | 100000 |
| SI CL1 A | 167000 | 15C000 | 15C000 | 15C000 | 100000 |
| RSE BL2 B | 267000 | 25C000 | 25C000 | 25C000 | 20000 |
| RSE Runtime B | 287000 | 27C000 | 27C000 | 27C000 | 40000 → 35000 |
| SI CL0 B | 2C7000 | 2B1000 | 2B1000 | 2B1000 | 100000 |
| SI CL1 B | 3C7000 | 3B1000 | 3B1000 | 3B1000 | 100000 |
| reserved_2 | 4C7000 | 4B1000 | 4B1000 | 4B1000 | 1000 |

Runtime 슬롯이 뱅크마다 256 KiB에서 212 KiB로 줄었다. SI A 및 BL2·Runtime B는
44 KiB, SI B와 마지막 예약 영역은 88 KiB 앞당겨졌다. v2.3은 CL1이 없는
변형에서도 슬롯을 유지한다. 세 배포본 모두 RSE 파일 길이는 `0x4B7000`이고
백업 GPT 엔트리는 `0x4B2E00`에서 시작한다. SI A의 두 파티션은 각 머신의
서명된 CL0·CL1 파일과 바이트 단위로 일치했다.

v2.2는 private metadata에 각각 4 KiB를 예약했다. v2.3은
`init_priv_fwu_metadata.bin`을 두 위치에 기록한다. GPT에는 각각 512 B가
등록되고 펌웨어의 처리 단위는 4 KiB다. BL2와 Runtime GUID 변수는 TFM에서
RSE_FW로 바뀌었지만 GUID 값과 GPT 이름 `tfm_bl2_*`, `tfm_s_*`는 유지됐다.

## AP secure flash

| 항목 | Arm v2.2 / v2.3 / Apollo FVP / QVP 공통 | 슬롯 크기 |
|---|---:|---:|
| GPT 및 앞쪽 여백 / reserved_1 | 0 / 4400 | 4400 / C00 |
| FWU-Metadata / Bkup-FWU-Metadata | 5000 / 6000 | 각각 1000 |
| FIP_A | 7000 | 240000 |
| FIP_B | 247000 | 240000 |
| reserved_2 | 487000 | 1000 |

AP 뷰의 두 FIP 주소는 `0x38007000`, `0x38247000`이다. 두 태그의 AP 설정은
동일하다. 세 배포본의 AP 파일 길이는 `0x48D000`, 백업 GPT 엔트리 시작점은
`0x488E00`이다. 두 메타데이터의 GPT 길이는 각각 512 B다.
FIP_A는 파일을 512 B 단위로 올림해 GPT에 등록하고 FIP_B는 2304 KiB 전체를 예약한다.

| 배포본 | FIP_A 파일 길이 | GPT 등록 길이 | 다음 슬롯까지 파일 기준 여유 |
|---|---:|---:|---:|
| Arm v2.3 | 1F3CFA | 1F3E00 | 4C306 |
| Apollo FVP | 1F4A4D | 1F4C00 | 4B5B3 |
| Apollo QVP | 1F4966 | 1F4A00 | 4B69A |

세 이미지 모두 FIP_A의 내용이 배포된 `fip_with_bl2.bin`과 일치했다.
FIP 목차에서 AP BL2는 FIP 내부 `0x290`에 있으며 길이 `0x80000`의
`signed_bl2.bin`과 일치했다. RSE BL2와 AP BL2는 별개다.

## GPT 밖의 저장소와 QVP 변경

- [v2.2 계열 TF-M](../hsoc-stack/components/system_mgmt/trusted-firmware-m/platform/ext/target/arm/rse/automotive_rd/css-aspen/flash_layout.h#L177)은
  이미지 시작 `0x7000`에 48 MiB를 더한 `0x03007000`부터 PS 1 MiB,
  `0x03107000`부터 ITS 256 KiB를 둔다. 크기는 v2.2 Yocto 패치 0048과도 일치한다.
- [v2.3 RSE-FW](../hsoc-stack/components/system_mgmt/rse-fw/platform/ext/target/arm/rse/automotive_rd/apollo-qvp/flash_layout.h#L177)는
  `[0x03007000, 0x03107000)`의 1 MiB를 ITS와 PS가 공유한다.
  양쪽 Apollo 빌드 모두 `INTERNAL_FLASH_AVAILABLE=OFF`이다.
  css-aspen 및 두 Apollo 포트의 flash_layout.h, image_size_defs.h, rse_memory_sizes.h는 각각 동일했다.

### 기존 실행기에서 확인한 문제

루트 `8c86cf1fabfc`의 QVP 실행기와 검사기는 이전 위치를 사용했다. QVP 배포본의
MCUboot 매직 `3d b8 f3 96`은 `0x5C000`과 `0x15C000`에서 확인됐고 이전 SI
시작점 두 곳에는 없었다. 저장소 가속과 영속 상태 복사는 이전 설정에서
`[0x03000000, 0x03140000)`을 사용해 앞 28 KiB와 뒤 228 KiB를 더 포함했다.

기존 초기화 코드가 v2.3 private metadata 첫 바이트 `0x79`를 뱅크 121로 해석하고
첫 복제본 68바이트를 덮어썼다. `build/qbox-apollo-qvp/flash-v23/banks/target/run-0001/result.json`의
`rse_fwu_private_metadata`에 이전 값과 변경 기록이 남아 있다. 이 실행은 중단했다.

### 적용한 변경

- [실행기](../scripts/run/qbox_apollo_runtime.py#L643)는 BL2, Runtime과 SI 크기로
  두 뱅크의 시작점을 계산한다. RSE 이미지 읽기 DMI는 `[0x7000, 0x25C000)`이다.
  AP FIP를 RSE에서 직접 읽는 선택적 별칭은 CL1 적재 창 다음인 `0x70286000`을 기준으로 한다.
  AP 자체의 물리 주소 `0x38000000`은 그대로다.
- [FWU 검사기](../scripts/inspect/inspect_qbox_fvp_rd_aspen_fwu.py)는 주 GPT의 헤더와
  엔트리 배열 CRC, 경계, 중복 이름과 겹침을 검사하고 파티션 이름으로 양쪽 슬롯을 찾는다.
  `primary_gpt_size`는 GPT 등록 길이이고 `slot_size`는 B에서 얻은 슬롯 용량이다.
  배포본은 패딩 전이므로 `*_raw_size_matches`가 거짓이어도 `*_fits_device`는 참일 수 있다.
- v2.3의 91바이트 private metadata는 CRC32 다음에 boot index, last trial index,
  5개 상태 바이트와 ESRT 5개가 이어진다. RSE-FW가 복제본 두 개의 유효성 판정과
  복구를 담당한다. 호스트의 68바이트 초기화는 기존 TF-M 경로에서만 허용한다.
- [저장소 검사기](../scripts/inspect/inspect_rse_flash_storage.py)는 ITS와 PS가 공유하는
  1 MiB를 한 번만 집계한다. 영속 상태 버전 3은 같은 OTP 및 레이아웃에서만 이 범위를
  복사한다. 기존 기본 디렉터리를 보존하며 이전 형식을 새 구조로 자동 변환하지 않는다.
  [상태 경로 및 전환 방법](apollo-qvp-yocto-qbox-runbook.md#L239)을 참고한다.

## 재확인

저장소 루트에서 아래 명령으로 두 설정과 세 배포본의 GPT를 비교할 수 있다.
`sfdisk` 결과의 시작 및 길이는 512 B 섹터 단위다.

```sh
git -C arm-zena-css diff v2.2 v2.3 -- yocto/meta-zena-css-bsp/recipes-bsp/images/files/fvp-rd-aspen/firmware.cfg
for dir in /srv/arm/arm-auto-solutions/build/tmp/deploy/images/fvp-rd-aspen build/tmp/deploy/images/apollo-fvp build/tmp/deploy/images/apollo-qvp
do
    sfdisk --json "$dir/rse-flash-image.img"
    sfdisk --json "$dir/ap-flash-image.img"
done
```

## 적용 후 검증

2026-12-15의 로컬 결과는 `build/qbox-apollo-qvp/flash-v23/` 아래에 보관했다.
기존 Cfg2 제품 이미지를 사용했다. 실행 스크립트와 검사기를 변경했으며 Yocto 이미지는 다시 빌드하지 않았다.

| 항목 | 관찰 결과 | 로컬 근거 |
|---|---|---|
| Arm v2.3 / Apollo FVP / QVP | 배포본 3세트의 주 GPT, 메타데이터 복제본 12개 CRC 일치. 각 FIP와 MCUboot 형식의 Runtime·SI A 헤더 확인 | 각 머신의 `fwu-inspection.json` |
| ATfE | 두 Apollo 빌드의 컴파일 명령으로 RSE-FW 헤더에서 SI 슬롯, B 뱅크, AP ATU 주소, ITS 범위의 정적 단언 통과 | `verify-atfe.py` |
| Cold Boot → Warm Reset | QVP Linux에서 libpsatsd의 PSA ITS·PS API로 별도 UID에 값을 쓰고 읽었다. reboot 뒤 두 값이 모두 일치했다 | `guest.py`, `persist.py`, `persist.log`, `storage/cold/` |
| 프로세스 종료 → 다시 실행 | 새 QBox 프로세스에서 동일한 두 값을 읽었다. 첫 종료와 두 번째 시작의 ITS SHA-256 일치. 상태 동작은 created → reused | `storage/restart/rse-flash-state.json`, `its.md` |
| 연속 부분 FWU | 941.41초, 두 번 모두 SCP·FIP·SI CL1 적용, Trial → Regular, Linux 로그인 및 ESRT 검증 통과 | `final/report.html`, `final/target/run-0001/` |
| 종료 후 FWU 상태 | RSE boot index 0, AP active 0 / previous 1, A와 B 모두 accepted(0xFC), 복제본 4개 CRC 정상 | `shutdown/summary.md` |

저장소 시험의 최초 프로세스는 기존 68바이트 초기화 문제를 수정하기 전에 시작했다.
두 번째 프로세스와 최종 FWU 실행에서 `firmware_managed`, `changed=false`를 확인했다.
런타임의 선택적 AP 파일 별칭은 정적으로 확인했으며 실제 시험에는 SRAM DMI를 사용했다.

실행 중 호스트 파일을 읽으면 쓰기 지연 때문에 AP 메타데이터가 이전 뱅크를 보일 수 있다.
B 부팅 중 `regular-b/summary.md`의 AP active는 0이었지만 TF-A는 FIP_B로 부팅했다.
다음 갱신에서는 호스트 파일에도 active 1이 반영됐다. [Strata 모델](../hsoc-stack/tools/qbox-platform/systemc-components/strata_flash_j3/include/strata_flash_j3.h#L694)은
기록을 모아 반영한다. 실행 중에는 RSE와 TF-A의 선택 로그, U-Boot의 Trial/Regular
상태를 대조하고, 최종 파일 검사는 모델을 종료한 뒤 수행한다.

```sh
python3 scripts/inspect/inspect_qbox_fvp_rd_aspen_fwu.py
python3 -m pytest -q tests/test_apollo_flash_layout.py tests/test_qvp_rse_otp_state.py
python3 -m pytest -c qa-tests/pyproject.toml --image=product --boot-timeout=1200 -v \
    qa-tests/tests/ap/security/test_fwu.py
```
