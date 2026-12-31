# Apollo QVP UFS 최초 구성

일반 부팅은 기존처럼 호스트가 LU를 연결한다. 공장 시험에서는 QEMU가
처음에 일반 LU를 노출하지 않는다. U-Boot 또는 RAM에서 실행하는 Linux가
Configuration Descriptor를 기록하면 LU를 사용할 수 있다. RSE부터
U-Boot까지는 AP와 RSE 부트 플래시를 사용한다. FVP는 기존 Virtio 디스크를 유지한다.

## QVP 재현

저장소 루트에서 아래 명령을 실행한다. 호스트에는 4096바이트 섹터를 지원하는
`sfdisk`와 `cmp`가 필요하다. 기본 제품 이미지의 Capsule LU까지 검사한다.

```bash
./yocto_build.sh --machine apollo-qvp nexios-bsp-initramfs nexios-image
python3 scripts/test/ufs_factory.py
```

[시험 프로그램](../scripts/test/ufs_factory.py)은 `build/qbox-apollo-qvp/ufs-factory-*`
아래에 매번 새 디렉터리를 만든다. 해당 디렉터리의 이름을 실행 로그에 남긴다.

1. `.ufs.json`과 `.ufs-plan.bin`의 일치 여부를 검사하고 AU 크기에 맞춘 빈
   `lu0.raw`부터 `lu3.raw`까지와 512바이트의 빈 `config.raw`를 준비한다.
2. 첫 부팅에서 UART로 28바이트 계획을 RAM에 전달한다. U-Boot에서 CRC가 틀린
   계획을 거부하는지 확인하고 원래 계획으로 `check`, `apply`를 수행한다.
3. 새 QBox 프로세스에서 Capsule LU를 제거하는 계획이 거부되는지 검사한다.
   `verify`로 Configuration 및 Unit Descriptor를 대조하고 원래 계획을
   다시 적용해 변경이 없음을 확인한다.
4. QBox를 종료하고 호스트에서 각 시험용 디스크에 이미지를 복사한 후 바이트를
   비교한다. LU0이 Wic보다 크면 마지막 LBA로 백업 GPT를 이동하고 다시 검사한다.
5. U-Boot에서 Boot B와 Boot A를 차례로 선택하고 각각의 속성을 다시 읽어 확인한다.
6. 다시 전원을 켜고 Boot W-LU 0xb0 스크립트 검증, 4 CPU 활성화,
   sda2 ext4 마운트 및 Linux 로그인 프롬프트를 확인한다.
   앞의 세 세션은 U-Boot 명령 확인 후 종료하므로 각 세션의 Linux 로그인 판정은
   최종 시험 결과로 사용하지 않는다.

시험용 환경 변수 `QBOX_APOLLO_UFS_FACTORY`는 네 개의 디스크와 설정 파일이 있는
절대 경로다. 이 모드의 부팅 슬롯은 저장된 `bBootLunEn`이 결정한다.
QBox를 종료한 상태에서만 매체를 복사한다. `config.raw`는 QEMU 전용 형식이다.
일반 LU의 할당은 고정 크기의 호스트 슬롯에 한정된다. 임의의 용량 재분배,
기존 LU 삭제, PHY 동작과 실물 플래시 내구성은 모사하지 않는다.

일반 QVP 이미지의 Boot B, Linux BSG 조회, UFS 및 Virtio 인터럽트는
[게스트 QA](../qa-tests/tests/ap/devices/test_ufs.py)로 확인한다. 빌드와 배포가
끝난 뒤 QA 환경에서 실행한다. 이 명령은 RPMB 키 기록 시험을 제외한다.

```bash
cd qa-tests
QBOX_APOLLO_UFS_BOOT_LU=1 python3 -m pytest --platform=apollo-qvp \
    --image=product --boot-timeout=1000 -v tests/ap/devices/test_ufs.py -k 'not rpmb'
```

## 호스트에서 계획 생성

[생성기](../hsoc-stack/yocto/meta-hsoc-bsp/lib/ufs/provision.py)는 일반 메모리,
4 KiB 논리 블록, LU0 시스템, LU1 Boot A, LU2 Boot B, 선택적 LU3 Capsule을 지원한다.
Yocto는 4 MiB AU로 최소 용량을 계산한다. 별도 실행 시 `--system-mib`로 제품별
LU0 크기를 예약할 수 있다. Geometry에서 읽은 AU 크기는
`512 × dSegmentSize × bAllocationUnitSize`이다. 각 이미지 크기를 AU 단위로 올림한다.

