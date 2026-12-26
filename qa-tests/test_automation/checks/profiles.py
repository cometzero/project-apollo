"""Execute existing probe contracts through the upstream manager API."""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable

import pytest

from scripts.run.qbox_validation.registry import canonical_matrix_path, resolve_profile
from scripts.run.qbox_validation.result import normalize_profile_result
from scripts.run.qbox_validation.types import Console, ConsoleSnapshot, EvaluationError


PORT_NAMES = {Console.PRIMARY: "ap", Console.SI0: "si_cl0", Console.SI1: "si_cl1"}


def console_snapshot(manager) -> ConsoleSnapshot:
    return ConsoleSnapshot(**{
        field: manager.read_log(manager.get_port(port))
        for field, port in (("primary", "ap"), ("secure", "secure"),
                            ("rse", "rse"), ("si0", "si_cl0"), ("si1", "si_cl1"))
    })


def _fatal_ras(manager, command):
    # The AP resets before the usual command trailer can reach the UART.
    start = len(manager.read_log("ap"))
    offsets = {name: len(manager.read_log(name)) for name in ("secure", "si_cl0", "rse")}
    qvp = manager.platform_config["type"] == "qbox"
    login = "apollo-qvp login:" if qvp else "apollo-fvp login:"
    if qvp:
        # A core power-off cancels its PFG countdown. Hold PM QoS only
        # across injection and the 500 ms window, even if reset fails.
        command = (r"""(exec 9<>/dev/cpu_dma_latency && printf '\000\000\000\000' >&9 || exit 1; """
                   + command + "; sleep 2)")
    deadline = time.monotonic() + manager.platform_config["boot_timeout"]
    manager._write("ap", (command + "\n").encode(), deadline)
    rc, boot = manager._capture("ap", start, lambda text: (0, text)
        if login in text else None, deadline)
    assert rc == 0 and re.search(r"(?m)^ras_uncorrectable_rc:0\s*$", boot), boot[-1500:]
    assert re.search(r"U-Boot .*Booting Linux on physical CPU", boot, re.S), boot[-1500:]
    markers = {
        "secure": ("CPU RAS: Uncontainable error detected", "CPU RAS: ESR_EL3 = 0xbe000211",
                   "Warm reset syndrome detected"),
        "si_cl0": ("Faulty CPU Identified", "Fault Type = Uncontainable Error",
                   "Setting SSU FSM to: ERRC", "SI Clears Error record",
                   "Notifying RSE and waiting for image load", "RSE doorbell received",
                   "AP-facing SCMI mailboxes reset", "Warm reset complete"),
        "rse": ("Warm reset notify: signalling doorbell to SCP",
                "Resetting system (warm) finished"),
    }
    for name, expected in markers.items():
        fresh = manager.read_log(name)[offsets[name]:]
        assert "Unhandled exception:" not in fresh, fresh[-1500:]
        for marker in expected:
            assert marker in fresh, f"{name}: {marker}"
    manager.login_primary(start=start + boot.rindex(login))
    return boot


def execute_profile(platform, profile_id: str, record_property: Callable | None = None):
    """One ordered profile is one timed pytest case, including its cleanup."""
    if record_property is not None:
        record_property("validation_profile", profile_id)
    spec = resolve_profile(profile_id, canonical_matrix_path())
    manager = platform.mgr
    outputs = []
    initial = console_snapshot(manager)
    try:
        for index, step in enumerate(spec.steps):
            port = manager.get_port(PORT_NAMES[step.console])
            # The manager owns framing and its fresh log cursor. SI0 sampling
            # may finish after CLI exit, so retain the profile's completion rule.
            completion_key = (port, step.command)
            previous_completion = None
            if step.console == Console.SI0:
                previous_completion = manager.command_completion_patterns.get(completion_key)
                manager.command_completion_patterns[completion_key] = step.prompt_pattern
            timeout = step.timeout_s
            # Host deadlines must allow guest sleep intervals under FVP emulation.
            if profile_id in ("cpuidle", "ras_cpu", "pfdi-si-cl1") and platform.target == "fvp":
                timeout = max(timeout, 900 if "__QBOX_RAS_REPEAT_START__" in step.command else 300)
            if (profile_id == "ras_cpu"
                    and "ts-ras-inject UncorrectableFatalCpuError" in step.command):
                outputs.append(_fatal_ras(manager, step.command))
                continue
            try:
                rc, output = manager.execute_command_with_prompt_capture(
                    port, step.command, timeout=timeout,
                )
            finally:
                if step.console == Console.SI0:
                    if previous_completion is None:
                        manager.command_completion_patterns.pop(completion_key, None)
                    else:
                        manager.command_completion_patterns[completion_key] = previous_completion
            if (profile_id == "si-cl1" and rc == 1 and "kernel: command not found" in output
                    and platform.target == "fvp"):
                pytest.skip("unsupported: FVP CL1 does not expose CONFIG_KERNEL_SHELL")
            # Zephyr negative PFDI cases deliberately produce firmware errors.
            allowed = (0, 1) if step.console == Console.SI1 else (0,)
            assert rc in allowed, f"{profile_id} step {index}: command rc={rc}: {output}"
            if step.console == Console.SI0:
                assert re.search(step.prompt_pattern, output), (
                    f"{profile_id} step {index}: fresh firmware completion missing"
                )
            if step.completion_pattern is not None:
                assert re.search(step.completion_pattern, output), (
                    f"{profile_id} step {index}: command completion record missing"
                )
            outputs.append(output)
        snapshot = console_snapshot(manager)
        if profile_id == "safety-diagnostics-tests":
            # These evaluators otherwise accept the first integration result.
            snapshot = ConsoleSnapshot(si0=snapshot.si0[len(initial.si0):])
        observed = spec.evaluator.evaluate(snapshot, tuple(outputs))
        result = normalize_profile_result(spec, observed)
        if record_property is not None:
            record_property("assertions", json.dumps(result["assertions"], sort_keys=True))
        failed = [item["id"] for item in result["assertions"] if item["status"] != "PASS"]
        assert result["verdict"] == "PASS", f"{profile_id}: failed assertions: {failed}"
        return result
    except EvaluationError as error:
        if error.reason.startswith("unsupported:"):
            pytest.skip(error.reason)
        raise
    finally:
        receipt = spec.cleanup.cleanup()
        assert receipt.passed, f"{profile_id}: cleanup failed: {receipt.detail}"


def require_log_markers(platform, domain: str, markers: tuple[str, ...], timeout=60):
    manager = platform.mgr
    port = manager.get_port(domain)
    for marker in markers:
        assert manager.wait_for_prompt_in_log(port, marker, timeout=timeout), (
            f"{domain}: boot marker missing: {marker}"
        )
    text = manager.read_log(port)
    assert all(marker in text for marker in markers), f"{domain}: boot log incomplete"
    return text


def run_ap_command(platform, command: str, timeout=120):
    rc, output = platform.mgr.execute_command_with_prompt_capture(
        platform.mgr.get_port("ap"), command, timeout=timeout,
    )
    assert rc == 0, f"AP command failed (rc={rc}): {output}"
    return output
