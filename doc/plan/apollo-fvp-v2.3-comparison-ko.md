# Arm Zena CSS v2.3과 Apollo FVP의 Cfg2 부팅 비교

2026-12-13에 Baremetal 4코어 구성을 비교했다. 참조는
`/srv/arm/arm-auto-solutions/build/tmp/deploy/images/fvp-rd-aspen/aas-image-fvp-rd-aspen.fvpconf`,
Apollo는 `build/tmp/deploy/images/apollo-fvp/nexios-image-apollo-fvp.fvpconf`를 사용했다.
각 실행에서 OTP, flash와 디스크의 쓰기 가능한 복사본을 분리했다.
두 모델의 버전은 Cfg2 11.32.5이며 ELF의 .text SHA-256도 같았다.
실행 파일에는 각 작업 공간의 동적 로더 경로가 들어 있어 파일 전체의 해시는 달랐다.

## v2.3에서 바뀐 조건

두 작업 공간의 arm-zena-css와 sw-ref-stack은 각각 `aaaf6037cfc1`, `13cdb120e04a`다.

- [Arm 릴리스 노트](../../arm-zena-css/documentation/topics/releasenotes.md)의 v2.3은
  Yocto Wrynose, Baremetal의 `build/tmp`, OP-TEE 4.10.0, ATfE 22.1.0,
  SCMI Performance Domain 4.1, DICE, NI-710AE, GIC-720AE RAS와 FMU 통합을 설명한다.
  [공통 스택 변경점](../../sw-ref-stack/documentation/topics/release_notes/v2_3.md)에는
  meta-arm-bsp-extras 추가와 문서 형식 변경도 있다.
  릴리스 노트의 U-Boot 표기는 2026.04이지만 실행한 두 이미지의 배너는 2026.07-rc1이다.
- [HIPC 설계](../../arm-zena-css/documentation/topics/design/hipc.md)에서는
  AP가 gPTP 시간 기준을 제공하고 SI CL1이 이를 수신한다.
  ptp4l은 소프트웨어 타임스탬프를 얻기 위해 ethsi1에 직접 연결한다.
  brsi1로 보낸 ICMP 응답만으로 gPTP 동기화를 판정할 수 없다.
- [부팅 순서](../arm_zena_css_dev_guide/06-boot-flow-of-zena-css.md)에 따라
  SCP와 보안 콘솔, Linux, 사용자 공간 순서로 대조했다.
  첫 부팅 시 SE-Proxy의 제거 요청 두 건이 반환하는 -140은 릴리스 노트에 명시된 초기 상태다.
  Cfg4 Vision, Xen, SystemReady 및 오류 주입 시험은 이번 비교 범위에서 제외했다.

## 수정 근거

### OP-TEE와 물리 주소

기존 [Apollo bbappend](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-security/optee/optee-os_%25.bbappend)는
두 보드가 같은 externalsrc를 사용하도록 했다. 이 때문에 패키지 버전은 4.10.0이었지만
FVP 보안 콘솔은 4.7 기반 로컬 소스 `a2a275865d65`를 보고했다.
FVP는 이미 `fvp-rd-aspen` override를 상속하므로 FVP의 로컬 소스 지정만 제거했다.
[Arm 레시피](../../arm-zena-css/yocto/meta-zena-css-bsp/recipes-security/optee/optee-os-fvp-rd-aspen.inc)가
지정한 `4d0b6a60dabc7df0fd49d21e22cb38ce0046e10b`와 패치 6개가 적용됐다.
패치 0002가 GIC 주소를, 0004와 0005가 플랫폼별 DRAM 구성을 수정한다.

| 관찰 항목 | Arm 참조 | 수정 전 Apollo | 수정 후 Apollo |
|---|---|---|---|
| OP-TEE 소스 | 4d0b6a60dabc | a2a275865d65 | 4d0b6a60dabc |
| GICD / GICR 시작 주소 | 0x20800000 / 0x20880000 | 0x20000000 / 0x200c0000 | 0x20800000 / 0x20880000 |
| OP-TEE 두 번째 비보안 DRAM | 0x880000000, 22 GiB | 0x20000000000, 2 GiB | 0x880000000, 22 GiB |

위 크기는 OP-TEE가 인식한 주소 범위다. 게스트 커널의 메모리 제한은 `mem=4064M`이다.
이전 Apollo에서 GIC 재분배기 탐색과 SCP의 GIC 이벤트, Linux의 복구 가능한
`ERRSTATUS=0xe420000e`가 관찰됐다. OP-TEE와 Linux의 두 번째 DRAM 위치도 달랐다.
OP-TEE 전체 버전과 패치 묶음을 함께 바꿨으므로 패치별 독립 실험 결과로 해석하지 않는다.

