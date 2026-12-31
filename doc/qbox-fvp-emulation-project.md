# QBox FVP Emulation Project

Initialized: 2026-05-20

## QVP Baremetal RSE provisioning

QBox runs the v2.3 RSE provisioning firmware with private flash and OTP
images. The model connects SAM to DMA-350 trigger 4 and implements LCM
provisioning resets, OTP key counts and integrity checker zero-count
operations. The launcher checks CM to DM to SE progress and BL2 validation
and decryption before publishing a reusable seed. The [runbook](apollo-qvp-yocto-qbox-runbook.md)
covers cache lifetime and diagnostic logs. Scope is the Cfg2 TCI flow.
Xen retains its pre-provisioned OTP.

## Cfg2 Safety Island boot and RAS

The [CL0](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/si_cl0/memory.lua)
and [CL1](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/si_cl1/memory.lua)
local windows alias the LLRAM written by RSE BL2. The standalone Zephyr
profile retains a file loader. The [FWU tests](../qa-tests/tests/ap/security/test_fwu.py)
check new SCP and Zephyr banners on both Trial and Regular boots.
Use distinct source and capsule build IDs with matching CL1 entry addresses
to distinguish old and updated execution.
An external write to shared memory bypasses the SI instance's TCG invalidation.
[libqemu](../hsoc-stack/tools/qemu/libqemu/wrappers/cpu.c) queues a translation
cache flush on the first vCPU released after an instance reset. Ordinary
CPU idle wakeups keep the translation cache. The QVP
[boot timeout](../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/include/apollo-qvp-qbox-timing.inc)
allows 600 seconds for the first AP online PFDI report during capsule updates.
The online watchdog remains at 60 seconds. After the out-of-reset report,
dynamic AP sleep and wake preserve the pending alarm. Actual CPU power-off
still ends monitoring until the next power-on.

The release runner sets `QBOX_RDASPEN_FLASH_DEFER_FLUSH_INTERVAL=1` for
writable flash copies unless the caller has set an explicit interval.
A short FWU metadata write can otherwise remain in the model's buffer when
the launcher stops. The QVP tests compare both copies of the RSE private
metadata and both AP FWU metadata copies with the bank reported by BL1,
TF-A and U-Boot. A successful flush to the host file does not establish
physical durability across a host power loss.

The [R82AE model](../hsoc-stack/tools/qbox-platform/systemc-components/r82ae_ras/include/r82ae_ras.h)
tracks ten records in five nodes. A second pending fault can occupy another
record in the same node. The node's first record retains control and injection
ownership. Use the component test for pending-record overlap and guest
tests for firmware handling and unsupported injection requests.

## Zena CSS v2.3 Cfg2 guest device tree

Linux and TF-A HW_CONFIG use the same four-core `apollo-qvp.dtb`.
Cfg2 CMU1 (SCMI) and CMU2 (HIPC) expose a 64 KiB SSC/RSC block before
each PBX/MBX on both sides. The AP uses `0x40030000/0x40060000` and
`0x400c0000/0x400f0000` respectively, matching FVP. The ATU windows and
SPI pairs 112/113 and 120/121 are unchanged. QVP retains its 1000 ms
SCMI timeout. The SMMU event interrupt uses SPI 68 (INTID 100,
rising edge), matching Cfg2 FVP. PMCG uses SPI 64. The second DRAM bank
starts at `0x880000000` and spans 22 GiB. The default Linux command line
limits total memory to 4064 MiB.

The QVP board DTS enables the GPEX host at `0x43b50000`. All 16-bit PCI
Requester IDs map directly to SMMU StreamIDs and ITS DeviceIDs. The
[loopback EPC](pcie/rc-ep-loopback.md) and [NVMe](pcie/nvme.md) use the
default DTB with their respective launch options. GPIO, I2C, SPI, audio,
DMA controller and extra UART tests still require a custom device tree.
MPAM remains outside the PMU implementation.

## QVP UFS boot

QVP assigns `qemu,ufs-hci` to the unused 64 KiB window between virtio
net and RNG. The [Cfg2 reference map](arm_zena_css_dev_guide/08-fixed-virtual-platform.md)
reserves this window on FVP. Yocto supplies the same QVP DTB to Linux
and TF-A HW_CONFIG. The [SCP interrupt map](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_gicx00_multiview.c)
assigns these level-high interrupts to AP View 1 by absolute INTID.
Rebuild the signed firmware with the DTB when changing this mapping.

| QBox device | MMIO base | SPI | GIC INTID |
| --- | --- | --- | --- |
| Virtio block 0–3 | `0x30020000`–`0x30050000`, step `0x10000` | 257–260 | 289–292 |
| Virtio net | `0x30060000` | 261 | 293 |
| UFS host | `0x30070000` | 262 | 294 |
| Virtio RNG | `0x30080000` | 263 | 295 |

The QBox `ufs` component creates libqemu's `sysbus-ufs` device.
Its child bus takes the controller ID. Each `ufs_lu` attaches as
`ufs-lu` on that bus. Boot LU selection and the RPMB backing drive
are Apollo extensions to the SysBus frontend.

With UFS enabled, both QBox launchers create four independent 16 MiB
sparse files under `input-images/virtio-blk{0..3}.raw` in the run directory.
Linux can use `/dev/vda` through `/dev/vdd` without sharing writable media
with the UFS LUs. The legacy virtio-only profile keeps its original disk
assignments. The UFS model uses the AP memory path and omits PHY timing.

The RSE, SCP, Safety Island and TF-A chain still uses the boot flash.
U-Boot scans SCSI before EFI initialization, reads `bBootLunEn` and loads
64 KiB from Boot W-LUN `0xb0`. It checks the uImage CRCs and expected
slot command. The script runs `boot_ufs_esp` to load `boot.scr` from
`scsi 0:1`, enroll EFI variables and start the EFI boot manager.
Systemd-boot loads `/Image` and selects the root by PARTUUID. Both slots
share that ESP and rootfs. They do not provide independent OS or firmware banks.

| UFS unit | File suffix | Purpose |
|---|---|---|
| LU0 | `.wic` | 4 KiB GPT, FAT32 ESP and ext4 rootfs |
| LU1, BootLU0 | `.ufs-boot0.img` | 4 MiB raw script area, boot ID 1 |
| LU2, BootLU1 | `.ufs-boot1.img` | 4 MiB raw script area, boot ID 2 |
| LU3 | `.ufs-capsule.img` | FAT16 capsule staging when `BUILD_UEFI_CAPSULE = "1"` |
| RPMB W-LUN `0xc4` | `.ufs-rpmb.img` | Blank seed for 512 KiB of authenticated region 0 data |

The table shows the [machine defaults](../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/apollo-qvp.conf).
Set `UFS_BOOT_LU_SIZE_MIB` per boot LU and `UFS_RPMB_SIZE_KIB` for the
usable region in multiples of 128 KiB up to 16384 KiB. The RPMB file has
two banks, each with a 512-byte header. Use a new state directory when
changing capacity.

The product and BSP images select `wic ufs`. Wic builds the
[LU0 GPT](../hsoc-stack/yocto/meta-hsoc-bsp/files/wic/apollo-qvp-efi-disk.wks.in)
first. The UFS task uses a separate
[LU3 WKS](../hsoc-stack/yocto/meta-hsoc-bsp/files/wic/apollo-qvp-ufs-capsule.wks)
with a DOS partition table, a 1 MiB offset and a 32 MiB FAT16 volume.
Keep the FAT hidden-sector count aligned with the start LBA (256 at 4 KiB).
Both boot LUs contain raw scripts. The manifest records each partition
table and points to the stable image links.

[Factory provisioning](ufs-factory.md) uses a separate QVP session with
empty AU-aligned drives and persistent LU metadata. The guest activates
these slots through a Configuration Descriptor write. Normal sessions keep
their read-only descriptor and host-selected boot ID. The factory path
supports initial allocation only within the prepared slot sizes.

For a firmware update, Linux stages the capsule from LU3 on the LU0 ESP.
U-Boot allocates the entire file before reading it. The
[QVP defconfig](../hsoc-stack/components/primary_compute/u-boot/configs/apollo_qvp_defconfig)
reserves a 16 MiB heap so the full capsule fits alongside EFI and device
allocations. Check available heap if a larger payload triggers
`Reading capsule fw.cap failed` before the update starts.

The launch option `--ufs-boot-lu 0|1` selects the boot ID on startup.
The model exposes normal RPMB commands through SCSI SECURITY PROTOCOL
IN/OUT. Linux exposes the well-known LUN via the SG interface. The two
backing banks preserve the key, write counter and data across launches.
The host can read or replace this file. It provides no hardware protection
against host rollback. Keep the factory seed blank and test key enrollment
only on a disposable copy. See [UFS guest tests](../qa-tests/tests/ap/devices/test_ufs.py).

## Cfg2 performance monitoring

