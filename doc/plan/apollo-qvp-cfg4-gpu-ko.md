# Apollo QVP에서 Zena CSS v2.3 Cfg4 GPU 제어 경로 구현 계획

2026-12-26 · 설계 검토 완료 · 대상은 4코어 Baremetal Product다. Cfg2의 진행 중인 부팅·복구 시험을 마친 뒤 구현을 시작한다.

2026-12-27 후속 자료는 [Cfg4 FVP 디버깅 실측](../validation/zena-css-v2.3-cfg4/gpu-debug.md)과 [GPU 후속 TODO](../validation/zena-css-v2.3-cfg4/gpu-debug-todo.md)에 정리했다. 아래 내용은 최초 설계 시점의 계획이다.

## 기준과 범위

참조는 `/srv/arm/arm-auto-solutions/build-cfg4`의 4코어 빌드와 그 소스다. `arm-zena-css`는 `aaaf6037cfc1`, `sw-ref-stack`은 `13cdb120e04a`다. 참고할 자료는 [GPU 설계](../../arm-zena-css/documentation/topics/design/gpu.md), [기존 Cfg4 검증 기록](../validation/zena-css-v2.3-cfg4/panthor.md), [Arm의 Panthor 시험](../../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_mali_gpu_panthor_kernel.py)이다.

