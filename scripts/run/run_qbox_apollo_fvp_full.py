#!/usr/bin/env python3
"""Run or preflight the Apollo FVP full-system QBox path."""
# noqa: SIZE_OK — canonical full-system orchestration boundary.

from __future__ import annotations

import argparse
import binascii
from contextlib import ExitStack
from dataclasses import dataclass
import datetime as _dt
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
from types import FrameType
from typing import Any, NotRequired, TypedDict
import uuid

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
WORKSPACE_DIR = SCRIPT_DIR.parents[1]
if str(WORKSPACE_DIR) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_DIR))
from scripts.run import qbox_apollo_runtime as runtime_engine  # noqa: E402
import qbox_load_stats  # noqa: E402
from scripts.run.qbox_validation import xen as xen_validation  # noqa: E402
from scripts.run.qbox_validation.result import (  # noqa: E402
    blocked_profile_result,
    safety_diagnostics_compatibility,
)
from scripts.run.qbox_validation.live import (  # noqa: E402
    LiveProfileSession,
    abort_live_profile,
    drive_live_profile,
    profile_environment,
    profile_pipes,
    start_live_profile,
)
from scripts.run.qbox_validation.registry import (  # noqa: E402
    ProfileRegistryError,
    resolve_profile,
)
from scripts.run.qbox_validation.selection import (  # noqa: E402
    ProfileSelectionRequest,
    select_profile,
)
from scripts.run.qbox_validation.transport import (  # noqa: E402
    WriterOwner,
    managed_profile_writers,
)
from scripts.run.qbox_validation.types import (  # noqa: E402
    Console,
    ConsoleSnapshot,
    NormalizedResultJson,
)


CONSOLE_LOGS = {
    "platform": "qbox-platform.log",
    "rse": "qbox-rse.log",
    "si_cl0": "qbox-safety-island-cl0.log",
    "si_cl1": "qbox-safety-island-cl1.log",
    "secure_console": "qbox-secure-console.log",
    "primary_console": "qbox-primary-console.log",
}
RD_ASPEN_CHILD_RESULT = "rd-aspen-result.json"
RSE_LCS_CM = "0xcccc3c3c"
RSE_LCS_SE = 0xEEEEA5A5

GATES = ["G0", "G1", "G2"]
DEFAULT_EXPECTED_AP_CPUS = 4
DEFAULT_MONITOR_PORT = 18080
APOLLO_PRIMARY_LOGIN_PROMPT = "apollo-qvp login:"
APOLLO_PRIMARY_SHELL_MARKER = "nexios-bsp#"
CHILD_FAIL_PATTERNS = [
    "Kernel panic",
    "Unable to mount root fs",
    "No working init found",
    "[ERR]",
    "[ERROR]",
]
CHILD_REQUIRED_MARKERS = {
    "rse_boot": [
        "Starting TF-M BL1_1",
        "Jumping to the first image slot",
    ],
    "rse_scp_handoff": [
        "Init SCMI comm to SCP succeeded",
        "RSE to SCP SCMI power on AP succeeded",
        "SCMI Comms subscribed to power state notifications",
    ],
    "measured_boot": [
        "BL1_2",
        "BL2",
        "SI_CL0",
        "AP_BL2",
        "RT_0",
        "SECURE_RT_EL3",
        "SECURE_RT_EL1_SPMD",
        "BL_33",
    ],
}
CHILD_LOG_ALIASES = {
    "rse": "qbox-rse.log",
    "scp": "qbox-safety-island-cl0.log",
    "secure_console": "qbox-secure-console.log",
    "primary_console": "qbox-primary-console.log",
}
KEEP_RUNNING_PROGRESS_MARKERS = [
    ("rse_bl1_1", "TF-M BL1_1 start", "Starting TF-M BL1_1"),
    ("rse_jump_bl1_2", "BL1_1 to BL1_2 handoff", "Jumping to BL1_2"),
    ("rse_bl1_2", "TF-M BL1_2 start", "Starting TF-M BL1_2"),
    ("rse_attempt_image_0", "BL1_2 image 0 selection", "Attempting to boot image 0"),
    ("rse_bl2_decrypted", "BL2 decrypt complete", "BL2 image decrypted successfully"),
    ("rse_bl2_validated", "BL2 validation complete", "BL2 image validated successfully"),
    ("rse_jump_bl2", "BL1_2 to BL2 handoff", "Jumping to BL2"),
    ("rse_image_4_loaded", "SI CL1 image loaded", "Image 4 loaded from the primary slot"),
    ("rse_image_3_loaded", "SI CL0 image loaded", "Image 3 loaded from the primary slot"),
    ("rse_image_2_loaded", "AP BL2 image loaded", "Image 2 loaded from the primary slot"),
    ("rse_image_0_loaded", "RSE runtime image loaded", "Image 0 loaded from the primary slot"),
    (
        "rse_scp_power_on_ap",
        "AP power-on SCMI complete",
        "RSE to SCP SCMI power on AP succeeded",
    ),
    ("rse_first_image_slot", "RSE runtime handoff", "Jumping to the first image slot"),
    ("measured_boot_bl33", "U-Boot measured boot marker", "BL_33"),
    ("primary_linux_cpu", "Linux CPU boot marker", "Booting Linux on physical CPU"),
    ("primary_login_prompt", "Linux login prompt", APOLLO_PRIMARY_LOGIN_PROMPT),
]
AP_CPU_COUNT_RE = re.compile(r"^ap cpus:\s*(?P<count>\d+)\s*$", re.MULTILINE)
SI_CL1_REQUIRED_MARKERS = {
    "cpu0_oor": "Out of Reset (OoR) completed on CPU: 0",
    "zephyr_boot": "Booting Zephyr OS",
    "pfdi_agent": "PFDI Agent setup complete",
    "pfdi_service": "PFDI service ready",
    "network_configured": "si_net_init: Network interface configured",
    "rpmsg_endpoint": "RPMSG Endpoint: ATTACHED",
}
LIVE_CL1_FAIL_PATTERNS = {
    "pfdi_status_timeout": "PFDI status timed out",
    "pfdi_timeout_errno": "ret=-116",
    "pfdi_protocol_version_timeout": "PROTOCOL_VERSION timed out",
    "pfdi_agent_not_ready": "PFDI Agent device not ready",
}
LIVE_CL0_FAIL_PATTERNS = {
    "pfdi_monitor_timeout": "PFDI monitor timeout",
}
SI_CL0_REQUIRED_MARKERS = {
    "scp_started": "[SI0_PLATFORM] SCP started",
    "module_init_complete": "[FWK] Module initialization complete!",
    "gic_multiview_configured": "GIC-multiview configured successfully",
}
FULL_SYSTEM_AP_QEMU_DEFAULTS = (
    (
        "platform.ap_qemu_inst.accel",
        "QBOX_APOLLO_FULL_AP_ACCEL",
        "tcg",
    ),
    (
        "platform.ap_qemu_inst.tcg_mode",
        "QBOX_APOLLO_FULL_AP_TCG_MODE",
        "MULTI",
    ),
    (
        "platform.ap_qemu_inst.sync_policy",
        "QBOX_APOLLO_FULL_AP_SYNC_POLICY",
        "multithread-freerunning",
    ),
    (
        "platform.ap_qemu_inst.time_sync_strategy",
        "QBOX_APOLLO_FULL_AP_TIME_SYNC_STRATEGY",
        "quantum_keeper",
    ),
)
FULL_SYSTEM_RSE_QEMU_DEFAULTS = (
    (
        "platform.qemu_inst.accel",
        "QBOX_RDASPEN_RSE_ACCEL",
        "tcg",
    ),
    (
        "platform.qemu_inst.tcg_mode",
        "QBOX_RDASPEN_RSE_TCG_MODE",
        "SINGLE",
    ),
    (
        "platform.qemu_inst.sync_policy",
        "QBOX_RDASPEN_RSE_SYNC_POLICY",
        "multithread-freerunning",
    ),
    (
        "platform.qemu_inst.time_sync_strategy",
        "QBOX_RDASPEN_RSE_TIME_SYNC_STRATEGY",
        "quantum_keeper",
    ),
)
FULL_SYSTEM_SI_SPLIT_QEMU_DEFAULTS = (
    (
        "platform.si_cl0_qemu_inst.accel",
        "QBOX_APOLLO_FULL_SI_CL0_ACCEL",
        "tcg",
    ),
    (
        "platform.si_cl0_qemu_inst.tcg_mode",
        "QBOX_APOLLO_FULL_SI_CL0_TCG_MODE",
        "MULTI",
    ),
    (
        "platform.si_cl0_qemu_inst.sync_policy",
        "QBOX_APOLLO_FULL_SI_CL0_SYNC_POLICY",
        "multithread-freerunning",
    ),
    (
        "platform.si_cl0_qemu_inst.time_sync_strategy",
        "QBOX_APOLLO_FULL_SI_CL0_TIME_SYNC_STRATEGY",
        "quantum_keeper",
    ),
    (
        "platform.si_cl1_qemu_inst.accel",
        "QBOX_APOLLO_FULL_SI_CL1_ACCEL",
        "tcg",
    ),
    (
        "platform.si_cl1_qemu_inst.tcg_mode",
        "QBOX_APOLLO_FULL_SI_CL1_TCG_MODE",
        "MULTI",
    ),
    (
        "platform.si_cl1_qemu_inst.sync_policy",
        "QBOX_APOLLO_FULL_SI_CL1_SYNC_POLICY",
        "multithread-freerunning",
    ),
    (
        "platform.si_cl1_qemu_inst.time_sync_strategy",
        "QBOX_APOLLO_FULL_SI_CL1_TIME_SYNC_STRATEGY",
        "quantum_keeper",
    ),
)
MARKER_GROUP_PRIORITY = [
    "rse",
    "si_cl0",
    "si_cl1",
    "ap_firmware",
    "linux",
    "maps_and_interrupts",
]
class SiCl0CommandRecord(TypedDict):
    command: str
    sha256: str
    raw_uart_sha256: str
    started_at: str
    done_at: str | None
    exit_at: str | None
    timed_out: bool
    timeout_seconds: float
    transport_returncode: int
    bytes_sent: int


class SiCl0TransportReceipt(TypedDict):
    schema_version: int
    requested: bool
    fifo_path: str
    fifo_created_before_child: bool
    stale_fifo_removed: bool
    fifo_cleaned: bool
    child_pid: int | None
    child_returncode: int | None
    cancelled: bool
    commands: list[SiCl0CommandRecord]
    validation_profile_result: NotRequired[NormalizedResultJson]
    profile_blocker: NotRequired[str | None]
    profile_cleanup: NotRequired[dict[str, bool | str]]
    completion_gate: NotRequired[dict[str, bool | str]]


@dataclass(frozen=True, slots=True)
class SiCl0CommandValidationError(Exception):
    detail: str

    def __str__(self) -> str:
        return self.detail


@dataclass(frozen=True, slots=True)
class SiCl0TransportSignal(Exception):
    signum: int


def has_unexpected_shadowed_range(platform_log: str) -> bool:
    for line in platform_log.splitlines():
        lowered = line.lower()
        if "shadowed" not in lowered:
            continue
        return True
    return False


def expected_ap_cpus() -> int:
    value = os.environ.get("QBOX_APOLLO_NUM_CPUS", "").strip()
    if not value:
        return DEFAULT_EXPECTED_AP_CPUS
    try:
        parsed = int(value, 0)
    except ValueError:
        return DEFAULT_EXPECTED_AP_CPUS
    if parsed < 1 or parsed > 16:
        return DEFAULT_EXPECTED_AP_CPUS
    return parsed


def platform_observations(out_dir: Path) -> dict[str, Any]:
    platform_log = read_log(out_dir / CONSOLE_LOGS["platform"])
    ap_cpu_match = AP_CPU_COUNT_RE.search(platform_log)
    ap_cpus = int(ap_cpu_match.group("count")) if ap_cpu_match else None
    expected = expected_ap_cpus()
    return {
        "ap_cpus": ap_cpus,
        "expected_ap_cpus": expected,
        "ap_cpus_enabled_for_full_system": ap_cpus == expected,
        "unexpected_shadowed_range": has_unexpected_shadowed_range(platform_log),
    }


def secure_console_observations(out_dir: Path) -> dict[str, Any]:
    secure_log = read_log(out_dir / CONSOLE_LOGS["secure_console"])
    bcc = "unobserved"
    if any(marker in secure_log for marker in ("BCC creation failed", "exceeds reserved memory size")):
        bcc = "failed"
    elif "BCC blob written to memory address 0x80008000 for retrieval in Linux" in secure_log:
        bcc = "written"
    return {
        "bcc_handover_uart": bcc,
        "ap_bl2_console": "NOTICE:  BL2:" in secure_log,
        "bl31_console": "NOTICE:  BL31:" in secure_log,
        "optee_console": "OP-TEE version:" in secure_log,
        "rse_comms_mhu_init_failed": (
            "[RSE-COMMS] Host to RSE MHU driver initialization failed" in secure_log
        ),
        "mhu_wrapper_assert": (
            "ASSERT: drivers/arm/mhu/mhu_wrapper_v3_x.c:" in secure_log
        ),
    }


def primary_console_observations(
    out_dir: Path,
    login_prompt: str,
    shell_marker: str,
) -> dict[str, Any]:
    primary_log = read_log(out_dir / CONSOLE_LOGS["primary_console"])
    return {
        "u_boot_console": "U-Boot " in primary_log,
        "linux_kernel_console": (
            "Booting Linux on physical CPU" in primary_log
            or "Linux version " in primary_log
        ),
        "login_prompt": login_prompt in primary_log,
        "root_shell": shell_marker in primary_log,
    }


def workspace_root() -> Path:
    return Path(__file__).resolve().parents[2]


