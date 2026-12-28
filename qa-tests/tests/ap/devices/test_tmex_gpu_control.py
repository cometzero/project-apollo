# SPDX-License-Identifier: MIT
"""Check TMEx resource management on the four-core QVP Product image."""

import json
from pathlib import Path
import re

import pytest

from test_automation.checks.profiles import run_ap_command
from test_automation.checks.tmex_cfg4 import check_gpu_errors as _check_gpu_errors


pytestmark = [
    pytest.mark.domain("ap"),
    pytest.mark.category("devices"),
    pytest.mark.image("product-only"),
]

GPU_CONTROL_ENV = "QBOX_APOLLO_GPU_CONTROL"
SERVICE = "panthor-control.service"
MODULES = ("panthor_system", "panthor_arbitration")


def _enabled(platform, driver):
    if platform.target != "qbox":
        pytest.skip("TMEx AM control qualification is QVP-only")
    env = json.loads(driver.qboxconf.read_text()).get("env", {})
    assert isinstance(env, dict), "qboxconf env must be an object"
    value = env.get(GPU_CONTROL_ENV, "0")
    assert value in ("0", "1"), (GPU_CONTROL_ENV, value)
    return value == "1"


def _native(driver):
    images = json.loads(driver.qboxconf.read_text())["images"]
    return Path(images.get("ap_dtb") or images["dtb"]).name == "apollo-qvp-panthor.dtb"


def test_cfg2_has_no_tmex_gpu_control(platform_base_obj, platform_driver):
    """The default QVP product must retain its Cfg2 no-GPU surface."""
    if _enabled(platform_base_obj, platform_driver):
        pytest.skip("QBox deployment explicitly enables TMEx GPU control")

    output = run_ap_command(
        platform_base_obj,
        "set -eu; "
        "test ! -e /sys/module/panthor_system; "
        "test ! -e /sys/module/panthor_arbitration; "
        "test ! -e /usr/bin/tmex-compute; "
        "test ! -d /sys/firmware/devicetree/base/gpu@650900000; "
        "test ! -d /sys/firmware/devicetree/base/compute@650900000; "
        f"test ! -f /usr/lib/systemd/system/{SERVICE}; "
        "test ! -d /sys/firmware/devicetree/base/panthor-system@650800000; "
        "test ! -d /sys/firmware/devicetree/base/panthor-arbitration@650840000; "
        "printf '__APOLLO_CFG2_NO_TMEX_CONTROL__\\n'",
    )
    assert "__APOLLO_CFG2_NO_TMEX_CONTROL__" in output, output


