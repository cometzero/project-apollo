# Cfg4 공식 자동화 검증

Arm Zena CSS v2.3의 `demo-baremetal-cfg4`는 TMEx GPU와 Mali-C720AE ISP를 검증하는 41개 pytest 사례를 정의한다. 이번 검증 대상은 공식 Cfg4 FVP 11.32.5, AP 4코어, baremetal `aas-image`다. [릴리즈의 시험 절차](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/user_guide/reproduce.md#L6791) · [검증 대상 구성](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/job.json)

## 실행 결과

**41건 PASS**, FAIL·ERROR·SKIP은 각각 0건이다. 2026년 12월 3일 04:00:51 KST에 공식 `do_testautomation`이 `FVP_Zena_CSS_Cfg4`에서 pytest를 시작했다. JUnit의 실측 시간은 1,250.965초이고 BitBake 종료 코드는 0이다. [JUnit 결과](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/results/junit.xml) · [사례별 결과와 시간](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/summary.json) · [pytest 실행 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/results/pytest.log)

PC UART에서 Linux `6.18.24-rt3-yocto-preempt-rt`가 AP 4코어를 활성화했고 `root@fvp-rd-aspen`에서 게스트 명령을 수행했다. Yocto가 배치한 모델은 설치본과 버전 `11.32.zena_public+5`, 실행 코드 및 `Crypto.so`의 SHA-256이 일치한다. [PC UART 전체 기록](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/results/logs/fvp_rd_aspen_20261202-190050/terminal_ns_uart0_5004.log) · [모델 대조 결과](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/model-staging.json) · [적용된 BitBake 설정](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/effective.json) · [공식 실행 계획](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/results/plan.txt)

첫 시도에서는 전용 `.conf`의 함수 정의를 BitBake가 읽지 못해 종료 코드 1을 반환했다. 해당 시도의 설정 파싱은 **ERROR**, 게스트 시험은 **NOT_RUN**이다. 설정을 레시피 범위 변수 할당 세 줄로 수정했고 새 이미지 복사본에서 41건을 다시 수집했다. [첫 실행의 오류](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-1/kas.log) · [재수집한 41개 사례](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/collection/selection.json)

| 시험군 | PASS | 게스트에서 확인한 동작 |
| --- | ---: | --- |
| Mali-C720AE ISP | 5 | 예약 메모리·media graph 등록, 1920×1080 BGR 첫 프레임 MD5 `26d3ae44f35380238cfc47e3c21fe52f`, 설정과 캡처 해상도가 다른 두 경우 및 미지원 해상도의 오류 처리 |
| OpenCL | 29 | Rusticl이 `Mali-TMEx MC4 (Panfrost)`에서 Hello World 커널 결과 `1234` 반환. 행렬 곱셈 결과, 패딩, 차원 및 인수 오류 처리 확인 |
| OpenGL ES | 1 | EGL 초기화, RGBA `(255,0,0,255)` 읽기 및 헤드리스 큐브 360프레임 렌더링 완료 |
| Panthor DRM | 5 | GPU 검색, partition 0의 slice `0xF`·access window `0xFFFF`, DRM `card0`·`renderD128`, 모듈 및 debugfs 확인 |
| Vulkan | 1 | PanVK가 `Mali-TMEx MC4`를 검색했고 compute workload가 통과함. 드라이버는 `not a conformant Vulkan implementation, testing use only` 경고를 출력함 |

ISP의 자동 검사는 출력 파일에서 첫 프레임의 해시를 비교한다. 추가 10프레임 캡처와 전체·부분 펌웨어 갱신은 각 검증 문서에서 확인할 수 있다. [ISP 검증 코드](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/test_automation/tests/test_baremetal_demos/test_isp_linux.py#L115) · [10프레임 캡처](isp-streaming.md) · [Secure Firmware Update 검증](secure-firmware-update.md)

## 실행 조건과 재현

BitBake의 `test-automation-pytest` 레시피는 `aas-image:do_image_complete`에 의존한다. 릴리즈 매핑은 5개 테스트 파일, `-m baremetal`, 각 사례의 1200초 제한, Cfg4의 `raw.frm`과 `output_md5_hashes.txt`를 지정한다. pytest는 하나의 FVP 세션에서 UART에 연결해 PC Linux에 로그인한 뒤 각 사례의 명령을 실행한다. [공식 매핑](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/yocto/meta-zena-css-bsp/recipes-test/test-automation/files/test-automation-mappings.json#L21) · [BitBake 레시피](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/yocto/meta-zena-css-bsp/recipes-test/test-automation/test-automation-pytest.bb#L91) · [FVP 세션 fixture](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/test_automation/test_automation/test_automation_plugin.py#L896)

워크스페이스 루트에서 재현할 수 있다. 매 실행에 새 이름을 사용하면 이전 JUnit·UART 로그와 디스크를 보존할 수 있다.

```bash
automation=build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/run.sh
"$automation" prepare rerun-1
"$automation" collect rerun-1
"$automation" bitbake rerun-1
```

`prepare`는 타임스탬프가 일치하는 WIC와 testdata, AP·RSE 플래시, OTP, EFI 캡슐 디스크 및 모델 입력 파일을 복사한다. 원본 및 복사본의 SHA-256과 서로 다른 inode를 검사한다. `collect`는 공식 resolver로 선택한 pytest 노드를 기록한다. `bitbake`는 해당 레시피에만 복사본과 결과 경로를 지정한 후 공식 타깃을 실행한다. 실행 후 원본 파일 10개의 SHA-256을 다시 비교했고 모두 일치했다. [입력과 SHA-256](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/media.json) · [실행 후 원본 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/source-after.json) · [실행 도구](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/run.py)
