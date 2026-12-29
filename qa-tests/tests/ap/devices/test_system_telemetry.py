#
# SPDX-FileCopyrightText: <text>Copyright 2026 Arm Limited and/or its
# affiliates <open-source-office@arm.com></text>
#
# SPDX-License-Identifier: MIT

# cspell:ignore tstamp

import re
import time

import pytest

from test_automation.checks.profiles import run_ap_command

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("devices"), pytest.mark.image("product-only")]


def _field(output, label):
    match = re.search(rf"^\s*{re.escape(label)}\s*:\s*(.+?)\s*$", output, re.M)
    if not match:
        raise AssertionError(f"Missing '{label}' in stlm output:\n{output}")
    return match.group(1)


def _split_stlm_output(output):
    """Return the instance and Data Event sections from stlm output."""
    instance_output, separator, de_output = output.partition(
        "Data Events (DEs)"
    )
    if not separator:
        raise AssertionError(f"Missing Data Event inventory:\n{output}")
    return instance_output, de_output


def parse_de_inventory(de_output):
    """Return stlm Data Event descriptions indexed by DE ID."""
    inventory = {}
    blocks = re.split(r"(?=^DE ID\s*:)", de_output, flags=re.M)
    for block in blocks:
        id_match = re.search(r"^DE ID\s*:\s*0x([0-9a-fA-F]+)", block, re.M)
        if not id_match:
            continue
        de_id = int(id_match.group(1), 16)
        assert de_id not in inventory, f"Duplicate Data Event {de_id}"
        inventory[de_id] = {
            "name": _field(block, "Name"),
            "telemetry": _field(block, "Telemetry Enabled"),
            "timestamp": _field(block, "TimeStamp Enabled"),
            "data_size": int(_field(block, "Data Size")),
            "timestamp_rate": int(_field(block, "TimeStamp Rate (Khz)")),
        }
    return inventory


def parse_samples(output):
    """Return the DE ID, timestamp and value printed by stlm get commands."""
    return [
        {
            "id": int(de_id, 16),
            "timestamp": int(timestamp),
            "value": int(value),
        }
        for de_id, timestamp, value in re.findall(
            r"^Sample DE ID\s*:\s*0x([0-9a-fA-F]+)\s*$.*?"
            r"^Sample TimeStamp\s*:\s*(\d+)\s*$.*?"
            r"^Sample Value\s*:\s*(\d+)\s*$",
            output,
            re.M | re.S,
        )
    ]