def test_tmex_am_control_release_reassign(platform_base_obj, platform_driver, record_property):
    """Exercise AM allocation release, invalid-mask rejection, and restoration."""
    if not _enabled(platform_base_obj, platform_driver) or _native(platform_driver):
        pytest.skip("Release/reassign requires the AM control image with no DRM clients")

    modules = " ".join(MODULES)
    output = run_ap_command(
        platform_base_obj,
        rf'''set -eu
        for module in {modules}; do
            grep -q "^$module " /proc/modules
            test -d "/sys/module/$module"
        done
        test ! -d /sys/module/panthor
        systemctl is-active --quiet {SERVICE}
        systemctl is-enabled --quiet {SERVICE}

        system_device=/sys/bus/platform/devices/650800000.panthor-system
        arbiter_device=/sys/bus/platform/devices/650840000.panthor-arbitration
        test "$(basename "$(readlink -f "$system_device/driver")")" = panthor_system
        test "$(basename "$(readlink -f "$arbiter_device/driver")")" = panthor-arbitration
        grep -E 'panthor-system|650800000|panthor-partition-control-irq' /proc/interrupts''',
    )
    assert "650800000" in output and "panthor-partition-control-irq" in output, output
    output = run_ap_command(
        platform_base_obj,
        rf'''set -eu
        # PC0 is SPI 558, GIC INTID 590 after the four CPU counters.
        irq_count() {{
            awk '/panthor-partition-control-irq/ && $7 == 590 {{print $2+$3+$4+$5}}' /proc/interrupts
        }}
        before=$(irq_count)
        partition=$(find /sys/bus/platform/devices /sys/devices/platform -maxdepth 8 -type d \
            \( -path '*/arbiter.*/partitions/partition.0' -o \
               -path '*/gpu-resource-group*/arbiter/partitions/partition.0' \) \
            2>/dev/null | head -n 1)
        test -n "$partition"
        arbiter=${{partition%/partitions/partition.0}}
        test "$arbiter" != "$partition"
        mask_value() {{ printf '%u\n' "$(( $1 ))"; }}
        assigned_slices() {{ mask_value "$(cat "$partition/assigned_slices")"; }}
        assigned_windows() {{ mask_value "$(cat "$partition/assigned_access_windows")"; }}
        slices=$(mask_value "$(cat "$arbiter/slices_mask")")
        windows=$(mask_value "$(cat "$arbiter/access_windows_mask")")
        test "$(assigned_slices)" -eq "$slices"
        test "$(assigned_windows)" -eq "$windows"
        test "$slices" -eq 15
        test "$windows" -eq 65535

        restore() {{
            status=$?
            # Restore in hardware-safe order: create the partition first,
            # then attach its access windows.  The service is not restarted.
            printf '%s\n' "$slices" > "$partition/assigned_slices" || status=1
            printf '%s\n' "$windows" > "$partition/assigned_access_windows" || status=1
            test "$(assigned_slices)" -eq "$slices" || status=1
            test "$(assigned_windows)" -eq "$windows" || status=1
            printf '__APOLLO_TMEX_AM_RESTORED__ slices=%s windows=%s\n' "$slices" "$windows"
            exit "$status"
        }}
        trap restore EXIT

        # Release windows before slices. Restore slices before windows.
        printf '%s\n' 0 > "$partition/assigned_access_windows"
        test "$(assigned_windows)" -eq 0
        printf '%s\n' 0 > "$partition/assigned_slices"
        test "$(assigned_slices)" -eq 0
        printf '%s\n' "$slices" > "$partition/assigned_slices"
        test "$(assigned_slices)" -eq "$slices"
        printf '%s\n' "$windows" > "$partition/assigned_access_windows"
        test "$(assigned_windows)" -eq "$windows"

        for bad in invalid 0x5 0x10; do
            if printf '%s\n' "$bad" > "$partition/assigned_slices"; then exit 1; fi
            test "$(assigned_slices)" -eq "$slices"
        done
        if printf '%s\n' 0x10000 > "$partition/assigned_access_windows"; then exit 1; fi
        test "$(assigned_windows)" -eq "$windows"
        after=$(irq_count)
        printf '__APOLLO_TMEX_AM_CONTROL__ slices=%s windows=%s irq=%s->%s\n' \
            "$slices" "$windows" "$before" "$after"
        test "$after" -gt "$before"''',
        timeout=300,
    )
    result = re.search(r"__APOLLO_TMEX_AM_CONTROL__ slices=15 windows=65535 irq=(\d+)->(\d+)", output)
    assert result and int(result[2]) > int(result[1]), output
    assert "__APOLLO_TMEX_AM_RESTORED__ slices=15 windows=65535" in output, output
    record_property("tmex_pc0_irq", f"{result[1]}->{result[2]}")


@pytest.mark.parametrize("args, expected", [
    ("", "50, 60, 114, 140"),
    ("-1,2,3,4,5,6,7,8 1,2,3,4,5,6,7,8", "48, 56, 114, 140"),
], ids=["reference", "signed"])
def test_tmex_compute(platform_base_obj, platform_driver, args, expected, record_property):
    """Submit v15 binaries over AW0 and verify stream and DMA faults plus three completions."""
    if not _enabled(platform_base_obj, platform_driver) or _native(platform_driver):
        pytest.skip("TMEx diagnostic compute requires the UIO image")
    output = run_ap_command(
        platform_base_obj,
        f"""set -eu
        systemctl is-active --quiet {SERVICE}
        test -d /sys/bus/platform/devices/650900000.compute
        tmex-compute {args}
        grep tmex-csf /proc/interrupts""",
        timeout=300,
    )
    events = re.findall(r"AW0 irq=(\d+) status=(\d+)", output)
    assert [status for _, status in events] == ["2", "16", "1", "1", "1"], output
    assert "TMEx DMA fault=0x3cb va=0x1000" in output, output
    irqs = [int(number) for number, _ in events]
    assert irqs == list(range(irqs[0], irqs[0] + 5)), output
    assert re.search(r"\b591\b.*tmex-csf", output), output
    assert f"PASS TMEx hello=1234 array=256 matrix=[{expected}]" in output, output
    record_property("tmex_aw0_irq", f"{irqs[0]}->{irqs[-1]}")
    record_property("tmex_matrix", expected)


