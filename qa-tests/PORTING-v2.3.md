# Apollo Cfg2 Baremetal 테스트 이식

현재 [실행 방법](README.md#cfg2-baremetal)은 Apollo FVP와 QVP 모두 지원한다.
두 플랫폼은 별도 머신 산출물을 사용한다. Arm FVP는 [FVP 어댑터](test_automation/targets/fvp.py)가
`.fvpconf`의 장치별 UART를 연결하고 QVP는 QBox가 제공하는 FIFO를 사용한다.
AP 명령 경계, SCP CLI, Zephyr 프롬프트, SSH 및 리포트 판정은 공유한다.

## v2.3 비교 범위

원본 `arm-zena-css`의 `aaaf6037cfc1`, `sw-ref-stack`의 `13cdb120e04a`에서
`demo-baremetal`은 324건이다. Cfg4 전용 41건을 빼면 Cfg2 후보는 283건이다.
`bsp-baremetal`은 31건이다. 이 수에는 실행 전제조건에 따라 건너뛸 항목도 포함된다.
가상화 시나리오 및 SystemReady는 제외한다. 원본 테스트의 PASS를 추정하지 않는다.

| 기능 | Apollo 검증 경계 |
| --- | --- |
| TF-A, RSE | 배포 testdata의 암호화 설정, FIP 헤더, MCUboot 서명 슬롯 구조, 필수·선택 이미지의 SEC_CNT와 별도의 실제 부팅 로그 |
| HIPC | [공유 메모리, Linux 스택, 양방향 ICMP·UDP·TCP 및 UDP 경계](#cfg2-hipc) |
| 성능 | CPU별 cycles와 instructions, INTID 23, DSU, CMN, SPE 메모리 샘플 및 SMMU PMCG 6개 확인. 필수 이벤트 소스 누락 시 FAIL |
| gPTP | [AP와 CL1 역할, UTC, 링크 단절과 복구](#cfg2-gptp) |
| Podman | [이미지 다운로드, 실행·삭제, 브리지, Alpine 저장소](#cfg2-podman) |
| AP 웜 리셋 | [잘못된 모드 거부, Linux와 U-Boot의 연속 리셋](#cfg2-ap-warm-reset) |
| UEFI Secure Boot | [WIC 서명 구분, UEFI 변수 유지, 미서명 커널 거부와 정상 부팅 복구](#cfg2-uefi-secure-boot) |
| SI GIC-720AE | [FMU와 SSU 통지, GICT 오류 처리 및 인자 검사](#cfg2-si-gic-720ae-ras) |
| AP GIC-720AE | [SPI 정정 오류 연속 주입과 Linux FFH 인터럽트](#cfg2-ap-gic-ffh) |
| SMCF Box 1 | [SMD 센서와 AP 클러스터 4개의 연속 샘플](#cfg2-smcf-box-1) |
| Linux 종료 | [Linux와 RSE 종료 메시지, 호스트 실행기 종료 및 QVP AP 전원 상태](#cfg2-linux-shutdown) |
| BlueChi | localrootfs와 nginx 수명 주기 및 HTTP. 최초 nginx 실행에는 외부 이미지 레지스트리 연결 필요 |
| PSA | Crypto, PS, ITS, IAT 각각의 반환 코드와 합계. 선택 패키지 IAT 미포함 시 해당 항목만 SKIP |
| SCP | [SBISTC](tests/si_cl0/safety/test_sbistc.py) 1회 및 3회 실행마다 FMU 노드 32개의 매핑과 중복·누락, 잘못된 CLI 인자 응답 |
| AP PFDI | [오류 전파](tests/ap/safety/test_primary_pfdi.py) 시작 후 새로 기록된 CPU0~3 EQ_FAIL과 DEADLCK 부재 확인 |
| DICE | 두 머신의 BCC와 클라이언트 오류 처리. QBox 호스트 별칭을 쓰는 추가 복호화 데모는 QVP 전용 |

SCP의 `test sbistc`는 설정된 16개 코어 번호 각각에 대해 FMU에 두 종류의 오류를 직접 주입한다.
AP 4코어의 PFDI에서는 TF-A가 SBISTC에 FAIL을 쓴다. watchdog 만료는
[별도 모델 시험](../doc/plan/apollo-qvp-v2.3-design-audit-ko.md#sbistc-results)으로 확인한다.

## Cfg2 SMCF Box 1

[Arm 시험](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_smcf.py)의
`test_05_box_1_telemetry_sources`를 [SI CL0 시험](tests/si_cl0/safety/test_sensor_monitoring.py)으로 이식했다.
`test smcf` 명령으로 출력을 켠 후 새 SMD 헤더 세 개로 두 주기를 구분한다.
각 주기에서 SMD 센서 하나와 AP 클러스터 0~3의 AMU 네 개가 각각 MLI 0에서
인덱스 0~11의 8비트 값 12개를 한 번씩 출력해야 한다.
두 주기 사이에 각 소스에서 최소 한 값이 변해야 한다. 시험 리포트의 MGI별 속성은
달라진 값의 개수다. 시험 종료 시 들어올 때의 출력 상태로 복원한다.

QVP Product에서 `test_smcf_survives_cpu0_idle`은 부팅부터 수집한 SCP 로그를 읽는다.
AP ATU 확인 표식 뒤에 MGI 0~4가 각각 한 번 시작하고, CPU0의 OFF→ON이 실제로
관찰되며, MGI 정지나 재시작이 없어야 한다. 이 검사는 SYSTOP 전환을 유도하지 않는다.
검사 시점까지의 캐시 갱신 오류 수를 `smcf_refresh_errors`로 따로 기록한다.
전원 전환 중 수집 유지 여부와 개별 DMA 프레임의 유효성은 별도로 판정한다.

[System Telemetry](tests/ap/devices/test_system_telemetry.py)의
`test_04_independent_de_publication`은 `sensor_max`와 `sensor_avg`를 번갈아 중지한다.
중지한 DE는 읽기가 거부되고 다른 DE의 타임스탬프는 두 번 갱신돼야 한다.
재개 후에는 두 DE의 갱신을 확인하고 종료 시 인스턴스와 DE를 비활성화한다.

QVP의 [SCP 서비스](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/smcf_service/src/mod_smcf_service.c)는
소스별 캐시를 계속 갱신한다. 디버그 출력은 1초에 최대 한 번, 다섯 소스가 모두
출력 기준 시각 이후에 갱신된 경우에만 시작한다. 한 소스가 멈추면 묶음도 대기한다.
시험이 직접 출력을 켜고 끈 QVP에서는 마지막 묶음까지 소스 순서와 값의 완전성을 확인한다.
수집 주기는 125 MHz 기준 8,000,000사이클(64 ms)이다. 샘플은 합성 데이터이며
실제 센서의 정확도나 AMU 성능 계수, 다섯 소스의 동시 샘플링을 검증하지 않는다.

## Cfg2 AP GIC FFH

[Arm TC-19](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_ras_gic_720ae.py)는
`einj -ip gic -scope ap -comp 0 -subcomp 1 -type 0 -iterations 10`을 실행한다.
[test_ap_gic_repeated_spi_ce](tests/si_cl0/safety/test_ras_injection.py)는
SCP의 ERR1 처리 메시지 10건과 10번째 반복 완료를 검사한다. SCP가 처리 메시지를 남긴 뒤
CPER 저장에 실패할 수 있으므로 별도의 `test_ap_gic_repeated_spi_ce_ffh`에서 같은 명령을
다시 실행하고 저장 실패가 없는지, Linux의 `181000.ras-ffh` 인터럽트가 정확히 10회
증가했는지 검사한다. 전용 SPI 58은 GIC INTID 90이다. 다른 오류를 동시에 주입하지 않는다.

QVP의 [오류 주입기](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/einj_tool/src/mod_einj_ras_720ae_gic.c)는
AP SPI 정정 오류를 반복 주입할 때 CL0가 GICT ERRGSR의 ERR1 비트를 지웠는지 확인한다.
한 번에 최대 1초까지 기다리며, 시간이 초과되면 주입을 중단한다.
SCP가 저장 실패를 보고하면 AP UART의 후속 응답을 기다리지 않고 해당 오류를 보고한다.

QVP의 [SCP RAS 처리기](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/module/ras_handlers/src/mod_ras_handlers.c)는
AP GIC의 정정 오류를 처리할 때 [Linux estatus](../hsoc-stack/components/primary_compute/linux/drivers/firmware/efi/estatus.c)가
이전 기록의 `block_status`를 지우지 않았다면 새 기록을 최대 16건까지 순서대로 보관한다.
SCP CLI 실행 중에는 이벤트 큐가 정지하므로 수동 시험에서도 명령 실행 후 Ctrl-D로 CLI를 종료해야 한다.
대기 중인 기록은 SCP 타이머 기준 10 ms마다 한 건씩 전달을 재시도한다.
큐가 가득 차면 새 기록의 저장 실패를 보고한다. 연속 1,000회 동안 버퍼가 사용 중이면
남은 기록 수를 오류로 보고하고 대기열을 비운다. 비정정 오류와 SI GIC는 이 큐를 사용하지 않는다.
Linux는 같은 CPER 출력을 생략할 수 있다. QVP Product에서는 IRQ 외에
[rasdaemon 기록](test_automation/checks/ras.py)도 비교한다. 각 주입 직전의
`non_standard_event` 최대 ID보다 큰 행만 읽는다. 한 번에 CE 10건을 요청하면
INTID 90 증가량과 새 행이 모두 10이어야 한다. 각 행의 Arm RAS node GUID와
syndrome 오프셋을 확인하고 GIC 레코드 1, corrected, ERRSTATUS를 검사한다.
DB 조회는 읽기 전용이다. SQLite 조회는 쓰기 트랜잭션 종료를 최대 30초 기다리고,
비동기 저장 확인에는 120초를 허용한다. [QVP 제품의 rasdaemon](../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-support/rasdaemon/rasdaemon_%.bbappend)은
조회 중에도 오류를 저장할 수 있도록 쓰기 연결에 5초의 잠금 대기 시간을 설정한다.
행이 누락되면 `journalctl -u rasdaemon`에서 `sqlite: error = 5`를 확인한다.

## Cfg2 SI GIC-720AE RAS

Arm의 [RAS 설계](../arm-zena-css/documentation/topics/design/ras.md)와
[TestSiGic720AeRas](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_ras_gic_720ae.py)를
기준으로 [SCP CLI 시험](tests/si_cl0/safety/test_ras_injection.py)을 구성했다.
SPI, SGI, PPI, Target SPI, GICR에 각각 CE와 UE를 주입한다.
PPI와 GICR 명령은 SCP에서 동일한 GICR_ERRINSR를 사용하므로 물리적으로 독립된
오류원으로 집계하지 않는다. SI의 ITS와 반복 주입 거부는 기존 인자 검사에 포함된다.

각 명령의 새 출력에서 장치 4, SM 0x10에 대한 FMU의 FHI 통지를 확인한다.
Cfg2 FVP에서 관측한 대로 CE는 노드 0xc9, UE는 0xca로 한 번씩만 전달되어야 한다.
SSU 처리, SI GIC 기준 주소 0x30000000과 해당 레코드 처리 메시지도 확인한다.
UE에서는 FMU 통지 종류와 별개로 SSU의 ERRC 상태가 필요하다.
PPI UE에서는 SGI 생성 중 오류에 대한 후속 처리까지 요구한다.
SPI UE에서는 SCP가 ICERRR 검사 전에 복구 시작 메시지를 남긴다. 이후의
`handle_gict_record failed`를 검사하고 AP UART에서 같은 이벤트 번호의 새 Linux
CPER에 `recoverable`, GIC, 레코드 번호 2가 모두 있어야 통과한다.
Linux가 같은 심각도의 CPER 출력을 5초에 두 번으로 제한하므로 SPI UE를
다른 UE보다 먼저 실행한다. QVP에서는 그 밖의 GIC 오류도 INTID 90과 DB의
component, 레코드 번호, 심각도, ERRSTATUS를 검사한다. SI SGI UE 직후에는
`pfdi get-status 0`부터 `3`까지 요청해 각 CL1 코어의 작업 스레드가 응답하는지 확인한다.
이 시험은 펌웨어의 진단·복구 경로를 검사한다. 실제 RAM 손상이나 오류 복구 시간은 측정하지 않는다.

### QVP Product의 오류 전달 경계

| 자극 | 확인하는 경로 |
|---|---|
| [AP CPU](tests/ap/safety/test_cpu_ras.py) CE·DE | 치명 오류를 주입하기 전에 INTID 89의 증가량과 `arm_event` 새 행 14건을 확인한다. Linux CPER마다 MPIDR, affinity, error_info와 DB의 각 조합별 건수가 일치해야 하고, context가 비어 있으면 실패한다. |
| [AP GIC FMU, R82AE](tests/si_cl0/safety/test_ras_injection.py) | FMU 직접 주입은 ERI, R82AE CE·DE는 FHI와 SCP 레코드를 확인한다. 각 주입 직후 INTID 90과 `non_standard_event`가 증가하지 않아야 한다. R82AE의 SCP SRAM CPER는 이 DB에 전달되지 않는다. |
| CMN HN-S·HN-I | NS는 SCP 상태, 새 Linux CPER와 DB의 vendor-defined 레코드 0을 비교한다. Root는 Linux에 전달되지 않아야 한다. 직전 SSU가 ERRC이면 FHI 후에도 ERRC 유지 통지가 필요하다. 나머지는 ERRN과 비치명 통지를 요구한다. |
| [콜드 리셋](tests/si_cl0/safety/test_ras_cold_reset.py) | 재부팅·로그인과 리셋 전 CPER 완성도를 구분한다. CMN NS는 `fatal_cper`, AP GIC는 `pre_reset_cper`를 JUnit XML과 `results.json`에 남긴다. AP GIC의 복구 가능한 UE도 SCP 정책상 콜드 리셋을 요청한다. |

## Cfg2 SI CL1 타이머와 워치독

QVP Product의 [CL1 셸 진단](../hsoc-stack/components/system_mgmt/zephyrproject/zephyr_hsoc_src/boards/hsoc/apollo_qvp_safety_island_c1/si_irq.c)을
[두 시험](tests/si_cl1/devices/test_timer_irqs.py)으로 실행한다. `qa-tests/`에서 다음과 같이 실행하면
NI 설정, AP와 CL1 간 통신 및 SI GIC의 출력 View도 같은 부팅에서 확인할 수 있다.

```sh
QBOX_APOLLO_FULL_SI_NI_TRACE=true \
QBOX_APOLLO_FULL_SI_GIC_MULTIVIEW_TRACE=true \
QBOX_APOLLO_FULL_SI_GIC_MULTIVIEW_TRACE_LIMIT=1048576 \
python3 -m pytest --platform=apollo-qvp --image=product --boot-timeout=2700 \
    tests/rse/boot/test_ni710_nci_discovery.py tests/si_cl1/devices/test_timer_irqs.py \
    tests/si_cl1/network/test_hipc_network.py::test_hipc_qvp_startup \
    tests/si_cl1/network/test_hipc_network.py::test_hipc_si_requesters \
    tests/si_cl1/network/test_hipc_network.py::test_hipc_linux_stack \
    tests/si_cl1/network/test_hipc_network.py::test_hipc_bidirectional_ping \
    tests/si_cl1/devices/test_kernel_shell.py
```

- `si_irq timer`는 SYSCLK 비교 레지스터를, `si_irq ws0`는 워치독 오프셋을 설정한다.
  각각 두 번 만료되며 ISR이 읽은 제어 레지스터는 INTID 33에서 5, INTID 36에서 3이어야 한다.
  매번 비활성화 후 원인과 pending이 모두 0인지 검사한다. WS1 리셋은 범위에서 제외한다.
- GIC 추적을 켜면 각 명령 직전의 로그 위치부터 View2의 상승·하강 두 쌍만 허용한다.
  UART와 플랫폼 표준 출력이 따로 갱신되므로 셸 응답을 받은 뒤 최대 15초간 네 전이를 기다린다.
  추적 한도에는 부팅 중에 발생하는 다른 SPI도 포함된다. 기록이 끊기면 시험이 실패한다.
  추적이 꺼져 있으면 ISR은 검사하고 View는 `NOT_RUN`으로 기록한다. FVP는 전용 명령이 없어 SKIP한다.
- NI 추적을 켜면 SMD와 Peripheral 두 게이트에서 요청자 32, HIPC 범위의 34,
  두 ID의 공유 DMI 허가를 모두 검사한다. 이 시험에는 기본 DMI 설정이 필요하다.
  정책 변경과 거부 경계, FMU 전달은 QBox의 `host_ni710ae_cfg2-tests`에서 따로 검사한다.

## Cfg2 UEFI Secure Boot

Arm의 [부팅 설계](../arm-zena-css/documentation/topics/design/boot_process.md#rd-aspen-design-boot-process-uefi-secure-boot)와
[Baremetal 원본 시험](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_uefi_secure_boot.py)을
기준으로 [Product 시험 두 건](tests/ap/security/test_uefi_secure_boot.py)을 실행한다.

* `test_deployed_kernel_signatures`는 기본 배포 WIC의 ESP에서 `Image` 서명이 한 개이고
  `Image.unsigned`에는 서명 테이블이 없는지 확인한다. 호스트 도구가 없으면 이 검사만
  SKIP한다. 별도로 지정한 QVP 디스크는 이 배포 검사 대상에 포함되지 않는다.
* `test_unsigned_kernel_image`는 Linux에서 AP를 웜 리셋하고 자동 부팅을 멈춘다.
  부트 스크립트가 재등록하기 전에 PK, KEK, db, dbx의 GUID와 속성, 크기를 확인한다.
  `virtio 0:1`에서 읽은 `Image.unsigned`에 대해 U-Boot가 `Image not authenticated`를
  출력하고 프롬프트로 돌아와야 한다. 같은 세션에서 `reset -w` 후 Linux가 새
  `boot_id`로 로그인되고 systemd가 `running`에 도달해야 한다.

[Apollo 커널 레시피](../hsoc-stack/yocto/meta-hsoc-bsp/recipes-kernel/linux/linux-yocto-apollo-common.inc)는
증분 설치 때 기존 서명이 누적되지 않도록 Kbuild 출력은 미서명으로 유지하고 배포 사본을 서명한다.
검증 범위는 개발용 키를 사용하는 Cfg2 Product와 AP 웜 리셋이다. 전원 차단 후 저장 상태,
양산용 인증서 신뢰 체인과 키 교체는 확인하지 않는다.

## Cfg2 Linux shutdown

Arm의 [종료 절차](../arm-zena-css/documentation/topics/user_guide/reproduce.md#rd-aspen-shut-down-fvp)와
[원본 시험](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_linuxshutdown.py)을
[Product 시험](tests/ap/power/test_linuxshutdown.py)으로 이식했다.
`poweroff` 직전부터 새 Linux `reboot: Power down`과 RSE `System shutdown complete`를
확인한다. 시험 정리 전에 실행기가 정상 종료해야 한다. RSE와 BL2의 재시작,
SCP 예외, TF-A ASSERT는 실패다.

- FVP는 runfvp의 종료 코드와 AP·RSE·SCP·TF-A의 telnet 연결 종료를 확인한다.
- QVP는 일반 실행에서 RSE가 종료를 알린 뒤 WFI에 남는다. 호스트 실행기가
  두 UART의 종료 메시지를 5초간 확인하고 해당 세션의 QBox를 정리한다.
  시험은 감독 프로세스에 외부 종료 신호가 없었는지 확인한다.
  `ppu_trace` 표시가 있는 시험을 선택하면 AP 네 코어의 PPU를 추적한다.
  명령 이후 각 코어에서 OFF_LOCK 설정, 동적 OFF, 리셋 인가, DYNAMIC_MIN 확인 응답,
  정적 OFF 판독과 잠금 해제를 순서대로 검사한다. 잠금 해제 직후 모델이 기록한
  PWSR은 `0x0`이어야 한다. 이후 전원 상태 변경, 리셋 해제나 재개는 실패다.
  WFI 전에 잠금을 해제한 유휴 전환은 이 종료 절차에 포함하지 않는다.

두 모델의 기능적 종료만 확인한다. 실제 전원 레일 차단과 물리적 종료 시간은 검증하지 않는다.

## Cfg2 AP warm reset

Arm의 [Primary Compute domain reset](../arm-zena-css/documentation/topics/design/boot_process.md#rd-aspen-design-primary-compute-domain-reset)
경로를 [Product 시험](tests/ap/power/test_ap_warm_reset.py)으로 검사한다.
기존 CPU RAS 오류 주입과 FWU 시험은 각각 별도로 실행한다.

| 선택 조건 | 동작 |
|---|---|
| `test_negative_invalid_reboot_mode_value_handling` | Linux의 `/sys/kernel/reboot/mode`에 잘못된 값을 쓰면 거부되고 기존 값이 유지된다. |
| `test_linux_warm_reset` | Linux에서 `warm`을 설정하고 읽어 본 뒤 `reboot`를 실행한다. |
| `test_stability_linux_warm_reset_3x` | 같은 모델에서 Linux 웜 리셋과 로그인, systemd 확인을 세 번 반복한다. |
| `test_stability_uboot_warm_reset_3x` | Linux 웜 리셋으로 U-Boot에 진입한 뒤 `reset -w`를 세 번 실행하고 마지막에 Linux로 부팅한다. |

매회 명령 직전의 UART 위치를 기록한다. 이후 RSE의 웜 리셋 완료, SCP의 `Warm reset complete`,
TF-A의 웜 리셋 감지와 SCMI 재초기화, AP의 새 U-Boot 출력을 요구한다.
TF-A가 네 코어의 OoR 성공을 보고해도 SCP가 이전 부팅의 온라인 상태 때문에
새 OoR 결과를 거부하면 실패다. RSE의 BL1 재시작과 SCP 예외도 실패다.
Linux로 복귀할 때는 새 로그인 프롬프트에서
게스트 셸을 다시 확보하고 `boot_id` 변경과 systemd의 `running` 상태를 확인한다.
`ethsi1` 장치 대기가 만료돼도 systemd가 정상으로 표시될 수 있어
`brsi1`에서 CL1(`192.168.1.1`)으로 ICMP 응답까지 확인한다.

AP만 재시작하므로 SI의 기존 상태가 남는다. 두 플랫폼의 SCP는 전원이 내려간
AP 코어의 PFDI 감시 상태를 새 OoR 결과를 받을 수 있도록 초기화한다.
CL1은 AP의 연결 요청을 받으면 공유 vring을 비우고 RPMsg 리소스 테이블을
다시 게시한 후 ACK를 보낸다.

리셋당 콘솔 대기 시간은 최소 1,800초로 잡는다. 리셋을 수행한 시험은
`destructive`로 표시해 다음 시험에서 모델을 새로 시작한다.
Arm 원본이 Cfg2에서 건너뛰는 웜·콜드 교차 시험은 제외한다.

QVP의 [실행기](../scripts/run/qbox_apollo_runtime.py)는 기존 콜드 부팅의 TF-A 단계와
로그인, Linux 재부팅과 후속 U-Boot 리셋 횟수, RSE 완료 횟수, 각 BL2의
`SDS reset syndrome = 0x8` 및 웜 리셋 감지를 대조한다. 이 조건을 만족한 유지 세션에서만
기존 증명 재사용 메시지를 허용한다. 재사용은 새 콜드 부팅 측정으로 집계하지 않는다.
CPU RAS 복구는 별도 조건을 사용한다.

QVP에서 BL2 재적재 중 RSE 응답까지 SI 시계로 10.57초가 걸려 기존 10초
제한을 넘긴 사례가 있다. 일반 리셋과 RAS가 공유하는 [RSE 응답 알람](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_si0_platform.c)은
60초로 설정한다. 응답이 도착하면 즉시 진행하며 워치독 복구용 별도 기한은
10초로 유지한다. 이 값은 시뮬레이션용이다.

FVP에서는 Linux 종료 시 Platform Fault Detection Application이 중지된 뒤
AP 전원이 내려가기 전에 온라인 감시 타임아웃이 기록될 수 있다. 이 구간은
전원 재인가 이후의 OoR 결과 거부와 분리해 보고한다.

## Cfg2 TFP

QVP Product의 [CPU RAS 시험](tests/ap/safety/test_cpu_ras.py)은 마지막에
치명적 오류를 주입해 AP를 재부팅한다. 같은 이미지로 두 번 실행해 일반 UC와
TFP를 구분한다. 두 실행은 서로 다른 결과 디렉터리를 사용한다.

```bash
cd qa-tests
python3 -m pytest --platform=apollo-qvp --image=product tests/ap/safety/test_cpu_ras.py
python3 -m pytest --platform=apollo-qvp --image=product --qvp-tfp-ierr=16 tests/ap/safety/test_cpu_ras.py
```

`--qvp-tfp-ierr`는 주입 태스크의 코어 이동을 고려해 네 AP 코어에 같은
5비트 원시값을 설정한다. 이 세션의 레코드 1 UC에만 적용되며 CE·DE는
그대로 실행한다. `16`이면 주입 이후 TF-A와 SCP에서 각각 한 번씩
`0x6000101a`와 `AXIS_BRIDGE`가 나와야 한다. SCP의 오류 해제 후 값은
0이어야 한다. 옵션을 생략하면 SCP의 일반 UC 상태는 `0x60000000`에서
0으로 바뀌며 TFP 진단이 나오지 않아야 한다.
두 실행 모두 SError, SSU ERRC, RSE 응답, U-Boot, Linux 부팅과 재로그인을 확인한다.
재기동 후 TF-A의 네 코어 OoR 성공 기록, SCP의 PFDI 보고 거부 및 감시 만료
여부도 검사한다. 반복 주입 10회에 한해 호스트 대기 한도는 900초다.
게스트에서 주입 간격과 반복 횟수는 유지한다.

v2.3 펌웨어는 4~16을 해석하고 0~3 및 17~31을 미정의로 처리한다.
[Arm 설계 표](../arm-zena-css/documentation/topics/design/tfp.md#L79)의
0~12와 차이가 있다. 이 시험은 QVP의 합성 오류 전달과 펌웨어 해석을 검증한다.

## Cfg2 Podman

Arm v2.3의 [컨테이너 시험](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_container_engine.py)을
Apollo [Product 시험](tests/ap/network/test_container_engine.py)으로 이식했다.
두 머신의 커널 설정에 `CONFIG_VETH=y`가 있어 원본에서 비활성화한 네트워크 시험도
실행한다. BlueChi의 nginx는 호스트 네트워크를 사용하므로 브리지 경로를 검증하지 않는다.

| 시험 | 판정 조건 |
|---|---|
| `pull_image` | 게스트에서 `podman pull` 후 같은 참조로 로컬 이미지를 찾는다. |
| `run_container` | `--network=none`으로 시작한 컨테이너의 전체 ID가 실행 목록에 있다. 고유 이름으로 정리한 뒤 `podman container exists`가 부재를 뜻하는 1을 반환한다. |
| `bridge` | `podman inspect`로 브리지 컨테이너의 IPv4 주소를 읽고 AP에서 해당 주소로 ping을 보낸다. 컨테이너에 `NET_RAW` 권한을 추가하지 않는다. |
| `network_connectivity` | 별도 브리지 컨테이너에서 `apk update`가 성공하고 사용 가능한 패키지가 1개 이상이다. |

`CE_TEST_IMAGE`가 있으면 그 참조를 사용한다. 없으면 환경 변수, 배포 testdata 순으로
`MIRROR_DOCKER`를 찾고 그 아래의 `alpine:3.22`를 사용한다. 기본값은
`docker.io/library/alpine:3.22`이다. 레지스트리 미러는 Alpine 패키지 저장소를 바꾸지 않는다.
실행 실패 시에도 시험용 컨테이너만 정리하며 기존 이미지와 다른 컨테이너를 일괄 삭제하지 않는다.

## Cfg2 gPTP

Arm v2.3의 `test_baremetal_demos/test_gptp.py`에 대응하는 [5개 시험](tests/ap/network/test_cfg2_services.py)을
FVP와 QVP에서 `--image=product -k 'test_cfg2_services and gptp'`로 선택한다. BSP는 제외한다.

1. Linux에서 CL1 remoteproc의 연결 또는 실행 상태와 `ethsi1`의 존재를 확인한다.
2. 링크가 올라와 있고 설정 파일과 활성화된 `ptp4l@ethsi1.service`가 있는지 확인한 뒤
   `pmc`의 `PORT_DATA_SET`에서 `MASTER`를 확인한다.
3. CL1의 `net gptp 1` 응답에서 `SLAVE`와 `AS capable: yes`를 함께 확인한다.
4. CL1의 `date get` 전후에 AP의 UTC를 읽는다. UART 대기를 포함한 두 시각의 구간에서
   앞뒤로 6초까지 허용한다. QVP의 2초 Sync 주기 3회에 해당하는 자체 기준이며
   소프트웨어 타임스탬프의 정밀도를 보증하지 않는다.
5. `ethsi1`을 내리고 게스트에서 BMCA 대기 시간 6초가 지난 뒤 CL1이 `SLAVE`에서
   벗어나는지 확인한다. 검사 실패 시에도 `finally`에서 링크를 다시 올린다.
   서비스 재시작 없이 양쪽 역할과 UTC가 복구되고 `brsi1`에서 CL1로 ping이 성공해야 한다.
   CAM의 서비스 중지·재시작 시험과 별도로 실행한다.

단절 중에는 Arm 원본과 같이 `SLAVE` 이탈만 요구한다. CL1의 Path Delay Request 주기는
FVP 1초, QVP 4초이고 응답 누락을 3회까지 허용한다. 같은 6초 동안에도 FVP는
`DISABLED`가 되고 QVP는 `AS capable: yes`인 채로 `MASTER`가 될 수 있다.

## Cfg2 HIPC

Arm v2.3의 `test_baremetal_demos/test_hipc_baremetal.py` 10개 항목을 Product에서
`-k 'test_cfg2_memory or test_hipc_network'`로 선택한다. 크기와 스트림별로 판정을 분리한다.

- [공유 메모리](tests/si_cl1/network/test_cfg2_memory.py)에서 배포 DTB와 Linux의
  `/proc/device-tree`를 각각 읽는다. 128 KiB 영역 네 개의 주소와 크기, 순서,
  CL1의 `memory-region` 참조를 검사한다. 배포 DTB 검사는 BSP에서도 실행한다.
- [통신 시험](tests/si_cl1/network/test_hipc_network.py)에서 SI remoteproc과 RPMsg 모듈,
  `ethsi1`, `brsi1`, 경로를 확인한다. AP(`192.168.1.2`)와 CL1(`192.168.1.1`)에서
  양방향 ping과 `iperf2`·`zperf` 송수신 결과를 대조한다.
- QVP Product의 추가 시험 `test_hipc_qvp_startup`은 CL1의 PFDI와 네트워크 준비,
  RPMsg 연결, AP의 `ptp4l@ethsi1` 활성 상태, OVS `brsi1`의 VLAN 200과
  `ethsi1` 포트의 `native-tagged` 모드를 확인한다. 실행 중인 `ptp4l`이
  `-S`와 `-i ethsi1`을 사용하며 `systemd-timesyncd`가 비활성인지 검사한다. 시계 동기와 링크 복구는
  [gPTP 시험](#cfg2-gptp)에서 따로 확인한다.
- UDP는 100 Kbit/s 설정으로 3초간 1024·1200·1438·1472바이트를 보내고 1438바이트는
  2·4개 동시 스트림도 실행한다. 손실과 순서 오류는 허용하지 않는다. 2500바이트는
  IPv4 재조립이 꺼진 CL1의 수신 성공을 요구하지 않으며 AP 송신 후 커널 오류와 ping 응답을 확인한다.
- TCP는 AP에서 8 MiB를 보내고 역방향은 CL1에서 1초간 보낸다. 양쪽에서 완료를 확인한다.
  QVP의 AP 송신 기한은 게스트 기준 600초다. 전송 중 메일박스 송신 큐가
  가득 차거나 virtqueue 알림 전송에 실패하면 시험도 실패한다.
  QBox AP UART에서 명령별 종료 코드 뒤에 구분자를 둔다. 커널 로그가
  같은 줄에 이어지더라도 명령의 실제 종료 코드를 판독할 수 있다.
  에뮬레이터의 전송률은 실물 성능 기준으로 쓰지 않는다.
- `test_hipc_bidirectional_ping`은 양쪽 모델에서 방향별로 응답 10개를 확인한다.
  QVP는 CL1의 `kernel uptime`으로 1초 간격 9회와 UART 왕복에 걸린 시간이 9초 이상
  34초 미만인지도 검사한다. 125 MHz에서 2³²주기만큼 시간이 뛰는 현상을 검출하기 위한
  상한이다. 현재 FVP 펌웨어에는 `kernel` 셸 명령이 없다.

## Cfg2 성능 계측

Product에서 `-k 'test_cfg2_telemetry or test_cpu_pmu'`로 양쪽 모델의 동일한 항목을
선택한다. [CPU 시험](tests/ap/devices/test_cpu_pmu.py)은 모든 온라인 CPU의 양수
카운트와 `perf record` 전후의 PMU 인터럽트 증가를 확인한다.
[계측 시험](tests/ap/devices/test_cfg2_telemetry.py)은 SPE 데이터를 `perf report`와
`perf script`로 해석해 실제 메모리 샘플의 명령 주소를 확인한다.

[Arm의 CPU 계측 시험](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_cpu_telemetry.py)에 맞춰
`test_cpu_cache_events`는 memcpy 중 instructions, cycles, cache-references, cache-misses를
한 번에 수집한다. `test_dsu_cache_events`는 1 MiB 버퍼를 128회 재사용해 같은 구간에
DSU L3 리필(0x2a)과 접근(0x2b)을 측정한다. 두 시험 모두 각 이벤트의 숫자 출력을
검사한다. 기본 FVP는 캐시 상태 모델링을 끄므로 0을 허용한다. QVP에서는 L1D와 L3
각각 접근 수가 리필 수보다 많고 리필도 양수여야 한다. 기존 DSU 단독 시험은 각
이벤트를 따로 여는 회귀 시험으로 유지한다.

DSU는 CPU 0이 꺼졌다 켜져도 클러스터의 카운터를 유지한다.
[TCG 전원 시험](../hsoc-stack/tools/qemu/tests/tcg/aarch64/system/a720ae-dsu-power.S)은
CPU 1이 CPU 0을 다시 기동한 뒤 이벤트 선택값과 카운터를 검사한다.
Linux 드라이버가 32비트 카운터에 쓴 시작값 0x7fffffff가 0으로 지워지면
perf에 2147483649가 표시될 수 있다. 두 이벤트가 같은 값으로 고정되는 경우도
게스트 회귀 시험에서 실패로 판정한다.

QVP에서 PMU를 켠 동안 공통 A64 로드·스토어와 DC ZVA의 첫 가상 주소를 추적한다.
코어별 L1D·L2와 클러스터 공유 L3는 태그만 갱신한다. 실제 캐시 일관성, 물리 주소
별칭, 명령 하나가 여러 라인에 걸치는 경우와 모든 명령 종류를 재현하지 않는다.

Arm의 CPU memcpy 부하에서 CMN과 SMMU의 숫자 출력은 이벤트를 열고 읽을 수
있다는 의미다. 0도 유효하다. 별도 시험은 동일한 StreamID 필터로 PMCG 이벤트
두 개를 그룹화하고, virtio 디스크에서 직접 읽는 동안 CMN 카운터를 확인한다.
Cfg2 Product의 virtio-mmio 경로는 PCIe SMMU를 지나지 않는다. PMCG의 양수
카운트, 필터에 따른 차이와 오버플로는 QBox의 `mmu720ae-pmcg-tests`에서
TBU별로 입력을 발생시켜 확인한다.

추가 시험 `test_cmn_dma_traffic`은 `/dev/vda`의 첫 1 MiB를 직접 읽을 때
DTC 클록과 HN-S 캐시 채움·미스가 모두 양수여야 통과한다. Arm의 기본
수집 시험보다 조건이 엄격하다. QVP는 TLM 전송 외에 AP 주변장치의 DMA
버퍼 매핑이 허용될 때 시작 주소의 64바이트 라인만 태그에 반영한다.
CPU의 DMI 접근과 버퍼 안의 후속 전송은 관찰할 수 없다. 이 값으로 실제
캐시 적중률, DMA 완료량이나 두 모델의 성능을 비교할 수 없다.

## 실행 시 주의 사항

- CL1 부팅과 Zephyr 커널 셸은 독립적으로 판정한다. FVP에서 셸이
  `kernel: command not found`를 반환하면 해당 명령만 SKIP한다.
- FVP의 SCP CLI는 긴 명령을 16바이트씩 전송하고 에코를 확인한다.
  CMN 오류 주입 중 Linux 콘솔에 overrun이 발생할 수 있어 CPER는 SSH로 읽는다.
- 두 모델 모두 SCP에 Ctrl-E를 보낸 뒤 새 `Entering CLI` 메시지와 프롬프트를
  기다린다. 명령까지 한꺼번에 보내면 UART 폴링이 첫 글자를 소비할 수 있다.
- QVP에서 CPU RAS 주입 결과를 담은 전체 저널을 UART로 출력하면 모델 감시기가
  `[ERROR]`를 감지한다. 게스트에서 저널을 검사하고 활성화 문구와 반환 코드만 출력한다.
- 두 플랫폼의 치명적 CPU RAS 주입은 명령 직전부터 수집한 SCP의 CPU 식별,
  Uncontainable Error, SSU ERRC 전환, 오류 해제와 RSE 통지를 확인한다.
  AP에서는 TF-A의 SError(`ESR_EL3=0xbe000211`), U-Boot, Linux 및 재로그인을 확인한다.
  주입 직후 기존 셸 프롬프트가 돌아와도 재부팅 판정은 계속한다.
  QVP에서는 주입 중 코어 전원이 꺼지지 않도록 서브셸에서 CPU 지연시간을
  0으로 요청한다. 재부팅에 실패해도 명령 반환 2초 뒤 서브셸이 끝나면 요청이 해제된다.
  QBox의 지속 실행 모드는 이전 콜드 부팅과 RAS SError, RSE 복구 완료, SDS의
  warm reset 비트가 모두 확인된 경우에만 TF-A의 기존 증거 재사용 메시지로
  세션을 중단하지 않는다. 이 재부팅은 새 콜드 부팅 측정으로 집계하지 않는다.
- PFDI는 v2.3의 FMU `CRI`와 CL1의 `result failed (cpuN, err=1)` 형식을 인식한다.
  QVP의 CL1 셸은 인터럽트로 입력을 받고 동기식으로 출력한다. 통계가 출력돼도
  새 셸 프롬프트가 없으면 명령 완료로 판정하지 않는다.
  강제 오류가 발생한 CPU 번호와 오류 값이 일치해야 한다.

아래는 최초 QVP 이식 시점의 기록이다. 최신 실행 결과는 각 실행 디렉터리의
`results.json`과 `report.html`을 참조한다.

## 초기 QVP 이식 기록

4코어 Baremetal Product에서 1차 이식한 15개 검사와 기존 12개 검사가 모두 통과했다.
최초 실패했던 SCP `uptime`은 [펌웨어 변경](#scp-펌웨어-후속-이식)으로 해결했다.
[SCMI 응답 지연](#간헐적인-scmi-응답-지연)은 남아 있다.

## 권장 구성

Apollo의 런타임 진입점은 [qa-tests](README.md)의 pytest로 유지한다.
Arm v2.3의 테스트별 사전 조건, 명령, 합격 조건과 복구 절차를 가져와
기존 QBox 콘솔과 보고서에 연결한다. upstream과 Apollo 모두
`test_automation` 패키지와 `--platform`, `--config`, `--build-dir` 옵션을
정의한다. 같은 Python 환경에서 두 플러그인을 로드하면 충돌하므로
기준선 수집은 독립 환경에서 수행한다.

| 항목 | Arm v2.3 | Apollo QVP |
|---|---|---|
| 소스 | [sw-ref-stack](../sw-ref-stack/test_automation) `13cdb120e04a` | [공통 API 9개](upstream.json)와 QBox 전용 플러그인 |
| 플랫폼 | `fvp_rd_aspen`, 테스트 내부에서 `rd_aspen` 검사 | `qbox_apollo_qvp`, machine `apollo-qvp` |
| 빌드 경로 | `--build-dir`에 이미지 배포 디렉터리 전달 | Yocto TOPDIR인 `build` 전달. [LocalQBox](test_automation/targets/qbox/controller.py)가 `tmp/deploy/images/apollo-qvp`에서 provider, 펌웨어, WIC 확인 |
| 이미지 선택 | `demo-baremetal`과 `bsp-baremetal`의 경로 및 marker 조합 | `--image=product`는 `nexios-image`, `--image=bsp`는 `nexios-bsp-initramfs`. `image` marker로 적용 범위 제한 |
| 콘솔 | FVP 명령행, Telnet 세션, pexpect | [QBoxNetworkManager](test_automation/targets/qbox/networking.py)의 AP UART·SSH, SI CL0 CLI와 CL1 셸. RSE와 secure UART는 로그 판정 |
| 수명 주기 | 세션을 직접 재연결하는 테스트 존재 | [pytest fixture](test_automation/pytest_plugin.py)가 부팅·로그인·종료를 소유. 파괴적 검사는 다음 테스트 전에 새 부팅 |
| 결과 | Arm 전용 runner의 preflight와 JUnit | 세션별 `results.json`, `report.md`, `report.html`, `junit.xml`, 명령·UART·프로세스 종료 기록 |

`qa-tests`의 기존 기준점 `a42c7d9dee23`에서 가져온 공통 파일 9개 중
8개는 v2.3과 바이트 단위로 같다. [Device](test_automation/utils/device.py)에
추가된 `supports_scp_readiness`의 기본값은 False다. 기존 QBox 세션은
AP 로그인 후 테스트를 시작하므로 SCP만 준비된 시점의 독립 판정은 다음 단계다.
로그인 실패는 setup ERROR로 기록하고 firmware 로그는 원인 분석에 보존한다.

## 기준선과 이식 순서

[Arm 매핑](../arm-zena-css/yocto/meta-zena-css-bsp/recipes-test/test-automation/files/test-automation-mappings.json)의
경로와 marker를 [v2.3 pytest 플러그인](../sw-ref-stack/test_automation/test_automation/test_automation_plugin.py)에
적용해 `--collect-only`로 확인했다. FVP 전용 실행 파일 및 이미지 검증은 이 수집에서 제외했다.

| 선택 | 수집된 pytest 항목 | 해석 |
|---|---:|---|
| `demo-baremetal` | 324 | Baremetal 디렉터리 311개, BSP 12개, Virtualization 1개 |
| `bsp-baremetal` | 31 | BSP 디렉터리 30개, Baremetal 1개 |
| Apollo 이식 전 | 28 | 두 이미지에 같은 28개가 수집됨. 공통 25개, Product 전용 3개 |

Arm 양쪽에서 겹치는 node ID가 13개로 합집합은 342개다.
파라미터와 실행 시점 SKIP이 포함되며 Baremetal 수집에만 ISP와 Mali 관련 41개가 있다.
[기존 대응표](COVERAGE.md)의 profile 한 건은 여러 assertion을 묶어서 실행한다.
따라서 수집 건수 비율로 기능 적용률을 계산하지 않는다.

| 우선순위 | 대상 | 이식 기준과 완료 조건 |
|---|---|---|
| 1차 | RSE 정상 부팅과 측정 | BL1 main, 이미지와 슬롯 일치, SCMI 통신, BL2 측정 제출을 RSE UART에서 확인한다. AP 인증 후 BL31 전환은 secure UART에서 별도 확인한다. 직접적인 BL33 측정값 비교는 범위 밖이다. |
| 1차 | NI-710AE | SYSCTRL, Peripheral Block, DSU 0~3, SMD의 탐색 순서와 각 완료 로그, 해당 APU 설정, 오류 부재를 확인한다. 로그만으로 접근 차단 동작을 입증할 수 없다. |
| 1차 | SCP uptime | SI CL0에 `uptime`을 두 번 보내고 각 명령의 새 응답에서 시간이 증가해야 한다. 호스트와 모델 시간의 비율은 판정하지 않는다. |
| 1차 | SCMI System Telemetry | Product의 `stlm`으로 장치와 DE 구성을 검사하고 두 샘플의 타임스탬프 증가, 최댓값과 평균의 관계, 수집 종료를 확인한다. |
| 후속 1 | 기존 AP/SI 검사 | CPUfreq, idle, PFDI, SMCF, RAS, Trusted Services의 기존 profile별 assertion을 v2.3과 대조한다. 4코어 고정 조건을 제거하고 16코어 이미지로 별도 검증한다. |
| 후속 2 | 네트워크 및 서비스 | HIPC는 양끝에서 송수신과 카운터를 확인한다. gPTP, BlueChi, 컨테이너, CAM은 설치 패키지와 서비스 및 상대 노드 준비를 먼저 확인한다. |
| 후속 3 | 상태 변경 및 결함 주입 | FWU, 재부팅, UEFI, DICE, 보안 카운터, GIC·CMN·R82AE RAS는 케이스별 디스크·플래시·OTP 복제와 재부팅 전후 동일 상태 보존, 실제 오류 전파 증거가 필요하다. |
| 별도 구성 | BSP, Xen, Cfg4, TFTF, TBB | 각 이미지와 플랫폼 구성을 갖춘 후 선택한다. Apollo 모델의 기능 지원을 확인할 때까지 ISP·Mali 등은 실적에 포함하지 않는다. |

원본 테스트의 FVP 전용 `mgr.sessions`, `_get_log_path`, `sendcontrol`은
QBox의 현재 실행 로그와 명령 API로 대체한다. 로그 조회는 발신 UART를 구분하고
명령 성공에는 종료 상태와 실제 응답을 모두 요구한다. 기능 미지원은 사유를
명시해 SKIP하고 실행에 필요한 파일·부팅·전송·정리 오류는 그대로 보고한다.
Yocto OEQA와 `scripts/validation`의 기존 진입점은 각각 유지한다.

## 1차 이식 내역과 재현

아래 원본 경로는 [Arm 테스트 디렉터리](../sw-ref-stack/test_automation/tests) 기준이다.
이미 존재하는 두 RSE 검사를 갱신하고 15개를 추가했다. NI-710AE는 순서 1개,
인스턴스 7개, 오류 검사 1개로 원본과 동일한 단위를 유지한다.

| v2.3 원본 | QVP 구현 | 차이 |
|---|---|---|
| [RSE 부팅](../sw-ref-stack/test_automation/tests/test_bsp_demos/test_00_rse.py) | [정상 부팅과 측정](tests/rse/boot/test_rse_boot.py) | v2.3의 RSE·TF-A 판정은 [기존 실행기](../scripts/run/qbox_apollo_runtime.py)를 재사용한다. 구형 BL1_1/BL1_2 검사도 유지한다. |
| [RSE 암호화](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_rse_fw_encryption.py) | [RSE 펌웨어 복호화](tests/rse/boot/test_rse_boot.py) | 기본 슬롯 0의 EC-P256, 키 일치와 로드 로그를 검사한다. 빌드 시점의 이미지 크기 검사는 제외했다. |
| [mbed TLS](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_mbed_tls.py) | [TF-A 라이브러리 초기화](tests/ap/boot/test_tfa_boot.py) | 현재 실행의 secure UART에서 확인한다. FVP 전원 재인가 절차는 실행하지 않는다. |
| [NI-710AE](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_ni710_nci_discovery.py) | [NCI 탐색](tests/rse/boot/test_ni710_nci_discovery.py) | QBox의 RSE 로그를 사용한다. |
| [SCP uptime](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_scp_uptime.py) | [SI CL0 CLI](tests/si_cl0/devices/test_scp_uptime.py) | 각 명령의 응답에서 한 번씩 읽고 일·시·분·초·백분초를 비교한다. |
| [System Telemetry](../sw-ref-stack/test_automation/tests/test_baremetal_demos/test_system_telemetry.py) | [AP의 stlm](tests/ap/devices/test_system_telemetry.py) | [QVP 설정](configs/qbox.yaml)을 사용한다. 실패해도 인스턴스와 DE 비활성화를 모두 시도하고 정상 경로에서는 최종 상태를 다시 조회한다. |

프로젝트 루트에서 Product 이미지가 배포된 상태로 다음 명령을 실행한다.
첫 번째 명령으로 호스트 회귀 검사를 실행한다. 두 번째는 SCP 후속 이식 검증에서
CPU 주파수 검사를 마지막에 추가한 4코어 QBox 세션이다. 세 번째는 코어 상태를
변경하므로 별도 부팅에서 실행한다.

```bash
python3 -m pytest -c pytest.ini -q qa-tests/unittests tests/test_qbox_release_boot_markers.py \
  tests/test_qbox_{pfdi_probe,pfdi_service_commands,validation_cpufreq,cpufreq_boundary_commands}.py \
  tests/test_qbox_{pfdi_timeout,pfdi_load,si_cl1_pfdi_probe}.py \
  tests/test_measure_scp_idle.py tests/test_bsp_smcf_si_pfdi_oeqa.py
python3 -m pytest -c qa-tests/pyproject.toml qa-tests/tests/*/boot \
  qa-tests/tests/ap/devices/test_linux_shell.py \
  qa-tests/tests/ap/devices/test_system_telemetry.py \
  qa-tests/tests/si_cl0/devices/test_scp_uptime.py \
  qa-tests/tests/si_cl1/devices/test_kernel_shell.py \
  qa-tests/tests/ap/network/test_ssh.py \
  qa-tests/tests/ap/power/test_cpu_frequency.py \
  --image=product --boot-timeout=900 -v --tb=short
python3 -m pytest -c qa-tests/pyproject.toml qa-tests/tests/ap/devices/test_cpu_topology.py \
  --image=product --boot-timeout=900 -v --tb=short
```

배포된 빈 OTP로 시작하는 경우 기존 자동 프로비저닝에 필요한 FVP 설정도
준비해야 한다. 런처는 실행별 복제 디스크와 임시 RSE 상태를 사용한다.
자동 프로비저닝에 사용한 모델과 실제 검사를 수행한 QBox의 결과를 구분한다.

## 4코어 Product 최초 검증 기록

기준 이미지는 `nexios-image-apollo-qvp-20261212120022`이고 SCP는
`2284cbb47397`이다. 이식 전의 28개 node ID를 유지했다. 이식 후 공통 37개와
Product 전용 6개 중에서 신규 15개와 기존 11개를 실행했다.

| 검사 | 최초 실행 결과 | 관측 내용 |
|---|---|---|
| 이식 전 기능 확인 | 8 PASS | AP·SI 부팅, Linux 명령과 SSH |
| 신규 RSE 및 AP 부팅 | 11 PASS | NI-710AE 9개, RSE 기본 슬롯 복호화 1개, TF-A mbed TLS 1개 |
| 신규 System Telemetry | 3 PASS | `tlm_0`에서 `sensor_max/sensor_avg`는 241/138에서 201/110으로 바뀌었다. 두 DE의 타임스탬프가 132401370096에서 133423435536으로 증가했다. 최종 조회에서 인스턴스, DE 및 타임스탬프가 모두 비활성화됐다. |
| 신규 SCP uptime | 1 FAIL | 10초 간격의 두 CLI 명령이 모두 완료됐지만 응답은 둘 다 `00:00:00:00.00`이었다. |
| 같은 세션의 기존 검사 | 11 PASS | 부팅 8개, AP UART, SI CL1 셸, SSH. 세션 정리 후 잔여 PID 0개 |
| 호스트 회귀 | 385 PASS | `qa-tests/unittests` 및 기존 릴리즈 부팅 판정 검사 |
| BSP 선택 조건 | 3 SKIP | Product 전용 텔레메트리 검사는 부팅 전에 제외됐다. BSP 이미지는 실행하지 않았다. |

최초 실패 원인은 [SCP CLI](../hsoc-stack/components/system_mgmt/scp-firmware/debugger/src/cli/cli_commands_core.c)가
0으로 초기화한 구조체를 [기본 시간 함수](../hsoc-stack/components/system_mgmt/scp-firmware/debugger/src/cli/cli_platform_time.c)에
넘겼을 때 함수가 값을 채우지 않은 것이다. 당시 배포한 `si0_ramfw.elf`의
`cli_platform_get_time`은 `ret` 명령 하나였다. Arm SCP `aas_v2.3`의
`5f9added43b8`은 `fwk_time_current()`의 나노초 값을 일·시·분·초·백분초로
변환한다. 이 원본 함수는 Apollo 헤더를 사용한 호스트 경계 검사 11개를 통과했다.

최초 실행의 PASS는 선택한 QBox 동작에 한정된다. 아래에서는 펌웨어 변경 후의 결과를 별도로 기록한다.

## SCP 펌웨어 후속 이식

Apollo QVP Baremetal의 SI CL0를 대상으로 [Arm 2.16.0 레시피](../arm-zena-css/yocto/meta-zena-css-bsp/recipes-bsp/scp-firmware/scp-firmware_2.16.0.bb)가
고정한 `aas_v2.3` 커밋 `dd5219afc95f`와 Apollo `2284cbb47397`을 비교했다.
공통 조상 `07181be79ae9` 이후 Arm 쪽 301개 커밋 중 85개는 Apollo 이력과 패치 ID가
일치했다. 나머지는 경로 이동과 여러 커밋을 합친 경우까지 고려해 최종 파일과 실제
빌드 대상을 비교했다. Arm의 `rdaspen` 변경은
[Apollo QVP 설정](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/Firmware.cmake)과
실제로 연결된 모듈에 맞췄다. 레시피의 [externalsrc 설정](../hsoc-stack/yocto/meta-hsoc-bsp/recipes-bsp/scp-firmware/scp-firmware-apollo-common.inc)과 [QVP 빌드 옵션](../hsoc-stack/yocto/meta-hsoc-bsp/recipes-bsp/scp-firmware/scp-firmware-apollo-qvp.inc)은 유지했다.

| 영역 | Arm 변경 예시 | Apollo에 적용한 내용 |
|---|---|---|
| CLI와 시간 | `5f9added43b8`, `14b4b5c2776a`, `adbd3607c74b`, `7539810c6bc0` | 실제 SCP 경과 시간 변환, UART 수신 우선 처리, 32비트 타이머 레지스터 쓰기. QVP의 125 MHz 입력과 `CNTINCR=1`에 맞춰 카운터 값을 환산한다. |
| SCMI Performance | `a5777deefed4`, `8bdcc614f74d`, `2d4350efbac5`, `fbf695c2e121` | v4 레벨 인덱스와 확장 이름, 알림, v4.1 QoS 및 OSPM 권한 검사. 클러스터 4개와 상위 CPU 도메인을 사용하고 초기 예산은 2 GHz 지속 운전 기준이다. |
| 전원 도메인 | `965532cae347`, `633cfb05c8f6` | AP, 선택적 SI CL1, SYSTOP 순으로 PD와 PPU를 구성한다. 클록과 PFDI의 참조 인덱스도 함께 바꿨다. PPU 초기화 실패 시 메모리를 해제하고 QVP 지연 전원 인가를 유지한다. |
| 재부팅 | `164ec67b2582`, `050b12fcd3f1` | 일반 warm reset도 기존 QVP 알람과 세대 번호를 이용해 비동기로 응답을 확인한다. SCMI가 보낸 알림을 중복 전송하지 않고, watchdog과 vMCU가 시작한 복구는 기존 기한 및 완료 검사를 거친다. cold reset 알림 API는 요청 전달까지만 처리한다. |
| AArch64 인터럽트 | `7909b58716ee`, `8b15594c25cd`, `6c9c709508f9` | FIQ 진입 직후 ELR과 SPSR을 먼저 보존하고, 유효한 INTID만 처리한다. SPI 우선순위는 지정된 한 바이트만 쓴다. 시스템 레지스터 쓰기는 64비트 피연산자를 사용한다. |
| 인터럽트와 CMN | `924dea772032`, `ef8c0b018cd5`, `2374b67a9247` | GICR 전원과 WAKER를 Group 0 접근 전에 설정한다. HN-I와 HN-S의 RAS 노드 조회 API를 추가했다. QVP의 CMN RAS 2.0 레지스터 쓰기는 비활성 상태다. |
| 공통 코드 | `0202e38d220e`, `ed4baf96458e`, `e4f9a4938526` | 예기치 않은 SCMI 알림 처리, trace 카운터 래핑, 빈 모듈 초기화, 센서와 전력 제한 등의 타입 오류를 수정했다. |

### 기존 동작과 적용 경계

- SCMI Telemetry, SMCF 서비스, MHU3 TZE 프레임 선택은 기존 Apollo 구현을 유지했다.
  일반 SCMI 명령에는 기존 인터럽트 기반 메일박스를 사용한다. 이식 당시에는 QVP의 폴링 Fast Channel을 껐다.
- [AP GIC 설정](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_gicx00_multiview.c)은
  연결된 장치의 INTID만 AP View 1에 배정한다. CMN PMU, SMMU PMCG, DSU PMU와 함께
  VirtIO 블록 0~3(289~292), Net(293), UFS(294), RNG(295)가 포함된다.
  UFS의 SPI 262는 SCP 설정에서 절대 INTID 294로 지정한다.
- [AArch64 인터럽트 처리](../hsoc-stack/components/system_mgmt/scp-firmware/arch/arm/aarch64/src/arch_gic.c)는
  Apollo의 기존 `arch_interrupt_set_intr_priority` 호출 규약을 유지한다.
  [임계 구역](../hsoc-stack/components/system_mgmt/scp-firmware/arch/arm/aarch64/include/arch_interrupt.h)은
  진입 시 저장한 DAIF의 FIQ 마스크를 복원하며 QVP의 WFI 대기 경로도 그대로 사용한다.
- AP CPU의 기존 CPER 경로는 유지했다. Arm의 추가 GIC·CMN·R82AE 오류 주입 및 복구에는
  FMU의 오류 레코드, 별도의 SCP 알림 인터럽트와 Linux 소비자까지 대응해야 한다.
  현재 [AP DTS](../hsoc-stack/components/primary_compute/linux/arch/arm64/boot/dts/arm/apollo-fvp.dtsi)의
  `arm,ras-ffh`는 SPI 57 하나를 사용한다. 추가 RAS 경로와 Cfg4 GPU·ISP, RTL·FPGA 전용 초기화는 이식하지 않았다.
- Product 커널의 `CONFIG_ARM_SCMI_RAW_MODE_SUPPORT`가 꺼져 있고 이미지에
  `scmi-raw-tool-rs`가 없다. QoS 명령은 별도의 Raw 시험 이미지에서 검증한다.
  Linux cpufreq 검사는 운영체제가 사용하는 정책과 OPP를 검증한다.

### 카운터와 전원 전환 검증

기존 SCP는 32비트 구현 정의 레지스터에 64비트로 썼다.
[QBox 타이머](../hsoc-stack/tools/qbox-platform/systemc-components/host_gtimer/src/host_gtimer.cc)는
이 쓰기를 무시하므로 소스에 적힌 `8`이 실제 증가량이 아니었다.
첫 비교 이미지에서 쓰기 폭을 수정하고 Arm 설정을 그대로 사용하자 CL0가
`CNTINCR=8 nominal=1000000000 Hz configured=1000000000 Hz`를 출력했다.
Linux는 여전히 125 MHz를 보고했고 SCMI probe가 30 ms 안에 응답을 받지 못해
`-ETIMEDOUT`으로 종료됐다. 로그인 대기 중 이 실행을 중단했고 테스트 본문은 실행되지 않았다.

[QVP 공유 카운터](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/system_mgmt/system.lua)의
초기 증가량은 1이고 [AP](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/ap_compute/cpu.lua)와
[SI CL0](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/si_cl0/cpu.lua)의
`CNTFRQ`는 125 MHz다. [QVP 펌웨어](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_gtimer.c)도
이에 맞췄다. SCP의 `apollo-fvp` 및 `rdaspen` 설정은 자체 증가량을 반영해 주파수를
계산한다. 과거 FVP 측정 조건은 [카운터 비교 기록](../doc/qbox-fvp-timer-counter-comparison-ko.md)에 남겨 두었다.

같은 비교 이미지에서 AP 코어 1~3은 전원 ON 이전에 PFDI 초기 알람이 만료됐다.
코어 1의 타임아웃은 SCP 시각 13.490464초, 첫 전원 ON은 14.289519초였다.
보조 코어는 전원 전환 알림을 구독한 뒤 ON에서 첫 OoR 감시를 시작하도록 바꿨다.
[기존 시간 제한](../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/include/apollo-qvp-qbox-timing.inc)은 유지했다.

### SCMI Performance와 Linux 주파수 정책

[Arm의 DVFS 설정 변경](../hsoc-stack/components/system_mgmt/scp-firmware/product/automotive-rd/apollo-qvp/si0_ramfw/config_dvfs.c)으로
지속 주파수는 2.0 GHz다. [Linux SCMI Performance 드라이버](../hsoc-stack/components/primary_compute/linux/drivers/firmware/arm_scmi/perf.c)는
지속 주파수보다 높은 OPP에 `turbo`를 지정한다. 기존 주파수 검사는
`scaling_available_frequencies`에 2.5 GHz가 있어야 한다고 가정했다.
첫 125 MHz 세션에서는 기존 26개 검사가 모두 통과했고, 추가한 주파수 검사는
2.5 GHz를 일반 최소 주파수로 요구한 단계에서 실패했다.

[게스트 명령](../scripts/run/qbox_cpufreq_commands.py)과 [판정 코드](../scripts/run/qbox_cpufreq_probe.py)는
기존 세 OPP 구성과 부스트 분리 구성을 구별한다. 후자의 경우 모든 policy에서
`scaling_boost_frequencies=2500000`과 `boost=0`을 요구한다. 일반 주파수와 부스트
중 어느 쪽에도 2.5 GHz가 없으면 실패한다. 부스트는 켜지 않는다.

CL0에 남은 `0x13:0x4`의 `-1`은 `PERFORMANCE_DESCRIBE_LEVELS`에 대한
`SCMI_NOT_SUPPORTED`다. [펌웨어의 해당 명령 처리](../hsoc-stack/components/system_mgmt/scp-firmware/module/scmi_perf/src/scmi_perf_protocol_ops.c)는
주파수 목록이 없는 QoS 전용 상위 도메인에 이 값을 반환한다. UART에 요청의
도메인 ID가 없어 이 응답을 특정 도메인으로 확정할 수는 없다.

### QVP Performance Fast Channels 재검증 (2026-12-14)

[QVP Yocto 설정 및 전환 계측 결과](../doc/plan/apollo-v2.3-baremetal-gap-ko.md)를 참고한다.
일반 Product에서 다음 명령으로 주파수 레벨 전송 경로를 확인한다.

```bash
python3 -m pytest -c qa-tests/pyproject.toml --image=product \
    qa-tests/tests/ap/power/test_scmi_fast_channels.py
```

[Arm v2.3 Performance 시험](../sw-ref-stack/test_automation/tests/test_scmi_perf)은
별도 `nexios-image`에 `scmi-raw-tool-rs`와 `fvp-rd-aspen-raw-scmi.cfg`를 적용했다.
이 설정은 일반 cpufreq와 공존하지 않는다. QVP의 `platform_base_obj`를 사용하고
`platform_name`에는 기대 도메인 구성을 선택하기 위해 `rd_aspen`을 전달했다.
SCP가 보고한 Performance 버전은 4.1이고 일반 Linux의 협상 결과는 4.0이다.
기존 이미지의 첫 시험에서 알림 검사 중 Raw 요청이 만료되어 18개만 통과했다.
Fast Channels 활성화 후 별도 Raw 이미지로 도메인 구성, 전력 예산, 우선순위,
알림과 경계값을 포함해 두 차례 모두 20개가 통과했다. 최종 실행 기록은 `qos-confirm`에 있다. Raw 요청은 여전히 mailbox를 사용하므로
이 결과만으로 지연 원인이 해소됐다고 판단할 수 없다.

로컬 재현 자료는 `build/qbox-apollo-qvp/scmi-perf-1214/` 아래 `raw.conf`,
`raw.yaml`, `armqa.sh`, `arm_qos.py`에 있다.

일반 이미지 배포 후 보관한 Raw WIC를 사용하는 로컬 재시험 명령은 다음과 같다.

```bash
X=$PWD/build/qbox-apollo-qvp/scmi-perf-1214
bash "$X/armqa.sh" --config="$X/raw.yaml" --run-dir="$X/qos-$(date +%s)"
```

### 간헐적인 SCMI 응답 지연

이식 전 QVP 기준 세션에서 Linux 로그인 전에 `Failed to change cpu frequency: -110`이
네 번 발생했다. 125 MHz 수정 후 중간 이미지에서도 첫 주파수 검사 중 한 번,
같은 이미지의 재실행에서 텔레메트리 종료와 주파수 검사 시작 사이에 한 번 발생했다.
최종 이미지에서도 텔레메트리 종료와 주파수 검사 시작 사이에 한 번 발생했다.
Linux의 30 ms 응답 기한이 지난 뒤 `Message for 874 type 0 is not expected!`가
기록됐다. 콘솔에 기록된 순서만으로 지연을 일으킨 명령을 특정할 수는 없다.
sysfs 검사 통과만으로 모든 SCMI 요청이 기한 내 완료됐다고 판단할 수 없다.
게스트와 SCP의 응답 제한은 변경하지 않았다.

### 4코어 Product 재검증

`./yocto_build.sh --keep-conf --machine apollo-qvp`로 펌웨어를 다시 서명하고
`nexios-image-apollo-qvp-20261212133950.wic`를 빌드했다. 배포된
`si0_ramfw.bin`의 SHA-256은
`44f781a78b81fd8848e29c23597cff49ca2d9350c4ce02e0fc37cbbb64704ea6`이다.
`si0_ramfw.elf`의 `cli_platform_get_time`에서 `fwk_time_current` 호출을 확인했다.
`fiq_handler`에서 EL2 복귀 상태를 먼저 저장하고 `arch_interrupt_set_intr_priority`에서
`strb`로 한 바이트를 쓰는 것도 확인했다.

| 검사 | 결과 | 근거와 범위 |
|---|---|---|
| Yocto | PASS | 9,588개 작업 성공. 이 중 9,549개는 재실행이 필요 없었다. 로컬 hash equivalence와 sstate mirror 조합 경고 1개 |
| SCP CTest | 145 PASS | framework 27, module 83, product 35. 자정 경계, UART 입력, QoS 예산, 전원 OFF 상태의 PFDI 시작, SCMI 기원 RSE 응답을 포함한다. |
| vMCU 호스트 검사 | 5 PASS | PFDI 상태, SI SPI, safety, 제어 요청, RSE 비동기 응답을 확인했다. |
| 인터럽트 처리 호스트 검사 | PASS | GICv3 및 GICv2 분기에서 메모리로 대체한 레지스터를 사용해 인접 우선순위 보존, spurious INTID, 콜백과 EOI 순서를 확인했다. |
| 호스트 pytest | 488 PASS | QA 실행기, 부팅 마커, cpufreq, PFDI 및 SCP 회귀 검사. Paramiko의 TripleDES 폐기 예정 경고 2개 |
| 독립 펌웨어 교차 빌드 | PASS | Apollo QVP 16코어, Apollo FVP, RD-Aspen의 SI0 RAM 펌웨어 컴파일·링크 및 CRC 생성 |
| QVP 4코어 Product | 27 PASS | RSE 12, AP 11, SI CL0 2, SI CL1 2. FAIL·ERROR·SKIP 0개, 종료 후 잔여 PID 0개 |
| SI CL0 | PASS | `CNTINCR=1`, 125 MHz. `uptime`이 `00:00:02:20.90`에서 `00:00:02:31.01`로 10.11초 증가했다. |
| AP 부팅과 PFDI | PASS | Linux CPU 4개 활성화, TF-A OoR 4코어 성공. CL0에서 보조 코어 ON 이후 감시가 시작됐다. 이 세션에서 PFDI 타임아웃은 없었다. |
| SCMI와 CPU 주파수 | PASS | Linux가 프로토콜 `0x13` 버전 `0x40000`으로 협상했다. 일반 1.8·2.0 GHz, 부스트 2.5 GHz 비활성, 상·하한 보정, `schedutil`과 기존 한계값 복원을 확인했다. |
| SCMI 응답 기한 | 미해결 | 최종 Product 기본 검사 중 게스트 로그에 주파수 전환 실패 `-110`이 한 번 기록됐다. |
| 별도 QVP 핫플러그 | 2 PASS | 4코어 토폴로지와 공유 캐시, CPU 1~3 오프라인 전환 및 `0-3` 복구를 확인했다. 이 세션은 SCMI 시간 초과와 잔여 PID 모두 0개다. |

[핫플러그 검사](tests/ap/devices/test_cpu_topology.py)에서 AP는 세 코어 모두에 대해
`psci: CPU… killed`와 `Booted secondary processor`를 출력했다.
CL0에서도 TF-A 초기 검사와 Linux 기동을 거친 뒤 별도로 세 코어의 감시를 중지하고
재개했다. SCP 시각으로 CPU 1은 113.451344초에 중지하고 113.823283초에 재개했다.
CPU 2는 113.597434초와 113.897427초, CPU 3은 113.712947초와 113.966335초였다.

실행 증거는 로컬 `build/qbox-apollo-qvp/scp-v23-9tubIaZV/`에 있다.
`irq-image.log`, `after.sha`, `changed-scp.sha256`에서 빌드와 입력 파일을 확인할 수 있다.
`irq/`는 최종 기본 검사이며 `hotplug/`는 별도 코어 전원 검사다. 각 실행의
`report.md`와 `target/run-0001/`에 있는 UART 로그, `commands.jsonl`,
`target-cleanup.json`을 함께 확인한다. `v2.3-qvp-mapping.csv`는 Arm 원본 342개
항목과 1차 이식 대상을 대조한 자료다.

이 결과는 2.5 GHz 부스트 실행, 물리적 전력·성능, 재부팅과 오류 복구의
종단 간 동작까지 보증하지 않는다. BSP, FVP, 16코어 게스트 부팅은 이 검증에서 제외했다.


## Cfg2 Product 추가 시험

기본 빌드의 `apollo-qvp` 배포 이미지를 사용한다. 저장소 루트에서 다음 순서로
실행하면 각각 새 QBox 세션을 사용한다. FWU는 한 세션 안에서 게스트를 재부팅하므로
실행 중 배포 디렉터리를 교체하지 않는다. CAM은 한 세션에서 ptp4l 재시작 후 스트림을 시험한다.
스트림 시험도 시작 전에 CL1의 SLAVE 상태를 확인한다. 첫 연결이 멈추면 이후 시험에
상태가 남으므로 첫 실패에서 중단한다. 결과와 한계는 [4단계 기록](../doc/plan/apollo-v2.3-baremetal-gap-ko.md)을 참고한다.

```sh
python3 -m pytest -c qa-tests/pyproject.toml --image=product -v \
    qa-tests/tests/ap/security/test_dice_attestation.py
python3 -m pytest -c qa-tests/pyproject.toml --image=product -v \
    qa-tests/tests/si_cl0/safety/test_ras_injection.py \
    qa-tests/tests/si_cl0/safety/test_r82ae_records.py
python3 -m pytest -c qa-tests/pyproject.toml --image=product -v \
    qa-tests/tests/ap/safety/test_cpu_isolation.py \
    qa-tests/tests/si_cl0/safety/test_ras_cold_reset.py
python3 -m pytest -c qa-tests/pyproject.toml --image=product -v \
    qa-tests/tests/si_cl1/safety/test_cam.py -x
python3 -m pytest -c qa-tests/pyproject.toml --image=product -v \
    qa-tests/tests/ap/security/test_fwu.py
```

| 시험 | 검증 방식과 한계 |
|---|---|
| [DICE](tests/ap/security/test_dice_attestation.py) | TF-A cold boot, DT 예약 영역, 드라이버, BCC 두 번 추출 및 바이트 비교, 서버 연결 거절을 확인한다. 읽기 전용 제품 이미지를 유지하기 위해 시험 프로세스의 mount namespace 안에서만 `/root`를 tmpfs로 덮는다. BCC 원문은 UART에 남기지 않는다. 호스트에 `cbor2`가 있으면 루프백에서 BCC 전체를 받아 Arm 데모의 형식 검사를 통과한 경우에만 예제 키를 보내 평문을 확인한다. 인증서 서명의 유효성은 검증하지 않는다. |
| [CAM](tests/si_cl1/safety/test_cam.py) | 양방향 ICMP와 ptp4l 중지·재시작에 따른 CL1 상태를 확인한다. 스트림 4개를 보정하고 CSD를 배포한 뒤 연결과 위반을 새 CL1 로그로 판정한다. |
| [GIC·R82AE·CMN](tests/si_cl0/safety/test_ras_injection.py) | SI CL0 CLI에서 입력 오류와 실제 오류 처리를 구분한다. CMN Root는 Linux에 전파되지 않아야 하며 NS는 새 CPER 하나에서 SCP 상태값과 심각도가 일치해야 한다. 콜드 리셋이 필요한 경우는 [별도 시험](tests/si_cl0/safety/test_ras_cold_reset.py)에서 검증한다. |
| [R82AE](tests/si_cl0/safety/test_r82ae_records.py) | 후속 레코드의 직접 주입 거절과 지원되는 UC·UEU·UER의 ERI 및 오류 상태를 검증한다. 동시 오류의 레코드 배치는 SystemC에서 별도로 검사한다. |
| [CPU 격리](tests/ap/safety/test_cpu_isolation.py) | 임시 rasdaemon 설정에서 CPU1에 CE를 주입한다. CPU1만 오프라인으로 바뀌는지 확인하고 CPU와 서비스를 복구한다. |
| [전체·부분 FWU](tests/ap/security/test_fwu.py) | 전용 WIC·캡슐 디스크·플래시·OTP를 확인하고 전체 5개 또는 부분 3개 페이로드를 적용한다. RSE 뱅크, TF-A FIP, U-Boot Trial·Regular, 두 SI 빌드 ID, Linux systemd와 ESRT를 확인한다. |

CAM 대기 시간은 호스트의 시험 제한과 게스트의 판정 기한으로 구분한다.
호스트는 CL1 명령과 연결 종료를 각각 300초, gPTP 포트 전환을 600초,
게스트의 배포 및 예제 실행을 각각 900초까지 기다린다. 게스트의 스트림 설정은
초기화에서 시작, 시작에서 첫 이벤트까지 각각 120초를 허용하고 후속 이벤트에는
보정값에 60초를 더한다. 정상 단일·다중 연결은 이벤트 32개·8개와 각각 4개의
종료 메시지를 요구한다. 논리·시간 위반은 0번 스트림에서 해당 오류가 한 번 발생해야 한다.

QVP의 [CL0](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/si_cl0/memory.lua)와
[CL1](../hsoc-stack/tools/qbox-platform/platforms/apollo/soc/hw-block/si_cl1/memory.lua)은
RSE가 인증한 LLRAM을 공유한다. 독립 Zephyr 실행에서만 파일을 직접 적재한다.
다른 QEMU 인스턴스가 리셋 중에 LLRAM을 바꿀 수 있으므로 libqemu는
인스턴스 리셋 후 처음 해제되는 vCPU에서 TCG 번역 블록을 한 번 비운다.
일반 CPU 유휴 상태에서 복귀할 때는 번역 캐시를 유지한다.
[FWU 시험](tests/ap/security/test_fwu.py)은 전체 캡슐 1회와 별도 세션의 부분 캡슐
2회를 구분한다. 이전 뱅크와 Trial 부팅의 배너를 분리하고, 최종 SCP·Zephyr 버전이
배포 바이너리 및 Regular 부팅과 일치하는지 확인한다. 이전 이미지와 갱신 이미지의
빌드 ID가 같으면 배너만으로 실행 버전 전환을 구분할 수 없다. 전환 검증에는
두 버전의 CL1 ELF 진입 주소가 같은지 먼저 확인하고, 이전 RSE·AP 플래시와 새 버전의
캡슐 디스크, SI 바이너리 및 ELF를 전용 배포 디렉터리에 조합한다.

### FWU 복귀와 거절

`test_deployed_capsule_certificate`는 모델을 시작하지 않고 현재 공개 인증서가
U-Boot와 두 캡슐에 모두 포함되는지 검사한다. 서명 인증 결과는 실제 캡슐 시험의
U-Boot 로그로 확인한다.

`test_trial_reset_fwu`는 전체 갱신 직후 Trial B의 U-Boot 자동 부팅을 중단한다.
`ExitBootServices` 전에 `reset`을 실행한 뒤 RSE와 TF-A가 A → B → A 순으로
부팅했는지 확인한다. Linux에서 원래 버전과 최저 버전을 대조하고 갱신을 시도한
다섯 항목의 실패 상태 1을 검사한다. AP만 재시작하는 `reset -w`는 별도 시험이다.

`test_reject_old_bl2_fwu`는 전용 빌드 디렉터리의 `reject.cap`이 있어야 실행한다.
기본 배포물에서는 모델을 띄우기 전에 SKIP한다. 전용 EFI 디스크에도 같은 파일이
있어야 한다. 먼저 전체 갱신을 수락해 B에서 Regular 부팅을 확인한다. 다음 캡슐의
BL2만 최저 버전보다 낮아야 한다. B가 유지되고 다섯 버전과 최저 버전이 그대로이며
BL2의 마지막 시도 상태가 3인지 확인한다.

QVP에서는 각 Regular 부팅 뒤 RSE와 AP 플래시 각각의 메타데이터 사본 두 개가
CRC와 내용 검사를 통과해야 한다. 런처가 쓰기 가능한 플래시에 적용하는
`QBOX_RDASPEN_FLASH_DEFER_FLUSH_INTERVAL=1`을 유지한다. 상태 확인 전에 프로세스를
강제로 종료하거나 쓰기 지연을 늘리면 모델이 읽는 값과 파일이 다를 수 있다.

Cfg2 QVP 제품 빌드가 끝나면 프로젝트 루트에서 다음과 같이 별도 디스크를 만든다.
기존 배포 디렉터리 안의 서명된 BL2와 Yocto가 설치한 EDK2 생성 도구를 사용한다.

```sh
set -eu
d="$PWD/build/tmp/deploy/images/apollo-qvp"
work="$PWD/build/tmp/work/apollo_qvp-poky-linux"
staging=$(mktemp -d "$PWD/build/qbox-apollo-qvp/fwu-XXXXXX")
alt="$staging/tmp/deploy/images/apollo-qvp"
mkdir -p "$alt"
ln -s "$work" "$staging/tmp/work"
ln -s "$PWD/build/tmp/sysroots-components" "$staging/tmp/sysroots-components"
disk=efi-capsule-update-disk-image-apollo-qvp.img
for path in "$d"/*; do
    case "${path##*/}" in
        "$disk"|*.key|reject.cap|nexios-image-apollo-qvp.qboxconf) continue ;;
    esac
    ln -s "$path" "$alt/"
done
cp -L "$d/nexios-image-apollo-qvp.qboxconf" "$d/$disk" "$alt/"
jq --arg old "$d/rse-fw/bl2_signed.bin" \
    '(.Payloads[] | select(.Component == "BL2").Payload) = $old' \
    "$d/efi-capsule-image.img.json" > "$staging/reject.json"
tool="$work/full-uefi-capsule-fvp-rd-aspen/1.0/recipe-sysroot-native/usr/bin/edk2-BaseTools/BinWrappers/PosixLike/GenerateCapsule"
PYTHON_COMMAND=/usr/bin/python3 "$tool" -e -j "$staging/reject.json" \
    --capflag PersistAcrossReset -o "$alt/reject.cap"
mcopy -i "$alt/$disk@@512" "$alt/reject.cap" ::/
python3 -m pytest -c qa-tests/pyproject.toml --platform=apollo-qvp --image=product \
    --build-dir="$staging" --boot-timeout=2400 --run-dir="$staging/results" \
    qa-tests/tests/ap/security/test_fwu.py::test_reject_old_bl2_fwu
```

## QVP 선택형 Cfg4 GPU 제어 시험

4코어 Product에서 [TMEx AM 시험](tests/ap/devices/test_tmex_gpu_control.py)은 배포된
`.qboxconf`의 `QBOX_APOLLO_GPU_CONTROL`을 읽는다. 기본 Cfg2에서는 GPU 노드와
서비스가 없는지 검사한다. `APOLLO_QVP_GPU_CONTROL = "1"`로 빌드한 QVP에서는
두 모듈과 바인딩을 확인하고, partition 0의 AW와 slice를 해제한 뒤 역순으로 복구한다.
재할당 시 partition IRQ가 증가하고 잘못된 요청 뒤에도 마스크가 유지돼야 한다.
이 시험은 Arm의 CSF·DRM·OpenCL 시험 집계에서 제외한다.

### QVP 게스트에서 호스트 GPU로 OpenCL 데모 실행

`APOLLO_QVP_GPU_CONTROL = "1"`을 적용한 4코어 Product 이미지에는
`qvp-opencl`이 들어 있다. 기존 Cfg2 이미지에는 설치하지 않는다.
[호스트 서비스](../scripts/validation/apollo_validation/qbox_opencl.py)는
[Arm v2.3 데모 소스](../sw-ref-stack/components/primary_compute/linux/user_space/mali-gpu/opencl)를
임시 디렉터리에 네이티브로 빌드한다. GPU 표기를 호스트에 맞추고 배열 읽기 결과를
추가로 출력한다. 커널은 원본 그대로 사용한다. 호스트에 `cc`, OpenCL 헤더와
링커용 라이브러리, 동작하는 GPU ICD가 필요하다. Mesa Rusticl의 Radeon 예시는
`export RUSTICL_ENABLE=radeonsi`이다. 별도 런타임으로 실행할 때만
`QVP_OPENCL_RUNNER`에 실행 파일 하나의 경로를 지정한다.

저장소 루트에서 다음과 같이 실행한다. 기본 배포본을 사용할 때는
`--build-dir build`를 그대로 둔다. 별도 보관본을 사용하면 그 아래에
`tmp/deploy/images/apollo-qvp`가 있는 디렉터리를 지정한다.

```sh
./scripts/run/run_qvp_opencl.py --build-dir build
```

런처가 살아 있는 동안 AP 콘솔에서 다음 두 명령을 실행한다.
입력은 행 우선 순서이고 원소는 -99부터 99까지의 정수다.

```sh
qvp-opencl
qvp-opencl -1,2,3,4,5,6,7,8 1,2,3,4,5,6,7,8
```

게스트는 QBox의 `10.0.2.100:18080` 포워딩으로 두 행렬을 보낸다.
호스트는 루프백에서 고정된 세 프로그램만 실행한다. 게스트는 장치 종류 GPU,
hello 결과 1234, 배열 0부터 255까지 전 원소와 2×4 및 4×2 행렬의 곱을 검증한다.
기본 결과는 `[50, 60, 114, 140]`, 두 번째 결과는 `[48, 56, 114, 140]`이다.
별도 QA 실행은 다음과 같다. 이 명령은 자체 서버와 게스트를 시작한다.

```sh
python3 -m pytest -c qa-tests/pyproject.toml --platform=apollo-qvp --image=product \
  --build-dir build --host-opencl --boot-timeout=1500 \
  qa-tests/tests/ap/devices/test_qvp_host_opencl.py
```

`--host-opencl`을 생략하면 연산 서버는 비활성이고 두 케이스는 SKIP이다.
리포트에서 호스트 GPU 모델과 행렬 결과를 확인한다. TMEx AM 할당과 IRQ는
별도 시험이다. 이 결과는 Mali-TMEx의 CSF, GPU DMA, DRM 또는 렌더링 검증에서 제외한다.

### QBox 내부에서 TMEx 명령 실행

4코어 Product에 `APOLLO_QVP_GPU_CONTROL = "1"`을 적용하고 프로젝트 루트에서
`./yocto_build.sh --machine apollo-qvp --keep-conf`로 빌드한다.
`./run_qbox_yocto.sh --machine apollo-qvp`로 부팅해 AP 콘솔에서 다음을 실행한다.

```sh
tmex-compute
tmex-compute -1,2,3,4,5,6,7,8 1,2,3,4,5,6,7,8
```

이 경로에는 호스트 OpenCL 서버나 GPU가 필요 없다. 게스트가 UIO map1의
DRAM2 예약 영역에 4단계 페이지 테이블과 v15 명령, 셰이더, 데이터를 배치한다.
QBox가 AW0에서 제출을 받아 GPU 가상 주소를 변환하고 TLM으로 읽고 쓴다.
각 실행에서 잘못된 명령(2), 읽기 전용 출력 페이지 쓰기 오류(16),
정상 완료(1) 세 번과 연속된 IRQ 번호를 확인한다. 쓰기 오류는 VA `0x1000`,
상태 `0x3cb`, 기존 출력값 보존을 확인한 뒤 권한을 복구하고 다시 제출한다. hello는 1234,
배열은 0부터 255까지 전 원소, 2×4와 4×2 행렬의 곱은 기본 입력에서
`[50, 60, 114, 140]`, 음수 입력에서 `[48, 56, 114, 140]`이다.

```sh
python3 -m pytest -c qa-tests/pyproject.toml --platform=apollo-qvp --image=product \
  --build-dir build --boot-timeout=1500 \
  qa-tests/tests/ap/devices/test_tmex_gpu_control.py
```

배포된 설정에 따라 Cfg2 장치 부재 시험 또는 GPU 시험이 선택된다.
`tmex-compute`는 [게스트 명령 제출 코드](../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-demos/qvp-opencl/files/tmex-compute.c)와
[Valhall v15 어셈블리](../hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-demos/qvp-opencl/files/gen_tmex_kernels.py)를 사용한다.
셰이더를 변경할 때만 스크립트에 Cfg4 Mesa의 `src/panfrost/compiler/bifrost/valhall` 디렉터리를
인자로 주고 출력을 같은 디렉터리의 `tmex_kernels.h`에 저장한다.
기존 `qvp-opencl`은 호스트 GPU 시험 전용이다. 두 결과 모두 Arm Cfg4의 전체
Panthor 펌웨어와 OpenCL 드라이버 검증 집계에서 제외한다.

### QVP Panthor DRM과 게스트 Rusticl

`build/conf/local.conf`에 아래 한 줄을 넣고 같은 Product 빌드와 pytest 명령을 사용한다.
기본 Cfg2로 돌아갈 때는 이 줄과 별도로 설정한 GPU 제어 옵션을 제거하고 다시 빌드한다.

```bitbake
require conf/machine/include/apollo-qvp-panthor.inc
```

`apollo-qvp-panthor.dtb`를 선택한 경우 `test_tmex_native_panthor`가 Arm
`panthor-init.service`와 커널 로그를 수집한다. 이 시험은 게스트의
`RUSTICL_ENABLE=panthor`로 원본 `opencl-helloworld`,
`opencl-simple-example`, `opencl-matrix-multiply`를 실행한다. Panthor에
바인딩된 renderD128, TMEx 장치 이름과 GPU 유형, 1234, 배열 256개 검증을
확인한다. 행렬 곱은 기본 입력과 음수 입력을 각각 실행해 위의 두 결과와
대조한다. 실행 전후 GIC ID 591의 `panthor-aw-irq` 합계가 증가해야 하며
리포트에 `tmex_panthor_irq`로 기록한다. QCS1과 호스트 GPU 시험은 이
결과에 합산하지 않는다.

직접 실행할 때는 QVP의 AP 콘솔에서 다음 명령을 사용한다.

```sh
export RUSTICL_ENABLE=panthor
. /etc/profile.d/opencl_rusticl_config.sh
opencl-helloworld
opencl-simple-example
opencl-matrix-multiply -row_a 2 -row_b 4 -col_a 4 -col_b 2 -mat_a 1,2,3,4,5,6,7,8 -mat_b 1,2,3,4,5,6,7,8
opencl-matrix-multiply -row_a 2 -row_b 4 -col_a 4 -col_b 2 -mat_a -1,2,3,4,5,6,7,8 -mat_b 1,2,3,4,5,6,7,8
```


커널의 펌웨어 로드 로그만으로는 MCU 실행 여부를 알 수 없다.
[Linux 단독 부팅](../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#arm-csf-bootstrap-with-direct-linux)에
`--csf-firmware`로 WIC와 일치하는 `mali_csffw.bin`을 지정하면 Cortex-M7이
초기화 코드를 실행한다. `qbox.log`에서 `MCU_CONTROL`, `MCU JOB_INT_GLOBAL_IF`,
`AS0 AM 0x2:0x82000000 connected=1 writes=0x7 handoff` 순서를 확인한다.
이 옵션에서는 전역 도어벨이 M7 IRQ 2로 전달된다. 초기 설정 후
`M7 GLB_ACK`에서 PING 비트(bit 8)가 바뀌는지, IRQ 마스크가 허용할 때
`M7 JOB_INT_GLOBAL_IF`가 반복되는지 확인한다. CSG와 연산은 QBox 기능
모델이 담당한다. 기본 QA 부팅은 이 옵션을 사용하지 않는다. MCU 기동,
PING 응답, DRM 바인딩과 OpenCL 연산 결과를 각각 기록한다.

Linux 단독 Product의 기본 인자는 `modprobe.blacklist=pfdi_misc`를 포함한다.
TF-A가 없는 이 경로에서 PFDI는 UNSUPPORTED로 기록한다. 모듈 적재와
Panthor 서비스 상태는 `systemctl is-active systemd-modules-load panthor-init`로
별도 확인한다.

### Cfg4 GPU 데모와 커널 시험

[원본 36건의 QVP 실행법](tools/tmex/cfg4-demos.md)은 Panthor 5건, OpenCL 29건,
OpenGL ES 1건, Vulkan 1건을 다룬다. Cfg2 기본 이미지에서는 건너뛴다.
원본 데모와 별도로 동일 장면의 전경·배경을 읽는 검사를 제공한다.
이 집계와 아래 Khronos OpenCL CTS 결과는 별개다.

### QVP Panthor에서 Khronos OpenCL CTS 실행

4코어 Product 전용이다. 기본 Cfg2와 UIO 진단 이미지에서는 건너뛴다.
[CTS 프로필](../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/include/apollo-qvp-panthor-cts.inc)이
Panthor 설정을 포함하므로 `build/conf/local.conf`에서 GPU 프로필은 다음
한 줄만 선택한다.

```bitbake
require conf/machine/include/apollo-qvp-panthor-cts.inc
```

QA 가상환경을 활성화한 뒤 저장소 루트에서 실행한다.

```sh
./yocto_build.sh --machine apollo-qvp --keep-conf
python3 -m pytest -c qa-tests/pyproject.toml --platform=apollo-qvp --image=product \
  --build-dir=build --boot-timeout=1500 \
  qa-tests/tests/ap/devices/test_tmex_gpu_control.py::test_tmex_native_panthor \
  qa-tests/tests/ap/devices/test_tmex_gpu_control.py::test_tmex_opencl_cts
```

Wrynose의 OpenCL 헤더는 3.0을 대상으로 한다. Rusticl은 플랫폼 버전
3.1과 장치 버전 3.0을 따로 보고한다. 이 조합에서 [QVP용 bbappend](../hsoc-stack/yocto/meta-hsoc-bsp/recipes-graphics/opencl/opencl-cts_2025.04.14.bbappend)는
[Khronos 666379e](https://github.com/KhronosGroup/OpenCL-CTS/commit/666379ea2f53955c1a914b0d8db9a79b153a34ad)의
`computeinfo` 버전 파서 변경만 가져온다. 기본 CTS의 전체 CSV와
`run_conformance.py`를 그대로 사용한다.

게스트의 `/dev/dri/renderD128`이 Panthor에 연결됐는지 확인한 다음
`RUSTICL_ENABLE=panthor`와 `CL_DEVICE_TYPE_GPU`를 지정한다.
`opencl-cts` 2025.04.14의 개별 시험은 다음과 같이 나눠 실행한다.

| pytest 매개변수 | 시험 내용 | 건수 |
| --- | --- | ---: |
| `api` | 플랫폼, 문맥, 큐와 메모리, 장치 속성 | 18 |
| `api-write-images` | `min_max_write_image_args`가 장치에서 보고한 최대 개수까지 이미지 쓰기 | 1 |
| `api-kernel-args` | `kernel_arg_changes`에서 커널 인자를 바꿔 100개 작업을 제출하고 모든 결과를 읽어 비교 | 1 |
| `api-priority` | `queue_hint`에서 높은 우선순위부터 낮은 우선순위까지 큐를 교체하고 복사 결과를 대조 | 1 |
| `api-workgroup-3d` | `work_group_suggested_local_size_3D`에서 홀수·짝수·소수 크기 및 전역 오프셋에 따른 지역 작업 크기 확인 | 1 |
| `profiling` | `profiling_timebase`, `execute_multipass`, `read_image_float`의 이벤트 시각, 3D 읽기와 자동 워크그룹 | 3 |
| `device_timer` | 장치·호스트 타이머의 단조 증가, 경과 시간 차이와 해상도 | 2 |
| `multiple_device_context` | 같은 GPU에 문맥 2·3·4개 생성 후 반복 실행 | 3 |
| `images-info` | `CL_UNORM_INT8`의 2D 이미지 속성 조회와 세부 시험 21건 | 1 |
| `images-methods-3d` | `CL_UNORM_INT8`의 3D 이미지 읽기·쓰기 커널에서 이미지 속성 조회와 세부 시험 21건 | 1 |
| `images-clamp-r`, `images-clamp-rg` | 1D R8I·RG32I 이미지의 비정규화 좌표와 `CL_ADDRESS_CLAMP` 경계색 | 각 1 |
| `buffers` | 크기와 전체·부분 복사 | 3 |
| `basic` | `fpmath`, 32·64비트 정수, `if`, `loop`, `pointer_cast` | 10 |
| `basic-workgroup` | `barrier`, `local_arg_def`, `local_kernel_def` | 3 |
| `basic-images` | 2D 이미지 읽기와 쓰기 | 2 |
| `basic-multi-read` | 동일 형식과 혼합 형식의 여러 이미지 읽기, R8 이미지 읽기 | 3 |
| `basic-constant` | 상수 버퍼 접근 | 1 |
| `basic-multipass` | 정수·실수 좌표로 여러 단계의 이미지 처리 | 2 |
| `basic-scope` | 지역 커널 변수와 전역 오프셋 | 2 |
| `basic-images-ext` | 16비트·FP32 이미지 읽기와 쓰기, 3D 이미지 읽기 | 7 |
| `atomics` | `atomic_add_index`, `atomic_and`, `atomic_or`, `atomic_xor` | 4 |
| `basic-vectors` | `hiloeo` 벡터 원소 선택 | 1 |
| `basic-dimensions` | `imagedim_pow2` 장치 최대 폭·높이까지 2의 거듭제곱 조합 | 1 |
| `relationals-reductions` | `relational_any`와 `relational_all`의 부호 있는 정수 벡터 비교 축약 | 2 |
| `half-loads` | `vload_half`, `vloada_half`와 `roundTrip` | 3 |
| `half-stores-reduced` | `vstore_half` 기본 모드와 RTE, RTZ, RTP, RTN | 5 |
| `half-aligned-stores-reduced` | `vstorea_half` 기본 모드와 RTE, RTZ, RTP, RTN | 5 |
| `spirv_new-half-short` | SPIR-V `half` → `short` 변환 시 RTE, RTZ, RTP, RTN 반올림 | 4 |

위 29개 묶음은 개별 시험 92건을 선택한다. 아래의 전체 CSV에서 집계하는
62개 실행 명령과는 범위가 다르다. `images-clamp-r`과 `images-clamp-rg`는
각각 `1D` JSON 결과와 두 세부 시험의 성공 메시지를 함께 확인한다.
`images-info`와 `images-methods-3d`는 각각 `2D`와 `3D` 결과 및 세부 시험 21건을 검사한다.
QVP의 Rusticl 프로필은 Mesa의 기본 AFBC 선택을 유지한다.
[AFBC 판독 시험](tools/tmex/README.md#afbc-헤더와-픽셀-비교)은 각 modifier를 명시한다.

`hiloeo`는 수백 개 커널을 컴파일하므로 이 회귀 시험에서만 입력을 256개로
지정한다. 두 FP16 저장 묶음은 CTS의 `-w '-[4096]'` 옵션으로 블록 사이의
간격을 4,096배로 늘린다. 출력에 같은 축소 계수가 있는지 확인하고 JUnit에
`cts_wimpy_reduction_factor`로 기록한다. 43번 전체 입력 검증은 별도다.
나머지는 CTS 기본 입력을 쓴다. JUnit의 `cts_elements`에 원소 수 설정을,
`cts_<케이스 이름>`에 개별 결과를 기록한다. 종료 코드가 0이고 Khronos JSON에
요청한 모든 이름이 정확히 한 세트로 존재하며 전부 `pass`여야 통과한다.
시험 출력에 Panthor의 FW ping·작업 시간 초과, 펌웨어 치명 오류 또는 Mesa의
`panfrost_batch_submit failed`가 있으면 JSON이 성공이어도 실패로 판정한다.

M7에서 스트림 사이의 대기와 연산 도중 작업 전환은 [Panthor DRM 시험](tools/tmex/README.md)으로
별도 검증한다. 이 시험은 같은 그룹의 CS0과 CS1에 직접 명령을 제출한다.

`[csv]`는 기본으로 원본 `opencl_conformance_tests_full.csv`의
`Compute Info`만 선택해 Khronos 실행기까지 검증한다. 다음 명령으로
CSV 전체를 선택할 수 있다. 시간 제한은 24시간이다.

```sh
python3 -m pytest -c qa-tests/pyproject.toml --platform=apollo-qvp --image=product \
  --build-dir=build --boot-timeout=1500 --opencl-cts-full \
  'qa-tests/tests/ap/devices/test_tmex_gpu_control.py::test_tmex_opencl_cts[csv]'
```

원본 65개 명령 중 CPU 전용 3개는 Khronos 실행기가 제외한다.
전체 CSV, `basic-dimensions`, 두 FP16 저장 묶음 실행 중에 Panthor의 `job_timeout_ms`가 쓰기 가능하고 300000보다
작으면 300000 ms로 올린다. 실행 셸이 종료될 때 원래 값을 복원한다.
펌웨어 ping 제한과 원본 CSV의 입력 크기는 그대로 유지한다.
전체 선택 시 62개 명령의 순번과 개별 종료 결과, GPU 성공 요약을 모두 검사한다.
JUnit의 `cts_csv_<순번>`에 공식 실행기의 그룹명과 결과를 기록한다.
게스트에서 전체 로그는 `/tmp/opencl_conformance_results_*.log`에 남는다.
임시 게스트 종료 후에는 QA의 콘솔 로그와 보고서를 확인한다.
CTS 이미지는 `gl/test_gl`을 포함한다. 해당 프로그램은 상호 운용 기능이
없으면 시험을 생략하고 0을 반환할 수 있다. 별도 `[gl]` 시험은 이를 `SKIP`으로 기록한다.
이미지 배열, 여러 밉 레벨, 다른 버스 장치와의 원자성과 모든 명령 변형의 수치
정밀도는 보장하지 않는다. [별도 MCU 기동 시험](../hsoc-stack/tools/qbox-platform/platforms/apollo/README.md#isolated-arm-csf-reset)은
이 게스트의 C++ 스케줄러와 분리해서 실행한다.
전체 CSV 실행에서 중단한 경우 실행하지 못한 항목은 `NOT_RUN`으로 남긴다.
선택 시험 통과만으로 OpenCL 적합성을 판정할 수 없다.

### QVP GPU의 명령 선점과 렌더링 회귀 시험

위 CTS 이미지의 `tmex-qa` 패키지에는 [Panthor 실행 시험](tools/tmex/README.md)이
포함된다. 명령 단위 선점, 타일러 힙, 멀티샘플링, AFBC를 한 번에 검사하려면
다음처럼 실행한다.

```sh
python3 -m pytest -c qa-tests/pyproject.toml --platform=apollo-qvp --image=product \
  --build-dir=build --boot-timeout=1500 --junitxml=build/qbox-apollo-qvp/execution.xml \
  qa-tests/tests/ap/devices/test_tmex_gpu_control.py::test_tmex_execution
```

각 시험은 프로그램의 검증 결과와 Panthor 인터럽트 증가량을 기록한다.
선점 시험은 같은 레인에서 완료 전과 완료 후에 읽은 값을 비교한다.
힙의 증분 렌더링과 그리기 요청 분할은 청크를 하나로 제한하고 두 번 제출해
예외 횟수와 복원한 SR33을 대조한다. [멀티샘플 시험](tools/tmex/msaa.md)에는
앞면과 뒷면 스텐실 검사를 포함한다. [AFBC 계조 시험](tools/tmex/README.md#afbc-헤더와-픽셀-비교)은
실제 헤더의 첫 서브블록 길이가 반복이나 원본 저장을 나타내면 실패한다.
할당을 의도적으로 거부해 오류 큐를 만드는 [힙 음성 시험](tools/tmex/heap.md)은
정상 경로 회귀와 별도 부팅에서 실행한다.

게스트에서 [명령별 실행기](tools/tmex/opencl_matrix.py)를 사용하면 한 명령이
실패해도 다음 명령의 로그를 확보할 수 있다. 출력 경로는 새 디렉터리여야 한다.

```sh
tmex-opencl-matrix /root/cts-selected 1 10 11 51 --timeout 1800
tmex-opencl-matrix /root/cts-all
```

번호는 설치된 CSV에서 GPU 장치에 적용되는 명령의 순서다. 기본값은
명령당 제한 시간 없이 62개 전부다. 각 디렉터리에 표준 출력, 커널 로그,
CTS가 생성한 JSON을 보존하고 매 명령이 끝날 때 `summary.csv`를 교체한다.
실행 중이거나 선택하지 않은 행은 `NOT_RUN`이다. 반환값 1은 실패·오류·시간 초과,
77은 실패 없이 생략되거나 지원되지 않는 그룹이 남았음을 뜻한다.

### OpenGL ES와 Vulkan CTS

빌드에서 GPU 프로필을 [`apollo-qvp-panthor-khronos.inc`](../hsoc-stack/yocto/meta-hsoc-bsp/conf/machine/include/apollo-qvp-panthor-khronos.inc)
한 가지로 선택하면 앞의 OpenCL CTS 및 진단 도구와 함께 두 그래픽 제품군을 설치한다.
`test_tmex_graphics_cts`는 GLES 2, 3, 3.1 및 Vulkan의 개별 사례를 실행하고
GPU 이름과 QPA의 케이스 이름, 결과, 완료 레코드를 대조한다.

```sh
python3 -m pytest -c qa-tests/pyproject.toml --platform=apollo-qvp --image=product \
  --build-dir=build --boot-timeout=1500 --junitxml=build/qbox-apollo-qvp/graphics-cts.xml \
  qa-tests/tests/ap/devices/test_tmex_gpu_control.py::test_tmex_graphics_cts
```

게스트에서 전체 실행을 시작할 때는 별도의 쓰기 가능한 로그 공간을 확보한다.
두 실행은 순차로 진행한다. GLES 버전은 현재 Panfrost가 보고한 3.1을 사용한다.

```sh
cd /usr/lib/opengl-es-cts
mkdir /root/gles31
EGL_PLATFORM=surfaceless ./cts-runner --type=es31 --logdir=/root/gles31

cd /usr/lib/vulkan-cts
export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/panfrost_icd.json
./deqp-vk --deqp-caselist-file=mustpass/main/vk-default.txt \
  --deqp-log-filename=/root/vk.qpa --deqp-log-images=disable \
  --deqp-log-shader-sources=disable
```

공식 실행기의 전체 결과와 선택한 pytest 결과는 별도로 보고한다.
[Khronos 적합성 절차](https://www.khronos.org/conformance/adopters)에 따른
공식 승인은 독립적인 단계다.
