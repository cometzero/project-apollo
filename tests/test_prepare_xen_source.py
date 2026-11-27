# SPDX-License-Identifier: MIT
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
XEN = Path("hsoc-stack/components/primary_compute/xen")
PREPARE = ROOT / "scripts/setup/prepare_xen_source.sh"


def test_prepare_xen_submodule(tmp_path):
    if not (ROOT / XEN / ".git").exists():
        pytest.skip("Xen submodule is not initialized")
    checkout = tmp_path / "Xen source"
    subprocess.run(["git", "clone", "--quiet", "--shared", "--no-checkout",
                    "--separate-git-dir", tmp_path / "metadata",
                    ROOT / XEN, checkout], check=True)
    pin = subprocess.check_output(["git", "rev-parse", f":{XEN}"], cwd=ROOT, text=True).strip()

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=checkout)

    git("checkout", "--quiet", pin)
    (checkout / "developer-note").write_text("staged locally\n")
    git("add", "developer-note")
    index = git("write-tree")

    # A conflict near the end of the series must leave the earlier files alone.
    header = checkout / "xen/include/public/xsm/silo.h"
    header.write_text("local changes\n")
    assert subprocess.run([PREPARE, checkout], capture_output=True).returncode != 0
    assert not git("diff")
    assert header.read_text() == "local changes\n"
    header.unlink()

    subprocess.run([PREPARE, checkout], check=True)
    assert "XEN_SILO_BIND_IOREQ" in header.read_text()
    changeset = subprocess.check_output(["./xen/tools/scmversion"], cwd=checkout)
    assert b"git:" + git("rev-parse", "--short", pin).strip() in changeset
    libxl = (checkout / "tools/libs/light/libxl_nocpuid.c").read_text()
    assert libxl.index('#include "libxl_json.h"') < libxl.index("yajl_gen_status")
    changes = git("diff")
    assert changes
    subprocess.run([PREPARE, checkout], check=True)
    assert git("diff") == changes

    git("restore", "--worktree", "--", ".")
    assert header.exists()
    subprocess.run([PREPARE, checkout], check=True)
    assert git("diff") == changes
    assert git("write-tree") == index