def test_tmex_native_panthor(platform_base_obj, platform_driver, record_property):
    """Run the Arm demos on the Panthor render node with Rusticl."""
    if not _enabled(platform_base_obj, platform_driver) or not _native(platform_driver):
        pytest.skip("Native OpenCL requires apollo-qvp-panthor.dtb")
    output = run_ap_command(
        platform_base_obj,
        """set -eu
        dmesg | grep -iE 'panthor|650900000|csffw' || :
        journalctl --no-pager -u panthor-init.service -n 12 || :
        grep -iE 'panthor|650900000' /proc/interrupts || :
        ls -l /dev/dri /usr/bin/opencl-* /lib/firmware/arm/mali/*/mali_csffw.bin || :
        export RUSTICL_ENABLE=panthor
        . /etc/profile.d/opencl_rusticl_config.sh
        test -c /dev/dri/renderD128
        test "$(basename "$(readlink -f /sys/class/drm/renderD128/device/driver)")" = panthor
        irq_count() {
            awk '/panthor-aw-irq/ && $7 == 591 {print $2+$3+$4+$5}' /proc/interrupts
        }
        before=$(irq_count)
        rc=0
        opencl-helloworld || rc=$?
        opencl-simple-example || rc=$?
        opencl-matrix-multiply -row_a 2 -row_b 4 -col_a 4 -col_b 2 -mat_a 1,2,3,4,5,6,7,8 -mat_b 1,2,3,4,5,6,7,8 || rc=$?
        opencl-matrix-multiply -row_a 2 -row_b 4 -col_a 4 -col_b 2 -mat_a -1,2,3,4,5,6,7,8 -mat_b 1,2,3,4,5,6,7,8 || rc=$?
        echo "__APOLLO_PANTHOR_IRQ__ $before->$(irq_count)"
        test "$rc" -eq 0
        """,
        timeout=1500,
    )
    assert re.search(r"Selected Device\s*:\s*.*TMEx", output, re.I), output
    assert re.search(r"Device Type\s*:\s*GPU\b", output), output
    assert re.search(r"Kernel result: 1234\b", output), output
    assert "All results validated successfully!" in output, output
    assert re.search(r"Result matrix C \(2x2\):\s+50\.0+\s+60\.0+\s+114\.0+\s+140\.0+", output), output
    assert re.search(r"Result matrix C \(2x2\):\s+48\.0+\s+56\.0+\s+114\.0+\s+140\.0+", output), output
    irq = re.search(r"__APOLLO_PANTHOR_IRQ__ (\d+)->(\d+)", output)
    assert irq and int(irq[2]) > int(irq[1]), output
    record_property("tmex_panthor_irq", f"{irq[1]}->{irq[2]}")