def timestamp() -> str:
    return _dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def run_full_system_dry_run(args: argparse.Namespace) -> int:
    artifacts = resolved_artifacts(args)
    blocker = None
    if artifacts["si_cl1_symbols"].is_file() and artifacts["si_cl1_image"].is_file():
        blocker = prepare_si_cl1_boot(args, artifacts)
    else:
        args.si_cl1_boot = {"status": "NOT_EVALUATED", "reason": "dry-run inputs absent"}
    command = child_command(args, artifacts)
    platform_params = full_system_platform_params(args)
    status = {
        "schema_version": 1,
        "passed": blocker is None,
        "verdict": "blocked" if blocker else "dry-run",
        "blocker": blocker,
        "si_cl1_boot": args.si_cl1_boot,
        "dry_run": True,
        "boot_mode": "apollo-full-system",
        "safety_island_topology": "full-system",
        "child_command": command,
        "command": command,
        "child_environment": full_system_child_environment(args),
        "monitor": {
            "enabled": args.monitor,
            "port": args.monitor_port,
            "url": (
                f"http://127.0.0.1:{args.monitor_port}/"
                if args.monitor
                else None
            ),
        },
        "platform_params": platform_params,
        "runner_argv": sys.argv,
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "result.json").write_text(
        json.dumps(status, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (args.out_dir / "summary.txt").write_text(
        "\n".join(
            [
                f"passed: {blocker is None}",
                "verdict: dry-run",
                "monitor: "
                + (
                    f"http://127.0.0.1:{args.monitor_port}/"
                    if args.monitor
                    else "disabled"
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    print(args.out_dir)
    return 1 if blocker else 0


def artifact_record(path: Path) -> dict[str, Any]:
    exists = path.exists()
    return {
        "path": str(path.resolve()),
        "exists": exists,
        "size": path.stat().st_size if exists and path.is_file() else None,
    }


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def timer_probe_evidence(args: argparse.Namespace) -> dict[str, Any]:
    path = args.out_dir / "timer-snapshot.json"
    snapshot = read_json(path)
    source = snapshot.get("source")
    run_id_matches = isinstance(source, dict) and source.get("run_id") == args.timer_probe_run_id
    if snapshot.get("schema_version") == 1 and snapshot.get("status") == "pass" and run_id_matches:
        return {
            "requested": True,
            "strict_gate": True,
            "status": snapshot["status"],
            "path": str(path.resolve()),
            "producer": "model-side",
        }
    reason = "model_side_timer_snapshot_missing_or_nonpass"
    if snapshot.get("schema_version") == 1 and not run_id_matches:
        reason = "model_side_timer_snapshot_run_id_mismatch"
    unavailable = {
        "schema_version": 1,
        "producer": "qbox",
        "status": "unavailable",
        "captured_at": _dt.datetime.now(_dt.timezone.utc).isoformat(),
        "source": {
            "machine": "apollo-qvp",
            "artifact_path": str(path.resolve()),
            "run_id": args.timer_probe_run_id,
        },
        "samples": [],
        "reason": reason,
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    status_path = args.out_dir / "timer-probe-status.json"
    status_path.write_text(json.dumps(unavailable, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {
        "requested": True,
        "strict_gate": True,
        "status": "unavailable",
        "path": str(path.resolve()),
        "producer": "model-side",
        "reason": reason,
    }


def read_log(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def clean_console_text(text: str) -> str:
    return runtime_engine.clean_text(text)


def keep_running_child_logs(out_dir: Path) -> dict[str, str]:
    return {
        role: runtime_engine.read_required_pass_marker_file(out_dir / filename)
        for role, filename in CHILD_LOG_ALIASES.items()
    }


def keep_running_probe_state(
    primary_console: str,
    login_prompt: str,
    *,
    requested: bool,
) -> dict[str, Any]:
    clean_primary = clean_console_text(primary_console)
    evaluated = runtime_engine.evaluate_post_login_probe(primary_console)
    return {
        "requested": requested,
        "secure_service_requested": False,
        "fwu_requested": False,
        "sent_login": login_prompt in clean_primary,
        "sent_probe": "__QBOX_PROBE_START__" in clean_primary,
        "complete": bool(evaluated["done_marker"]),
        **evaluated,
    }


def keep_running_progress_marker_first_hits(
    logs: dict[str, str],
    login_prompt: str, *, release_rse_fw: bool = False,
) -> dict[str, dict[str, Any]]:
    combined = clean_console_text("\n".join(logs.values()))
    return {
        name: {
            "elapsed_s": None,
            "marker": marker,
        }
        for name, _label, marker in keep_running_progress_markers(login_prompt, release_rse_fw)
        if marker in combined
    }


def keep_running_progress_markers(login_prompt: str, release_rse_fw: bool = False) -> list[tuple[str, str, str]]:
    profile = runtime_engine.release_boot_progress() if release_rse_fw else KEEP_RUNNING_PROGRESS_MARKERS
    return [
        *profile[:-1],
        ("primary_login_prompt", "Linux login prompt", login_prompt),
    ]


def keep_running_rse_boot_timing_profile(
    logs: dict[str, str],
    login_prompt: str, *, release_rse_fw: bool = False,
) -> dict[str, Any]:
    first_hits = keep_running_progress_marker_first_hits(logs, login_prompt, release_rse_fw=release_rse_fw)
    markers = [
        {
            "name": name,
            "label": label,
            "marker": marker,
            "seen": name in first_hits,
            "elapsed_s": None,
        }
        for name, label, marker in keep_running_progress_markers(login_prompt, release_rse_fw)
    ]
    return {
        "markers": markers,
        "deltas": [],
        "slowest_delta": None,
        "summary": {
            ("bl1_main_to_bl2_s" if release_rse_fw else "bl1_1_to_bl2_s"): None,
            "bl2_to_rse_runtime_handoff_s": None,
            "rse_start_to_ap_power_on_s": None,
            "rse_start_to_linux_boot_s": None,
            "rse_start_to_login_prompt_s": None,
            "rse_start_to_runtime_handoff_s": None,
        },
    }


def required_cl1_markers(args: argparse.Namespace) -> dict[str, str]:
    if getattr(args, "xen_domains", False):
        # The Linux driver domain has its own UART and no SI RPMsg device.
        return {k: v for k, v in SI_CL1_REQUIRED_MARKERS.items() if k != "rpmsg_endpoint"}
    return SI_CL1_REQUIRED_MARKERS


def synthesize_keep_running_child_status(
    args: argparse.Namespace,
    command: list[str],
    *,
    child_returncode: int | None,
) -> dict[str, Any]:
    logs = keep_running_child_logs(args.out_dir)
    combined = clean_console_text("\n".join(logs.values()))
    marker_groups = {
        group: {marker: marker in combined for marker in markers}
        for group, markers in CHILD_REQUIRED_MARKERS.items()
    }
    release_rse_fw = getattr(args, "release_rse_fw", False)
    if release_rse_fw:
        marker_groups.update(runtime_engine.release_boot_marker_hits(logs))
    login_console = clean_console_text(logs.get("primary_console", "")) if release_rse_fw else combined
    marker_groups["linux_boot"] = {
        args.primary_login_prompt: args.primary_login_prompt in login_console,
        args.primary_shell_marker: args.primary_shell_marker in login_console,
    }
    if getattr(args, "xen_domains", False):
        # DomC can report its first heartbeat before Linux has started VirtIO.
        marker_groups["xen_boot"] = {
            "domains_and_io": xen_validation.boot_evidence(logs["primary_console"])["passed"]
        }
    cl1_log = runtime_engine.read_required_pass_marker_file(
        args.out_dir / CONSOLE_LOGS["si_cl1"]
    )
    marker_groups["si_cl1"] = {
        marker: marker in cl1_log
        for marker in required_cl1_markers(args).values()
    }
    cl0_log = runtime_engine.read_required_pass_marker_file(
        args.out_dir / CONSOLE_LOGS["si_cl0"]
    )
    marker_groups["si_cl0"] = {
        marker: marker in cl0_log
        for marker in SI_CL0_REQUIRED_MARKERS.values()
    }
    fail_hits = {pattern: pattern in combined for pattern in CHILD_FAIL_PATTERNS}
    if release_rse_fw:
        secure = clean_console_text(logs.get("secure_console", ""))
        fail_hits.update({pattern: pattern in secure for pattern in runtime_engine.RELEASE_AP_ERRORS})
    fail_hits.update(
        {pattern: pattern in cl1_log for pattern in LIVE_CL1_FAIL_PATTERNS.values()}
    )
    fail_hits.update(
        {pattern: pattern in cl0_log for pattern in LIVE_CL0_FAIL_PATTERNS.values()}
    )
    probe = keep_running_probe_state(
        logs.get("primary_console", ""),
        args.primary_login_prompt,
        requested=bool(args.post_login_probe),
    )
    linux_hit = any(marker_groups["linux_boot"].values())
    non_linux_hit = all(
        hit
        for group, markers in marker_groups.items()
        if group != "linux_boot"
        for hit in markers.values()
    )
    probe_ready = bool(
        not args.post_login_probe
        or (
            probe.get("complete")
            and all(bool(value) for value in probe["driver_patterns"].values())
        )
    )
    passed = bool(
        non_linux_hit and linux_hit and probe_ready and not any(fail_hits.values())
    )
    rse_flash_state = read_json(
        args.out_dir / runtime_engine.RSE_FLASH_STATE_STATUS_FILE
    )
    return {
        "passed": passed,
        "blocker": None,
        "marker_hits": marker_groups,
        "fail_patterns": fail_hits,
        "log_bytes": sum(
            len(text.encode("utf-8", errors="replace")) for text in logs.values()
        ),
        "post_login_probe": probe,
        "scp_service_model": {
            "strategy": "real-si-scp",
            "live_scp_cpu_gdb": True,
        },
        "runtime_artifacts": {},
        "rse_flash_state": rse_flash_state
        or {"enabled": False, "action": "ephemeral"},
        "progress_marker_first_hits": keep_running_progress_marker_first_hits(
            logs,
            args.primary_login_prompt, release_rse_fw=release_rse_fw,
        ),
        "rse_boot_timing_profile": keep_running_rse_boot_timing_profile(
            logs,
            args.primary_login_prompt, release_rse_fw=release_rse_fw,
        ),
        "cc3xx_stats": None,
        "qbox_perf_profile": None,
        "platform_returncode": child_returncode,
        "command": command,
        "child_environment": full_system_child_environment(args),
        "monitor": {
            "enabled": args.monitor,
            "port": args.monitor_port,
            "url": (
                f"http://127.0.0.1:{args.monitor_port}/"
                if args.monitor
                else None
            ),
        },
    }


def write_keep_running_child_result(
    args: argparse.Namespace,
    command: list[str],
    *,
    child_returncode: int | None,
    blocker: str | None = None,
) -> dict[str, Any]:
    status = synthesize_keep_running_child_status(
        args,
        command,
        child_returncode=child_returncode,
    )
    if blocker:
        status["passed"] = False
        status["blocker"] = blocker
    (args.out_dir / RD_ASPEN_CHILD_RESULT).write_text(
        json.dumps(status, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return status


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def default_artifacts(artifact_root: Path) -> dict[str, Path]:
    root_name = artifact_root.name
    machine = (
        root_name.removeprefix("local-")
        if root_name.startswith("local-")
        else "apollo-qvp"
    )
    machine_work = machine.replace("-", "_")
    deploy = artifact_root / "deploy"
    boot = deploy / "boot"
    firmware = deploy / "firmware"
    return {
        "rse_rom": firmware / "rse-rom-image.img",
        "rse_flash": firmware / "rse-flash-image.img",
        "rse_otp": firmware / "rse-otp-image.img",
        "ap_flash": firmware / "ap-flash-image.img",
        "fip": firmware / "fip.bin",
        "signed_ap_bl2": artifact_root / "work/signing/deploy/signed_bl2.bin",
        "init_fwu_metadata": firmware / "init_fwu_metadata.bin",
        "ap_bl2_elf": (
            artifact_root
            / f"work/trusted-firmware-a/{machine_work}/debug/bl2/bl2.elf"
        ),
        "rse_bl1_2_elf": artifact_root / "work/trusted-firmware-m/bin/bl1_2.elf",
        "rse_bl2_elf": artifact_root / "work/trusted-firmware-m/bin/bl2.elf",
        "rootfs": boot / f"{machine}-local-disk.img",
        "efi_capsule_disk": boot / "boot-fat.img",
        "provisioning_bundle": firmware / "combined_provisioning_message.bin",
        "ap_dtb": boot / f"{machine}.dtb",
        "rse_symbols": artifact_root / "debug/symbols.json",
        "si_cl0_image": firmware / "si0_ramfw.bin",
        "si_cl1_image": firmware / "zephyr-demos-cl1.bin",
        "si_cl1_symbols": firmware / "zephyr-demos-cl1.elf",
    }


def resolved_artifacts(args: argparse.Namespace) -> dict[str, Path]:
    artifacts = default_artifacts(args.artifact_root)
    overrides = {
        "rse_rom": args.rse_rom,
        "rse_flash": args.rse_flash,
        "rse_otp": args.rse_otp,
        "ap_flash": args.ap_flash,
        "ap_bl2_elf": args.ap_bl2_elf,
        "rse_bl1_2_elf": args.rse_bl1_2_elf,
        "rse_bl2_elf": args.rse_bl2_elf,
        "rootfs": args.rootfs,
        "efi_capsule_disk": args.efi_capsule_disk,
        "provisioning_bundle": args.provisioning_bundle,
        "ap_dtb": args.ap_dtb,
        "rse_symbols": args.rse_symbols,
        "si_cl0_image": args.si_cl0_image,
        "si_cl1_image": args.si_cl1_image,
        "si_cl1_symbols": args.si_cl1_symbols,
    }
    for name, value in overrides.items():
        if value is not None:
            artifacts[name] = value
    return {name: path.resolve() for name, path in artifacts.items()}


def si_cl1_boot_config(args: argparse.Namespace, artifacts: dict[str, Path]) -> dict[str, Any]:
    """Resolve RVBAR from the exact ELF whose load bytes form the SI1 image."""
    elf_path, image_path = artifacts["si_cl1_symbols"], artifacts["si_cl1_image"]
    elf, image = elf_path.read_bytes(), image_path.read_bytes()
    base, limit = 0x140000000, 0x140800000
    if len(elf) < 64 or elf[:7] != b"\x7fELF\x02\x01\x01":
        raise ValueError("SI1 requires an ELF64 little-endian ELF")
    header = struct.unpack_from("<HHIQQQIHHHHHH", elf, 16)
    kind, machine, version, entry, phoff = header[:5]
    ehsize, phentsize, phnum = header[7:10]
    if (kind, machine, version, ehsize, phentsize) != (2, 183, 1, 64, 56):
        raise ValueError("SI1 requires an AArch64 executable with ELF64 program headers")
    if not phnum or phnum == 0xffff or phoff < 64 or phoff + phnum * phentsize > len(elf):
        raise ValueError("invalid SI1 ELF program-header bounds")
    if not base <= entry < limit or entry % 4:
        raise ValueError("SI1 ELF entry is not aligned inside SI1 SRAM")
    if not image or len(image) > limit - base:
        raise ValueError("SI1 binary is empty or exceeds SI1 SRAM")
    entry_executable = False
    load_count = 0
    for index in range(phnum):
        ptype, flags, offset, vaddr, paddr, filesz, memsz, _ = struct.unpack_from(
            "<IIQQQQQQ", elf, phoff + index * phentsize)
        if ptype != 1:
            continue
        load_count += 1
        if (filesz > memsz or offset > len(elf) or filesz > len(elf) - offset
                or paddr < base or paddr > limit or memsz > limit - paddr
                or vaddr != paddr):
            raise ValueError("invalid SI1 ELF PT_LOAD bounds or non-identity address")
        relative = paddr - base
        if filesz and (relative > len(image) or filesz > len(image) - relative):
            raise ValueError("SI1 ELF PT_LOAD exceeds the supplied binary")
        if flags & 1 and paddr <= entry < paddr + filesz:
            entry_executable = True
    if not load_count or not entry_executable:
        raise ValueError("SI1 ELF entry is not in a file-backed executable PT_LOAD")
    # objcopy may fill inter-section gaps differently from ELF segment padding.
    # Compare every allocated file-backed section, not those unowned gap bytes.
    shoff, shentsize, shnum = header[5], header[10], header[11]
    if not shnum or shentsize != 64 or shoff < 64 or shoff + shnum * shentsize > len(elf):
        raise ValueError("invalid SI1 ELF section-header bounds")
    if header[12] >= shnum:
        raise ValueError("invalid SI1 ELF section-name table index")
    names = struct.unpack_from("<IIQQQQIIQQ", elf, shoff + header[12] * shentsize)
    if names[4] > len(elf) or names[5] > len(elf) - names[4]:
        raise ValueError("invalid SI1 ELF section-name table bounds")
    names_data = elf[names[4]:names[4] + names[5]]
    section_count, entry_section = 0, False
    crc_verified = False
    for index in range(shnum):
        name, stype, flags, addr, offset, size, _, _, _, _ = struct.unpack_from(
            "<IIQQQQIIQQ", elf, shoff + index * shentsize)
        if not flags & 2 or stype == 8 or not size:
            continue
        relative = addr - base
        if (relative < 0 or relative > len(image) or size > len(image) - relative
                or offset > len(elf) or size > len(elf) - offset):
            raise ValueError("invalid SI1 ELF allocated-section bounds")
        if name >= len(names_data):
            raise ValueError("invalid SI1 ELF section-name offset")
        section_name = names_data[name:].split(b"\0", 1)[0]
        if section_name == b".image_crc":
            # Zephyr's image_crc_patcher.py updates only the binary after
            # objcopy, excluding the final 48-byte boot params and CRC field.
            if (size != 4 or relative != len(image) - 4 or len(image) < 52
                    or int.from_bytes(image[-4:], "little") != binascii.crc32(image[:-52])):
                raise ValueError("invalid SI1 binary post-build image CRC")
            crc_verified = True
        elif image[relative:relative + size] != elf[offset:offset + size]:
            raise ValueError("SI1 ELF and binary allocated-section bytes do not match")
        section_count += 1
        if flags & 4 and addr <= entry < addr + size:
            entry_section = True
    if not entry_section:
        raise ValueError("SI1 ELF entry has no matching executable binary section")
    cpus = {}
    for cpu in range(4):
        key = f"platform.si_cl1_cpu_{cpu}.rvbar"
        explicit = next((p.partition("=")[2] for p in reversed(args.platform_param)
                         if p.partition("=")[0] == key), None)
        value = entry if explicit is None else int(explicit, 0)
        if not base <= value < limit or value % 4:
            raise ValueError(f"{key} must be aligned inside SI1 SRAM")
        cpus[key] = {"value": hex(value), "source": "ELF e_entry" if explicit is None else "explicit"}
    return {"status": "PASS", "elf": str(elf_path), "binary": str(image_path),
            "elf_sha256": hashlib.sha256(elf).hexdigest(),
            "binary_sha256": hashlib.sha256(image).hexdigest(),
            "entry": hex(entry), "load_segments_verified": load_count,
            "load_sections_verified": section_count, "image_crc_verified": crc_verified,
            "cpus": cpus}


def prepare_si_cl1_boot(args: argparse.Namespace, artifacts: dict[str, Path]) -> str | None:
    if args.build_only:
        args.si_cl1_boot = {"status": "SKIP", "reason": "build-only"}
        return None
    try:
        args.si_cl1_boot = si_cl1_boot_config(args, artifacts)
    except (OSError, ValueError, struct.error) as error:
        args.si_cl1_boot = {"status": "BLOCKED", "reason": str(error)}
        return f"si_cl1_boot_invalid:{error}"
    return None


def missing_required(args: argparse.Namespace, artifacts: dict[str, Path]) -> list[str]:
    required = [
        "rse_rom",
        "rse_flash",
        "rse_otp",
        "ap_flash",
        "rootfs",
        "efi_capsule_disk",
        "provisioning_bundle",
        "ap_dtb",
        "si_cl0_image",
        "si_cl1_image",
        "si_cl1_symbols",
    ]
    for name in ("ap_bl2_elf", "rse_symbols", "rse_bl1_2_elf", "rse_bl2_elf"):
        if not args.release_rse_fw or getattr(args, name) is not None:
            required.append(name)
    missing = [
        f"missing_artifact:{name}:{artifacts[name]}"
        for name in required
        if not artifacts[name].exists()
    ]
    if not args.conf.exists():
        missing.append(f"missing_artifact:conf:{args.conf}")
    return missing


def parse_int_auto(value: str) -> int | None:
    try:
        return int(value, 0)
    except ValueError:
        return None


def is_blank_file(path: Path) -> bool:
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                return True
            if any(chunk):
                return False


def platform_param_value(args: argparse.Namespace, key: str) -> str | None:
    prefix = key + "="
    for param in args.platform_param:
        if param.startswith(prefix):
            return param.split("=", 1)[1].strip()
    return None


def rse_lcm_uses_se_fast_path(args: argparse.Namespace) -> bool:
    lcs = platform_param_value(args, "platform.rse_lcm_regs.lcs")
    if lcs is None:
        lcs = os.environ.get("QBOX_RDASPEN_RSE_LCM_LCS", "").strip()
    if not lcs:
        return True
    value = parse_int_auto(lcs)
    return value is None or value == RSE_LCS_SE


def ensure_default_debug_manifest(
    args: argparse.Namespace,
    artifacts: dict[str, Path],
) -> str | None:
    if args.release_rse_fw or args.rse_symbols is not None:
        return None
    symbol_path = artifacts["rse_symbols"]
    if symbol_path.exists():
        return None
    default_symbol_path = default_artifacts(args.artifact_root)["rse_symbols"].resolve()
    if symbol_path != default_symbol_path:
        return None

    setup_script = workspace_root() / "scripts/setup/setup_local_debug_env.py"
    if not setup_script.exists():
        return f"missing_artifact:rse_symbols:{symbol_path}"

    args.out_dir.mkdir(parents=True, exist_ok=True)
    log_path = args.out_dir / "debug-manifest-generate.log"
    cmd = [
        sys.executable,
        str(setup_script),
        "--artifact-root",
        str(args.artifact_root),
        "--out-dir",
        str(symbol_path.parent),
    ]
    proc = subprocess.run(
        cmd,
        cwd=workspace_root(),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    log_path.write_text(
        "+ " + " ".join(cmd) + "\n" + proc.stdout,
        encoding="utf-8",
    )
    if proc.returncode:
        return f"debug_manifest_generation_failed:{proc.returncode}:{log_path}"
    if not symbol_path.exists():
        return f"missing_artifact:rse_symbols:{symbol_path}"
    return None


def should_auto_provision_rse_otp(
    args: argparse.Namespace,
    artifacts: dict[str, Path],
) -> tuple[bool, str]:
    if not args.auto_provision_rse_otp:
        return False, "disabled"
    if args.check_only or args.build_only:
        return False, "non_runtime_mode"
    otp = artifacts["rse_otp"]
    if not otp.is_file():
        return False, "missing_rse_otp"
    if otp.stat().st_size == 0:
        if args.xen_domains or not args.release_rse_fw:
            return False, "xen_requires_provisioned_rse_otp"
        if not rse_lcm_uses_se_fast_path(args):
            return False, "non_se_lifecycle"
        return True, "empty_release_rse_otp"
    if args.rse_otp is not None:
        return False, "explicit_rse_otp"
    if args.no_copy_writable_flash:
        return False, "no_copy_writable_flash"
    if not rse_lcm_uses_se_fast_path(args):
        return False, "non_se_lifecycle"
    if not is_blank_file(otp):
        return False, "already_provisioned"
    return True, "blank_default_rse_otp"


def clone_args(args: argparse.Namespace) -> argparse.Namespace:
    values = vars(args).copy()
    values["platform_param"] = list(args.platform_param)
    return argparse.Namespace(**values)


def make_rse_otp_provision_args(args: argparse.Namespace) -> argparse.Namespace:
    provision_args = clone_args(args)
    provision_args.out_dir = args.out_dir / "rse-otp-provisioning-pass"
    provision_args.post_login_probe = False
    provision_args.keep_running_after_pass = False
    provision_args.live_trace = False
    provision_args.timeout = args.rse_otp_provision_timeout
    provision_args.provision_blank_rse_otp = True
    if platform_param_value(provision_args, "platform.rse_lcm_regs.lcs") is None:
        provision_args.platform_param.append(f"platform.rse_lcm_regs.lcs={RSE_LCS_CM}")
    return provision_args


def persist_provisioned_rse_otp(
    artifacts: dict[str, Path],
    child_status: dict[str, Any] | None,
) -> tuple[bool, str | None]:
    runtime_path = (child_status or {}).get("runtime_artifacts", {}).get("rse_otp")
    if not runtime_path:
        return False, "missing_runtime_rse_otp"
    runtime_otp = Path(str(runtime_path))
    if not runtime_otp.exists():
        return False, f"missing_runtime_rse_otp:{runtime_otp}"
    if is_blank_file(runtime_otp):
        return False, f"blank_runtime_rse_otp:{runtime_otp}"

    artifacts["rse_otp"] = runtime_otp.resolve()
    return True, str(runtime_otp.resolve())


def provision_otp(output: Path, args: argparse.Namespace, artifacts: dict[str, Path]) -> None:
    from scripts.run.provision_qvp_rse_otp import OTP_SIZE, publish_otp

    child = make_rse_otp_provision_args(args)
    child.rse_flash_state = None
    child.reset_rse_flash_state = False
    child.no_copy_writable_flash = False
    child.host_gdb_script = None
    child.si_cl0_command = []
    child.validation_profile = None
    child.monitor = False
    child.platform_param = [param for param in child.platform_param
                            if not param.startswith("platform.rse_lcm_regs.")]
    child.platform_param.extend([
        f"platform.rse_lcm_regs.lcs={RSE_LCS_CM}",
        "platform.rse_lcm_regs.tp_mode=0x33cc",
        "platform.rse_lcm_regs.sp_enable=0",
    ])
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        child.out_dir = Path(tmp)
        blank = child.out_dir / "otp.img"
        blank.write_bytes(bytes(OTP_SIZE))
        rc, _ = run_child(child, {**artifacts, "rse_otp": blank})
        log = child.out_dir / "qbox-rse.log"
        if log.is_file():
            shutil.copyfile(log, args.out_dir / "qbox-rse-provisioning.log")
        if rc or not log.is_file():
            raise RuntimeError(f"QBox RSE provisioning failed (exit {rc})")
        publish_otp(output, child.out_dir / "writable-images" / blank.name,
                    log.read_text(errors="replace"))


def prepare_release_rse_otp(args: argparse.Namespace, artifacts: dict[str, Path]) -> str:
    from scripts.run.provision_qvp_rse_otp import is_provisioned_otp

    sources = tuple(artifacts[key] for key in ("rse_rom", "rse_flash", "provisioning_bundle"))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    private = Path(tempfile.mkdtemp(prefix="rse-otp-", dir=args.out_dir)) / "rse-otp-image.img"
    if args.rse_flash_state is None:
        provision_otp(private, args, artifacts)
        action = "ephemeral"
    else:
        def source_key() -> str:
            hashes = "".join(runtime_engine.sha256_file(path) for path in sources)
            return hashlib.sha256(hashes.encode("ascii")).hexdigest()

        key = source_key()
        cache = args.rse_flash_state.with_name(args.rse_flash_state.name + ".otp")
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        seed = cache / (key + ".img")
        with (cache / (key + ".lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if args.reset_rse_flash_state or not seed.is_file() or not is_provisioned_otp(seed):
                with tempfile.TemporaryDirectory(dir=cache) as temporary:
                    candidate = Path(temporary) / seed.name
                    provision_otp(candidate, args, artifacts)
                    if source_key() != key:
                        raise RuntimeError("RSE provisioning inputs changed during provisioning")
                    os.replace(candidate, seed)
                action = "reset" if args.reset_rse_flash_state else "created"
            else:
                if source_key() != key:
                    raise RuntimeError("RSE provisioning inputs changed before cache reuse")
                action = "reused"
            shutil.copy2(seed, private)
    artifacts["rse_otp"] = private
    return action


def auto_provision_rse_otp(
    args: argparse.Namespace,
    artifacts: dict[str, Path],
) -> str | None:
    requested, reason = should_auto_provision_rse_otp(args, artifacts)
    status: dict[str, Any] = {
        "enabled": args.auto_provision_rse_otp,
        "requested": requested,
        "reason": reason,
    }
    args.rse_otp_auto_provision = status
    if not requested:
        return None

    if reason == "empty_release_rse_otp":
        try:
            start = time.monotonic()
            status["action"] = prepare_release_rse_otp(args, artifacts)
            status["elapsed_s"] = round(time.monotonic() - start, 3)
        except (OSError, RuntimeError) as exc:
            status["error"] = str(exc)
            return "rse_otp_auto_provision_failed:" + str(exc)
        status["runtime_rse_otp"] = str(artifacts["rse_otp"])
        return None

    provision_args = make_rse_otp_provision_args(args)
    status.update(
        {
            "out_dir": str(provision_args.out_dir.resolve()),
            "lcs": RSE_LCS_CM,
            "timeout": provision_args.timeout,
        }
    )
    child_rc, command = run_child(provision_args, artifacts)
    child_result = provision_args.out_dir / "result.json"
    child_status = read_json(child_result)
    status.update(
        {
            "child_returncode": child_rc,
            "child_result": str(child_result.resolve()),
            "child_passed": bool(child_status.get("passed")) if child_status else False,
            "child_blocker": child_status.get("blocker") if child_status else None,
            "command": command,
        }
    )

    persisted, detail = persist_provisioned_rse_otp(artifacts, child_status)
    status["persisted"] = persisted
    if persisted:
        status["runtime_rse_otp"] = detail
        return None

    status["error"] = detail
    return "rse_otp_auto_provision_failed:" + str(detail)


def gate_status(
    *,
    args: argparse.Namespace,
    child_status: dict[str, Any] | None,
    blocker: str | None,
    check_only: bool,
) -> dict[str, str]:
    gates = {gate: "not_run" for gate in GATES}
    if args.uboot_only:
        gates["G0"] = "pass" if not blocker else "blocked"
        return gates
    if blocker:
        if blocker.startswith("missing_artifact"):
            gates["G0"] = "fail"
            return gates
        gates["G0"] = "pass"
        if args.post_login_probe:
            probe = post_login_probe(child_status)
            gates["G1"] = "pass" if probe.get("passed") else "blocked"
        gates["G2"] = "blocked"
        return gates

    gates["G0"] = "pass"
    if check_only or args.build_only:
        return gates

    child_passed = bool(child_status and child_status.get("passed"))
    child_blocker = None
    if child_status:
        child_blocker = child_status.get("blocker")
    if args.post_login_probe:
        probe = post_login_probe(child_status)
        gates["G1"] = "pass" if probe.get("passed") else (
            "blocked" if child_blocker else "fail"
        )

    gates["G2"] = "pass" if child_passed else ("blocked" if child_blocker else "fail")
    return gates


def all_hits(markers: Any) -> bool:
    return isinstance(markers, dict) and bool(markers) and all(
        bool(value) for value in markers.values()
    )


def child_marker_hits(child_status: dict[str, Any] | None) -> dict[str, dict[str, bool]]:
    marker_hits = (child_status or {}).get("marker_hits", {})
    if not isinstance(marker_hits, dict):
        return {}
    normalized: dict[str, dict[str, bool]] = {}
    for group, hits in marker_hits.items():
        if isinstance(group, str) and isinstance(hits, dict):
            normalized[group] = {str(name): bool(value) for name, value in hits.items()}
    return normalized


def post_login_probe(child_status: dict[str, Any] | None) -> dict[str, Any]:
    probe = (child_status or {}).get("post_login_probe")
    if not isinstance(probe, dict):
        return {}
    normalized = dict(probe)
    if not normalized.get("requested"):
        return {}
    if "passed" not in normalized:
        driver_patterns = normalized.get("driver_patterns")
        drivers_passed = bool(
            isinstance(driver_patterns, dict)
            and driver_patterns
            and all(bool(value) for value in driver_patterns.values())
        )
        normalized["passed"] = bool(
            normalized.get("requested")
            and normalized.get("sent_probe")
            and normalized.get("complete")
            and drivers_passed
        )
    return normalized


def child_rse_boot_timing_profile(
    child_status: dict[str, Any] | None,
) -> dict[str, Any]:
    profile = (child_status or {}).get("rse_boot_timing_profile")
    if isinstance(profile, dict):
        return profile

    first_hits = (child_status or {}).get("progress_marker_first_hits")
    if not isinstance(first_hits, dict):
        return {}
    markers = []
    for name, hit in sorted(
        first_hits.items(),
        key=lambda item: float(item[1].get("elapsed_s", 0.0))
        if isinstance(item[1], dict)
        else 0.0,
    ):
        if not isinstance(hit, dict):
            continue
        markers.append(
            {
                "name": str(name),
                "marker": hit.get("marker"),
                "seen": True,
                "elapsed_s": hit.get("elapsed_s"),
            }
        )
    return {"markers": markers, "deltas": [], "slowest_delta": None, "summary": {}}


def child_runtime_evidence(
    child_status: dict[str, Any] | None,
) -> dict[str, Any]:
    status = child_status or {}
    return {
        "runtime_elapsed_s": status.get("runtime_elapsed_s"),
        "progress_marker_first_hits": status.get("progress_marker_first_hits"),
    }


def marker_from_child(
    markers: dict[str, dict[str, bool]],
    group: str,
    marker: str,
) -> bool:
    return bool(markers.get(group, {}).get(marker))


def build_marker_groups(
    args: argparse.Namespace,
    child_status: dict[str, Any] | None,
) -> dict[str, dict[str, bool]]:
    groups = child_marker_hits(child_status)
    measured_boot = groups.get("measured_boot", {})
    linux_boot = groups.get("linux_boot", {})
    rse_scp = groups.get("rse_scp_handoff", {})
    probe = post_login_probe(child_status)
    platform_obs = platform_observations(args.out_dir)
    secure_obs = secure_console_observations(args.out_dir)
    primary_obs = primary_console_observations(
        args.out_dir,
        args.primary_login_prompt,
        args.primary_shell_marker,
    )
    cl1_log = runtime_engine.read_required_pass_marker_file(
        args.out_dir / CONSOLE_LOGS["si_cl1"]
    )

    groups["rse"] = {
        "tfm_bl1_1": marker_from_child(groups, "rse_boot", "Starting TF-M BL1_1"),
        "first_image_slot": marker_from_child(
            groups, "rse_boot", "Jumping to the first image slot"
        ),
        "scmi_handoff": all_hits(rse_scp),
    }
    ap_bl2_loaded = measured_boot.get("AP_BL2")
    if getattr(args, "release_rse_fw", False):
        boot = groups.get("rse_boot", {})
        groups["rse"] = {**boot, "scmi_handoff": all_hits(rse_scp)}
        ap_bl2_loaded = boot.get("signed_image_2")
        ap_boot = groups.get("ap_authenticated_boot", {})
        measured_boot = {
            "SECURE_RT_EL3": ap_boot.get("bl31_entry"),
            "SECURE_RT_EL1_SPMD": ap_boot.get("bl31_entry") and ap_boot.get("bl32_loaded"),
            "BL_33": ap_boot.get("bl31_entry") and ap_boot.get("bl33_loaded"),
        }
    groups["ap_firmware"] = {
        "ap_cpus_enabled": bool(platform_obs["ap_cpus_enabled_for_full_system"]),
        "ap_bl2": bool(ap_bl2_loaded and secure_obs["ap_bl2_console"]),
        "bl31": bool(measured_boot.get("SECURE_RT_EL3") and secure_obs["bl31_console"]),
        "optee": bool(
            measured_boot.get("SECURE_RT_EL1_SPMD") and secure_obs["optee_console"]
        ),
        "u_boot": bool(measured_boot.get("BL_33") and primary_obs["u_boot_console"]),
    }
    groups["linux"] = {
        "login_prompt": bool(linux_boot.get(args.primary_login_prompt)),
        "root_shell": bool(
            linux_boot.get(args.primary_shell_marker)
            or primary_obs["root_shell"]
            or probe.get("passed")
        ),
    }
    groups["post_login"] = {
        "probe": not args.post_login_probe or bool(probe.get("passed")),
    }
    if "linux_boot" in groups:
        groups["linux_boot"][args.primary_shell_marker] = groups["linux"][
            "root_shell"
        ]
    groups["maps_and_interrupts"] = {
        "no_unexpected_shadowed_ranges": not bool(platform_obs["unexpected_shadowed_range"]),
        "rse_scp_handoff": all_hits(rse_scp),
    }

    cl0_log = runtime_engine.read_required_pass_marker_file(
        args.out_dir / CONSOLE_LOGS["si_cl0"]
    )
    child_scp = (child_status or {}).get("scp_service_model", {})
    real_scp_cpu = (
        isinstance(child_scp, dict)
        and bool(child_scp.get("live_scp_cpu_gdb"))
        and child_scp.get("strategy") == "real-si-scp"
    )
    groups["si_cl0"] = {
        "scp_log_present": bool(cl0_log.strip()),
        **{
            name: marker in cl0_log
            for name, marker in SI_CL0_REQUIRED_MARKERS.items()
        },
        "real_scp_strategy_recorded": real_scp_cpu,
    }
    groups["si_cl1"] = {
        name: marker in cl1_log
        for name, marker in required_cl1_markers(args).items()
    }

    return groups


def missing_markers(markers: dict[str, bool]) -> list[str]:
    return [name for name, value in markers.items() if not value]


def si_error_hits(args: argparse.Namespace) -> dict[str, bool]:
    out_dir = getattr(args, "out_dir", None)
    if out_dir is None:
        return {
            name: False
            for name in (*LIVE_CL0_FAIL_PATTERNS, *LIVE_CL1_FAIL_PATTERNS)
        }
    cl0_log = runtime_engine.read_required_pass_marker_file(
        Path(out_dir) / CONSOLE_LOGS["si_cl0"]
    )
    cl1_log = runtime_engine.read_required_pass_marker_file(
        Path(out_dir) / CONSOLE_LOGS["si_cl1"]
    )
    return {
        **{
            name: pattern in cl0_log
            for name, pattern in LIVE_CL0_FAIL_PATTERNS.items()
        },
        **{
            name: pattern in cl1_log
            for name, pattern in LIVE_CL1_FAIL_PATTERNS.items()
        },
    }


def si_gate_blocker(
    args: argparse.Namespace,
    marker_groups: dict[str, dict[str, bool]],
    child_status: dict[str, Any] | None,
) -> str | None:
    if child_status and not child_status.get("passed"):
        child_blocker = child_status.get("blocker")
        if child_blocker:
            return str(child_blocker)
    error_hits = [
        name for name, hit in si_error_hits(args).items() if hit
    ]
    if error_hits:
        return "si_error:" + ",".join(error_hits)
    map_missing = missing_markers(marker_groups.get("maps_and_interrupts", {}))
    if map_missing:
        return "si_map_blocked:" + ",".join(map_missing)
    cl0_missing = missing_markers(marker_groups.get("si_cl0", {}))
    if cl0_missing:
        return "si_marker_blocked:" + ",".join(cl0_missing)
    cl1_missing = missing_markers(marker_groups.get("si_cl1", {}))
    if cl1_missing:
        return "si_marker_blocked:" + ",".join(cl1_missing)
    return None


def validation_profile_evidence(
    args: argparse.Namespace,
    child_status: dict[str, Any] | None,
) -> NormalizedResultJson | None:
    if args.validation_profile is None:
        return None
    matrix_path = (
        workspace_root()
        / "scripts/validation/validation/arm-zena-css-v2.2-non-xen.yaml"
    )
    spec = resolve_profile(args.validation_profile, matrix_path)
    outer_result = getattr(args, "validation_profile_result", None)
    if outer_result is not None:
        return outer_result
    probe = post_login_probe(child_status)
    child_result = probe.get("validation_profile_result")
    if child_result is not None:
        return child_result
    return blocked_profile_result(spec)


def validation_profile_blocker(
    args: argparse.Namespace,
    child_status: dict[str, Any] | None,
) -> str | None:
    outer_blocker = getattr(args, "validation_profile_blocker", None)
    if isinstance(outer_blocker, str):
        return outer_blocker
    child_blocker = post_login_probe(child_status).get("blocker")
    return child_blocker if isinstance(child_blocker, str) else None


def write_result(
    args: argparse.Namespace,
    artifacts: dict[str, Path],
    *,
    command: list[str],
    child_status: dict[str, Any] | None,
    child_returncode: int | None,
    blocker: str | None,
    check_only: bool,
) -> int:
    args.out_dir.mkdir(parents=True, exist_ok=True)
    timer_probe = timer_probe_evidence(args) if args.timer_probe else {"requested": False}
    if args.timer_probe and timer_probe["status"] != "pass" and not blocker:
        blocker = "timer_probe_unavailable"
    input_artifacts = {"conf": artifact_record(args.conf)}
    input_artifacts.update(
        {name: artifact_record(path) for name, path in sorted(artifacts.items())}
    )
    if os.environ.get("QBOX_APOLLO_NVME_IMAGE"):
        input_artifacts["nvme"] = artifact_record(Path(os.environ["QBOX_APOLLO_NVME_IMAGE"]))
    marker_groups = build_marker_groups(args, child_status)
    si_errors = si_error_hits(args)
    platform_obs = platform_observations(args.out_dir)
    secure_obs = secure_console_observations(args.out_dir)
    primary_obs = primary_console_observations(
        args.out_dir,
        args.primary_login_prompt,
        args.primary_shell_marker,
    )
    profile_result = validation_profile_evidence(args, child_status)
    profile_blocker = validation_profile_blocker(args, child_status)
    safety_diagnostics = safety_diagnostics_compatibility(
        profile_result,
        requested=bool(args.safety_diagnostics_probe),
    )
    if (
        profile_result is not None
        and profile_result["verdict"] != "PASS"
        and not check_only
        and not args.build_only
        and not blocker
    ):
        blocker = profile_blocker or (
            "validation_profile_failed:" + args.validation_profile
        )
    gate_blocker = None
    if not check_only and not args.build_only and not args.uboot_only:
        gate_blocker = si_gate_blocker(args, marker_groups, child_status)
    if not blocker and gate_blocker:
        blocker = gate_blocker
    xen_boot = None
    if getattr(args, "xen_domains", False) and not check_only and not args.build_only:
        xen_boot = xen_validation.boot_evidence(
            runtime_engine.read_required_pass_marker_file(args.out_dir / CONSOLE_LOGS["primary_console"])
        )
        if not xen_boot["passed"] and not blocker:
            blocker = "xen_boot_missing:" + ",".join(xen_boot["missing"])
    gates = gate_status(
        args=args,
        child_status=child_status,
        blocker=blocker,
        check_only=check_only,
    )
    passed = bool(
        not blocker and (check_only or args.build_only or (child_status or {}).get("passed"))
    )
    if (check_only or args.build_only) and not blocker:
        passed = True
    if blocker:
        passed = False

    console_logs = {
        name: str((args.out_dir / filename).resolve())
        for name, filename in CONSOLE_LOGS.items()
    }
    mhu_trace_logs = {
        "ap_si": str((args.out_dir / "ap-si-mhuv3-trace.log").resolve()),
        "si_cl1": str((args.out_dir / "si-cl1-mhuv3-trace.log").resolve()),
    }
    qbox_performance_options = {
        "rse_hotpath_accel": bool(args.rse_hotpath_accel),
        "rse_bl2_libc_hotpath": bool(args.rse_bl2_libc_hotpath),
        "rse_lms_accel": bool(args.rse_lms_accel),
        "rse_bl2_load_accel": bool(args.rse_bl2_load_accel),
        "rse_bl2_boot_enc_accel": bool(args.rse_bl2_boot_enc_accel),
        "rse_bl2_img_hash_accel": bool(args.rse_bl2_img_hash_accel),
        "rse_bl2_verify_sig_accel": bool(args.rse_bl2_verify_sig_accel),
        "rse_bl2_delay_accel": bool(args.rse_bl2_delay_accel),
        "cc3xx_qemu_native_backend": bool(args.cc3xx_qemu_native_backend),
        "rse_fast_boot_aliases": bool(args.rse_fast_boot_aliases),
        "rse_fast_boot_sram_dmi": bool(args.rse_fast_boot_sram_dmi),
    }
    status: dict[str, Any] = {
        "passed": passed,
        "pass_mode": (child_status or {}).get("pass_mode"),
        "verdict": "pass" if passed else ("blocked" if blocker else "fail"),
        "boot_mode": "apollo-full-system",
        "validation_scope": ("xen-domains" if getattr(args, "xen_domains", False)
                             else "uboot-only" if args.uboot_only else "full-system"),
        **({"xen_boot": xen_boot} if xen_boot is not None else {}),
        "safety_island_topology": "full-system",
        "qemu_platform_params": full_system_platform_params(args),
        "si_cl1_boot": getattr(args, "si_cl1_boot", {"status": "NOT_EVALUATED"}),
        "ap_tcg_mode": effective_platform_param(
            args,
            "platform.ap_qemu_inst.tcg_mode",
            "QBOX_APOLLO_FULL_AP_TCG_MODE",
            "MULTI",
        ).upper(),
        "si_cl0_tcg_mode": effective_platform_param(
            args,
            "platform.si_cl0_qemu_inst.tcg_mode",
            "QBOX_APOLLO_FULL_SI_CL0_TCG_MODE",
            "MULTI",
        ).upper(),
        "si_cl1_tcg_mode": effective_platform_param(
            args,
            "platform.si_cl1_qemu_inst.tcg_mode",
            "QBOX_APOLLO_FULL_SI_CL1_TCG_MODE",
            "MULTI",
        ).upper(),
        "si_cl1_sync_policy": effective_platform_param(
            args,
            "platform.si_cl1_qemu_inst.sync_policy",
            "QBOX_APOLLO_FULL_SI_CL1_SYNC_POLICY",
            "multithread-freerunning",
        ),
        "smmu_backend": args.smmu_backend,
        "rse_flash_backend": args.rse_flash_backend,
        "mhu_backend": "systemc-mhu320ae",
        "qbox_conf": str(args.conf),
        "qbox_build_dir": str(args.qbox_build_dir),
        "qbox_executable": str((args.qbox_build_dir / "platforms-vp").resolve()),
        "qbox_performance_preset": args.qbox_performance_preset,
        "qbox_performance_options": qbox_performance_options,
        "rse_otp_auto_provision": getattr(
            args,
            "rse_otp_auto_provision",
            {"enabled": False, "requested": False},
        ),
        "range_limited_flash_dmi": args.range_limited_flash_dmi,
        "live_trace": args.live_trace,
        "timer_probe": timer_probe,
        "safety_diagnostics_probe": safety_diagnostics,
        "validation_profile": profile_result,
        "assertions": (
            profile_result["assertions"] if profile_result is not None else []
        ),
        "completion_gates": gates,
        "input_artifacts": input_artifacts,
        "runtime_artifacts": (child_status or {}).get("runtime_artifacts", {}),
        "rse_flash_state": (child_status or {}).get(
            "rse_flash_state", {"enabled": False, "action": "ephemeral"}
        ),
        "console_logs": console_logs,
        "mhu_trace_logs": mhu_trace_logs,
        "platform_stdout_log": console_logs["platform"],
        "platform_observations": platform_obs,
        "secure_console_observations": secure_obs,
        "primary_console_observations": primary_obs,
        "marker_groups": marker_groups,
        "si_error_hits": si_errors,
        "first_failing_marker": (
            None if check_only or args.build_only else first_failing_marker(marker_groups)
        ),
        "post_login_probe": post_login_probe(child_status),
        "rse_boot_timing_profile": child_rse_boot_timing_profile(child_status),
        **child_runtime_evidence(child_status),
        "cc3xx_stats": (child_status or {}).get("cc3xx_stats"),
        "qbox_perf_profile": (child_status or {}).get("qbox_perf_profile"),
        "completion_gate_blocker": gate_blocker,
        "child_scp_runtime": (child_status or {}).get("scp_service_model"),
        "blocker": blocker or (child_status or {}).get("blocker"),
        "child_result": str((args.out_dir / RD_ASPEN_CHILD_RESULT).resolve())
        if child_status
        else None,
        "child_status": child_status or {},
        "child_returncode": child_returncode,
        "command": command,
        "child_environment": full_system_child_environment(args),
        "monitor": {
            "enabled": args.monitor,
            "port": args.monitor_port,
            "url": (
                f"http://127.0.0.1:{args.monitor_port}/"
                if args.monitor
                else None
            ),
        },
        "si_cl0_command_transport": getattr(
            args,
            "si_cl0_command_transport",
            {
                "schema_version": 1,
                "requested": bool(args.si_cl0_command),
                "fifo_path": str(si_cl0_uart_fifo_path(args)),
                "fifo_created_before_child": False,
                "stale_fifo_removed": False,
                "fifo_cleaned": True,
                "child_pid": None,
                "child_returncode": None,
                "cancelled": False,
                "commands": [],
            },
        ),
        "runner_argv": sys.argv,
    }

    result_path = args.out_dir / "result.json"
    summary_path = args.out_dir / "summary.txt"
    result_path.write_text(json.dumps(status, indent=2, sort_keys=True) + "\n")
    lines = [
        f"passed: {status['passed']}",
        f"verdict: {status['verdict']}",
        f"boot_mode: {status['boot_mode']}",
        f"validation_scope: {status['validation_scope']}",
        f"safety_island_topology: {status['safety_island_topology']}",
        f"ap_tcg_mode: {status['ap_tcg_mode']}",
        f"si_cl0_tcg_mode: {status['si_cl0_tcg_mode']}",
        f"si_cl1_tcg_mode: {status['si_cl1_tcg_mode']}",
        f"si_cl1_sync_policy: {status['si_cl1_sync_policy']}",
        f"smmu_backend: {status['smmu_backend']}",
        f"mhu_backend: {status['mhu_backend']}",
        f"qbox_performance_preset: {status['qbox_performance_preset']}",
        "qbox_performance_options: "
        + json.dumps(status["qbox_performance_options"], sort_keys=True),
        "rse_otp_auto_provision: "
        + json.dumps(status["rse_otp_auto_provision"], sort_keys=True),
        "rse_flash_state: "
        + json.dumps(status["rse_flash_state"], sort_keys=True),
        f"range_limited_flash_dmi: {status['range_limited_flash_dmi']}",
        f"live_trace: {status['live_trace']}",
        "monitor: " + (status["monitor"]["url"] or "disabled"),
        f"blocker: {status['blocker'] or 'none'}",
        "safety_diagnostics_probe: "
        + json.dumps(status["safety_diagnostics_probe"], sort_keys=True),
        "rse_boot_timing_profile: "
        + json.dumps(status["rse_boot_timing_profile"], sort_keys=True),
        "completion_gates:",
        *[f"  - {gate}: {verdict}" for gate, verdict in gates.items()],
        f"qbox_conf: {args.conf}",
        f"qbox_build_dir: {args.qbox_build_dir}",
        f"qbox_executable: {(args.qbox_build_dir / 'platforms-vp').resolve()}",
        "input_artifacts:",
        *[
            f"  - {name}: {record['path']} exists={record['exists']} size={record['size']}"
            for name, record in input_artifacts.items()
        ],
        "console_logs:",
        *[f"  - {name}: {path}" for name, path in console_logs.items()],
    ]
    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(args.out_dir)
    print(summary_path)
    print(result_path)
    return 0 if passed else 1


def first_failing_marker(marker_groups: Any) -> str | None:
    if not isinstance(marker_groups, dict):
        return None
    ordered_groups = [
        group for group in MARKER_GROUP_PRIORITY if group in marker_groups
    ]
    ordered_groups.extend(
        group for group in marker_groups if group not in set(ordered_groups)
    )
    for group in ordered_groups:
        hits = marker_groups.get(group)
        if not isinstance(hits, dict):
            continue
        for marker, hit in hits.items():
            if not hit:
                return f"{group}:{marker}"
    return None


def copy_child_logs(args: argparse.Namespace) -> None:
    aliases = {
        "qbox-platform.log": "qbox-platform.log",
        "qbox-rse.log": "qbox-rse.log",
        "qbox-secure-console.log": "qbox-secure-console.log",
        "qbox-primary-console.log": "qbox-primary-console.log",
    }
    for src_name, dst_name in aliases.items():
        src = args.out_dir / src_name
        dst = args.out_dir / dst_name
        if src.exists() and src != dst:
            shutil.copy2(src, dst)


def clear_run_outputs(out_dir: Path) -> None:
    stale_files = {
        "result.json",
        "summary.txt",
        RD_ASPEN_CHILD_RESULT,
        "rd-aspen-summary.txt",
        "comparison.json",
        "map-comparison.json",
        "coverage-audit.json",
        "final-verification.json",
        "ap-si-mhuv3-trace.log",
        "si-cl1-mhuv3-trace.log",
        "si-cl0-pc-trace.log",
        "post-login-probe-actions.log",
        runtime_engine.RSE_FLASH_STATE_STATUS_FILE,
    }
    stale_files.update(CONSOLE_LOGS.values())
    stale_files.add("qbox-scp.log")
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in stale_files:
        (out_dir / name).unlink(missing_ok=True)


def write_blocker_logs(args: argparse.Namespace, blocker: str) -> None:
    for name, filename in CONSOLE_LOGS.items():
        write_text(
            args.out_dir / filename,
            "Apollo full-system QBox run did not start.\n"
            f"console: {name}\n"
            f"blocker: {blocker}\n",
        )


def wait_for_keep_running_child_pass(
    args: argparse.Namespace,
    proc: subprocess.Popen[bytes],
    command: list[str],
) -> int:
    start = time.monotonic()
    result_path = args.out_dir / RD_ASPEN_CHILD_RESULT
    while True:
        child_status = read_json(result_path)
        if child_status.get("passed"):
            return 0

        rc = proc.poll()
        if rc is not None:
            if not result_path.exists():
                write_keep_running_child_result(
                    args,
                    command,
                    child_returncode=rc,
                    blocker=f"child_failed:{rc}",
                )
            return rc

        if not child_status:
            synthesized = synthesize_keep_running_child_status(
                args, command, child_returncode=None,
            )
            if synthesized.get("passed"):
                result_path.write_text(json.dumps(synthesized, indent=2, sort_keys=True) + "\n",
                                       encoding="utf-8")
                return 0

        if args.timeout > 0 and time.monotonic() - start >= args.timeout:
            proc.terminate()
            try:
                rc = proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                rc = proc.wait(timeout=10)
            write_keep_running_child_result(
                args,
                command,
                child_returncode=rc,
                blocker="child_keep_running_timeout",
            )
            return rc if rc else 1

        time.sleep(0.2)


def env_or_default(name: str, default: str) -> str:
    return os.environ.get(name) or default


def si_cl0_uart_fifo_path(args: argparse.Namespace) -> Path:
    return (args.out_dir / "si-cl0-uart-input.fifo").resolve()


def si_cl0_command_payload(command: str) -> bytes:
    if re.fullmatch(r"[\x20-\x7e]{1,512}", command) is None:
        raise SiCl0CommandValidationError(
            "SI0 commands must be 1-512 printable ASCII bytes without line breaks"
        )
    return b"\x05" + command.encode("ascii") + b"\n\x04"


def utc_timestamp() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat()


def terminate_process_group(proc: subprocess.Popen[bytes]) -> int:
    returncode = proc.poll()
    if returncode is not None:
        return returncode
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        return proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        return proc.wait(timeout=5)
    except ProcessLookupError:
        return proc.wait(timeout=5)


def write_si_cl0_command(
    args: argparse.Namespace,
    proc: subprocess.Popen[bytes],
    command: str,
) -> SiCl0CommandRecord:
    fifo_path = si_cl0_uart_fifo_path(args)
    timeout_seconds = args.si_cl0_command_timeout
    payload = si_cl0_command_payload(command)
    command_bytes = command.encode("ascii")
    record: SiCl0CommandRecord = {
        "command": command,
        "sha256": hashlib.sha256(command_bytes).hexdigest(),
        "raw_uart_sha256": hashlib.sha256(payload).hexdigest(),
        "started_at": utc_timestamp(),
        "done_at": None,
        "exit_at": None,
        "timed_out": False,
        "timeout_seconds": timeout_seconds,
        "transport_returncode": 1,
        "bytes_sent": 0,
    }
    deadline = time.monotonic() + timeout_seconds
    writer_fd: int | None = None
    while writer_fd is None:
        child_returncode = proc.poll()
        if child_returncode is not None:
            record["transport_returncode"] = 125
            return record
        try:
            writer_fd = os.open(fifo_path, os.O_WRONLY | os.O_NONBLOCK)
        except OSError as error:
            if error.errno != errno.ENXIO:
                raise
            if time.monotonic() >= deadline:
                record["timed_out"] = True
                record["transport_returncode"] = 124
                return record
            time.sleep(0.01)

    try:
        entered = os.write(writer_fd, b"\x05")
        command_sent = os.write(writer_fd, command_bytes + b"\n")
        record["done_at"] = utc_timestamp()
        exited = os.write(writer_fd, b"\x04")
        record["exit_at"] = utc_timestamp()
        record["bytes_sent"] = entered + command_sent + exited
        record["transport_returncode"] = 0
    except BlockingIOError:
        record["timed_out"] = time.monotonic() >= deadline
        record["transport_returncode"] = 124 if record["timed_out"] else 1
    finally:
        os.close(writer_fd)
    return record


def si0_profile_command_record(command: str, timeout: float) -> SiCl0CommandRecord:
    payload = si_cl0_command_payload(command)
    timestamp = utc_timestamp()
    return {
        "command": command,
        "sha256": hashlib.sha256(command.encode("ascii")).hexdigest(),
        "raw_uart_sha256": hashlib.sha256(payload).hexdigest(),
        "started_at": timestamp,
        "done_at": timestamp,
        "exit_at": timestamp,
        "timed_out": False,
        "timeout_seconds": timeout,
        "transport_returncode": 0,
        "bytes_sent": len(payload),
    }


def run_child_with_live_si0_profile(
    args: argparse.Namespace,
    command: list[str],
    env: dict[str, str],
) -> int:
    spec = resolve_profile(
        args.validation_profile,
        workspace_root()
        / "scripts/validation/validation/arm-zena-css-v2.2-non-xen.yaml",
    )
    pipes = profile_pipes(spec, args.out_dir)
    fifo_path = si_cl0_uart_fifo_path(args)
    stale_fifo_removed = False
    try:
        existing_mode = fifo_path.lstat().st_mode
    except FileNotFoundError:
        existing_mode = None
    if existing_mode is not None:
        if not stat.S_ISFIFO(existing_mode):
            raise SiCl0CommandValidationError(
                f"refusing to replace non-FIFO SI0 UART input: {fifo_path}"
            )
        fifo_path.unlink()
        stale_fifo_removed = True
    receipt: SiCl0TransportReceipt = {
        "schema_version": 1,
        "requested": True,
        "fifo_path": str(fifo_path),
        "fifo_created_before_child": True,
        "stale_fifo_removed": stale_fifo_removed,
        "fifo_cleaned": False,
        "child_pid": None,
        "child_returncode": None,
        "cancelled": False,
        "commands": [],
    }
    args.si_cl0_command_transport = receipt
    # The runtime owns the AP boot gate, while this process owns SI0 profile
    # completion. Keep the runtime alive after AP readiness until both pass.
    # A new filename for every launch prevents stale PASS evidence releasing it.
    completion_path = args.out_dir / f"si0-profile-{uuid.uuid4().hex}.complete"
    completion_marker = "SI0_PROFILE_PASS"
    receipt["completion_gate"] = {
        "path": str(completion_path), "released": False, "cleaned": False,
    }
    child_env = env.copy()
    proc: subprocess.Popen[bytes] | None = None
    session: LiveProfileSession | None = None
    previous_sigterm = signal.getsignal(signal.SIGTERM)

    def handle_sigterm(signum: int, _frame: FrameType | None) -> None:
        raise SiCl0TransportSignal(signum)

    signal.signal(signal.SIGTERM, handle_sigterm)
    try:
        with (
            completion_path.open("x", encoding="utf-8") as completion_file,
            managed_profile_writers(pipes, WriterOwner.OUTER_CHILD) as writers,
        ):
            active_session = start_live_profile(spec, writers, now=time.monotonic())
            session = active_session
            if active_session.state.phase == "blocked":
                receipt["validation_profile_result"] = (
                    active_session.state.result or blocked_profile_result(spec)
                )
                return 1
            for key, value in profile_environment(pipes):
                child_env[key] = value
            command.extend([
                "--required-pass-marker", str(completion_path), completion_marker,
            ])
            proc = subprocess.Popen(
                command,
                cwd=workspace_root(),
                env=child_env,
                start_new_session=True,
            )
            receipt["child_pid"] = proc.pid
            while active_session.state.phase == "running":
                previous_state = active_session.state
                child_returncode = proc.poll()
                console = runtime_engine.read_required_pass_marker_file(
                    args.out_dir / CONSOLE_LOGS["si_cl0"]
                )
                snapshot = ConsoleSnapshot(
                    si0=runtime_engine.clean_text(console),
                )
                active_session = drive_live_profile(
                    active_session,
                    snapshot,
                    now=time.monotonic(),
                )
                if (
                    child_returncode is not None
                    and active_session.state.phase == "running"
                ):
                    active_session = drive_live_profile(
                        active_session,
                        ConsoleSnapshot(
                            si0=snapshot.si0,
                            eof=spec.required_consoles,
                        ),
                        now=time.monotonic(),
                    )
                if (
                    active_session.state.command_sent
                    and (
                        not previous_state.command_sent
                        or active_session.state.next_step != previous_state.next_step
                    )
                ):
                    step = spec.steps[active_session.state.next_step]
                    receipt["commands"].append(
                        si0_profile_command_record(
                            step.command,
                            step.timeout_s,
                        )
                    )
                session = active_session
                if active_session.state.phase == "running":
                    time.sleep(0.01)
            receipt["validation_profile_result"] = (
                active_session.state.result or blocked_profile_result(spec)
            )
            args.validation_profile_result = receipt["validation_profile_result"]
            receipt["profile_blocker"] = active_session.state.blocker
            args.validation_profile_blocker = active_session.state.blocker
            receipt["profile_cleanup"] = (
                {
                    "passed": active_session.state.cleanup.passed,
                    "detail": active_session.state.cleanup.detail,
                }
                if active_session.state.cleanup is not None
                else {"passed": False, "detail": "missing_cleanup_receipt"}
            )
            if active_session.state.phase != "passed":
                if proc.poll() is None:
                    receipt["child_returncode"] = terminate_process_group(proc)
                return 124 if "timeout" in str(active_session.state.blocker) else 1
            completion_file.write(completion_marker + "\n")
            completion_file.flush()
            receipt["completion_gate"]["released"] = True
            child_returncode = proc.wait()
            receipt["child_returncode"] = child_returncode
            return child_returncode
    except (KeyboardInterrupt, SiCl0TransportSignal):
        receipt["cancelled"] = True
        if proc is not None:
            receipt["child_returncode"] = terminate_process_group(proc)
        return 130
    finally:
        signal.signal(signal.SIGTERM, previous_sigterm)
        if proc is not None and proc.poll() is None:
            receipt["child_returncode"] = terminate_process_group(proc)
        if session is not None and session.state.phase == "running":
            cleanup_session = abort_live_profile(
                session,
                "profile_runtime_incomplete",
            )
            session = cleanup_session
            receipt["validation_profile_result"] = (
                cleanup_session.state.result or blocked_profile_result(spec)
            )
            args.validation_profile_result = receipt["validation_profile_result"]
            receipt["profile_blocker"] = cleanup_session.state.blocker
            args.validation_profile_blocker = cleanup_session.state.blocker
            receipt["profile_cleanup"] = (
                {
                    "passed": cleanup_session.state.cleanup.passed,
                    "detail": cleanup_session.state.cleanup.detail,
                }
                if cleanup_session.state.cleanup is not None
                else {"passed": False, "detail": "missing_cleanup_receipt"}
            )
        receipt["fifo_cleaned"] = not fifo_path.exists()
        completion_path.unlink(missing_ok=True)
        receipt["completion_gate"]["cleaned"] = True


def run_child_with_si_cl0_transport(
    args: argparse.Namespace,
    command: list[str],
    env: dict[str, str],
) -> int:
    if getattr(args, "validation_profile", None) is not None:
        return run_child_with_live_si0_profile(args, command, env)
    for si_command in args.si_cl0_command:
        si_cl0_command_payload(si_command)

    fifo_path = si_cl0_uart_fifo_path(args)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stale_fifo_removed = False
    try:
        existing_mode = fifo_path.lstat().st_mode
    except FileNotFoundError:
        existing_mode = None
    if existing_mode is not None:
        if not stat.S_ISFIFO(existing_mode):
            raise SiCl0CommandValidationError(
                f"refusing to replace non-FIFO SI0 UART input: {fifo_path}"
            )
        fifo_path.unlink()
        stale_fifo_removed = True
    os.mkfifo(fifo_path, mode=0o600)
    receipt: SiCl0TransportReceipt = {
        "schema_version": 1,
        "requested": True,
        "fifo_path": str(fifo_path),
        "fifo_created_before_child": True,
        "stale_fifo_removed": stale_fifo_removed,
        "fifo_cleaned": False,
        "child_pid": None,
        "child_returncode": None,
        "cancelled": False,
        "commands": [],
    }
    args.si_cl0_command_transport = receipt
    child_env = env.copy()
    child_env["QBOX_APOLLO_FULL_SI_CL0_UART_READ_FILE"] = str(fifo_path)
    proc: subprocess.Popen[bytes] | None = None
    previous_sigterm = signal.getsignal(signal.SIGTERM)

    def handle_sigterm(signum: int, _frame: FrameType | None) -> None:
        raise SiCl0TransportSignal(signum)

    signal.signal(signal.SIGTERM, handle_sigterm)
    try:
        proc = subprocess.Popen(
            command,
            cwd=workspace_root(),
            env=child_env,
            start_new_session=True,
        )
        receipt["child_pid"] = proc.pid
        for si_command in args.si_cl0_command:
            command_record = write_si_cl0_command(
                args,
                proc,
                si_command,
            )
            receipt["commands"].append(command_record)
            if command_record["transport_returncode"] != 0:
                receipt["child_returncode"] = terminate_process_group(proc)
                return command_record["transport_returncode"]

        child_returncode = proc.wait()
        receipt["child_returncode"] = child_returncode
        return child_returncode
    except (KeyboardInterrupt, SiCl0TransportSignal):
        receipt["cancelled"] = True
        if proc is not None:
            receipt["child_returncode"] = terminate_process_group(proc)
        return 130
    finally:
        signal.signal(signal.SIGTERM, previous_sigterm)
        if proc is not None and proc.poll() is None:
            receipt["child_returncode"] = terminate_process_group(proc)
        fifo_path.unlink(missing_ok=True)
        receipt["fifo_cleaned"] = True


def full_system_child_environment(
    args: argparse.Namespace,
) -> dict[str, str]:
    environment = {}
    for name in ("QBOX_APOLLO_PCIE_BIFURCATION", "QBOX_APOLLO_PCIE_TEST_ENDPOINTS",
                 "QBOX_APOLLO_PCIE_IRQ_TEST", "QBOX_APOLLO_PCIE_EP_LOOPBACK",
                 "QBOX_APOLLO_NVME_IMAGE", "QBOX_APOLLO_NVME_SERIAL"):
        if name in os.environ:
            environment[name] = os.environ[name]
    if args.monitor:
        environment["QBOX_APOLLO_MONITOR"] = "true"
        environment["QBOX_APOLLO_MONITOR_PORT"] = str(args.monitor_port)
        environment["QBOX_APOLLO_MONITOR_BIND_ADDRESS"] = "127.0.0.1"
    if args.si_cl0_command:
        environment["QBOX_APOLLO_FULL_SI_CL0_UART_READ_FILE"] = str(
            si_cl0_uart_fifo_path(args)
        )
    return environment


def full_system_platform_params(args: argparse.Namespace) -> list[str]:
    params = list(args.platform_param)
    explicit_keys = {param.partition("=")[0] for param in params}
    defaults = []
    # LCM updates OTP immediately. Keep the matching flash writes on process exit.
    defer_flash = "platform.rse_boot_flash.defer_backing_write"
    if (getattr(args, "rse_flash_state", None) and args.release_rse_fw
            and args.rse_flash_backend == "systemc-strata" and not args.build_only
            and defer_flash not in explicit_keys):
        defaults.append(f"{defer_flash}=false")
    for key, selection in getattr(args, "si_cl1_boot", {}).get("cpus", {}).items():
        if key not in explicit_keys:
            defaults.append(f"{key}={selection['value']}")
    for key, env_name, default in (
        *FULL_SYSTEM_AP_QEMU_DEFAULTS,
        *FULL_SYSTEM_RSE_QEMU_DEFAULTS,
        *FULL_SYSTEM_SI_SPLIT_QEMU_DEFAULTS,
    ):
        if args.build_only:
            continue
        if key not in explicit_keys:
            defaults.append(f"{key}={env_or_default(env_name, default)}")
    return defaults + params


def effective_platform_param(
    args: argparse.Namespace, key: str, env_name: str, default: str
) -> str:
    prefix = key + "="
    for param in reversed(args.platform_param):
        if param.startswith(prefix):
            return param[len(prefix) :]
    return env_or_default(env_name, default)


def child_command(args: argparse.Namespace, artifacts: dict[str, Path]) -> list[str]:
    root = workspace_root()
    cmd = [
        sys.executable,
        str(root / "scripts/run/run_qbox_apollo_fvp_full.py"),
        "--runtime-child",
        "--conf",
        str(args.conf),
        "--rse-rom",
        str(artifacts["rse_rom"]),
        "--rse-flash",
        str(artifacts["rse_flash"]),
        "--rse-otp",
        str(artifacts["rse_otp"]),
        "--ap-flash",
        str(artifacts["ap_flash"]),
        "--rootfs",
        str(artifacts["rootfs"]),
        "--ap-dtb",
        str(artifacts["ap_dtb"]),
        "--efi-capsule-disk",
        str(artifacts["efi_capsule_disk"]),
        "--provisioning-bundle",
        str(artifacts["provisioning_bundle"]),
        "--out-dir",
        str(args.out_dir),
        "--timeout",
        str(args.timeout),
        "--jobs",
        str(args.jobs),
        "--qbox-build-dir",
        str(args.qbox_build_dir),
        "--scp-strategy",
        "real-si-scp",
        "--smmu-backend",
        args.smmu_backend,
        "--rootfs-bootargs-profile",
        args.rootfs_bootargs_profile,
        "--rootfs-maxcpus",
        str(expected_ap_cpus()),
        "--primary-login-prompt",
        args.primary_login_prompt,
        "--primary-shell-marker",
        args.primary_shell_marker,
        "--primary-shell-prompt-re",
        args.primary_shell_prompt_re,
    ]
    stats_interval = qbox_load_stats.interval_from_args(args)
    if stats_interval is not None:
        cmd.extend(["--stats-interval", str(stats_interval)])
    if args.skip_build:
        cmd.append("--skip-build")
    for name in ("ap_bl2_elf", "rse_bl1_2_elf", "rse_bl2_elf"):
        if not args.release_rse_fw or getattr(args, name) is not None:
            cmd.extend(["--" + name.replace("_", "-"), str(artifacts[name])])
    if args.release_rse_fw:
        cmd.append("--release-rse-fw")
    if args.rse_flash_state is not None:
        cmd.extend(["--rse-flash-state", str(args.rse_flash_state)])
    if args.reset_rse_flash_state:
        cmd.append("--reset-rse-flash-state")
    cmd.extend(["--rse-flash-backend", args.rse_flash_backend])
    if args.no_copy_writable_flash:
        cmd.append("--no-copy-writable-flash")
    if args.range_limited_flash_dmi:
        cmd.append("--range-limited-flash-dmi")
    else:
        cmd.append("--no-range-limited-flash-dmi")
    if args.cc3xx_stats:
        cmd.append("--cc3xx-stats")
        cmd.extend(["--cc3xx-stats-interval", str(args.cc3xx_stats_interval)])
    if args.qbox_perf_profile:
        cmd.append("--qbox-perf-profile")
        cmd.extend([
            "--qbox-perf-profile-interval",
            str(args.qbox_perf_profile_interval),
        ])
    if args.rse_hotpath_accel:
        cmd.append("--rse-hotpath-accel")
        cmd.extend(["--rse-hotpath-max-bytes", str(args.rse_hotpath_max_bytes)])
    if args.rse_hotpath_memcpy_addr is not None:
        cmd.extend(["--rse-hotpath-memcpy-addr", hex(args.rse_hotpath_memcpy_addr)])
    if args.rse_hotpath_memset_addr is not None:
        cmd.extend(["--rse-hotpath-memset-addr", hex(args.rse_hotpath_memset_addr)])
    if args.rse_bl2_libc_hotpath:
        cmd.append("--rse-bl2-libc-hotpath")
    if args.rse_lms_accel:
        cmd.append("--rse-lms-accel")
        cmd.extend(["--rse-lms-max-data-bytes", str(args.rse_lms_max_data_bytes)])
    if args.rse_lms_verify_addr is not None:
        cmd.extend(["--rse-lms-verify-addr", hex(args.rse_lms_verify_addr)])
    if args.rse_bl2_load_accel:
        cmd.append("--rse-bl2-load-accel")
        cmd.extend([
            "--rse-bl2-load-accel-max-bytes",
            str(args.rse_bl2_load_accel_max_bytes),
        ])
    if args.rse_bl2_boot_enc_accel:
        cmd.append("--rse-bl2-boot-enc-accel")
    if args.rse_bl2_img_hash_accel:
        cmd.append("--rse-bl2-img-hash-accel")
        cmd.extend([
            "--rse-bl2-img-hash-max-bytes",
            str(args.rse_bl2_img_hash_max_bytes),
            "--rse-bl2-img-hash-max-seed-bytes",
            str(args.rse_bl2_img_hash_max_seed_bytes),
        ])
    if args.rse_bl2_verify_sig_accel:
        cmd.append("--rse-bl2-verify-sig-accel")
        cmd.extend([
            "--rse-bl2-verify-sig-max-key-bytes",
            str(args.rse_bl2_verify_sig_max_key_bytes),
            "--rse-bl2-verify-sig-max-sig-bytes",
            str(args.rse_bl2_verify_sig_max_sig_bytes),
        ])
    if args.rse_bl2_verify_sig_skip:
        cmd.append("--rse-bl2-verify-sig-skip")
    if args.rse_bl2_delay_accel:
        cmd.append("--rse-bl2-delay-accel")
        cmd.extend([
            "--rse-bl2-delay-max-cycles",
            str(args.rse_bl2_delay_max_cycles),
            "--rse-bl2-delay-expected-hits",
            str(args.rse_bl2_delay_expected_hits),
        ])
    if args.cc3xx_status_read_fastpath:
        cmd.append("--cc3xx-status-read-fastpath")
    if args.cc3xx_qemu_native_backend:
        cmd.append("--cc3xx-qemu-native-backend")
    if args.cc3xx_local_mmio_fastpath:
        cmd.append("--cc3xx-local-mmio-fastpath")
    if args.rse_fast_boot_aliases:
        cmd.append("--rse-fast-boot-aliases")
    if args.rse_fast_boot_sram_dmi:
        cmd.append("--rse-fast-boot-sram-dmi")
    if getattr(args, "provision_blank_rse_otp", False):
        cmd.append("--allow-blank-rse-otp")
        if args.release_rse_fw:
            cmd.append("--provision-rse-only")
    if args.post_login_probe and not args.uboot_only:
        cmd.append("--post-login-probe")
    if args.dwc_peripheral_probe and not args.uboot_only:
        cmd.append("--dwc-peripheral-probe")
    if (
        args.validation_profile is not None
        and not args.uboot_only
        and not args.si_cl0_command
    ):
        cmd.extend(["--validation-profile", args.validation_profile])
    if args.pfdi_probe and not args.uboot_only:
        cmd.append("--pfdi-probe")
    if args.pfdi_si_cl1_probe and not args.uboot_only:
        cmd.append("--pfdi-si-cl1-probe")
    if args.ras_cpu_probe and not args.uboot_only:
        cmd.append("--ras-cpu-probe")
    if args.primary_operation_manifest is not None and not args.uboot_only:
        cmd.extend([
            "--primary-operation-manifest",
            str(args.primary_operation_manifest),
            "--primary-operation-schema",
            str(args.primary_operation_schema),
            "--primary-operation-module-path",
            str(args.primary_operation_module_path),
        ])
    if not args.uboot_only:
        cl1_log = (args.out_dir / "qbox-safety-island-cl1.log").resolve()
        for marker in required_cl1_markers(args).values():
            cmd.extend(["--required-pass-marker", str(cl1_log), marker])
    if getattr(args, "xen_domains", False):
        primary = (args.out_dir / CONSOLE_LOGS["primary_console"]).resolve()
        for marker in xen_validation.CHILD_PASS_MARKERS:
            cmd.extend(["--required-pass-marker", str(primary), marker])
    if args.keep_running_after_pass:
        cmd.append("--keep-running-after-pass")
    if args.build_only:
        cmd.append("--check-only")
    if args.host_gdb_script is not None:
        cmd.extend(["--host-gdb-script", str(args.host_gdb_script)])
    if args.ignore_fail_patterns:
        cmd.append("--ignore-fail-patterns")
    for param in full_system_platform_params(args):
        cmd.extend(["--platform-param", param])
    return cmd


def run_child(args: argparse.Namespace, artifacts: dict[str, Path]) -> tuple[int, list[str]]:
    cmd = child_command(args, artifacts)
    clear_run_outputs(args.out_dir)
    (args.out_dir / "si-cl1-boot.json").write_text(
        json.dumps(getattr(args, "si_cl1_boot", {}), indent=2) + "\n", encoding="utf-8")
    print("Resolved SI1 boot: " + json.dumps(getattr(args, "si_cl1_boot", {}), sort_keys=True),
          flush=True)
    print("+ " + " ".join(cmd), flush=True)
    env = os.environ.copy()
    env["QBOX_BUILD_DIR"] = str(args.qbox_build_dir)
    env["QBOX_PLATFORM_BUILD_DIR"] = str(args.qbox_build_dir)
    env.update(full_system_child_environment(args))
    if args.timer_probe:
        env["QBOX_APOLLO_TIMER_SNAPSHOT"] = "1"
        env["QBOX_APOLLO_TIMER_SNAPSHOT_RUN_ID"] = args.timer_probe_run_id
        env["QBOX_APOLLO_TIMER_SNAPSHOT_TIME_NS"] = str(args.timer_snapshot_time_ns)
        env["QBOX_APOLLO_TIMER_SNAPSHOT_INTERVAL_NS"] = str(args.timer_snapshot_interval_ns)
        env["QBOX_APOLLO_TIMER_SNAPSHOT_PATH"] = str(
            (args.out_dir / "timer-snapshot.json").resolve()
        )
    if not args.build_only:
        # Full-system runtime evidence must include the AP firmware/Linux path.
        # The reused RSE child runner only enables AP CPUs for probe-oriented
        # runs by default, which is useful for RSE-only diagnostics but is not
        # a valid Apollo full-system runtime shape.
        env["QBOX_RDASPEN_ENABLE_AP_CPUS"] = "true"
    env["QBOX_APOLLO_FULL_SI_CL0_IMAGE"] = str(artifacts["si_cl0_image"])
    env["QBOX_APOLLO_FULL_SI_CL0_LOG"] = str(
        (args.out_dir / "qbox-safety-island-cl0.log").resolve()
    )
    env["QBOX_APOLLO_FULL_SI_CL1_IMAGE"] = str(artifacts["si_cl1_image"])
    env["QBOX_APOLLO_FULL_SI_CL1_LOG"] = str(
        (args.out_dir / "qbox-safety-island-cl1.log").resolve()
    )
    if args.live_trace:
        env["QBOX_APOLLO_FULL_SI_GIC_MULTIVIEW_TRACE"] = "true"
        env["QBOX_APOLLO_FULL_SI_CL0_PC_TRACE"] = "true"
        env["QBOX_APOLLO_FULL_SI_CL0_EXCEPTION_TRACE"] = "true"
        env["QBOX_APOLLO_FULL_SI_CL0_PC_TRACE_LIMIT"] = "4096"
        env["QBOX_APOLLO_FULL_SI_CL0_PC_TRACE_FILE"] = str(
            (args.out_dir / "si-cl0-pc-trace.log").resolve()
        )
        env["QBOX_APOLLO_FULL_SI_CL1_MHU_TRACE"] = "true"
        env["QBOX_APOLLO_FULL_SI_CL1_MHU_TRACE_LIMIT"] = "8192"
        env["QBOX_RDASPEN_MHU_TRACE"] = "true"
        env["QBOX_RDASPEN_MHU_TRACE_LIMIT"] = "8192"
        env["QBOX_RDASPEN_MHU_TRACE_FILE"] = str(
            (args.out_dir / "ap-si-mhuv3-trace.log").resolve()
        )
        env["QBOX_APOLLO_FULL_SI_CL1_MHU_TRACE_FILE"] = str(
            (args.out_dir / "si-cl1-mhuv3-trace.log").resolve()
        )
    if args.si_cl0_command:
        return run_child_with_si_cl0_transport(args, cmd, env), cmd
    if args.keep_running_after_pass and not args.build_only:
        env["QBOX_RDASPEN_RESULT_PATH"] = str(
            (args.out_dir / RD_ASPEN_CHILD_RESULT).resolve()
        )
        env["QBOX_RDASPEN_SUMMARY_PATH"] = str(
            (args.out_dir / "rd-aspen-summary.txt").resolve()
        )
        # This child owns the runtime log readers after launcher PASS. Keep it
        # outside the launcher's process group, just like its QBox subprocess,
        # so caller cleanup cannot strand a live VM without its log readers.
        proc = subprocess.Popen(
            cmd, cwd=workspace_root(), env=env, start_new_session=True
        )
        if getattr(args, "foreground_runtime", False):
            # A service supervisor must own the runtime for its entire life,
            # including its log readers. SIGINT lets runtime finally stop its
            # separately-sessioned QBox process before this parent exits.
            previous_sigterm = signal.getsignal(signal.SIGTERM)
            def interrupt_runtime(signum, frame):
                if proc.poll() is None:
                    proc.send_signal(signal.SIGINT)
            signal.signal(signal.SIGTERM, interrupt_runtime)
            try:
                return proc.wait(), cmd
            except KeyboardInterrupt:
                interrupt_runtime(signal.SIGINT, None)
                return proc.wait(), cmd
            finally:
                signal.signal(signal.SIGTERM, previous_sigterm)
        return wait_for_keep_running_child_pass(args, proc, cmd), cmd

    proc = subprocess.run(cmd, cwd=workspace_root(), env=env, check=False)
    return proc.returncode, cmd


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    root = workspace_root()
    qbox_platform_dir = Path(
        os.environ.get("QBOX_PLATFORM_DIR", str(root / "hsoc-stack/tools/qbox-platform"))
    )
    parser = argparse.ArgumentParser(description=__doc__)
    qbox_load_stats.add_arguments(parser)
    parser.add_argument(
        "--conf",
        type=Path,
        default=qbox_platform_dir / "platforms/apollo/apollo-qvp-saturn-v.lua",
    )
    parser.add_argument(
        "--artifact-root",
        type=Path,
        default=root / "build",
    )
    parser.add_argument(
        "--qbox-build-dir",
        type=Path,
        help=(
            "QBox CMake build directory. Defaults to "
            "<artifact-root>/work/qbox-platform when not supplied."
        ),
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=root / "build/qbox-apollo-qvp" / f"full-{timestamp()}-{os.getpid()}",
    )
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument(
        "--timer-probe",
        action="store_true",
        help=(
            "Require a model-side structured timer snapshot. Missing or non-pass "
            "evidence is a hard failure."
        ),
    )
    parser.add_argument(
        "--timer-snapshot-time-ns",
        type=int,
        default=1_000_000,
        help="Simulation timestamp for the single model-side timer snapshot.",
    )
    parser.add_argument(
        "--timer-snapshot-interval-ns",
        type=int,
        default=1_000_000,
        help="Interval from start to end model-side timer snapshot.",
    )
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--build-only", action="store_true")
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--host-gdb-script", type=Path)
    parser.add_argument("--ignore-fail-patterns", action="store_true")
    parser.add_argument(
        "--si-cl0-command",
        action="append",
        default=[],
        help=(
            "Send one printable ASCII command to the real SI0 SCP CLI as raw "
            "UART bytes: Ctrl+E, command plus newline, then Ctrl+D. Repeatable."
        ),
    )
    parser.add_argument(
        "--si-cl0-command-timeout",
        type=float,
        default=30.0,
        help="Per-command timeout while waiting for the SI0 UART FIFO reader.",
    )
    parser.add_argument(
        "--safety-diagnostics-probe",
        action="store_true",
        help="Run the complete SI0 SSU and FMU integration diagnostics.",
    )
    parser.add_argument(
        "--uboot-only",
        action="store_true",
        help=(
            "Stop the pass criteria at U-Boot FWU Regular State and skip "
            "Safety Island/Linux completion gates."
        ),
    )
    parser.add_argument(
        "--auto-provision-rse-otp",
        dest="auto_provision_rse_otp",
        action="store_true",
        help=(
            "Provision an empty release OTP from its RSE ROM, flash and bundle. "
            "For legacy or experimental outputs, when "
            "the RSE OTP image is all zeroes, run a bounded CM-lifecycle QBox "
            "provisioning pass first and persist the resulting OTP before the "
            "requested full-system boot."
        ),
    )
    parser.add_argument(
        "--no-auto-provision-rse-otp",
        dest="auto_provision_rse_otp",
        action="store_false",
        help="Disable the blank RSE OTP fallback helper.",
    )
    parser.add_argument("--rse-otp-provision-timeout", type=int, default=600)
    parser.add_argument(
        "--keep-running-after-pass",
        action="store_true",
        help=(
            "Forward to the RSE-oriented runner so QBox remains alive after "
            "the pass condition."
        ),
    )
    parser.add_argument(
        "--foreground-runtime",
        action="store_true",
        help="Wait for the keep-running runtime lifetime (for service supervisors).",
    )
    parser.add_argument(
        "--monitor",
        action="store_true",
        help=(
            "Enable the QBox web monitor dashboard on localhost. The default "
            f"port is {DEFAULT_MONITOR_PORT}."
        ),
    )
    parser.add_argument(
        "--monitor-port",
        type=int,
        metavar="PORT",
        help="Set the QBox dashboard TCP port and imply --monitor.",
    )
    post_login_group = parser.add_mutually_exclusive_group()
    post_login_group.add_argument(
        "--post-login-probe",
        dest="post_login_probe",
        action="store_true",
        help="Require the bounded root-shell driver/service qualification gate.",
    )
    post_login_group.add_argument(
        "--no-post-login-probe",
        dest="post_login_probe",
        action="store_false",
        help="Disable the root-shell gate for focused boot diagnostics.",
    )
    parser.add_argument(
        "--dwc-peripheral-probe",
        action="store_true",
        help=(
            "Run the opt-in DWC I2C EEPROM, SPI loopback, and UART "
            "cross-connect guest probe after login."
        ),
    )
    parser.add_argument(
        "--pfdi-probe",
        action="store_true",
        help="Forward the fixed Apollo BSP PFDI post-login probe.",
    )
    parser.add_argument(
        "--pfdi-si-cl1-probe",
        action="store_true",
        help="Forward the complete SI CL1 Zephyr-shell PFDI probe.",
    )
    parser.add_argument(
        "--ras-cpu-probe",
        action="store_true",
        help="Forward the complete Primary Compute CPU RAS probe.",
    )
    parser.add_argument(
        "--validation-profile",
        metavar="NAME",
        help="Select a repository-owned QBox validation profile.",
    )
    parser.add_argument("--primary-operation-manifest", type=Path)
    parser.add_argument("--primary-operation-schema", type=Path)
    parser.add_argument("--primary-operation-module-path", type=Path)
    parser.add_argument(
        "--smmu-backend",
        choices=["qemu-arm-smmuv3", "systemc-mmu720ae"],
        default="systemc-mmu720ae",
        help="Forwarded SMMU backend for the AP side of the QBox platform.",
    )
    parser.add_argument("--no-copy-writable-flash", action="store_true")
    parser.add_argument(
        "--rootfs-bootargs-profile",
        choices=["none", "quiet-console", "verbose-console"],
        default="none",
        help="Patch the systemd-boot entry in a private WIC copy before launch.",
    )
    parser.add_argument("--primary-login-prompt", default=APOLLO_PRIMARY_LOGIN_PROMPT)
    parser.add_argument("--xen-domains", action="store_true",
                        help="Verify the three Xen domains, CPU assignments, UARTs, RT timer and VirtIO transfers")
    parser.add_argument("--primary-shell-marker", default=APOLLO_PRIMARY_SHELL_MARKER)
    parser.add_argument(
        "--primary-shell-prompt-re",
        default=r"(?:nexios-bsp#|root@apollo-qvp[^\n]*[#>]|\S+ #)\s*$",
    )
    perf_group = parser.add_mutually_exclusive_group()
    perf_group.add_argument(
        "--qbox-performance-preset",
        dest="qbox_performance_preset",
        action="store_true",
        help=(
            "Enable the validated QBox Apollo full-system boot acceleration "
            "preset. This is the default."
        ),
    )
    perf_group.add_argument(
        "--no-qbox-performance-preset",
        dest="qbox_performance_preset",
        action="store_false",
        help=(
            "Disable the default acceleration preset for fidelity or debug "
            "experiments."
        ),
    )
    dmi_group = parser.add_mutually_exclusive_group()
    dmi_group.add_argument(
        "--range-limited-flash-dmi",
        dest="range_limited_flash_dmi",
        action="store_true",
        help=(
            "Forward the storage-safe Strata flash DMI fast path to the "
            "RSE child runner. This is enabled by default for Apollo full-system "
            "boot performance."
        ),
    )
    dmi_group.add_argument(
        "--no-range-limited-flash-dmi",
        dest="range_limited_flash_dmi",
        action="store_false",
        help=(
            "Disable the range-limited flash DMI fast path for storage "
            "fidelity experiments."
        ),
    )
    parser.set_defaults(
        post_login_probe=None,
        qbox_performance_preset=None,
        range_limited_flash_dmi=True,
    )
    parser.set_defaults(auto_provision_rse_otp=True)
    parser.add_argument(
        "--cc3xx-stats",
        action="store_true",
        help="Forward CC3XX aggregate statistics collection to the RSE runner.",
    )
    parser.add_argument(
        "--rse-flash-backend",
        choices=("systemc-strata", "qemu-cfi-local"),
        help="RSE flash backend (systemc-strata for release BL2, qemu-cfi-local for legacy).",
    )
    parser.add_argument(
        "--qbox-perf-profile",
        action="store_true",
        help=(
            "Forward QBox-side performance profile collection to the RSE "
            "runner."
        ),
    )
    parser.add_argument("--qbox-perf-profile-interval", type=int, default=1024)
    parser.add_argument(
        "--rse-hotpath-accel",
        action="store_true",
        help="Forward RSE BL1_1 memcpy/memset semantic hotpath acceleration.",
    )
    parser.add_argument("--rse-hotpath-max-bytes", type=int, default=16 * 1024 * 1024)
    parser.add_argument(
        "--rse-hotpath-memcpy-addr",
        type=lambda value: int(value, 0),
        help="Forward RSE hotpath memcpy Thumb entry address override.",
    )
    parser.add_argument(
        "--rse-hotpath-memset-addr",
        type=lambda value: int(value, 0),
        help="Forward RSE hotpath memset Thumb entry address override.",
    )
    parser.add_argument(
        "--rse-bl2-libc-hotpath",
        action="store_true",
        help="Forward RSE BL2 libc memcpy/memset hotpath selection.",
    )
    parser.add_argument(
        "--rse-lms-accel",
        action="store_true",
        help=(
            "Forward experimental RSE BL1_2 LMS verify semantic acceleration. "
            "Confirm effectiveness from the forwarded RSE perf profile "
            "lms_hits counter."
        ),
    )
    parser.add_argument("--rse-lms-max-data-bytes", type=int, default=16 * 1024 * 1024)
    parser.add_argument(
        "--rse-lms-verify-addr",
        type=lambda value: int(value, 0),
        help="Forward RSE BL1_2 pq_crypto_verify Thumb entry override.",
    )
    parser.add_argument(
        "--rse-bl2-load-accel",
        action="store_true",
        help="Forward RSE BL2 RAM-load payload semantic acceleration.",
    )
    parser.add_argument("--rse-bl2-load-accel-max-bytes", type=int, default=16 * 1024 * 1024)
    parser.add_argument(
        "--rse-bl2-boot-enc-accel",
        action="store_true",
        help="Forward RSE BL2 boot_enc_decrypt semantic acceleration.",
    )
    parser.add_argument(
        "--rse-bl2-img-hash-accel",
        action="store_true",
        help="Forward RSE BL2 bootutil_img_hash host-native SHA256 acceleration.",
    )
    parser.add_argument("--rse-bl2-img-hash-max-bytes", type=int, default=16 * 1024 * 1024)
    parser.add_argument("--rse-bl2-img-hash-max-seed-bytes", type=int, default=4096)
    parser.add_argument(
        "--rse-bl2-verify-sig-accel",
        action="store_true",
        help="Forward RSE BL2 bootutil_verify_sig host-native ECDSA acceleration.",
    )
    parser.add_argument(
        "--rse-bl2-verify-sig-skip",
        action="store_true",
        help=(
            "Forward the positive-boot-only RSE BL2 bootutil_verify_sig skip "
            "after host-native ECDSA verification succeeds."
        ),
    )
    parser.add_argument("--rse-bl2-verify-sig-max-key-bytes", type=int, default=512)
    parser.add_argument("--rse-bl2-verify-sig-max-sig-bytes", type=int, default=128)
    parser.add_argument(
        "--rse-bl2-delay-accel",
        action="store_true",
        help=(
            "Forward RSE BL2 delay_cycles acceleration for the LBIST and "
            "MBIST mimic loops while preserving the SI startup wait by default."
        ),
    )
    parser.add_argument("--rse-bl2-delay-max-cycles", type=int, default=50 * 1000 * 1000)
    parser.add_argument("--rse-bl2-delay-expected-hits", type=int, default=2)
    parser.add_argument("--cc3xx-stats-interval", type=int, default=1024)
    parser.add_argument(
        "--cc3xx-status-read-fastpath",
        action="store_true",
        help="Forward the RSE CC3XX QEMU-side status-read fast path.",
    )
    parser.add_argument(
        "--cc3xx-qemu-native-backend",
        action="store_true",
        help=(
            "Forward the RSE CC3XX QEMU-native backend selection. This also "
            "enables the CC3XX direct MMIO fast path in the RSE runner."
        ),
    )
    parser.add_argument(
        "--cc3xx-local-mmio-fastpath",
        action="store_true",
        help="Forward the RSE CC3XX QEMU-local direct MMIO fast path.",
    )
    parser.add_argument(
        "--rse-fast-boot-aliases",
        action="store_true",
        help=(
            "Forward the legacy RSE fast-boot direct file-backed alias preset "
            "to the RSE runner."
        ),
    )
    parser.add_argument(
        "--rse-fast-boot-sram-dmi",
        action="store_true",
        help=(
            "Forward the RSE fast-boot SRAM DMI/shared-memory preset to the "
            "RSE runner without direct file-backed SRAM/AP-BL2 aliases."
        ),
    )
    parser.add_argument(
        "--legacy-file-backed-sram",
        action="store_true",
        help=(
            "Rollback path for the performance preset: forward legacy "
            "--rse-fast-boot-aliases instead of --rse-fast-boot-sram-dmi."
        ),
    )
    parser.add_argument(
        "--live-trace",
        action="store_true",
        help=(
            "Enable verbose live Safety Island GIC/MHU/PC traces. The "
            "default keeps UART logs and runtime markers but avoids trace "
            "overhead during boot-performance checks."
        ),
    )
    parser.add_argument("--platform-param", action="append", default=[])
    parser.add_argument("--rse-rom", type=Path)
    parser.add_argument("--rse-flash", type=Path)
    parser.add_argument(
        "--rse-flash-state",
        type=Path,
        help="Persistent writable RSE flash state managed by the child runner.",
    )
    parser.add_argument(
        "--reset-rse-flash-state",
        action="store_true",
        help="Recreate --rse-flash-state from the selected RSE flash image.",
    )
    parser.add_argument("--rse-otp", type=Path)
    parser.add_argument("--release-rse-fw", action="store_true",
                        help="Use the v2.3 RSE firmware profile with separately staged inputs.")
    parser.add_argument("--ap-flash", type=Path)
    parser.add_argument("--ap-bl2-elf", type=Path)
    parser.add_argument("--rse-bl1-2-elf", type=Path)
    parser.add_argument("--rse-bl2-elf", type=Path)
    parser.add_argument("--rootfs", type=Path)
    parser.add_argument("--efi-capsule-disk", type=Path)
    parser.add_argument("--provisioning-bundle", type=Path)
    parser.add_argument("--ap-dtb", type=Path)
    parser.add_argument("--rse-symbols", type=Path)
    parser.add_argument("--si-cl0-image", type=Path)
    parser.add_argument("--si-cl1-image", type=Path)
    parser.add_argument("--si-cl1-symbols", type=Path)
    args = parser.parse_args(argv)
    matrix_path = root / "scripts/validation/validation/arm-zena-css-v2.2-non-xen.yaml"
    try:
        selection = select_profile(
            ProfileSelectionRequest(
                args.validation_profile,
                args.pfdi_probe,
                args.pfdi_si_cl1_probe,
                args.ras_cpu_probe,
                args.safety_diagnostics_probe,
            ),
            matrix_path,
        )
    except ProfileRegistryError as error:
        parser.error(str(error))
    args.validation_profile = selection.profile_id
    args.pfdi_probe = selection.pfdi
    args.pfdi_si_cl1_probe = selection.pfdi_si_cl1
    args.ras_cpu_probe = selection.ras_cpu
    args.safety_diagnostics_probe = selection.safety_diagnostics
    validation_spec = selection.spec
    if (
        validation_spec is not None
        and Console.SI0 in validation_spec.required_consoles
    ):
        if args.si_cl0_command:
            parser.error(
                "an SI0 validation profile cannot be combined with "
                "--si-cl0-command"
            )
        args.si_cl0_command = [
            step.command
            for step in validation_spec.steps
            if step.console == Console.SI0
        ]
    if (
        args.pfdi_probe
        or args.pfdi_si_cl1_probe
        or args.ras_cpu_probe
        or args.dwc_peripheral_probe
    ):
        args.post_login_probe = True
    if args.xen_domains and not args.uboot_only:
        if (args.post_login_probe or args.primary_operation_manifest or
                validation_spec and Console.PRIMARY in validation_spec.required_consoles):
            parser.error("the selected probe requires a Linux shell on the Xen management console")
        args.post_login_probe = False
        if args.primary_login_prompt == APOLLO_PRIMARY_LOGIN_PROMPT:
            args.primary_login_prompt = "APOLLO_DOMD ready cpus=2"
        if args.primary_shell_marker == APOLLO_PRIMARY_SHELL_MARKER:
            args.primary_shell_marker = "APOLLO_DOMC heartbeat"
    elif args.post_login_probe is None:
        args.post_login_probe = True
    if qbox_load_stats.interval_from_args(args) is not None:
        args.monitor = True
    if args.monitor_port is not None:
        if not 1 <= args.monitor_port <= 65535:
            parser.error("--monitor-port must be in range 1..65535")
        args.monitor = True
    else:
        args.monitor_port = DEFAULT_MONITOR_PORT
    operation_args = (
        args.primary_operation_manifest,
        args.primary_operation_schema,
        args.primary_operation_module_path,
    )
    if any(value is not None for value in operation_args) and not all(
        value is not None for value in operation_args
    ):
        parser.error(
            "--primary-operation-manifest, --primary-operation-schema, and "
            "--primary-operation-module-path must be used together"
        )
    args.conf = args.conf.resolve()
    args.artifact_root = args.artifact_root.resolve()
    if args.qbox_build_dir is None:
        qbox_build_dir_env = os.environ.get("QBOX_PLATFORM_BUILD_DIR") or os.environ.get(
            "QBOX_BUILD_DIR"
        )
        if qbox_build_dir_env:
            args.qbox_build_dir = Path(qbox_build_dir_env)
        else:
            args.qbox_build_dir = args.artifact_root / "work/qbox-platform"
    args.qbox_build_dir = args.qbox_build_dir.resolve()
    args.out_dir = args.out_dir.resolve()
    firmware = resolved_artifacts(args)
    otp = firmware["rse_otp"]
    args.release_rse_fw = not args.xen_domains and (
        args.release_rse_fw
        or any((firmware[key].parent / "rse-fw/bl1_main.bin").is_file()
               for key in ("rse_rom", "provisioning_bundle"))
        or firmware["rse_bl1_2_elf"].name == "bl1_main.elf"
        or (otp.is_file() and otp.stat().st_size == 0)
    )
    runtime_engine.select_rse_flash_backend(args)
    if (args.release_rse_fw and args.range_limited_flash_dmi
            and not args.legacy_file_backed_sram and not args.rse_fast_boot_aliases
            and not any(os.environ.get(key) for key in runtime_engine.SRAM_DMI_FORBIDDEN_ENV)):
        args.rse_fast_boot_sram_dmi = True
    if args.qbox_performance_preset is None:
        args.qbox_performance_preset = not args.release_rse_fw
    if args.release_rse_fw:
        hooks = ("rse_hotpath_accel", "rse_lms_accel", "rse_bl2_load_accel",
                 "rse_bl2_boot_enc_accel", "rse_bl2_img_hash_accel",
                 "rse_bl2_verify_sig_accel", "rse_bl2_verify_sig_skip", "rse_bl2_delay_accel")
        legacy_hooks = any(getattr(args, hook) or os.environ.get("QBOX_RDASPEN_" + hook.upper()) == "true"
                           for hook in hooks)
        if args.qbox_performance_preset or args.rse_bl2_libc_hotpath or legacy_hooks:
            parser.error("the legacy QBox RSE instruction hooks are incompatible with v2.3 firmware")
        private_dirs = [args.out_dir]
        if args.rse_flash_state is not None:
            args.rse_flash_state = args.rse_flash_state.resolve()
            cache = args.rse_flash_state.with_name(args.rse_flash_state.name + ".otp")
            private_dirs.extend((args.rse_flash_state.parent, cache.resolve()))
        deploy_dir = otp.parent.resolve()
        if any(path.is_relative_to(deploy_dir) for path in private_dirs):
            parser.error(f"RSE run and state directories must be outside deploy: {deploy_dir}")
    if args.uboot_only:
        args.xen_domains = False
        args.post_login_probe = False
        args.primary_login_prompt = "FWU: System booting in Regular State"
        args.primary_shell_marker = "FWU: System booting in Regular State"
        args.primary_shell_prompt_re = "FWU: System booting in Regular State"
    if args.qbox_performance_preset:
        args.rse_hotpath_accel = True
        args.rse_bl2_libc_hotpath = True
        args.rse_lms_accel = True
        args.rse_bl2_load_accel = True
        args.rse_bl2_boot_enc_accel = True
        args.rse_bl2_img_hash_accel = True
        args.rse_bl2_verify_sig_accel = True
        args.rse_bl2_delay_accel = True
        args.cc3xx_qemu_native_backend = True
        if args.legacy_file_backed_sram:
            args.rse_fast_boot_aliases = True
        else:
            args.rse_fast_boot_sram_dmi = True
    if args.legacy_file_backed_sram and args.rse_fast_boot_sram_dmi:
        parser.error(
            "--legacy-file-backed-sram cannot be used with "
            "--rse-fast-boot-sram-dmi"
        )
    if args.rse_fast_boot_sram_dmi and args.rse_fast_boot_aliases:
        parser.error(
            "--rse-fast-boot-sram-dmi cannot be used with "
            "--rse-fast-boot-aliases"
        )
    if args.rse_hotpath_max_bytes <= 0:
        parser.error("--rse-hotpath-max-bytes must be positive")
    if args.timer_snapshot_time_ns < 0:
        parser.error("--timer-snapshot-time-ns must be non-negative")
    if args.timer_snapshot_interval_ns <= 0:
        parser.error("--timer-snapshot-interval-ns must be positive")
    if args.rse_hotpath_memcpy_addr is not None and args.rse_hotpath_memcpy_addr <= 0:
        parser.error("--rse-hotpath-memcpy-addr must be positive")
    if args.rse_hotpath_memset_addr is not None and args.rse_hotpath_memset_addr <= 0:
        parser.error("--rse-hotpath-memset-addr must be positive")
    if args.rse_lms_max_data_bytes <= 0:
        parser.error("--rse-lms-max-data-bytes must be positive")
    if args.rse_lms_verify_addr is not None and args.rse_lms_verify_addr <= 0:
        parser.error("--rse-lms-verify-addr must be positive")
    if args.rse_bl2_load_accel_max_bytes <= 0:
        parser.error("--rse-bl2-load-accel-max-bytes must be positive")
    if args.rse_bl2_img_hash_max_bytes <= 0:
        parser.error("--rse-bl2-img-hash-max-bytes must be positive")
    if args.rse_bl2_img_hash_max_seed_bytes < 0:
        parser.error("--rse-bl2-img-hash-max-seed-bytes must be non-negative")
    if args.rse_bl2_verify_sig_max_key_bytes <= 0:
        parser.error("--rse-bl2-verify-sig-max-key-bytes must be positive")
    if args.rse_bl2_verify_sig_max_sig_bytes <= 0:
        parser.error("--rse-bl2-verify-sig-max-sig-bytes must be positive")
    if args.rse_bl2_delay_max_cycles <= 0:
        parser.error("--rse-bl2-delay-max-cycles must be positive")
    if args.rse_bl2_delay_expected_hits < 0:
        parser.error("--rse-bl2-delay-expected-hits must be non-negative")
    if args.rse_otp_provision_timeout <= 0:
        parser.error("--rse-otp-provision-timeout must be positive")
    if args.si_cl0_command_timeout <= 0:
        parser.error("--si-cl0-command-timeout must be positive")
    if args.si_cl0_command and args.keep_running_after_pass:
        parser.error(
            "--si-cl0-command cannot be used with --keep-running-after-pass"
        )
    for si_command in args.si_cl0_command:
        try:
            si_cl0_command_payload(si_command)
        except SiCl0CommandValidationError as error:
            parser.error(str(error))
    if args.reset_rse_flash_state and args.rse_flash_state is None:
        parser.error("--reset-rse-flash-state requires --rse-flash-state")
    if args.rse_bl2_verify_sig_skip:
        args.rse_bl2_verify_sig_accel = True
    return args


def main(argv: list[str] | None = None) -> int:
    mode_args = sys.argv[1:] if argv is None else argv
    if mode_args[:1] == ["--runtime-child"]:
        return runtime_engine.main(mode_args[1:])
    args = parse_args(mode_args)
    if args.dry_run:
        return run_full_system_dry_run(args)
    args.timer_probe_run_id = uuid.uuid4().hex
    args.provision_blank_rse_otp = False
    args.rse_otp_auto_provision = {
        "enabled": args.auto_provision_rse_otp,
        "requested": False,
        "reason": "not_evaluated",
    }
    artifacts = resolved_artifacts(args)
    debug_manifest_blocker = ensure_default_debug_manifest(args, artifacts)
    missing = missing_required(args, artifacts)
    blocker = debug_manifest_blocker or ("; ".join(missing) if missing else None)
    if not blocker:
        blocker = prepare_si_cl1_boot(args, artifacts)
    if args.check_only or blocker:
        return write_result(
            args,
            artifacts,
            command=[],
            child_status=None,
            child_returncode=None,
            blocker=blocker,
            check_only=True,
        )

    with ExitStack() as session:
        if (getattr(args, "release_rse_fw", False) and not args.build_only
                and args.rse_flash_state is not None):
            state = args.rse_flash_state.resolve()
            try:
                state.parent.mkdir(parents=True, exist_ok=True)
                # A reset and its subsequent child must select the same OTP and flash generation.
                lock = session.enter_context(state.with_name(state.name + ".launch.lock").open("a"))
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with state.with_name(state.name + ".lock").open("a") as child_lock:
                    fcntl.flock(child_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                blocker = f"rse_flash_state_in_use:{state}"
            except OSError as exc:
                blocker = f"rse_flash_state_error:{exc}"
        if not blocker:
            blocker = auto_provision_rse_otp(args, artifacts)
        if blocker:
            write_blocker_logs(args, blocker)
            return write_result(args, artifacts, command=[], child_status=None,
                                child_returncode=None, blocker=blocker, check_only=False)
        child_rc, command = run_child(args, artifacts)
    child_result = args.out_dir / "result.json"
    retained_child_result = args.out_dir / RD_ASPEN_CHILD_RESULT
    if (
        args.keep_running_after_pass
        and not args.build_only
        and not args.si_cl0_command
    ):
        child_result = retained_child_result
    child_status = read_json(child_result)
    if child_status and child_result != retained_child_result:
        shutil.copy2(child_result, retained_child_result)
    copy_child_logs(args)
    blocker = child_status.get("blocker") if child_status else f"child_failed:{child_rc}"
    if child_status and not child_status.get("passed") and not blocker and child_rc:
        blocker = f"child_failed:{child_rc}"
    if args.build_only and blocker == "check_only_no_runtime":
        child_status["passed"] = True
        child_status["blocker"] = None
        child_status["apollo_full_note"] = "build_only_no_runtime"
        blocker = None
    if child_status and child_status.get("passed"):
        blocker = None
    return write_result(
        args,
        artifacts,
        command=command,
        child_status=child_status,
        child_returncode=child_rc,
        blocker=blocker,
        check_only=False,
    )


if __name__ == "__main__":
    raise SystemExit(main())
