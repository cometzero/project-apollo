from __future__ import annotations

from io import StringIO
import json
from pathlib import Path
import shlex
import subprocess

from scripts.run import runfvp_log_boot


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "run_fvp.sh"


def test_login_waits_for_a_new_serial_prompt() -> None:
    boot = (
        "Linux version 6.18.24\nsystemd[1]: Reached target Login Prompts.\n"
        "Started Serial Getty on ttyAMA0.\nType 'root' to login\n"
    )
    latest = runfvp_log_boot.latest_login_prompt_end
    assert latest(boot) == 0
    first = boot + "apollo-fvp login:"
    echoed = first + " root\n"
    assert latest(first) == latest(echoed) == len(first)
    assert latest(echoed + "Login incorrect\napollo-fvp login:") > len(first)


def test_console_exposes_prompts_without_waiting_for_input() -> None:
    prompts = ["apollo-fvp login:", " root\n", "root@apollo-fvp:~#", " "]
    stream = StringIO("".join(prompts))
    assert list(runfvp_log_boot.prompt_lines(stream)) == prompts
    for prompt in ("nexios-bsp#", "nexios-bsp-failed#"):
        assert next(runfvp_log_boot.prompt_lines(StringIO(prompt + " echo ok\n"))) == prompt


def test_fvp_console_roles_use_the_captured_terminal_name() -> None:
    path = "RD_ASD.css.smb.smd.terminal_uart"
    config = {
        "terminals": {path: "RSE"},
        "consoles": {"rse": path, "debug": "terminal_uart"},
    }

    assert runfvp_log_boot.terminal_metadata(config) == (
        {"terminal_uart"}, {"terminal_uart": "RSE"}, {"terminal_uart": ["rse", "debug"]}
    )


def test_rse_requires_bl1_and_scp_handoff() -> None:
    handoff = "\nJumping to BL2\nJumping to the first image slot\n"
    power_on = "RSE to SCP SCMI power on AP succeeded"
    for banner in ("Starting TF-M BL1_1", "Starting TF-M BL1 main"):
        log = banner + handoff
        assert runfvp_log_boot.check_console("terminal_uart", log + power_on)["passed"]
        assert not runfvp_log_boot.check_console("terminal_uart", log)["passed"]
    assert not runfvp_log_boot.check_console("terminal_uart", handoff + power_on)["passed"]


def test_bsp_ready_marker_satisfies_primary_console() -> None:
    text = "\n".join(
        [
            "U-Boot 2026.01",
            "Booting Linux on physical CPU 0x0000000000 [0x410fd8f0]",
            "Linux version 6.12.0",
            "NEXIOS_BSP_INITRAMFS_READY machine=apollo-fvp",
        ]
    )

    status = runfvp_log_boot.check_console("terminal_ns_uart0", text)

    assert status["passed"] is True


def test_bsp_shell_is_recognized_as_root_prompt() -> None:
    text = "NEXIOS_BSP_INITRAMFS_READY machine=apollo-fvp\nnexios-bsp# "

    assert runfvp_log_boot.latest_root_prompt_end(text) == len(text)


def test_fvp_headless_routes_to_log_runner(tmp_path: Path) -> None:
    build_dir = tmp_path / "build"
    deploy_dir = build_dir / "tmp/deploy/images/apollo-fvp"
    deploy_dir.mkdir(parents=True)
    fvpconf = deploy_dir / "nexios-bsp-initramfs-apollo-fvp.fvpconf"
    fvpconf.write_text(
        json.dumps({"terminals": {"uart0": {"port": 5000}}}),
        encoding="utf-8",
    )
    runfvp = tmp_path / "runfvp"
    runfvp.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    runfvp.chmod(0o755)

    result = subprocess.run(
        [
            str(SCRIPT),
            "--bsp",
            "--headless",
            "--dry-run",
            "--build-dir",
            str(build_dir),
            "--runfvp-bin",
            str(runfvp),
            "--out-dir",
            str(tmp_path / "out"),
            "--timeout",
            "900",
        ],
        cwd=ROOT,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    marker = lines.index("Headless FVP runner command:")
    command = shlex.split(lines[marker + 1])
    assert command[1].endswith("scripts/run/runfvp_log_boot.py")
    assert command[command.index("--fvpconf") + 1] == str(fvpconf)
    assert command[command.index("--timeout") + 1] == "900"
    assert command[command.index("--require") + 1] == "all"