@pytest.mark.parametrize("command,expected", [
    pytest.param("panthor-streams --instruction",
                 "errors=0 interleaved=1 PASS", id="instruction"),
    pytest.param("panthor-streams --instruction --cross-group",
                 "outputs=120401 errors=0 interleaved=1 PASS", id="instruction-cross-group"),
    *(pytest.param(f"panthor-streams --{mode}", "outputs=540674 errors=0 interleaved=1 PASS",
                   id=mode) for mode in ("compete", "cross-group")),
    pytest.param("panthor-heap --preallocated",
                 "PASS Panthor tiler preallocation and reuse", id="heap-preallocated"),
    pytest.param("panthor-heap",
                 "PASS Panthor tiler growth and reuse", id="heap-growth"),
    pytest.param("panthor-heap --multi",
                 "PASS Panthor tiler multi-chunk growth and reuse", id="heap-multiple-chunks"),
    *(pytest.param(f"panthor-heap --{mode}",
                   f"PASS Panthor tiler {mode} rendering", id=f"heap-{mode}")
      for mode in ("incremental", "split", "fan")),
    *(pytest.param(f"msaa-readback --samples={n}",
                   f"MSAA PASS samples={n} pixels=256 passes=3 depth=0", id=f"msaa-{n}x")
      for n in (2, 4, 8, 16)),
    *(pytest.param(f"msaa-colors all {slot} {mask}",
                   f"MSAA COLORS PASS tests=12 slot={slot} rbo={mask}", id=f"msaa-colors-{slot}-{mask}")
      for slot, mask in ((0, 0), (3, 0), (7, 1), (7, 2), (7, 3))),
    *(pytest.param(f"msaa-readback --depth={depth}",
                   f"MSAA PASS samples=4 pixels=256 passes=3 depth={depth}", id=f"msaa-d{depth}")
      for depth in (16, 24, 32)),
    *(pytest.param(f"msaa-readback {args} --samples={n}" + (" --retain" if retain else ""),
                   f"MSAA PASS samples={n} pixels=256 passes=3 depth={depth} sample_id=0 alpha=0 blit=1 "
                   "stencil=8" + (" retain=1" if retain else ""),
                   id=f"msaa-d{depth}s8-{n}x" + ("-retain" if retain else ""))
      for args, depth in (("--stencil", 24), ("--stencil --depth=32", 32), ("--stencil-only", 0))
      for n, retain in ((4, False), (4, True), (1, True))),
    *(pytest.param(f"msaa-readback --blit --depth={depth} --reload",
                   f"MSAA PASS samples=4 pixels=256 passes=3 depth={depth} sample_id=0 alpha=0 blit=1 reload=1",
                   id=f"msaa-reload-d{depth}")
      for depth in (16, 24, 32)),
    pytest.param("msaa-readback --alpha",
                 "MSAA PASS samples=4 pixels=256 passes=3 depth=0 sample_id=0 alpha=1", id="msaa-alpha"),
    pytest.param("msaa-readback --sample-id",
                 "MSAA PASS samples=4 pixels=256 passes=3 depth=0 sample_id=1", id="msaa-sample-id"),
    *(pytest.param(f"msaa-readback --samples={n} --blit",
                   f"MSAA PASS samples={n} pixels=256 passes=3 depth=0 sample_id=0 alpha=0 blit=1",
                   id=f"msaa-blit-{n}x")
      for n in (2, 4, 8, 16)),
    pytest.param("afbc-readback",
                 "AFBC PASS pixels=16384 format=AB24 tiled=0", id="afbc"),
    pytest.param("afbc-readback --tiled",
                 "AFBC PASS pixels=16384 format=AB24 tiled=1", id="afbc-tiled"),
    pytest.param("afbc-readback --rgb565",
                 "AFBC PASS pixels=16384 format=RG16 tiled=0", id="afbc-rgb565"),
    pytest.param("afbc-readback --rgb565 --tiled",
                 "AFBC PASS pixels=16384 format=RG16 tiled=1", id="afbc-rgb565-tiled"),
    pytest.param("afbc-readback --gradient",
                 "AFBC PASS pixels=16384 format=AB24 tiled=0", id="afbc-gradient"),
    pytest.param("afbc-readback --gradient --tiled",
                 "AFBC PASS pixels=16384 format=AB24 tiled=1", id="afbc-gradient-tiled"),
])
def test_tmex_execution(platform_base_obj, platform_driver, command, expected, record_property):
    """Validate observable queue progress and readbacks using the native Panthor device."""
    if not _enabled(platform_base_obj, platform_driver) or not _native(platform_driver):
        pytest.skip("TMEx execution tests require native Panthor")
    manifest = platform_driver.qboxconf.with_suffix(".manifest")
    if not manifest.is_file() or not re.search(r"(?m)^tmex-qa ", manifest.read_text()):
        pytest.skip("Build the Apollo Panthor CTS image with tmex-qa")
    output = run_ap_command(
        platform_base_obj,
        f"""set -eu
        test "$(basename "$(readlink -f /sys/class/drm/renderD128/device/driver)")" = panthor
        grep panthor-aw-irq /proc/interrupts
        {command}
        grep panthor-aw-irq /proc/interrupts""",
        timeout=1500,
    )
    _check_gpu_errors(output)
    assert expected in output, output
    if command.endswith("--cross-group"):
        assert re.search(r"peer group=\d+ state=0 fatal=0 fault=0\b", output), output
    if command.startswith("panthor-streams --instruction"):
        sample = re.search(
            r"INSTRUCTION workgroups=1 lanes=16 lane=(\d+) .*"
            r"CS1_saw=\((0x[0-9a-f]+),0xffffffff\) final=\(\2,(0x[0-9a-f]+)\)", output)
        assert sample, output
        lane, first, last = (int(x, 0) for x in sample.groups())
        assert lane < 16 and first == 16 + lane and last == 6500 * 16 + lane, output
    elif command.startswith("panthor-streams"):
        assert "CS1_saw=(0x1,0xffffffff) final=(0x1,0x80000)" in output, output
    elif command.startswith("msaa"):
        assert "MSAA renderer=Mali-TMEx" in output, output
        if command.startswith("msaa-colors"):
            assert re.findall(r"END (\w+) bad=0 pixels=256\b", output) == [
                "r8", "rg8", "rgba8", "srgb", "rgba4", "rgb5a1", "rgb11f", "rg16f", "r16f",
                "rgb8", "rgb10a2", "rgb565",
            ], output
        if "--stencil" in command:
            assert "MSAA stencil=8" in output, output
            edge, inverse = ("0", "255") if "--samples=1" in command else ("128", "128")
            assert re.findall(r"MSAA (\S+) interior=(\d+) edge=(\d+) exterior=(\d+)", output) == [
                ("front-write", "255", edge, "0"), ("back-select", "255", edge, "0"),
                ("front-select", "0", inverse, "255"),
            ], output
    elif command.startswith("afbc"):
        assert "AFBC renderer=Mali-TMEx" in output, output
        block = re.search(r"AFBC block0=[0-9a-f]{8} ([0-9a-f]{8}) (?:[0-9a-f]{8} ){2}block1=", output)
        assert block, output
        if "--gradient" in command:
            length = int(block[1], 16) & 63
            assert length > 1 and re.findall(r"AFBC gradient bytes=(\d+)", output) == [str(length)], output
    else:
        assert re.findall(r"pass=(\d+) resident=", output) == ["1", "2"], output
        if command.endswith(("--incremental", "--split", "--fan")):
            assert "initial=1 max=1" in output, output
            saved = ("2", "3072") if command.endswith("--incremental") else ("3", "12312")
            assert re.findall(r"OOM counter=(\d+) saved-SR33=(\d+)", output) == [saved, saved], output
    counts = [sum(map(int, row)) for row in re.findall(
        r"\d+:\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+GICv3\s+591\b.*panthor-aw-irq", output)]
    assert len(counts) == 2 and counts[1] > counts[0], output
    record_property("tmex_irq", f"{counts[0]}->{counts[1]}")
    record_property("tmex_execution", expected)


