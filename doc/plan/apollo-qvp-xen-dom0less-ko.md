# Apollo QVP Xen Dom0less 가상화 구현 계획과 검증 결과

2026-11-25 빌드, 2026-11-26 최종 검증 · 대상은 Saturn-V의 4코어 AP Domain이다. 배포 이미지와 실제 QVP 시험 결과는 6.5절, 장애 시 CPU3 실행 한계는 8절에 있다. RSE, SCP, Safety Island CL0/CL1은 기존 펌웨어 역할을 유지한다. 이 문서에서 CPU는 Xen이 보는 AP pCPU 번호다.

**검증 결과.** Xen 4.21과 세 게스트를 전용 Yocto WIC로 빌드했다. Apollo QVP에서 CPU 고정, 두 UART passthrough, RNG·읽기 전용 블록 VirtIO, 게스트별 정지·기동·재부팅과 전체 플랫폼 재기동을 확인했다. DomD를 협력 종료하면 CPU3의 주기 태스크와 UART2가 계속 동작했다. 일반 Arm QEMU에서 동기 MMIO 응답 중 DomD가 멈춘 조건에서는 CPU3 주기도 멈췄다. [QVP 수명주기 결과](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/production-lifecycle/lifecycle.json) · [장애 관측](../../build/qbox-apollo-qvp/xen-domd-generic-20261125/product-r3-pending/result.json)

## 1. 도메인 구성

**Xen이 Device Tree(DT)에서 세 도메인을 기동하고, 부팅 후에는 CPU0의 Zephyr가 VM 수명주기를 관리한다.** 제어 도메인을 요구사항에서는 Dom0, 아래의 strict Dom0less 설계에서는 DomC라고 쓴다. Xen 4.21은 이 경로에서 `domid=0`을 예약하고 부팅 도메인에 1부터 ID를 할당한다. 제품 인터페이스는 역할과 부팅 세대로 대상을 식별하고 실제 DomID는 Xen에서 조회한다. [Xen 부팅 도메인 생성](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/common/device-tree/dom0less-build.c) · [DomID 할당기](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/common/domid.c)

| 도메인 | 정적 배정 | 책임 | 장치·권한 설계 |
|---|---|---|---|
| DomC · 경량 Zephyr, ASIL-B 목표 | vCPU0 → CPU0 | VM 기동·정지·재기동, heartbeat와 장애 감시, 플랫폼 reset 승인 | `CONTROL + XENSTORE`(`0x5`), XenStore·관리 채널. 제품 I/O 드라이버와 BE는 DomD에 둔다. |
| DomD · Linux | vCPU0 → CPU1, vCPU1 → CPU2 | 할당 장치의 유일한 드라이버, VirtIO BE, 장치 quiesce·reset | 일반 driver domain(`capabilities=0`)에 승인한 MMIO·IRQ·DMA 흐름만 위임한다. 대상 DomU의 장치 모델 실행 권한을 별도 부여한다. |
| DomU · 실시간 Zephyr | vCPU0 → CPU3 | 주기 태스크, 직접 IRQ 처리, 비필수 서비스 소비 | `capabilities=0`. 전용 UART2는 passthrough이며 RNG와 읽기 전용 block에는 VirtIO FE를 사용한다. |

**DomD 재부팅의 범위가 권한 배정을 결정한다.** DomD 단독 재부팅 시 DomU의 상태를 보존한다. CPU3의 실행 지속 여부는 장애 시점에 따라 달라진다. 협력 종료와 동기 MMIO 응답 대기 중 장애의 관측값은 8절에 기록했다. Xen의 `DOMAIN_CAPS_HARDWARE`(`0x2`)를 Linux에 주면 Linux의 reboot가 전체 머신을 재부팅하고, poweroff는 머신을 정지시킨다. Linux가 **할당받은 장치의 독점 소유자**가 되도록 설계하되, 이 특수 역할을 요구하는 드라이버나 런타임은 개별 이식 항목으로 취급한다. Xen·펌웨어가 소유하는 GIC, 타이머, SMMU, reset 경로와 DomU의 UART2도 소유권표에서 분리한다. [Xen capability 바인딩](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/common/device-tree/dom0less-bindings.c) · [하드웨어 도메인 종료 처리](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/common/shutdown.c)

**이 구성에는 두 가지 이식 조건이 있다.** 첫째, `CONTROL`만으로 물리 장치를 새 VM에 다시 위임할 수 있다고 가정할 수 없다. Xen의 `iomem_permission`과 `memory_mapping`은 호출자의 허용 범위도 검사한다. 초기 DT 배정과 재기동 후 배정을 모두 시험하고, 필요하면 지정 장치의 관리 권한만 DomC에 주되 장치 자체를 DomC의 stage-2에 매핑하지 않는 부팅 정책을 구현한다. 둘째, 일반 게스트의 PSCI `SYSTEM_RESET`은 해당 도메인의 종료 요청으로 처리된다. 플랫폼 전체 reset은 DomC 전용으로 위임한 firmware/SI reset 서비스 또는 Xen 중재 경로를 별도로 입증한다. 두 조건을 해결하기 전에는 개별 VM 복구나 플랫폼 재부팅을 지원한다고 판정할 수 없다. [Xen domctl 권한 검사](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/common/domctl.c) · [Arm 가상 PSCI](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/arch/arm/vpsci.c)

**숫자 ID 0이 제품 요건이면** Zephyr를 전통적인 Dom0 커널 모듈로 올리고 DomD·DomU는 DT 다중 도메인 부팅으로 시작하는 구성이 가능하다. 이 경우 Xen의 `create_dom0()`가 Zephyr에 control·hardware 권한을 함께 부여한다. 위임할 장치를 호스트 DT에서 `xen,passthrough`로 표시하고 Dom0의 실제 MMIO 매핑·IRQ 라우팅에서 제외한다. 이 대안은 ID0 기반 소프트웨어와 플랫폼 reset 통합을 단순화하지만, 제어 도메인의 권한 및 안전 분석 범위가 더 크다. [Xen Dom0 생성](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/arch/arm/domain_build.c) · [Arm 장치 매핑](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/arch/arm/device.c)

## 2. AGL SoDeV와 Apollo의 출발점

