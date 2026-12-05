# Mali-TMEx OpenCL 검증

Arm Zena CSS RD-Aspen v2.3의 Cfg4 FVP 11.32.5의 AP 4코어 baremetal 환경에서 `aas-image`의 Mesa Rusticl로 Mali-TMEx GPU 커널을 실행한다. `gpu-demos.yml`은 Panfrost를 활성화하고 `llvmpipe`, `softpipe`를 제외한다. 런타임에서 Rusticl이 선택한 GPU 이름, 장치 종류, 계산 결과를 함께 확인한다. [GPU 데모 빌드 설정](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/yocto/kas/gpu-demos.yml#L12) · [Arm OpenCL 가이드](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/user_guide/reproduce.md#L5913)

`cortexa720-poky-linux` Mesa의 Meson 설정에서 `gallium-rusticl=true`이며 Gallium 드라이버 목록은 `panfrost, virgl, zink`다. 어떤 GPU가 작업을 수행했는지는 아래 게스트의 장치 선택과 readback으로 판정한다. [Cfg4 AArch64 Mesa의 실제 Meson 옵션](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/mesa-config.json)

## 판정

| 검사 | 판정 | 기준 |
| --- | --- | --- |
| Panthor 커널 시험 5건 | PASS 5/5 | `650900000.gpu` 탐색, GPU 자원 할당과 DRM 장치 확인 |
| OpenCL 공식 시험 29건 | PASS 29/29 | 연산, 입력 경계, 잘못된 드라이버에서의 실패와 정상 설정 복구 |
| `opencl-helloworld` | PASS (공식·보충) | `rusticl`, `Mali-TMEx MC4 (Panfrost)`, `GPU`, 커널 결과 `1234` |
| `opencl-simple-example` | PASS (공식·보충) | GPU가 채운 정수 배열 256개를 모두 읽고 대조 |
| `opencl-matrix-multiply` | PASS (공식·보충) | 2×4와 4×2 행렬을 곱해 `[50, 60]`, `[114, 140]` 확인 |

공식 시험은 가이드 행렬 사례에서 결과 행렬의 크기와 마지막 값 `140.0`을 확인한다. 같은 명령의 원본 로그에서 전체 네 값을 대조해 사용자 공간 GPU 연산 결과를 판정한다. [공식 OpenCL 시험](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/test_automation/tests/test_baremetal_demos/test_mali_gpu_opencl.py#L84) · [256개 원소 readback 검증](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/components/primary_compute/linux/user_space/mali-gpu/opencl/opencl-simple-example/opencl-simple-example.c#L109)

## 실측 기록

`rusticl`이 선택한 장치는 `Mali-TMEx MC4 (Panfrost)`이며 종류는 `GPU`였다. Hello World 커널의 반환값은 `1234`였다.

게스트가 출력한 결과 행렬은 `50.0 60.0 / 114.0 140.0`였다.

공식 pytest의 개별 판정은 [JUnit 결과](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/results/junit.xml)에서 확인할 수 있다.

- `opencl-helloworld` [공식 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/opencl-helloworld.txt) · [보충 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/opencl-helloworld-supplement.txt)
- `opencl-simple-example` [공식 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/opencl-simple-example.txt) · [보충 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/opencl-simple-example-supplement.txt)
- `opencl-matrix-multiply` [공식 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/opencl-matrix-multiply.txt) · [보충 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/opencl-matrix-multiply-supplement.txt)

[공식 명령별 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/gpu-guide.json) · [보충 명령별 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-supplement-results.json)

잘못된 Rusticl 드라이버를 지정하자 GPU 선택이 실패했고 행렬 출력이 없었다. 프로필 복구 후 같은 게스트에서 `2 × 3 = 6.0`을 확인했다. [음성 대조와 정상 복구](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/opencl-driver-control.json)

FVP는 주소 `0x896154000`에서 GPU가 Direct Memory Interface(DMI)를 얻지 못해 시뮬레이션 속도가 낮아진다고 경고했다. 모델은 첫 발생만 출력한다. 이 시험은 API의 기능 결과를 확인하며 성능 수치를 산출하지 않는다. [FVP 실행 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/logs/fvp_rd_aspen_20261203-032033/fvp_rd_aspen_20261203_032033.log)

## 재현

PC 콘솔의 root 셸에서 실행한다. 첫 OpenCL 프로그램은 Rusticl 초기화 때문에 이후 실행보다 오래 걸린다. 공식 시험은 Hello World와 배열 예제에 각각 최대 800초를 허용한다. [공식 타임아웃과 Rusticl 프로필](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/test_automation/tests/test_baremetal_demos/test_mali_gpu_opencl.py#L26)

```sh
. /etc/profile.d/opencl_rusticl_config.sh
opencl-helloworld
opencl-simple-example
opencl-matrix-multiply -row_a 2 -row_b 4 -col_a 4 -col_b 2 \
  -mat_a 1,2,3,4,5,6,7,8 -mat_b 1,2,3,4,5,6,7,8
```

음성 대조에서는 `RUSTICL_ENABLE=invalid_opencl_driver`로 GPU 선택 실패와 결과 행렬 부재를 검사한다. 정상 설정을 복구한 후 `2 × 3 = 6`을 확인한다. 이 데모의 판정 범위는 Cfg4 FVP의 baremetal Linux에서 수행한 OpenCL 연산이다. [공식 음성 대조](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/test_automation/tests/test_baremetal_demos/test_mali_gpu_opencl.py#L100)
