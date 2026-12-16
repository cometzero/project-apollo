# Arm Zena CSS v2.3과 Apollo Baremetal 적용 차이

## 1·2단계 적용 결과 (2026-12-14)

아래 최초 조사 이후 두 플랫폼의 4코어 Cfg2 제품 이미지를 다시 빌드하고 부팅했다.

- **FVP** — [defconfig](../../hsoc-stack/components/primary_compute/linux/arch/arm64/configs/apollo_fvp_defconfig#L323)에 ARM_CMN, ARM_SMMU_V3_PMU, ARM_SPE_PMU를 켰다.
  [Arm의 장치 목록](../../sw-ref-stack/test_automation/test_automation/configs/baremetal_config.yaml#L135) 10개가 모두 등록됐다.
  4개 CPU에서 cycles와 instructions가 증가했다. SPE 데이터 0.607 MB를 디코딩해 l1d-access 약 6천 샘플을 확인했다.
  CONTEXT 패킷이 없어 스레드별 귀속은 부정확할 수 있다.
- **FVP 측정 한계** — DSU 이벤트 0x2a·0x2b, CMN 이벤트 3개, SMMU PMCG 6개의 transaction 값은 0이었다.
  직접 디스크 읽기에서도 CMN과 첫 PMCG는 0이었으며 게스트의 IOMMU 그룹 수는 0이었다.
  따라서 해당 경로의 실제 계수는 미확인이다. DSU l3d_cache 별칭은 제공되지 않았다.
  [Arm 사용자 가이드](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L3499)는 이 예제가 FPGA에서 측정됐다고 명시한다.
- **QVP** — [공통 DT](https://github.com/cometzero/linux/blob/9ef06cad0501b719ac3b0caa000656f92423ca7a/arch/arm64/boot/dts/hsoc/apollo-qvp.dtsi)에 Cortex-A720AE PMU를 PPI 7, level-high로 연결했다.
  4·16코어 DTB를 검사했고 4코어에서 [회귀 시험](../../qa-tests/tests/ap/devices/test_cpu_pmu.py)을 실행했다.
  코어별 cycles와 INTID 23 오버플로가 통과했다. 재시험에서 샘플 9개와 인터럽트 9회를 확인했다.
  instructions는 [정밀 icount 조건](../../hsoc-stack/tools/qemu/target/arm/cpregs-pmu.c#L94) 때문에 기본 MULTI 모드에서 미지원이다.
- 로컬 증거는 `build/qbox-apollo-qvp/perf-fvp-1214/{run,recheck}`와 `build/qbox-apollo-qvp/perf-qvp-1214/{runtime,recheck}`에 있다.

## QVP SCMI Performance 후속 검증 (2026-12-14)

4코어 Cfg2에서 [QVP Yocto 설정](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-bsp/scp-firmware/scp-firmware-apollo-qvp.inc#L11)으로
SCMI Performance Fast Channels를 켰다. SI CL0는 40 ms마다 공유 메모리를 확인한다.
WFI와 기존 SCMI 응답 기한은 유지했다. SCP 단독 빌드 기본값은 그대로다.

policy0의 powersave와 performance를 100쌍씩 요청했다. 표의 시간 초과 건수는
AP 콘솔의 `timed out in resp`를 기준으로 세었다.

| 이미지 | 전환 시험 전 | 시험 중 | 주파수 레벨 전송 경로 |
|---|---:|---:|---|
| 기존, 첫 실행 | 3 | 1 | cpufreq `-110` 및 뒤늦은 응답 기록 |
| 기존, 재실행 | 0 | 0 | `scmi_xfer_begin`과 `scmi_xfer_end` |
| Fast Channels | 0 | 0 | `scmi_fc_call` 304건, Performance mailbox 전송 0건 |

[Linux 드라이버](../../hsoc-stack/components/primary_compute/linux/drivers/firmware/arm_scmi/perf.c#L716)는
공유 메모리로 LEVEL_SET과 LEVEL_GET을 처리한다. 304건은 읽기와 쓰기를 합한 호출 수다.
별도 4회 전환에서 `cpuinfo_cur_freq`가 1.8 GHz와 2.0 GHz를 번갈아 보고했다.
[회귀 시험](../../qa-tests/tests/ap/power/test_scmi_fast_channels.py)은 정책 최솟값과 최댓값에 도달하는지,
두 명령이 Fast Channel을 사용하는지 전용 tracefs 인스턴스에서 검사한다.

일반 Product 회귀 시험은 텔레메트리 3개, Fast Channel 1개, cpufreq 정책 1개가 통과했다.
첫 부팅의 SCMI 초기화에서 응답 시간 초과 8건과 도메인 2의 LIMITS_SET(0x05)
Fast Channel 조회 실패가 있었다. Linux가 해당 명령을 일반 메시지로 전환했다.
두 번째 부팅에서는 시간 초과가 없었다. 두 부팅 모두 cpufreq 전환 실패는 없었다.

일반 SCMI 초기화와 Raw QoS는 계속 mailbox를 사용한다. 기존 지연의 발생 지점,
실제 DVFS에 따른 실행 속도 변화와 이번 구성의 idle CPU 비용은 미확인이다.
로컬 증거는 `build/qbox-apollo-qvp/scmi-perf-1214/`의 `baseline`, `mailbox`, `fast`, `regression`에 있다.

### SCMI 초기화 지연 추가 분석

기존 `regression/target/run-0001`은 SCMI Base 확인 이후 응답 시간 초과와
`Ignoring spurious A2P IRQ`가 각각 8건이었다. 확장 이름 조회 두 건과 도메인 2
LIMITS_SET용 Fast Channel 조회 한 건은 실패한 명령을 식별할 수 있다.
[Linux의 대기 경로](../../hsoc-stack/components/primary_compute/linux/drivers/firmware/arm_scmi/driver.c#L1321)는
30 ms를 100 Hz 커널의 3 jiffies로 변환한다. [수신 콜백](../../hsoc-stack/components/primary_compute/linux/drivers/firmware/arm_scmi/transports/mailbox.c#L63)은
공유 메모리가 아직 사용 중이면 이전 응답을 새 요청과 연결하지 않도록 IRQ를 무시한다.
해당 로그만으로 나머지 5건의 명령이나 지연 위치는 알 수 없다.

동일한 Cfg2 Product로 AP와 SI CL0의 비보안 MHU 송수신 프레임 네 곳에 추적을 켰다.
요청과 응답의 SCMI 헤더를 비교하고 채널 0의 IRQ와 clear 순서를 확인했다.
수치는 SystemC 시각으로 계산한 ms 단위다. 서로 다른 CPU가 같은 SystemC 시각에
진행할 수 있으므로 0 ms 기록도 발생한다. Linux에서 기다린 시간과 직접 비교할 수 없다.

| 실행 | 전역 quantum | 초기화 요청/응답 | AP 시간 초과 | 관찰 결과 |
|---|---:|---:|---:|---|
| a, b, c | 10 ms | 각각 69/69 | 0 | 부팅 PASS. 첫 도메인 이름 조회가 각각 29.758, 30.153, 26.882 ms로 가장 길었다. |
| d | 10 ms | 69/69 | 0 | 같은 조회가 29.727 ms. AP 로그인 프롬프트 도달, CL1 PFDI 준비 표시 누락으로 전체 BLOCKED |
| q1a | 1 ms | 1/1 | 1 | 호스트 병렬 컴파일 중 Base 버전 응답이 늦어 드라이버 probe 실패. 전체 BLOCKED |
| e | 10 ms | 69/69 | 0 | 첫 도메인 이름 조회 20.132 ms. 부팅 PASS |
| q1b | 1 ms | 69/69 | 1 | 부팅 PASS. 도메인 0 확장 이름 조회 실패, 기본 이름으로 대체 |

q1a의 토큰 1은 AP 요청부터 SI 요청 clear까지 0.705 ms, 이후 SI 응답까지
47.777 ms, 응답 IRQ부터 AP clear까지 12.718 ms였다. 응답의 헤더는 요청과
동일한 `0x44000`이고 상태는 성공, Base 버전은 2.0이었다. AP 로그에는
시간 초과 뒤 `Message for 1 type 0 is not expected!`가 남았다.
호스트에서 로그 파일을 읽은 시각으로도 중간 구간이 약 47 ms로 가장 길었다.
이 구간에는 SCP 이벤트 처리, 공유 메모리 쓰기, MHU 전송 및 호스트 스케줄링이 포함된다.

정상 초기화에서도 토큰 61에 `0x13:0x04 (-1)`이 기록된다. 요청의 도메인 ID는 4이고
[SCP의 DESCRIBE_LEVELS 처리](../../hsoc-stack/components/system_mgmt/scp-firmware/module/scmi_perf/src/scmi_perf_protocol_ops.c#L718)는
QoS 전용 도메인에 `SCMI_NOT_SUPPORTED`를 반환한다. 이 응답은 정상적으로 전달됐다.

q1b에서 기존 로그의 도메인 0 확장 이름 조회 실패를 재현했다. 토큰 16
(`0x13:0x0c`, 헤더 `0x404c0c`)의 요청부터 SI clear까지 0.314 ms, SI clear부터
응답 전송까지 34.235 ms, 응답 IRQ부터 AP clear까지 0.270 ms였다.
응답 상태는 성공이었지만 Linux는 이미 대기 기한을 넘겨 짧은 이름을 사용했다.
호스트 로그 관측 시간도 중간 구간이 약 34 ms였다. 같은 명령의 도메인 1~4는
각각 4.062, 6.165, 5.082, 4.062 ms에 끝났다.

기본 [10 ms quantum](../../hsoc-stack/tools/qbox-platform/platforms/apollo/vp/qvp.lua#L8)에서도
5회 모두 첫 이름 조회가 가장 느렸다. 1 ms로 줄여도 시간 초과가 발생했으며
호스트 부하가 달라 두 설정의 실패율을 비교할 수 없다. 기존 8건 모두가
같은 원인인지는 미확인이다. 게스트 기한과 QVP 기본값을 유지했다.

다음 계측은 [이름 조회 핸들러](../../hsoc-stack/components/system_mgmt/scp-firmware/module/scmi_perf/src/scmi_perf_protocol_ops.c#L1347)
진입과 종료, [공유 메모리 복사 및 응답 요청](../../hsoc-stack/components/system_mgmt/scp-firmware/module/transport/src/mod_transport.c#L261),
[MHU 송신 채널 대기](../../hsoc-stack/components/system_mgmt/scp-firmware/module/mhu3/src/mod_mhu3.c#L357)를
나눠야 한다. 첫 실행의 TCG 변환 비용과 스레드 실행 대기도 구분해야 한다.

로컬 증거는 `build/qbox-apollo-qvp/scmi-init/` 아래 각 실행의 `*mhu*.log`,
`stages.tsv`, AP·CL0 콘솔과 `summary.txt`에 있다. `stages.tsv`는 토큰, 프로토콜,
명령, 시작 시각, 요청 IRQ까지, SI clear까지, 응답까지, 응답 IRQ까지, AP clear까지,
전체 소요 시간 순이다. 헤더 식별자는 10진수다.

### QVP의 Linux SCMI 응답 대기 시간 변경 (2026-12-15)

[QVP 공통 DT](https://github.com/cometzero/linux/blob/9ef06cad0501b719ac3b0caa000656f92423ca7a/arch/arm64/boot/dts/hsoc/apollo-qvp.dtsi#L139)에
`arm,max-rx-timeout-ms = <1000>`을 지정했다. 위 분석 당시의 30 ms에서 1초로 늘렸다.
응답이 오면 즉시 대기가 끝나지만 무응답 시 오류 판정이 늦어진다.
SCP 송신 채널 대기, FVP 및 QVP 기본 quantum은 유지했다.

4·16코어 DTB를 별도 컴파일해 속성값을 확인했다. Yocto Cfg2 4코어 Product에서
기본 10 ms와 시험용 1 ms quantum으로 각각 부팅했다. 두 실행 모두 부팅 PASS,
Linux 수신 제한 1000 ms, 초기화 요청과 응답 69쌍, 시간 초과 0건이었다.
SystemC 기록상 최장 왕복은 각각 20.061 ms와 24.352 ms였다. 이번 실행에서는
기존 30 ms를 넘긴 사례가 없었다. 증거는 `build/qbox-apollo-qvp/scmi-1000ms-1215/`의
`default`와 `q1`에 있다.

## 3단계 QVP 오류 처리 검증 (2026-12-15)

Cfg2 4코어 `nexios-image`를 빌드하고 Linux 로그인 후
[오류 주입 시험](../../qa-tests/tests/si_cl0/safety/test_ras_injection.py) 6건을 한 세션에서 실행했다.
RSE에 이미 존재하는 ATW11을 사용해 SCP의 AP GIC FMU 접근 검사를 복원했다.
QBox에서 GICT 직접 인터럽트와 FMU 경로를 분리하고, R82AE 및 CMN 오류를 System FMU에 연결했다.
QVP SCP는 오류 원인을 수집한 다음 하위부터 상위 순서로 W1C 상태를 해제한다.

| 주입 대상 | 관찰 결과 | 판정 |
|---|---|---|
| AP GIC SPI RAM CE | SI CL0가 `0xD0770000`의 ERR1을 처리하고 복구 불필요로 판정 | PASS |
| AP GIC FMU 비치명 오류 | ERI 장치 `0x16`, 노드 0, SM 24 | PASS |
| R82AE CL0 코어 0 CE | FHI 장치 `0x1a`, 노드 23, 레코드 1 상태 `0x4e000012` | PASS |
| R82AE CL1 코어 1 CE | FHI 장치 `0x1e`, 노드 160, 레코드 1 상태 `0x4e000012` | PASS |
| CMN HN-S NS CE | SRA3, Linux CPER #2 `corrected`, 상태 `0x51000000` | PASS |
| CMN HN-I NS DE | SRA6, Linux CPER #3 `recoverable`, 상태 `0x50800000` | PASS |

CMN 두 건 모두 SCP가 읽은 상태와 Linux에 기록된 값이 일치했다.
오류 처리 직후 두 노드 모두 ERRSTATUS가 0으로 돌아왔다.
QBox CTest 77건과 Lua 구성 검사 98건도 통과했다.
로컬 근거는 `build/qbox-apollo-qvp/ras-v23/`의 `image.log`, `layout-2.log`,
`qa/report.html`, `qa/target/run-0001/`에 있다.
치명 오류에 의한 시스템 재시작, 16코어 실행, FVP와의 시간 동등성은 이번 시험에서 확인하지 않았다.

## 4단계 Arm Baremetal 데모 이식 (2026-12-15)

Apollo QVP Cfg2 4코어 제품 이미지에서 [재현 절차](../../qa-tests/PORTING-v2.3.md)를
실행했다. 시험별로 WIC, 캡슐 디스크, 플래시, OTP를 분리했다.
`--copy-disks`는 재부팅 때 SI 로더가 다시 여는 CL0·CL1 이미지와 CL1 ELF도 보관한다.

- **AP GIC** — 기존 UE 입력은 ERRINS2LOC만 유효해 모델이 CE로 처리했다.
  QVP CL0에서 ERRINS1VALID도 설정해 비트 0과 2를 함께 주입한다.
  FMU 인터럽트 로그가 CLI 종료 문구를 나누는 경우에도 원본 로그에서 경로와 상태를 판정한다.
- **CAM** — QVP의 RPMsg 피어 지연이 기존 gPTP 기준 1 ms를 넘어 CL1이
  `DISABLED`에 머물렀다. QVP에서만 임계값을 250 ms로 조정했다.
  스트림 초기화와 첫 이벤트 대기 시간은 10초다. 이후 이벤트 기한은
  실측 보정 결과에 Arm 예제의 1초 여유를 더한다. 포트 상태만으로 시계 정밀도를 보증할 수 없다.
- **DICE** — 8 KiB 예약 영역에서 두 번 추출한 3,562바이트 BCC가 일치했다.
  TCP 단일 수신에서 잘릴 수 있어 전체 길이를 모아 Arm 형식 검사기에 전달했다.
  예제 키로 복호화한 평문까지 확인했다. 실서비스의 인증서 신뢰 체인은 시험하지 않았다.
- **연속 부분 FWU** — 시스템 리셋 후 SMCF 인터럽트가 남아 CL0 초기화에서
  `duplicate_event`가 발생했다. SI GIC 리셋 전에 MGI 5개의 샘플링과 인터럽트를
  초기화하고 진행 중인 DMA의 완료 통지를 무효화했다. 같은 서명 캡슐을 두 번 적용한다.
  QVP의 SI 로더는 로컬 SRAM에 입력 파일을 다시 적으므로 뱅크와 ESRT만으로
  캡슐에 포함된 SI 바이너리가 실행됐다고 판정할 수 없다.

로컬 근거 경로는 `build/qbox-apollo-qvp/arm-qa4/` 아래다. DICE와 FWU는
GIC UE 수정 직전 이미지, RAS와 CAM은 수정 후 이미지(`image2.log`, 9,573개 태스크 성공)를 사용했다.

| 시험 | 관찰 결과 | 근거 |
|---|---|---|
| RAS 46건 PASS | AP GIC CE·비치명 UE·FMU, R82AE CL0·CL1 전 코어 CE·DE, CMN Root 비전파와 NS CPER, CLI 오류 입력 | `ras2/report.html` |
| DICE 6건 PASS | 부팅·메모리 인계, 도구, BCC 재현성, 연결 거절과 복호화 | `dice-rkp/report.html` |
| 연속 부분 FWU 1건 PASS | A→B→A, 각 Trial→Regular와 Linux 진입. ESRT에서 SCP·FIP·SI CL1 세 항목만 갱신되고 RSE 두 항목은 유지 | `fwu/qual/summary.json`, `fwu/qual/report.html` |
| CAM 서비스·HIPC PASS | 서비스 설정과 마운트, 양방향 ping. `cam4`에서는 CL1에서 보낸 4회 중 3회 응답 | `cam4`, `cam6`의 `target/run-0001/commands.jsonl` |
| gPTP 단독 재시험 PASS | ptp4l 중지·시작 후 각각 60초 대기하고 CL1 포트 1의 DISABLED→SLAVE와 AP 서비스 활성 상태 확인 | `gptp/report.html` |
| CAM 단일 연결 FAIL | CSD 4개 각 104바이트 확인 후 스트림 0의 초기화 시간 초과. 클라이언트 대기 중 시험 중단 | `cam6/target/run-0001/qbox-safety-island-cl1.log` |
| CAM 다중 연결·논리 위반·시간 위반 NOT_RUN | 선행 연결에서 정상 이벤트와 종료를 확인하지 못함 | `cam6/report.html` |

### CAM 최초 장애 분석

`cam5`의 AP에서 ptp4l이 송신 타임스탬프를 받지 못해 `MASTER → FAULTY`로 바뀌었다.
ethsi1 통계는 TX 322건, TX errors 155,368건이었다.
[Linux rpmsg_net](../../hsoc-stack/components/primary_compute/linux/drivers/net/rpmsg_net.c#L109)은
`rpmsg_trysend` 실패 시마다 카운터를 올리고 `NETDEV_TX_BUSY`를 반환한다.
이 수치는 고유 패킷 손실 수로 해석할 수 없다.

`cam6`은 ptp4l을 중지하지 않고 `SLAVE`를 확인한 후 실행했다. CL1 시각 05:55.510에
첫 설정을 읽고 06:04.806에 `state init to start timeout`을 기록했다.
CL0에서 CL1 4개 코어의 PFDI 감시 시간이 만료됐지만 CL1 셸은 계속 응답했다.
의도한 시간 위반 시험은 이 초기화 오류와 별개다.

초기 CAM의 `cam-service/src/cam_stream.c`는 Zephyr에서 `SIGEV_SIGNAL`을 쓰고
콜백이 pthread mutex를 잠근다. [Zephyr 타이머](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/lib/posix/options/timer.c#L144)는
이 경로에서 커널 타이머 콜백을 직접 호출한다.
[커널 mutex](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/kernel/mutex.c#L115)는
ISR에서 잠글 수 없다. 이것이 관측된 정지의 원인인지는 아직 확인하지 못했다.

세 세션의 부팅이 겹친 `cam2`, `ras2`, `fwu/qual` 마지막 부팅에서
`arm_si_rproc`의 ACK 대기가 만료됐다(`probe failed with error -19`).
이때 `ethsi1`이 없어 CAM의 양방향 통신 시험은 실패했다. FWU 판정은 뱅크와 ESRT,
부팅 상태에 한정하며 마지막 부팅에서 CL1 통신 성공을 뜻하지 않는다.
SI GIC 실주입, 리셋을 유발하는 치명 오류, 전체 캡슐과 서로 다른 버전의 연속 갱신은 미검증이다.

### QVP CAM 후속 수정 (2026-12-15)

기존 `arm-qa4` 결과와 구분하여 `build/qbox-apollo-qvp/cam-fix/`에 로그를 보관했다.
최초 수정 후 두 실행(`streams`, `streams2`)에서 CL1이 `ELR_ELn=0x1400448e0`,
`FAR_ELn=0x10`으로 중단됐다. 당시 ELF에서 명령은 `gptp_get_hdr`의
`ldr x0, [x0, #16]`이며 두 번째 실행은 gPTP 스레드에서 x0가 0이었다.

[Zephyr Pdelay 상태 머신](../../hsoc-stack/components/system_mgmt/zephyrproject/zephyr/subsys/net/l2/ethernet/gptp/gptp_md.c)에서
인터벌 만료와 다음 요청 사이에 응답이 도착하면 이전 버퍼를 버린 뒤에도 수신 횟수가 남았다.
[회귀 시험](../../tests/test_zephyr_gptp_pdelay.py)으로 지연 응답과 Follow_Up을 재현했다.
새 요청에서 두 카운터도 함께 초기화한다. 이 변경은 공통 Zephyr 소스에 적용된다.
예외 당시 호출자 주소는 수집되지 않아 이 경로가 유일한 원인인지는 확인할 수 없다.

다음 설정은 Apollo QVP에만 적용한다. CL1의 피어 지연 임계값은 포트 선택 조건이다.

| 구간 | 기존 | 변경 |
|---|---|---|
| Linux의 SI 연결 ACK 대기 | 5초 | 30초 |
| CL1의 RPMsg 송신 잠금 대기 | 즉시 반환 | 최대 2초. AP 송신 버퍼는 비차단 방식 유지 |
| Zephyr 네트워크 컨텍스트 및 연결 슬롯 | 각각 10개 | 각각 20개 |
| TCP 패킷 할당 / 순서가 뒤바뀐 데이터 보관 | 200 ms / 2초 | 1초 / 10초 |
| ptp4l 송신 타임스탬프 대기 | 100 ms | 3초 |
| Sync·Announce / Pdelay 주기 | 1초 / 1초 | 2초 / 4초 |
| gPTP 피어 지연 허용값 | 250 ms | 1초 |
| Linux PFDI 작업 완료 대기 | 60 ms | 3초. 검사 주기와 AP 감시 기한은 유지 |
| CL0의 CL1 PFDI 온라인 보고 감시 | 25초 | 120초. 실제 장애 감지도 늦어짐 |
| CL1 로그 버퍼 / UART 셸 큐 | 4 KiB / 512 B | 32 KiB / 16 KiB |
| UART 송신 링 | 8 B | 256 B |
| CAM 초기화→시작 및 시작→첫 이벤트 | 10초 | 각 120초 |
| 이벤트 기한 | 보정값 + 1초 | 보정값 + 60초 |

[CAM 패치](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-kernel/zephyr-kernel/files/0002-cam-run-stream-timeouts-in-thread-context.patch)는
절대 기한을 Zephyr 지연 작업으로 예약한다. mutex를 사용하는 콜백은 RPMsg 시스템 작업 큐와
분리하고, 연결이 끝나면 작업이 종료된 뒤 스택과 잠금을 반환한다.
[스트림 시험](../../qa-tests/tests/si_cl1/safety/test_cam.py)은 정상 이벤트 수와 연결 종료를 확인한다.
AP 예제는 스레드 생성 전에 오류 타이머를 시작한다. 1 ms 설정에서는 첫 이벤트까지 차단할 수 있다.
시험에서 0번 스트림의 주입 시점을 90초로 옮기고, 10초 주기로 22회 실행하여
주입 전 정상 이벤트와 주입 후 기한 초과를 모두 관찰할 시간을 확보했다.
시작 상태 시간 초과는 시간 위반으로 인정하지 않는다.
포트 역할과 이벤트 판정은 실제 시계 정확도나 안전 기한 적합성을 보증하지 않는다.

#### 제품 이미지 통합 검증

- `cam`에서 CAM 6건은 통과했으나 CL0가 CL1 감시 시간 초과를 24건 기록했다.
  `qualified`에서는 120초 감시 설정으로 시간 초과는 없었지만 다중 연결 4개 중 1개만 생성됐다.
- TCP 자원과 대기를 조정한 후 `tcp`와 `complete`에서 다중 연결이 연속 통과했다.
  `tcp`는 추가 진단 명령 `net conn`이 프롬프트만 받아 종료 처리에서 중단됐다.
  기존 실패의 직접 원인이 연결 슬롯 고갈인지는 확인되지 않았다.
- `tcp-image.log`에서 Yocto 9573개 태스크가 성공했다. `complete/report.html`에서
  서비스, 양방향 HIPC, gPTP 복귀, 단일·다중 연결, 논리·시간 위반 모두 통과했다
  (7건, 674.87초). 정상 이벤트는 각각 32건과 8건, 주입한 위반은 각각 1건이었다.
- 추가 확인용 `runtime_info.py`로 AP의 `pfdi-app` 활성 상태와 CL1 네 코어의
  3000 ms 진단 실행을 확인했다. CL0 감시 시간 초과와 AP PFDI 작업 시간 초과는
  0건이었다. 부팅 중 RPMsg 준비 전 송신 오류는 남았다. 종료 시 AP `ethsi1`은
  RX 379개, TX 1215개였으며 양쪽 모두 오류와 드롭이 0건이었다.

## 최초 조사 기준

2026-12-14 기준 루트 `9003042ae011`, arm-zena-css `v2.3` (`aaaf6037cfc1`), sw-ref-stack `v2.3`.
[릴리스 변경 목록](../../arm-zena-css/documentation/topics/releasenotes.md#L17)과
[지원 구성 표](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L144)를 기준으로 조사했다.
실제 비교 대상은 `nexios-image`, Cfg2, AP 4코어, Linux 6.18.24-rt3이다.
Cfg4 ISP/GPU, 가상화, Arm SystemReady는 제외했다. MPAM 데모는
[가상화 BSP의 xl 명령을 사용](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L6184)하므로 Baremetal 결함에 포함하지 않았다.
Cfg1 전용 사항은 별도 표기했다. 16코어에는 결과를 일반화하지 않는다.

## 1. 수정이 필요한 차이

| 기능 | Apollo FVP | Apollo QVP |
|---|---|---|
| Cortex-A720AE PMUv3 | DT와 Linux의 7개 카운터 등록 로그 확인 | CPU의 PMU 인터럽트는 PPI INTID 23에 연결돼 있다. 배포 DTB에는 CPU PMU 노드가 없고 Linux의 PMUv3 기능 탐지 후 PMU 등록 로그도 없다. |
| CPU SPE, CMN-S3AE PMU, MMU-720AE PMCG | DT에 SPE 1개, CMN 1개, PMCG 6개가 있으나 커널 드라이버 3개가 꺼져 있다. | 동일한 드라이버 3개가 꺼져 있고 DTB에도 노드가 없다. QBox에서 각 장치의 이벤트와 인터럽트 동작을 먼저 확인해야 한다. |
| DSU-120AE PMU | 드라이버와 DT 노드 4개가 있다. 4코어 실행에서 각 노드가 활성화됐는지는 미확인이다. | 드라이버와 4코어용 DT 노드 1개가 있다. 현재 이미지에서 카운터 증가를 확인하지 않았다. |
| AP GIC FMU | SCP의 SI ATU에 `0xD0570000` 매핑이 있다. | 해당 영역을 명시적으로 생략했다. SI 자체 GIC FMU와 AP GIC FMU는 별개다. |
| Cortex-R82AE RAS | CL0·CL1 core/complex에 대한 FMU 등록이 있다. | SI cluster-utility 오류 레코드 뱅크가 없어 SCP 등록을 생략했다. ELF에 주입 함수가 있어도 알림·복구가 완성되지 않는다. |

### Linux 성능 모니터

[Arm perf 요구사항](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L3407)은 CPU PMU, SPE, DSU, CMN과 SMMU를 구분한다.
[Arm 공통 설정](../../sw-ref-stack/yocto/meta-arm-bsp-extras/recipes-kernel/linux/arm-bsp-extras-kmeta/cfg/arm-platforms/common-system.cfg#L33)의
활성 옵션과 두 빌드의 최종 `.config`를 대조하면 다음 세 항목이 공통으로 빠져 있다.

```text
CONFIG_ARM_SPE_PMU=y
CONFIG_ARM_CMN=y
CONFIG_ARM_SMMU_V3_PMU=y
```

[Apollo 커널 레시피](../../hsoc-stack/yocto/meta-hsoc-bsp/recipes-kernel/linux/linux-yocto-apollo-common.inc#L50)는
외부 kmeta를 제거하고 자체 defconfig와 선택한 fragment를 사용한다.
[기존 FVP DT](../../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/arm/apollo-fvp.dtsi#L639)와
[FVP defconfig](../../hsoc-stack/components/primary_compute/linux/arch/arm64/configs/apollo_fvp_defconfig#L323)부터 맞추는 편이 가장 작다.
QVP는 [CPU 인터럽트 연결](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/cpu.lua#L46)과
[DSU 정의](https://github.com/cometzero/linux/blob/9ef06cad0501b719ac3b0caa000656f92423ca7a/arch/arm64/boot/dts/hsoc/apollo.dtsi#L596)를 기준으로 CPU PMU부터 검증한다.
실행 시 `/sys/bus/event_source/devices`, `perf list`, 부하 전후의 `perf stat`과 SPE 레코드를 각각 확인한다.
`perf` 패키지는 양쪽에 이미 설치되어 있다.

### QVP RAS와 FMU

- [FVP ATU](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-fvp/si0_ramfw/config_si0_platform.c#L156)와
  [QVP ATU](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_si0_platform.c#L176)가 다르다.
  [QVP FMU 설정](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_fmu.c#L149)은 여전히 ATW11을 참조한다.
  해당 창의 실제 대상, AP GIC FMU 모델과 부모 FMU 경로를 함께 확인해야 한다.
- [FVP R82AE 등록](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-fvp/si0_ramfw/config_ras_handlers.c#L47)과
  [QVP 생략 사유](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_ras_handlers.c#L238)를 대조했다.
  먼저 모델에 오류 레코드와 FMU 통지를 구현하고 SCP 등록을 복원한다.
- GIC-720AE와 CMN-S3AE의 SCP 처리 함수는 양쪽 ELF에 있다. 현재 두 DTB 모두 RAS FFH 노드 2개와 SPI 57·58이 있다.
  QVP에서 [CMN 모델](../../hsoc-stack/tools/qbox-platform/systemc-components/host_cmn_cyprus/include/host_cmn_cyprus.h)의 노드 탐색과
  [AP CPU RAS 모델](../../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/si_cl0/safety.lua#L201)만으로 CMN 및 GIC 자체 오류 전달을 입증할 수 없다.
  [GIC](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L2293)와
  [CMN](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L2377)은 주입, IRQ/FMU, SCP 처리, Linux CPER 또는 문서가 요구하는 복구 결과를 개별 확인해야 한다.

## 2. 구성은 반영됐고 동작 검증이 남은 항목

| v2.3 기능 | 현재 근거 | 남은 확인 |
|---|---|---|
| SCMI Performance 4.1과 QoS | 두 SCP ELF에 QoS 도메인이 있다. [FVP](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-fvp/si0_ramfw/Firmware.cmake#L31)는 Fast Channels를 켜고 [QVP](../../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/Firmware.cmake#L31)는 의도적으로 mailbox를 사용한다. | QVP 재시험에서 SCP `0x13:0x7 E_TIMEOUT`과 Linux cpufreq `-110` 2건이 기록됐다. 두 현상의 인과관계는 미확정이다. [Arm 성능 프로토콜 테스트](../../sw-ref-stack/test_automation/tests/test_scmi_perf)로 버전, 도메인, QoS 명령을 분리 검증한다. |
| [System Telemetry](../../arm-zena-css/documentation/topics/design/system_telemetry.md#L83) | 양쪽 커널에 SCMI telemetry가 있고 rootfs에 `stlm`이 있다. [이전 QVP 시험](../../qa-tests/PORTING-v2.3.md)에 샘플 증가 기록이 있다. | 현재 두 이미지의 1초 간격 `sensor_max` 및 `sensor_avg` 변화와 원상복구를 재확인한다. 참조 모델도 시험용 데이터다. |
| [CPU 격리](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L2586) | 양쪽에 rasdaemon과 `ts-ras-inject`가 있다. 배포 설정의 `CPU_ISOLATION_ENABLE=no`는 Arm 기본값이다. | 별도 시험에서만 활성화하고 오류 임계값 도달 후 online CPU 집합과 복원 결과를 확인한다. |
| [CAM](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L4940) | 양쪽에 cam-tool, cam-app-example이 있고 CL1 콘솔에 서비스 설정이 출력된다. | RPMsg 연결 후 정상 이벤트, 기한 위반, 연결 해제와 재접속을 검증한다. QVP 첫 부팅은 RPMsg 연결이 지연돼 차단됐고 재시험은 성공했다. |
| [DICE와 RKP](../../arm-zena-css/documentation/topics/user_guide/reproduce.md#L6537) | 양쪽 RSE에 `TFM_PARTITION_DPE=ON`, TF-A에 `DICE_PROTECTION_ENVIRONMENT=1`, 커널에 OPEN_DICE, DT에 예약 메모리, rootfs에 `/root/dice-bcc-client.py`가 있다. | BCC 전달과 호스트 서버의 데모 키 반환·복호화는 별개다. 두 단계 모두 최신 이미지에서 확인이 필요하다. |
| [BL31/32/33 암호화](../../arm-zena-css/documentation/topics/design/boot_process.md#L374) | 두 TF-A 빌드의 세 ENCRYPT 옵션이 1이고 AES-GCM과 세 암호화 산출물, Linux 부팅을 확인했다. | 가속기 사용 경로와 QVP의 하드웨어 수준 동등성은 부팅만으로 확정할 수 없다. |
| [부분 및 연속 FWU](../../arm-zena-css/documentation/topics/design/secure_firmware_update.md#L48) | 양쪽 FAT 디스크에 fw.cap과 partial-fw.cap이 있다. 배포 캡슐 바이트와 일치하며 부분 업데이트 대상은 SCP-FW, FIP, SI-CL1이다. | 복제한 플래시와 OTP를 유지한 상태에서 연속 2회 갱신, RSE 불변, Trial에서 Regular로 전환을 확인한다. |
| NI-710AE | 두 CL0 로그에 NCI 탐색과 APU 설정 성공이 있다. [QVP 호스트 7개 뱅크](../../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#L1262)가 구현돼 있다. | 접근 허용·거부 및 FMU 통지를 재검증한다. [Arm의 DSU 발신 ID 제한](../../arm-zena-css/documentation/topics/releasenotes.md#L256)과 AP GIC FMU 매핑 누락은 구분한다. |

## 3. 버전과 범위

- [Arm 의존성 표](../../arm-zena-css/documentation/topics/releasenotes.md#L90)의 RSE, SCP, TF-A, OP-TEE, U-Boot, Linux PREEMPT_RT, Zephyr revision이 각 Apollo HEAD의 조상임을 `git merge-base --is-ancestor`로 확인했다. U-Boot 문서 표기는 2026.04, 실제 콘솔은 2026.07-rc1이며 기준 SHA `57460fde4ba8`은 포함돼 있다.
- Wrynose, `build/tmp`, Apollo 배포판 `auto-ad-nexios`를 사용한다. 두 플랫폼의 SCP·TF-A ELF, RSE tfm_s.axf와 Trusted Services SP 3개(SE Proxy, SMM Gateway, RAS Inject Bridge)에서 Clang/LLD 22.1.0을 확인했다. OP-TEE OS는 양쪽 core 오브젝트에서 Clang 22.1.0을 확인했다. 호스트 Ubuntu 버전은 대상 기능으로 평가하지 않았다.
- [PMC100 MBIST](../../arm-zena-css/documentation/topics/design/mbist.md#L15)는 Cfg1 전용 선택 기능이며 별도 라이선스 레이어와 소스가 필요하다. 현재 Cfg2에는 적용 대상이 아니다. SBISTC와 구분한다.

## 4. 증거와 후속 순서

이번 조사는 기존 산출물과 로그를 읽었다. 새 빌드, 오류 주입, 플래시 변경은 수행하지 않았다.
로컬 증거는 재빌드 시 바뀔 수 있다.

- `build/tmp/work/apollo_{fvp,qvp}-poky-linux/` 아래 linux-yocto-rt 최종 설정, nexios-image rootfs, SCP ELF와 CMakeCache, TF-A run.do_compile, RSE CMakeCache
- `build/tmp/deploy/images/apollo-{fvp,qvp}/` 아래 manifest, DTB, 캡슐 디스크와 JSON. DTB는 dtc로 역변환하고 FAT는 mdir로 읽었다.
- `build/qbox-apollo-qvp/atfe-1214/` 아래 fvp-login, qvp, qvp-retry의 콘솔과 판정 파일. FVP는 로그인 후 remoteproc attached, QVP는 재시험에서 로그인 프롬프트와 RPMsg 연결을 확인했다.

1. FVP 성능 드라이버 세 개를 켜고 PMU 별 실측 기준을 확보한다. FVP에서 RAS·QoS 기준 결과도 기록한다.
2. QVP CPU PMU를 연결하고 SCMI 지연을 계측한다. SPE·CMN·PMCG는 모델별 지원 범위를 확인한 뒤 DT에 반영한다.
3. QVP AP GIC FMU와 R82AE 오류 경로를 복원하고 CMN 오류 처리를 검증한다.
4. [Arm Baremetal 테스트](../../sw-ref-stack/test_automation/tests/test_baremetal_demos) 중 GIC, CMN, R82AE, CAM, DICE와 연속 FWU에 해당하는 시험을 Apollo에서 재현한다. 이미지가 변경되는 시험은 각각 독립된 복사본에서 수행한다.
