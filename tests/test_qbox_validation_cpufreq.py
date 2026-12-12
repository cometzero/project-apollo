from __future__ import annotations

from pathlib import Path
import shlex
import subprocess

import pytest

from scripts.run.qbox_cpufreq_commands import CPUFREQ_ROOT, cpufreq_probe_commands
from scripts.run.qbox_validation.registry import resolve_profile
from scripts.run.qbox_validation.result import evaluate_profile_result
from scripts.run.qbox_validation.types import Console, ConsoleSnapshot


ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "scripts/validation/validation/arm-zena-css-v2.2-non-xen.yaml"
ASSERTIONS = (
    "cpufreq-policy",
    "cpufreq-default-governors",
    "cpufreq-set-governors",
    "cpufreq-scaling-driver",
    "cpufreq-current-frequency-per-governor",
    "cpufreq-affected-cpus-per-policy",
    "cpufreq-invalid-governor",
    "cpufreq-scaling-min-frequencies",
    "cpufreq-scaling-max-frequencies",
    "cpufreq-min-max-negative",
)
GOVERNORS = ("ondemand", "performance", "powersave", "schedutil")
OPPS = (1800000, 2000000, 2500000)


def _policies(cpu_count: int) -> tuple[str, ...]:
    return tuple(f"policy{cpu}" for cpu in range(0, cpu_count, 4))


def _restore(policies: tuple[str, ...], ceiling: int) -> str:
    return "\n".join(
        f"CPUFREQ_RESTORE policy={policy} governor=schedutil "
        f"min=1800000 max={ceiling} restored=1"
        for policy in policies
    )


def _passing_outputs(cpu_count: int, *, boost: bool = False) -> tuple[str, ...]:
    policies = _policies(cpu_count)
    opps = OPPS[:2] if boost else OPPS
    ceiling = max(opps)
    policy_lines = [
        "CPUFREQ_META "
        f"cpu_count={cpu_count} guest_contract=identical "
        "performance_coupling=unsupported"
    ]
    for policy in policies:
        first = int(policy.removeprefix("policy"))
        affected = ",".join(str(cpu) for cpu in range(first, first + 4))
        policy_lines.append(
            f"CPUFREQ_POLICY policy={policy} "
            "governors=ondemand,performance,powersave,schedutil "
            f"frequencies={','.join(map(str, opps))} driver=scmi "
            f"affected={affected} min=1800000 max={ceiling} current={ceiling}"
        )
        if boost:
            policy_lines.append(
                f"CPUFREQ_BOOST policy={policy} frequencies=2500000 enabled=0"
            )
    defaults = "\n".join(
        f"CPUFREQ_DEFAULT policy={policy} governor=schedutil" for policy in policies
    )
    governors = "\n".join(
        f"CPUFREQ_GOVERNOR policy={policy} requested={governor} actual={governor}"
        for policy in policies
        for governor in GOVERNORS
    )
    drivers = "\n".join(
        f"CPUFREQ_DRIVER policy={policy} driver=scmi" for policy in policies
    )
    current = "\n".join(
        f"CPUFREQ_CURRENT policy={policy} governor={governor} frequency=2000000"
        for policy in policies
        for governor in GOVERNORS
    )
    affected = "\n".join(
        f"CPUFREQ_AFFECTED policy={policy} cpus="
        + ",".join(
            str(cpu)
            for cpu in range(
                int(policy.removeprefix("policy")),
                int(policy.removeprefix("policy")) + 4,
            )
        )
        for policy in policies
    )
    invalid = "\n".join(
        f"CPUFREQ_INVALID_GOVERNOR policy={policy} rejected=1 unchanged=1"
        for policy in policies
    )
    minimum = "\n".join(
        f"CPUFREQ_MIN policy={policy} frequency={frequency} applied=1"
        for policy in policies
        for frequency in opps
    )
    maximum = "\n".join(
        f"CPUFREQ_MAX policy={policy} frequency={frequency} applied=1"
        for policy in policies
        for frequency in opps
    )
    negative = "\n".join(
        f"CPUFREQ_NEGATIVE policy={policy} requested_min={ceiling + 100000} requested_max=1700000 "
        f"before_min=1800000 before_max={ceiling} "
        f"high_min={ceiling} high_max={ceiling} low_min=1800000 low_max=1800000"
        for policy in policies
    )
    restored = _restore(policies, ceiling)
    return (
        "\n".join(policy_lines),
        defaults,
        governors + "\n" + restored,
        drivers,
        current + "\n" + restored,
        affected,
        invalid + "\n" + restored,
        minimum + "\n" + restored,
        maximum + "\n" + restored,
        negative + "\n" + restored,
    )


def _statuses(outputs: tuple[str, ...]) -> dict[str, str]:
    result = evaluate_profile_result(
        resolve_profile("cpufreq", MATRIX),
        ConsoleSnapshot(primary="nexios-bsp# "),
        outputs,
    )
    return {item["id"]: item["status"] for item in result["assertions"]}


@pytest.mark.parametrize("cpu_count", (4, 16))
def test_cpufreq_evaluator_accepts_cluster_aligned_contract(cpu_count: int) -> None:
    assert set(_statuses(_passing_outputs(cpu_count)).values()) == {"PASS"}


