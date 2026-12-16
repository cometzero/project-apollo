# Apollo QVP v2.3 OP-TEE와 Baremetal 검증

[기존 FVP 비교의 3절](apollo-fvp-v2.3-comparison-ko.md)에 따라 QVP의 RAM 배치를 유지한 채
OP-TEE, GIC, FF-A, 전원 관리와 gPTP를 점검했다. 대상은 `nexios-image`다.

## OP-TEE 포트와 GIC

- `optee_os`의 `apollo-qvp-v4.10.0`은 Arm v2.3의
  `4d0b6a60dabc7df0fd49d21e22cb38ce0046e10b`에서 시작한다. Arm 패치 6개를
  순서대로 적용한 뒤 기존 Yocto 심볼릭 링크 무시 변경을 이식했다.
  [BSP 설정](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-security/optee/optee-os-apollo-common.inc)은
  두 머신에 같은 외부 소스와 머신별 빌드 디렉터리를 사용한다.
- [플랫폼 헤더](../../hsoc-stack/components/primary_compute/optee_os/core/arch/arm/plat-automotive_rd/platform_config.h)에서
  `apollo_qvp`의 두 번째 RAM은 `0x20000000000..0x2007fffffff` 2 GiB,
  `apollo_fvp`는 `0x880000000..0xdffffffff` 22 GiB다. FPGA 설정은 사용하지 않는다.