| 조사 대상 | 확인한 내용 | Apollo에서 필요한 작업 |
|---|---|---|
| AGL SoDeV | 공개 설계는 Zephyr 제어 도메인, Linux 드라이버 도메인, VirtIO, RT 게스트를 제시한다. 공개 RPi 포트의 Zephyr Dom0는 XenStore를 구동하고 DomD의 `xl`이 게스트를 생성한다. 이 포트의 Zephyr DomZ는 pCPU0을 공유하고 PV 콘솔을 사용한다. | 도메인 역할은 참고한다. CPU3 독점, Zephyr 제어권, Zephyr FE, passthrough는 Apollo에서 독립적으로 검증한다. [AGL 설계 발표](https://directory.elisa.tech/workshops/2025-11-Munich/2-4-Naoto_Yamaguchi_-_AGL_SDV_SoDeV_Insights.pdf) · [AGL RPi 구현](https://github.com/automotive-grade-linux/sodev-demo-workspace-rpi/blob/382212c60e237db4f5b65e760849176e1853f080/docs/DESIGN.md) |
| 활성 QVP | `build/conf`는 `apollo-qvp`, `cfg2`, 기본 AP 4코어, `baremetal`이다. 배포 `.qboxconf`는 Saturn-V와 4코어 DTB를 선택한다. 배포 DTB에서 확인한 CPU `reg`는 `0, 0x100, 0x200, 0x300`이다. QBox A720AE 모델은 EL2, GICv3 maintenance INTID 25, EL2 타이머 26, 가상 타이머 27, 125 MHz 카운터를 연결한다. | 동일한 full-system 경로에서 Xen EL2 진입, PSCI 보조 코어 기동, vGIC·timer IRQ를 확인한다. [QVP 이미지 설정](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/images/include/nexios-apollo-qboxboot.inc) · [AP CPU 모델](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/cpu.lua) · [4코어 DTS](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo-qvp-saturn-v-4cpus.dts) |
| Yocto | 소유 레이어에 Xen 4.21.0 `06af9ef22996`와 같은 커밋의 xen-tools가 있다. 현재 `nexios-image`는 `baremetal`을 요구하고 `virtualization`과 충돌한다. 참조 `xen-cfg`는 Linux Dom0용 `kernel=Image ... root=/dev/vda2`를 생성한다. | 전용 `apollo-qvp-xen` 템플릿과 `apollo-qvp-xen-image`가 세 도메인용 ESP를 조립한다. 기존 레시피에 feature만 추가하면 충돌과 잘못된 Dom0/디스크 구성이 남는다. [Xen 레시피](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/dynamic-layers/meta-virtualization/recipes-extended/xen/xen_4.21.bbappend) · [현재 이미지](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/images/nexios-image.bb) · [참조 Xen EFI 설정](../../sw-ref-stack/yocto/meta-arm-auto-solutions/recipes-extended/xen-cfg/xen-cfg.bb) |
| Zephyr | 로컬 v4.1.0 `992228a26f3f`에는 `xen_dom0` 스니펫과 `xenvm//gicv3`가 있다. 제어 헤더의 `XEN_DOMCTL_INTERFACE_VERSION`은 **0x15**, 고정 Xen은 **0x17**이다. 조사한 xenlib도 `getdomaininfo(0)`과 XenStore 초기화에 ID0 가정이 있다. 로컬 Zephyr 트리에는 VirtIO FE 구현이 없다. | DomC는 4.21 관리 ABI의 구조체·명령·반환값과 nonzero self-ID를 이식한다. DomU는 AP 전용 FE 버전을 고정하거나 필요한 드라이버만 이식한다. SI 펌웨어 버전과 별도 관리한다. [로컬 domctl 헤더](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/include/zephyr/xen/public/domctl.h) · [Xen 헤더](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/include/public/domctl.h) · [xenlib 도메인 관리](https://github.com/zephyrproject-rtos/zephyr-xenlib/blob/8b13d0b709314b7de6cb5877c286d52e71095cc8/xen-dom-mgmt/src/xen-dom-mgmt.c) |

AGL의 원본 Sparrow Hawk(V4H) 워크스페이스는 `external/meta-rcar-demo`를 gitlink로 고정하고 `build.sh`가 Moulin·Ninja로 `full.img`를 만든다. Apollo에서는 이 도메인 분리 방식을 참고하고, 보드 펌웨어와 이미지 조립은 이미 운영 중인 Apollo BitBake 경로에 연결한다. [AGL 워크스페이스 구성](https://github.com/automotive-grade-linux/sodev-demo-workspace/blob/13d927387b0b6993e26fd0964d501ea6fb174bca/.gitmodules) · [AGL 빌드 진입점](https://github.com/automotive-grade-linux/sodev-demo-workspace/blob/13d927387b0b6993e26fd0964d501ea6fb174bca/README.md)

## 3. 부팅과 정적 자원 배정

1. **부팅 매체.** 기존 RSE·SCP·SI와 TF-A → U-Boot 체인을 사용한다. Xen 프로필의 ESP에서 U-Boot가 Arm64 Xen EFI와 Xen용 호스트 DTB를 전달하도록 한다. 현재 U-Boot 스크립트는 Nexios UKI 경로를 선택하므로 별도 부팅 항목이 필요하다. `/chosen` 아래 각 `xen,domain`에 Zephyr DomC, Linux `Image`와 자체 initramfs, Zephyr DomU, 필요한 partial DT를 둔다. EFI 모듈 파일은 `xen,uefi-binary`로 연결한다. strict 모드에서는 전통적인 Dom0 커널 항목을 추가하지 않는다. 초기 실험은 DomD를 RAM에서 기동해 디스크 드라이버·BE보다 앞서 Linux와 제어 채널을 관측한다. [현재 U-Boot 경로](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-bsp/u-boot/files/auto-ad-nexios-systemd-boot.cmd) · [Xen EFI 및 DT 모듈 규약](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/docs/misc/arm/device-tree/booting.txt)
2. **CPU.** Xen의 `CONFIG_BOOT_TIME_CPUPOOLS`를 켜고 `/chosen`에 `xen,cpupool` 세 개를 만든다. `cpupool-cpus`에는 각각 `<&cpu0>`, `<&cpu1 &cpu2>`, `<&cpu3>`를 넣는다. boot CPU를 담은 풀이 Pool-0이다. 각 도메인의 `domain-cpupool`을 지정하고 `cpus`를 순서대로 1, 2, 1로 설정한다. 이어서, 각 `xen,vcpu`의 `id`와 `hard-affinity` 문자열을 표 1과 일치시킨다. 예를 들어 DomD의 id 0은 `"1"`, id 1은 `"2"`다. 재생성 때에도 unpause **전**에 같은 배정을 적용한다. hotplug·부하 이동은 운영 정책에서 제외한다. [CPU pool 바인딩](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/docs/misc/arm/device-tree/cpupools.txt) · [Xen 4.21의 실제 affinity 적용](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/common/device-tree/dom0less-build.c)
3. **메모리.** 배포 DT의 두 DRAM bank는 각각 `base=0x80000000, size=0x7f000000`, `base=0x20000000000, size=0x80000000`이다. 호스트 PA와 게스트 IPA를 별도 표로 생성한다. Xen, firmware/secure carveout, SI 공유 영역·CPER, EFI 적재 공간, 각 도메인의 전용 RAM, grant/공유 풀을 포함해 중복을 검사한다. 첫 bring-up은 실제 이미지·initramfs 크기와 Xen heap 여유를 측정한 뒤 메모리 크기를 고정한다. 현재 호스트 DT는 DomC 384 MiB, DomD 512 MiB, DomU 64 MiB를 지정한다. Xen의 `memory` 단위는 KiB다. Zephyr의 컴파일 시점 DTS·링커 주소를 Xen이 생성한 RAM·vGIC·timer·grant window·event-channel PPI와 대조한다. [Saturn-V 메모리](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo-qvp-saturn-v.dts) · [Apollo 예약 영역](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo.dtsi) · [Zephyr Xen 게스트 보드](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/boards/xen/xenvm/doc/index.rst)
4. **관리 채널.** DomC가 XenStore를 먼저 열고 boot-created DomD의 PFN·event channel로 연결을 완성한다. Xen 4.21의 `xen,enhanced="enabled"`는 페이지를 선할당하고 `legacy`는 지연 할당한다. DomU가 저장소를 사용하지 않는 설계라면 grant가 살아 있는 `no-xenstore`와 정적 FE 설정을 시험한다. DomC의 도메인 열거·콘솔·XenStore 경로·권한 검사와 DomD 재기동 후 BE DomID 갱신을 함께 검증한다. [Xen의 XenStore 설정](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/common/device-tree/dom0less-build.c) · [Zephyr Dom0 스니펫](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/snippets/xen_dom0/README.rst)

## 4. 직접 I/O와 VirtIO

| 경로 | 첫 장치와 구성 | 기능 인수 조건 |
|---|---|---|
| DomU 직접 I/O | DesignWare UART2. 배포 DT 경로 `/soc/serial@301c0000`, PA `0x301c0000`, 64 KiB, level-high SPI 332 = INTID 364, 24 MHz, `reg-shift=2`, 32-bit MMIO. 콘솔 PL011은 `0x1a400000`에 유지한다. | CPU3에서 고유 패턴 송신 → 모델 내부 loopback → RX IRQ → ISR 수신값·순서·카운트 일치. DomD의 드라이버·stage-2 매핑·IRQ 경로에서 UART2가 제외되었는지 확인한다. [UART DTS](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo.dtsi) · [UART2 DMA 미연결 배선](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ros/io_peri.lua) · [모델 loopback](../../hsoc-stack/tools/qbox/systemc-components/uart/dw-apb-uart/src/dw-apb-uart.cc) |
| DomD 독점 I/O | 첫 소유권 시험은 별도 PIO UART3를 선택해 DomD 전용 매핑과 Linux IRQ를 검증한다. UART2/3의 vMCU·외부 loopback 연결은 프로필에서 확인한다. 저장장치·net은 해당 master의 DMA 격리를 통과한 뒤 허용한다. | DomD의 실제 전송·IRQ, CPU3의 UART2 동시 동작, 도메인별 서로 다른 소유권을 기록한다. 공용 pinctrl·clock·reset 제어기는 단일 소유자로 유지한다. [DomD 후보 UART3](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo.dtsi) · [vMCU UART 연결](../../hsoc-stack/tools/qbox-platform/platforms/apollo/vp/backends/vmcu.lua) |
| DomU 가상 I/O | `virtio-rng`로 MMIO v2 한 큐와 vIRQ를 먼저 검증한다. 다음은 DomD initramfs의 고정 파일을 backing으로 하는 읽기 전용 `virtio-blk`다. | BE 요청·완료수와 DomU IRQ/used-ring을 대조하고, block의 알려진 섹터·해시를 비교한다. DomD의 협력 종료 시점과 처리 중단 시점을 기록하고, 정지 구간의 CPU3 주기 태스크와 UART2 진행 여부를 각각 측정한다. [Zephyr RNG FE](https://github.com/zephyrproject-rtos/zephyr/blob/v4.4.0/drivers/entropy/entropy_virtio.c) · [Zephyr block FE](https://github.com/zephyrproject-rtos/zephyr/blob/v4.5.0/drivers/disk/virtio_blk.c) |

**UART 전달.** 호스트 DT에 `xen,passthrough`를 표시한다. 일반 DomU용 partial DT에 `xen,path`와 `xen,reg`로 host PA·크기·충돌 없는 guest IPA를 기술한다. Xen Arm의 해당 경로는 물리 IRQ를 같은 INTID로 전달하므로 게스트의 `nr_spis`가 SPI 332를 포함해야 한다. Zephyr에서는 NS16550 바인딩과 `CONFIG_UART_NS16550_ACCESS_WORD_ONLY`를 대조한다. IOMMU가 없는 장치의 예외가 필요하면 QVP 배선상 DMA를 시작할 수 없는 해당 PIO UART에만 개별 검토한다. [Xen Arm passthrough](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/docs/misc/arm/passthrough.txt) · [Zephyr UART 드라이버](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/drivers/serial/uart_ns16550.c)

**VirtIO 경로.** CPU3의 FE가 virtqueue에 요청을 넣고 MMIO notify를 쓰면 Xen IOREQ가 DomD의 target QEMU `xenpvh` 장치 모델에 전달한다. BE는 허가한 페이지로 요청을 처리하고 used ring 갱신 후 guest vSPI를 주입한다. DomC는 MMIO 범위, vSPI, DomID, XenStore의 backend 항목·ACL, IOREQ 대상 권한과 BE 준비 상태를 구성한다. 기본 `XEN_DOMCTL_set_target`은 이미 대상이 있는 DomD를 새 DomU로 재지정할 수 없다. Apollo는 XSM SILO를 사용한다. DomC는 두 게스트의 `unique_id`, 허용 MMIO와 IRQ로 한 쌍의 장치 모델 권한을 설정한다. DomU 재생성 때 새 식별자로 IOREQ를 다시 연결한다. DomU의 필수 태스크를 먼저 시작하고 FE probe는 BE 준비 뒤로 미룬다. QVP 바깥의 QBox/libqemu가 제공하는 블록·net 장치는 별도의 하위 장치다. [Xen 장치 모델 대상 권한](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/common/domctl.c) · [Xen VirtIO backend 등록](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/tools/libs/light/libxl_virtio.c) · [QEMU 9.2 Xen PVH](https://github.com/qemu/qemu/blob/v9.2.0/hw/xen/xen-pvh-common.c) · [QVP 외부 VirtIO 장치](../../hsoc-stack/tools/qbox-platform/platforms/apollo/vp/ros/virtio.lua)

**이식 범위.** Arm Xen에서 `CONFIG_IOREQ_SERVER=y`를 빌드 결과로 확인한다. DomD는 Poky target QEMU의 Xen 옵션과 `xenpvh`, MMIO v2, RNG·block 제공 여부를 이미지에서 확인한다. Linux에는 `evtchn`, `gntdev`, `privcmd` 등 선택한 BE가 실제 사용하는 인터페이스만 넣는다. DomU의 FE는 `VIRTIO_F_VERSION_1`과 grant 기반 DMA에 필요한 `VIRTIO_F_ACCESS_PLATFORM` 협상, 공유 페이지 수명, cache/barrier 순서를 검증한다. 참조 Zephyr MMIO·virtqueue 코드는 기본적으로 게스트 물리 주소를 제출한다. 현재 grant helper 중에는 상대 ID를 0으로 지정하는 경로도 있다. ring과 payload만 실제 DomD에 grant하고 private 포인터·RT 메모리를 분리한다. `grant_usage=1`을 설정한 뒤에도 미허가 페이지 접근 거부와 grant 회수를 직접 확인한다. [Poky Xen 옵션](../../layers/poky/meta/recipes-devtools/qemu/qemu.inc) · [Zephyr MMIO FE](https://github.com/zephyrproject-rtos/zephyr/blob/v4.4.0/drivers/virtio/virtio_mmio.c) · [virtqueue 주소 처리](https://github.com/zephyrproject-rtos/zephyr/blob/v4.4.0/drivers/virtio/virtqueue.c) · [로컬 grant 구현](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/drivers/xen/gnttab.c)

**DMA 승인 기준.** CPU stage-2는 장치의 DMA를 격리하지 않는다. QVP의 PCIe에는 SMMU TBU로 들어가는 경로가 있지만 DMA-350 initiator는 `host_router`에 직접 연결된다. 외부 QBox VirtIO 장치도 게스트 버퍼를 읽고 쓰므로 별도 master로 취급한다. 각 후보의 StreamID·실제 TBU 경로·stage-2 translation·fault IRQ를 확인하고, 허가 버퍼 전송 성공 및 타 도메인 canary 보존을 함께 입증한 장치만 할당한다. Xen 4.21은 Arm SMMUv3와 Arm IOREQ server를 Tech Preview로 분류한다. [QVP PCIe 경로](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/interconnect.lua) · [DMA-350 배선](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ros/dma.lua) · [Xen 4.21 지원 등급](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/SUPPORT.md)

## 5. 소스 트리와 빌드 산출물

Apollo QVP Xen 프로필은 루트 gitlink로 고정한 Xen·Zephyr·Linux·펌웨어·QBox 소스를 사용한다. AP 제어 도메인 overlay는 루트 저장소가 관리하고 DomD의 target QEMU는 Poky 레시피가 릴리스 tarball을 가져온다. [워크스페이스 gitlink 정의](../../.gitmodules) · [BSP 소스 경로](../../hsoc-stack/yocto/meta-hsoc-bsp/conf/layer.conf)

| 구성 요소 | 실제 소스와 빌드 입력 | 배포물과 소비자 |
|---|---|---|
| Xen EL2 | `HSOC_APOLLO_XEN_SRC`의 기본값은 `hsoc-stack/components/primary_compute/xen`이다. gitlink는 `RELEASE-4.21.0` 기반 Apollo 커밋 `7b12c6964b53`을 가리킨다. `xen/arch/arm`은 EFI 진입·도메인 메모리·vGIC, `xen/common/device-tree`는 부팅 도메인·권한, `xen/common/sched`는 CPU pool·affinity, `xen/include/public`은 게스트 ABI를 담당한다. | `do_compile`이 `make -C ${S}/xen O=${B}/xen build`를 실행한다. `do_deploy`가 Arm64 `xen.efi`를 `xen-apollo-qvp.efi`로 배포하면 U-Boot가 실행한다. [고정 레시피](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/dynamic-layers/meta-virtualization/recipes-extended/xen/xen_4.21.bbappend) · [컴파일·배포 규칙](../../layers/meta-virtualization/recipes-extended/xen/xen-hypervisor.inc) |
| Xen 사용자 공간 | Wrynose의 `xen-tools_4.21.bb`는 Apollo bbappend를 통해 하이퍼바이저와 같은 로컬 checkout을 읽어 자기 `WORKDIR`에서 빌드한다. `tools/libs`에 control, device model, foreign memory, event channel, grant, store 라이브러리가 있고 `tools/xl`·`tools/xenstored`도 같은 트리에 있다. | DomD QEMU가 쓰는 AArch64 `libxen*` 하위 패키지를 설치한다. DomC의 XenStore 서버에 DomD가 클라이언트로 연결한다. [도구 레시피](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/dynamic-layers/meta-virtualization/recipes-extended/xen/xen-tools_4.21.bbappend) · [패키지 분할](../../layers/meta-virtualization/recipes-extended/xen/xen-tools.inc) |
| DomC · Zephyr | `HSOC_APOLLO_ZEPHYR_DOM0_SRC`가 가리키는 `hsoc-stack/components/primary_compute/zephyr_hsoc_dom0`에 앱·`prj.conf`·`app.overlay`를 둔다. `ZEPHYR_BASE`는 기존 `system_mgmt/zephyrproject/zephyr`(`992228a26f3f`)다. `xenvm//gicv3` 보드 위에서 콘솔을 Xen `console_io`로 연결하고 관리 호출은 로컬 Xen 공개 헤더로 컴파일한다. | `zephyr-apollo-domc` → `zephyr-apollo-domc.bin`. 앱이 실제 DomID가 0보다 크고 `CONTROL=1`, `HARDWARE=0`, `XENSTORE=1`인지 확인한 뒤 5초마다 heartbeat를 낸다. DomC가 XenStore와 서명된 복구 묶음을 초기화하고 세 도메인의 vCPU hard affinity·pool·실행 시간을 조회한다. [Dom0 앱·overlay](../../hsoc-stack/components/primary_compute/zephyr_hsoc_dom0) · [DomC 레시피](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-kernel/zephyr-apollo-domc/zephyr-apollo-domc.bb) |
| DomU · 실시간 Zephyr | 같은 `zephyr`와 Apollo 확장 트리 `zephyr_hsoc_src`(현재 `c793fe7356e5`)를 사용한다. `apps/xen_rt`에 주기 태스크, UART2 loopback, XenStore, grant 기반 VirtIO MMIO v2·RNG·block FE를 둔다. | `zephyr-apollo-domu` → `zephyr-apollo-domu.bin`. `CONFIG_XEN_DOM0LESS`, vGICv3 보드, guest IPA·IRQ overlay를 적용한다. 두 AP 앱 모두 `.bin`은 Xen 부팅용, `.elf/.map/.dts/.config`는 검증용으로 배포한다. [게스트 보드](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/boards/xen/xenvm) · [DomU 앱](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr_hsoc_src/apps/xen_rt) · [DomU 레시피](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-kernel/zephyr-apollo-domu/zephyr-apollo-domu.bb) |
| DomD · Linux | `primary_compute/linux`와 `linux-yocto-rt` 6.18.5를 재사용한다. `apollo-domd`가 Linux 컴포넌트의 `apollo_xen_domd_defconfig`를 선택하고 BSP 레시피의 `do_kernel_configme`가 적용한다. | 커널 `Image`와 같은 빌드의 모듈을 `apollo-xen-domd-initramfs`의 `cpio.gz`와 짝지어 Xen에 제공한다. [QVP defconfig](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-kernel/linux/linux-yocto-apollo-qvp.inc) · [설정 적용·체크섬](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-kernel/linux/linux-yocto-apollo-common.inc) |
| DomD · VirtIO BE | Poky **target** `qemu_9.2.0.bb`가 upstream `qemu-9.2.0.tar.xz`와 레시피 패치를 사용한다. `hw/arm/xen-pvh.c`·`hw/xen/xen-pvh-common.c`가 Xen IOREQ와 Arm MMIO 배치를, `hw/virtio` 및 장치별 소스가 BE를 제공한다. | AArch64 `/usr/bin/qemu-system-aarch64`가 **DomD 안에서** DomU용 `xenpvh` 장치 모델을 실행한다. [Poky QEMU 레시피](../../layers/poky/meta/recipes-devtools/qemu/qemu_9.2.0.bb) · [Arm 장치 모델](https://github.com/qemu/qemu/blob/v9.2.0/hw/arm/xen-pvh.c) |
| QVP 호스트 · 선행 펌웨어 | `hsoc-stack/tools/{qbox-platform,qbox,qemu}`는 `qbox-apollo-qvp-native`·`qbox-libqemu-native`에 들어간다. `trusted-firmware-m`(RSE), `scp-firmware`, SI 펌웨어, `trusted-firmware-a` 및 BL33 `u-boot`는 `firmware-apollo-qvp` 경로로 조립한다. | 호스트의 `platforms-vp`가 Saturn-V Lua, flash·OTP·SI 입력과 WIC를 연다. SI CL1의 `zephyr-demos-cl1.bin`은 펌웨어 입력이고 두 AP Zephyr 바이너리는 Xen의 부팅 모듈이다. [QBox provider](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-devtools/qbox/qbox-apollo-qvp-native.bb) · [펌웨어 조립](../../arm-zena-css/yocto/meta-zena-css-bsp/recipes-bsp/images/firmware-fvp-rd-aspen.bb) |

**Xen 서브모듈과 패치.** 루트가 `hsoc-stack/components/primary_compute/xen`을 제품 패치 9개를 포함한 `cometzero/xen`의 커밋에 고정한다. 새 checkout에서 `scripts/setup/bootstrap_project.sh`는 서브모듈을 초기화한 뒤 `prepare_xen_source.sh`를 실행한다. 스크립트는 패치 9개의 적용 여부를 확인하고 누락된 변경을 적용한다. 4개는 ncurses·pygrub·libxl 빌드에, 3개는 Apollo PIO 위임·SILO 장치 모델·stale IOREQ 회수에 필요하다. `vpl011-prefix` 패치는 입력이 선택된 도메인의 가상 PL011 출력에도 DomID를 붙인다. `scmversion` 패치는 Xen이 서브모듈의 `.git` 파일을 인식하게 해 부팅 콘솔에 커밋 ID를 남긴다. 공식 릴리스 checkout에 직접 적용하면 패치는 작업 트리 변경으로 남는다. 패치가 모두 적용되어 있으면 재실행해도 같은 결과이고 충돌하면 작업 트리와 인덱스를 보존한다. 다른 checkout은 `scripts/setup/prepare_xen_source.sh /absolute/path/to/xen`으로 준비하고 전용 `conf/local.conf`에 `HSOC_APOLLO_XEN_SRC = "/absolute/path/to/xen"`을 지정한다. [서브모듈 등록](../../.gitmodules) · [패치 적용 순서](../../scripts/setup/prepare_xen_source.sh)

**BitBake 컴파일 경로.** `apollo-qvp`의 `apollo-xen` 프로필에서 두 레시피의 `EXTERNALSRC`는 위 checkout이고 `B`는 각각의 `${WORKDIR}/build`다. 하이퍼바이저는 `${S}/xen`을 직접 컴파일하며 설정·오브젝트·EFI를 `${B}/xen`에 쓴다. `xen-tools`는 in-tree Makefile을 사용한다. `do_unpack`이 같은 checkout의 추적 파일, 미커밋 수정 및 무시되지 않은 새 파일을 도구 전용 `B`로 내보낸다. 파일을 삭제하면 다음 빌드의 사본에서도 빠진다. 도구의 OpenEmbedded Makefile 보정과 configure·compile·install은 이 디렉터리에서 실행한다. DomC overlay는 같은 서브모듈의 `xen/include/public/xsm/silo.h`에서 장치 모델 ABI를 읽는다. [하이퍼바이저 레시피](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/dynamic-layers/meta-virtualization/recipes-extended/xen/xen-apollo-hypervisor.inc) · [도구 레시피](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/dynamic-layers/meta-virtualization/recipes-extended/xen/xen-apollo-tools.inc)

**DomC 관리 소스.** `entry.S`가 Xen이 넘긴 FDT 포인터를 보존한다. `boot.c`가 메모리·가상 콘솔을 찾고 `recovery.c`가 initrd에 있는 다섯 파일의 SHA-256과 manifest의 P-256 서명을 확인한다. `inventory.c`는 Xen에서 실제 DomID, 세대별 `unique_id`, vCPU hard affinity, CPU pool과 실행 시간을 조회한다. `store_ring.c`·`store_tree.c`·`store_policy.c`는 peer별 XenStore 연결·트랜잭션·접근권한을 처리한다. `device_model.c`는 DomD/DomU 쌍을 Xen SILO에 등록한다. `monitor.c`가 플랫폼 관리자용 직렬 콘솔을 담당한다. [DomC 소스](../../hsoc-stack/components/primary_compute/zephyr_hsoc_dom0/src) · [Xen SILO 패치](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/dynamic-layers/meta-virtualization/recipes-extended/xen/files/0002-apollo-device-model-silo-ioreq.patch)

## 6. Yocto 빌드 구성

### 6.1. 전용 프로필과 레이어

**초기 구성은 `MACHINE=apollo-qvp` 하나, 전용 빌드 디렉터리 `build-apollo-qvp-xen/` 하나, AP Zephyr 레시피 두 개다.** 코어 배정은 Xen host DT가 결정한다. 현재 Walnascar(Poky 5.2.4)의 QVP 템플릿과 `bblayers.conf.sample`에는 이미 `meta-hsoc-bsp`, `meta-hsoc-auto-solutions`, `meta-virtualization`, `meta-zephyr-core`와 Arm 참조 레이어가 들어 있다. 제품 레이어의 `conf/templates/apollo-qvp-xen`으로 Xen·도구·DomC를 빌드한다. 전체 디스크용 `apollo-qvp-xen-image.bb`는 같은 빌드의 Xen host DT와 U-Boot EFI 진입점을 사용한다. [Xen 전용 템플릿](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/templates/apollo-qvp-xen/local.conf.sample) · [머신 정의](../../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/apollo-qvp.conf)

전용 템플릿에서 확인할 선택값은 아래와 같다. 기존 QVP와 같은 레이어 목록, SI 선택과 펌웨어 라이선스 설정을 사용하고, `EXTRA_IMAGE_FEATURES`에서 `baremetal`, `demos`, 참조 `virtualization`·`domu`를 제외한다. `DISTRO_FEATURES`의 `xen`은 target QEMU의 Xen/FDT 옵션을, `zephyr`는 SI CL1의 `zephyr-demos-cl1` 선택을 활성화한다. 참조의 **이미지** 기능 `virtualization`은 `domu-package`, `xen-tools`, `xl` 기반 Linux Dom0 통합까지 설치한다. [QEMU Xen 설정](../../layers/meta-virtualization/conf/distro/include/meta-virt-xen.inc) · [참조 이미지 패키지](../../sw-ref-stack/yocto/meta-arm-auto-solutions/classes/arm_auto_solutions_image_features.bbclass) · [SI CL1 선택](../../arm-zena-css/yocto/meta-zena-css-safety-island/conf/machine/include/fvp/fvp-rd-aspen-extras.inc)

```bitbake
MACHINE = "apollo-qvp"
DISTRO = "auto-ad-nexios"
RD_ASPEN_VARIANT = "cfg2"
PC_CPUS_COUNT_DEFAULT = "4"
LINUX_DTS = "0"
TMPDIR = "${TOPDIR}/tmp_xen"
BBMULTICONFIG = ""
DISTROOVERRIDES:append = ":apollo-xen"
DISTRO_FEATURES:append = " cassini-dev modsign xen zephyr"
EXTRA_IMAGE_FEATURES:remove = "baremetal demos virtualization domu"
QEMU_TARGETS:pn-qemu = "aarch64"
QEMU_SYSTEM:pn-xen-tools = "qemu-system-aarch64"
CASSINI_GENERIC_ARM64_FILESYSTEM = "1"
CASSINI_GENERIC_ARM64_DEFAULTTUNE = "aarch64"
PREFERRED_VERSION_xen = "4.21.0+stable%"
PREFERRED_VERSION_xen-tools = "4.21+stable%"
APOLLO_DM_VERITY = "0"
```

`APOLLO_DM_VERITY=0`은 initramfs로 기동하는 첫 QVP 프로필의 선택이다. 이 값만 바꾸면 distro는 여전히 A/B용 `apollo-qvp-auto-ad-nexios-ab-plain.wks.in`을 고른다. 최상위 이미지에서 `WKS_FILE:apollo-qvp:auto-ad-nexios`를 전용 WKS로 덮어쓰고, `bitbake -e`로 결과를 확인한다. AP Zephyr가 SI와 양립할 수 없는 별도 SDK·Zephyr 버전을 요구할 때만 해당 빌드를 multiconfig로 분리한다. 이때 별도 `TMPDIR`와 `[mcdepends]`로 생산자의 배포 태스크와 파일을 명시한다. 기존 `mc:domu`는 Linux 게스트용이다. [distro의 WKS 선택](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/distro/auto-ad-nexios.conf) · [기존 Linux DomU 구성](../../sw-ref-stack/yocto/meta-arm-auto-solutions/conf/multiconfig/domu.conf) · [Yocto multiconfig 의존성](https://docs.yoctoproject.org/5.2.4/dev-manual/multiconfig.html)

**확인한 메타데이터(2026-11-20).** 활성 `build/conf`를 복사한 임시 빌드 디렉터리에서 Xen 기능과 두 버전 선택을 적용하고 기존 다섯 target에 `bitbake -e`를 실행했다. `xen`과 `xen-tools`는 위의 동일 커밋, `qemu`는 9.2.0에 `xen`·`fdt`, `virtual/kernel`은 `linux-yocto-rt 6.18.5+git`에 `apollo_qvp_defconfig`, `firmware-apollo-qvp`는 `zephyr-demos-cl1`과 4코어 DTB를 선택했다. `QEMU_TARGETS:pn-qemu="aarch64"`를 따로 적용한 조회에서는 `--target-list=aarch64-linux-user,aarch64-softmmu`로 좁혀졌다. 확인 범위는 기존 레시피의 변수 확장까지다.

### 6.2. 레시피별 구현

1. **Xen.** 전용 [apollo-qvp-xen.cfg](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/dynamic-layers/meta-virtualization/recipes-extended/xen/files/apollo-qvp-xen.cfg)를 `xen` 레시피가 읽는다. `do_configure` 뒤 `${B}/xen/.config`에서 `CONFIG_ARM_EFI`, `CONFIG_GICV3`, `CONFIG_DOM0LESS_BOOT`, `CONFIG_BOOT_TIME_CPUPOOLS`, `CONFIG_GRANT_TABLE`, `CONFIG_IOREQ_SERVER`와 가상 콘솔용 `CONFIG_SBSA_VUART_CONSOLE`를 확인한다. Apollo가 사용하는 XSM SILO의 장치 모델 권한은 제품 패치에서 제한한다. 초기 PIO 위임과 재생성 후 위임은 호스트 DT의 `xen,managed-pio-devices`로 제한하고, IOMMU/DMA 장치는 별도 검증 대상으로 둔다. [Xen Kconfig](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/common/Kconfig) · [정책 배포 규칙](../../layers/meta-virtualization/recipes-extended/xen/xen-tools.inc)
2. **AP Zephyr.** `zephyr-apollo-domc.bb`는 `EXTERNALSRC`를 `zephyr_hsoc_dom0`, `ZEPHYR_BASE`를 공유 RTOS, `B`를 레시피 작업 디렉터리로 설정한다. `zephyr-sdk-native`의 `aarch64-zephyr-elf`로 `xenvm//gicv3`를 빌드한다. `MULTIMACH_TARGET_SYS`는 별도의 경로 이름을 사용한다. 앱·공유 RTOS·Xen 공개 헤더 변경을 태스크 해시에 반영하고 `.bin/.elf/.map/.dts/.config`를 배포한다. 실시간 DomU는 독립 레시피로 빌드하고 QVP PIO가 없는 환경용 `zephyr-apollo-domu-timer.bin`도 배포한다. [DomC 빌드 설정](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-kernel/zephyr-apollo-domc/zephyr-apollo-domc.bb) · [Zephyr SDK 클래스](../../layers/meta-zephyr/meta-zephyr-core/recipes-kernel/zephyr-kernel/zephyr-toolchain-zephyr.inc)
3. **DomD initramfs.** `nexios-gem5-initramfs.bb`의 `core-image`·명시적 `PACKAGE_INSTALL`·`IMAGE_FSTYPES="cpio.gz"` 패턴을 사용한다. BusyBox, 실행 가능한 `/init`을 제공할 소형 패키지, `qemu-system-aarch64`와 필요한 Xen 공유 라이브러리를 넣는다. 이미지 manifest와 ELF `DT_NEEDED`를 대조해 `libxenctrl`, `libxendevicemodel`, `libxenforeignmemory`, `libxengnttab`, `libxenevtchn`, `libxenstore`의 실제 패키지를 확인한다. 기존 QVP 커널의 최종 `.config`에서 `XEN_DEV_EVTCHN=y`, `XEN_PRIVCMD=y`, `XEN_GNTDEV=m`, `SERIAL_AMBA_PL011_CONSOLE=y`를 확인했다. `kernel-module-xen-gntdev`와 일치하는 커널을 묶고 `/init`은 devtmpfs·proc·sysfs 마운트, 모듈 적재, XenStore 연결 후 BE의 준비 상태를 DomC에 통보한다. 초기 Linux 콘솔은 도메인 DT의 `vpl011`과 `console=ttyAMA0 rdinit=/init`로 구성한다. [DomD initramfs 레시피](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/images/apollo-xen-domd-initramfs.bb) · [DomD 서비스](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/apollo-xen-domd/files) · [QEMU Xen 의존성](../../layers/poky/meta/recipes-devtools/qemu/qemu.inc) · [Xen의 DomU 콘솔 예](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/docs/features/dom0less.pandoc)
4. **DT와 펌웨어.** BSP에 `apollo-xen-dt` 레시피를 두고 Poky `devicetree.bbclass`로 Xen host DTB와 DomD·DomU partial DTB를 배포한다. 현재 배포된 4코어 DTB 루트에는 `__symbols__`가 없다. `&cpu0` 등의 label을 참조할 수 있도록 `apollo-qvp-saturn-v-4cpus.dts`를 같은 소스 빌드에 include하고 `/chosen`·장치 소유권을 추가한다. 임시 DTS를 이 방식으로 컴파일해 `&cpu0`부터 `&cpu3`까지의 phandle이 3절의 네 CPU `reg`로 해석됨을 확인했다. 프로필에서 기존 `apollo-qvp-auto-ad-nexios.cfg`를 Xen용 U-Boot fragment로 교체하고 서로 겹치지 않는 로드 주소를 정한다. 해당 bootcmd가 ESP의 host DTB를 먼저 읽고 Xen EFI를 마지막에 읽어 `bootefi ${loadaddr} ${fdt_addr_r}`로 실행한다. U-Boot를 BL33으로 넣은 TF-A FIP와 `firmware-apollo-qvp` flash도 같은 빌드에서 배포한다. [Poky DT 빌드 클래스](../../layers/poky/meta/classes-recipe/devicetree.bbclass) · [Xen 부팅용 U-Boot](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-bsp/u-boot/files/apollo-qvp-xen.cfg) · [호스트·게스트 DT](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-bsp/apollo-xen-dt/files) · [U-Boot EFI 인자와 파일 경로](../../hsoc-stack/components/primary_compute/u-boot/doc/usage/cmd/bootefi.rst)

### 6.3. 이미지 조립과 확인

아래 화살표는 빌드 산출물의 소비 방향이다. `apollo-qvp-xen-image`를 한 번 요청하면 ESP 디스크와 대응하는 full-system QBox 입력이 모두 배포되어야 한다.

```text
xen-tools:do_populate_sysroot ──→ target qemu → apollo-xen-domd-initramfs:do_image_complete
xen-tools:do_populate_sysroot + do_deploy ──→ xen:do_deploy
zephyr-sdk-native + 기존 Zephyr + zephyr_hsoc_dom0 + Xen 공개 헤더 → zephyr-apollo-domc:do_deploy
zephyr-sdk-native + Zephyr + RT 앱  ──→ zephyr-apollo-domu:do_deploy
virtual/kernel:do_deploy + apollo-xen-dt:do_deploy + 위 부팅 산출물 ──→ do_image_wic
DomD Image·initramfs + DomU .bin + partial DT → apollo-xen-recovery:do_deploy → do_image_wic
U-Boot(BL33) → TF-A FIP ──┐
RSE·SCP·SI 펌웨어 ─────────┴─→ firmware-apollo-qvp:do_deploy → flash·OTP·SI 입력
qbox-libqemu-native → qbox-apollo-qvp-native:do_populate_sysroot → do_write_qboxboot_conf
```

- **WIC/ESP.** 최상위 `apollo-qvp-xen-image.bb`는 `core-image`에 `IMAGE_FSTYPES="wic"`를 지정한다. 전용 WKS는 GPT의 FAT ESP(파티션 1)에 `bootimg-partition`을 사용한다. 이 플러그인의 입력은 `IMAGE_BOOT_FILES`다. 최상위 이미지의 `do_image_wic[depends]`에 `xen:do_deploy`, `virtual/kernel:do_deploy`, 두 AP Zephyr의 `do_deploy`, `apollo-xen-dt:do_deploy`, `apollo-xen-domd-initramfs:do_image_complete`, 복구 묶음의 `apollo-xen-recovery:do_deploy`를 명시한다. 예를 들어 `xen-apollo-qvp.efi;EFI/XEN/xen.efi`와 `devicetree/apollo-xen-host.dtb;EFI/XEN/host.dtb`를 설치한다. 같은 `EFI/XEN/`에 `domc.bin`, `recovery.cpio`, `domd.Image`, `domd.cpio.gz`, `domu.bin`, `domd.dtb`, `domu.dtb`를 둔다. Host DT의 `xen,uefi-binary`에는 EFI 실행 파일 기준의 정확한 파일명을 넣는다. [WIC 복사 규칙](../../layers/poky/scripts/lib/wic/plugins/source/bootimg-partition.py) · [Xen EFI 모듈 로더](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/arch/arm/efi/efi-boot.h)
- **QBox.** 최상위 target이 `firmware-apollo-qvp:do_deploy`를 의존하도록 하고 `qboxboot` 클래스에 `rootfs_wic`, `dtb`, `ap_flash`, RSE·SI 입력과 `QBOX_APOLLO_NUM_CPUS=4`를 연결한다. `.qboxconf`의 `dtb`와 ESP의 `host.dtb`는 같은 배포 파일에서 복사한다. U-Boot가 EFI에 넘기는 실제 DT도 부팅 로그에서 확인한다. [현행 QBox 입력](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/images/include/nexios-apollo-qboxboot.inc) · [qboxboot 클래스](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/classes/qboxboot.bbclass)
- **VM 재기동용 사본.** `apollo-xen-recovery` 레시피는 같은 빌드의 DomD 커널·initramfs, DomU 바이너리, 두 partial DT의 해시를 담은 P-256 서명 manifest와 함께 `recovery.cpio`로 배포한다. Xen host DT에서 이를 DomC의 `multiboot,ramdisk`로 지정한다. DomC에는 부팅 시 전달받은 guest FDT에서 `/chosen/linux,initrd-start`·`linux,initrd-end`를 읽어 범위를 보존하고 내용을 검증하는 코드를 두었다. 복구용 RAM 용량과 DomD 정지 중 읽기·재생성을 3단계에서 검증한다. 제품용 부팅 검증 범위에는 ESP의 host DT와 모든 초기 모듈도 포함한다. [Xen의 게스트 initrd 전달](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/arch/arm/domain_build.c)

### 게스트별 BitBake multiconfig

`--xen`에서 `BBMULTICONFIG`는 `apollo-domc`, `apollo-domd`, `apollo-domu`를 활성화한다. 세 구성은 같은 QVP 보드와 공유 다운로드·sstate를 사용하며, 각 구성의 `TMPDIR`와 `deploy/images/apollo-qvp/`는 독립적이다. 개발 시 아래 명령으로 게스트 하나만 빌드할 수 있다.

```bash
./yocto_build.sh --xen mc:apollo-domc:zephyr-apollo-domc
./yocto_build.sh --xen mc:apollo-domd:apollo-xen-domd-initramfs
./yocto_build.sh --xen mc:apollo-domu:zephyr-apollo-domu
```

| 구성 | 설정 소유 위치 | 게스트 배포물 |
|---|---|---|
| DomC | [Zephyr 앱](../../hsoc-stack/components/primary_compute/zephyr_hsoc_dom0)의 `prj.conf`와 `app.overlay` | Zephyr BIN·ELF, 최종 DTS·Kconfig |
| DomD | Linux의 [전용 defconfig](../../hsoc-stack/components/primary_compute/linux/arch/arm64/configs/apollo_xen_domd_defconfig)와 [Xen passthrough DTS](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/hsoc/apollo-xen-domd.dts) | Linux Image, initramfs, partial DTB |
| DomU | [Zephyr 앱](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr_hsoc_src/apps/xen_rt)의 `prj.conf`, UART·VirtIO overlay, [Xen passthrough DTS](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr_hsoc_src/apps/xen_rt/dts/apollo-xen-domu.dts) | Zephyr BIN·ELF, 최종 DTS·Kconfig, partial DTB |

기본 게스트 작업 경로는 `build-apollo-qvp-xen/tmp_xen_guests/<multiconfig>/`다. 다른 디스크를 사용할 때는 빌드 디렉터리의 `conf/site.conf`에 `APOLLO_XEN_MC_TMPDIR`를 지정한다. [호스트 수집 레시피](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/apollo-xen-guests/apollo-xen-guests.bb)가 `mcdepends`로 세 구성을 연결하고 부팅에 쓰는 파일을 호스트 `tmp_xen/deploy/images/apollo-qvp/xen-guests/`에 모은다. EFI 이미지와 서명된 복구 번들이 이 파일들을 사용한다. CPU pool, 메모리, 모듈 이름은 [Xen host DTS](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-bsp/apollo-xen-dt/files/apollo-xen-host.dts)에서 정한다.

**전체 이미지 빌드와 부팅.** 루트에서 다음 두 명령을 사용한다. 빌드 스크립트는 전용 build 디렉터리와 템플릿을 선택하고 최초 한 번에 한해 개발용 복구 서명 키를 생성한다. 기존 키를 사용하는 경우 해당 빌드의 `conf/local.conf`에 `HSOC_APOLLO_XEN_RECOVERY_KEY`의 절대 경로를 지정한다. ESP의 `EFI/XEN/recovery.cpio`에는 게스트 이미지, manifest와 서명만 들어간다. [이미지 레시피](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/images/apollo-qvp-xen-image.bb) · [WKS](../../hsoc-stack/yocto/meta-hsoc-bsp/files/wic/apollo-qvp-xen.wks.in) · [복구 이미지](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/apollo-xen-recovery)

```bash
./yocto_build.sh --xen
./run_qbox_yocto.sh --xen --headless --copy-disks --multi-session \
  --no-persistent-rse-state --exit-after-pass --timeout 600
```

선택된 BitBake 값과 태스크 의존성은 같은 빌드 디렉터리에서 조회한다.

```bash
export TEMPLATECONF="$PWD/hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/templates/apollo-qvp-xen"
(
  source layers/openembedded-core/oe-init-build-env build-apollo-qvp-xen
  bitbake -e xen | rg '^(FILE|PV|SRCREV|EXTERNALSRC|S|B|SRC_URI|MACHINE|PC_CPUS_COUNT)='
  bitbake -e xen-tools | rg '^(FILE|PV|SRCREV|EXTERNALSRC|S|B|SRC_URI)='
  bitbake -e qemu | rg '^(PV|PACKAGECONFIG|QEMU_TARGETS)='
  bitbake -e apollo-qvp-xen-image | rg '^(WKS_FILE|IMAGE_BOOT_FILES|QBOX_PROVIDER)='
  bitbake -g apollo-qvp-xen-image
)
```

**배포물 인수 기준.** `build-apollo-qvp-xen/tmp_xen/deploy/images/apollo-qvp/`에서 `wic ls <image>.wic:1/EFI/XEN/`로 내부 파일을 열거하고 꺼낸 파일의 SHA-256을 생산 레시피 산출물과 대조한다. Xen EFI는 Arm64 Image와 PE/COFF 헤더를 한 파일에 담는다. `file`의 Arm64 판정에 이어 PE 헤더의 machine `0xaa64`와 subsystem `10`(EFI application)을 검사하고, `readelf -h`로 두 Zephyr ELF의 기계 유형·진입 주소를 읽는다. Xen이 읽는 raw `.bin`과 Linux `Image`에서는 Arm64 Image header를 직접 확인한다. DomD initramfs를 `gzip -dc`로 풀고 `cpio -it`로 `/init`·QEMU·공유 라이브러리·커널 모듈을 확인한다. `fdtget`으로 host DT의 세 도메인·CPU pool·모듈명과 guest partial DT의 UART·가상 MMIO·IRQ를 검사하고 Zephyr의 최종 `zephyr.dts`와 대조한다. 런타임에서는 DomD 안에서 `qemu-system-aarch64 -machine help`의 `xenpvh`, 실제 IOREQ 연결, DomU의 완료 IRQ까지 확인한다. [Yocto WIC 도구](https://docs.yoctoproject.org/5.2.4/dev-manual/wic.html) · [저장소 빌드 진입점](../../yocto_build.sh)

### 6.4. 첫 번째 빌드와 단일 DomC 부팅

2026-11-21에 `apollo-qvp-xen` 프로필로 빌드했다. 재현 입력과 로그는 `build/qbox-apollo-qvp/xen-externalsrc-dom0-20261120T150921Z/`에 보존했다.

| 검증 대상 | 결과와 근거 |
|---|---|
| Yocto 빌드·배포 | **PASS.** `xen xen-tools zephyr-apollo-domc`의 `-c deploy`가 완료됐다. Xen의 raw Image와 EFI는 동일한 1,048,592바이트이며 AArch64 PE32+ EFI application 헤더를 포함한다. DomC의 raw Image는 57,584바이트, ELF 진입 주소는 `0x400010ec`다. 여섯 DomD용 Xen 공유 라이브러리의 AArch64 ELF도 확인했다. `bitbake-deploy.log`, `artifacts.txt`. |
| 2026-11-21 당시 레시피의 로컬 Xen 소스 변경 | **PASS.** 별도 checkout에서 두 레시피의 `do_patch`를 실행한 다음 파일을 수정·추가·삭제하고 강제 옵션 없이 같은 명령을 반복했다. 각 작업 사본에 세 변경이 모두 반영됐고 Xen 패치 2개와 xen-tools 패치 3개가 각각 적용됐다. 원본의 Git index 체크섬도 일치했다. 기존 baremetal 프로필에서는 두 레시피 모두 기존 upstream Git fetch와 `${WORKDIR}/git`을 선택했다. `{xen,baremetal}-metadata.json`, `change-test-result.txt`, `change-test/{before,after}.log`. |
| Zephyr overlay와 Arm64 QEMU | **PASS.** Yocto가 기존 Zephyr 4.1.0, SDK 0.16.9, `xenvm//gicv3`, 요청 경로의 `app.overlay`를 선택했다. 배포 바이너리를 4코어 QEMU `virt`에서 기동해 Xen의 Dom0less 감지와 CPU0 단독 pool, DomC의 `domid=1 control=1 hardware=0 xenstore=1`, 62.5 MHz 카운터와 첫 heartbeat를 확인했다. 같은 DT에서 `CONTROL` 권한을 제거한 시험에서는 앱이 `role_mismatch`를 내고 준비 상태로 전환하지 않았다. `qemu-virt.log`, `qemu-virt-noncontrol.log`. |
| Apollo QVP 단일 DomC | **PASS (동기 콘솔, UART 판정).** 기존 BSP 디스크의 별도 사본에서 RSE·SCP·TF-A·U-Boot를 거쳐 `booti`로 위와 같은 Xen과 DomC를 실행했다. Xen이 AP 4코어를 올리고 CPU0을 Pool-0, CPU1–3을 Pool-1에 배치했다. DomC는 `domid=1 control=1 hardware=0 xenstore=1`, `counter_hz=125000000`, `uptime_ms=5012`를 출력했다. `apollo-smoke/attempt-sync/marker-result.json`과 해당 실행의 `qbox-primary-console.log`. |
| 패키지·DomD 준비 | **PASS.** 세 레시피의 `do_package_qa`가 완료됐다. 함께 빌드한 AArch64 target QEMU 9.2.0의 `-machine help`를 host user-mode 에뮬레이션으로 실행해 `xenpvh`를 확인했다. DomD 안에서의 장치 연결·I/O 검증은 5단계에 남는다. `bitbake-package-qa.log`, `target-qemu-machines.txt`. |

QVP 재현에는 BSP initramfs WIC의 첫 FAT 파티션 사본을 사용했다. 배포한 `xen-apollo-qvp`, `zephyr-apollo-domc.bin`, 수정한 4코어 DTB를 각각 `xen.bin`, `domc.bin`, `host.dtb`로 넣었다. U-Boot의 `auto-ad-nexios-systemd-boot.scr`에서 파일을 순서대로 PA `0x82000000`, `0x90000000`, `0x8fc00000`에 읽고 `booti 0x82000000 - 0x8fc00000`로 진입했다. Host DT의 DomC는 64 MiB, vCPU 1개, CPU0 hard affinity, `capabilities=<0x5>`, `xen,enhanced="no-xenstore"`를 사용한다. `multiboot,kernel`의 시작 주소와 길이는 DomC의 실제 적재 주소와 파일 크기로 설정한다. 이 실행의 host DT overlay는 `apollo-smoke/attempt-sync/inputs/domc.dtso`, 두 실행에 사용한 U-Boot 스크립트는 `apollo-smoke/inputs/boot.cmd`다.

QVP 콘솔의 `/chosen/xen,xen-bootargs`는 `console=dtuart dtuart=/soc/serial@1a400000 loglvl=all guest_loglvl=all sync_console`이다. 기본 비동기 콘솔 실행은 **FAIL_TIMEOUT (600초)** 이었다. Xen이 DomC 이미지를 적재한 뒤 경고 카운트다운에서 UART 출력이 끊겼고 이후 게스트 실행 상태와 IRQ 원인은 미확인이다. 동기 콘솔을 사용한 실행에서는 DomC까지 관측됐지만 이 설정은 타이밍에 영향을 준다. 두 실행 모두 Xen이 MPIDR의 멀티스레딩 표시를 경고했다. 별도 판정기는 DomC의 세 UART 메시지와 실제 ID를 대조한다. 기존 Linux용 full-system runner의 SI `RPMSG Endpoint: ATTACHED` 조건은 이 단독 도메인 시험에서 충족되지 않아 해당 runner의 전체 판정은 `passed=false`다. 두 실행의 결과와 원본 입력 8개의 해시 대조는 `apollo-smoke/summary.json`에 있다. 3도메인 구성과 최초 실행 결과는 아래에 기록했다.

### 6.5. 3도메인 부팅과 복구 시험 결과

| 시험 | 입력과 관측 | 판정 범위 |
|---|---|---|
| EFI 디스크 | 첫 WIC의 GPT ESP에서 9개 파일을 추출했다. 모두 생산 레시피의 SHA-256과 일치했고, 복구 archive의 5개 payload와 manifest의 P-256 서명을 공개키로 다시 확인했다. | 이미지 조립 **PASS**. Xen 부팅 후 실행과는 별도 시험이다. [ESP 검사 결과](../../build/qbox-apollo-qvp/xen-3domain-20261120T154609Z/first-wic-audit.json) |
| DomD 사용자 공간 ABI | 첫 `cortexa720` 이미지에서 `/init`이 SVE의 `cntb x22`에서 SIGILL로 종료됐다. 이 프로필의 Xen은 DomD에 SVE를 제공하지 않는다. `aarch64`는 이 머신의 OE tune 목록에 있고 SVE를 요구하지 않아 DomD 대상 패키지의 기준으로 선택했다. | 최초 사용자 공간 **FAIL**. 새 ABI의 실제 부팅 결과는 같은 WIC의 QVP 로그로 판정한다. [초기 진단](../../build/qbox-apollo-qvp/xen-3domain-20261120T154609Z/driver-domain/diag-a720/uart.log) · [기본 AArch64 tune](../../layers/poky/meta/conf/machine/include/arm/arch-arm64.inc) |
| VirtIO FE와 BE | 일반 Arm QEMU `virt`에서 실제 target QEMU와 DomU가 RNG 32바이트·INTID 33, read-only block 512바이트·INTID 34를 처리했다. 정해진 섹터의 CRC32는 `cc7c46e9`로 일치했다. 두 FE의 grant 회수와 DomD의 QEMU 종료 확인 후 DomU의 poweroff 요청도 완료됐다. | 이 실행의 데이터 전송과 협력 종료 **PASS**. 일반 Arm QEMU, SVE 진단용 Xen, 명령 주입용 DomC를 사용했다. [전송·종료 UART](../../build/qbox-apollo-qvp/xen-3domain-20261120T154609Z/domu/live-quiesce-poweroff/uart.log) |
| QVP 3도메인 초기 실행 | RSE·SCP·TF-A·U-Boot를 지나 Xen이 4 pCPU와 세 CPU pool을 초기화하고 세 게스트 이미지를 적재했다. 첫 MULTI 재시도에서는 Xen 경고 출력 이후 도메인 heartbeat·UART 완료 전에 제한 시간에 도달했다. | 해당 실행 **FAIL_TIMEOUT**. QVP에서의 게스트 장치·수명주기 통과 여부는 별도 결과로 기록한다. [QVP 판정](../../build/qbox-apollo-qvp/xen-3domain-20261120T154609Z/stage2-qvp/run-r2/result.json) |
| QVP의 AP RAM과 SI HIPC 주소 | Host GDB에서 AP CPU2가 `0xe0130000`의 cache line을 지우다가 동일한 AP router의 DMI mutex에서 재진입 대기하는 모습을 확인했다. AP DRAM의 해당 주소에 SI 측 HIPC 별칭이 겹쳤다. 별칭을 SI CL1 쪽에만 두고 같은 Xen·디스크로 재실행했다. | 수정 후 세 CPU pool, DomU의 UART2 INTID 364·TX/RX IRQ·8바이트 왕복과 RT heartbeat **PASS**. 이 디스크의 구 DomD `/init`은 SIGILL로 종료됐다. DomU의 첫 20 ms 주기 측정 100회에서 deadline miss 4회였다. [GDB 스레드](../../build/qbox-apollo-qvp/xen-debug-20261125/gdb-r5.log) · [수정 후 QVP UART](../../build/qbox-apollo-qvp/xen-debug-20261125/qvp-r6/qbox-primary-console.log) |
| Zephyr 제어 도메인의 VM 재생성 | 일반 Arm QEMU에서 `reboot domu UNIQUE`와 별도 `stop domu UNIQUE`·`start domu`를 각각 실행했다. 기존 DomU가 종료되고 64 MiB·CPU3으로 새 게스트가 생성돼 XenStore에 첫 측정 창을 기록했다. DomD의 unique ID는 유지됐다. | 두 시험에서 게스트 **재생성 PASS**. 이 시험의 Xen은 전용 IOREQ 위임 op를 갖지 않아 새 게스트의 VirtIO 재연결은 측정하지 않았다. [단독 재부팅](../../build/qbox-apollo-qvp/xen-3domain-20261120T154609Z/domc-lifecycle/stock-reboot-domu-r6/uart.log) · [분리한 정지·시작](../../build/qbox-apollo-qvp/xen-3domain-20261120T154609Z/domc-lifecycle/stock-stop-start-domu/uart.log) |
| DomU 재부팅 뒤 데이터 전송 | Apollo의 IOREQ 위임 패치를 적용한 일반 Arm QEMU에서 U3의 FE 2개와 BE가 세대 1을 종료했다. DomC가 서명된 U4 이미지를 복원했고 기존 DomD가 U4와 세대 2로 연결됐다. 새 U4가 RNG 32바이트와 참조 블록 512바이트를 읽었고 각 vIRQ가 증가했다. U4는 PV 콘솔로 출력하고 XenStore에 `window=1 rng=1 block=1 pv_dropped=0`을 게시했다. | **PASS**, SVE 진단용 Xen·DomD, 가상 MMIO·grant·IRQ·CRC 범위. [재부팅 UART](../../build/qbox-apollo-qvp/xen-3domain-20261120T154609Z/domc-lifecycle/adaptive/scoped-reboot-domu-r2/uart.log) · [세대 2 대조 결과](../../build/qbox-apollo-qvp/xen-3domain-20261120T154609Z/domu/pv-console/gen2-io-result.json) |
| 플랫폼 모니터 | Linux 백엔드의 XenStore heartbeat가 12에서 14로 증가한 뒤 해당 프로세스를 일시정지했다. DomC는 마지막 진척 이후 15,013 ms에 경고했다. 재개하자 같은 DomD `unique`에서 새 heartbeat와 복구를 기록했다. | **PASS**, 일반 Arm QEMU의 Linux 백엔드와 계측용 PID1. 15초는 데모의 경고 기준이며 시스템 안전 요구의 허용 시간은 별도 산정한다. [실행과 XenStore 값](../../build/qbox-apollo-qvp/xen-domd-generic-20261125/verify-heartbeat/uart.log) |
| Apollo QVP에서 UART와 VirtIO 동시 동작 | 실제 Linux DomD의 UART3는 IPA `0x34010000`, Linux IRQ 14에서 카운터가 0→2로 증가하며 16바이트를 돌려받았다. CPU3의 UART2 8바이트 왕복과 RNG 32바이트·참조 블록 512바이트의 vIRQ·CRC도 같은 실행에서 확인했다. Xen `q`의 권한표에는 DomD `301d0–301df`/IRQ 365, DomU `301c0–301cf`/IRQ 364만 있었다. 숫자는 4 KiB machine frame 번호다. | **기능 PASS**, 수정한 QVP에서 이전 `cortexa720` 사용자 공간을 실행하려고 DomD에만 SVE 128비트를 제공한 진단 이미지. 호스트 빌드와 동시 실행한 첫 36개 창·3,600개 샘플에서 deadline miss 775회, 최대 지터 약 812 ms를 기록했다. [측정값](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/qvp-scoped-sve-r1/cold-evidence.json) · [권한표와 종료 판정](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/qvp-scoped-sve-r1/lifecycle.json) |
| Apollo QVP에서 물리 IRQ를 보유한 DomU의 첫 stop | 첫 종료에서 FE 2개·BE 1개의 quiesce와 Xen poweroff reason 0까지 확인했다. 아직 `is_dying`이 되기 전 물리 IRQ unbind 요청이 `-EBUSY`로 거절됐다. | 해당 실행 **FAIL**. Xen의 `gic_remove_irq_from_guest()`는 DYING 상태에서 IRQ 소유권을 해제한다. 게스트의 직접 IRQ를 끄고 도메인 파괴 시 Xen에 IRQ 반환을 맡기는 경로로 재시험한다. [QVP 원문](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/qvp-scoped-sve-r1/qvp/qbox-primary-console.log) · [Xen GIC 구현](../../hsoc-stack/components/primary_compute/xen/xen/arch/arm/gic.c) |
| 정규 AArch64 3도메인 이미지 | 전용 프로필에서 Xen의 SVE를 끄고 기본 AArch64 ABI로 initramfs 전체를 다시 빌드했다. 첫 재빌드(R2)에서 6,050개 태스크가 성공했다. 같은 배포 디스크로 U-Boot → Xen → 세 도메인을 기동하고 UART2·UART3와 두 VirtIO 장치의 완료 IRQ·데이터를 확인했다. | **빌드·부팅·I/O PASS.** 125 MHz 카운터, 20 ms 주기, 700개 샘플 중 deadline miss 14회, 최대 지터 101,949,288 ns였다. [이미지 검사](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/esp-r2.json) · [QVP 결과](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/cold-r2/result.json) |
| IRQ 반환·게스트 모니터 반영 이미지 | DomC의 서명 검증·IRQ 재배정, DomU의 UART 종료·PV 콘솔, DomD의 종료 helper·heartbeat를 포함한 R3 빌드도 6,050개 태스크가 성공했다. WIC의 ESP 9개 파일을 deploy 결과와 대조했고 복구 묶음 내 5개 payload와 서명을 검증했다. | **빌드·부팅·I/O PASS.** 20 ms 주기의 700샘플 중 deadline miss 14회, 창별 p99의 최댓값 61,543,792 ns, 최대 지터 165,490,968 ns를 관측했다. [정규 QVP 부팅](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/cold-r3/result.json) · [BitBake 로그](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/bitbake-xen-image-r3.log) · [디스크·서명 판정](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/esp-r3.json) |
| 같은 QVP에서 게스트 단독 재생성 | DomC는 DomU stop/start **3→4**, DomD stop/start **2→5**, DomU reboot **4→6**, DomD reboot **5→7**을 수행했다. 네 번 모두 다른 역할의 `unique`를 보존하고 이전 식별자로 재전송한 명령을 거절했다. 새 도메인의 hard/effective pCPU, online 상태, RNG·블록 데이터와 vIRQ를 매번 확인했다. UART2(INTID 364)·UART3(INTID 365)는 각각 새 소유자에서 동작했다. | **VM stop/start/reboot PASS.** VirtIO 세대는 1→5였다. DomU의 UART 종료 로그가 두 번 모두 `ier=0x0 mcr=0xb lsr=0x60`였고, 새 DomU 두 개의 PV 콘솔 손실 카운터가 0이었다. [수명주기 판정](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/production-lifecycle/lifecycle.json) · [UART 원문](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/production-lifecycle/qvp/qbox-primary-console.log) |
| 같은 프로세스에서 전체 플랫폼 재부팅 | DomC의 `platform-reboot` 후 RSE TF-M BL1, SI CL0의 SCP, SI CL1 Zephyr, TF-A BL31, U-Boot가 모두 두 번째로 실행됐다. Xen에 새 `unique`를 가진 세 도메인이 나타났고 양 UART와 두 VirtIO 전송이 다시 완료됐다. | **플랫폼 reset PASS.** [펌웨어별 로그 위치](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/production-lifecycle/platform-reset-chain.json) · [재기동 후 게스트 판정](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/production-lifecycle/lifecycle.json) |

`--xen` 실행의 `result.json`은 `xen_boot`에 3개 실제 DomID·vCPU 마스크, 두 UART와 두 VirtIO 장치 결과를 기록한다. DomD의 XenStore self-ID와 DomC가 관측한 도메인 ID를 맞추고, backend 세대와 FE attach 세대, 실제 IRQ·used-ring·데이터를 대조한다. [판정 코드](../../scripts/run/qbox_validation/xen.py)

최초 부팅에서 Xen이 게스트에 부여한 물리 IRQ 권한은 DomD 365, DomU 364였다. 재생성 때는 권한이 있는 DomC가 `XEN_DOMCTL_bind_pt_irq`를 호출한다. Arm의 이 경로는 게스트에 IRQ를 직접 라우팅하고 게스트 `irq_caps`에는 항목을 추가하지 않는다. 따라서 재생성 후에는 두 게스트의 빈 IRQ 권한표, 지정한 한 UART만 포함한 MMIO 범위, DomC의 성공한 바인드와 새 게스트의 IRQ·데이터를 함께 확인했다. [Xen Arm domctl](../../hsoc-stack/components/primary_compute/xen/xen/arch/arm/domctl.c) · [부팅 전후 권한표](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/production-lifecycle/lifecycle.json)

통합 과정에서 진단용 QVP 두 실행은 AP UART가 열리기 전에 멈췄다. 한 실행에서는 SI CL0 모델의 SystemC 예외, 다른 실행에서는 SCP의 TPS6594 초기화 timeout과 RSE의 SCMI 대기 실패를 기록했다. 정규 R3 부팅과 플랫폼 재기동은 같은 초기화를 통과했다. R3 BitBake 경고 1건은 불완전했던 native QBox 설치를 복구하면서 `do_install`을 강제 재실행한 이력이다. QBox의 HIPC 주소 수정 후 baremetal Linux↔SI CL1 RPMsg ping 3회는 성공했다. 정적 SoC layout 시험에서는 변경 전후 모두 기존 8건이 실패했다. [SI CL0 진단](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/qvp-scoped-sve-r3/qvp/qbox-safety-island-cl0.log) · [baremetal RPMsg](../../build/qbox-apollo-qvp/xen-debug-20261125/baremetal-r1/hipc-ssh.log) · [기존 검사](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/pytest-layout-baseline.log) · [수정 후 검사](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/pytest-layout-final.log)

**서브모듈 직접 빌드 검증(2026-11-26).** 공식 릴리스에 적용한 기존 패치 7개의 변경 파일 16개를 이전 Yocto 패치 결과와 대조했다. 파일 내용과 실행 비트가 모두 일치했다. 서브모듈의 `.git` 파일을 인식하는 `scmversion` 패치를 더한 뒤, 같은 호스트에서 독립 checkout과 서브모듈로 빌드한 Xen EFI의 SHA-256은 모두 `8c6963804b1dcb9f1b9ea901abd641426c7b1012417807a0f6c9cd4393122af3`였다. 별도 checkout의 Arm 소스에서 바꾼 문자열은 강제 옵션 없이 다음 빌드의 Xen 바이너리에 나타났다. 같은 시험에서 `xen-tools`의 전용 작업 디렉터리에도 추적 파일 수정, 새 파일 추가, 파일 삭제가 반영됐다. [서브모듈 버전 패치](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/dynamic-layers/meta-virtualization/recipes-extended/xen/files/0004-scmversion-recognize-gitfiles.patch) · [편집 반영 시험](../../build/qbox-apollo-qvp/xen-direct-20261126T130425Z-C3M0/edit-probe/result.txt)

최종 WIC의 BitBake 태스크 6,047개가 성공했고 ESP의 9개 파일은 각각 배포 원본과 SHA-256이 일치했다. 경고 1건은 기존 `qbox-apollo-qvp-native:do_install`의 강제 실행 이력이다. 첫 콜드 부팅 검증은 블록 완료 행의 CRC가 출력되기 전에 QVP를 종료해 `FAIL`을 기록했다. 검증기가 512바이트 블록의 CRC까지 기다리도록 수정한 뒤 같은 WIC에서 3도메인의 CPU 배치, UART2·3, VirtIO RNG·블록, DomD·DomU 각각의 stop/start·reboot 및 플랫폼 reset 후 복구가 모두 통과했다. 이 콜드 부팅에서 CPU3의 20 ms 주기 태스크는 700회 중 70회 마감을 넘겼다. [ESP 대조](../../build/qbox-apollo-qvp/xen-direct-20261126T130425Z-C3M0/esp.json) · [첫 실행의 CRC 누락](../../build/qbox-apollo-qvp/xen-direct-20261126T130425Z-C3M0/cold-incomplete-crc/result.json) · [최종 콜드 부팅](../../build/qbox-apollo-qvp/xen-direct-20261126T130425Z-C3M0/cold/result.json) · [VM·플랫폼 재기동](../../build/qbox-apollo-qvp/xen-direct-20261126T130425Z-C3M0/lifecycle/lifecycle.json)

### 6.6. 제어 콘솔에서 VM 운용

`./run_qbox_yocto.sh --xen`을 실행하면 tmux의 `xen` 탭이 열린다. `primary_compute | AP UART (DomD)`에는 Linux 도메인 출력만 표시한다. 펌웨어부터 시작하는 전체 직렬 기록은 실행 디렉터리의 `qbox-primary-console.log`에 보존한다. RSE·Safety Island·보안 콘솔과 플랫폼 로그는 `qbox` 탭에서 확인한다.

| pane | 입력 예 | 응답 |
|---|---|---|
| `primary_compute \| AP UART (DomD)` | `uname -sr` | BusyBox ash 개발용 root 셸. `uname -sr`, `cd`, 파이프와 리다이렉션을 사용할 수 있다. |
| `xen` | `h` | Xen 디버그 키 목록 |
| `domc` | `status` | Zephyr 셸에서 도메인과 vCPU 상태, 현재 인스턴스 식별자를 조회한다. |
| `domu` | `status` | Zephyr 셸에서 RT 게스트의 상태를 조회한다. |

Xen 디버그 키는 누르는 즉시 전달한다. 도메인 pane은 명령을 입력하고 Enter를 누르면 공유 UART에 차례로 전달한다. DomC와 DomU에서 `help`로 각 Zephyr 셸에 등록된 명령을 확인하고, `kernel version`으로 커널 버전을 조회한다. DomD에서는 `exit` 후 새 ash 세션이 열리며 VirtIO 백엔드는 계속 실행된다. 이 QVP 이미지의 로컬 Linux 콘솔은 로그인 없이 root 권한을 제공한다. `TMUX_UART_INPUT_FIFOS=0`으로 실행하면 네 pane 모두 출력만 표시한다. 부팅 시에는 Xen이 입력 소유자 전환을 확인한 뒤 해당 게스트로 보내고, DomC가 재생성한 게스트에는 현재 인스턴스를 확인한 뒤 PV 콘솔 링으로 전달한다. DomD의 UART3와 DomU의 UART2는 loopback 시험에 사용한다. 시험 결과는 해당 도메인의 pane에서 읽는다.

2026-11-30 QVP에서 네 pane의 입력과 응답을 확인했다. 부팅 시에는 Xen `h`, DomC `status`, DomD `uname`, DomU `status`를 사용했다. DomU를 DomID 4, DomD를 DomID 5로 재생성한 후에도 같은 pane에서 각 게스트의 `help` 응답을 받았다. [부팅 판정](../../build/qbox-apollo-qvp/xen-console-io-20261130T091241Z/qvp-final/result.json) · [pane별 응답](../../build/qbox-apollo-qvp/xen-console-io-20261130T091241Z/input-replies.json) · [Linux pane 캡처](../../build/qbox-apollo-qvp/xen-console-io-20261130T091241Z/linux-pane.log)

셸 이미지의 QVP 실행에서 DomD의 BusyBox ash가 디렉터리와 변수를 명령 사이에 유지하고 파이프와 제어 터미널을 사용하는지 확인했다. DomC·DomU에서는 기본 `kernel version`과 Apollo `status`를 각각 실행했다. DomU와 DomD를 차례로 재생성한 후에도 같은 pane에서 실제 게스트 프롬프트와 명령 응답을 확인했다. [셸 검증 기록](../../build/qbox-apollo-qvp/xen-domain-shells-20261130T105034Z/shell-checks.log) · [DomD 입력 중 로그·Ctrl-C·셸 재시작](../../build/qbox-apollo-qvp/xen-domain-shells-20261130T105034Z/linux-interactive.log)

`status`에서 `role`, 현재 `domid`와 64비트 `unique`, 각 vCPU의 `hard`, `effective`, `pcpu`, `online`을 읽는다. `unique`는 인스턴스마다 새로 정해지므로 명령을 실행할 때 해당 역할의 최신 십진 값을 사용한다. [콘솔 명령](../../hsoc-stack/components/primary_compute/zephyr_hsoc_dom0/src/monitor.c) · [Xen 인벤토리](../../hsoc-stack/components/primary_compute/zephyr_hsoc_dom0/src/inventory.c)

| 명령 | 운영자가 확인할 결과 |
|---|---|
| `status` | Xen이 보고한 플랫폼 CPU·메모리·도메인 상태, DomD와 DomU가 XenStore에 게시한 health, 진행 중인 관리 단계. 부팅 초기 두 번째 Linux vCPU가 online이 되기 전에는 `online_vcpus=1`이 보일 수 있다. |
| `stop domd <현재 unique>` → `start domd` | 두 FE의 grant 회수와 BE 종료를 확인한 뒤 Linux가 poweroff되고 해당 인스턴스가 사라진다. `start`는 서명된 커널·initramfs·DT로 새 DomD를 만들고 원래 CPU1/2와 UART3를 복원한다. 두 명령 사이에는 DomU의 주기와 직접 할당 UART2 진행을 확인한다. |
| `reboot domu <현재 unique>` | 해당 DomU만 협력 종료한 뒤 CPU3·UART2로 재생성한다. `status`에서 DomC·DomD의 `unique`는 유지되고 DomU의 `unique`와 장치 연결 세대가 바뀌어야 한다. 재연결 후 RNG와 블록 완료까지 확인한다. `stop`·`start`·`reboot`는 두 역할 모두에 적용된다. |
| `recover domd <현재 unique>` | Xen이 crash 상태로 보고한 DomD를 복구한다. DomC는 이전 FE의 quiesce를 확인한 뒤 새 backend에 연결한다. 미응답 동기 IOREQ가 남은 경우의 동작은 8절에 기록했다. |
| `platform-reboot` | DomC가 Xen의 플랫폼 reset을 요청한다. 전체 시스템 재기동 시험은 게스트 단독 reboot와 별도로 펌웨어 재진입부터 판정한다. |

배포한 WIC의 수명주기 전체 시험은 저장소 루트에서 실행한다. 검증기는 디스크를 전용 디렉터리에 복사하고 RSE 상태를 새로 만든다. 각 게스트의 stop/start·reboot 전후에 고유 식별자, pCPU·IRQ·MMIO 소유권, 새 I/O 세대를 대조하고 실행 디렉터리에 `lifecycle.json`을 기록한다. `--platform-reset`은 마지막에 이 QVP 전체를 재부팅한다. [검증기](../../scripts/validation/verify_apollo_xen_lifecycle.py)

```bash
python3 scripts/validation/verify_apollo_xen_lifecycle.py \
  "build/qbox-apollo-qvp/xen-lifecycle-$(date -u +%Y%m%dT%H%M%SZ)" --platform-reset
```

기본 순서(DomD 먼저)로 실행한 검증기도 통과했다. DomD stop/start 2→4, DomU stop/start 3→5, DomD reboot 4→6, DomU reboot 5→7, 마지막 전체 플랫폼 reset 순서였다. 앞선 DomU 우선 시험과 두 실행 모두 네 번의 새 `unique`, 정상 장치 재연결과 과거 `unique` 거부를 기록했다. 최종 실행에서는 reset 명령을 보내기 직전에 UART 로그 위치를 저장했다. 그 이후 RSE, SI CL0·CL1, BL31, U-Boot의 새 출력과 새 게스트 데이터 전송을 확인했다. [최종 검증기 실행 결과](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/verified-lifecycle/lifecycle.json)

DomC는 5초마다 진행값을 읽는다. 실행 가능한 게스트에서 15초간 값이 전진하지 않으면 시작 지연 또는 정체를 보고한다. QVP에서 Linux를 재생성하는 동안 이 임계를 넘긴 사례가 있었고, DomD의 heartbeat가 게시되자 정상 진행을 확인했다. 경보 자체는 관측 이벤트이고 복구 여부는 실제 Xen 상태와 I/O 회수 확인에 따라 결정한다. [감시 코드](../../hsoc-stack/components/primary_compute/zephyr_hsoc_dom0/src/health.c) · [게스트 재생성 로그](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/production-lifecycle/qvp/qbox-primary-console.log)

데이터 전송 중 종료하는 경우 DomC는 `quiesced ... fe=2 be=1`, Xen shutdown reason(`0` poweroff, `1` reboot), 기존 `unique`의 `stopped`, 새 인스턴스의 `started`와 `lifecycle completed`를 차례로 기록한다. 협력하지 않는 살아 있는 게스트는 timeout 시 동일 `unique`를 유지하며 `action=hold`를 기록한다. 실제 Xen crash 상태와 구분해야 이미 사용 중인 장치나 grant를 회수하지 않는다. [관리 상태 전이](../../hsoc-stack/components/primary_compute/zephyr_hsoc_dom0/src/lifecycle.c) · [비협력 게스트 실행](../../build/qbox-apollo-qvp/xen-3domain-20261120T154609Z/domc-lifecycle/diagnostic-linux/live-no-ack/uart.log)

## 7. 구현 순서와 통과 기준

| 순서 | 구현 산출물과 담당 영역 | 다음 단계로 넘어가는 증거 |
|---|---|---|
| 1. 프로필·부팅 매체 | `meta-hsoc-auto-solutions`에 전용 이미지·도메인 manifest·별도 build 설정, `meta-hsoc-bsp`에 Xen host DT·ESP 부팅 항목. 기존 QBox provider와 4코어 Saturn-V 재사용. | `bitbake -e`로 MACHINE, Xen·kernel·QEMU 버전, WKS, DTB, EFI 모듈 확인. 두 Zephyr 이미지의 Arm64 Image header와 진입 주소 검증. DTB·이미지·Xen 설정 해시와 RAM/IRQ 소유권표 보존. Full-system UART에 Xen EL2, pCPU0–3 online, 올바른 GIC·timer 표시. |
| 2. 3개 도메인·정적 CPU | AP용 Zephyr DomC와 DomU를 별도 빌드하고 Linux DomD initramfs를 조합한다. DomC는 XenStore, 관리 ABI, nonzero ID 지원부터 연결한다. Xen 공개 헤더와 구조체 크기·offset을 대조하고 실제 조회와 paused 도메인 생성으로 ABI를 확인한다. | Linux BE와 관리 명령을 시작하기 전에도 세 OS의 독립 boot marker 확보. DomC가 읽은 capability·vCPU hard mask·cpupool과 실행 trace가 1/2/1 표와 일치. DomD 부하 중 CPU3의 timer IRQ·heartbeat 진행. |
| 3. VM 수명주기 | DomC가 부팅 시 생성된 VM을 식별하고 서명·버전 검증된 이미지/DT/자원 manifest로 재생성한다. 재사용할 이미지는 DomD 파일시스템이나 Xen이 폐기하는 초기 모듈에만 두지 않는다. | DomD와 DomU 각각에 대해 start, 정상 stop, timeout 후 복구, reboot를 반복한다. 단독 VM reboot에서는 대상의 부팅 세대만 바뀌고 Xen·다른 VM의 세대는 유지된다. 같은 요청 재전송이 VM을 중복 생성하지 않아야 한다. |
| 4. PIO와 격리 | DomU UART2, DomD UART3의 stage-2와 IRQ를 할당한다. 재시작 전 IRQ mask·drain·장치 reset과 소유권 회수를 적용한다. | 양쪽 실제 데이터와 IRQ, 잘못된 도메인의 접근 거부, 재생성 뒤 첫 RX IRQ까지 확인. DMA 장치는 별도 승인 기준 적용. |
| 5. VirtIO BE/FE | DomD target QEMU와 grant-aware Zephyr FE를 연결한다. RNG 후 읽기 전용 block으로 확대한다. | MMIO v2 협상, notify, BE 처리, vIRQ, used ring, 데이터까지 한 요청을 추적. BE 지연·재시작 및 DomU 단독 재생성 후 기존 grant·event·IOREQ 회수와 새 DomID 재연결 확인. |
| 6. 모니터링·플랫폼 reset·RT | DomC가 Xen 상태, heartbeat 기한, IRQ·BE timeout, reset 사유·횟수를 기록한다. DomC 자체 실패 감시는 SI 또는 독립 watchdog 담당으로 정의한다. | DomD 정지·과부하 중 CPU3 주기/IRQ 지연의 p99·최대·deadline miss와 UART2 진행을 기록. DomC만 승인하는 플랫폼 reset에서는 펌웨어 재진입과 모든 도메인의 새 부팅 세대를 확인. 실제 목표 주기·허용 지터·복구 시간은 제품 요구에서 정한다. |

**3단계가 첫 번째 제품 판단 지점이다.** Xen은 부팅 시 생성한 도메인의 `xl` 기반 shutdown/reboot에 제한을 명시한다. Zephyr에 `pause/unpause`가 있다는 사실만으로 stop/reboot를 완료할 수 없다. 재생성은 장치 정지, BE 연결·IRQ·grant 회수, 이미지 재적재, CPU affinity와 권한 복원, 새 세대 heartbeat까지 포함한다. strict 부팅 VM의 자원 회수·재위임을 다른 보드에서 입증하지 못하면, 독립 재시작이 필요한 VM을 DomC가 **처음부터 paused 상태로 생성**하는 혼합안을 평가한다. 이때 영향을 받는 VM은 Xen 병렬 기동 대상에서 빠지므로 부팅 시간과 요구 변경을 별도로 기록한다. [Xen Dom0less 제한](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/docs/features/dom0less.pandoc) · [Xen 초기 모듈 처리](https://github.com/xen-project/xen/blob/06af9ef22996cecc2024a2e6523cec77a655581e/xen/arch/arm/setup.c) · [zephyr-xenlib 관리 API](https://github.com/zephyrproject-rtos/zephyr-xenlib/blob/8b13d0b709314b7de6cb5877c286d52e71095cc8/xen-dom-mgmt/include/xen_dom_mgmt.h)

**실행 증거**는 `build/qbox-apollo-qvp/` 아래 실행별로 이미지 해시, 최종 host/guest DTB, 실제 argv, Xen·DomC·DomD·DomU 로그, CPU·IRQ·I/O 카운터와 판정값을 저장한다. 정규 launcher는 Xen 전용 부팅 판정을 선택한다. 수명주기 검증기는 full-system runner의 AP UART를 통해 DomC 명령과 DomU 응답을 연결하고 단계별 PASS/FAIL/NOT_RUN을 기록한다. [QVP Python runner](../../scripts/run/run_qbox_apollo_fvp_full.py)

## 8. 실시간성과 ASIL-B의 판정 범위

CPU3을 독점해도 GIC·Xen 처리 시간, 공유 캐시·DRAM 트래픽, DomD가 제공하는 VirtIO 완료 시간은 남는다. DomU의 주기 태스크는 타이머와 직접 UART2를 사용하고, 별도 저우선순위 스레드가 VirtIO를 구동한다. Arm의 `xenpvh`는 동기 IOREQ를 사용한다. 처리 중인 MMIO 접근에서 BE가 응답을 멈추면 해당 vCPU 전체가 대기할 수 있으므로 FE 스레드 우선순위만으로 타이머 기한을 보장할 수 없다. 협력적으로 BE를 종료한 경우와 요청 도중 중단된 경우를 각각 시험한다. QVP에서는 게스트 카운터로 지연과 간섭을 관측하고, 제품의 최악 지연은 목표 보드에서 부하·온도·클록 조건을 고정해 평가한다. [QEMU Arm `xenpvh`의 IOREQ 설정](https://lists.gnu.org/archive/html/qemu-arm/2024-10/msg00097.html) · [Xen의 IOREQ 대기 경로](../../hsoc-stack/components/primary_compute/xen/xen/common/ioreq.c)

지터는 연속 기상 시각의 간격과 목표 20 ms의 절대 차이다. 100샘플마다 p99와 최댓값을 계산한다. 태스크가 다음 release 시각까지 넘긴 경우를 deadline miss로 센다. 표의 창별 p99 최댓값은 각 창에서 얻은 p99 중 가장 큰 값이다. [DomU 측정 코드](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr_hsoc_src/apps/xen_rt/src/main.c)

이번 구현은 사용자가 선택한 4 pCPU·3도메인과 표준 VirtIO MMIO 전송을 유지한다. 장애 중 RT 연속성은 조건별 측정 결과로 인계한다. 협력 종료는 Apollo QVP에서 측정했고, 두 crash 사례는 일반 Arm QEMU에서 실제 DomD 장치 모델과 함께 측정했다. 중간 요청 장애 재시험은 R3의 SVE 비활성 Xen·DomC·DomU를 사용하고, 최초 DomD initramfs에만 장애 주입 도구를 추가했다. 복구 패키지는 공식 빌드의 서명을 유지했다.

| 장애를 주입한 시점 | 관측 결과 |
|---|---|
| Apollo QVP에서 DomD 협력 종료 | D2를 정지하고 D5를 시작하기 전까지 같은 U4가 두 개의 100샘플 창을 완료했다. 각 창의 deadline miss는 0, 최대 지터는 4,931,232 ns와 484,632 ns였다. UART2도 seq 4·5에서 각각 TX/RX IRQ와 8바이트 왕복을 기록했다. [R3 RT·UART 측정](../../build/qbox-apollo-qvp/xen-3domain-20261125T134206Z/rt-r3-qvp.json) |
| 이전 요청 완료 뒤 DomD crash | Xen shutdown reason 3 확인, 이전 DomD 제거, 두 FE 정지 확인, 새 DomD·새 세대 연결이 완료됐다. 같은 DomU가 RNG와 블록을 다시 읽고 두 vIRQ를 받았다. [시험 판정](../../build/qbox-apollo-qvp/xen-domd-generic-20261125/legacy-sve-crash/result.json) |
| `QUEUE_NOTIFY` 쓰기 처리 중 DomD crash | IOREQ server 0에서 `state=READY`, `addr=0x02000050`, `size=4`를 관측한 시점에 장애를 주입했다. DomU의 `cpu_ns`가 변하지 않고 RT 측정 창이 멈췄다. R3 재시험에서 DomU의 실행 시간은 480,304,656 ns에서 멈췄고, 정지 구간에 완료된 타이머 측정 창은 0개였다. DomC는 15,009 ms 후 정체를 보고했고 30초 후 `phase=drain action=hold`를 기록했다. **이 조건에서 CPU3의 RT 가용성은 FAIL**이다. 미응답 MMIO를 허용하지 않는 전송 방식 또는 다른 실행 컨텍스트의 I/O 처리가 필요한 제품 요구인지를 안전 설계에서 결정한다. [R3 판정](../../build/qbox-apollo-qvp/xen-domd-generic-20261125/product-r3-pending/result.json) · [R3 원본 UART](../../build/qbox-apollo-qvp/xen-domd-generic-20261125/product-r3-pending/uart.log) |

ASIL-B는 **제어 기능의 제품 안전 목표**다. Zephyr 프로젝트가 공개한 안전 프로그램은 제한된 커널 범위의 IEC 61508 작업을 설명한다. Apollo DomC의 버전·설정·툴체인, xenlib·XenStore·Xen·BSP 범위, 오류 전파와 freedom from interference, watchdog 독립성, 허용 복구 시간 및 안전 상태를 안전 요구와 시험으로 추적해야 한다. QVP에서 측정한 3도메인 동작 범위는 6.5절에 기록했다. FVP·실리콘 지연 측정과 ASIL-B 적합성 평가는 후속 검증이다. [Zephyr Safety FAQ](https://github.com/zephyrproject-rtos/zephyr/wiki/Safety-FAQ) · [Zena CSS 기능 블록](../arm_zena_css_dev_guide/05-functional-blocks-in-zena-css.md)
