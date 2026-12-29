# Apollo SoC runtime tests

`qa-tests`는 Arm FVP에서 Apollo FVP를, QBox에서 Apollo QVP를 부팅하고 UART/SSH 명령과 부팅 로그로
기능을 검사하는 pytest suite입니다. `sw-ref-stack/documentation/test_automation`
가이드의 `Device`, `DriverBundle`, `platform_base_obj`, `session_manager` API를
사용합니다. [v2.3 이식 범위](PORTING-v2.3.md), [설계](DESIGN.md), [기능 대응표](COVERAGE.md), [원본 revision](upstream.json)을
함께 관리합니다.

## Cfg2 Baremetal

Arm v2.3 `demo-baremetal`의 `baremetal` 마커와 Cfg2 구성을 기준으로 한다.
`test_virtualization_demos`에도 공통 Linux 부팅 검사가 있다. Xen 게스트,
SystemReady, Cfg4 ISP·GPU는 대상에서 제외한다. Apollo 검사 하나가 원본의
여러 검증 조건을 포함할 수 있다. 원본 테스트와 Apollo 테스트 수를 일대일로
환산하지 않는다.

| 플랫폼 | 필요 파일 | 콘솔 |
| --- | --- | --- |
| `apollo-fvp` | `build/tmp/deploy/images/apollo-fvp/*.fvpconf`, Cfg2 11.32.5, Crypto 플러그인 | Arm runfvp, telnet UART 5개, SSH |
| `apollo-qvp` (기존 `qbox_apollo_qvp`) | `build/tmp/deploy/images/apollo-qvp/*.qboxconf`, QBox provider | QBox UART FIFO, SSH |

pytest는 기존 Yocto 산출물을 사용한다. Python 3.12 이상과 pytest, PyYAML,
paramiko, jsonschema가 필요하다. FVP에는 `telnet`을 설치한다. 빌드와 이미지
선택 방법은 [루트 README](../README.md)를 참조한다. 같은 빌드의 펌웨어와
디스크를 함께 사용한다. 각 실행은 별도의 쓰기 가능한 이미지 사본을 사용한다.

다음 명령은 저장소 루트에서 순서대로 실행한다. 각 `--run-dir`은 새 경로여야 한다.
모든 테스트를 실행하면 파괴적 검사 사이에 모델을 다시 부팅하므로 시간이 걸린다.
먼저 `-m 'not destructive'`로 범위를 제한하거나 `-k 'cfg2 or sbistc'`로
개별 기능을 선택할 수 있다.

```bash
cd qa-tests
mkdir -p ../build/qbox-apollo-qvp
out=$(mktemp -d ../build/qbox-apollo-qvp/qa-cfg2-XXXXXX)
python3 -m pytest tests --platform=apollo-fvp --image=product -v --run-dir="$out/fvp"
python3 -m pytest tests --platform=apollo-qvp --image=product -v --run-dir="$out/qvp"
python3 -m test_automation.cfg2_report "$out/fvp" "$out/qvp" > "$out/comparison.md"
```

QVP UFS 제품 이미지에서는 아래 명령으로 두 Boot LU의 부팅 경로를 각각 확인한다.
`qa-tests`에서 실행하며, 슬롯마다 새 디스크와 RPMB 사본을 사용한다.
LU0의 `/dev/sda2` 루트 마운트와 VirtIO 블록 4개를 확인한다.
`/dev/sda`와 `/dev/vda`~`/dev/vdd`를 각각 직접 읽어 UFS의 INTID 294와
VirtIO의 INTID 289~292가 해당 장치의 I/O에 따라 증가하는지 검사한다.
RPMB 검사는 초기 상태가 비어 있는 QEMU 장치에만 시험 키를 기록한다.
실제 저장장치나 보존할 RPMB 상태에 시험 도구를 직접 실행하지 않는다.

```bash
for slot in 0 1; do
    QBOX_APOLLO_UFS_BOOT_LU=$slot python3 -m pytest --platform=apollo-qvp \
        --image=product --boot-timeout=1800 -v tests/ap/devices/test_ufs.py \
        tests/ap/devices/test_cfg2_gic.py::test_cfg2_gic_irq_delivery
done
```

