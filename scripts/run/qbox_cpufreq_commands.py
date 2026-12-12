from __future__ import annotations

from typing import Final


CPUFREQ_ROOT: Final = "/sys/devices/system/cpu/cpufreq"
GOVERNORS: Final = "ondemand performance powersave schedutil"
OPPS: Final = "1800000 2000000 2500000"


def _wrap(body: str) -> str:
    return (
        f"( set -eu; root={CPUFREQ_ROOT}; governors='{GOVERNORS}'; "
        f"opps='{OPPS}'; cpu_count=$(nproc --all); "
        "test $cpu_count -eq 4 -o $cpu_count -eq 16; "
        "policies=$(for first in $(seq 0 4 $((cpu_count-1))); do "
        "printf 'policy%s ' $first; done); "
        f"{body} )"
    )


def _mutate(body: str) -> str:
    return _wrap(
        # QoS requests update the effective policy through a workqueue.
        "wait_limits() { attempts=0; while :; do "
        "observed_min=$(cat $path/scaling_min_freq); "
        "observed_max=$(cat $path/scaling_max_freq); "
        "if test x$observed_min = x$1 -a x$observed_max = x$2; then return 0; fi; "
        "attempts=$((attempts+1)); if test $attempts -ge 50; then "
        "printf 'CPUFREQ_LIMIT_TIMEOUT policy=%s min=%s max=%s expected_min=%s expected_max=%s\\n' "
        "$policy $observed_min $observed_max $1 $2 >&2; return 1; fi; sleep 0.1; done; }; "
        "snapshots=$(for policy in $policies; do path=$root/$policy; "
        "printf '%s|%s|%s|%s\\n' $policy $(cat $path/scaling_governor) "
        "$(cat $path/scaling_min_freq) $(cat $path/scaling_max_freq); done); "
        "cleanup() { printf '%s\\n' \"$snapshots\" | (failed=0; "
        "while IFS='|' read policy governor minimum maximum; do "
        "path=$root/$policy; restored=1; "
        "printf '%s\\n' $maximum > $path/scaling_max_freq || restored=0; "
        "printf '%s\\n' $minimum > $path/scaling_min_freq || restored=0; "
        "printf '%s\\n' $governor > $path/scaling_governor || restored=0; "
        "test x$(cat $path/scaling_governor) = x$governor || restored=0; "
        "wait_limits $minimum $maximum || restored=0; "
        "printf 'CPUFREQ_RESTORE policy=%s governor=%s min=%s max=%s restored=%s\\n' "
        "$policy $governor $minimum $maximum $restored; "
        "test $restored -eq 1 || failed=1; done; test $failed -eq 0); }; "
        "trap 'body_rc=$?; set +e; cleanup; cleanup_rc=$?; trap - EXIT; "
        "test $body_rc -eq 0 || exit $body_rc; exit $cleanup_rc' EXIT; " + body
    )


