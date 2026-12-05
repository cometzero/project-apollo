# Mali-TMEx OpenGL ES 검증

Arm Zena CSS RD-Aspen v2.3의 Cfg4 FVP 11.32.5의 AP 4코어 baremetal 환경에서 Mesa Panfrost와 EGL로 화면 연결 없이 렌더링한다. PC의 `aas-image`에서 세 프로그램을 실행해 렌더러 이름, 프레임버퍼의 픽셀, 반복 렌더링 종료를 확인한다. [Arm OpenGL 데모 절차](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/aaaf6037cfc14133b34c08fe9422916bc475eea7/documentation/topics/user_guide/reproduce.md#L5983)

AArch64 Mesa의 유효 설정은 `egl=enabled`, `gles2=enabled`, `egl-native-platform=surfaceless`다. 이 설정에서 EGL pbuffer를 만들고 렌더러 이름과 픽셀을 읽는다. [Cfg4 AArch64 Mesa의 실제 Meson 옵션](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/mesa-config.json)

## 판정

| 검사 | 판정 | 기준 |
| --- | --- | --- |
| 공식 OpenGL ES 시험 1건 | PASS 1/1 | DRM render node를 찾고 세 데모의 종료와 성공 메시지 검사 |
| `opengl-api-test` | PASS (공식·보충) | Mesa, `Mali-TMEx MC4 (Panfrost)`, OpenGL ES 3.1, 버퍼 clear |
| `opengl-readpixels-api-test` | PASS (공식·보충) | 256×256 픽셀 전체의 RGBA가 `(255, 0, 0, 255)` |
| `opengl-cube-demo` | PASS (공식·보충) | 800×600 EGL pbuffer에서 shader link, 360프레임 루프와 정상 종료 |

공식 시험은 `All pixels are red`와 `Demo finished successfully`를 검사한다. 같은 실행의 원본 출력으로 실제 renderer, RGBA, 셰이더 링크, 60프레임 간격의 진행과 최종 프레임 수를 대조한다. [공식 시험](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/test_automation/tests/test_baremetal_demos/test_mali_gpu_opengl.py#L28)

## 실측 기록

게스트가 보고한 렌더러는 `Mali-TMEx MC4 (Panfrost)`, API 버전 문자열은 `OpenGL ES 3.1 Mesa 26.2.0-devel (git-3aae7f5923)`였다.

픽셀 검사에서 읽은 첫 RGBA 값은 `(255,0,0,255)`였고 큐브 데모가 완료한 렌더 루프는 360프레임이었다.

공식 pytest의 개별 판정은 [JUnit 결과](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/results/junit.xml)에서 확인할 수 있다.

- `opengl-api-test` [공식 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/opengl-api-test.txt) · [보충 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/opengl-api-test-supplement.txt)
- `opengl-readpixels-api-test` [공식 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/opengl-readpixels-api-test.txt) · [보충 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/opengl-readpixels-api-test-supplement.txt)
- `opengl-cube-demo` [공식 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/opengl-cube-demo.txt) · [보충 출력 PASS](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/opengl-cube-demo-supplement.txt)

[공식 명령별 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-guide/gpu-guide.json) · [보충 명령별 대조](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/gpu-supplement-results.json)

FVP는 주소 `0x896154000`에서 GPU가 Direct Memory Interface(DMI)를 얻지 못해 시뮬레이션 속도가 낮아진다고 경고했다. 모델은 첫 발생만 출력한다. 이 시험은 API의 기능 결과를 확인하며 성능 수치를 산출하지 않는다. [FVP 실행 로그](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/logs/fvp_rd_aspen_20261203-032033/fvp_rd_aspen_20261203_032033.log)

## 재현

PC 콘솔에서 아래 명령을 차례로 실행한다.

```sh
opengl-api-test
opengl-readpixels-api-test
opengl-cube-demo
```

readback 예제는 65,536개 픽셀 모두의 네 채널을 검사한다. 큐브 데모는 각 프레임에 `glDrawElements`와 `eglSwapBuffers`를 호출하고 루프가 끝나면 `glGetError`를 검사한다. 큐브 데모의 프레임 수는 내부 렌더 루프의 완료 횟수이며, 화면 주사율이나 실제 디스플레이 출력은 측정하지 않는다. [픽셀 대조 구현](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/components/primary_compute/linux/user_space/mali-gpu/opengl/opengl-readpixels-api-test/opengl-readpixels-api-test.c#L135) · [렌더 루프 구현](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/13cdb120e04aae2277cb072362b9eb0bd02352a9/components/primary_compute/linux/user_space/mali-gpu/opengl/opengl-rendering-test/opengl-cube-demo.c#L299)