각 실행에 `report.html`, `report.md`, `results.json`, `junit.xml`이 생성된다.
비교표에는 입력한 순서대로 재시도 이력이 남는다. 전체 수집 결과를 먼저 넣으면
선택하지 않은 케이스도 `NOT_RUN`으로 확인할 수 있다. 예를 들어 `--collect-only
--image=product --run-dir="$out/list"`로 수집하고 첫 인수에 `"$out/list"`를
지정한다. 서로 다른 이미지 종류는 별도로 비교한다. 기본 실행 위치는
QVP `build/qbox-apollo-qvp/`, FVP `build/fvp-boot/`다.

`--image`는 부팅할 이미지를 선택합니다. 테스트의 적용 범위는 별도 `image` marker로
분류하며, 기본 실행에서는 선택한 이미지에 맞는 전용 테스트와 `any`를 함께 실행합니다.

| 테스트 분류 | BSP 실행 | Product 실행 | 현재 분류 기준 |
|---|---|---|---|
| `bsp-only` | 실행 | SKIP | BSP에만 존재하는 인터페이스; 현재 해당 case 없음 |
| `product-only` | SKIP | 실행 | OVS/systemd 장치 profile, PSA 테스트 도구, RAS 서비스, SCMI 텔레메트리 도구 |
| `any` | 실행 | 실행 | 공통 firmware/kernel 기능, boot, UART/SSH, power, PFDI, SI 진단 |

`any`는 양쪽 이미지에 적용된다는 의미이며 PASS를 보장하지 않습니다. 4코어에서 MBPP는 SKIP입니다. AES 알려진 값 검사는 기능만 확인합니다. CPU idle도 실제
DT/sysfs에서 QVP의 WFI-only 제약이 확인되면 기능 미지원 사유로 SKIP됩니다.
기본 설정은 `configs/qbox.yaml`의 `qbox_apollo_qvp`, `--image=bsp`, 부팅 제한 시간 600초입니다.
FVP의 기본 부팅 제한 시간은 1,500초입니다. BlueChi의 nginx 최초 시작은
게스트에서 이미지를 내려받으므로 최대 3,600초 동안 기다립니다.
`--collect-only`를 첫 입력으로 사용하면 수집 목록에서 사라진 과거 항목은
해당 실행의 원본 보고서에서만 볼 수 있습니다.

