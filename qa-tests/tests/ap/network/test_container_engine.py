# SPDX-License-Identifier: MIT
"""Cfg2 Baremetal Podman lifecycle and bridge connectivity."""
from contextlib import contextmanager
from ipaddress import IPv4Address
import os
import re
import shlex
import uuid

import pytest

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("network"),
              pytest.mark.image("product-only")]


@pytest.fixture
def image(cfg2_testdata):
    mirror = (os.getenv("MIRROR_DOCKER") or cfg2_testdata.get("MIRROR_DOCKER")
              or "docker.io/library").rstrip("/")
    ref = os.getenv("CE_TEST_IMAGE") or f"{mirror}/alpine:3.22"
    assert re.fullmatch(r"[a-zA-Z0-9\[][a-zA-Z0-9._/:@+\[\]-]*", ref), ref
    return shlex.quote(ref)


def test_container_engine_pull_image(session_manager, image):
    run = session_manager.run_cmd
    run("ap", f"podman pull -- {image}", 3600)
    run("ap", f"podman image exists {image}", 300)


@contextmanager
def _container(session_manager, image, network):
    run = session_manager.run_cmd
    name = f"apollo-qa-{uuid.uuid4().hex}"
    try:
        output = run("ap", f"podman run -id --init --network={network} "
                     f"--name {name} -- {image} /bin/sh", 3600)
        cid = re.search(r"(?m)^[0-9a-f]{64}$", output)
        assert cid, output
        yield cid[0]
    finally:
        run("ap", f"podman rm -f --ignore {name}", 600)
    rc, output = session_manager.execute_command_with_prompt_capture(
        "ap", f"podman container exists {name}", 300)
    assert rc == 1, (rc, output)


def test_container_engine_run_container(session_manager, image):
    with _container(session_manager, image, "none") as cid:
        running = session_manager.run_cmd("ap", f"podman ps --no-trunc -q --filter id={cid}", 300)
        assert cid in running.splitlines(), running


def test_container_engine_bridge(session_manager, image):
    # Send ICMP from Linux so the container needs no NET_RAW capability.
    with _container(session_manager, image, "bridge") as cid:
        run = session_manager.run_cmd
        address = run("ap", "podman inspect --format "
                      "'{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' " + cid, 300)
        ip = IPv4Address(address)
        assert not ip.is_loopback and not ip.is_unspecified, ip
        run("ap", f"ping -c 1 -W 10 {ip}", 180)


def test_container_engine_network_connectivity(session_manager, image):
    output = session_manager.run_cmd(
        "ap", f"podman run --rm --network=bridge -- {image} apk update", 3600)
    assert re.search(r"(?m)^OK: [1-9]\d+ distinct packages available", output), output
