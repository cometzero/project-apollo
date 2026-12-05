# Mali-TMEx Vulkan 검증

Arm Zena CSS RD-Aspen v2.3의 Cfg4 FVP 11.32.5의 AP 4코어 baremetal 환경에서 `aas-image`의 Mesa PanVK를 사용해 Vulkan 장치를 열거하고 compute shader를 실행한다. 게스트 출력에서 Mali-TMEx의 장치 식별값과 계산 결과를 함께 확인한다. [Arm Vulkan 데모 절차](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/user_guide/reproduce.md#L6057)

AArch64 Mesa의 `vulkan-drivers`에는 `gfxstream`, `panfrost`, `virtio`가 포함된다. 게스트가 열거한 vendor·device ID와 드라이버 이름으로 어느 장치에서 실행했는지 구분한다. [Cfg4 AArch64 Mesa의 실제 Meson 옵션](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/mesa-config.json)

## 판정

| 검사 | 판정 | 기준 |
| --- | --- | --- |
| 공식 Vulkan 시험 1건 | PASS 1/1 | `/dev/dri/renderD128` 확인, 장치 탐색과 compute 데모 정상 종료 |
| `vulkan-helloworld` | PASS (공식·보충) | GPU 1개, `Mali-TMEx MC4`, vendor `0x13b5`, device `0xf0f0e500`, `panvk` |
| `vulkan-compute-demo` | PASS (공식·보충) | queue family 0에서 계산한 `[0]=7`, `[1]=10`, `[63]=196` |

공식 시험은 두 최종 성공 메시지를 검사한다. 같은 실행의 원본 출력에서 vendor·device ID, 드라이버 및 API 버전, 계산값을 추가로 확인한다. [공식 Vulkan 시험](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/test_automation/tests/test_baremetal_demos/test_mali_gpu_vulkan.py#L28)

## 실측 기록

게스트가 보고한 Vulkan API 버전은 `1.4.354`, 드라이버 버전은 `26.1.99`이다.

공식 pytest의 개별 판정은 [JUnit 결과](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/results/junit.xml)에서 확인할 수 있다.

- `vulkan-helloworld` [공식 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/vulkan-helloworld.txt) · [보충 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/vulkan-helloworld-supplement.txt)
- `vulkan-compute-demo` [공식 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/vulkan-compute-demo.txt) · [보충 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/vulkan-compute-demo-supplement.txt)

[공식 명령별 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/gpu-guide.json) · [보충 명령별 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-supplement-results.json)

FVP는 주소 `0x896154000`에서 GPU가 Direct Memory Interface(DMI)를 얻지 못해 시뮬레이션 속도가 낮아진다고 경고했다. 모델은 첫 발생만 출력한다. 이 시험은 API의 기능 결과를 확인하며 성능 수치를 산출하지 않는다. [FVP 실행 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/logs/fvp_rd_aspen_20261203-032033/fvp_rd_aspen_20261203_032033.log)

## 재현

PC 콘솔에서 아래 명령을 실행한다. compute 데모는 SPIR-V 파이프라인을 만들고 커맨드를 큐에 제출한 후 fence를 기다린다. 프로그램 내부에서 64개 정수 전부를 `3 × i + 7`과 비교하고 세 지점의 값을 콘솔에 남긴다. [버퍼 검사 구현](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/components/primary_compute/linux/user_space/mali-gpu/vulkan/vulkan-compute-demo/vulkan-compute-demo.c#L335)

```sh
vulkan-helloworld
vulkan-compute-demo
```

이 PanVK 릴리스는 실행 시 Vulkan 적합성 인증을 받지 않았다는 경고를 출력한다. 판정 범위는 FVP의 장치 검색과 compute workload다. [릴리스 PanVK 출력](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/user_guide/reproduce.md#L6070)