# Keep Khronos case names unchanged so the CTS JSON can be checked exactly.
CTS_CASES = {
    "api": ("get_platform_ids", "get_platform_info", "negative_get_platform_ids",
            "negative_get_platform_info", "platform_extensions", "create_context_from_type",
            "retain_queue_single", "retain_queue_multiple", "retain_mem_object_single",
            "retain_mem_object_multiple", "min_max_address_bits", "min_max_compute_units",
            "min_max_parameter_size", "min_max_constant_args", "min_max_constant_buffer_size",
            "min_max_thread_dimensions", "min_max_work_items_sizes", "min_max_work_group_size"),
    "api-write-images": ("min_max_write_image_args",),
    "api-kernel-args": ("kernel_arg_changes",),
    "api-priority": ("queue_hint",),
    "api-workgroup-3d": ("work_group_suggested_local_size_3D",),
    "profiling": ("profiling_timebase", "execute_multipass", "read_image_float"),
    "device_timer": ("device_and_host_timers", "timer_resolution_queries"),
    "multiple_device_context": ("context_two_contexts_same_device",
                                "context_three_contexts_same_device",
                                "context_four_contexts_same_device"),
    "images-info": ("2D",),
    "images-methods-3d": ("3D",),
    "images-clamp-r": ("1D",),
    "images-clamp-rg": ("1D",),
    "buffers": ("array_info_size", "buffer_copy", "buffer_partial_copy"),
    "basic": ("fpmath", "intmath_int", "intmath_int2", "intmath_int4",
              "intmath_long", "intmath_long2", "intmath_long4", "if", "loop", "pointer_cast"),
    "basic-workgroup": ("barrier", "local_arg_def", "local_kernel_def"),
    "basic-images": ("readimage", "writeimage"),
    "basic-multi-read": ("mri_one", "mri_multiple", "image_r8"),
    "basic-constant": ("constant",),
    "basic-multipass": ("image_multipass_integer_coord", "image_multipass_float_coord"),
    "basic-scope": ("local_kernel_scope", "get_global_offset"),
    "basic-images-ext": ("readimage_int16", "readimage_fp32", "readimage3d",
                         "readimage3d_int16", "readimage3d_fp32", "writeimage_int16", "writeimage_fp32"),
    "atomics": ("atomic_add_index", "atomic_and", "atomic_or", "atomic_xor"),
    "basic-vectors": ("hiloeo",),
    "basic-dimensions": ("imagedim_pow2",),
    "relationals-reductions": ("relational_any", "relational_all"),
    "half-loads": ("vload_half", "vloada_half", "roundTrip"),
    "half-stores-reduced": ("vstore_half", "vstore_half_rte", "vstore_half_rtz",
                            "vstore_half_rtp", "vstore_half_rtn"),
    "half-aligned-stores-reduced": ("vstorea_half", "vstorea_half_rte", "vstorea_half_rtz",
                                    "vstorea_half_rtp", "vstorea_half_rtn"),
    "spirv_new-half-short": tuple(f"decorate_fp_rounding_mode_{mode}_half_short"
                                  for mode in ("rte", "rtz", "rtp", "rtn")),
}


