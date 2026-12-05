# Cfg4 TMEx GPU와 Linux Panthor

OpenCL, OpenGL ES, Vulkan 데모가 TMEx GPU에 접근하려면 Linux가 GPU 자원을 할당하고 DRM 렌더 노드를 만들어야 한다. Cfg4에서는 `panthor-init.service`가 먼저 `panthor_system`과 `panthor_arbitration`을 로드한다. 이어서 arbiter가 보고한 slice와 access window 마스크를 파티션 0에 할당한 뒤 `panthor`를 로드한다. 순서는 게스트의 `dmesg`와 sysfs에서 확인할 수 있다. [v2.3 초기화 스크립트](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/v2.3/yocto/meta-arm-auto-solutions/recipes-kernel/linux/files/panthor-init)

릴리스 커널은 `CONFIG_DRM_PANTHOR=m`, `CONFIG_DRM_PANTHOR_VIRT=m`, `CONFIG_DRM_PANTHOR_FW_SCHED=y`를 요청한다. GPU에 설치하는 Command Stream Frontend(CSF) 펌웨어는 `arm-mali-gpu-for-linux`의 `8512a48e07dd`에서 가져온 `arch15.14/mali_csffw.bin`이다. Baremetal Cfg4에서 GPU SMMU 설정은 `BAREMETAL_PANTHOR_ENABLE_GPU_SMMU=0`이다. [커널 설정](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/v2.3/yocto/meta-arm-auto-solutions/recipes-kernel/linux/arm-auto-solutions-kmeta-extra/features/mali-gpu/mali-gpu-panthor.cfg) · [펌웨어 레시피](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/v2.3/yocto/meta-arm-auto-solutions/recipes-mali/mali-csf-fw/mali-csf-firmware.bb) · [Cfg4 머신 설정](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/arm-zena-css/-/blob/v2.3/yocto/meta-zena-css-bsp/conf/machine/include/fvp/fvp-rd-aspen-cfg4.inc)

## 게스트에서 확인하는 항목

**공식 시험 5/5 PASS.** JUnit의 실행 시간은 GPU 탐색 3.283초, 마스크 대조 17.977초, 장치 노드 2.827초, 커널 모듈 2.936초, debugfs 2.889초였다. [항목별 JUnit](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/results/junit.xml)

이번 4코어 빌드에서 생성한 Linux 6.18.24 RT의 `.config`에는 `CONFIG_DRM_PANTHOR=m`, `CONFIG_DRM_PANTHOR_VIRT=m`, `CONFIG_DRM_PANTHOR_FW_SCHED=y`가 모두 반영됐다. 같은 커널의 ISP는 `CONFIG_VIDEO_MALI_C720=y`다. [실제 커널 설정과 SHA-256](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/kernel-flags.json)

4코어 게스트의 부팅 UART에서 RG0에 slice 0~3과 access window 0~15가 배정됐고, 초기화 서비스가 파티션 0에 각각 `0xF`, `0xFFFF`를 설정했다. 드라이버는 GPU ID `0xf0e0c`, core clock `2000000000` Hz, CSF 인터페이스 `v2.2.0.0`와 펌웨어 커밋 `49d01358e9fd`를 읽었다. 이어 `panthor 1.8.0`이 DRM minor 0에 등록됐다. 같은 로그에는 `gpu-supply` regulator와 일부 clock의 DT 항목 부재, 보호 모드 펌웨어 항목을 건너뛰었다는 메시지도 있다. [GPU 자원 배정부터 DRM 등록까지의 AP UART](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/vision/run-20261203-032021-uyt2u3y4/logs/fvp_rd_aspen_20261203-032033/terminal_ns_uart0_5004.log)

| 공식 시험 | 4코어 게스트의 실행 결과 |
|---|---|
| `test_mali_gpu_probe` | `dmesg`에서 시스템 블록 `0x650800000`, arbiter `0x650840000`, GPU `0x650900000`의 초기화와 DRM 등록을 확인했다. GPU ID `0xf0e0c`, 코어 클럭 `2000000000` Hz, CSF 펌웨어 커밋 `49d01358e9fd`가 일치했다. |
| `test_panthor_partition_uses_reported_masks` | 파티션 0의 `assigned_slices`와 arbiter의 `slices_mask`는 모두 `0xF`, `assigned_access_windows`와 `access_windows_mask`는 모두 `0xFFFF`였다. |
| `test_mali_gpu_node_presence` | `ls -1 /dev/dri`가 `by-path`, `card0`, `renderD128`를 반환했다. |
| `test_panthor_kernel_modules_loaded` | `lsmod`의 모듈 크기 열에서 `panthor` 667,648, `panthor_arbitration` 110,592, `panthor_system` 32,768바이트를 확인했다. |
| `test_debugfs_list_all_entries` | `ls -l /sys/kernel/debug/dri/0`의 종료 코드는 0이고 대상은 `650900000.gpu`였다. 명령이 출력한 항목은 심볼릭 링크 한 개다. |

자원 마스크, 장치 노드, 모듈 목록, debugfs 결과는 공식 시험이 게스트에서 실행한 명령의 표준 출력과 종료 코드로 대조했다. [공식 시험 AP UART](../../../build/fvp-boot/zena-css-v2.3-cfg4-20261202-QNFX5G2A/automation/attempt-2/results/logs/fvp_rd_aspen_20261202-190050/terminal_ns_uart0_5004.log)

각 항목의 명령과 단언은 릴리스 pytest에 정의돼 있다. 실제 연산·렌더링 결과는 [OpenCL](opencl.md), [OpenGL ES](opengl-es.md), [Vulkan](vulkan.md)에 기록한다. 클럭 값은 드라이버가 모델에서 읽는 설정값이다. [v2.3 Panthor 시험 소스](https://gitlab.arm.com/automotive-and-industrial/arm-auto-solutions/sw-ref-stack/-/blob/v2.3/test_automation/tests/test_baremetal_demos/test_mali_gpu_panthor_kernel.py)