class TestSystemTelemetry:
    """Validate System Telemetry through the STLM userspace tool."""

    SAMPLE_TIMEOUT = 120
    SAMPLE_POLL_INTERVAL = 1

    @pytest.fixture(autouse=True)
    def configure(self, platform_base_obj):
        self.expected = platform_base_obj.config_data["system_telemetry"]
        assert self.expected["des"], "Missing system_telemetry.des platform configuration"

    @property
    def instance(self):
        """Return the STLM instance configured for the active platform."""
        return self.expected["instance"]

    @property
    def expected_des(self):
        """Return Data Event expectations for the active platform."""
        return self.expected["des"]

    def _set_instance(self, platform_base_obj, state):
        interval = ""
        if state == "enable":
            expected_interval = self.expected["interval"]
            interval = (
                f" secs={expected_interval['seconds']}"
                f" exp={expected_interval['exponent']}"
            )
        run_ap_command(
            platform_base_obj,
            f"stlm {self.instance} set instance telemetry={state}{interval}",
        )

    def _set_des(self, platform_base_obj, state, de_id=None):
        selector = "all" if de_id is None else f"de_id={de_id}"
        run_ap_command(
            platform_base_obj,
            f"stlm {self.instance} set {selector} telemetry={state} tstamp={state}",
        )

    def _disable_telemetry(self, platform_base_obj):
        """Attempt both instance and Data Event cleanup operations."""
        try:
            self._set_instance(platform_base_obj, "disable")
        finally:
            self._set_des(platform_base_obj, "disable")

    def _check_enabled(self, platform_base_obj, enabled):
        output = run_ap_command(platform_base_obj, f"stlm {self.instance}")
        instance, events = _split_stlm_output(output)
        assert _field(instance, "Telemetry Enabled") == ("Yes" if enabled else "No")
        inventory = parse_de_inventory(events)
        assert set(inventory) == set(self.expected_des)
        for de_id, de in inventory.items():
            assert de["name"] == self.expected_des[de_id]["name"]
            expected = "Yes" if de_id in enabled else "No"
            assert de["telemetry"] == de["timestamp"] == expected, de
        return instance

    def _check_disabled_de(self, platform_base_obj, de_id):
        # The Linux SCMI_TLM_BATCH_READ ioctl maps a disabled DE to EINVAL.
        # stlm prints the ioctl error and exits with -1 (255 in the shell).
        manager = platform_base_obj.mgr
        rc, output = manager.execute_command_with_prompt_capture(
            manager.get_port("ap"), f"stlm {self.instance} get de_id={de_id}",
            timeout=120,
        )
        assert rc == 255, f"Disabled DE {de_id} read returned {rc}: {output}"
        assert "Unable to fetch DE telemetry data: Invalid argument" in output, output
        assert "Sample DE ID" not in output, output

    def _wait_for_samples(self, platform_base_obj, previous=None, de_id=None):
        """Poll until each requested DE has valid, optionally newer, data."""
        selector = "all" if de_id is None else f"de_id={de_id}"
        expectation = "timestamps newer than the previous samples"
        if previous is None:
            expectation = "non-zero timestamps"

        deadline = time.monotonic() + self.SAMPLE_TIMEOUT
        last_output = ""

        while True:
            last_output = run_ap_command(
                platform_base_obj, f"stlm {self.instance} get {selector}"
            )
            samples_by_id = self._expected_samples(last_output, de_id)

            if self._timestamps_ready(samples_by_id, previous):
                return samples_by_id

            if time.monotonic() >= deadline:
                raise AssertionError(
                    f"Timed out waiting for System Telemetry {selector} to have "
                    f"{expectation}.\nLast stlm output:\n{last_output}"
                )

            time.sleep(self.SAMPLE_POLL_INTERVAL)

    def _expected_samples(self, output, de_id=None):
        """Return samples only when every expected DE occurs exactly once."""
        samples = parse_samples(output)
        samples_by_id = {sample["id"]: sample for sample in samples}

        expected = set(self.expected_des) if de_id is None else {de_id}
        if len(samples) != len(expected) or set(samples_by_id) != expected:
            return {}
        return samples_by_id

    def _timestamps_ready(self, samples_by_id, previous):
        """Return whether timestamps are valid and newer when requested."""
        if not samples_by_id:
            return False
        if any(sample["timestamp"] <= 0 for sample in samples_by_id.values()):
            return False
        if previous is None:
            return True
        return all(
            samples_by_id[de_id]["timestamp"] > previous[de_id]["timestamp"]
            for de_id in samples_by_id
        )

    def test_01_tool_and_instance_discovery(self, platform_base_obj):
        """Check that the userspace tool and telemetry device are present."""
        run_ap_command(platform_base_obj, "command -v stlm")
        output = run_ap_command(platform_base_obj, "stlm")
        assert re.search(rf"\b{self.instance}\b", output), output

    def test_02_protocol_inventory(self, platform_base_obj):
        """Validate protocol, SHMTI, interval and Data Event discovery."""
        self._disable_telemetry(platform_base_obj)
        output = run_ap_command(platform_base_obj, f"stlm {self.instance}")
        instance, de_output = _split_stlm_output(output)

        assert int(_field(output, "Version"), 16) == self.expected["version"]
        assert int(_field(output, "Number of DEs")) == len(self.expected_des)
        assert (
            int(_field(output, "Number of Groups"))
            == self.expected["group_count"]
        )
        assert (
            int(_field(output, "Number of Intervals"))
            == self.expected["interval_count"]
        )
        shmti = self.expected["shmti"]
        assert int(_field(output, "Number of SHMTIs")) == shmti["count"]
        assert int(_field(output, "SHMTI ID"), 16) == shmti["id"]
        assert int(_field(output, "SHMTI Length")) == shmti["length"]
        assert _field(instance, "Telemetry Enabled") == "No"

        inventory = parse_de_inventory(de_output)
        assert set(inventory) == set(self.expected_des)
        for de_id, expected_de in self.expected_des.items():
            actual_de = inventory[de_id]
            assert actual_de["name"] == expected_de["name"]
            assert actual_de["data_size"] == expected_de["data_size"]
            assert (
                actual_de["timestamp_rate"]
                == expected_de["timestamp_rate_khz"]
            )
            assert actual_de["telemetry"] == "No"
            assert actual_de["timestamp"] == "No"

    def test_03_enable_read_disable(self, platform_base_obj):
        """Enable telemetry, validate updates, and restore disabled state."""
        try:
            self._set_des(platform_base_obj, "enable")
            self._set_instance(platform_base_obj, "enable")

            instance = self._check_enabled(platform_base_obj, self.expected_des)
            expected_interval = self.expected["interval"]
            assert (
                int(_field(instance, "Seconds"))
                == expected_interval["seconds"]
            )
            assert (
                int(_field(instance, "Exponent"))
                == expected_interval["exponent"]
            )
            first_by_id = self._wait_for_samples(platform_base_obj)

            for de_id in self.expected_des:
                output = run_ap_command(
                    platform_base_obj,
                    f"stlm {self.instance} get de_id={de_id}",
                )
                samples = parse_samples(output)
                assert len(samples) == 1, output
                assert samples[0]["id"] == de_id
                assert samples[0]["timestamp"] > 0

            assert first_by_id[0]["value"] >= first_by_id[1]["value"]

            self._wait_for_samples(
                platform_base_obj,
                previous=first_by_id,
            )
        finally:
            self._disable_telemetry(platform_base_obj)

        self._check_enabled(platform_base_obj, set())

    def test_04_independent_de_publication(self, platform_base_obj):
        """Pause each sensor DE while its peer keeps publishing fresh data."""
        self._check_enabled(platform_base_obj, set())
        try:
            self._set_des(platform_base_obj, "enable")
            self._set_instance(platform_base_obj, "enable")
            previous = self._wait_for_samples(platform_base_obj)
            for paused, active in ((0, 1), (1, 0)):
                self._set_des(platform_base_obj, "disable", paused)
                self._check_enabled(platform_base_obj, {active})
                self._check_disabled_de(platform_base_obj, paused)

                # Bulk reads compact enabled samples. Address the remaining DE
                # directly and require progress between two post-disable reads.
                peer = self._wait_for_samples(platform_base_obj, previous, active)
                previous.update(self._wait_for_samples(platform_base_obj, peer, active))
                self._set_des(platform_base_obj, "enable", paused)
                self._check_enabled(platform_base_obj, self.expected_des)
                previous = self._wait_for_samples(platform_base_obj, previous)
        finally:
            self._disable_telemetry(platform_base_obj)
            self._check_enabled(platform_base_obj, set())