@pytest.mark.parametrize("override", ("", "frequencies=2400000 enabled=0", "frequencies=2500000 enabled=1"))
def test_cpufreq_requires_the_disabled_boost_opp_on_every_cluster(override: str) -> None:
    records = list(_passing_outputs(16, boost=True))
    assert set(_statuses(tuple(records)).values()) == {"PASS"}
    records[0] = records[0].replace(
        "CPUFREQ_BOOST policy=policy4 frequencies=2500000 enabled=0",
        f"CPUFREQ_BOOST policy=policy4 {override}" if override else "",
    )
    assert _statuses(tuple(records))["cpufreq-policy"] == "FAIL"


@pytest.mark.parametrize(
    ("index", "old", "new", "assertion"),
    (
        (0, "2500000 driver", "2400000 driver", "cpufreq-policy"),
        (0, "1800000,2000000,2500000", "1800000,bad,2500000", "cpufreq-policy"),
        (0, "affected=4,5,6,7", "affected=0,1,2,3", "cpufreq-policy"),
        (
            0,
            "performance_coupling=unsupported",
            "performance_coupling=supported",
            "cpufreq-policy",
        ),
        (2, "actual=ondemand", "actual=powersave", "cpufreq-set-governors"),
        (6, "rejected=1", "rejected=0", "cpufreq-invalid-governor"),
        (9, "requested_max=1700000", "requested_max=1800000", "cpufreq-min-max-negative"),
        (9, "requested_min=2600000", "requested_min=2500000", "cpufreq-min-max-negative"),
        (9, "high_min=2500000", "high_min=2600000", "cpufreq-min-max-negative"),
        (9, "high_max=2500000", "high_max=2400000", "cpufreq-min-max-negative"),
        (9, "low_min=1800000", "low_min=1700000", "cpufreq-min-max-negative"),
        (9, "low_max=1800000", "low_max=2500000", "cpufreq-min-max-negative"),
        (9, "restored=1", "restored=0", "cpufreq-min-max-negative"),
    ),
)
def test_cpufreq_evaluator_rejects_adversarial_drift(
    index: int,
    old: str,
    new: str,
    assertion: str,
) -> None:
    outputs = list(_passing_outputs(16))
    assert old in outputs[index]
    outputs[index] = outputs[index].replace(old, new, 1)

    assert _statuses(tuple(outputs))[assertion] == "FAIL"


def test_cpufreq_commands_are_ten_primary_console_steps() -> None:
    spec = resolve_profile("cpufreq", MATRIX)

    assert spec.expected_assertion_ids == ASSERTIONS
    assert tuple(step.console for step in spec.steps) == (Console.PRIMARY,) * 10
    assert spec.legacy_flag is None
    for command in cpufreq_probe_commands():
        assert subprocess.run(["sh", "-n", "-c", command], check=False).returncode == 0


@pytest.mark.parametrize("cpu_count,actual_cpu_count", ((4, 4), (16, 16), (4, 16), (16, 4)))
@pytest.mark.parametrize("boost", (False, True))
def test_cpufreq_policy_command_quotes_lists_and_reports_mismatches(
    tmp_path: Path, cpu_count: int, actual_cpu_count: int, boost: bool,
) -> None:
    for policy in _policies(actual_cpu_count):
        path = tmp_path / policy
        path.mkdir()
        first = int(policy.removeprefix("policy"))
        values = {
            "scaling_available_governors": " ".join(GOVERNORS),
            "scaling_available_frequencies": " ".join(map(str, OPPS)),
            "affected_cpus": " ".join(map(str, range(first, first + 4))),
            "scaling_driver": "scmi",
            "scaling_min_freq": "1800000",
            "scaling_max_freq": "2500000",
            "scaling_cur_freq": "2500000",
        }
        if boost:
            values.update(
                scaling_available_governors=" ".join((*GOVERNORS, "userspace")),
                scaling_available_frequencies="1800000 2000000",
                scaling_boost_frequencies="2500000",
                boost="0",
                scaling_max_freq="2000000",
                scaling_cur_freq="2000000",
            )
        for name, value in values.items():
            (path / name).write_text(value + "\n")
    command = (cpufreq_probe_commands()[0]
               .replace(f"root={CPUFREQ_ROOT}", f"root={shlex.quote(str(tmp_path))}")
               .replace("nproc --all", f"printf '%s\\n' {cpu_count}"))
    result = subprocess.run(["sh", "-c", command], capture_output=True, text=True)
    matches = cpu_count == actual_cpu_count
    assert result.returncode == (0 if matches else 1), result.stderr
    assert (
        f"CPUFREQ_TOPOLOGY cpu_count={cpu_count} "
        f"actual=[{' '.join(_policies(actual_cpu_count))}] "
        f"expected=[{' '.join(_policies(cpu_count))}]"
    ) in result.stdout
    if matches:
        outputs = (result.stdout, *_passing_outputs(cpu_count, boost=boost)[1:])
        assert set(_statuses(outputs).values()) == {"PASS"}
    else:
        assert "CPUFREQ_META" not in result.stdout
        assert "CPUFREQ_POLICY" not in result.stdout


def test_cpufreq_negative_command_waits_for_exact_clamped_limits() -> None:
    negative = cpufreq_probe_commands()[-1]

    assert "wait_limits $before_max $before_max" in negative
    assert "wait_limits $before_min $before_min" in negative
    assert "wait_limits $before_min $before_max" in negative
    assert "requested_min=%s requested_max=%s" in negative