def _large_dispatch(command):
    # Large dispatches on the interpreter can exceed the 60 s FVP budget.
    return f"""(
        knob=/sys/kernel/debug/dri/0/job_timeout_ms
        if [ -w "$knob" ]; then
            old=$(cat "$knob")
            if [ "$old" -lt 300000 ]; then
                trap 'echo "$old" >"$knob"' EXIT
                echo 300000 >"$knob"
            fi
            test "$(cat "$knob")" -ge 300000
        fi
        {command}
    )"""


def _check_cts(output, names, record_property):
    _check_gpu_errors(output)
    assert re.search(r"Compute Device Name = Mali-TMEx", output, re.I), output
    match = re.search(r"(?ms)^__CTS_BEGIN__ (\d+)\s*\n(.*?)^__CTS_END__\s*$", output)
    assert match, output
    results = json.loads(match[2])["results"]
    assert set(results) == set(names), results
    for name, status in results.items():
        record_property(f"cts_{name}", status)
    assert match[1] == "0" and all(value == "pass" for value in results.values()), output


def _check_cts_csv(output, expected, record_property):
    _check_gpu_errors(output)
    # The upstream runner can exit zero even after a failing command.
    assert re.search(r"Device #0: Mali-TMEx", output, re.I), output
    # Capture each command even if the final aggregate message is wrong.
    rows = re.findall(r"\) +(PASSED|FAILED) +([^\r\n]+?) *: *"
                      r"\( *\d+s, test +(\d+)/(\d+)\)", output)
    for status, name, index, _ in rows:
        record_property(f"cts_csv_{index}", f"{name} {status}")
    assert [(int(i), int(n)) for _, _, i, n in rows] == [
        (i, expected) for i in range(1, expected + 1)
    ], output
    assert all(status == "PASSED" for status, *_ in rows), output
    assert ">> TEST on CL_DEVICE_TYPE_GPU PASSED" in output, output
    assert f"Testing complete.  0 failures for {expected} tests." in output, output


