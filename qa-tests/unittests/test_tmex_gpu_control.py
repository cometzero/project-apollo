# SPDX-License-Identifier: MIT
"""Check deployed TMEx selection and guest evidence."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from .test_runtime_cases import load_case


@pytest.fixture
def case():
    return load_case("ap/devices/test_tmex_gpu_control.py")


@pytest.mark.parametrize("value,expected", [(None, False), ("0", False), ("1", True),
                                             (True, None), ("yes", None)])
def test_control_selection(case, tmp_path, value, expected):
    path = tmp_path / "selected.qboxconf"
    env = {} if value is None else {case.GPU_CONTROL_ENV: value}
    path.write_text(json.dumps({"env": env}))
    args = SimpleNamespace(target="qbox"), SimpleNamespace(qboxconf=path)
    if expected is None:
        with pytest.raises(AssertionError):
            case._enabled(*args)
    else:
        assert case._enabled(*args) is expected


def test_control_skips_fvp(case):
    with pytest.raises(pytest.skip.Exception):
        case._enabled(SimpleNamespace(target="fvp"), None)


@pytest.mark.parametrize("irq,restored", [("1->2", True), ("1->1", True), ("1->2", False)])
def test_control_requires_fresh_irq_and_restoration(case, monkeypatch, irq, restored):
    monkeypatch.setattr(case, "_enabled", lambda *_: True)
    monkeypatch.setattr(case, "_native", lambda *_: False)
    output = f"__APOLLO_TMEX_AM_CONTROL__ slices=15 windows=65535 irq={irq}\n"
    if restored:
        output += "__APOLLO_TMEX_AM_RESTORED__ slices=15 windows=65535"
    replies = iter(["650800000.panthor-system panthor-partition-control-irq", output])
    monkeypatch.setattr(case, "run_ap_command", lambda *a, **kw: next(replies))
    properties = {}
    if irq == "1->1" or not restored:
        with pytest.raises(AssertionError):
            case.test_tmex_am_control_release_reassign(None, None, properties.__setitem__)
    else:
        case.test_tmex_am_control_release_reassign(None, None, properties.__setitem__)
        assert properties["tmex_pc0_irq"] == irq


@pytest.mark.parametrize("statuses", ["2 16 1 1 1", "2 1 1 1", "2 16 1", "2 16 1 4 1"])
def test_compute_needs_bad_stream_recovery_and_each_completion(case, monkeypatch, statuses):
    monkeypatch.setattr(case, "_enabled", lambda *_: True)
    monkeypatch.setattr(case, "_native", lambda *_: False)
    events = "".join(f"AW0 irq={n} status={s}\n" for n, s in enumerate(statuses.split(), 5))
    expected = "50, 60, 114, 140"
    output = events + f"TMEx DMA fault=0x3cb va=0x1000\nPASS TMEx hello=1234 array=256 matrix=[{expected}]\nGIC 591 Level tmex-csf"
    monkeypatch.setattr(case, "run_ap_command", lambda *a, **kw: output)
    props = {}
    if statuses != "2 16 1 1 1":
        with pytest.raises(AssertionError):
            case.test_tmex_compute(None, None, "", expected, props.__setitem__)
    else:
        case.test_tmex_compute(None, None, "", expected, props.__setitem__)
        assert props["tmex_aw0_irq"] == "5->9"


@pytest.mark.parametrize("name", ["Mali-TMEx", "llvmpipe"])
def test_native_requires_device_and_three_results(case, tmp_path, monkeypatch, name):
    path = tmp_path / "selected.qboxconf"
    path.write_text(json.dumps({"env": {case.GPU_CONTROL_ENV: "1"},
                                "images": {"dtb": "apollo-qvp-panthor.dtb"}}))
    args = SimpleNamespace(target="qbox"), SimpleNamespace(qboxconf=path)
    props = {}
    output = (f"Device Type : GPU\n__APOLLO_PANTHOR_IRQ__ 9->18\nSelected Device  : {name}\nKernel result: 1234\n"
              "All results validated successfully!\n"
              "Result matrix C (2x2):\n  48.0   56.0\n 114.0  140.0\n"
              "Result matrix C (2x2):\n  50.0   60.0\n 114.0  140.0\n")
    monkeypatch.setattr(case, "run_ap_command", lambda *a, **kw: output)
    if name == "Mali-TMEx":
        case.test_tmex_native_panthor(*args, props.__setitem__)
    else:
        with pytest.raises(AssertionError):
            case.test_tmex_native_panthor(*args, props.__setitem__)
    output = output.replace("9->18", "9->9")
    with pytest.raises(AssertionError):
        case.test_tmex_native_panthor(*args, props.__setitem__)
    output = output.replace("9->9", "9->18").replace("114.0", "115.0")
    with pytest.raises(AssertionError):
        case.test_tmex_native_panthor(*args, props.__setitem__)


@pytest.mark.parametrize("name, status, results", [
    ("Mali-TMEx MC4", 0, {"alpha": "pass", "beta": "pass"}),
    ("llvmpipe", 0, {"alpha": "pass", "beta": "pass"}),
    ("Mali-TMEx MC4", 0, {"alpha": "pass", "beta": "skip"}),
    ("Mali-TMEx MC4", 0, {"alpha": "pass"}),
    ("Mali-TMEx MC4", 0, {"alpha": "fail", "beta": "pass"}),
    ("Mali-TMEx MC4", 1, {"alpha": "pass", "beta": "pass"}),
])
def test_cts_requires_exact_cases_and_no_skips(case, name, status, results):
    output = (f"Device #0: Mali-TMEx MC4\r\nCompute Device Name = {name}\r\n__CTS_BEGIN__ {status}\r\n"
              f'{json.dumps({"results": results})}\r\n__CTS_END__\r\n')
    names = ("alpha", "beta")
    props = {}
    if name.startswith("Mali") and not status and results == dict.fromkeys(names, "pass"):
        case._check_cts(output, names, props.__setitem__)
        assert props == {"cts_alpha": "pass", "cts_beta": "pass"}
    else:
        with pytest.raises(AssertionError):
            case._check_cts(output, names, props.__setitem__)


@pytest.mark.parametrize("error", [
    "panthor 650900000.gpu: [drm] *ERROR* FW ping timeout, scheduling a reset",
    "panthor 650900000.gpu: [drm] GLB_FATAL_STATUS: Firmware hangs and watchdog timer expired",
    "panthor 650900000.gpu: [drm] job timeout: pid=580",
    "MESA: error: panfrost_batch_submit failed: 22",
])
def test_cts_rejects_pass_after_gpu_error(case, error):
    output = (f"Compute Device Name = Mali-TMEx MC4\n{error}\n__CTS_BEGIN__ 0\n"
              '{"results":{"vstore_half":"pass"}}\n__CTS_END__\n')
    props = {}
    with pytest.raises(AssertionError) as exc:
        case._check_cts(output, ("vstore_half",), props.__setitem__)
    assert error in str(exc.value)
    assert not props


def test_cts_csv_requires_complete_gpu_summary(case):
    result = ("Device #0: Mali-TMEx MC4\n"
              "(26-Dec 16:04:50)     PASSED Compute Info           : ( 23s, test   1/1)\n"
              ">> TEST on CL_DEVICE_TYPE_GPU PASSED\n"
              "Testing complete.  0 failures for 1 tests.")
    props = {}
    case._check_cts_csv(result, 1, props.__setitem__)
    assert props == {"cts_csv_1": "Compute Info PASSED"}
    for invalid in (result.replace("PASSED", "FAILED", 1), result.replace("0 failures", "1 failures"),
                    result.replace("1/1", "2/1"), result.replace("GPU PASSED", "GPU FAILED"),
                    result.replace("Mali-TMEx", "llvmpipe"),
                    "MESA: error: panfrost_batch_submit failed: 22\n" + result):
        with pytest.raises(AssertionError):
            case._check_cts_csv(invalid, 1, props.__setitem__)
    with pytest.raises(AssertionError):
        case._check_cts_csv(result, 62, props.__setitem__)


@pytest.mark.parametrize("suite, executable, count", [
    ("api-write-images", "api", "default"),
    ("api-kernel-args", "api", "default"),
    ("api-priority", "api", "default"),
    ("api-workgroup-3d", "api", "default"),
    ("profiling", "profiling", "default"),
    ("device_timer", "device_timer", "default"),
    ("multiple_device_context", "multiple_device_context/test_multiples", "default"),
    ("images-info", "images/clGetInfo/test_cl_get_info CL_UNORM_INT8", "default"),
    ("images-methods-3d", "images/kernel_image_methods/test_kernel_image_methods CL_UNORM_INT8", "default"),
    ("images-clamp-r", "images/kernel_read_write/test_image_streams CL_FILTER_NEAREST "
                       "CL_ADDRESS_CLAMP UNNORMALIZED read CL_R CL_SIGNED_INT8", "default"),
    ("images-clamp-rg", "images/kernel_read_write/test_image_streams CL_FILTER_NEAREST "
                        "CL_ADDRESS_CLAMP UNNORMALIZED read CL_RG CL_SIGNED_INT32", "default"),
    ("basic-workgroup", "basic", "default"),
    ("basic-images", "basic", "default"),
    ("basic-dimensions", "basic", "default"),
    ("relationals-reductions", "relationals", "default"),
    ("half-loads", "half", "default"),
    ("half-stores-reduced", "half/test_half -w '-[4096]'", "default"),
    ("half-aligned-stores-reduced", "half/test_half -w '-[4096]'", "default"),
    ("spirv_new-half-short", "spirv_new/test_spirv_new --spirv-binaries-path spirv_new/spirv_bin", "default"),
    ("basic-constant", "basic", "default"),
    ("basic-multipass", "basic", "default"),
    ("basic-scope", "basic", "default"),
    ("basic-multi-read", "basic", "default"),
    ("basic-images-ext", "basic", "default"),
    ("basic-vectors", "basic", "256"),
    ("atomics", "atomics", "default"),
])
def test_cts_compute_groups(case, monkeypatch, tmp_path, suite, executable, count):
    driver = SimpleNamespace(qboxconf=tmp_path / "qvp.qboxconf")
    driver.qboxconf.with_suffix(".manifest").write_text("opencl-cts target 2025.04.14\n")
    monkeypatch.setattr(case, "_enabled", lambda *_: True)
    monkeypatch.setattr(case, "_native", lambda *_: True)
    results = dict.fromkeys(case.CTS_CASES[suite], "pass")

    def run(_, command, timeout):
        assert ("job_timeout_ms" in command) == (suite == "basic-dimensions" or reduced_half)
        line = next(line.strip() for line in command.splitlines() if "/test_" in line)
        argv = line.split("||")[0].split()
        binary = executable.split() if "/" in executable else [f"{executable}/test_{executable}"]
        expected = [*binary, *results, "CL_DEVICE_TYPE_GPU"]
        assert argv == expected + ([] if count == "default" else [count])
        n = 21 if suite in ("images-info", "images-methods-3d") else 2
        return (reduction + f"Compute Device Name = Mali-TMEx MC4\nPASSED {n} of {n} sub-tests.\n__CTS_BEGIN__ 0\n"
                + json.dumps({"results": results}) + "\n__CTS_END__\n")

    monkeypatch.setattr(case, "run_ap_command", run)
    props = {}
    reduction = ""
    reduced_half = suite.endswith("-stores-reduced")
    if reduced_half:
        with pytest.raises(AssertionError):
            case.test_tmex_opencl_cts(None, driver, suite, props.__setitem__, None)
        reduction = "*** Wimpy Reduction Factor: 4096     ***\n"
    case.test_tmex_opencl_cts(None, driver, suite, props.__setitem__, None)
    if reduced_half:
        assert props.pop("cts_wimpy_reduction_factor") == 4096
    assert props == {"cts_elements": count, **{f"cts_{k}": "pass" for k in results}}


def test_gl_probe_zero_exit_without_extension_is_skipped(case, monkeypatch, tmp_path):
    driver = SimpleNamespace(qboxconf=tmp_path / "qvp.qboxconf")
    driver.qboxconf.with_suffix(".manifest").write_text("opencl-cts target 2025.04.14\n")
    monkeypatch.setattr(case, "_enabled", lambda *_: True)
    monkeypatch.setattr(case, "_native", lambda *_: True)
    output = ("Device #0: Mali-TMEx MC4\n"
              "Test not run because GL-CL interop is not supported for any devices of the requested type.")
    monkeypatch.setattr(case, "run_ap_command", lambda *args, **kwargs: output)
    props = {}
    with pytest.raises(pytest.skip.Exception):
        case.test_tmex_opencl_cts(None, driver, "gl", props.__setitem__, None)
    assert props == {"cts_gl_sharing": "unsupported"}


def test_full_csv_records_all_gpu_commands(case, monkeypatch, tmp_path):
    driver = SimpleNamespace(qboxconf=tmp_path / "qvp.qboxconf")
    driver.qboxconf.with_suffix(".manifest").write_text("opencl-cts target 2025.04.14\n")
    monkeypatch.setattr(case, "_enabled", lambda *_: True)
    monkeypatch.setattr(case, "_native", lambda *_: True)
    config = SimpleNamespace(getoption=lambda key: key == "--opencl-cts-full")

    def run(_, command, timeout):
        assert "test -x gl/test_gl" in command
        assert "opencl_conformance_tests_full.csv CL_DEVICE_TYPE_GPU" in command
        assert "'Compute Info'" not in command
        # Run the timeout/restore logic against a temporary debugfs stand-in.
        probe = tmp_path / "gl/test_gl"
        probe.parent.mkdir()
        probe.touch(mode=0o755)
        knob = tmp_path / "job_timeout_ms"
        script = command.split("clinfo -l\n")[1].replace("/sys/kernel/debug/dri/0/", "./")
        for initial, rc in ((60000, 0), (60000, 1), (400000, 0)):
            knob.write_text(str(initial))
            stub = f'stdbuf() {{ cat job_timeout_ms; return {rc}; }}\n'
            result = subprocess.run(["sh", "-eu", "-c", stub + script], cwd=tmp_path,
                                    capture_output=True, text=True)
            assert result.returncode == rc, result.stderr
            assert int(result.stdout) == max(initial, 300000)
            assert int(knob.read_text()) == initial
        rows = "".join(f"(26-Dec 16:04:50)     PASSED group {i}   : (  1s, test {i:3}/62)\n"
                       for i in range(1, 63))
        return ("Device #0: Mali-TMEx MC4\n" + rows + ">> TEST on CL_DEVICE_TYPE_GPU PASSED\n"
                "Testing complete.  0 failures for 62 tests.")

    monkeypatch.setattr(case, "run_ap_command", run)
    props = {}
    case.test_tmex_opencl_cts(None, driver, "csv", props.__setitem__, config)
    assert props["cts_csv_selection"] == "full"
    assert props["cts_csv_62"] == "group 62 PASSED"


@pytest.mark.parametrize("name,binary,marker", [
    ("KHR-GLES2.shaders.negative.initialize", "glcts", "TMEx GPU Renderer: Mali-TMEx MC4"),
    ("KHR-GLES3.framebuffer_blit.multisampled_to_singlesampled_blit_color_config_test",
     "glcts", "TMEx GPU Renderer: Mali-TMEx MC4"),
    ("dEQP-VK.info.device", "deqp-vk", "Vulkan TMEx GPU detected!"),
])
def test_graphics_cts_requires_a_complete_matching_case(case, monkeypatch, tmp_path, name, binary, marker):
    driver = SimpleNamespace(qboxconf=tmp_path / "qvp.qboxconf")
    driver.qboxconf.with_suffix(".manifest").write_text("opengl-es-cts target 1\nvulkan-cts target 1\n")
    monkeypatch.setattr(case, "_enabled", lambda *_: True)
    monkeypatch.setattr(case, "_native", lambda *_: True)
    good = (f"{marker}\n#beginSession\n#beginTestCaseResult {name}\n"
            '<Result StatusCode="Pass">Pass</Result>\n#endTestCaseResult\n#endSession\n')

    def run(_, command, timeout):
        assert binary in command and f"--deqp-case={name} " in command
        assert ("VK_DRIVER_FILES=" in command) == (binary == "deqp-vk")
        assert timeout == (10800 if ".framebuffer_blit." in name else 1800)
        return output

    monkeypatch.setattr(case, "run_ap_command", run)
    props = {}
    output = good
    case.test_tmex_graphics_cts(None, driver, name, props.__setitem__)
    assert props == {"tmex_graphics_cts": name}
    for output in (good.replace(name, "another"), good.replace(marker, "llvmpipe"),
                   good.replace("Pass", "NotSupported"), good.replace("#end", "#terminate"),
                   good.replace("#endSession", ""), good.replace("#beginSession", ""),
                   good + good, good + "panthor 650900000.gpu: [drm] FW ping timeout"):
        with pytest.raises(AssertionError):
            case.test_tmex_graphics_cts(None, driver, name, props.__setitem__)


@pytest.mark.parametrize("command,expected,evidence", [
    ("panthor-streams --instruction", "errors=0 interleaved=1 PASS",
     "INSTRUCTION workgroups=1 lanes=16 lane=3 OVERLAP CS1_saw=(0x13,0xffffffff) final=(0x13,0x19643)"),
    ("panthor-streams --instruction --cross-group", "outputs=120401 errors=0 interleaved=1 PASS",
     "peer group=2 state=0 fatal=0 fault=0\n"
     "INSTRUCTION workgroups=1 lanes=16 lane=3 OVERLAP CS1_saw=(0x13,0xffffffff) final=(0x13,0x19643)"),
    ("panthor-streams --cross-group", "outputs=540674 errors=0 interleaved=1 PASS",
     "peer group=2 state=0 fatal=0 fault=0\nOVERLAP CS1_saw=(0x1,0xffffffff) final=(0x1,0x80000)"),
    ("panthor-heap", "PASS Panthor tiler growth and reuse",
     "pass=1 resident=0x80000\npass=2 resident=0x90000"),
    ("panthor-heap --incremental", "PASS Panthor tiler incremental rendering",
     "initial=1 max=1\npass=1 resident=0x80000\nOOM counter=2 saved-SR33=3072\n"
     "pass=2 resident=0x80000\nOOM counter=2 saved-SR33=3072"),
    *((f"panthor-heap --{mode}", f"PASS Panthor tiler {mode} rendering",
       "initial=1 max=1\npass=1 resident=0x80000\nOOM counter=3 saved-SR33=12312\n"
       "pass=2 resident=0x80000\nOOM counter=3 saved-SR33=12312")
      for mode in ("split", "fan")),
    ("msaa-readback", "MSAA PASS samples=4 pixels=256 passes=3 depth=0", "MSAA renderer=Mali-TMEx MC4"),
    ("msaa-colors all 7 2", "MSAA COLORS PASS tests=12 slot=7 rbo=2",
     "MSAA renderer=Mali-TMEx MC4\n" + "".join(f"END {name} bad=0 pixels=256\n" for name in
        "r8 rg8 rgba8 srgb rgba4 rgb5a1 rgb11f rg16f r16f rgb8 rgb10a2 rgb565".split())),
    ("msaa-readback --stencil",
     "MSAA PASS samples=4 pixels=256 passes=3 depth=24 sample_id=0 alpha=0 blit=1 stencil=8",
     "MSAA renderer=Mali-TMEx MC4\nMSAA stencil=8\nMSAA front-write interior=255 edge=128 exterior=0\n"
     "MSAA back-select interior=255 edge=128 exterior=0\nMSAA front-select interior=0 edge=128 exterior=255"),
    ("msaa-readback --stencil --samples=1 --retain",
     "MSAA PASS samples=1 pixels=256 passes=3 depth=24 sample_id=0 alpha=0 blit=1 stencil=8 retain=1",
     "MSAA renderer=Mali-TMEx MC4\nMSAA stencil=8\nMSAA front-write interior=255 edge=0 exterior=0\n"
     "MSAA back-select interior=255 edge=0 exterior=0\nMSAA front-select interior=0 edge=255 exterior=255"),
    ("afbc-readback", "AFBC PASS pixels=16384 format=AB24 tiled=0",
     "AFBC renderer=Mali-TMEx MC4\nAFBC block0=00000400 41041041 10410410 04104104 block1=00000000"),
    ("afbc-readback --gradient", "AFBC PASS pixels=16384 format=AB24 tiled=0",
     "AFBC renderer=Mali-TMEx MC4\nAFBC block0=00000400 0618018e 00000000 18018600 block1=00000800\n"
     "AFBC gradient bytes=14"),
])
def test_execution_needs_device_results_and_irq(case, monkeypatch, tmp_path, command, expected, evidence):
    driver = SimpleNamespace(qboxconf=tmp_path / "qvp.qboxconf")
    driver.qboxconf.with_suffix(".manifest").write_text("tmex-qa apollo_qvp 1.0\n")
    monkeypatch.setattr(case, "_enabled", lambda *_: True)
    monkeypatch.setattr(case, "_native", lambda *_: True)
    irq = " 41: 9 0 0 0 GICv3 591 Level panthor-aw-irq, panthor-gpu"
    text = f"{irq}\n{evidence}\n{expected}\n{irq.replace('9 0', '9 1')}"
    props = {}
    monkeypatch.setattr(case, "run_ap_command", lambda *args, **kwargs: text)
    args = (None, driver, command, expected, props.__setitem__)
    case.test_tmex_execution(*args)
    assert props == {"tmex_irq": "9->10", "tmex_execution": expected}
    invalid_logs = [text.replace(evidence, ""), text.replace(expected, ""), text.replace("9 1", "9 0")]
    if command.startswith("panthor-streams --instruction"):
        invalid_logs += [text.replace("lane=3", "lane=2"), text.replace("0xffffffff", "0x19643")]
    if command.endswith("--cross-group"):
        invalid_logs += [text.replace("fault=0", "fault=1"), text.replace("0xffffffff", "0x80000")]
    if "OOM counter" in evidence:
        invalid_logs += [text.replace("max=1", "max=3"), text.replace("SR33=", "SR31=", 1),
                         text.replace("counter=", "counter=1", 1)]
    if "--stencil" in command:
        invalid_logs += [text.replace("MSAA stencil=8", "MSAA stencil=0"),
                         text.replace("back-select", "front-select"), text.replace("interior=0", "interior=255"),
                         text.replace("edge=", "edge=5", 1)]
    if command.startswith("msaa-colors"):
        invalid_logs += [text.replace("bad=0", "bad=1", 1), text.replace("rgb565", "rgba8")]
    if "--gradient" in command:
        invalid_logs += [text.replace("bytes=14", "bytes=15"),
                         text.replace("0618018e", "06180181").replace("bytes=14", "bytes=1")]
    for invalid in invalid_logs:
        monkeypatch.setattr(case, "run_ap_command", lambda *args, **kwargs: invalid)
        with pytest.raises(AssertionError):
            case.test_tmex_execution(*args)
