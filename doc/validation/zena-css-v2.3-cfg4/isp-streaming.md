# Mali-C720AE ISP 스트리밍 검증

Arm Zena CSS RD-Aspen v2.3의 AP 4코어 Cfg4 baremetal 데모에서 Mali-C720AE의 Human Vision(HV) 경로를 검증한다. 모델은 `FVP_Zena_CSS_Cfg4` 11.32.5이고 게스트는 `aas-image`다. 이 데모는 가상 카메라의 프레임 전달, ISP 테스트 패턴 생성기(TPG), Linux 미디어 그래프, V4L2 캡처를 거쳐 연속 BGR 프레임을 저장한다. [Arm ISP 설계](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/design/isp.md#L23)

## 판정

| 검사 | 판정 | 확인 항목 |
| --- | --- | --- |
| 공식 ISP 시험 5건 | PASS 5/5 | 예약 메모리와 미디어 장치 등록, 단일 프레임의 MD5, 설정·캡처 해상도 불일치 2건, 256×256 오류 |
| 가이드 연속 캡처 | PASS | 1920×1080 BGR 10프레임, 개별 크기와 순서별 MD5 |
| 게스트 출력 프레임 추출 | PASS | 게스트와 호스트에서 같은 크기·MD5 확인 후 480×270 RGB PNG 생성 |

공식 시험의 표준 해상도 케이스는 한 프레임을 캡처해 배포된 `output_md5_hashes.txt`의 첫 항목과 대조한다. 가이드에 실린 10프레임의 연속 동작은 별도 부팅에서 검증한다. [공식 ISP 시험](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/test_automation/tests/test_baremetal_demos/test_isp_linux.py#L29) · [10프레임 참조 MD5](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/user_guide/reproduce.md#L5800)

## 실측 기록

공식 pytest의 개별 판정은 [JUnit 결과](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/results/junit.xml)에서 확인할 수 있다.

게스트가 10프레임을 저장했다. 카메라 레지스터 쓰기 메시지는 11회 관측했다. [GStreamer와 카메라 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/isp-stream.log) · [프레임별 측정값](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/frames.tsv)

| 캡처 번호 | 크기 (바이트) | 게스트가 읽은 MD5 |
| --- | ---: | --- |
| `frame-000000.bin` | 6,220,800 | `26d3ae44f35380238cfc47e3c21fe52f` |
| `frame-000001.bin` | 6,220,800 | `1319ee2863b5a8559aca922f1804942e` |
| `frame-000002.bin` | 6,220,800 | `1319ee2863b5a8559aca922f1804942e` |
| `frame-000003.bin` | 6,220,800 | `1319ee2863b5a8559aca922f1804942e` |
| `frame-000004.bin` | 6,220,800 | `1319ee2863b5a8559aca922f1804942e` |
| `frame-000005.bin` | 6,220,800 | `1319ee2863b5a8559aca922f1804942e` |
| `frame-000006.bin` | 6,220,800 | `1319ee2863b5a8559aca922f1804942e` |
| `frame-000007.bin` | 6,220,800 | `1319ee2863b5a8559aca922f1804942e` |
| `frame-000008.bin` | 6,220,800 | `1319ee2863b5a8559aca922f1804942e` |
| `frame-000009.bin` | 6,220,800 | `1319ee2863b5a8559aca922f1804942e` |

`mali-c720`의 Linux IRQ 24(GICv3 621) 처리 건수는 AP CPU0–3에서 `[0, 0, 0, 0]`에서 `[11, 0, 0, 0]`로 증가했다. [캡처 전 IRQ](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/isp-irqs-before.txt) · [캡처 후 IRQ](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/isp-irqs-after.txt)

FVP의 `vc.isp0.isp`는 1920×1080 출력 쓰기 경고를 기록했다(`output_stream[1]` 11회, `output_stream[2]` 11회, `output_stream[3]` 11회). 게스트에서 검증한 출력은 `/dev/video1`의 HV FR0 BGR 스트림이다. 세 모델 출력 스트림의 프레임 쓰기 성공 여부는 별도 판정 대상이다. [FVP 출력 경고](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/logs/fvp_rd_aspen_20261203-032033/fvp_rd_aspen_20261203_032033.log) · [스트림별 횟수](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/model-warnings.json)

게스트의 두 번째 BGR 프레임을 480×270 RGB로 축소했다. 축소본에는 왼쪽부터 흰색, 노란색, 청록색, 녹색, 자홍색, 빨간색, 파란색, 검은색의 세로 막대가 보인다. 원본 SHA-256은 `7857ec9e85485a45e51f13eee4c77bb1c0f3a7755da1868b8efb5a8fc5525e14`이다. [실제 BGR 원본](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/frame-000001.bgr) · [추출·변환 기록](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/preview.json)

![두 번째 ISP 출력 프레임의 480×270 축소본](isp-frame-000001-480x270.png)

[보충 시험 JUnit](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/supplement.xml) · [게스트 미디어 그래프](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/media-topology.txt) · [게스트 해시 파일](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/capture-hashes.txt)

## 재현

Cfg4 baremetal 데모의 `isp-linux.yml`이 생성한 `raw.frm`을 `vc.isp0.camera0.image_file`에 연결한다. `raw.frm`의 화소는 1920×1080 12비트 흑색이다. FVP는 ISP 내부 TPG를 사용해도 가상 카메라 트리거를 요구한다. 캡처 스크립트는 카메라 주소 `0x604900000`에 쓰고 `/dev/video1`의 BGR 스트림을 GStreamer `multifilesink`로 저장한다. [FVP ISP 구성](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/yocto/kas/isp-linux.yml#L15) · [카메라 트리거와 V4L2 캡처](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/components/primary_compute/linux/user_space/mali-c720/isp-streaming-example.sh#L54)

PC 콘솔에서 다음 명령을 실행한다. `isp-streaming-example`은 이전 `$HOME/frames`를 지우므로 기존 측정값이 필요하면 실행 전에 보관한다.

```sh
config-isp-tpg 1920x1080
isp-streaming-example BGR 1920x1080 10
cd "$HOME/frames"
stat -c '%n %s' frame-*.bin
md5sum frame-*.bin
```

기준 크기는 프레임마다 6,220,800바이트다. 첫 프레임의 기준 MD5는 `26d3ae44f35380238cfc47e3c21fe52f`, 이어지는 9프레임은 `1319ee2863b5a8559aca922f1804942e`다. 프레임 수, 크기, 전체 해시가 모두 일치해야 연속 캡처를 통과로 판정한다. FVP 관측 범위는 ISP0의 HV TPG 경로다. 실제 센서의 노출·색 보정 품질이나 처리율은 이 측정 범위 밖이다. [Arm 데모 절차](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/user_guide/reproduce.md#L5734)