```bash
tool=hsoc-stack/yocto/meta-hsoc-bsp/lib/ufs/provision.py
manifest=build/tmp/deploy/images/apollo-qvp/nexios-image-apollo-qvp.ufs.json
python3 "$tool" "$manifest" plan.bin --geometry geometry.bin
python3 "$tool" "$manifest" config.bin --geometry geometry.bin --blank-config blank.bin
```

첫 번째 출력은 U-Boot용 계획이다. 두 번째 출력은 Linux BSG용 원시
Configuration Descriptor다. 두 파일은 서로 호환되지 않는다. 기존 파일을
덮어쓰지 않는다. 원시 출력은 22바이트 헤더와 26바이트 LU 항목 8개가 있는
빈 페이지에만 허용하며 공통 필드 중 `bBootEnable`만 바꾼다.

| 계획 바이트 | 의미 |
|---|---|
| 0–3 | ASCII `AUF1` |
| 4–7 | AU 바이트 수 |
| 8–23 | LU0–3의 AU 개수. LU3이 없으면 마지막 값은 0 |
| 24–27 | 앞 24바이트의 CRC32 |

숫자는 모두 big-endian 32비트다. CRC32는 전송 오류 검사에 사용한다.
실제 생산 환경에서는 승인된 이미지와 계획의 출처를 별도로 검증해야 한다.

## Target 인터페이스

U-Boot에서 `ufs info`로 컨트롤러 0의 상태를 확인한다. RAM에 계획을 전송한 뒤
`ufs provision check ${loadaddr} ${filesize}`로 검사한다. 같은 인자 형식으로
`apply`, 재기동 후 `verify`, 이미지 기록과 검증 후 `select-a` 또는 `select-b`를
실행한다. 길이는 16진수 `1c`다. 이미 동일한 구성은 실제 Unit Descriptor까지
확인한다. 기존 구성과 달라지는 요청은 거부한다. 쓰기 시간 초과 시 자동 재시도하지
않으며 장치를 다시 초기화하여 상태부터 확인한다.

Linux의 읽기 전용 조회 예시는 다음과 같다. 컨트롤러 번호는 장치별로 확인한다.

```bash
ufs-utils desc -t 0 -p /dev/bsg/ufs-bsg0
ufs-utils desc -t 7 -D geometry.bin -p /dev/bsg/ufs-bsg0
ufs-utils desc -t 1 -D blank.bin -p /dev/bsg/ufs-bsg0
```

QVP에서 Linux 쓰기 경로를 시험할 때는 BSP 매니페스트로 계산한 새 빈 슬롯과
별도 `config.raw`를 사용한다. 제품 이미지와 BSP의 LU0 크기는 다르다.
`./run_qbox_linux.sh --bsp`에서 펌웨어를 생략하는 4코어 시험의 커널 인자는
`console=ttyAMA0,115200 earlycon=pl011,0x1a400000 mem=4064M nr_cpus=4 maxcpus=4 cpuidle.off=1 rdinit=/bin/sh`이다.
이 경로에서는 CPU idle을 켠 상태로 RAM 셸 진입이 지연됐다.
새 QVP의 BSG 장치에서 읽은 두 덤프로 `config.bin`을 생성하고
`ufs-utils desc -t 1 -w config.bin -p /dev/bsg/ufs-bsg0`로 한 번 기록한다.
직후와 재기동 후에 읽은 설정을 원본과 바이트 단위로 비교하고,
`lsblk -o NAME,SIZE,LOG-SEC`에서 일반 LU 4개를 확인한다.
이 시험은 BSP 기본 init과 자체 진단을 생략한다.

## 실물 적용 전 확인 사항

- 대상 SoC의 부트 ROM, 복구 부팅 매체, Boot LU 이미지 형식과 UFS 제조사
  요구사항을 먼저 확인한다. QVP의 Boot A/B는 같은 ESP로 넘어가는 스크립트다.
- 별도 매체에서 기동하여 장치 식별자, 기존 LU, 잠금, 지원 메모리 유형과
  WriteBooster 예약 공간을 확인한다. 이 생성기는 총 물리 용량의 상한만 검사한다.
  32 LU 구성, Enhanced Memory 및 제조사별 예약량 계산을 지원하지 않는다.
- 실물의 재구성은 데이터 삭제 또는 재설정 횟수 소진을 유발할 수 있다.
  기존 데이터가 있는 UFS에는 적용하지 않는다. RPMB 키 기록과 영구 잠금은 별도 공정이다.