@pytest.mark.parametrize("case", [
    "KHR-GLES2.shaders.negative.initialize",
    "KHR-GLES31.core.texture_storage_multisample.APIGLGetActiveUniform.multisample_texture_samplers",
    "KHR-GLES3.framebuffer_blit.multisampled_to_singlesampled_blit_color_config_test",
    "dEQP-VK.info.device",
    "dEQP-VK.compute.pipeline.basic.copy_ssbo_multiple_groups",
])
def test_tmex_graphics_cts(platform_base_obj, platform_driver, case, record_property):
    """Run individual mustpass cases and verify the QPA result on the selected GPU."""
    if not _enabled(platform_base_obj, platform_driver) or not _native(platform_driver):
        pytest.skip("Graphics CTS requires native Panthor")
    vulkan = case.startswith("dEQP-VK.")
    package = "vulkan-cts" if vulkan else "opengl-es-cts"
    manifest = platform_driver.qboxconf.with_suffix(".manifest")
    if not manifest.is_file() or not re.search(rf"(?m)^{package} ", manifest.read_text()):
        pytest.skip(f"Build the Apollo Khronos image with {package}")
    if vulkan:
        setup = "export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/panfrost_icd.json\nvulkan-helloworld"
        binary, marker = "./deqp-vk", "Vulkan TMEx GPU detected!"
    else:
        setup = "export EGL_PLATFORM=surfaceless\nopengl-api-test"
        binary = "./glcts --deqp-surface-type=pbuffer --deqp-surface-width=128 --deqp-surface-height=128"
        marker = "TMEx GPU Renderer: Mali-TMEx"
    output = run_ap_command(
        platform_base_obj,
        f"""set -eu
        test "$(basename "$(readlink -f /sys/class/drm/renderD128/device/driver)")" = panthor
        {setup}
        cd /usr/lib/{package}
        qpa=$(mktemp)
        trap 'rm -- "$qpa"' EXIT
        {binary} --deqp-case={case} --deqp-log-filename="$qpa" || {{
            rc=$?
            tail -c 2048 "$qpa"
            exit "$rc"
        }}
        grep -E '^#(begin|end|terminate)(TestCaseResult|Session)|<Result StatusCode=' "$qpa"
        """,
        timeout=10800 if ".framebuffer_blit." in case else 1800,
    )
    _check_gpu_errors(output)
    assert marker in output, output
    assert [line for line in output.splitlines() if line.startswith(("#begin", "#end", "#terminate"))] == [
        "#beginSession", f"#beginTestCaseResult {case}", "#endTestCaseResult", "#endSession",
    ], output
    assert re.findall(r'<Result StatusCode="([^"]+)"', output) == ["Pass"], output
    record_property("tmex_graphics_cts", case)