- QVP의 AP 창은 GICD `0x20800000`, GICR `0x20880000`부터 시작한다.
  [Linux DT](https://github.com/cometzero/linux/blob/9ef06cad0501b719ac3b0caa000656f92423ca7a/arch/arm64/boot/dts/hsoc/apollo.dtsi)가
  설명하듯 각 재분배기 영역은 자체적으로 `GICR_TYPER.Last=1`을 반환한다.
  첫 4코어 부팅에서 Linux는 4개, OP-TEE는 CPU0 하나만 발견했다.
  [QVP 초기화](../../hsoc-stack/components/primary_compute/optee_os/core/arch/arm/plat-automotive_rd/main.c)는
  첫 영역 이후 256 KiB 간격으로 활성 코어 수만큼 영역을 추가 탐색한다.
  [GIC 드라이버](../../hsoc-stack/components/primary_compute/optee_os/core/drivers/gic.c)는
  각 영역에서 Last와 affinity를 실제로 읽어 CPU 번호를 구한다.

## 절전과 시간 동기화

수정 전 4코어 Linux는 `s2idle [deep]`을 표시했다. PL031 알람을 설정하면
s2idle은 복귀했으나 deep은 CPU 3, 2, 1이 내려간 후 CPU0의 PFDI 감시 시간이
만료됐고 260초 내에 콘솔이 돌아오지 않았다. PFDI 타임아웃만으로 최초 중단 원인을 단정할 수 없다.
[SCP 전원 도메인](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_power_domain.c)은
SYSTOP에 ON만 허용하고 [시스템 전원 설정](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_system_power.c)은
`soc_wakeup_irq = FWK_INTERRUPT_NONE`을 사용한다.
[SCMI 설정](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_scmi_system_power.c)에서
미지원 시스템 절전을 광고하지 않도록 했다. [TF-A](../../hsoc-stack/components/primary_compute/trusted-firmware-a/drivers/arm/css/scp/css_pm_scmi.c)는
이 속성을 보고 PSCI SYSTEM_SUSPEND를 제외한다. SYS0 전원 차단과 복원은 별도 구현이 필요하다.

기존 CL1은 `net gptp 1`에서 CONFIG_NET_GPTP 활성화를 요구했다.
[QVP 레시피](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-kernel/zephyr-kernel/zephyr-demos-cl1-apollo-qvp.inc)에
[전용 gPTP 설정](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr_hsoc_src/overlays/gptp/apollo_qvp_safety_island_c1.conf)을
CAM과 함께 적용했다. Zephyr의 아키텍처 타이머는 정수 나눗셈으로 틱당 사이클을 계산한다.
125 MHz 카운터에 FVP의 100 MHz 틱을 사용하면 비율이 맞지 않고, 125 MHz 틱은
20 ms 타임슬라이스 계산에서 32비트 signed 정수 범위를 넘는다. 25 MHz로 설정하면
틱당 5사이클이며 tickless 동작은 유지된다. 틱 해상도 40 ns는 시각 동기화 정확도를 뜻하지 않는다.

## AP 타이머와 RPMsg 연결

[QBox AP](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/cpu.lua)와
[SCP 설정](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_gtimer.c)의
카운터는 125 MHz다. SCP도 `CNTINCR=1 nominal=125000000 Hz configured=125000000 Hz`를
출력했다. 그런데 기존 QVP TF-A는 FVP의 CNTINCR=8을 가정해 1 GHz를 보고했다.
CL1의 두 Pdelay 수신 시각이 13.51초 차이일 때 AP의 응답 시각 차이는 1.69초였다.
[QVP TF-A](../../hsoc-stack/components/primary_compute/trusted-firmware-a/plat/arm/board/automotive_rd/platform/apollo_qvp/include/platform_def.h)의
주파수를 125 MHz로 고친 뒤 Linux CP15와 MMIO가 모두 125 MHz를 보고했다.
FVP는 기존 주파수를 유지한다.

Linux에서 재는 시간이 정상화되면서 기존 2초의 ACK 제한에서 양쪽 코어 구성 모두
`si_remoteproc:si-cl1: probe failed with error -19`가 발생했다.
CL1은 AP 재연결 시 384 KiB의 공유 메모리를 초기화한 후 리소스 테이블을 게시하고 ACK한다.
[QVP 모듈 옵션](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-kernel/linux/linux-yocto-apollo-qvp.inc)을
5초로 바꿨다. 4코어 부팅 중 DETACHED에서 ATTACHED까지 2.51초와 2.97초를 관측했다.
이 구간에는 ACK 이후의 virtio 초기화도 포함된다.

기존 초당 8회 Sync 설정에서 CPU hotplug 전에도 ptp4l이 송신 타임스탬프 대기 실패를 기록했다.
한 표본의 ethsi1은 TX 134건과 tx_errors 10,780건을 보였다.
[RPMsg 드라이버](../../hsoc-stack/components/primary_compute/linux/drivers/net/rpmsg_net.c)는 전송을 재시도할 때도 오류를
계수하므로 이 수치는 유실된 패킷 수와 다르다.
[QVP linuxptp 설정](../../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-connectivity/linuxptp/linuxptp_4.4.bbappend)은
Sync를 초당 1회, 송신 타임스탬프 대기를 100 ms로 조정했다.
초당 1회는 QVP 실험 프로파일이다. Zephyr의 이웃 전파 지연 허용치는 Arm 설정 1 ms를 유지한다.

## 재현 절차

공유 빌드에서 두 구성을 순차 실행한다. 각 빌드 후 다음 빌드 전에 해당 QBox를 실행한다.
16코어 설정은 해당 BitBake 호출에만 적용한다.

```bash
./yocto_build.sh --machine apollo-qvp --keep-conf nexios-image
(
    export TEMPLATECONF="$PWD/hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/templates/apollo-qvp"
    export MACHINE=apollo-qvp
    export BB_ENV_PASSTHROUGH_ADDITIONS="${BB_ENV_PASSTHROUGH_ADDITIONS:-} FVP_CSS_ZENA_CFG1 FVP_CSS_ZENA_CFG2 FVP_CSS_ZENA_CFG4"
    source layers/openembedded-core/oe-init-build-env "$PWD/build"
    mkdir -p qbox-apollo-qvp
    echo 'PC_CPUS_COUNT_DEFAULT = "16"' > qbox-apollo-qvp/cpu16.conf
    bitbake -R "$PWD/conf/apollo-bitbake-resources.conf" \
        -R "$PWD/qbox-apollo-qvp/cpu16.conf" nexios-image
)
```

- 배포된 `nexios-image-apollo-qvp.qboxconf`의 CPU 수와 DTB를 함께 확인한다.
  4코어는 `apollo-qvp-saturn-v-4cpus.dtb`, 16코어는 `apollo-qvp-saturn-v.dtb`다.
- 보안 UART에서 `GICR_BASE[n]`과 `Mapped tx`, `Mapped rx`를 확인한다.
  AP에서는 `found redistributor`와 `ls /sys/bus/arm_ffa/devices`를 대조한다.
- Linux의 `systemctl is-active ptp4l@ethsi1`,
  `pmc -u -b 0 -f /etc/linuxptp/ptp4l.conf 'GET PORT_DATA_SET'`과
  CL1의 `net gptp 1`을 확인한다. AP MASTER만으로 통과시키지 않는다.
- 각 CPU에서 `pfdi-cli --count`, `pfdi-cli --result`를 확인한다.
  pfdi-app을 일시 중지한 상태에서 `pfdi-sample-app -ivc /etc/pfdi/pfdi_test_config_0.pack -m single`을
  실행한 후 서비스를 다시 시작한다. OoR 및 OnL 로그와 SCP 감시 로그를 구분한다.
- CPU0을 제외한 각 CPU의 online 값을 0, 1로 바꾸며 매번 읽어 검증한다.
  PL031에 20초 후 알람을 예약하고 s2idle 진입 및 복귀 로그, 동일 boot_id와 CPU 목록을 확인한다.

## 2026-12-13 검증 결과

각 열은 제품 이미지로 새로 부팅한 QBox 한 세션이다. 호스트 로그인 시간은
러너의 `primary_login_prompt.elapsed_s`다. 절대 성능이나 하드웨어 지연을 의미하지 않는다.

| 항목 | 4코어 | 16코어 |
|---|---|---|
| Yocto nexios-image | PASS | PASS |
| Linux 로그인 시간 | 98.423초 | 156.135초 |
| OP-TEE와 Linux의 GICR 탐색 | PASS 각각 4개 | PASS 각각 16개 |
| Linux FF-A 장치 | PASS 7개 | PASS 7개 |
| FF-A TX / RX 물리 주소 | `0x200013f8000` / `0x200013f9000` | `0x20000fb5000` / `0x20000fb6000` |
| PFDI 스텁 OoR 및 단발 OnL 0~40 | PASS 4개 CPU | PASS 16개 CPU |
| Linux 주기적 PFDI 작업 타임아웃 | 0건 | 2건, CPU14와 CPU15 |
| SCP PFDI 감시 오류 | 0건 | 0건 |
| 보조 CPU hotplug 및 복귀 | PASS CPU1~3 | PASS CPU1~15 |
| PL031 알람과 s2idle 복귀 | PASS | PASS |
| deep | SKIP 미지원 | SKIP 미지원 |
| ethsi1 자동 생성과 ptp4l | PASS MASTER | PASS MASTER |
| brsi1에서 CL1로 ICMP 응답 | FAIL 1/3 | PASS 3/3 |
| CL1 포트 역할과 AS capable | FAIL DISABLED / no | FAIL DISABLED / no |
| CL1이 보고한 지연 표본 2개 | 170.69 ms, 36.02 ms | 29.43 ms, 241.39 ms |

- 두 실행 모두 pytest 6 PASS, 1 FAIL, 1 SKIP이다. 한 테스트에 gPTP와 ping이 함께 있어
  표에서 각각의 결과를 분리했다. PFDI는 펌웨어가 스텁임을 출력했다. 실제 진단 범위,
  장애 주입과 장시간 안정성은 검증하지 않았다. 16코어 주기 작업은 별도 실패다.
- FF-A 1.2의 RX/TX 등록과 장치 열거는 동작했다. 두 실행에서
  `Notification setup failed -95`가 남아 알림 기능은 사용할 수 없다.
- 첫 인터페이스 통계에서 TX 97건과 187건의 tx_errors는 각각 0이었다.
  이후 두 AP 로그에서 모두 MHU `400b0000`의 `Try increasing MBOX_TX_QUEUE_LEN` 경고가
  9회씩 기록됐다. [Arm 판정 기준](../../sw-ref-stack/test_automation/tests/utils/gptp_utils.py)에
  필요한 SLAVE와 AS capable을 확인하지 못했다. 다음 조사에서는 RPMsg vring 송수신과
  MHU doorbell 처리 및 TX 완료 IRQ 152를 같은 시간축으로 추적해 지연 구간을 분리해야 한다.
- FVP Cfg2 11.32.5의 별도 실행에서 새 FVP 포트로 로그인, FF-A 장치 7개,
  ptp4l active와 실패 서비스 0개를 확인했다. 이 부팅은 공통 GIC 함수 분리 전 실행이다.
  분리 후 FVP용 OP-TEE를 다시 빌드해 1,848개 작업이 성공했다. 이후 FVP 재부팅은 수행하지 않았다.
  QVP의 22 GiB 전환, Xen과 SystemReady는 이번 범위에서 제외했다.

로컬 증적은 `build/qbox-apollo-qvp/optee-v23-1213/`에 있다. `ptp4.log`, `ptp16.log`는
최종 이미지 빌드, `qa4f/`, `qa16b/`는 검증 결과다. 각 디렉터리의
`target/run-0001/`에 AP·보안·CL0·CL1 UART, `commands.jsonl`과 `result.json`이 있다.
기존 deep 실패는 `qa4/`, 주파수 변경 전후는 `qa4b/`와 `qa4c/`,
FVP는 `fvp-boot/summary.txt`에서 확인할 수 있다.