### RPMsg 소프트웨어 타임스탬프

[Arm의 드라이버](../../sw-ref-stack/components/primary_compute/linux_drivers/rpmsg_net_mod/src/rpmsg_net.c)와
[Apollo 내장 트리 드라이버](../../hsoc-stack/components/primary_compute/linux/drivers/net/rpmsg_net.c)를 비교했다.
Apollo도 송신 경로에서 `skb_tx_timestamp()`를 호출했지만 ethtool로 송신 기능을 알리지 않았다.
`get_ts_info = ethtool_op_get_ts_info`를 등록해 소프트웨어 송수신 기능을 보고하도록 했다.
하드웨어 PTP 시계나 /dev/ptp 장치를 추가하지 않았다.

## 실행 결과

| 확인한 항목 | Arm 참조 | 수정 전 Apollo | 수정 후 Apollo |
|---|---|---|---|
| Linux 및 AP 코어 수 | 6.18.24-rt3, 4 | 동일 | 동일 |
| SCP GIC 이벤트 / 상태 블록 저장 실패 | 0 / 0 | 4 / 3 | 0 / 0 |
| Linux GIC RAS 0xe420000e | 미관측 | 관측 | 미관측 |
| FF-A RX/TX 및 열거한 endpoint 수 | 성공, 7 | -22, 0 | 성공, 7 |
| OP-TEE의 상위 DRAM TX 매핑 | 0x881035000 | 미관측 | 0x881263000 |
| systemctl --failed 서비스 수 | 0 | 1 | 0 |
| ethsi1의 PTP 포트 | MASTER | ptp4l 종료 코드 255 | MASTER |
| SI CL1의 포트 1 / AS capable | SLAVE / yes | 미측정 | SLAVE / yes |
| brsi1에서 192.168.1.1로 ICMP | 2/2 | 2/2 | 2/2 |

수정 전에는 ptp4l이 요청한 타임스탬프 모드를 ethsi1이 지원하지 않는다고 기록한 직후
시계 생성에 실패했다. 수정 후와 참조에서는 링크 재구성 중 `SIOCETHTOOL` 경고와
`FAULTY` 전환이 보였지만 링크 복원 후 `MASTER`로 돌아왔고 pmc로 상태를 다시 확인했다.
CL1의 세 번의 조회에서도 모두 `SLAVE`, `AS capable: yes`가 나왔다.
시각 오차, 지터, 장시간 안정성은 측정하지 않았다.

참조와 수정본 모두 FF-A 알림 설정에서 -95를 반환한다. 이는 RX/TX 등록 실패와 구별된다.
두 환경 모두 SMM Gateway가 TS Logging Service 탐색에 실패한 뒤 콘솔로 전환한다.
릴리스 노트에는 TS Logging Service 비활성화가 명시돼 있다. 이 공통 로그들은 억제하지 않았다.

## 검증 방식과 증거

`./yocto_build.sh --machine apollo-fvp --keep-conf`에 타깃 `optee-os`, `linux-yocto-rt`를 순서대로
지정하고, 마지막에는 타깃을 생략해 `nexios-image`를 빌드했다.
각각 1,849개, 1,209개, 9,062개 태스크가 성공했다. FVP 관련 호스트 테스트 55개가 통과했다.
로컬 해시 동등성 서버와 sstate 미러를 함께 쓰는 데 대한 BitBake 경고가 있었다.

참조는 Apollo 전용 배너 검사를 제외하고 실제 콘솔 출력으로 판정했다.
수정 전에는 러너가 Linux 시작부터 로그인 문자열을 보내 부팅 도중 재시도 한도를 소진했다.
시리얼 콘솔에 직접 입력해 원래 서비스 오류를 확인했다.
비교용 실행은 AP와 CL1에 질의하기 위해 보조 스크립트와 로그인 입력을 사용했다.
실행별 명령과 동시 실행 부하가 달라 러너 종료 시간으로 부팅 성능을 비교하지 않았다.