@pytest.mark.parametrize("suite", [*CTS_CASES, "gl", "csv"])
def test_tmex_opencl_cts(platform_base_obj, platform_driver, suite, record_property, pytestconfig):
    """Check native GPU results and exercise the unmodified Khronos CSV runner."""
    if not _enabled(platform_base_obj, platform_driver) or not _native(platform_driver):
        pytest.skip("OpenCL CTS requires native Panthor")
    manifest = platform_driver.qboxconf.with_suffix(".manifest")
    if not manifest.is_file() or not re.search(r"(?m)^opencl-cts ", manifest.read_text()):
        pytest.skip("Build the apollo-qvp-panthor-cts profile to run Khronos CTS")
    setup = """set -eu
        test -c /dev/dri/renderD128
        test "$(basename "$(readlink -f /sys/class/drm/renderD128/device/driver)")" = panthor
        export RUSTICL_ENABLE=panthor
        . /etc/profile.d/opencl_rusticl_config.sh
        cd /usr/bin/opencl_test_conformance
        """
    if suite == "gl":
        # The stock test exits zero when no GPU exposes cl_khr_gl_sharing.
        output = run_ap_command(
            platform_base_obj, setup + "clinfo -l\ngl/test_gl CL_DEVICE_TYPE_GPU", timeout=1800,
        )
        _check_gpu_errors(output)
        assert re.search(r"Device #0: Mali-TMEx", output, re.I), output
        if "Test not run because GL-CL interop is not supported" in output:
            record_property("cts_gl_sharing", "unsupported")
            pytest.skip("Khronos gl/test_gl reports no GPU CL/GL interop")
        assert "PASSED" in output and "FAILED" not in output, output
        record_property("cts_gl_sharing", "pass")
        return
    if suite == "csv":
        full = pytestconfig.getoption("--opencl-cts-full")
        command = "python3 -u run_conformance.py opencl_conformance_tests_full.csv CL_DEVICE_TYPE_GPU log=/tmp/"
        if full:
            command = _large_dispatch("test -x gl/test_gl\nstdbuf -oL -eL " + command)
        else:
            command += " 'Compute Info'"
        output = run_ap_command(
            platform_base_obj,
            setup + "clinfo -l\n" + command,
            timeout=86400 if full else 1800,
        )
        record_property("cts_csv_selection", "full" if full else "Compute Info")
        # 2025.04.14 has 65 commands, three of which are CPU-only.
        _check_cts_csv(output, 62 if full else 1, record_property)
        return
    names = CTS_CASES[suite]
    program = suite.partition("-")[0]
    reduced_half = suite in ("half-stores-reduced", "half-aligned-stores-reduced")
    # hiloeo builds hundreds of kernels. Bound the input for this regression only.
    elements = "256" if suite == "basic-vectors" else ""
    record_property("cts_elements", elements or "default")
    executable = f"{program}/test_{program}"
    if program == "multiple_device_context":
        executable = "multiple_device_context/test_multiples"
    elif program == "spirv_new":
        executable += " --spirv-binaries-path spirv_new/spirv_bin"
    elif reduced_half:
        # The full CSV keeps the original 32-bit sweep.
        executable += " -w '-[4096]'"
    elif suite == "images-info":
        executable = "images/clGetInfo/test_cl_get_info CL_UNORM_INT8"
    elif suite == "images-methods-3d":
        executable = "images/kernel_image_methods/test_kernel_image_methods CL_UNORM_INT8"
    elif program == "images":
        fmt = {"images-clamp-r": "CL_R CL_SIGNED_INT8", "images-clamp-rg": "CL_RG CL_SIGNED_INT32"}
        executable = ("images/kernel_read_write/test_image_streams CL_FILTER_NEAREST "
                      f"CL_ADDRESS_CLAMP UNNORMALIZED read {fmt[suite]}")
    command = f"{executable} {' '.join(names)} CL_DEVICE_TYPE_GPU {elements}"
    if suite == "basic-dimensions" or reduced_half:
        command = _large_dispatch(command)
    output = run_ap_command(
        platform_base_obj,
        setup + f"""result=$(mktemp)
        trap 'rm -f "$result"' EXIT
        export CL_CONFORMANCE_RESULTS_FILENAME="$result"
        rc=0
        {command} || rc=$?
        echo "__CTS_BEGIN__ $rc"
        cat "$result"
        echo __CTS_END__""",
        timeout=3600 if suite in ("basic-vectors", "basic-dimensions") else 1800,
    )
    if reduced_half:
        assert "Wimpy Reduction Factor: 4096 " in output, output
        record_property("cts_wimpy_reduction_factor", 4096)
    _check_cts(output, names, record_property)
    if program == "images":
        count = 2 if suite.startswith("images-clamp-") else 21
        assert f"PASSED {count} of {count} sub-tests." in output, output