- Cfg4는 Mali-TMEx MC4, 2 GHz 고정 클럭, 별도 GPU SMMU 비활성 구성을 사용한다. RG0의 slice 0~3과 access window 0~15를 partition 0에 할당한다. ISP, 프레임 버퍼 예약, Xen, SystemReady는 이번 대상에서 제외한다.
- 설치된 Cfg4 패키지의 `libMagniAEModel.so`에 QBox에서 독립적으로 사용할 수 있는 SDK와 연동 계약을 확인하지 못했다. [Arm Fast Models](https://developer.arm.com/Tools%20and%20Software/Fast%20Models)의 일반 SystemC 연동 기능만으로 이 라이브러리를 재사용할 수 있다고 판단할 수 없다. 기존 G76 Job Manager와 virtio-gpu에는 TMEx의 AM/CSF 인터페이스가 없다.
- 1차 목표는 FVP에 의존하지 않는 QVP에서 실제 Arm `panthor_system`과 `panthor_arbitration` 드라이버로 탐색·리셋·IRQ·자원 할당을 실행하는 것이다. CSF 실행, GPU MMU와 DMA, 셰이더, DRM 렌더링 및 컴퓨트는 별도 실행 모델이 필요하다. 현재 단계에서 CLOSED CSF를 배포하거나 펌웨어 완료 응답을 합성하지 않는다.

## 구현 순서

1. **구성 경계**. 기본 `apollo-qvp` 4코어 Cfg2를 유지한다. 한 가지 opt-in 설정으로 커널 DTB, TF-A가 받는 HW_CONFIG, 배포 .qboxconf와 QBox 장치 구성을 함께 선택한다. `trusted-firmware-a-apollo-qvp.inc`는 Linux DTB를 FIP에 넣는다. TF-A 자체 `apollo_qvp-vc.dtsi`는 GPU 노드 비교에 사용한다. `APOLLO_QVP_ENABLE_VC` 전체를 켜면 ISP도 노출되므로 실제 HW_CONFIG를 확인한다.
2. **QBox 모델**. 기존 SystemC DSO, AP 라우터와 GIC 연결 방식을 따른다. 960개 SPI와 DRAM2 시작 주소 `0x880000000`을 기준으로 경합과 중복을 확인한다. `host_scr`의 SID_SYSTEM_CFG[31]이 SCP의 VC용 PLL·클럭과 CMN HN-I0 설정을 함께 선택하므로 이 경로를 확인하고 Cfg2에는 영향을 주지 않는다. 매핑 사이 빈 영역을 RAM처럼 사용하지 않는다. MMIO는 DMI를 허용하지 않으며 잘못된 접근에 부작용이 없어야 한다.
3. **장치 동작**. v2.3 Panthor의 `include/am/panthor_am_discover.h`, `system`, `arbitration`을 기준으로 AM capability, assign과 RG mask 연동, PC의 slice 할당/해제와 reset 상태, raw/mask/status/clear에 따른 level IRQ를 모델링한다. 제품 식별자와 구현상 선택한 값의 근거를 구분한다. 장치 리셋 시 이전 상태와 IRQ가 남지 않아야 한다.
4. **Linux와 Yocto**. Apollo의 externalsrc 커널에서 v2.3의 `0009-Panthor-releases-r_dev.patch` 중 AM 모듈 의존성을 확인하고 필요한 소스만 원본 라이선스와 함께 사용한다. `0010` 호환 수정 대상도 확인한다. 전체 DRM·DMA heap 패치나 그래픽 데모 의존성을 기본 이미지에 추가하지 않는다. [초기화 스크립트](../../sw-ref-stack/yocto/meta-arm-auto-solutions/recipes-kernel/linux/files/panthor-init)의 순서로 실제 두 모듈을 로드하고 sysfs로 할당한다. CSF 의존 단계 직전에서 멈춘다.
5. **검증 및 회귀**. 모델 시험과 DTB 비교를 먼저 수행하고, 공유 BitBake 빌드를 직렬로 실행한다. 전용 이미지의 구성·모듈·FIP·런처를 대조하고 QVP로 Linux를 부팅한다. Cfg2 기본값 복원 후 장치 비노출과 부팅을 확인한다.

| 대상 | MMIO | GIC SPI (level high) |
|---|---|---|
| System / Assign | 0x650800000, 0x650810000 | 546 / 없음 |
| PC0~3 | 0x650840000~0x650870000 | 558, 557, 556, 555 |
| RG0~3 | 0x6508c0000~0x6508f0000 | 550, 549, 548, 547 |
| AW0 | 0x650900000, 길이 0x480000 | 559 |

각 PC·RG·System·Assign 뱅크는 64 KiB다. SPI는 DT 번호를 그대로 사용한다. AW0의 실행 인터페이스를 지원하지 않는 동안에는 실행 드라이버의 자동 probe를 방지한다.

## 판정 기준

- **모델** — 실제 TLM 읽기·쓰기와 IRQ 수신기로 reset 완료, mask/clear, 허용·거부 명령, 중복 자원 할당 거부, 초기화 및 잘못된 접근을 확인한다.
- **부팅과 게스트** — `qa-tests`로 실제 DT와 드라이버 바인딩, partition 0의 `assigned_slices=0xf`, `assigned_access_windows=0xffff` 및 원본 마스크 일치, 해제·재할당, 오류 입력 후 상태 보존을 점검한다. 게스트 IRQ는 실제 카운터 증가를 관측한 경우만 통과로 기록한다. 미지원 구성의 건너뜀과 활성 구성의 실패를 구분한다.
- **후속 실행 검증** — 다음 단계의 우선순위는 [OpenCL 연산](../validation/zena-css-v2.3-cfg4/opencl.md)이다. CSF 부팅과 DRM compute 장치, Rusticl의 Mali-TMEx MC4 GPU 선택을 확인한다. opencl-helloworld의 결과 1234와 opencl-simple-example의 정수 배열 256개를 대조한다. GPU 드라이버를 끄면 실패하고 복구 후 다시 성공해야 한다. CPU 대체 실행은 인정하지 않는다. 렌더링은 보류한다. 이 단계는 제어 경로 통과 수에 포함하지 않는다. 성능·안전성 동등성은 평가하지 않는다.

## 구현 전 검토 및 결정

플랫폼, 커널, 이미지 담당 관점에서 검토한 결과를 아래와 같이 반영한다.

1. **실제 장치 범위**. 세 MMIO 구간만 둔다. System/Assign 128 KiB, PC 256 KiB, RG 256 KiB다. 창 사이의 주소와 AW0/SPI 559는 매핑하지 않는다. GPU 전용 DTS에는 System·Arbitration과 클럭만 둔다. TF-A의 기존 VC 전체 매크로와 별도 cfg4 variant를 사용하지 않는다. AP SPI는 546, 558−i, 550−i이며 i는 0~3이다. AP cold reset과 이를 포함하는 system reset 양쪽에서 상태를 초기화한다.
2. **SCP 식별**. `si_cl0_system_id`의 SID_SYSTEM_CFG에만 bit 31을 설정한다. SI SCR의 같은 비트는 예약 영역이다. 기존 SCP의 GPU/ISP PLL 초기화와 CMN HN-I0 탐색은 활성화되지만 ISP를 게스트에 노출하지 않는다. GPEX high는 0x600000000 직전에 끝나며 AP의 기존 직접 경로가 세 구간을 포괄한다.
3. **커널 의존성**. 원본 `DRM_PANTHOR_VIRT` 메뉴는 상위 `DRM_PANTHOR`를 요구한다. 전체 스택을 그대로 빌드할 때는 0001~0008의 DMA heap 및 mm 내보내기와 0010의 IOMMUFD 수정까지 필요하다. 두 AM 모듈 자체는 상위 DRM 소스를 포함하지 않으므로 QVP 제어 전용 빌드에서는 원본 system·arbitration·include 소스를 유지하고 Kconfig와 Kbuild 진입점을 분리한다. RG idle 기본값 10000 µs를 유지한다. modpost와 모듈 의존성, 실제 probe로 독립성을 확인한다. 상위 모듈에 미해결 의존성이 있으면 이 구성을 채택하지 않는다.
4. **배포**. `APOLLO_QVP_GPU_CONTROL`을 빌드 시점의 단일 선택값으로 두고 활성 이미지의 DTB·모듈·초기화 및 런처에 연결한다. .qboxconf의 임의 환경변수는 자동 전달되지 않으므로 실제 공통 파서와 실행 인자까지 확인한다. 전용 빌드 경로 또는 분리 보관한 배포본으로 기본 이미지와 섞이지 않게 한다. 기존 DTB는 11695바이트다. 새 DTB가 HW_CONFIG 한도 0x8000을 넘지 않도록 확인하고 FIP에서 추출한 내용과 비교한다.
5. **게스트 판정**. 별도 초기화로 두 모듈만 적재하고 상위 panthor 자동 적재를 막는다. 해제는 AW → slice, 복원은 slice → AW 순이다. 음성 시험에서는 잘못된 형식, 비연속 slice, 범위 밖 비트를 확인하고 항상 원래 값으로 복구한다. 부팅 중 reset 완료는 드라이버가 마스킹한 채 폴링하므로 probe만으로 IRQ 발생을 주장하지 않는다. Cfg2에서는 VC 비트, 장치, 모듈과 초기화가 모두 없어야 한다.

검토 결론은 위 제어 경로에 한해 구현 가능이다. 기존 Arm의 전체 Panthor 시험은 CSF와 DRM까지 요구하므로 이번 제어 시험과 별도 항목으로 남긴다.
