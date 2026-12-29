# Apollo QVP 전용 UFS RPMB와 OP-TEE 연동 시험

Apollo `0f7b9a2501e0`의 4코어 Baremetal 제품 이미지를 기준으로 만든 검증용 프로필이다. 저장소 소스, 기본 Yocto 설정과 배포 이미지를 직접 수정하지 않는다. 실제 기기 및 사용 중인 가상 디스크에는 적용하지 않는다.

## 입력과 실행

- 프로젝트 루트에서 기존 Apollo QVP 제품 빌드와 같은 로컬 환경을 사용한다. 기존 `build/tmp`에 서명된 제품 WIC, QBox, 같은 리비전의 libqemu Ninja 오브젝트가 있어야 한다.
- `qa-tests`를 실행할 수 있는 Python 환경을 활성화한다. `mtools`, `sbverify`, `ninja`가 필요하다.
- 다른 BitBake 빌드가 없을 때 프로젝트 루트에서 `bash scripts/test/ufs-optee/reproduce.sh`를 실행한다. 검증 프로필은 새 `build/tmp-ufs-optee`와 `build/qbox-apollo-qvp/ufs-optee`를 사용한다. 이미 있는 경로에는 덮어쓰지 않는다.
- 기본 이미지의 UFS 테스트를 새 디스크에서 수행한 뒤, 검증용 이미지로 새 키 등록, 동일 상태 재부팅, 다른 키가 있는 디스크 사본의 거부를 각각 실행한다. 기본 이미지 검증 결과는 `base.xml`에, 검증용 이미지의 성공 결과는 `run-fresh.pass`, `run-reuse.pass`, `run-foreign.pass`에 기록된다.

## 적용 범위

| 구성 요소 | 검증 전용 변경 |
| --- | --- |
| Linux 6.18.24 | RPMB 클래스, UFS W-LUN의 region 0 등록 및 SECURITY PROTOCOL IN/OUT 프레임 전달. 기존 OP-TEE FF-A 드라이버를 통해 커널에서 라우팅한다. |
| OP-TEE 4.10 | UFS 장치 식별, 커널 RPMB 프레임을 이용한 키 등록과 검증. 대상 장치 ID는 QBox의 ApolloUFS region 0으로 제한한다. AVB TA를 내장하고 REE FS는 끈다. secure EL0의 SVE 예외를 피하기 위해 검증용 arm64 TA만 Cortex-A720 +nosve로 컴파일한다. |
| QEMU | QBox가 전달하는 ApolloUFS 시리얼을 UFS 문자열 디스크립터에 반영한다. 기존 Yocto Ninja 명령과 오브젝트에서 UFS만 다시 컴파일하고 별도 라이브러리로 링크한다. |
| 부팅 | 원본 제품 WIC의 복사본에서 ESP의 Image와 Image.unsigned를 교체하고 다시 읽어 일치를 확인한다. 별도 Yocto 커널과 펌웨어로 RSE, SCP, SI, TF-A, OP-TEE, U-Boot, Linux를 부팅한다. |
| 판정 | AVB TA의 `TEE_STORAGE_PRIVATE_RPMB` 객체로 64비트 rollback index를 쓰고 읽는다. 재부팅 뒤 다시 읽고 값 하향을 거부하는지 확인한다. 재부팅 시 rpmb_fs_setup()의 재전송 방지용 쓰기로 카운터가 1 증가하는지 확인한다. 별도 QA 키가 들어 있는 디스크는 MAC 검증 실패와 전후 바이트 일치를 함께 확인한다. |

## 검증 기록

아래 결과는 UFS를 이전 주소에서 검증한 Apollo `0f7b9a2501e0`의 기록이다.
현재 `revisions.txt`는 UFS를 `0x30070000`과 SPI 262에 배치한 소스를 사용한다.
재실행 시에는 INTID 294를 AP View 1에 할당한 SCP 펌웨어를 포함해 제품 이미지를 다시 빌드한다.

기준 리비전에서 아래 단계를 개별 실행했다. 새 키 등록과 다른 키가 있는 디스크 시험은 서로 다른 상태 디렉터리에서 병렬로 진행했다.

| 시험 | 확인한 결과 |
| --- | --- |
| 기본 제품 | UFS 부팅과 RPMB 시험 2건 통과. 두 번째 키 등록과 잘못된 MAC, 이전 카운터를 거부했다. 기본 OP-TEE RPMB 저장소는 비활성 상태였다. |
| 새 디스크 | Linux가 UFS RPMB region 0을 등록했다. `/dev/tee0`의 커널 경로로 AVB TA를 열어 64비트 값을 기록하고 읽었다. 키 등록 직후 카운터는 0, 저장 시험 후 12였다. |
| 상태 재사용 | 기존 키로 인증하고 같은 값을 읽었다. 값 하향 요청은 `0xffff000f`로 거부됐다. 카운터는 12에서 13으로 증가했다. |
| 다른 키 | TA 읽기가 `0xffff0008`을 반환했고 보안 콘솔에서 MAC 불일치를 확인했다. 카운터는 1을 유지했고 디스크 전체가 시험 전과 동일했다. |

## 근거와 한계

- Linux 이식은 참조 Linux 저장소의 `b06b8c421485`, `d98b4d52bff0`, `2e6b5cd6a4b3`, `0279fd451a99`, `541adf3f6083`, `1c8dedfb54ed`를 사용했다. 6.18의 SCSI와 BLAKE2b API에 맞췄다.
- OP-TEE는 참조 저장소의 `68f5d4ef44c9^..153920fe32b6` 중 RPMB 코드와 인터페이스를 참고했다. QEMU 시리얼은 참조 QEMU 저장소의 `2f81b69d6403` 동작을 참고했다. 현재 재실행용 소스 리비전은 `revisions.txt`에 있다.
- `CFG_RPMB_TESTKEY=n`이지만 플랫폼의 `tee_otp_get_hw_unique_key`는 개발용 상수 스텁이다. 기기별 비밀키 보호나 양산 키 주입을 검증하지 않는다. QEMU의 백킹 파일에는 키가 포함된다. 파일을 공유하거나 다른 장치로 복사하면 안 된다. 시험 결과를 공유할 때는 상태 이미지와 OTP를 제외한다.
- 가상 디스크 파일 전체를 과거 시점으로 복원하는 호스트 동작은 시험하지 않는다. AVB TA의 값 하향 거부는 해당 TA 정책에 한정된다. 전체 Android Verified Boot 체인을 검증하지 않는다.