The QVP defconfig enables the SPE, CMN and SMMUv3 PMCG
nodes. The [guest tests](../qa-tests/PORTING-v2.3.md#cfg2-성능-계측) check
the Linux perf interface on both models.

| Source | Functional path | Limits |
| --- | --- | --- |
| Cortex-A720AE | Per-vCPU A64 retirement in MTTCG, PMUv3 enables and filters, overflow INTID 23 | Executed guest instructions, no throughput model |
| CPU L1D | PMUv3 access (0x04) and refill (0x03) from A64 memory operations | 64 KiB, 4 ways. Only the first virtual line of common scalar and SIMD loads/stores and DC ZVA is tracked |
| DSU-120AE | Private 512 KiB L2 misses feed shared 4 MiB L3 access (0x2b) and refill (0x2a) counters. The cluster PMU drives SPI 184 | 64-byte lines, 8-way L2 and 16-way L3, virtual tags updated while counting. No snoops, physical alias resolution or cycle modelling |
| MMU-720AE | Six PMCG banks, StreamID filtering, SPI 64 | The PCIe LTI00 path uses TBU 2. TCU counts one request per transfer. No TLB timing model |
| CMN-S3AE | AP view of the SI mesh at `0x100000000`, DTC clock and HN-S events through DTM counters, SPI 17 | Functional 1 GHz clock and direct-mapped 4 MiB tags for TLM accesses and the first line of each AP peripheral DMA mapping. CPU DMI bypasses tags |
| SPE | Non-secure SPEv1.0, 64-byte records with PC, branch target or data VA, INTID 21 | Common scalar and SIMD memory operations and branches. No latency or cache-miss synthesis |

The [platform notes](../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md)
describe the model bindings. Guest event counts are unsuitable for comparing
hardware performance or estimating silicon timing.

## AP-only gem5 performance experiments

`run_gem5_linux.sh` uses the Apollo Yocto kernel and dedicated benchmark initramfs with an
independent AP-only Ruby CHI model. Cortex-A720AE execution parameters,
DSU cache topology, CMN mesh and LPDDR5X are uncalibrated proxies.
This path does not establish QBox/FVP timing parity or execute RSE/SCP/SI.
Boot checkpoints are limited to diskless Atomic CPU state before ROI; restore
accepts a new workload through gem5 readfile. Block-device and O3 snapshots
are unsupported.
See [configuration, workloads and validation](apollo-gem5.md).

## v2.3 Baremetal QVP authenticated boot

The runner uses shared SRAM DMI and places the RSE Strata flash on the
system router so the RSE DMA-350 can read the signed images. QEMU reads
the immutable shared boot ROM through ROMD and forwards writes to TLM.
MCUboot batches in-place AES-CTR updates in 64 KiB chunks. AP BL2 uses
aligned flash reads and CRC32X for GPT verification. The release timing
profile records the first secure-console version banner as `ap_bl2_start`.

AP BL2 runs in SRAM protected by the Peripheral NI-710AE. QEMU translates
each instruction fetched through the MMIO callback separately. In particular,
this amplifies the cost of strict-alignment byte loads in the AES round-key
schedule while BL2 authenticates and decrypts BL32 and BL33. The Baremetal
TF-A recipe preserves the 32-bit alignment of those keys in its AESCE build.
See the [Yocto runbook](apollo-qvp-yocto-qbox-runbook.md) for the supported
launcher settings and boot measurements.

## Cfg2 QVP 오류 주입 경로

Cfg2의 SI GIC는 하나의 `si_gic_multiview`를 통해 CL0의 View1과 CL1의
View2에 외부 신호를 전달한다. 두 QEMU 인스턴스의 GIC가 각각 SPI 960개,
ESPI 1024개와 코어별 EPPI 64개를 제공한다. View0은 `GICD_IVIEWR`와
`GICD_IVIEWRnE`로 소유권을 설정한다. 입력이 high인 상태에서 소유권을 바꾸면
이전 GIC의 입력을 먼저 내리고 새 소유자의 입력을 올린다. 두 GIC의 enable,
pending, active 레지스터는 각 인스턴스에 남으므로 소프트웨어는 재할당 전에
인터럽트를 정지하고 새 View에서 수신 설정을 구성해야 한다. Monitor의
수동 SPI 펄스는 소유권을 검사한 다음 선택한 백엔드에 직접 전달한다.

Cfg2 11.32.5를 부팅 전에 정지한 상태에서 두 SI 코어의 Iris 물리 메모리
창으로 CL1 워치독 제어·갱신 프레임(`0x2a780000`, `0x2a790000`)과
SYSCLK 타이머 프레임(`0x2a7a0000`)을 확인했다. 각 프레임의 PIDR0는
순서대로 `0xb1`, `0xb0`, `0xa2`였다. QVP의 CL1 WS0와 타이머는
각각 INTID 36과 33으로 연결한다. 공통 CNTCTLBase의 CNTTIDR는 두 물리
타이머를 나타내는 `0x11`이다. Zephyr가 사용하는 코어별 타이머 PPI는 별도다.
`apollo-si-gic-ae`는 합성 신호로 SPI 33과 ESPI 5119의 View 변경과
EPPI 1119의 독립적인 pending 상태를 검사한다. [CL1 셸 시험](../qa-tests/tests/si_cl1/devices/test_timer_irqs.py)은
SYSCLK 비교기와 워치독 WS0를 각각 두 번 만료시켜 Zephyr ISR의 원인 해제와
재수신을 확인한다. `QBOX_APOLLO_FULL_SI_GIC_MULTIVIEW_TRACE=true`일 때는
두 백엔드로 전달된 신호도 대조한다. WS1 리셋은 이 시험에서 발생시키지 않는다.

전체 시스템에서 AP GICT는 SI CL0 INTID 348·349에 연결된다.
SI GICT의 FHI와 ERI는 System FMU 4의 레코드 201·202를 거쳐 Root FMU의
7번으로 전달된다. Cfg2 FVP에서 두 입력 모두 CL0에는 FMU FHI로 전달되지만
SSU 상태는 정정 오류에서 ERRN, 비정정 오류에서 ERRC로 관측된다.
QVP는 FMU의 IRQ와 SSU 출력을 구분해 이 동작을 모델링한다.
신호가 유지되는 동안 FMU 상태를 지우면 다시 래치된다.
GIC 자체 FMU의 입력 203·204는 별도 경로다.
Cfg2 SI에서 같은 비정정 오류에 FHI와 ERI가 모두 활성화되면 FMU에 ERI만 전달한다.
다른 레코드의 정정 오류는 동시에 FHI로 전달할 수 있다.
SI 전용 `ras_cfg2_diagnostics`는 Cfg2 SCP가 사용하는 FVP의 ICERRR 뱅크 보정을
반영한다. SPI ID 0의 UE 진단 비트는 Secure View0에서 ICERRR2의 비트 0으로
읽히며 GICT 상태를 지워도 유지된다. 이 비트에 1을 써서 해제한다.
실제 SPI 차단을 담당하는 오류 상태는 별도로 관리한다. Cfg2에서 GICR 오류 주입으로
0번 행에 두 비트 오류를 발생시키면 ERR8MISC0의 SGI/Int 비트를 설정한다.
이 동작은 SCP의 SGI 생성 중 오류 처리 분기를 재현한다.
SI GIC의 ERR4 처리에서 [QVP SCP](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/ras_handlers/src/gic_720ae/gic_720ae_sgi_error_recovery.c)는
각 코어의 `GICR_ICDERRR` 스냅샷에 해당 비트가 있는 경우에만 분배 설정을 복구한다.
`ERRINSR` 진단으로 정상 CL1의 스케줄러 SGI0가 꺼지는 것을 방지한다.
[게스트 시험](../qa-tests/PORTING-v2.3.md#cfg2-si-gic-720ae-ras)은 SGI UE 후 네 코어의 PFDI 응답을 검사한다.
AP GIC FMU는 별도 장치로, SI ATW11의 `0xD0570000`에서 접근한다.
System FMU 1의 레코드 77·78은 GIC FMU, 60–63은 CMN 오류를 전달한다.
CL0 한 코어와 CL1 네 코어의 R82AE 외부 RAS 레지스터는 System FMU 3에 연결된다.
SCP는 오류를 기록한 후 하위 장치부터 상위 FMU 순으로 래치된 상태를 해제한다.

Cfg2에서 SI GIC와 MHU의 FMU는 리셋 직후 오류 인터럽트를 전달한다.
NI-710AE의 첫 AP 클러스터는 System FMU 1 레코드 3·1·2에 각각 CRI·FHI·ERI를
전달한다. 나머지 클러스터는 15씩 증가한다. SMD의 FMU 자체 노드는 `0x1a`다.
초기 노드 선택과 인터럽트 활성화 값은 SCP 초기화 순서와 FVP의 오류 주입
동작을 재현하기 위한 모델 설정이다.

MHU-320AE 오류 처리에는 GIC와 동일한 플랫폼별 `status_w1c` 설정을 사용한다.
QVP는 유효 비트에 1을 써서 오류를 해제한다. FVP와 RTL의 기존 쓰기 방식은 유지한다.

AP CPU의 치명적 오류를 처리할 때 SCP의 CPER 생성 코드는 `ERRSTATUS+3`을
바이트 단위로 읽는다. QVP는 1·2바이트 읽기를 지원하고 쓰기는 4·8바이트로
제한한다. libqemu는 SI의 클러스터 IRQ와 함께 AP에 물리 SError를 전달한다.
Core RAM 오류 주입 카운트다운은 1 GHz 기준의 기능 모델이다.
QVP OP-TEE는 `RAS_EINJ_CDN=500000000`을 사용해 보안 서비스가 반환한 뒤에
치명적 오류를 발생시킨다. 대기 중 코어 전원이 꺼지면 카운트다운도 초기화된다.
QA는 주입 직전에 `/dev/cpu_dma_latency`로 일시적인 PM QoS 요청을 설정한다.
TF-A는 EL3에서 SError를 받아 SCMI를 통해 AP warm reset을 요청한다.
SCP는 코어와 클러스터의 OFF 상태를 동기화하고, RSE 응답 후 부팅 코어를
다시 켜기 전에 AP 컨텍스트의 기존 진입 주소(`0x1ff8`)를 지운다.
[CPU RAS 시험](../qa-tests/tests/ap/safety/test_cpu_ras.py)은 주입 후 새 SCP 오류 기록,
TF-A의 `ESR_EL3=0xbe000211`, RSE 통지, AP 재부팅과 로그인을 확인한다.

QVP의 [TFP 시험](../qa-tests/PORTING-v2.3.md#cfg2-tfp)은 코어별
`tfp_ierr`로 오류 레코드 1의 UC에 원시 IERR를 지정한다. 기본값은 `-1`이다.
QEMU는 카운트다운 만료 시 ED와 TFPEN을 검사하고, FI가 켜져 있으면
SError와 함께 FHI를 올린다. QBox는 동일한 상태 워드를 SI의 코어별
레코드에 보존한다. TF-A는 FHI 처리 중 상태를 지우기 전이나 SError로
리셋을 요청하기 전에 원인을 읽는다. 전원이 꺼졌던 코어가 유휴 상태에서
복귀할 때는 RAS 제어 비트도 복원한다. SCP는 별도로 오류를 지운다.
SCP는 코어별 PPU의 OFF 완료를 전원 도메인에 보고하고 RSE가 응답하면
AP를 다시 켜기 전에 네 코어의 PFDI 감시기를 OoR 대기 상태로 돌린다.
[5단계 조사](plan/apollo-qvp-v2.3-design-audit-ko.md#tfp-results)에
Arm 설계 표와 펌웨어의 코드 차이, FVP 관측 범위를 기록했다.

QVP에서는 AP의 RPMsg 채널이 systemd의 기본 장치 대기 시간보다 늦게 생길 수 있다.
제품 이미지의 `ptp4l@ethsi1.service`는 `ethsi1` 등록 시 시작한다. OVS는
같은 장치가 나타나면 `brsi1`에 포트를 추가한다. OVS가 기다리는 `ethsi1`과
로그인 콘솔 `ttyAMA0` 두 장치의 대기 한도는 각각 10분이다.
Linux의 [SI remoteproc](../hsoc-stack/components/primary_compute/linux/drivers/remoteproc/arm_si_rproc.c)은
virtqueue마다 MHU 전송을 하나만 진행한다. 그동안 추가로 들어온 알림은
전송 완료 뒤 한 번 더 보낸다. 패킷은 계속 vring에 보관한다.
CL1의 Zephyr 셸은 로그 출력 상태를 먼저 설정한다. 로거는 첫 백엔드가
연결됐음을 원자적으로 기록한 뒤 처리 스레드를 깨운다.
[HIPC 시험](../qa-tests/PORTING-v2.3.md#cfg2-hipc)은 CL1 부팅 기록과 AP 서비스를 함께 확인한다.

QVP의 SMCF는 첫 AP 부팅 코어 ON 통지를 받아 DMA용 ATU 설정 이후에 수집을 시작한다.
이때 CPU0 구독을 해제하고 이후에는 전원 도메인 표의 마지막 항목인 SYSTOP의
전환을 따른다. CPU0만 유휴 상태에 들어가면 64 ms 주기로 수집을 계속한다. SI CL0의 주기 샘플링
MGI 5개는 각각 RAM에 최신 샘플 하나를 보관한다. 같은 MGI의 알림이 처리 대기 중이면
인터럽트는 매번 해제하고 중복 알림은 큐에 넣지 않는다. 펌웨어는 대기 중인 알림을
꺼내면 다음 샘플부터 다시 알림을 보낸다. SCP의 디버그 출력은
UART 처리 중 이벤트 큐가 고갈되지 않도록 1초에 최대 한 묶음으로 제한한다.
출력을 켜거나 다음 출력 시점이 되면 모든 소스의 새 샘플을 기다린 뒤 SMD와
AP 클러스터 0~3의 값을 순서대로 출력한다. [Box 1 시험](../qa-tests/PORTING-v2.3.md#cfg2-smcf-box-1)은
두 주기 사이의 소스별 갱신과 QVP의 마지막 출력 묶음을 확인한다.

[제품 이미지 시험](../qa-tests/tests/si_cl0/safety/test_ras_injection.py)은
SI GIC의 FMU 통지와 SSU 처리, GICT 레코드별 복구 로그를 확인한다.
AP GIC의 교정 가능 오류와 FMU 주입도 별도로 확인한다. R82AE는 코어와
오류 상태를 확인하고, CMN은 SCP의 상태값이 Linux의 새 CPER에 전달되는지 검사한다.
이 모델로 물리적 고장 발생 시간이나 하드웨어 진단 범위를 판단할 수 없다.

## Cfg2 CL0 SSU 상태와 리셋

[SSU 모델](../hsoc-stack/tools/qbox-platform/systemc-components/zena_ssu/include/zena_ssu.h)은
CL0의 `0x2a500000`에 있다. [v2.3 설계](../arm-zena-css/documentation/topics/design/ssu.md)에 따라
내부 상태와 외부 안전 관리자(ESM)에 보내는 4비트 값을 구분한다.
런타임 이벤트 `apollo.event.si-cl0-ssu-fault`의 스냅샷에서 각각
`system_status`와 `esm_status`로 조회할 수 있다.

| 동작 | SYS_STATUS | ESM 출력 | SSU의 AP 리셋 요청 |
|---|---|---|---|
| 시스템 리셋 | TEST (1) | TEST | 해제 |
| TEST에서 소프트웨어가 SAFE 요청 | SAFE (2) | SAFE | 해제 |
| 허용된 FMU 비치명 입력 | ERRN (4) | 직전 값 유지 | 해제 |
| 소프트웨어가 ERRN 보고 | ERRN (4) | ERRN | 해제 |
| 치명 입력 또는 소프트웨어가 ERRC 요청 | ERRC (8) | ERRC | 유지 |

ERRC는 시스템 리셋까지 유지된다. 오류 레코드의 `ERR_STATUS.V`에 1을 써도
FSM이 복귀하지 않는다. [시스템 리셋](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/fabric/reset.lua)은
Root FMU를 먼저 초기화한 뒤 SSU를 초기화한다. AP 단독 리셋에서는 SSU를 보존한다.
[리셋 제어기](../hsoc-stack/tools/qbox-platform/systemc-components/zena_reset_ctrl/include/zena_reset_ctrl.h)는
ERRC 요청의 원인을 기록하고 `EXP0RESETEN`이 켜져 있을 때 AP 리셋을 출력한다.

[Iris 레지스터 시험](../scripts/test/probe_ssu_iris.py)은 일회용 Cfg2 모델에서
FMU 입력과 소프트웨어 명령을 비교하고 모델을 리셋한다. FVP 11.32.5에서 FMU의
비치명 입력 직후 첫 `sw_safe`는 ERRN을 유지하고 두 번째 요청은 SAFE로 전환한다.
소프트웨어가 ERRN을 직접 설정한 경우 한 번에 SAFE로 복귀한다.
[SystemC 출력 시험](../hsoc-stack/tools/qbox-platform/tests/components/zena_ssu/zena_ssu-tests.cc)과
[FMU·RGM 연동 시험](../hsoc-stack/tools/qbox-platform/tests/components/zena_fmu/zena_fmu-tests.cc)은
ESM 신호와 리셋 마스크를 확인한다. FVP의 외부 핀 및 실제 ESM 동작은 검증 범위 밖이다.

## Cfg2 AP SBISTC watchdog

[AP 배선](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/safety.lua)에서
[apollo_sbist](../hsoc-stack/tools/qbox-platform/systemc-components/apollo_sbist/include/apollo_sbist.h)는
클러스터별로 4개의 watchdog을 관리한다. AP 라우터를 통한 64비트 접근으로
`FCTLR`을 설정한다. `STATUS=1,2`에서 동작하며 실행 중 `FREQ`가 달라지면
그 시점부터 다시 센다. AP cold reset은 진행 중인 타이머를 모두 취소한다.

| 원인 | SBISTC 상태 | SI CL0 FMU bank 1 입력 |
|---|---|---|
| TF-A PFDI 오류 | 소프트웨어가 `STATUS=4` 기록 | EQ_FAIL `210 + cpu` |
| watchdog 만료 | `STATUS=4`, `FFMIR=1` | DEADLCK `190 + cpu` 및 EQ_FAIL `210 + cpu` |

각 입력은 `zena_fmu.device_fault_socket`에 한 번씩 펄스를 보낸다.
SCP가 설정한 승격 정책과 임계값에 따라 Root FMU와 SSU로 전파된다.
[SystemC 시험](../hsoc-stack/tools/qbox-platform/tests/components/apollo_sbist/apollo_sbist-tests.cc)은
주기 경계, 동시 만료, 중단, 재시작, 리셋, FMU 승인 후 재발 여부를 검사한다.
[기준 모델 측정과 게스트 결과](plan/apollo-qvp-v2.3-design-audit-ko.md#sbistc-results)는
SCP의 직접 주입과 타이머 만료를 구분한다.

## SI CL1 Zephyr 이미지 실행 경로

2026-10-27부터 `run_qbox_zephyr.sh`는 기존 Apollo QVP build의
`zephyr-demos-cl1.bin/.elf`를 그대로 사용한다. 별도 standalone boot recipe가
필요하지 않으며, 통합 runner의 ELF/CRC 검증을 공유한다. Loader가 원본 binary를
LLRAM에 배치하고 RVBAR를 ELF entry로 설정하므로 별도 assembly boot stub이나
runtime cross compiler가 필요 없다. Zephyr의 원래 reset voting으로 4 cores를 시작한다.

전용 profile은 125 MHz counter, CNTP PPI29, CL1 CPU/GIC/PL011/LLRAM, MHU 및
SCMI shared memory를 제공한다. HIPC window는 local RAM이며 AP peer는 offline이다.
PFDI 요청에는 SystemC `scmi` / `pfdi-monitor` responder가 응답한다. AP/RSE/SCP CPU의
실행이나 full-system handoff를 포함하지 않는다. Interactive tmux와 F12 종료를 유지한다.

`build/qbox-apollo-qvp/zephyr-integrated-shell-20261027/`에서 네 CPU의 OoR 완료,
125 MHz timer 확인, PFDI 초기화 및 UART shell의 `kernel version`/`kernel uptime`
응답을 확인했다. 현재 QBox Cortex-R82의 EL1 PMSA 한계는 유지되므로 이 boot 결과를
MPU/private TCM, 실제 SCP의 PFDI 처리 또는 AP RPMsg 통신의 검증으로 해석하지 않는다.

`run_gem5_zephyr.sh`도 동일한 `zephyr-demos-cl1.bin/.elf`를 기본으로 사용한다.
ELF 적재 후 원본 binary를 overlay하고, 125 MHz counter와 native `SiCl1Mhu`의
MHUv3/PFDI functional responder로 통합 image를 실행한다. AP/SCP peer는 실행하지 않는다.
기본 AtomicSimpleCPU는 boot 기능 확인용이다. 기존 `zephyr-si-cl1-bench`는
`--mode benchmark`로 선택하며 100 MHz counter와 MinorCPU를 유지한다.
Minor pipeline과 SRAM/TCM latency는 uncalibrated proxy다. 이전 2026-10-24 QBox
standalone smoke 결과와 현재 통합 image 결과는 구분해 보존한다.
`build/qbox-apollo-qvp/gem5/si-cl1-integrated-20261027/`에서 원본 image의
4-core boot/shell, 실제 tmux/F12, Atomic/Minor MHU MMIO 각각 96 checks와 기존
Minor benchmark 회귀를 확인했다. [Build·실행·검증 가이드](gem5/si-cl1-zephyr-guide.md)를 참조한다.

## Lua SoC / VP / Board structure

The canonical full-system entry is now `apollo-qvp-saturn-v.lua`, with
`apollo-qvp.lua` retained as a compatibility wrapper. Domain hardware is under
`soc/hw-block/`, execution/debug/test policy under `vp/`, and external board
population under `board/hw-block/`. Runtime CCI object paths and hardware maps
remain stable. See [the design and implementation record](soc_plan/README.md).

This structural change does not establish Saturn-V schematic, physical timing,
or full-system audio fidelity. Runtime results are recorded separately from
static descriptor equality in the implementation record.

AP compute and SI CL0/CL1 now keep single-owner address/size constants and AP
IRQ values as file-local constants in their consuming Lua modules. Shared constants are temporarily duplicated in consumers;
SI IRQ bindings and composition APIs are preserved. This is
an incremental definition move, not a new hardware schema or runtime feature.

AP compute removes its shared map and separates system control, safety, boot
storage and interconnect definitions. GIC/ITS and SMMU/TBU definitions are
merged into `system.lua`; PCIe remains separate. Firmware
loading stays in VP code, and final routing still follows RoS/system management
construction. Existing CCI paths, reset target ordering and DMA paths are retained.

RSE now groups definitions into CPU, system, security, memory, boot, I/O and
interconnect modules. Its centralized hardware and reset files are removed:
constants belong to consumers, device reset adapters accompany their devices,
and system reset fanouts retain the existing SYS/RSS and AON domains.
SoC boot devices are separate from VP firmware loading. Shared constants are
temporarily duplicated; runtime CCI paths and configurable memory sizes remain
unchanged. This is a structural refactor, not runtime qualification.

With QBox `1dd01f4b1fbf` and libqemu `libqemu-v11.0-v0.21`,
`ApolloRseCPU` creates the NVIC and passes it to the Cortex-M55. The RSE
interrupt inputs and cold-reset adapter bind to `rse_cpu_pass.cpu_0.nvic`.
Firmware accesses the local SCS at `0xe000e000`.

SI CL0 consolidates GIC/multiview and system devices in `system.lua`, moves
SMCF monitor definitions to `safety.lua`, and replaces `hardware.lua` with
consumer-local constants. Power and mailbox definitions stay separate. SI IRQ bindings, protected routing, view priorities and PPU reset sequencing
are unchanged; firmware loading remains a VP responsibility.

SI CL1 removes `hardware.lua` and consolidates GIC windows and ordered SI
reset finalization in `system.lua`. SI CL1's interconnect translates its
512 KiB HIPC window at `0xe0130000` to the AP SRAM at `0x00100000`.
AP uses the SRAM directly and decodes `0xe0130000` as DRAM. With this map,
Xen completed its boot countdown and Zephyr enumerated three domains on
Apollo QVP. In the Linux bare-metal profile, the SI CL1 RPMsg endpoint
attached and AP received all three ICMP echo replies over `brsi1`.

SI IRQ values are now local to their consuming device/CPU modules and VP
extensions. The shared route table and CL0 IRQ helper exports are removed.
Regression tests validate actual generated SPI ownership, bounds, duplicates
and PPI connections. This replaces route-table startup checks with test-time
configuration checks; it does not add runtime IRQ qualification.

## AutoSD monitor integration

The dashboard now has a separate owned-loopback QBox collector, domain QK/MCIPS
observation, metadata-only inspector, opt-in read-only per-domain QMP and bounded
model-log timelines. MHU fault/reset and per-run Pause qualification are explicit
disruptive jobs; available endpoints alone do not qualify system control.
See the [implementation and qualification report](dashboard/qbox-monitor-implementation-ko.md)
for actual evidence and remaining gaps. Simulation clocks and MCIPS configuration
are not physical CPU performance, WCET/FTTI, or FVP timing-equivalence evidence.

## Apollo QVP PSCI 종료의 OFF lock

Cfg2 Product의 [Linux 종료 시험](../qa-tests/tests/ap/power/test_linuxshutdown.py)은
종료 명령 이후 AP 4코어의 OFF_LOCK 및 정적 OFF 전환을 검사한다.
QVP 실행기는 Linux와 RSE의 종료를 확인하고 5초 동안 출력이 유지되면
시뮬레이터를 정리한다. [판정 기준](../qa-tests/PORTING-v2.3.md#cfg2-linux-shutdown)에
FVP의 runfvp 종료와 QVP의 호스트 처리 차이를 정리했다.

AutoSD 정상 poweroff에서 Linux `Power down`과 RSE `System shutdown complete`
이후에도 AP core1/core0의 `dynamic-power-off → warm-resume`가 관측되었다.
cold `power-on-load` 없이 trusted mailbox=0인 BL2로 돌아가면서
`mmap_add_region_ctx`의 초기화 중복 ASSERT가 발생했다. 원인은 terminal WFI에
일반 dynamic idle 정책을 사용해 잔여 GIC wake를 차단하지 않은 것이다.

TF-A의 기본 no-op `plat_css_prepare_cpu_shutdown()` hook을 Apollo QVP에서만
구현한다. primary의 SCMI system-off/reset/reset2 요청 전과 secondary 종료
SGI 처리에서 core OFF/cluster RUN을 요청한다. 기존 SCP `graceful_core_off`가
WFI 전 OFF_LOCK을 설정하고, WFI 후 static OFF로 완료한다. CPU idle/CPU_ON과
QBox reset loader 자체는 변경하지 않는다. RSE 완료 태그만으로 hardware-off를
판정하지 않으며, AP PPU 상태·재개 로그와 Linux CPU hotplug/reset 회귀를 함께
검증한다. PMIC rail gating과 FVP/실리콘 종료 타이밍의 동등성은 검증 범위 밖이다.

SCMI core OFF 응답은 비동기 PD event의 완료보다 먼저 반환될 수 있다. 따라서
SCP의 enqueue 성공 후 `scmi_pd_prepare_async_response()`에서 Apollo secure
PSCI/AP core/core-only OFF의 PPU 정책을 동기적으로 arm한 뒤 응답한다. 단순히
TF-A에서 OFF 요청을 보내는 것만으로는 secondary CPU의 WFI/wake 경쟁이 남았다.
enqueue 실패 시 arming하지 않고, 일반 idle/CPU_ON·다른 agent·상위 domain OFF는
이 hook의 대상에서 제외한다.
동기 arming으로 실제 OFF completion IRQ를 사용하자 초기 secondary CPU_OFF
후 CPU_ON이 막히는 기존 매핑 누락도 확인됐다. live read-only 관측은 core1
PPU ISR=0x20, IMR=0x1f, PWSR=0x1100으로 interrupt 발생과 OFF lock을 보였지만,
SCP SI GIC View1 목록에는 AP PPU INTID 260–279가 없었다. 네 cluster와 16개
core PPU의 소유권을 View1에 추가해 기존 completion ISR을 복구한다. 확장한
현재 native 매핑 검사는 Cfg2 AP 장치와 QVP 확장 장치의 INTID 87개,
SI CL0·CL1의 INTID 54개에서 중복과 누락을 확인한다. SI에는 PPU 20개가
포함된다.
정적으로 `css_scp_suspend()`를 확인하면 현재 `HW_ASSISTED_COHERENCY=1`의
core suspend는 SCMI core 요청을 보내지 않는다. 비-HAC 경로도 core SLEEP(2)을
인코딩하며 OFF(0)가 아니다. system suspend는 별도 SCMI SYSTEM_SUSPEND
command이고, retention은 platform suspend hook에서 반환한다. 따라서 이
arming hook은 CPU_SUSPEND와 구분된다. 이번 AutoSD의 `cpuidle.off=1` 설정에서
깊은 idle의 guest runtime 회귀 검증은 `NOT_RUN`이다.

2026-11-05 최종 firmware manifest `7857c89c81361bcac7996430fd6e3f1bca3f3a9a8550abcf75fa07aea510c1a0`
및 새 private VM `533c05a690e845eda3e1efb3be0d6ff5`에서 4 CPU 부팅,
health, CPU1 offline/online과 정상 poweroff가 통과했다. AP0–3의 OFF_LOCK,
powerdown/reset assert, DYNAMIC_MIN IRQ ack, static OFF readback와 unlock이
모두 순서대로 관측됐고 이후 warm-resume/reset release는 없었다. AP cluster
OFF, RSE 종료 완료, BL2 ASSERT 부재 및 launcher `POWERED_OFF`도 확인했다.
원본 trace 행 번호를 포함한 결과는
`build/qbox-apollo-qvp/autosd-yocto-rpm-validation/poweroff-final-ppu-review.json`이다.
firmware-only 빌드, SCP PPU 34개·SCMI 단위 target, Apollo prepare 정책 11개,
GIC 소유권 매핑 검사와 QBox PPU CTest 3개 그룹이 통과했다.

동일 firmware의 WD04 회귀도 `PASS`다. watchdog job
`704d6a0da9d441dc86b7dd61c9aed7b1`에서 실제 WS0 → WS1 → reset-clear,
SI0 IRQ 재활성화 및 AP boot epoch 1 → 2를 확인했다. Linux `boot_id`는
`cac45a3a-9f67-46b9-a01c-b9e5e469b450`에서
`d903d91d-c1b9-4a1c-9f4a-cf80679f8bb6`으로 바뀌었고 health와 HIPC 3/3이
복구됐다. host process와 RSE/SI boot epoch는 유지됐다. reset 중 expiry SSH
명령은 timeout(124)이었지만, 이후 reset trace·새 boot·복구 검사를 모두
통과한 결과다. 판정은
`build/qbox-apollo-qvp/autosd-yocto-rpm-validation-checks/watchdog-wd04-704d6a0da9d441dc86b7dd61c9aed7b1.json`,
원본 로그는 validation dashboard의 `20261105-194722-67b9f1ac/`
`d734bfdbacac4490ac44dbc573ab6782/vm/full-system/`에 있다.
일반 Reboot도 새 boot epoch 3 및 readiness PASS를 확인했다
(job `4cd92aca15e741538fc6baae0956e038`). 깊은 idle runtime 검증은 `NOT_RUN`이다.

## External TC397 and SI CL0 safety channel

Interactive `./run_qbox_yocto.sh --bsp` starts the standalone TC397 Zephyr
application and its ASCLIN1 shell pane. ASCLIN0 connects to Apollo DW UART2
for AP ping/status management. ASCLIN2 connects to a dedicated SI CL0 PL011
at 0x2a820000; the existing SI PFDI monitor supplies a report every 5 seconds.
The AP synthetic HEALTH/workload generator has been removed.

A separate GPIO transport connects TC397 PORT0 to SI PL061 at 0x2a830000.
SOC_ERROR toggles only when the existing PFDI monitor is READY. MCU reset_N
joins the AP cold-reset fanout. SI-managed AP-only shutdown asserts power-request
and drives shutdown-complete only after all AP cores are OFF; wake requests
RSE reload and AP reboot while SI/RSE stay powered.
SI/RSE/PMIC/MCU are outside this AP reset scope. These addresses and pin
assignments are QVP extensions, not physical Saturn-V schematic claims.

The companion owns per-run endpoints and stops with QBox. The new SI MMIO
blocks remain mapped with an output sink and safe GPIO defaults under
`--no-vmcu`; AP UART2/3 loopback is restored. The app logs state transitions
instead of periodic host-decoded status. Functional tests and limitations
are recorded in [SI CL0 safety channel](vmcu/si0-safety-channel.md).
The external TC397 now has M_CAN register/FIFO/IRQ support and a native SIL Kit
5.0.7 bridge, enabled with `--bsp --sil-kit`. PMIC readback, MCU session repair
and SI-controlled AP recovery/off/wake are documented in
[CAN and control services](vmcu/can-and-services.md). PMIC rail gating, SC7,
physical CAN timing and cross-process safety deadlines remain unqualified.

`--bsp --vmcu-link spi` selects the direct socket SPI implementation: TC397
QSPI0 master, QVP SI CL0 slave at 0x2a840000 (INTID43), and retained GPIO5
requests. The transaction transport preserves full-duplex data, CS boundaries,
FIFO and controller IRQ behavior; it does not model SCLK waveforms or shared
virtual time. UART remains the default. Implementation and evidence status are
tracked in [direct SPI implementation](vmcu/spi-implementation.md). SPI service,
real PFDI fault/recovery, report-off/on and UART service runs passed. Broader AP
DMA regression failed at an arm-dma350 re-entrant register read during SPI1
traffic; sporadic pre-SPI RunOnSysc boot exceptions remain unresolved.

## Goal

Implement the Arm Zena CSS RD-Aspen FVP behavior in QBox using
SystemC/TLM/QEMU with a target of near-FVP functional equivalence for the active
`apollo-qvp` configuration, using FVP as the explicit reference. The project
should model hardware behavior as
closely as practical instead of accumulating compatibility-only stubs.

The current workspace baseline is `MACHINE = "apollo-qvp"`,
`RD_ASPEN_VARIANT = "cfg2"`, baremetal architecture, `nexios-image`, and
`PC_CPUS_COUNT_DEFAULT = "4"` as recorded in `build/conf/local.conf`.
The 4-CPU baseline remains the default. A 16-CPU/4-cluster build is supported
as an opt-in profile by exporting `PC_CPUS_COUNT_DEFAULT=16`; the generated
QBox configuration carries that value into the full-system runtime.

## Non-Goals

The separate `run_qemu_linux.sh [--bsp]` profile boots Apollo Linux on the
standalone QEMU `apollo-qvp` machine. Its CPU/GIC/UART/virtio/RTC subset and
Saturn DTB input support AP boot without SystemC or firmware execution.
QEMU owns runtime DT fixups and disables devices outside its implemented subset.
See [the QEMU Linux contract](qemu-apollo-linux.md); this profile does not
qualify the full QBox hardware map or cross-domain firmware behavior.

AutoSD boots only through the full-system launcher; the direct Linux
launchers support product/BSP images without AutoSD or EFI options.

`run_qbox_autosd.sh` and dashboard backend `qbox-full` integrate the AutoSD
private disk with the canonical full-system firmware chain. The dashboard
requires RSE, SI CL0, SI CL1 (including RPMsg attach), AP UKIBoot/login and SSH
readiness separately; an AP login is not whole-platform qualification. See the
[full-system AutoSD guide](autosd-fullsystem-dashboard-ko.md) for prerequisites,
per-domain evidence and runtime limitations. The dashboard uses only `qbox-full`.

An explicitly separate development profile, `run_qbox_linux.sh` /
`apollo-qvp-linux.lua`, boots Linux directly using SystemC domain mocks.
`--bsp` selects the BSP initramfs plus its boot/misc WIC disk (initramfs root,
not a disk-backed root filesystem); the default selects the Yocto
root filesystem. Shared AP/RoS hardware construction lives in
`apollo-qvp-common.lua`. RSE/SI firmware and TF-A do not run in this
profile. SCMI/MHU responses and the SMC bridge are mock behavior,
not evidence for the full-system fidelity goal. Its results must be reported
as AP Linux smoke evidence, separately from domain or FVP qualification.
The BSP launcher uses the unmodified initramfs and its original `/init`, without
an init overlay. Failed selftests remain visible and enter the original
`nexios-bsp-failed#` shell; boot smoke and `bsp_selftest` are reported separately.
The launcher preserves the deployed DT hardware nodes. Direct product boot
mounts `PARTLABEL=rootfs` read-write and defaults to `cpuidle.off=1` because
the PSCI stub cannot enter the DT's power-down states. Explicit `--bootargs`
and the BSP default keep their own idle policy.
The AP-only CMN PMU maps at `0x100000000` with SPI 17. It has no SI master
or full-system DRAM observer. Direct Linux uses `realtimelimiter` to keep
SystemC from running ahead of the QEMU clock while all AP CPUs are idle.
UART polling and long TMEx compute dispatches both depend on timed events.
The deployed `.qboxconf` selects the TMEx
control and native GPU options for both launchers. On a Panthor image,
check the render driver, Rusticl compute outputs and interrupts on SPI 559
(INTID 591). These exercise the QBox functional scheduler only.
The reset payload loads and starts at `0x000f0000` in AP shared SRAM, outside
Linux RAM, and uses TF-A's libfdt library to set initramfs bounds in the
in-memory DTB immediately before entering Linux. No reset-payload
reserved-memory node is needed. Explicit CPU or
bootargs overrides alter the command line only. The UFS profile attaches the same four LUs as the firmware launcher.
The legacy virtio profile exposes DeviceID zero for unused slots. The
`apollo_si_stub` SystemC service provides resource-table attach, two
32-entry virtqueues with buffers up to 2048 bytes, RPMsg `ethsi1`
enumeration and a bounded Ethernet ARP/IPv4 ICMP peer.
This replaces the SI firmware's communication role only; no SI CPU or Zephyr
code executes, and other SI/PFDI services remain unsupported. RSE PSA `-134`
responses remain transport stubs. SCMI advertises BASE only; performance, power and other
service protocols return `NOT_SUPPORTED` instead of simulating DVFS or power
transitions.
Direct Product boot adds `modprobe.blacklist=pfdi_misc` to the default
kernel arguments because the stub lacks TF-A's PFDI service. PFDI remains
UNSUPPORTED. Explicit `--bootargs`, BSP and full-system boot are unchanged.

- Do not claim 99% equivalence from Linux boot alone.
- Do not treat register-only stubs as final hardware models.
- Do not edit generated `build/` output as source.
- Do not change upstream/pinned Yocto layers unless explicitly requested.
- Do not implement from guesses when Arm documentation, generated device trees,
  FVP logs, QEMU models, or open-source SystemC models can be inspected.

## Reference Priority

For every hardware IP, collect evidence in this order:

1. Local Arm Zena CSS sources and documentation:
   - `arm-zena-css/documentation/overview.rst`
   - `arm-zena-css/documentation/design/components.rst`
   - `arm-zena-css/documentation/design/*.rst`
   - `arm-zena-css/yocto/meta-zena-css-bsp/conf/machine/fvp-rd-aspen.conf`
   - `arm-zena-css/yocto/meta-zena-css-bsp/conf/machine/include/fvp/*.inc`
   - generated DTS/DTB and FVP boot logs under `build/`
2. Official Arm documentation and TRMs:
   - Arm Zena CSS documentation site
   - IP-specific technical reference manuals and programmer guides
   - record document version, URL, and access date in implementation notes
3. Existing open-source implementations:
   - SystemC/TLM models on GitHub or other public repositories
   - QEMU upstream or local `hsoc-stack/tools/qemu` device models
   - qbox components already present under `hsoc-stack/tools/qbox`
4. Runtime behavior:
   - Arm FVP console logs
   - Linux driver probe output
   - interrupt counters, remoteproc/RPMsg status, systemd state, and QBox logs

## Fidelity Policy

Use these labels for each block:

| Status | Meaning |
| --- | --- |
| `fvp-equivalent` | Register behavior, interrupts, memory map, boot behavior, and driver evidence match the FVP target for the supported use case. |
| `functional-model` | Real SystemC/TLM or libqemu-backed behavior exists, but some documented FVP behavior is not modeled yet. |
| `static-map-only` | Address/IRQ/device-tree compatibility exists, but meaningful device behavior is absent. |
| `temporary-stub` | A stub is used only to unblock integration. Missing behavior and replacement plan must be documented. |
| `not-modeled` | The block is known from FVP/Zena evidence but absent from QBox. |

`temporary-stub` is technical debt. Prefer replacement with an existing QEMU
model, upstream SystemC model, or local SystemC/TLM model based on the TRM.

## Current Implemented Surface

The Apollo full-system machine now loads a declarative Lua contract for
topology, address ranges, transactions, signals, boot/control ownership, and
software ABI before constructing the platform. The root fabric is named
`system_router`; AP, SMD, RSE, SI CL0, and the FVP CFG2 SI CL1 extension have
separate runtime address-view routers. The SMD high-nibble uses an explicit NCI
decode, AP/SI/SMDEXP use the RSE-programmed ATU data paths, and HIPC/SCMI use
narrow static windows. The three A3 broad system bridges are removed. A
repository validator exports nine JSON evidence files and checks view widths,
overlap/backing rules, references, routes, reset default-deny, and the absence
of broad passthrough. Full-system AP CPU default is four, matching active
Yocto configuration. Local full-system rootfs patching also writes the resolved
CPU count as `maxcpus=`, so guest topology cannot silently retain the separate
16-core direct-boot experiment value.

RSE BL2 discovers SYSCTRL, Peripheral, DSU0 through DSU3, and SMD in that
order across seven Cfg2 host NI-710AE banks. It programs the SYSCTRL, Peripheral
and SMD APUs. Each gated access uses the physical ingress requester ID and
the security attribute on the output side of its ATU. The direct AP
Peripheral gate can grant DMI for a downstream RAM range when host DMI
is enabled. The gate requires a fixed APUID, an enabled APU and read/write
permission for both Secure and Non-secure on every 4 KiB page. The NCI
revokes grants on configuration writes and reset in the next SystemC
delta. The gate also propagates invalidations from downstream memory.
For HIPC the SI ATU accepts a DMI grant only inside the physical SRAM at
`0x100000–0x17ffff` with a forced Secure output. Both SMD and Peripheral
APUs must authorize Secure reads and writes for SI requesters 32 and 34 on
every page. The CL1 MM domain selects 34 at both gates on the shared SI
ATU path. Other SI traffic retains 32. This mapping follows the SCP primary
NI ASNI assignments and RSE policy. The FVP's internal APUID encoding
remains unmeasured. Before enablement both gates suppress DMI hints. ATU reprogramming,
APU changes, reset and downstream invalidations revoke mappings. The
[Cfg2 HIPC tests](../qa-tests/PORTING-v2.3.md#cfg2-hipc) check the live DT,
RPMsg stack and bidirectional traffic on the Product image.

On CL1, the QVP Zephyr board selects `CONFIG_ARM64_FPU_EAGER_SAVE` to
save FP state before releasing a thread for migration. Restore remains
lazy. The libqemu counter mirror uses one virtual clock epoch per matching
running snapshot within the CPU cluster. This keeps the shared Zephyr
timer baseline valid across cores. Check the [CL1 ping interval](../qa-tests/tests/si_cl1/network/test_hipc_network.py)
and the HIPC and gPTP results together. Packet delivery alone cannot
detect a delayed wakeup.

The four DSU banks expose discovery registers in both the four-core and
sixteen-core maps.
All nine v2.3 NI discovery checks passed on the four-core QBox RSE UART.
On Cfg2 FVP 11.32.5, all 23 host APUs read back control value `0x8` at
reset, with all eight region entries zero on each APU.
[Bank addresses and protected interfaces](../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#host-ni-710ae-interconnects)

For v2.3 SCMI System Telemetry, the SMD and four AP cluster SMCF monitor
groups write simulated sensor samples into shared SRAM and interrupt SI CL0
on completion. The SCP computes `sensor_max` and `sensor_avg` from the SMD
sample. It publishes the results in a 16 KiB window at AP address
`0x001fc000`, advertised through SCMI protocol `0x1b`. SI0 on Apollo QVP
preserves Q0–Q31, FPCR and FPSR across FIQ dispatch so C handlers cannot
corrupt the interrupted SCMI sampling rate conversion. Linux exposes the
events through `/dev/scmi/tlm_0`. The four-core Apollo Linux guest passed the v2.3
discovery, inventory and enable/read/disable tests. The synthetic sensor stimulus exercises
the firmware and driver path. [Guest commands and expected results](apollo-qvp-yocto-qbox-runbook.md#scmi-system-telemetry-on-baremetal)

The optional 16-CPU profile has been validated with the same Yocto image on
FVP and QBox. QBox wires four SI0 AP cluster PPUs and sixteen core PPUs to CPU
reset inputs, and QEMU owns sixteen functional GIC redistributors. Both
runtimes bring CPU0 through CPU15 online with the expected four-by-four MPIDR
topology, monitor all AP cores through PFDI, and pass representative hotplug
of CPU1, CPU4, CPU8, and CPU12. The A720AE cluster PMU register bank is now a
six-counter, Aff2-shared stateful model. FVP and QBox both schedule DSU events
`0x2a` and `0x2b` on `arm_dsu_0` through `arm_dsu_3` and report zero for the
bounded validation workload. Traffic-driven increments and overflow interrupt
generation remain explicit fidelity debt.

The structural migration phase remains `A4_policy_routing`; compatibility
debt is empty. The following four-CPU fidelity phase now implements common
request context, SI CL0 primary NI-710AE permissions and policy-aware DMI,
MMU-720AE/SMMUv3 LTI00 translation, a bounded QBox-only PCIe MSI-X/ITS/LPI
and INTx test profile, an opt-in SMMU-event-to-FMU/SSU path, and bounded
SCMI/PFDI/HIPC error recovery. The PCIe IRQ profile is not an FVP parity
claim: current Task10 records `device_equivalence=NOT_COMPARABLE`, and F3 r5
records `FVP started=false` with `fvp_qualification=UNSUPPORTED`.
Unimplemented combinations remain explicit extended-validation debt rather
than boot-compatibility bridges.

The 2026-08-25 GPIO implementation adds a reusable libqemu-backed PL061 QBox
component. Apollo RSE GPIO0/1 use their secure and non-secure aliases,
PPCEXP0 policy, combined NVIC IRQ 34, and the TF-M PL061 framework self-test.
The SMD controller is decoded only at physical `0x20000D0310000`; AP Linux
reaches logical `0x40750000` through firmware-programmed ATU region 9 and uses
GIC SPI 193. The QBox BSP runtime registered the Linux PL061 driver, read the
configured GPIO0 input value, and held GPIO1 as a `gpioset` output.

The 2026-08-26 runtime-action implementation adds an opt-in, loopback-only
Monitor mutation plane for the Apollo QVP. A typed C++14 service keeps Crow
workers outside SystemC and executes interrupt, event, control, and GPIO
actions through the existing `run_on_sysc()` boundary. Apollo exports a
View-owner-checked SI GIC SPI pulse, an SI CL0 SSU fault event, CSS system
counter set/clear control, and all 24 pins from the SMD and two RSE PL061
controllers. GPIO input drive/pulse/release and output direction/write/observe
use existing QEMU PL061 state and MMIO semantics; output force remains deferred
because the current output sink has no safe extra-writer arbitration. The
feature remains disabled unless both `QBOX_APOLLO_MONITOR=true` and
`QBOX_APOLLO_RUNTIME_INJECTION=true` are set.

The canonical scenario harness preserves capabilities, action status, and
pre/post/release snapshots under `build/qbox-apollo-qvp/`. It tags the runner
process tree for current-UID cleanup and rejects a nominal action PASS when a
new fatal console pattern appears after canonical boot. The final five-scenario
run passed GPIO input/output, counter control, View1 INTID 105 pulse, and SSU
event actions with no post-action fatal log; evidence is under
`build/qbox-apollo-qvp/runtime-actions-final-20260826/`. The normal post-login
qualification remains independently blocked by the existing missing
`pfdi-cli` and SMMUv3 event-source probes, and the full coverage audit remains
failed on the existing AP memory-map gaps. These are not promoted to PASS by
the runtime-action result.

The 2026-08-20 four-CPU PFDI qualification adds the QBox backend for
`./run_test.sh --machine apollo-qvp --bsp --test-profile pfdi`. AP SBIST FCTLR
writes now reach a functional `apollo_sbist` SystemC model, inject SI0 FMU
device 1 records 210 through 213, and propagate each child FMU fault through
the root summary record expected by SCP-firmware. The AP PFDI MHU logical
window is mapped explicitly to its SMD PBX endpoint. The final QBox run passed
all prerequisite, service, CLI, OnL, monitoring, force-error, FMU, SBISTC, and
PFDI-monitor failure checks for CPU0 through CPU3. Evidence is under
`build/tests/20260820-100317-qbox-bsp-pfdi/`.

The initial 2026-10-02 QVP timing adjustment increased AP and SI CL1 periodic PFDI
diagnostics from 60 ms to 600 ms. SI CL0's online report watchdog for SI CL1
scales from 500 ms to 5 s; the AP 60 s watchdog and OoR/boot deadlines remain
unchanged. In full-system BSP runs, three 30 s windows before and after the
change measured AP vCPU host CPU usage of 45.55% to 28.97% and SI CL1 usage
of 2.41% to 0.70% (100% is one host core). Overall QBox usage decreased
from 316.60% to 305.54%; RSE/SI CL0 CPU cost remained. AP PFDI's seven and
SI CL1 PFDI's seventeen profile assertions passed, including fault injection
and SI monitoring. This measures the current functional/stub implementation
and does not establish hardware diagnostic coverage or FTTI. Details and
reproduction are in [the PFDI load report](qbox-pfdi-load.md); raw evidence is
under `build/qbox-apollo-qvp/pfdi-load/`.
Both BSP and product images were rebuilt. The product's full post-login
checks and active `pfdi-app` at 600 ms passed on retry; its first boot stopped
at SI0 TPS6594 register initialization (`status=-7`). Identical firmware inputs
passed the retry, but this startup failure remains recorded and unresolved.
An earlier QVP test extended both diagnostic intervals to 3000 ms and the
SI CL1 report watchdog to 25 s, retaining the same deadline-to-period ratio.
The current QVP SI CL1 watchdog allows 120 s for concurrent CAM and gPTP traffic.
The AP 60 s watchdog and FVP settings remain unchanged.
Three additional 30 s windows measured AP host CPU usage at 27.42%, SI CL1
at 0.53%, and the QBox process at 302.31%. AP PFDI worker voluntary context
switches decreased by about 80%, while the observed whole-process CPU cost
decreased by only about 1%. Evidence for this extension is under
`build/qbox-apollo-qvp/pfdi-load-3000ms/`.
The 3000 ms AP and SI CL1 fault-injection profiles passed. BSP/product builds
and product post-login/service checks passed; the first product boot again
stopped during SI0 PMIC initialization, and an unchanged retry passed.

The 2026-08-20 CPU RAS qualification adds QEMU pseudo-fault generation for
correctable, deferred, and uncontainable CPU errors, a BQL-safe QEMU-to-SystemC
signal path, the AP CPER backing window, and SI0 per-core RAS records with the
four cluster fault IRQs. The `ras_cpu` QBox profile now covers Linux CPER
decode, 14 TF-A fault interrupts, ten consecutive corrected records,
rasdaemon, and SCP SSU transition to ERRC.

The 2026-08-20 safety-diagnostics qualification adds the QBox backend for
`./run_test.sh --machine apollo-qvp --bsp --test-profile
safety-diagnostics-tests`. The System FMU now preserves the error syndrome
after injection acknowledgement and implements count/threshold upgrade.
Dedicated GIC/MHU and NI-710AE leaf FMUs cover all eleven device-FMU and six
NI-710AE injection cases, propagate their configured parent records, and
retain critical/non-critical classification during SCP-firmware traversal.
The final run passed the SSU test and all 20 FMU tests. Evidence is under
`build/tests/20260820-145753-qbox-bsp-safety-diagnostics-tests/`.

The 2026-10-23 GIC-720AE/MHU-320AE extension adds functional AE register
behavior and MHU hardware fast channels. GIC SPI and local-interrupt error
states inhibit the backing GIC enable state until software performs recovery
and explicitly re-enables the interrupt. AP View0 and View1 MMIO now pass
through the SystemC wrapper and a private backend router; QEMU MemoryRegion
hints cannot install an alias that bypasses containment. The actual A720AE
test acknowledges INTID 105, observes spurious 1023 while contained, and
acknowledges 105 after recovery. SI CL0/CL1 retain their two independent GIC
backends; their source containment is not established by this AP test.

MHU FCE implements paired 32/64-bit payloads, group interrupt masks,
read-clear pending state and reset isolation. Cfg2 CMU1 and CMU2 expose
32 doorbells, one polled fast channel and a four-byte FIFO. See the
[Cfg2 register comparison](qbox-mhu320ae-systemc-spec-ko.md#cfg2-cmu1cmu2).
The SCP checks MBX_FCH_CFG0.FCGI_SPT before programming group interrupts.
SCMI Performance Fast Channels use shared memory polling. GIC/MHU leaf
FMUs add profile-specific records, protection controls,
one-shot keys, overflow/recovery and level propagation to the System FMU.

The October diagnostic run used 64 fast channels and local RAS on CMU1.
The channel-32 echo diagnostic was removed for Cfg2.
That AP4 full-system run passed basic Linux post-login checks, SSU 1/1 and FMU
20/20 diagnostics, FCE IRQ echo/read-clear, and local RAS CE/UC record recovery
with payload preservation. The provider CTest suite passed 70/70 tests.
October execution results, exact TRM references and remaining unsupported
features are in [the AE validation record](qbox-ae-gic720-mhu320-validation-ko.md).
Evidence is retained under `build/qbox-apollo-qvp/ae-20261023/`.

The subsequent [TRM gap investigation](qbox-ae-trm-gap-analysis-ko.md) records
two additional failing FMU probes: a fully enabled byte-enable KEY write is
rejected, and MHU errors from different mechanisms omit OF. GIC uses a
different OF/OFB rule, so that correction must preserve the profile contract.
The investigation also traces remaining detector inputs, SI containment,
RAS/IRQ routes and software recovery gaps. Earlier PASS results cover their
listed scenarios and do not establish complete AE or FMU conformance.

The [AE follow-up implementation](qbox-ae-followup-validation-ko.md) fixes
both reproduced FMU defects and adds timed command completion/timeout,
independent error wires, block-aware ERRUPDATE, libqemu view-aware routing,
SI backend containment wiring, GIC RAM diagnostics/GICT IRQs, MHU actual
RAM-fault containment and receiver-to-FMU reporting. SCP preserves fault
identity through partial ACK, refresh and notification-queue failure and
provides repeated FCE, mixed-fault and actual-RAM diagnostics. The installed
provider passes 73/73 CTests and the focused SCP host checks total 94 passes.
Full-system `ae-followup-20261023/guest-7` boots AP4 and SI CL1's four R82
CPUs, passes SSU 1/1, FMU 20/20, mixed-fault/recovery 3/3 and actual MHU RAM
faults 3/3. Eight FCE round trips cover operation before and after recovery;
31 concurrent Linux SCMI frequency queries complete without read errors or
new timeout warnings. The report separates these scenarios from remaining
CRC/PING/BIST, virtualization, physical protection and software-consumer gaps.

The [System/Root/NI FMU follow-up](qbox-system-root-ni-fmu-validation-ko.md)
extends the same hierarchy with fixed System input classes, detection/IRQ
gating, internal fault causes, counter escalation and one-shot SYS_KEY checks.
The NI model separates ERI/FHI/CRI, keeps per-node enables and RAS records,
and propagates both asserted and cleared levels to the System FMU. Its
firmware consumer distinguishes leaf source classes from parent escalation.
It also gives pending critical records priority over older queued noncritical
work, preventing a shared NI ERI/FHI snapshot from losing its critical report.
The installed provider passes 74/74 CTests and the SCP host checks pass 72 cases.
Full-system `fmu-hierarchy-20261024/guest-2` confirms all 20 individual legacy
FMU cases and two new hierarchy cases, with six unique fault notifications and
drained GSRs. Existing AE recovery and three actual MHU RAM faults pass; eight
FCE round trips and 42 concurrent SCMI queries complete without new timeout
warnings. The first runtime's two classification failures and their host
reproduction are retained with the final passing evidence.
The report records the executed tests and the unverified physical input/FHI
mapping and detector-network boundaries.

## Runtime Validation Profile Status

The repository now has a public non-Xen validation matrix for the Arm Zena CSS
v2.2 run-time integration scope:

- matrix source:
  `scripts/validation/validation/arm-zena-css-v2.2-non-xen.yaml`
- 15 non-Xen validation areas
- 14 public profiles
- 100 mapped actions
- Xen selectors excluded from scope
- semantic QBox coverage only for `platform-devices` transport/network checks
  and `crypto-extension`

The current public profile placement is:

| Profile | Image | CPU count | Coverage label | Current state |
| --- | --- | --- | --- | --- |
| `bsp-core` | BSP | 4 | identical | Standalone QBox implementation exists; FVP reference is optional comparison evidence. |
| `si-cl1` | BSP | 4 | identical | Standalone QBox implementation exists; FVP reference is optional comparison evidence. |
| `smcf` | BSP | 4 | identical | Standalone QBox implementation exists; FVP reference is optional comparison evidence. |
| `pfdi` | BSP | 4 | identical | Standalone QBox implementation exists; FVP reference is optional comparison evidence. |
| `pfdi-si-cl1` | BSP | 4 | identical | Standalone QBox SI CL1 PFDI and SI monitoring implementation exists; FVP reference is optional. |
| `safety-diagnostics-tests` | BSP | 4 | identical | Standalone QBox implementation exists; FVP reference is optional comparison evidence. |
| `cpuidle` | BSP | 4 | identical | Standalone QBox preflight exists; current-SHA final runtime is deferred. |
| `cpufreq` | BSP | 4 | identical guest contract | Standalone QBox preflight exists; current-SHA final runtime is deferred. QBox does not claim TCG execution-rate coupling. |
| `platform-devices` | product | 4 | semantic for transport/network | FVP and standalone QBox qualification pass; QBox records current provenance and does not require an FVP reference. |
| `trusted-services` | product | 4 | identical | FVP rerun and QBox enablement are deferred. |
| `crypto-extension` | product | 4 | semantic | FVP rerun is deferred; QBox must not compare FVP crypto-plugin wall time with QEMU TCG wall time. |
| `ras_cpu` | product | 4 | identical | Standalone QBox implementation exists; FVP reference is optional comparison evidence. |
| `hipc` | product | 4 | identical | Blocked on final FVP HIPC reference. |
| `mbpp` | product | 16 | identical guest contract | Blocked on isolated 16-CPU FVP and QBox prerequisites. The normal four-CPU lane is not applicable. |

Named QBox profile runs use the same public entrypoint as FVP runs, with an
additional required FVP reference:

```bash
./run_test.sh --machine apollo-fvp --bsp --test-profile cpuidle
./run_test.sh --machine apollo-qvp --bsp --test-profile cpuidle \
  --fvp-reference build/tests/<fvp-cpuidle-run>/summary.json
```

Do not treat the current implementation as a completed runtime-parity matrix.
The real final aggregate artifacts are pending Todo 23, including any final
`coverage.json` for 14 FVP plus 14 QBox results. Until Todo 23 completes, use
`.work/validation-plan/final-review-backlog.md` for the exact deferred and
blocked profile list.

The 2026-09-12 update reuses native QEMU SysTick devices for Cortex-M55,
including secure/non-secure banks and reset handling. Opt-in TF-M tests
passed for SysTick and TIMER0-3 in all four firmware stages (20 checks).
SI CL1 now uses 125MHz in both the CPU and Zephyr, confirmed by a live
CNTFRQ read. See [the implementation and evidence](timer/implementation-2026-09-12.md).

The 2026-07-22 timer ownership refactor keeps Apollo policy out of QEMU and
QBox core. QBox Platform now owns `arm_system_counter`, `host_gtimer`, the Arm
MMIO/SSE wrappers, and `qemu_arm_generic_timer_counter_bridge`. Each AP/SI
bridge creates an instance-local QOM proxy whose callbacks read and schedule
against the same SystemC CSS counter; it does not copy the count into an SSE
replica. Counter-change notifications are delivered on the owning QEMU
IOThread. QEMU provides only reusable Arm counter-provider hooks and the
optional non-secure CNTCTLBase capability. QBox core retains only generic
libqemu ABI-size negotiation and `MemTxAttrs.user` propagation. QBox
Platform's `qemu_timer_api` owns the clock, IOThread job, reset, IRQ, provider,
and snapshot C++ adapters over the low-level libqemu exports. Apollo addresses,
frequencies, frame policy, bridge implementation, and Lua wiring remain in
QBox Platform. The final live run registered the Linux MMIO timer at
125MHz, reached the root shell, and passed the strict timer snapshot and full
coverage audit under
`build/qbox-apollo-qvp/timer-boundary-strict-final-20260722/`.

The 2026-07-23 runtime A/B found that connecting the AP `ARMCPU` generic
timers to that external bridge delayed Linux clockevent wakeups even though
the guest still reported `arch_sys_counter` at 125MHz. The production Apollo
wiring therefore keeps AP CPU timers on native `cpu_arm_cortexA720AE` and uses
`ap_timer_counter_bridge` only for the AP REFCLK MMIO frames. The shared CSS
provider, SMD/SI views, and AP secure/non-secure REFCLK frames remain in place.
After this correction, ten 3-second guest-monotonic samples measured
3.090-3.120 seconds on the Yocto image and 3.060-3.080 seconds on the local
Buildroot image. Evidence is under `build/qbox-apollo-qvp/timer-ab/`.

The 2026-07-17 acceptance used the same `smoke` contract for local and Yocto
artifacts. `./local_build.sh qbox --qbox-unit-tests` passed all 33
QBox-platform component tests; `./yocto_build.sh` completed all 7,293 tasks.
Both full-system runs reached RSE, live SI CL0/CL1, Linux login and exactly
CPU0 through CPU3, with artifact-family validation, coverage audit, and
fidelity contract all passing. Evidence is under
`build/qbox-apollo-qvp/fidelity-4cpu-local-20260717/` and
`build/qbox-apollo-qvp/fidelity-4cpu-yocto-20260717/`. At that acceptance point
the planned same-artifact FVP differential was deferred because its automation
and executable/local FVP bundle were unavailable; it was not reported as a
pass.

The QBox `addrtr` component fixes descending DMI address translation and has a
regression for source `0x1000` mapped to downstream `0x100`. QBox CPU lifecycle
also keeps reset-held CPUs out of the SystemC quantum-keeper suspend set and
completes reset release on the target vCPU. The reset regression passed 50
consecutive runs; local-source full-system boot/coverage passed 5/5 and Yocto
`nexios-image` boot/coverage passed 3/3 through RSE, live SI CL0/CL1, TF-A,
OP-TEE, U-Boot, and Linux login. See
`doc/apollo-qvp-architecture-debt-validation-2026-07-16.md` for exact commands
and evidence paths.

The AP/SI non-secure MHU shared SRAM is address-visible in the AP view but
owned and initialized by SMD/SI0 before AP release. The implementing hardware
blocks preserve it across AP reset, and AP reset fan-out does not clear that
backing.
The post-review acceptance boot reaches Linux login and probes SCMI v2.0 with
the same vendor and firmware marker as the recorded FVP boot, without the
earlier `shmem_tx_prepare` warning and secondary SCMI response timeout.
SI0 secure transport initialization also preserves a valid request that AP or
SI CL1 posted before the completer started. This closes the trace-sensitive
first-PFDI-request race without changing the global quantum. SCP module tests
passed 77/77; trace-off local and rebuilt Yocto full-system runs each passed
3/3 with PFDI ready, four AP CPUs, SCMI v2.0, Linux login, and 49/49 coverage.

A subsequent 2026-07-17 focused comparison used the recorded FVP and QBox
RSE/SI0/SI1 logs. It fixed CC3XX identification-register writes so RSE keeps
`PIDR0=0xc1`, and traced the remaining SI1 PFDI timeout to virtual-time skew
between the separate SI0 and SI1 QEMU instances. The SI1 PFDI postbox now uses
the propagated TLM requester identity to hold only the issuing vCPU and its
quantum keeper until the real SI0 firmware marks the shared-memory channel
FREE. The channel slot is not treated as a CPU ID because CPU0 issues all four
initial setup requests. Two trace-off local runs and one Yocto provider/image
run passed without the four PFDI failure markers; coverage also passed. The
focused non-AP differential is complete. See
`doc/apollo-qvp-fvp-qbox-non-ap-pfdi-analysis-2026-07-17-ko.md`.

The follow-up same-Yocto-artifact whole-system comparison is also complete.
The live SI1 firmware now reaches its guest-owned RPMsg endpoint through real
AP/SI1 MHU peers, and AP reset preserves the SI1-owned HIPC SRAM. AP/RSE uses
the real MHU2 and RSE-ATU path by default; removing the temporary logical FIP
file alias restored FWU ABI 1.0 and the regular-state boot path. Combined-MHU
IRQ deassert ordering no longer produces the SI0 RX-channel warning. The
discovery profile now includes the CFG2 CMN-CYPRUS r3p0 graph, MMU-720AE
52-bit SMMUv3 profile, sixteen GICR frames, ITS collection entry size 2,
supported Cortex-A720AE TCG features, PL011 rev3, and zero-capacity FVP-style
placeholder disks. Local and rebuilt Yocto runs both pass with four CPUs,
Linux login, SI0/SI1 readiness, PFDI, RPMsg, FWU, and the coverage audit. See
`doc/apollo-qvp-fvp-qbox-yocto-system-log-comparison-2026-07-17-ko.md`.

The 2026-07-18 cold-initialization work replaced the default RSE SystemC
Strata access path with a single QEMU-local CFI01 MemoryRegion while retaining
the TLM target export for external initiators. Address-filtered profiling
showed 25.274 seconds in the cold QEMU-to-SystemC regular-access path. The
QEMU-local model keeps Apollo's aligned `0xff` compatibility erase, avoids
per-command ROMD topology churn, and coalesces block-backend writes by dirty
sector with timer/reset/migration flush boundaries. Local cold RSE handoff to
FWU Regular State fell from 32.792 to 6.940 seconds without a performance
pass/fail threshold. Local and Yocto cold/reuse runs preserve PS/ITS hashes,
and the same Yocto image passes FVP with the same measured-boot and U-Boot FWU
marker order. Those measurements used the legacy `qemu-cfi-local` default.
See
`doc/apollo-qvp-cold-initialization-profile-report-2026-07-18-ko.md`.
The temporary QBox initiator, QEMU CFI JSON, and Strata wall-time profiling
code used to make that decision was removed after the final clean runtime
check; the reusable repositories retain only the selected functional path.

The current QBox RD-Aspen primary-compute platform uses the Yocto-native QBox
provider and runtime helpers:

- `./yocto_build.sh --bsp`
- `./run_qbox_yocto.sh --headless --exit-after-pass`
- `scripts/run/run_qbox_apollo_fvp_full.py --runtime-child`

The earlier virtio profile coverage report lists 19 primary-compute blocks
passing static or runtime checks, including CPU/PSCI, DRAM, timers, GICv3,
ITS, PL011, SBSA watchdog, PL031 RTC, virtio-mmio block/net/rng, SRAM/SCMI
shared memory, SI remoteproc reserved memory, armv7 memory-mapped timer, DSU
PMU, RAS FFH, SMMUv3, MHUv3 SCMI transport, and SI remoteproc/RPMsg.

An RSE-oriented skeleton now exists at
`hsoc-stack/tools/qbox-platform/platforms/fvp-rd-aspen-rse/conf.lua` with the
private runtime engine behind
`scripts/run/run_qbox_apollo_fvp_full.py --runtime-child`. It uses the existing
QBox `RemoteCPU` Cortex-M55 wrapper so the CPU-local NVIC/SCS window remains
inside the M-profile CPU process, and it records file-backed per-console logs
plus `result.json`. Limited CC3XX, DTCM/ITCM alias, DMA350, RSE system-control,
ATU, LCM/OTP, KMU, Integrity Checker, host PPU, RSE Strata boot-flash,
AP handoff host windows, and RSE-SI MHUv3/SCMI SystemC/TLM models now let the
generated RSE ROM pass the earlier `0x501541c4` CC3XX Data Abort, complete the
observed BL1_1 DTCM/ITCM erase/fill writes through DMA350, and progress
through RSE system-control, ATU register programming and translation, LCM/OTP
reads, KMU random-delay reads, BL1_2 decrypt/validate, BL2 entry, PSA Crypto
initialization, SI CL0 load, SI CL0 key-hash validation, SI CL0 post-load,
RSE-SCP SCMI init, AP BL2 load, AP ATU programming, RSE runtime image load, AP
power-domain SCMI success, RSE runtime chainload, modeled AP0 reset release,
and AP BL2 secure-console output. The LCM/OTP model exposes the generated
`rse-otp-image.img` at the TF-M-visible LCM OTP window, uses the active TCI
mode value, writes OTP updates to a private image, and locks later OTP writes
after secure provisioning. For v2.3 Baremetal with persistent RSE flash, the
runner keeps the writable OTP beside the flash so TF-M sees the matching
rollback counters on the next launch. Ephemeral runs use a per-run copy.
The RSE TCM model now
defaults CPU0 DTCM aliases to the same
backing store after GDB proved the split alias path made CC3XX hash DMA read
stale `0xa4093822` TRAM-fill data from `0x34003820`. The latest focused
regression fixes shared-memory fd reporting, fd-backed QEMU RAM aliases, and
QEMU DMI granted-access preservation: the byte-store, shared-memory byte-store,
shared-memory external-write, and remote Cortex-M55 DMI byte-store tests now
pass. RSE-local CC3XX/KMU, RSE-local boot flash, and RSE ITCM/DTCM/VM DMI now
default on for short-timeout iteration. The current AP-RSE bridge path maps
AP secure mailbox requests through `ap_s_to_rse` and responses through
`rse_to_ap_s`; RSE MHU0/MHU2 receiver interrupts now route to TF-M IRQs
41/45, and the SI CL0-to-RSE receiver routes to IRQ 139. A 2026-05-24 GDB
sample proves AP writes reach RSE MHU2, TF-M clears the receiver channels,
and RSE MHU2 replies back to the AP mailbox. Additional GDB snapshots now
cover QBox host threads, TF-M/RSE, SCP-Firmware symbols, AP TF-A BL31 PFDI,
AP OP-TEE initialization, and the AP/Linux GDB target. Current runtime
evidence records SI CL1 and SI CL0 RAM-load/key-hash/post-load success, SI ATU
regions 0..16, `RT_0`, `SCMI Comms subscribed to power state notifications`,
RSE measured-boot markers through `BL_33`, AP TF-A BL31 runtime services,
Linux login, and file-backed post-login driver/module probes. Short GDB
samples remain intentionally bounded and may stop before Linux, but the AP
BL31 RAS trap is no longer the active blocker. Targeted TF-M branch traces now
prove static-boundary
setup and `tfm_core_init()` both return successfully after the MPC reset-value
offset fix and DMA350 ID-register fix; the remaining TF-M blocker is a later
secure partition panic. The current GDB split attributes the first panic to
ITS when boot-flash DMI is enabled, but proves the storage-safe path with
`QBOX_RDASPEN_BOOT_FLASH_DMI=false` progresses past ITS and now fails in TF-M
Protected Storage: `ps_system_wipe_all()` succeeds, while
`ps_system_prepare()` returns `PSA_ERROR_GENERIC_ERROR`. That blocker is
superseded by the AP-RSE bridge/IRQ and storage-safe marker runs for the
current default path.

The 2026-05-25 GDB split shows the current pre-Linux AP sample is in the
expected U-Boot authenticated-variable provisioning path, not an unknown Linux
entry failure. AP CPU0 resolves to the SE-Proxy secure partition
`mhu_v3_x_doorbell_read()` while `secure_storage_ipc_set()` waits for an RSE
Protected Storage response, and the paired RSE/TF-M sample is in
`CMU_MHU2_Receiver_Handler()` receiving the matching AP secure-service
transaction. The debug helper now includes TS SP symbol/source discovery and
per-run SE-Proxy/SMM Gateway load-base handling for this class of issue. A
later bounded run proves this was not a persistent secure-storage hang:
`build/qbox-fvp-rd-aspen/rse-secure-storage-bounded-20260525-v1/` reaches
Linux login and completes the post-login driver probe with `passed=true`.
The full V004-style run
`build/qbox-fvp-rd-aspen/rse-v004-full-postlogin-20260525-v1/` rebuilds the
required QBox targets, boots the RSE-oriented path to Linux, records all RSE
boot/SCP handoff/measured-boot/Linux marker groups true, and completes the
same post-login driver probe with blocker `none`.
The runner also has a bounded secure-service post-login probe. Current evidence
`build/qbox-fvp-rd-aspen/rse-t065-secure-service-probe-20260525-v1/` proves the
probe path and records the current gap: PSA IAT/ITS/PS test binaries are
present but timeout, while `ts-service-test` and `uefi-test` are absent from
the active rootfs and secure-console logs still report SE-Proxy/SMM Gateway
errors.
The file-backed V007 FVP comparison
`build/qbox-fvp-rd-aspen/rse-v007-fvp-qbox-compare-20260525-v1/comparison.json`
now passes against
`build/fvp-boot-logs/rse-v007-fvp-verbose-20260525-v1/`, with no FVP-observed
RSE boot, RSE/SCP handoff, measured-boot, or Linux markers missing in QBox.
The direct primary-compute path also remains available through
`build/qbox-fvp-rd-aspen/direct-v008-primary-compute-20260525-v1/`.
The latest RSE short-timeout diagnostics classify pre-AP PC traces through the
TF-M BL1_1 map as shared CC3XX/CFI work instead of generic platform timeouts.
The QBox CC3XX model processes AES, hash and CMAC DMA in chunks of up to
1024 bytes. Each AXI transfer ends at the next 4 KiB boundary so a descriptor
can span adjacent SRAM banks. With the v2.3 reference inputs, RSE BL1
validated and decrypted the signed BL2 image and transferred control to BL2.
The separate Protected Storage PS403 run reached UID 21 cleanup.
The FWU preflight helper
`build/qbox-fvp-rd-aspen/fwu-inspect-20260525-v2/` now records the static CFG2
Secure FWU baseline: RSE/AP flash raw sizes match the generated media, primary
slots are populated while secondary slots are zeroed, AP metadata is version 2
with active bank 0 and five images, and VirtIO block 1 contains `fw.cap`
matching the generated capsule image. This is only preflight evidence; capsule
application, bank-1 boot markers, and cross-reboot writeback persistence remain
open.
The 2026-07-18 Apollo reset qualification advances this boundary without
closing the A/B lifecycle. RSE SYSCTRL software reset now resets the live RSE,
SI0, SI1, AP reset-owned state, local crypto, NI-710AE policy, and MHU frames.
AP cold reset and full-system reset use separate target lists so the AP core
PPU power-on load pulse cannot reset its own PPU state. The Yocto FWU probe now
reboots RSE TF-M, SI0 SCP, SI1 Zephyr, TF-A/U-Boot, and Linux a second time
without the earlier NI-710AE abort or early AP-to-RSE MHU deadlock. However,
the copied capsule remains visible in the per-run ESP while U-Boot still boots
Regular State without `FWU: Updating`, RSE image 1, `FIP_B`, or Trial State.
That observation applies to the July image. With v2.3 Cfg2, U-Boot finds
`partial-fw.cap` and reports three payloads. On the old QVP model, retained
SMCF interrupts reached SI CL0 during reinitialization and SCP stopped in
`duplicate_event`. Full reset now invalidates outstanding DMA frames and
clears all five SMCF MGIs before resetting the SI interrupt controllers.
The [partial FWU test](../qa-tests/tests/ap/security/test_fwu.py) tracks
the selected banks and ESRT entries across boots on private media.
The Cfg2 run completed two installations of the same signed capsule, with
Trial and Regular boots on B and then A. SI execution still uses the local
loader inputs. The bank transitions do not prove execution of new SI code.
The coverage audit now records RSE fidelity labels from RSE-oriented
`result.json`; the current V004 audit has no missing labels and explicitly
keeps `mhuv3`, `rse_sacfg`, and `rse_nsacfg` as fidelity debt.
RSE FVP defaults for `VMADDRWIDTH`, reset syndrome, CPUWAIT, and DMA boot
enable are now exposed through Lua/CCI parameters and covered by
`rse_sysctrl-tests`; the short T024 smoke records `VMADDRWIDTH=18` as a
`0x40000` VM window.
Boot-media unit coverage now directly tests the read-only ROM load path,
RSE Strata flash loader path, LCM OTP image load, and provisioning bundle
offset load. Focused OTP/NVM coverage now also tests LCM OTP file writeback
and lock-after-provision behavior; a bounded runtime shows the copied OTP image
changes while the deploy OTP image remains untouched.
The Strata flash model now has optional per-run `backing_file` write-through
for program/erase mutations, and the RSE runner enables it only for copied
writable RSE/AP flash images. This is the T076 persistence plumbing
prerequisite; full Secure FWU remains open until the runtime proves RSE image
1, TF-A `FIP_B`, U-Boot `Trial State`, and persisted metadata in one bounded
run. The optional RSE ATU translated-DMI path also now rejects partial
downstream DMI grants unless the clipped upstream range covers the entire TLM
request span, preventing short downstream windows from becoming over-broad
host-window aliases. It also rejects negative add-value mappings that would
underflow physical address zero. The first short post-fix FWU probe uses a
180-second cap and times out
before Linux login, so it sends no capsule commands and leaves the inspected
FWU banks in their initial active-bank-0 state. A matching GDB sample shows
RSE BL2 still reading/copying the SI CL0 image from Strata flash while AP CPU0
is parked at TF-A BL2 entry, narrowing the next short-cap blocker to first-boot
RSE flash-read/copy latency before any Linux/FWU capsule stage starts.
The latest all-target short GDB snapshot
`build/qbox-fvp-rd-aspen/gdb-fast-linux-current-20260525-v1/` confirms the
generated debug environment remains usable for QBox host, TF-M/RSE, AP target
attachment, SCP-Firmware source/symbol inspection, and SI CL1 symbols. In that
bounded run Linux has not started: RSE TF-M runtime is halted below
`tfm_spm_partition_psa_panic()`, AP CPU0 is in TF-A BL2
`mhu_v3_x_doorbell_read()`, and SCP-Firmware still has no live CPU GDB target
because the active path uses the SystemC/TLM SCP service model.
The follow-up range-limited DMI snapshot
`build/qbox-fvp-rd-aspen/gdb-ranged-dmi-writeback-20260525-v1/` avoids the
full-flash DMI side-effect issue by exposing only primary image slots through
read-only DMI (`0x7000:0x260000` for RSE flash and `0x7000:0x240000` for AP
flash). That bounded run reaches AP BL31, OP-TEE, U-Boot, and Trusted
Services within the short GDB cap. RSE/TF-M is sampled in
`Driver_FLASH0_ProgramData()` below ITS flash filesystem writes, while AP
SE-Proxy is waiting for the RSE secure-storage response over MHUv3; this
shows storage writes are back on the SystemC CFI path rather than hidden by
DMI.
`build/qbox-fvp-rd-aspen/gdb-login-keepalive-all-targets-20260525-v1/`
captures the reusable all-target GDB view after Linux is running: TF-M/RSE is
in `psa_wait_thread_fn_call()`, AP/Linux CPU0 is in
`d_alloc_parallel+336`, AP CPUs 1-3 are in `cpu_do_idle()`, QBox host
SystemC/QEMU threads are sampled under host GDB, and SCP-Firmware remains
symbol/source-only because the active path uses the SCP service model. The
secure console still records an SE-Proxy panic and SMM Gateway busy/PK-read
errors, so secure-service fidelity remains open even though it no longer
blocks AP Linux boot.

Important caveat: coverage success means the tracked Linux-visible surface is
covered by current checks. It does not prove full FVP equivalence for reset
behavior, firmware side effects, safety diagnostics, error injection, power
management, or all IP registers.

The 2026-07-16 four-CPU fidelity sequence has completed I0 through I6. The
active GPEX test profile has since been re-qualified by the Apollo
GIC-720AE/ITS gate. Its current F3 r5 result
`.omo/evidence/apollo-gic-its/final/F3/cycle2/run-current-r5/result.json`
has SHA256
`db8e74ebdc13c27eb9ba61bde2b2f3d0e2ae181cd93f94c5f477e763817ff8e5`.
It records a bounded PASS only after the immutable FVP reference gate, QBox
build, Task9 runtime, Task10 boundary comparison, and cleanup passed; r5 did
not start FVP.

The 2026-09-12 QVP topology adds native QEMU GPEX root ports with Gen5
maximum capabilities: x4 + x4 + x2 + x2, with only x2 group 2
optionally split into x1 + x1 at boot. This user-selected generic model
replaces the proposed Synopsys controller/PHY implementation; it is not
physical Zena PHY parity. Per-requester PCI DMA follows the existing
SystemC SMMUv3 path. See [configuration and validation](pcie/qemu-gen5.md)
for the current results and endpoint link-speed limitations.
An opt-in [RC–EP loopback](pcie/rc-ep-loopback.md) adds a virtual EPC
for single-Linux endpoint-framework tests, separate from PHY fidelity.
An optional [NVMe SSD](pcie/nvme.md) reuses the QEMU NVMe controller and a
persistent raw image below fixed x2 group 3, through the same SMMU/ITS path.

The historical positive PCIe IRQ evidence below is QBox-only. The opt-in profile instantiates
one `virtio-net-pci` endpoint at `0000:00:01.0` with requester/ITS DeviceID
`0x0008`, SMMU SID `0x0040`, ITS translator `0x20850040`, and Apollo
collection-entry size 2. MSI-X selects virq 34 and shows a normalized
PCI-MSIX EventID `0x1` -> ITS-MSI physical hwirq `0x2001` (8193) -> GICv3
hwirq `0x2001` chain. The same endpoint under `pci=nomsi` uses INTx VIRQ 32
and GICv3 hwirq `0x14d` (333). The companion virtio-mmio control uses SPI
hwirq 293 and records a positive SPI delta with zero selected PCI vector
delta. The evidence includes CPU0/CPU1 affinity movement, CPU1-offline
fallback, replay, and cleanup restoration.

FVP device equivalence remains unavailable. The current Task10 boundary
comparison
`.omo/evidence/apollo-gic-its/final/F3/cycle2/run-current-r5/boundary-comparison.json`
has SHA256
`131f94749f1aa39243e19d8605c6b32b019a0e65cf5348a3f261754bf0cf676f` and
contains 24 semantic rows: four FVP `UNSUPPORTED` rows and twenty QBox
`PASS` rows, with `device_equivalence=NOT_COMPARABLE`. The immutable FVP
reference gate is
`.omo/evidence/apollo-gic-its/final/F2/cycle2/integration-current/fvp-reference-gate-current.json`
with SHA256
`5ceb377244eb0e4fddd6e4346a701fa1a75185d0dc689d2e396c917cb3549a82`.
Downloaded Fast Models 11.31.25 components and configuration exist. The gate
is PASS, but FVP PCIe/ITS qualification is `UNSUPPORTED`: it records that the
packaged FVP applies the PCIe/ITS configuration, but the
first AP-visible ECAM read at `0x10040000000` raises the EL3 SError tuple
`ESR_EL3=0x00000000be000211`, `ELR_EL3=0xffff8000807d08f0` before endpoint
enumeration or MSI-X/ITS delivery. It does not prove FVP physical ITS delivery
or QBox/FVP device parity. Profile-v4 manifest SHA256 is
`d0fd532fc4e07edbe02d62ae06cb6afb84663b69cdf0f139729bc3a3f65cf03b`; AP-map
SHA256 is `ffcc45eaf34a271d4a4f4c6a22d7a12e2204bf045ea92109aebe64433bdcd3bd`.
The FVP binary is prebuilt and source-unavailable; the v2.2 Arm Zena CSS
release-note line `PCIe configuration is excluded.` is historical context only.

The 2026-09-11 Apollo FVP boot reproduced an ECAM-time EL3 SError with
`ELR_EL3=0xffff8000807d0c50` in `pci_bus_read_config_dword`. The FVP Linux
DTS and TF-A cfg1/cfg2 HW_CONFIG now disable PCIe4 by default. This is a
boot mitigation, not PCIe qualification; QVP PCIe wiring is unchanged.
See [the recovery report](qbox/fvp-pcie-boot-recovery-2026-09-11.md) for
firmware DT ownership, runtime evidence, and explicit PCIe opt-in steps.

Known runtime risk: one r3 freerunning RSE/SCP readiness ordering failure
exists. Quiet same-input r4 and current-source r5 pass, but no retry wrapper,
fixed sleep, or source synchronization change was added; the supported cause
is not causally confirmed.
I5 adds an opt-in QBox test profile that fans the real SMMU event-queue line
to its existing GIC sink and a separate FMU observer. Component evidence
proves FMU record/IRQ, SSU escalation, write-one-to-clear, recovery, disabled
no-side-effect behavior, and ordered JSON output. This observer is explicitly
test instrumentation; it is not a claim that RD-Aspen physically routes the
SMMU event queue into a NI-710AE cluster FMU.
I6 closes the selected model-owned ABI recovery slice. The MHUv3 SCMI/PFDI
completer now rejects a message shorter than the SCMI header or larger than the
channel capacity with `SCMI_PROTOCOL_ERROR`, returns the channel to FREE, and
does not execute protocol side effects. The same component test proves that a
valid PFDI request succeeds immediately afterward. It also proves bounded
handling of an invalid RPMsg descriptor followed by a successful corrected
descriptor and doorbell. PSCI and FF-A negative semantics remain firmware-owned
and are not synthesized in QBox.

## Cfg2 GIC-720AE 동작과 검증

Apollo QVP의 AP View0는 SCP가 관리한다. View1의 비보안 접근은 DS=0에서
그룹 활성화 비트 중 EnableGrp1NS만 읽거나 변경할 수 있다. SCP가 전원을
켜고 View를 할당한 뒤 AP만 리셋하면 PWRR과 소유권이 유지된다. 이 순서가
깨지면 BL31에서 ProcessorSleep을 지워도 GICR_WAKER가 0x6에 머문다.
QBox에서 ChildrenAsleep과 FLUSHR 완료는 가상 시간 한 틱 뒤에 관측된다.
GCI의 물리 전원 지연과 스트림 오류 검출은 검증 대상에 포함되지 않는다.

| 비교 항목 | Apollo FVP 11.32.5 | Apollo QVP |
| --- | --- | --- |
| U-Boot 비보안 GICD_CTLR | `0x10` | `0x10` |
| Linux 비보안 GICD_CTLR | `0x12` | `0x12` |
| Linux GICR_CTLR / GITS_CTLR | `0x1` / `0x3` | `0x3` / `0x80000001` |
| GICD_TYPER / TYPER2 | `0x017f041e` / 0 | `0x017f041e` / 0 |
| GICD·GICR·GITS IIDR | `0x0702143b` | `0x0702143b` |
| GICR_TYPER CPU0 | `0x040000f7` | `0x000000b7` |
| GITS_TYPER | `0x4bf700026f33` | `0x4b3700026f33` |
| Linux ITS Device / Collection / vPE 엔트리 | 8 / 2 / 8바이트 | 8 / 2 / 8바이트 |

Linux에서 두 모델 모두 LPI와 ITS를 활성화했다. GICR_CTLR.CES와
GITS_CTLR.ImDe·Quiescent의 읽기 값은 다르다. QVP는
[GIC-720AE TRM의 CES 값](gic-720ae/0124-GICR_CTLR-Redistributor-Control-Register.md)을
유지하며 VSGI와 MPAM을 광고하지 않는다. 물리 LPI 설정 변경은 INVLPIR,
INVALLR, SYNCR로 처리한다. Linux는 RVPEID도 DirectLPI로 표시하므로
이 로그만으로 SETLPIR와 CLRLPIR 지원 여부를 판단할 수 없다.
ITS의 4바이트 ITT와 8바이트 vPE 형식은 모델 내부에서 사용한다.
vPE 테이블 주소는 36비트이며 개별 이벤트의 doorbell 변경은 지원하지 않는다.

[scripts/build/run_qemu_gic720ae_qtests.sh](../scripts/build/run_qemu_gic720ae_qtests.sh)의
`arm-gicv3-ext-range-cpuif`는 MBI로 발생한 SPI를 DPG 설정에 따라 다른 PE가
수신하는지 검사한다. `arm-gicv4-1-direct-lpi`는 pending 상태에서 마스크
전환과 전원 그룹 전이를 확인한다. [Cfg2 게스트 시험](../qa-tests/tests/ap/devices/test_cfg2_gic.py)은
두 제품 이미지에서 AP MMIO와 타이머, IPI 및 실제 디스크 읽기의 SPI를 확인한다.

## Initial IP Matrix

| IP / Block | Current QBox Direction | Fidelity Target | Primary Evidence |
| --- | --- | --- | --- |
| Cortex-A720AE Primary Compute | QEMU/libqemu CPU model with default four-core SMP and opt-in sixteen-core/four-cluster PSCI/SCMI lifecycle; AArch64-only EL0 and supported QARMA3/FGT/ECV/PAN/WFxT profile | Preserve the verified 1..16 topology and exception/timer routing; keep unsupported MTE/AMU/MPAM explicit | `.config.yaml`, FVP DTS, `arm-zena-css/documentation/overview.rst`, FVP/QBox 16-core logs |
| DSU-120AE / DSU PMU | Aff2-shared six-counter A720AE system-register bank; four Linux PMU sources and events `0x2a`/`0x2b` are schedulable | Add traffic-driven counting and overflow SPI behavior without regressing the verified programming model | `arm-zena-css/documentation/design/components.rst`, FVP/QBox `perf stat` logs |
| GIC-720AE / GICv3 / ITS | AP multi-view, MBI, DPG, LPI invalidation, ITS and redistributor power control. SI physical SPI mux, ESPI and EPPI | SI LPI, VSGI, MPAM, detector timing and full virtualization remain outside coverage | [Cfg2 guest tests](../qa-tests/tests/ap/devices/test_cfg2_gic.py), [AE follow-up](qbox-ae-followup-validation-ko.md) |
| CMN-CYPRUS | SystemC CFG2 r3p0 6x4 XP and child-node discovery graph | Preserve FVP-visible revision and topology discovery | SI0 firmware logs, FVP/QBox differential, component tests |
| SMMUv3 | SystemC MMU-720AE profile with 52-bit internal PA walk and 32-bit SID advertisement | Maintain PCI bus, memory links, IRQs, Linux driver behavior, and FVP discovery signature | FVP DTS, Linux runtime driver probe, component tests |
| PL011 UART | Reusable QBox UART configured as revision 3 on Apollo | Console compatibility, interrupt behavior, backend behavior, stop semantics | FVP config, QBox backend docs, Linux console logs |
| SBSA watchdog | QEMU model | Linux watchdog probe and reset behavior where practical | FVP DTS, Linux probe logs, Arm SBSA watchdog docs |
| PL031 RTC | QEMU model | Linux RTC behavior and IRQ compatibility | FVP DTS, Linux probe logs, Arm PL031 docs |
| UFS and virtio | UFS sysbus host, LU0 GPT, BootLU0/1, capsule LU and RPMB on QVP Baremetal. Virtio block 0–3, net and RNG retain their original routes. | UFS is a QVP extension | [QVP UFS boot](#qvp-ufs-boot) |
| DesignWare APB I2C/SSI/UART | Functional SystemC/TLM models in the QVP AP RoS expansion window: six `dw_apb_i2c` controllers with AT24-style EEPROM targets, four `dw_apb_ssi` loopback-capable SPI controllers, and four paired `dw_apb_uart` controllers | Support Linux `i2c-designware-platform`, AT24 EEPROM sysfs access, `dw_spi_mmio` with `spi-loopback-test`, and `8250_dw` paired UART traffic; DMA, target-mode I2C, advanced SSI protocols, modem pins, and complete RTL timing remain unmodeled | `doc/dwc/`, Linux bindings/drivers, QBox component tests, AP map audit, opt-in `--dwc-peripheral-probe` runtime result |
| MHUv3 / MHU-320AE | Paired doorbells/FCE, group/read-clear IRQs, latent RAM fault containment and receiver-to-FMU events, functional scrub/Q-channel, optional local RAS | FIFO/security banking, physical ECC/lockstep/CRC, power-controller Q-channel wiring and local RAS guest IRQ routing remain unsupported | [AE follow-up](qbox-ae-followup-validation-ko.md), MHU-320AE r0p1 TRM, Linux/Zephyr/RSE evidence |
| Safety Island CL0/CL1 | Live SI0 SCP and SI1 Zephyr CPUs with PFDI and guest-owned HIPC/RPMsg endpoint | Preserve boot, shared memory, MHU, OpenAMP, reset, and peer-failure behavior | Zena Safety Island docs, Zephyr DTS, remoteproc logs |
| RSE / System Management Block | Skeleton starts RSE ROM through RemoteCPU; limited CC3XX, DTCM/ITCM alias, DMA350 fill and ID registers, RSE system-control, ATU translation/DMI, LCM/OTP, KMU, Integrity Checker, RSE Strata boot flash, AP/SI host windows, host PPU, AP-RSE/RSE-SI/AP-SI MHUv3 frames, and RSE-SI/AP-SI SCMI service remove the previous `0x501541c4` Data Abort, BL1_1 DMA erase/fill timeout, `0x58021100` reset-syndrome fault, first ATU programming gap, untyped KMU/Integrity Checker placeholders, BL2 decrypt/validate gaps, first BL2 host-window gap, PPU polling loop, SI CL0 AES-KW unwrap failure, host ATU placeholder gap, RSE-SI MHU init failure, AP reset-release blocker, AP-RSE MHU channel-count failure, AP SDS warning, AP image-authentication blockers, AP timer abort, AP-SI SCMI MHU abort, the RSE VM DMI encrypted-IV mismatch, TF-M `tfm_core_init()` static-boundary/DMA init failures, the ITS/PS storage blockers in the storage-safe path, and the TF-M NS mailbox local-MHU fault. Current defaults enable RSE-local KMU/CC3XX, RSE-local boot flash, and RSE ITCM/DTCM/VM DMI. The AP-RSE secure mailbox now uses real AP/RSE doorbell peers and the RSE-ATU/AP-flash route, reaches the FVP RSE runtime SCMI subscription marker plus measured-boot markers through `BL_33`, reports FWU ABI 1.0, and boots in regular state. | Add secure-service userspace tests and preserve host SCR/PPU/MHU/shared-memory semantics before any further ATU or host-SRAM co-location. | Zena RSE docs, TF-M artifacts, FVP logs, `doc/spec/rse-qbox/evidence.md` |
| FMU / SSU / SBISTC / SMCF / RAS | AP CPU CE/DE/UC injection, TF-A CPER publication, Linux estatus decode, SI0 per-core UC records, cluster IRQs, FMU/SSU propagation and per-core SBISTC watchdogs with DEADLCK and EQ_FAIL inputs | Extend remaining documented safety-IP records and fault classes | [Arm SBISTC design](../arm-zena-css/documentation/topics/design/sbistc.md), [Cfg2 results](plan/apollo-qvp-v2.3-design-audit-ko.md#sbistc-results) |
| PFDI | Live SI CL1/SI0 messaging, per-CPU ready marker, secure pending-mailbox preservation, malformed-length recovery, reset-time cancellation, peer-offline hold, and requester-aware cross-instance deadline handling | Add exhaustive fault-injection and reconnect ordering | Zena PFDI docs, Linux/Zephyr/SCP code, FVP/QBox differential and component/runtime logs |
| Power/performance control | AP-visible behavior only | Model SCMI-visible power/performance contracts before low-level PPU fidelity | Zena power/performance docs, SCMI logs |

## Implementation Workflow

For each IP:

1. Create an evidence note:
   - local Zena docs and line references
   - official Arm doc/TRM URL and version
   - matching FVP DTS nodes, FVP parameters, boot log lines
   - existing QEMU/SystemC implementation candidates and license notes
2. Define the compatibility target:
   - register ranges and reset values
   - IRQ lines and polarity/trigger semantics
   - DMA/TLM transactions and DMI behavior
   - CCI/Lua parameters
   - Linux, firmware, or Zephyr observable behavior
3. Implement the narrowest useful model:
   - prefer existing QBox/libqemu patterns
   - use the QBox C++17 build standard and SystemC/TLM conventions
   - keep Lua platform object names and bindings stable when possible
4. Validate in layers:
   - compile target
   - unit/component test or focused runtime test
   - static map validation
   - QBox boot and `--post-login-probe`
   - coverage audit
   - FVP-vs-QBox log comparison where relevant
5. Update status:
   - QBox platform README or implementation note
   - this document's IP matrix
   - generated verification report under `build/qbox-fvp-rd-aspen/`

## Validation Commands

Use these before claiming progress:

The native provider runs only qbox-platform unit tests by default in
`do_check`, between compilation and installation. `QBOX_CORE_TEST_DIRS`
defaults to empty; core suites can be enabled with this space-separated list.
Core execution can
be narrowed further with `QBOX_CORE_TEST_REGEX` in `build/conf/local.conf`.
See the Apollo platform README for defaults and examples.

```bash
python3 -m py_compile scripts/run/run_qbox_apollo_fvp_full.py scripts/run/qbox_apollo_runtime.py
git -C hsoc-stack/tools/qbox-platform diff --check
git -C hsoc-stack/tools/qbox diff --check
python3 scripts/test/validate_qbox_apollo_fvp_full_map.py
python3 scripts/test/audit_qbox_core_boundary.py
./yocto_build.sh qbox-apollo-qvp-native -c compile
source layers/poky/oe-init-build-env build
bitbake qbox-apollo-qvp-native -c check -f
make -C hsoc-stack/components/system_mgmt/scp-firmware -f Makefile.cmake \
  mod_test BUILD_PATH=<repo>/build/tests/scp-firmware-unit
./run_qbox_yocto.sh --headless --exit-after-pass --timeout 600 --out-dir build/qbox-apollo-qvp/<run-id>
python3 scripts/test/audit_qbox_apollo_fvp_full_coverage.py --result-json build/qbox-apollo-qvp/<run-id>/result.json --output build/qbox-apollo-qvp/<run-id>/full-coverage-audit.json
```

For Arm FVP comparison, use non-interactive, file-backed FVP logging rather
than relying on tmux screen state.

### Yocto unit-test verification (2026-09-09)

The provider now enables tests by default and builds separate platform and
selected-core aggregates. Platform UART target names have an `apollo-`
prefix to avoid collisions with the corresponding core tests. Selection
uses native CMake directories and CTest regex filtering, not a new runner.

- Full native recipe: `./yocto_build.sh --keep-conf qbox-apollo-qvp-native`
  passed configure, compile, check, install, and sysroot population.
- Final default CTest results: platform **55/55 PASS** (46 model, 5 UART,
  3 four-CPU timer, 1 selection-config regression); core **14/14 PASS**
  across Monitor, signal injector, I2C, SPI, and UART suites.
- Selection verification used `QBOX_CORE_TEST_DIRS = "components/i2c
  components/spi"` and `QBOX_CORE_TEST_REGEX =
  "^(dw-apb-i2c-tests|dw-apb-ssi-tests)$"` through a temporary BitBake `-R`
  configuration. Only those core suites were configured, and only the two
  matching tests ran: **2/2 PASS**, while platform tests remained **55/55
  PASS**. `local.conf` was not modified; the final build restored defaults.
- Invalid directory selections are covered by the CMake regression test.
  A separate unmatched-regex check exited nonzero with `No tests were
  found`, as required. Diff whitespace checks and the core boundary audit
  passed.
- Evidence: `build/qbox-unit-tests/20260909/`, including
  `final-default-build.log`, `selected-build.log`, `no-match.log`, and
  separate `final-default/` and `selected/` CTest logs, inventories, JUnit
  XML, and CMake caches.

This verifies native recipe/unit-test behavior, not a new guest boot or
full-system FVP comparison. Unselected core suites were not run.

### Expanded core coverage and five-second policy (2026-09-09)

The subsequent default selection is `components sync utils qbox`, with
`QBOX_CPU_TEST_ARCHS = "aarch64"`. CPU matrix cases use
`multithread-freerunning`, CPU counts 1/2/4, and `quantum_keeper`; dedicated
CPU regressions retain their own parameters. The native configuration
registers 88 core cases, including 38 AArch64 CPU cases, and no
Hexagon/RISC-V CPU cases. Python binder remains disabled; macOS-only tests
and the unregistered synchronization checker are not runtime coverage.

The selection helper now lives in QBox core and is shared by standalone
QBox and the overlay. Enabling the larger suite exposed and corrected
embedded-source include paths, an out-of-scope Keystone patch command,
CPU tests silently omitted by an unset `keystone_FOUND`, malformed icount
command arguments, and the missing FSS runtime-helper build dependency.

An initial native execution passed the first 49 non-CPU cases, then timed
out after `aarch64-simple-write-test` printed the SystemC stop message.
The suite was interrupted to avoid repeating the shutdown hang. That hang
was **not fixed**: the user's subsequent policy excludes tests taking five
seconds or longer.

A per-process-group five-second timing probe measured all 143 registered
commands (55 platform + 88 core), keeping raw exit codes separate from
CTest verdicts. It identified 26 slow core cases: the router cache benchmark
and 25 CPU cases. The recipe exclusion regex matches exactly that set.
The retained set is 55 platform + 62 core cases, including 13 AArch64 CPU
cases. Exclusion is not a PASS for those 26 cases, and the timing policy
requires remeasurement for different hosts or CPU matrices.

Expanded evidence is under `build/qbox-unit-tests/20260909-expanded/`:
`initial-configure-failure.log`, `first-runtime/`, `all-inventory.json`,
`profile_5s.py`, `timing-5s.jsonl`, and the final recipe/test logs.

Final stable-source command:
`./yocto_build.sh --keep-conf qbox-apollo-qvp-native` — **PASS**, including
compile, `do_check`, install, and sysroot population. See `stable-build.log`
and `final/` in that evidence directory. CTest verified **55/55 platform**
and **62/62 core** cases; the largest individual durations were **1.106s**
and **3.602s**, respectively. `qbox-core-unit-tests.excluded.list` records
the 26 excluded cases. Diff whitespace checks and the core boundary audit
also passed. No guest boot/FVP comparison was performed in this change.

### Unit-test stability follow-up (2026-09-09)

The subsequent repeat investigation fixed the PL061 test's asynchronous
reset-completion race and quarantined the UART closed-writer and managed
timer-wake tests for intermittent post-simulation shutdown hangs. The
native default now runs 55 platform and 60 core cases, with 26 slow and
2 unstable cases excluded separately. Canonical provider build/check passed;
final 120-second-bound repetitions passed PL061 100/100, platform 275/275,
and selected core 300/300. See
[the Korean stability report](qbox/unit-test-stability-2026-09-09.md) for
failure evidence, source changes, exclusion policy, and remaining gaps.

## Research Rules


- Browse or otherwise verify official Arm docs before citing specific TRM
  claims not already present in this checkout.
- Prefer primary sources: Arm docs, local Zena docs, QEMU source, QBox source,
  Linux/Zephyr source, and directly captured logs.
- When using GitHub/SystemC implementations, record repository URL, commit,
  license, modeled IP version, and deltas from the target Arm IP.
- Do not copy incompatible licensed code into QBox.

## Near-Term Backlog

Runtime event injection extends the existing Monitor with absolute-time
requests, generation admission, an I2C5 IRQ proxy, HIPC doorbell drop and
the existing full-system reset path. See [implementation and qualification
details](qbox-event-injection.md), including the strict quantum boot limitation.

HSOC GPIO / PERI0-PERI1 pinctrl integration: PERI0 has
14 banks/56 pins and PERI1 has 8 banks/36 pins. SPI2/3 and UART2/3 use PERI1;
I2C0–5, SPI0/1 and UART0/1 remain on PERI0. Bank IRQs, per-pin mux/config,
GPIO loopback, short SPI transfers and UART pairs passed Linux tests.
The `hsoc_gpio` model uses packed per-bank GPIO and interrupt registers;
topology comes from CCI and DT rather than hardware count registers.
See [the register contract and validation results](board/hsoc-gpio.md).

TPS6594-Q1 ownership moves to SI CL0 SCP firmware on a dedicated QVP I2C
bus. One PMIC at `0x48` provides nine regulator channels and GPIO. Boot
performs a presence read and read-only BUCK/LDO/GPIO status snapshots,
preserving default/retained settings; voltage programming and GPIO self-tests
are skipped. SCP uses the GPIO HAL and I2C HAL backed by `dw_apb_i2c`, with
timer HAL deadlines. PMIC probing precedes deferred SYS0 power-on in start.
RAMFW also binds the PMIC HAL to the TPS6594 provider and reads programmed
voltage/enable for all nine rails without changing them. I2C queued request
descriptors are owned by the I2C module; framework event payload stays 16 bytes.
The QBox power-on profile enables all nine rails: BUCK1–5 at 300 mV,
LDO1–3 at 600 mV and LDO4 at 1.2 V. A new process applies this model profile;
SoC reset retains PMIC state. This is not a physical-board NVM profile.
The enabled profile passed all six TPS6594 model tests; a fresh QBox BSP boot
confirmed all nine enabled rails and their default voltages in SCP PMIC HAL
logs (`build/qbox-apollo-qvp/tps6594/default-enabled/validation.md`).
The QVP diagnostic additionally passed 18 PMIC HAL voltage/enable comparisons
over all nine rails, restored their original settings, and booted successfully.
An opt-in QVP diagnostic passed 242 GPIO output/readback comparisons and eight
input comparisons over the GPIO1→2 and GPIO9→10 loopbacks through the SCP GPIO
HAL, with configuration/latch/interrupt restoration and subsequent BSP boot.
The diagnostic is disabled by default; physical pin timing and PMIC IRQ service
are not qualified by these results.
TPS6594 RTC is
unused and Linux keeps PL031. AP I2C0 retains three AT24C02-profile
EEPROMs and PCA9539. See [SI CL0 PMIC integration](board/tps6594-si-cl0.md)
for startup ordering, the QVP-only address map, and validation boundaries.
The [Linux PMIC validation](board/tps6594.md) and
[I2C byte/event evidence](board/i2c-byte-events.md) describe the earlier
AP-owned configuration.

PCA9539 board integration passed focused Linux qualification: I2C0 shares its EEPROM with
the expander, PL061 GPIO0/1 carry reset/interrupt, and Linux uses `gpio-pca953x`.
See [board wiring and qualification](board/pca9539.md) for the current evidence
and functional/electrical modeling boundaries.

AP DMA-350 now uses an asynchronous SystemC/TLM worker and FIFO request/ACK
flow control. AP wiring now dedicates channels 0–3 to SPI0/1 TX/RX and
channels 4–7 to UART0/1 TX/RX; I2C and the other ports use PIO.
The follow-up configuration combines channel interrupts through
`IRQ_COMB_NONSEC` to GIC SPI 279 (INTID 311), using Linux shared IRQ actions.
The earlier shared-channel qualification is retained as historical evidence.
The dedicated configuration passed BSP boot, fixed-channel DMA trace checks,
SPI0/1 loopback, UART0/1 traffic and I2C/SPI2/3 PIO regression tests.
UART RX remains mixed DMA/PIO by design; full TRM and
FVP equivalence are not claimed. See [DMA-350 implementation and evidence](dma-350/apollo-qvp-implementation.md).

The AP expansion contains two DW_apb_i2s controllers,
with bidirectional I2S0/I2S1 audio connections. Two eight-channel instances
are named `dma350_0` (SPI/UART) and `dma350_1` (I2S); the latter dedicates
channels 0/1 to I2S0 TX/RX and 2/3 to I2S1 TX/RX, leaving 4–7 unconnected.
Apollo selects explicit transaction-level audio pacing; timed FIFO deadlines
are not qualified under the default four-CPU freerunning scheduler.
See [I2S implementation and validation](dwc/dw-apb-i2s.md) for the Linux
ASoC PIO and cyclic DMA validation and the timing limitations.

The 2026-09-30 direct `run_qbox_linux.sh --bsp` qualification passed both
DMA-350 controllers' memcpy/memset tests, individual DMA audio directions,
all four PIO PCM comparisons, and four DMA/PIO WAV file comparisons.
DMA simultaneous duplex remains FAIL: both processes timed out at
7,741/65,536 frames; the cause is not established. This AP-only profile also
retains the separate PFDI BSP selftest failure. Commands and retained evidence
are recorded in the I2S document above.

A subsequent direct-Linux profile change replaces these four audio/DMA
devices with qemu-components wrappers around the same native QEMU hardware
models used by standalone apollo-qvp. Requalification passed both controllers'
memcpy/memset tests, all four PCM cases in each DMA/PIO mode (including DMA
simultaneous duplex), and all four complete WAV comparisons. Full firmware
profiles still use SystemC models; the earlier failure evidence remains valid
for that earlier direct-Linux SystemC configuration. Native I2S has fixed
routing without pinmux gating. See the I2S document for hashes and logs.

The earlier follow-up experiment kept QEMU DMA but restored SystemC I2S
and its pinmux/audio wiring in the direct-Linux profile. Both DMA controllers'
memory tests and all four PIO PCM cases pass. DMA audio and a separate DMA
WAV boot panic in Linux `d350_get_residue` after QEMU rejects reentrant DMA
MMIO. PIO WAV capture times out with matching but incomplete prefixes in
both directions. The mixed configuration is FAIL; the earlier all-native
PASS remains historical evidence. See the I2S document for exact logs.

The standalone `run_qemu_linux.sh --bsp` path now registers native QEMU
DMA-350 and DW_apb_i2s counterparts in `apollo-qvp`. Addresses, IRQs,
request IDs and audio-card DT links follow the current Linux DTS and QBox
Lua. `--i2s-mode pio` omits I2S DMA properties from the generated DT; DMA is
the default. `scripts/test/verify_qemu_i2s.py` runs the existing PCM comparison
workload in both modes and records IRQ progress, live DT and artifact hashes.
Controller 0 has no SPI/UART peripheral requests connected in this reduced
machine. Hardware command links, migration, pinmux and physical audio timing
remain outside this standalone functional model's contract. The 2026-09-30
standalone run passed four PCM comparisons in each DMA/PIO mode, IRQ progress
and 28 device register/traffic checks; full BSP selftests retain FAIL for the
unimplemented platform domains. See the standalone evidence section in the
[I2S document](dwc/dw-apb-i2s.md).

1. Add one software-visible malformed/denied transaction followed by a normal
   recovery transaction without changing firmware or kernel sources.
2. Ground and implement the next hardware safety source, with APU violation,
   DCLS, and secure watchdog remaining separate architecture decisions.
3. Convert remaining compatibility stubs into tracked fidelity debt with owner,
   missing behavior, and replacement path.
4. Extend signal and ABI coverage to IRQ/reset/power/fault injection and
   SCMI/PFDI/HIPC/FF-A malformed, denied, peer-offline, and timeout paths.
5. Add an IP evidence ledger for MHUv3, RAS FFH, DSU PMU, PFDI, and Safety
   Island CL1.
6. Add automated same-artifact FVP-vs-QBox comparison for boot, maps, access
   policy, interrupt routes, device probes, remoteproc/RPMsg, and failed
   services.
7. Drive A720AE DSU event counters from modeled cache/memory activity and route
   overflow interrupts to cluster SPIs 216 through 219.

## AutoSD boot and reset integration (2026-09-28)

The full-system AutoSD profile now uses normal RT boot defaults, conditional
trace-cmd udev reloads, restrictive ESP mount permissions, and matched BTF/YAMA
kernel support. U-Boot OS handoff no longer aborts sibling device removal on an
EFI handle teardown error, allowing FF-A RX/TX unmapping before Linux starts.
See [the boot report](autosd-boot-performance-ko.md) for measured boot times,
guest service checks, and warnings that remain intentionally visible.

A native SCMI/RSE full-system reboot was observed with unchanged QBox PIDs,
new RSE/SCP/Zephyr/AP boot markers, and a changed AutoSD boot ID. This is not
watchdog expiry qualification. The launcher now tracks per-domain boot epochs
and repeats provisioning for a new AP boot rather than reusing historical PASS.
SI PPUs now establish external CPU holds before the QEMU instance reset;
managed start-in-reset CPUs retain that hold across QEMU's global resume.
The 2026-09-28 held-reset run restored SI1 deferred PFDI/network/RPMsg logs
after native reboot, with all domain markers and AP provisioning passing.
After two watchdog recoveries, a further native reboot reproduced the missing
SI1 deferred logs. That run remained partial. A subsequent live snapshot
identified a Zephyr shell/logger backend-ID initialization race, not a stopped
SI timer. Backend IDs now initialize synchronously before threads run.
The final non-debug `autosd-watchdog-entry-fixed-20260928` sequence passed
two native reboots interleaved with two WS1 recoveries, all new SI boot logs,
AP four-CPU/application/HIPC checks, and normal shutdown. The root full runner
also derives all four SI1 RVBAR defaults from the matching ELF entry, validates
binary sections/post-build CRC, and records `si-cl1-boot.json`; it no longer
relies on the Lua fallback address after a Zephyr relink. This bounded result
does not qualify reset stress, physical timing, or the earlier isolated cold
boot core2 OFF boundary failure.
The isolated held-CPU diagnostic reached seven functional checkpoints with
both old and new headers but timed out during teardown; it is not a clean
process-level PASS or a deterministic negative control.

Reset work drains consumed common signal events, reconciles watchdog WS1 with
reset release, and advances the watchdog compare value at first expiry.
`--reset-trace` enables bounded WS0/WS1/reset evidence. Current watchdog reset
scope is a QVP integration policy, not inferred silicon reset fidelity.
AP non-secure WS1 now reaches SI0 INTID321 for coordinated AP-off, RSE BL2
reload acknowledgment, AP context/mailbox reset, and CPU0 restart. Two
consecutive expiries in the 2026-09-28 sequence-retry run recovered four AP
CPUs, application health, PFDI startup and HIPC ICMP (3/3 each), without
restarting QBox host processes. The Zephyr reattach path restores its owned
resource table and rings before acknowledging AP reattachment.
This does not qualify secure/SI watchdog injection or physical reset timing.
A separate cold-boot core2-OFF/core3-entry stall remains an explicit limitation.
See [power and watchdog qualification](autosd-power-watchdog-validation-ko.md)
for the runtime evidence and remaining boundaries.


### Native QEMU audio in the full-system profile (2026-09-30)

Both Apollo entrypoints now use `common.use_qemu_audio`: two AP DMA350
controllers and two I2S devices are QEMU components. Full-system replacement
occurs after AP address-view routing, preserving target maps, IRQs and reset
connections. DMA0 retains integer SPI/UART handshake bridges; I2S/DMA1
handshakes remain native. RSE boot DMA is unchanged. Native audio routes
are fixed and pinmux gating is unsupported.

The full-system verifier launches the actual `run_qbox_yocto.sh --bsp`
foreground path with RSE/SCP/Zephyr/TF-A/U-Boot and a private BSP WIC. PIO
changes only unsigned UKI DT sections in both A/B slots. See the I2S
implementation document for runtime outcomes and retained failure evidence.

The final foreground full-system run passed BSP selftests 22/22 in both
boots and both DMA controllers' memory tests. Audio qualification is FAIL:
DMA PCM 0/4, PIO PCM 3/4, DMA WAV 0/2 (capture timeout), PIO WAV 2/2 with
whole-file equality. ALSA XRUN root cause remains unresolved. Evidence:
`build/qbox-apollo-qvp/qbox-full-native-audio-foreground-20260930/result.json`.

The 2026-10-01 follow-up retains the Linux DesignWare PIO stream-lock fix
and stricter audio validation (capture readiness, fatal XRUN handling,
whole-file comparison and observed PFDI/RCU failure rejection). Native and
bridge measurement code, the unproven IRQ cache, and scheduling/UKI/repeat
experiment tools were removed from active sources and preserved as
re-applicable patches. Freerunning, quantum and audio pacing are unchanged.
Historical full DMA warm3 success required explicit guest IRQ SCHED_OTHER
and audio nice -10; it does not qualify the default full-system policy or
the cleaned source tree. See [code cleanup](dma-i2s/05-code-cleanup.md)
for retained code and patch instructions, and
[experiment results](dma-i2s/04-implementation-results.md) for per-run
outcomes and original artifact provenance.

### PSCI CPU/cluster wake integration (2026-10-07)

QVP now wires A720AE powerdown WFI, GIC wake requests, core/cluster PPU
interrupts, OFF-lock/UNLK and TF-A warm resume. CPU/cluster DT idle states were
restored for validation, then removed at the user's request to default to WFI.
NO_HZ_IDLE, HZ100 and the 125 MHz counters remain unchanged.
SCP coalesces dynamic observations while preserving explicit control
completions. The legacy SMCF client subscribes to SYSTOP. The v2.3 telemetry
service uses the first AP boot-core ON notification to wait for monitor DMA
windows, then follows SYSTOP transitions across CPU idle cycles.
See [PSCI implementation and evidence](qbox-psci-idle.md).
WFI remains the default policy; CPU/cluster
powerdown now has functional evidence. This does not qualify full SYS0 suspend or
physical power/isolation/timing behavior.

### Runtime idle and SCMI polling policy (2026-10-03)

The QVP default now uses MULTI TCG for SI CL0, an interrupt-safe SCP WFI
idle path, separate M-profile WFI/WFE event handling, and Linux tickless
idle with a 100 Hz scheduling tick. SI CL1 remains tickless. The QVP
gPTP overlay selects 25 MHz instead of the board default of 100 Hz for
software timestamps on the 125 MHz counter.
The QVP Yocto build enables SCMI Performance Fast Channels for level
requests. SI CL0 polls shared memory every 40 ms. Other SCMI requests
continue to use MHU response IRQs.
Active-transfer TX acknowledgment polling and the 125 MHz counters remain.

The QVP DT no longer advertises CPU/cluster PSCI powerdown states, whose
wakeup integration is not modeled. Architectural WFI idle is supported;
deep-state residency/latency remains unsupported and the existing cpuidle
profile reports that capability boundary as BLOCKED instead of PASS.

With Fast Channels disabled, BSP idle host CPU fell from 307.14% to 12.72% (100% is one
host logical CPU) with matching simulation progress. This is the combined
idle-policy effect, not an isolated fast-channel saving. Native tests passed
127/127, SCMI SET/GET completed without response polling, and AP/SI CL1 PFDI
profiles passed 7/7 and 17/17. Historical intermittent RSE/SCP startup and
power-state readback failures remain recorded. See
[implementation and runtime evidence](qbox-runtime-idle.md) for exact inputs,
failed runs, measurements, and qualification limits.

### System Management Lua 구조 정리

SMD 장치 정의를 `system.lua`, `memory.lua`, `interconnect.lua`, `io_peri.lua`와
통신 상대별 mailbox 세 파일로 정리했다. 주소와 IRQ는 각 파일의 지역 상수이며
기존 `constants.lua`와 미사용 `ownership` table은 제거했다. `platform.*` 경로,
객체 정의 순서, 공용 CSS counter, ATU 후속 연결 및 reset 배선은 유지한다.
변경 전후 descriptor와 관련 정적 검사는 `build/qbox-apollo-qvp/system-mgmt-layout/`에
기록한다. 후속 Yocto provider 빌드와 native 테스트 130개가 통과했고,
설치 Lua 98개의 소스 SHA-256 일치 및 삭제 파일 부재를 확인했다.
기존 제품 WIC와 배포 firmware로 full-system 부팅 및 기본 post-login 검사를
통과했다(`runtime/boot/result.json`, 전체 111.050초). HIPC/RPMsg와 AP 4 CPU
PFDI 기본 결과를 확인했으며 선택형 보안 서비스·FWU·DWC 검사는 미실행이다.
기본 gate의 PASS는 미실행 보안 서비스의 자격을 뜻하지 않는다. 결과 JSON에는
보안 서비스 관련 오류 문자열 관측이 남아 있다.

### 독립 SoC 구성과 VP override

`soc/apollo.lua`가 기본 SoC 전체를 생성하고 `soc/config.lua`가 독립 기본값을
제공한다. SoC는 VP/board를 로드하거나 host 입력을 읽지 않는다. 필수 QEMU
instance·reset adapter는 SoC 모델에 포함하고, VP는 실행 정책·loader·host
backend·가속·진단·시험 장치와 에뮬레이션 제약의 보정만 적용한다.
하드웨어 reset은 SoC, EEPROM reset 참여는 board, QEMU reset 순서 보정은 VP가
소유한다. 기존 CCI 계층과 full-system/AP-only 동작은 유지한다.

독립 descriptor 생성은 firmware 부팅 또는 실물 fidelity의 증명이 아니다.
SI entry 0은 미설정 모델 값이다. 검증 증거는
`build/qbox-apollo-qvp/soc-standalone/`에 기록한다.

변경 전후 22개 profile descriptor가 일치하고 독립 구성·회귀 pytest 92개,
Lua 문법 111개, full-map 95개, vMCU 구성 회귀 검사가 통과했다.
Yocto provider 빌드와 native 테스트 130개(67+63)가 통과했으며, 설치 Lua
111개의 SHA-256 일치와 삭제 파일 부재를 확인했다.

기존 제품 `nexios-image-apollo-qvp-20261002154207.wic`와 배포 firmware,
performance preset으로 full-system 부팅 및 기본 post-login 검사가 PASS했다.
로그인 94.324초, 전체 107.568초이며 SI CL0/CL1·HIPC/RPMsg·AP 4 CPU 기본
PFDI 결과를 확인했다. 실행 증거는 위 경로의 `runtime/boot/result.json`,
정확한 입력과 설치본 검증은 `runtime/command.json`, `runtime/installed-lua.json`이다.
선택형 FWU·보안 서비스·DWC·확장 PFDI는 미실행이다. 기존 SE proxy/SMM gateway
오류 문자열 관측은 남아 있으며 기본 gate PASS를 보안 서비스 자격으로 해석하지 않는다.
SoC 기본 구성만의 C++ elaboration·firmware 부팅은 별도로 검증하지 않았다.

## Apollo QVP TMEx resource management

The four-core Baremetal Product image can opt into the Cfg4 GPU
management path with `APOLLO_QVP_GPU_CONTROL = "1"` in
`build/conf/local.conf`. Use `./yocto_build.sh --machine apollo-qvp --keep-conf`
to retain that input. Rebuild with the setting removed for Cfg2. Keep the
matching WIC, firmware and .qboxconf together. All profiles use the same
image link names. The common launcher reads the model flag from .qboxconf.

The GPU DTB is also TF-A HW_CONFIG. The SCP sees VC_PRESENT in the SMD
system ID. The AM device exposes four slices, four partition controls,
four resource groups and sixteen assignable access windows. The kernel
includes the v2.3 Panthor patch series. The two AM modules can still
build independently of the execution driver.
`panthor-control.service` assigns the RG0 masks to partition 0.

The [control test](../qa-tests/tests/ap/devices/test_tmex_gpu_control.py)
checks driver binding, release, reassignment, interrupt delivery and invalid
masks. Cfg2 has a separate absence check. The [initial scope](plan/apollo-qvp-cfg4-gpu-ko.md)
describes the original control-only milestone. The optional profiles below extend it.

The same optional Product image includes a [guest OpenCL demo](../qa-tests/PORTING-v2.3.md#qvp-게스트에서-호스트-gpu로-opencl-데모-실행).
The guest submits matrix inputs via QBox guest forwarding and verifies the
results of the three Arm workloads. The host OpenCL GPU runs the kernels.
The endpoint is enabled only by the demo launcher or QA with `--host-opencl`.
Report this separately from TMEx AM and native Cfg4 FVP execution.

### Internal TMEx compute

The [QBox guest test](../qa-tests/PORTING-v2.3.md#qbox-내부에서-tmex-명령-실행)
submits CSF streams through a QBox-specific AW0 interface at 0x650900000.
The model acquires window 0 on partition 0, executes a direct dispatch and
signals SPI 559. The command decoder uses Mesa's Panfrost v15 descriptor
formats. A scalar Valhall interpreter fetches instructions and data via
a 4 KiB LPAE walker and TLM DMA into a reserved DRAM2 buffer. A write
permission fault must leave the output untouched before retry.
The [model contract](../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#optional-tmex-control-path)
describes the restricted ISA, queue, interrupts and memory limits.

### Experimental Panthor profile

Use `require conf/machine/include/apollo-qvp-panthor.inc` in local.conf.
The matching `apollo-qvp-panthor.dtb` selects the 0x480000-byte AW0,
the Arm kernel modules, arch15.14 firmware package and Mesa Rusticl demos.
This replaces the UIO aperture. The GPU walker uses AS0 for firmware
interfaces and AS1 through AS15 for jobs. It does not implement a system SMMU.
The default QBox scheduler presents AM interface 2.0.1.0 to Panthor. It handles
JASID assignment, queue and group doorbells, nested CALLs and 32/64-bit
system sync operations. A blocked SYNC_WAIT saves the CALL stack and
registers until a peer signals or the next group doorbell arrives. Compute dispatches can select
four descriptor slots independently. Scoreboards retire synchronously.
The 32-bit shift-and-logic instructions honor source byte and halfword
selection before computing masks used by atomic AND, OR and XOR.
Both schedulers apply the four-dispatch limit to each user submission
called by the kernel ring. A batch shares an 8192-command budget. Its first successful IDVS draw
extends the total to 32768 commands for chained Mesa buffers. Branches,
jumps and subsequent draws cannot replenish the budget.
For Rusticl 3D kernels the shader interpreter budgets 128 instructions per
work-item in aggregate, with a floor of 2^27 and a ceiling of 2^30 per
dispatch. A yield preserves the remaining instruction count.
The C++ interpreter runs the v15 compute subset generated by guest Rusticl
for the Arm hello, fill-array and matrix workloads. See the [model limits](../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#experimental-panthor-access-window)
and [native guest test](../qa-tests/tests/ap/devices/test_tmex_gpu_control.py).
The [isolated Cortex-M7 test](../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#isolated-arm-csf-reset)
executes the original arch15.14 firmware through its first global interrupt.
The [direct Linux profile](../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#arm-csf-bootstrap-with-direct-linux)
can run the same bootstrap with `--csf-firmware`. Panthor releases the M7 via
MCU_CONTROL. The M7 publishes its version and connection flag through AS0.
After checking the fresh writes and MCU interrupt, QBox keeps AS0 connected.
Doorbell 0 drives M7 IRQ 2. Firmware owns global configuration and PING ACKs.
The AP job interrupt can recur after W1C. The M7 sees only delegated power
domains as enabled for control. MCU-local GPU cache completion is independent
of AW0. Firmware state ACKs drive MCU_STATUS. These private register mappings
are inferred from observed transactions and the Panthor register layout.
By default C++ owns CSGs, queues and dispatch. It also handles global
control when the firmware option is absent. The optional
[firmware scheduler](../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#firmware-scheduling-with-four-compute-channels)
uses `--csf-firmware FILE --csf-groups` for direct Linux. AS0 maps the
non-protected group buffers. The M7 handles JASID requests, stream
selection, synchronization and EXTRACT. The group profile preserves
the M7's AM interface version. Four CSHWIFs share 16 scoreboard
slots and a single compute worker. Each resident channel can occupy
a group slot and a stream slot. A replacement needs a spare slot while
the victim retires. IRQs 18–21 report channel events,
including REQ_RESOURCE and SYNC traps. Three iterator banks signal
command completion on IRQs 12, 14 and 16. The [Cfg4 comparison](validation/zena-css-v2.3-cfg4/gpu-csf-multichannel.md)
covers concurrent OpenCL submissions and the firmware timeline.
The compute iterator at 0x40031000 can be shared by sibling streams
in the same address space. Save and reset drop the affected bindings.
The [follow-up measurements](validation/zena-css-v2.3-cfg4/gpu-csf-iterator.md)
separate reassignment during synchronization from duplicate execution
and check the Linux profile's fixed host tick under repeated submissions.
The interpreter reuses up to 256 instruction words within a dispatch
slice. This software cache reduces redundant DMA and worker waits for
[FP16 stores](validation/zena-css-v2.3-cfg4/gpu-csf-followup.md#fp16-저장과-명령-캐시-재검증).
Its capacity and the DMA yield interval are functional model choices.
The M7 group profile schedules the Cortex-M7 as a SystemC coroutine with
an 8 ns instruction step so timer interrupts cannot run independently
of the MCU thread. Both schedulers can resume compute, vertex and
fragment shaders at instruction boundaries. They yield after 512
instructions in one invocation or 131072 per slice. Compute slices
also cover at most 4096 work-items. Each batch yields for 1 us, or for 10 ms when the AP virtual
clock leads SystemC by at least one 10 ms quantum. Firmware still
owns the global handshake. The [Panthor probes](../qa-tests/tools/tmex/README.md)
check both SYNC_WAIT widths and capture a second stream completing
compute before the first dispatch finishes. The worker executes
one slice at a time. A single-stream doorbell can wait for EXTRACT.
Multi-stream groups forward it to wake peers and replay it at each
outstanding stream's EXTRACT. The worker checks for an extended tail
when the M7 acknowledges EMPTY.
IRQ 3 lets firmware reclaim idle scoreboard slots. The M7 raises JOB bit 0
for group events and bit 31 for global events. SystemC relative compares
drive M7 IRQs 6 and 7. Firmware reads the selected scoreboard's empty
counter mask at 0x4003600c. The direct Linux group profile enables the
Panthor firmware log. The M7 reads its patched addresses through AS0
and writes the ring allocated by Linux in the shared region.
The model treats MCU GPU_CMD 0x10 as disabling
doorbells so Linux sees MCU_CONTROL bit 31 on GLB_IDLE, before the
firmware completes SLEEP. An incoming doorbell then latches
GPU_IRQ_DOORBELL_MIRROR for Linux to wake the MCU. Record firmware
sleep, runtime PM and actual power separately.
The interpreter supports all four rounding modes for packed half FMA
and ADD. Check both lanes and the shader's flush-to-zero configuration.
The [Cfg4 GPU cases](../qa-tests/tools/tmex/cfg4-demos.md) use an optional
QVP product image with OpenCL, OpenGL ES and Vulkan demos. The v15 command
stream exposes 128 registers per channel. Mesa can submit clears, triangle
lists and fans to one color target. The model executes shaders
and writes the offscreen surface through GPU DMA. The
[tiler heap probe](../qa-tests/tools/tmex/heap.md) requests extra chunks
from Linux and checks reuse, denial and incremental rendering with a
single chunk. Both triangle lists and fans can continue after a partial
pass. The [MSAA probe](../qa-tests/tools/tmex/msaa.md) checks coverage,
depth, front and back stencil operations, attachment reload and resolve.
Single-sample depth and stencil accept sparse 16×16 AFBC. For image
arrays, each layer has its own list of mip-level descriptors. Each
multisample plane uses a separate stride for sample selection.
The [AFBC probe](../qa-tests/tools/tmex/afbc-readback.c) inspects DMA-BUF
headers, compressed subblock lengths and rendered pixels for 16×16 layouts.
These paths cover a subset of rendering. Hardware timing remains unverified.

The QVP Panthor profile uses 64-bit masks for Mesa's 64 image bindings.
Panfrost lowers 8- and 16-component Boolean reductions before Boolean
widening. The [FVP and QVP comparison](validation/zena-css-v2.3-cfg4/gpu-csf-regression.md)
records the original matching NIR and the separate idle timer experiment.
The [follow-up tests](validation/zena-css-v2.3-cfg4/gpu-csf-followup.md)
compare Cfg4 thread discovery, queue priority changes and profiling.
The M7 can request an idle IRQ when an iterator has no remaining bindings.
CSHWIF exposes the current nested buffer and the last GPR snapshot to
the M7 exception dump. Hardware return slots and fault recovery remain
incomplete. Per-core discovery reports 2048 threads at granularity 256.
The GPU timestamp uses AP virtual time at 125 MHz, with a SystemC fallback
for icount or unbound initiators. Mesa converts whole seconds and the
remaining ticks separately to avoid overflowing after 147.57 s.
The QVP Rusticl profile leaves AFBC selection to Mesa.
The [GPU execution report](validation/zena-css-v2.3-cfg4/gpu-execution.md)
compares Cfg4 readbacks and documents tiler heap recovery, multisample
depth reload, instruction preemption and M7 timer behavior.
The optional `apollo-qvp-panthor-cts.inc` profile adds Khronos OpenCL CTS,
clinfo and TMEx diagnostics. The `apollo-qvp-panthor-khronos.inc` profile
also includes the OpenGL ES and Vulkan CTS packages. GLES uses the nullws
EGL display factory with Mesa's surfaceless platform. The scheduler supports command-stream
branches, register operations, masked transfers and system sync operations.
The shader interpreter accesses buffers, images and local storage through
the GPU page walker. A workgroup can run up to 2048 work-items, with at
most 256 per axis. Rusticl can choose a 64 x 32 tile for a 64 x 64 image.
The work-items suspend
at a common barrier and reuse a WLS allocation across sequential groups.
Within a converged 16-lane warp, WMASK and CLPER consume input values
before any lane writes its destination. The model serializes GPU atomics
between work-items. It does not model
atomicity against other bus masters. Image sampling supports selected
R, RG, RGBA and BGRA formats with nearest or linear filtering. R and RG
reads retain implicit alpha at a clamp border. Instruction,
uniform and descriptor caches expire after each dispatch. GPU translations
expire at each submission boundary and worker yield. A SystemC worker
handles native doorbells and checks for reset during long dispatches.
Without a live MCU it also services GLB_PING at these scheduling points.
The 10 ms interval models scheduling fairness.
TLM DMI grants respect permissions and invalidation. Native dispatches support up to 8192 × 8192 work-items.
Each of the 225 Mesa v15 decoder patterns has a partial functional path.
The interpreter uses the selected rounding mode when narrowing FADD.f32
and FMA.f32 results for h0 and h1 destinations. It honors the shader descriptor's FP16 and FP32 flush modes
except Abrupt. The [FP16 regression](validation/zena-css-v2.3-cfg4/gpu-csf-iterator.md#fp16)
covers half loads and SPIR-V rounding. The [store regression](validation/zena-css-v2.3-cfg4/gpu-csf-followup.md#fp16-저장의-반올림)
uses the CTS reduced input mode.
Graphics operations use explicit fragment inputs in host tests. Table
approximations, operands and modifiers have limited coverage. The [CTS procedure](../qa-tests/PORTING-v2.3.md#qvp-panthor에서-khronos-opencl-cts-실행)
separates individual JSON results from the full Khronos CSV run.
The CTS profile includes the GL sharing probe. OpenCL conformance is unverified.