Product에서 `-k 'test_cfg2_memory or test_hipc_network'`로 HIPC만 실행할 수 있습니다.
배포 DTB와 실행 중인 DT, RPMsg 경로, AP와 CL1 사이의 양방향 ping·UDP·TCP,
UDP 크기 및 동시 스트림을 검사합니다. [판정 조건](PORTING-v2.3.md#cfg2-hipc)을 참조하세요.

Product에서 `-k 'test_cfg2_services and gptp'`로 [gPTP 5건](PORTING-v2.3.md#cfg2-gptp)을
실행합니다. 복구 시험은 `ethsi1`을 일시적으로 내리므로 같은 게스트에서 HIPC 통신 시험을
동시에 실행하지 마세요.

Product에서 `-k test_container_engine`으로 [Podman 시험](PORTING-v2.3.md#cfg2-podman)을
실행합니다. 이미지 레지스트리와 Alpine 패키지 저장소에 게스트가 접속할 수 있어야 합니다.
기본 이미지는 `docker.io/library/alpine:3.22`이며 `CE_TEST_IMAGE`로 Alpine 호환 이미지를
선택할 수 있습니다.

Product에서 `-k 'test_si_gic_ras or (test_einj_bad_arguments and gic)'`로
[SI GIC-720AE 오류 주입과 GIC 명령 인자 검사](PORTING-v2.3.md#cfg2-si-gic-720ae-ras)를
실행합니다. 모델의 SCP CLI가 사용하는 SI CL0 콘솔을 다른 세션과 공유하지 마세요.

`-k test_sensor_monitoring`으로 [SMCF Box 1](PORTING-v2.3.md#cfg2-smcf-box-1)과
반복 통합 시험을 실행합니다. Box 1만 확인하려면 `-k test_box_1_telemetry_sources`를 사용하세요.

Product에서 `-k test_ap_gic_repeated_spi_ce`로
[AP GIC 연속 주입과 Linux FFH 알림](PORTING-v2.3.md#cfg2-ap-gic-ffh)을 검사합니다.
두 시험이 각각 SPI 정정 오류를 10회 주입합니다.

Product에서 `-k test_ap_warm_reset`으로 [AP 웜 리셋](PORTING-v2.3.md#cfg2-ap-warm-reset)을
검사합니다. 짧은 확인에는 `-k 'test_ap_warm_reset and not stability'`를 사용하세요.
연속 시험은 한 모델 세션에서 Linux 또는 U-Boot를 세 번 재시작하므로 시간이 오래 걸립니다.

`-k test_uefi_secure_boot --image=product --boot-timeout=1500`으로
[UEFI Secure Boot](PORTING-v2.3.md#cfg2-uefi-secure-boot)를 확인합니다.
배포 WIC 서명 검사에는 호스트의 `mcopy`와 `sbverify`가 필요합니다.
게스트 시험은 AP를 두 번 웜 리셋하고 미서명 커널 거부와 서명 커널 재부팅을 확인합니다.

`-k test_linuxshutdown --image=product`는 [Linux 정상 종료](PORTING-v2.3.md#cfg2-linux-shutdown)를
확인합니다. QVP는 OFF_LOCK 추적을 지원하는 `qbox-apollo-qvp-native`가 필요합니다.
두 플랫폼 모두 실행 전용 복사본에서 종료하고 다음 시험 전에 새 모델을 시작합니다.

BSP WIC가 기본 deploy 경로에 없으면 YAML의 해당 플랫폼에
`rootfs: /absolute/path/to/nexios-bsp-initramfs-apollo-qvp.wic`를 지정하고
`--config`로 선택합니다. BSP `.qboxconf`가 없을 때 product `.qboxconf`의 provider/firmware를
재사용하되 BSP WIC를 별도로 검증·지정합니다. product 디스크를 BSP로 간주하지 않습니다.

```bash
# 도메인/category 또는 개별 기능 선택
python3 -m pytest tests/si_cl0 -v
python3 -m pytest tests/ap/power/test_cpu_frequency.py -v
python3 -m pytest tests/ap/network/test_ssh.py --image=bsp -v
python3 -m pytest tests/ap/network/test_ssh.py --image=product -v

# 분류 하나만 선택: 이미지 선택과 독립이며, 맞지 않는 이미지는 계속 SKIP
python3 -m pytest --image=product --test-scope=any -v
python3 -m pytest --image=product --test-scope=product-only -v
python3 -m pytest --test-scope=bsp-only --collect-only -q

# 모든 도메인의 boot 로그만 검사
python3 -m pytest tests/*/boot --image=product -v

# 별도 Yocto TOPDIR 및 새 evidence directory
python3 -m pytest --build-dir=/path/to/build --boot-timeout=900 \
  --run-dir=/path/to/new-run --image=bsp -v

# workspace 루트에서 실행할 때 설정을 명시
python3 -m pytest -c qa-tests/pyproject.toml qa-tests/tests --image=bsp -v
```

`--config`와 `--platform`으로 YAML/플랫폼을 선택할 수 있습니다. 실행은 직렬이며 xdist는
지원하지 않습니다. 테스트 간 UART 및 SoC 상태를 공유하므로 병렬 testcase 실행은
적합하지 않습니다. 파괴적 fault injection/hotplug 검사 뒤에는 다음 runtime 검사 전에
새 모델 인스턴스을 부팅합니다. Ctrl+C도 fixture 정리와 부분 보고서를 수행합니다.

## 구조

```text
qa-tests/
  configs/qbox.yaml
  test_automation/
    configs/                  # upstream Config
    utils/                    # upstream Device/platform/network API
    targets/registry.py       # upstream DriverBundle/factory registry
    targets/fvp.py            # Arm Cfg2 runfvp, live UART, private media
    targets/qbox/             # QBox process lifecycle, UART, guest SSH
    checks/                   # 공통 runtime 명령과 판정
    pytest_plugin.py          # fixtures/configuration/lifecycle
    reporting.py              # pytest 단계별 결과와 보고서
  tests/
    ap/{boot,devices,network,power,safety,security}/test_*.py
    rse/boot/test_*.py
    si_cl0/{boot,devices,safety}/test_*.py
    si_cl1/{boot,devices,network,safety}/test_*.py
  unittests/                  # host unit/regression tests
```

이전 `qa-tests/tests`의 host test는 `unittests`로 이동했습니다. OEQA/profile CLI와
profile/schema/matrix/injection 자료는 [scripts/validation](../scripts/validation/README.md)로
이동했습니다. 기존 `run_test.sh`, dashboard, canonical runner의 호출 방식은 유지합니다.
이곳의 runtime pytest 결과와 host unit 결과는 별도 보고서입니다.

```bash
# workspace root: 전체 host suite, QBox 부팅 없음
python3 scripts/test/run_pytest.py -q
# framework만
python3 -m pytest -c pytest.ini qa-tests/unittests -q
```

## 테스트 작성 API

```python
import pytest

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("power"), pytest.mark.image("any")]


def test_cpu_frequency(platform_base_obj):
    mgr = platform_base_obj.mgr
    port = mgr.get_port("ap")
    rc, output = mgr.execute_command_with_prompt_capture(
        port, "cat /sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq",
        timeout=30,
    )
    assert rc == 0, output
    assert int(output.strip()) > 0
```

`tests/<domain>/<category>/test_<feature>.py`가 report 분류 기준입니다.
`@pytest.mark.image("bsp-only"|"product-only"|"any")`는 이미지 적용 범위이며 생략하면 `any`입니다.
잘못된 값은 collection 단계에서 오류로 처리합니다. 이미지 불일치는 fixture를 시작하기 전에 SKIP됩니다.
`--test-scope`는 정확히 해당 분류만 선택하며 제외된 case는 SKIP 대신 deselected로 집계합니다.
현재 `bsp-only`만 선택하면 0건이므로 pytest의 `no tests collected`(exit 5)가 정상 결과입니다.
기존 `scripts/validation/profiles/`의 이미지 목록은 별도 legacy CLI 정책이며 이 suite를 제한하지 않습니다.
`@pytest.mark.destructive`는 다음 검사 전 재부팅을 의미합니다.
`cfg → auto_platform_config_data → platform_bundle → platform_driver/session_manager → platform_base_obj`
fixture를 제공합니다. boot 실패/명령 timeout/cleanup 실패는 오류로 보고합니다.

| Port 역할 | 입력/확인 방법 |
|---|---|
| `ap` | QBox UART FIFO 또는 FVP Telnet, 새 로그 cursor + command별 nonce, guest shell exit code |
| `ssh` | localhost hostfwd → guest SSH 인증·명령, guest exit code |
| `si_cl0` | SCP CLI Ctrl-E/command/Ctrl-D, 새 응답 및 기능별 completion 검증 |
| `si_cl1` | Zephyr shell 명령, 새 prompt/응답 및 기능별 내용 검증 |
| `rse` | RSE 부팅/measured boot 로그 확인 |
| `secure` | TF-A/OP-TEE/AP secure partition 로그 확인 |

로그 대기는 가이드의 `mgr.wait_for_prompt_in_log(port, prompt, timeout, regex=False)`를
사용합니다. Apollo 확장 `mgr.read_log(port)`는 현재 generation의 정규화된 console 로그를
반환합니다. AP/SSH rc는 실제 guest exit code입니다. 펌웨어의 rc 0/1은 응답 완료/오류이며
Unix process exit code가 아닙니다. transport timeout은 124, 연결 종료는 125입니다.
RSE/secure를 interactive shell로 취급하지 않습니다. SSH 성공은 실제 SSH case로 검증합니다.
BSP와 product 모두 SSH case를 실행합니다. BSP의 Dropbear 기동 로그만으로는 연결·인증·명령
성공을 판정하지 않습니다. 최초 runtime 발견 사항과 재검증 경계는 [기능 대응표](COVERAGE.md)에
기록합니다.

## 부팅 단계별 검사

모든 도메인의 `boot` case를 일반 기능 검사보다 먼저 실행합니다. 각 case는 현재 모델
generation의 UART 로그를 사용하며, 부팅 중간 배너뿐 아니라 다음 단계로의 진행도 확인합니다.

| 도메인/단계 | 로그 확인 내용 |
|---|---|
| RSE | v2.3 BL1 main, BL2 복호화·검증, MCUboot 이미지와 슬롯, SCP SCMI 연결·AP power-on, TF-M runtime 시작 |
| RSE measured boot | RSE의 BL2 측정 제출과 secure UART의 TF-A cold boot 및 BL31 진입. 이전 BL1_1/BL1_2 구성은 BL2와 BL_33 확장 로그 확인 |
| RSE NI-710AE | NCI 7개 인스턴스별 APU 설정과 탐색 완료, 전체 순서, 오류 로그 부재 |
| SI CL0 | SCP 시작, FWK 초기화 완료, CMN discovery 완료 |
| SI CL1 | Zephyr 시작, secondary CPU 1–3 시작, UART shell prompt |
| AP TF-A | mbed TLS 초기화, BL2→BL31, runtime services 초기화, EL3→normal world handoff |
| AP U-Boot | U-Boot 시작, autoboot, Linux에서 확인한 U-Boot EFI handoff |
| AP Linux | kernel entry, Linux version, init process 실행 |
| AP OP-TEE | primary 및 secondary CPU 1–3의 normal world handoff |

SI CL1은 Zephyr의 primary 선출을 허용하되, secondary 1–3의 MPID가 DT에 속하고
중복 없이 나머지 CPU 순서와 일치하는지 검사합니다. 특정 physical CPU를 primary로 고정하지 않습니다.

19개 부팅 case를 각각 보고합니다. Linux `uname`, SCP `uptime`, Zephyr `kernel version`은 각 도메인의
`devices/`에서 별도 명령 검사로 실행합니다. 현재 공통 fixture는 AP readiness/login까지
기다리므로 Linux 부팅 자체가 실패하면 boot case도 setup ERROR로 기록되며 UART 로그가 보존됩니다.

## 자동 보고서와 원본 증거

별도 report 옵션 없이 실행마다
`build/qbox-apollo-qvp/qa-runtime-<UTC>-<unique>/`에 생성합니다.

- `report.html`, `report.md`: 상단 summary/분류별 수 → 도메인 → category → testcase 분류/결과/시간.
- `results.json`: testcase 및 setup/call/teardown 단계별 상태·시간, 실패 traceback/captured log.
- `junit.xml`: CI용 결과와 `image_scope` property. `--junitxml`을 직접 지정하면 지정 경로에 저장합니다.
- `invocation.json`, `platform.json`: 실행 인자와 적용 설정.
- `target/run-0001/` 등: 모델 실행 인자, UART/platform 로그, 명령 기록, process cleanup receipt.

실패 상세에 traceback 및 명령/응답을 보존합니다. SKIP/ERROR/NOT_RUN을 PASS로 세지 않고,
수집 오류·중단·collect-only도 구별합니다. 시간은 host wall time이며 첫 의존 testcase의
setup 시간에 해당 generation 부팅 비용이 포함됩니다. 내부 profile assertion 수와 pytest
case 수는 다릅니다. 기존 79개 assertion의 대응은 COVERAGE.md에서 추적합니다.

QBox 세션은 고유 출력 디렉터리, 디스크 복사본, 새 RSE 상태와 독립 SSH 포트를 사용합니다.
외부 TC397/vMCU는 SoC suite 기본 범위에서 제외합니다. 소유한 PID만 정리하며 기존 managed
session은 보존합니다. 기능 PASS는 silicon timing, 물리적 safety 검증 또는 FVP parity를
의미하지 않습니다.