- [참조 AP](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/ref-check/terminal_ns_uart0_5004.log) · [참조 CL1](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/ref-check/terminal_uart_si_cluster1_5002.log)
- [수정 전 AP](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/before/terminal_ns_uart0_5011.log) · [수정 전 SCP](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/before/terminal_uart_si_cluster0_5008.log)
- [수정 후 AP](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/fixed/terminal_ns_uart0_5018.log) · [보안 콘솔](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/fixed/terminal_sec_uart_5017.log) · [CL1](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/fixed/terminal_uart_si_cluster1_5016.log) · [SCP](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/fixed/terminal_uart_si_cluster0_5015.log)
- [비교 로그 발췌](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/comparison.txt) · [제품 빌드](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/image.log) · [호스트 테스트](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/host.log)

### 자동 로그인 재검증

[헤드리스 러너](../../scripts/run/runfvp_log_boot.py)가 개행 없는 로그인과 셸 프롬프트를
즉시 기록하도록 변경했다. 커서 위치 응답을 계정 입력으로 보내던 동작을 제거하고
새 로그인 프롬프트에 한 번만 응답한다.
[최종 실행](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/verified/summary.txt)은
비교용 수정본과 동일한 초기 이미지 해시로 시작했다. 별도 입력 없이 로그인 시도 1회,
부팅 5개 도메인과 로그인 후 명령을 통과했다.
[AP 콘솔](../../build/qbox-apollo-qvp/fvp-v23-compare-1213/verified/terminal_ns_uart0_5004.log)에서
커널 버전, ptp4l active, 실패 서비스 0개, FF-A 장치 7개를 다시 확인했다.
실행 도중 커서 응답에 의한 잘못된 로그인이나 셸 명령 오류가 없었다.
BSP 실패 셸 프롬프트 처리와 타입 표기 정리는 실행 시작 후 호스트 테스트로 확인했다.

## QVP 적용 제안

1. **현재 주소 배치를 유지하고 OP-TEE만 단계적으로 올린다.**
   [QBox 메모리](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/memory.lua)와
   [QVP Linux DT](https://github.com/cometzero/linux/blob/9ef06cad0501b719ac3b0caa000656f92423ca7a/arch/arm64/boot/dts/hsoc/apollo-qvp-saturn-v.dts)는
   두 번째 뱅크를 `0x20000000000`에서 2 GiB로 정의한다.
   [QVP TF-A](../../hsoc-stack/components/primary_compute/trusted-firmware-a/plat/arm/board/automotive_rd/platform/apollo_qvp/include/platform_def.h)도 같은 시작 주소를 사용한다.
   QVP용 OP-TEE 포트를 v2.3의 4d0b6a60dabc에서 만들 때 DRAM 상수는 별도로 둔다.
   FPGA 선택 옵션은 UART 클럭도 바꾸므로 메모리만 맞추려고 사용하지 않는다.
2. **GIC view를 독립적으로 검증한다.**
   [QBox GIC 구성](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/system.lua)에는
   view 0과 AP용 창이 모두 있다. TF-A의 AP용 GICD와 GICR은 각각 `0x20800000`, `0x20880000`이다.
   OP-TEE의 접근 권한과 각 CPU의 재분배기 탐색을 확인한다. 4코어에서 먼저 FF-A 버퍼 매핑,
   endpoint 열거, PFDI, CPU hotplug 및 suspend/resume을 검사한 뒤 16코어로 확장한다.
3. **공용 RPMsg 드라이버의 효과를 QVP에서 확인한다.**
   QVP 전용 레시피나 모델은 이번에 수정하지 않았다. 다음 QVP 커널 빌드에는 공용 드라이버 변경이 들어간다.
   AP의 `systemctl is-active ptp4l@ethsi1`과 `pmc -u -b 0 -f /etc/linuxptp/ptp4l.conf 'GET PORT_DATA_SET'`,
   CL1의 `net gptp 1`을 함께 수집한다. [Arm의 gPTP 판정](../../sw-ref-stack/test_automation/tests/utils/gptp_utils.py)은
   CL1에서 `SLAVE`와 `AS capable: yes`를 요구한다. 역할 검증과 시각 오차 측정은 별개다.
4. **FVP와 같은 22 GiB 주소 배치로의 변경은 후속 작업으로 분리한다.**
   필요하면 QBox RAM과 DMA 도달 범위, TF-A, OP-TEE, U-Boot, Linux DT, 메모리 제한 및 예약 영역을
   한 구성에서 함께 바꾼다. 변경 후 상위 뱅크에서 실제로 할당된 FF-A RX/TX 버퍼와 DMA 전송을 확인한다.

위 비교 시점의 QVP 확인은 소스와 BitBake 변수 대조까지였다.
후속 포팅과 실행 결과는 [Apollo QVP v2.3 검증](apollo-qvp-optee-v2.3-ko.md)에 정리했다.
