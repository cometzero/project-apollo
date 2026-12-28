# Apollo QVP에서 Arm Zena CSS v2.3 Cfg4 GPU 데모 검증

[QVP 테스트](../../tests/ap/devices/test_tmex_cfg4_demos.py)는
[sw-ref-stack의 Arm 테스트](../../../sw-ref-stack/test_automation/tests/test_baremetal_demos/)를
상속한다. Panthor 커널 5건, OpenCL 29건, OpenGL ES 1건, Vulkan 1건으로
총 36건이다. QVP 플랫폼과 이미지 선택 조건만 바꿔 Arm의 명령 인자,
제한 시간, 예상 실패와 출력 판정을 그대로 사용한다.

## Product 이미지에서 실행

배포된 `.qboxconf`에서 `QBOX_APOLLO_GPU_CONTROL=1`과
`apollo-qvp-panthor.dtb`가 선택돼야 한다. Cfg2는 이 테스트를 건너뛴다.
게스트에 Panthor 모듈과 `panthor-init`, `mali-csf-firmware`, Mesa Rusticl,
Panfrost, PanVK 및 `opencl-demos`, `opengl-demos`, `vulkan-demos`가 필요하다.

[QA 실행 환경](../../README.md)을 준비한 후 프로젝트 루트에서 실행한다.

```bash
cd qa-tests
out="../build/qbox-apollo-qvp/tmex-cfg4-$(date +%Y%m%d-%H%M%S)"
python3 -m pytest -v --platform=apollo-qvp --image=product \
    --run-dir="$out" tests/ap/devices/test_tmex_cfg4_demos.py
```

실행 디렉터리의 `results.json`, `report.md`, `report.html`, `junit.xml`에서
각 결과를 확인한다. OpenGL ES 데모 3개와 Vulkan 데모 2개는 각각 한
테스트로 묶여 있다. 해당 그룹에서 첫 실패 이후의 명령은 실행되지 않는다.

## 이미 부팅한 Linux AP의 UART 사용

기본 C++ 스케줄러는 `./run_qbox_linux.sh --copy-disk`로 실행한다.
실제 Arm M7 펌웨어로 그룹을 관리하려면 같은 이미지에서 추출한 펌웨어를 지정한다.
이 경우 QVP의 AP만 부팅하며 다른 도메인은 모의 장치로 대체한다.

```bash
fw=build/tmp/work/apollo_qvp-poky-linux/nexios-image/1.0/rootfs/lib/firmware/arm/mali/arch15.14/mali_csffw.bin
./run_qbox_linux.sh --headless --copy-disk --timeout 1800 \
    --csf-firmware "$fw" --csf-groups \
    --out-dir "build/qbox-apollo-qvp/gpu-m7-$(date +%Y%m%d-%H%M%S)"
```

기존 UART 실행기의 `command(platform, script, timeout)`가 AP에서 셸을 실행하고
출력을 문자열로 반환할 때 [run_suite](../../test_automation/checks/tmex_cfg4.py)를
호출할 수 있다. `platform.target`은 `"qbox"`, `driver.qboxconf`는 실행에 사용한
설정 파일의 `Path`, `out`은 기존 증거 디렉터리의 `Path`이다.

```python
import json
from test_automation.checks.tmex_cfg4 import run_suite

rows = run_suite(platform, command, driver=driver)
(out / "cases.json").write_text(json.dumps(rows, indent=2) + "\n")
```

새 모델을 시작하지 않고 각 테스트의 `case`, `status`, `commands`를 반환한다.
게스트 안의 `timeout` 명령으로 제한 시간을 적용하고 명령별 출력과 종료
코드를 기록한다. 단일 그룹은 `suites=["opencl"]`처럼 선택할 수 있다.
지원 그룹은 `panthor_kernel`, `opencl`, `opengl`, `vulkan`이다.

## 별도 정점·프래그먼트 실행 확인

공식 큐브는 오프스크린 pbuffer에서 `eglSwapBuffers`를 호출한다. Mesa는 이때
그리기 작업을 제출하지 않고도 루프를 끝낼 수 있다. [추가 검사](cube-readback.patch)는
원본 소스의 임시 복사본에서만 0도와 180도에 `glReadPixels`를 호출한다.
배경과 중앙의 RGB를 셰이더로 계산한 값과 비교한다. RGB565 한 단계의
양자화 오차를 허용하고 알파는 255를 요구한다. 이 검사는 위 36건과 별도로 집계한다.

Yocto의 `opengl-demos` 빌드 디렉터리와 호스트 AArch64 교차 컴파일러를 사용한다.
프로젝트 루트에서 다음 명령으로 보조 실행 파일을 만든다.

```bash
out=build/qbox-apollo-qvp/tmex-readback
mkdir -p "$out"
app=opengl-cube-demo.c
src=sw-ref-stack/components/primary_compute/linux/user_space/mali-gpu/opengl/opengl-rendering-test
patch -s -o "$out/$app" "$src/$app" <qa-tests/tools/tmex/cube-readback.patch
sysroot=build/tmp/work/cortexa720-poky-linux/opengl-demos/1.0/recipe-sysroot
aarch64-linux-gnu-gcc --sysroot="$sysroot" -Os -s -o "$out/check" "$out/$app" -lEGL -lGLESv2 -lm
```

`check`를 Panthor 이미지의 게스트에 복사한 뒤 `./check`를 실행한다.
두 위치의 출력 네 줄과 프로그램 종료 코드 0을 확인한다. QBox에서
`RUN_IDVS2`와 `RUN_FRAGMENT2 800x600`도 확인한다. 이 실행은 원본 데모보다 오래 걸린다.