def cpufreq_probe_commands() -> tuple[str, ...]:
    policy = _wrap(
        "test -d $root; actual=$(for path in $root/policy*; do "
        "test -d $path && basename $path; done | sort -V | xargs); "
        "expected=$(printf '%s\\n' $policies | xargs); "
        "printf 'CPUFREQ_TOPOLOGY cpu_count=%s actual=[%s] expected=[%s]\\n' "
        "\"$cpu_count\" \"$actual\" \"$expected\"; "
        "test \"$actual\" = \"$expected\"; "
        "for policy in $policies; do path=$root/$policy; "
        "available=$(cat $path/scaling_available_governors | xargs | tr ' ' ','); "
        "freqs=$(cat $path/scaling_available_frequencies | xargs | tr ' ' ','); "
        "if test -r $path/scaling_boost_frequencies; then "
        "boost=$(cat $path/scaling_boost_frequencies | xargs | tr ' ' ','); "
        "if test -n \"$boost\"; then "
        "printf 'CPUFREQ_BOOST policy=%s frequencies=%s enabled=%s\\n' "
        "$policy $boost $(cat $path/boost); fi; fi; "
        "affected=$(cat $path/affected_cpus | xargs | tr ' ' ','); "
        "printf 'CPUFREQ_POLICY policy=%s governors=%s frequencies=%s "
        "driver=%s affected=%s min=%s max=%s current=%s\\n' $policy "
        "$available $freqs $(cat $path/scaling_driver) $affected "
        "$(cat $path/scaling_min_freq) $(cat $path/scaling_max_freq) "
        "$(cat $path/scaling_cur_freq); done; "
        "printf 'CPUFREQ_META cpu_count=%s guest_contract=identical "
        "performance_coupling=unsupported\\n' $cpu_count"
    )
    defaults = _wrap(
        "for policy in $policies; do value=$(cat $root/$policy/scaling_governor); "
        "test x$value = xschedutil; printf 'CPUFREQ_DEFAULT policy=%s "
        "governor=%s\\n' $policy $value; done"
    )
    set_governors = _mutate(
        "for policy in $policies; do path=$root/$policy; for governor in "
        "$governors; do printf '%s\\n' $governor > $path/scaling_governor; "
        "actual=$(cat $path/scaling_governor); test x$actual = x$governor; "
        "printf 'CPUFREQ_GOVERNOR policy=%s requested=%s actual=%s\\n' "
        "$policy $governor $actual; done; done"
    )
    driver = _wrap(
        "for policy in $policies; do value=$(cat $root/$policy/scaling_driver); "
        "test x$value = xscmi; printf 'CPUFREQ_DRIVER policy=%s driver=%s\\n' "
        "$policy $value; done"
    )
    current = _mutate(
        "for policy in $policies; do path=$root/$policy; for governor in "
        "$governors; do printf '%s\\n' $governor > $path/scaling_governor; "
        'frequency=$(cat $path/scaling_cur_freq); case " $opps " in '
        '*" $frequency "*) ;; *) exit 1;; esac; printf \'CPUFREQ_CURRENT '
        "policy=%s governor=%s frequency=%s\\n' $policy $governor $frequency; "
        "done; done"
    )
    affected = _wrap(
        "for policy in $policies; do first=${policy#policy}; expected=$(seq "
        "$first $((first+3)) | xargs | tr ' ' ','); actual=$(cat "
        "$root/$policy/affected_cpus | xargs | tr ' ' ','); "
        "test x$actual = x$expected; printf 'CPUFREQ_AFFECTED policy=%s "
        "cpus=%s\\n' $policy $actual; done"
    )
    invalid_governor = _mutate(
        "for policy in $policies; do path=$root/$policy; before=$(cat "
        "$path/scaling_governor); rejected=0; printf '%s\\n' invalid-governor "
        "> $path/scaling_governor || rejected=1; after=$(cat "
        "$path/scaling_governor); test $rejected -eq 1 -a x$after = x$before; "
        "printf 'CPUFREQ_INVALID_GOVERNOR policy=%s rejected=%s unchanged=1\\n' "
        "$policy $rejected; done"
    )
    minimum = _mutate(
        "for policy in $policies; do path=$root/$policy; "
        "ceiling=$(cat $path/scaling_max_freq); "
        "for frequency in $(cat $path/scaling_available_frequencies); do "
        "printf '%s\\n' $frequency > $path/scaling_min_freq; "
        "wait_limits $frequency $ceiling; printf "
        "'CPUFREQ_MIN policy=%s frequency=%s applied=1\\n' $policy $frequency; "
        "done; done"
    )
    maximum = _mutate(
        "for policy in $policies; do path=$root/$policy; "
        "floor=$(cat $path/scaling_min_freq); "
        "for frequency in $(cat $path/scaling_available_frequencies); do "
        "printf '%s\\n' $frequency > $path/scaling_max_freq; "
        "wait_limits $floor $frequency; printf "
        "'CPUFREQ_MAX policy=%s frequency=%s applied=1\\n' $policy $frequency; "
        "done; done"
    )
    negative = _mutate(
        # Linux accepts numeric QoS requests and clamps the effective limits.
        "for policy in $policies; do path=$root/$policy; before_min=$(cat "
        "$path/scaling_min_freq); before_max=$(cat $path/scaling_max_freq); "
        "requested_min=$((before_max+100000)); "
        "printf '%s\\n' $requested_min > $path/scaling_min_freq; "
        "wait_limits $before_max $before_max; "
        "high_min=$observed_min; high_max=$observed_max; "
        "printf '%s\\n' $before_min > $path/scaling_min_freq; "
        "wait_limits $before_min $before_max; "
        "requested_max=$((before_min-100000)); "
        "printf '%s\\n' $requested_max > $path/scaling_max_freq; "
        "wait_limits $before_min $before_min; "
        "printf 'CPUFREQ_NEGATIVE policy=%s requested_min=%s requested_max=%s "
        "before_min=%s before_max=%s high_min=%s high_max=%s low_min=%s "
        "low_max=%s\\n' $policy $requested_min $requested_max $before_min "
        "$before_max $high_min $high_max $observed_min $observed_max; done"
    )
    return (
        policy,
        defaults,
        set_governors,
        driver,
        current,
        affected,
        invalid_governor,
        minimum,
        maximum,
        negative,
    )
