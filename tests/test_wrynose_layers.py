# SPDX-License-Identifier: MIT
from pathlib import Path
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/templates"


def test_layer_submodules_match_apollo_pins():
    pins = yaml.safe_load((ROOT / "sw-ref-stack/yocto/kas/repos.pinned.yml").read_text())
    repos = pins["overrides"]["repos"]
    paths = subprocess.check_output(
        ["git", "config", "-f", ROOT / ".gitmodules", "--get-regexp", r"^submodule\.layers/.*\.path$"],
        text=True,
    )
    assert {line.split()[1] for line in paths.splitlines()} == {f"layers/{name}" for name in repos}
    for name, pin in repos.items():
        revision = subprocess.check_output(
            ["git", "-C", ROOT / "layers" / name, "rev-parse", "HEAD"], text=True
        ).strip()
        # Apollo uses the Wrynose revision before the Corstone and CI updates.
        expected = pin["commit"]
        if name == "meta-arm":
            expected = "052c2cf333ecf16fc2ded4c5d09749ebaff8c0c5"
        assert revision == expected, name


@pytest.mark.parametrize("profile", ["apollo-qvp", "apollo-fvp", "apollo-qvp-xen"])
def test_templates_load_original_layers(profile):
    template = (TEMPLATES / profile / "bblayers.conf.sample").read_text()
    paths = {
        Path(token.replace("##OEROOT##", str(ROOT / "layers/openembedded-core"))).resolve()
        for token in template.split()
        if token.startswith("##OEROOT##/")
    }
    for layer in ("meta-arm", "meta-arm-toolchain"):
        assert ROOT / "layers/meta-arm" / layer in paths
    for layer in ("meta-integrity", "meta-efi-secure-boot", "meta-signing-key",
                  "meta-secure-core-common"):
        assert ROOT / "layers/meta-secure-core" / layer in paths
