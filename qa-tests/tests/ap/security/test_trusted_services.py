# SPDX-License-Identifier: MIT
"""Keep each PSA suite observable when optional packages are absent."""
import pytest

from scripts.run.qbox_validation.reuse_trusted_services import SUITES, _suite_command, _suite_passes

pytestmark = [pytest.mark.domain("ap"), pytest.mark.category("security"),
              pytest.mark.image("product-only")]


@pytest.mark.parametrize("suite", SUITES, ids=lambda suite: suite.key)
def test_psa_api(deploy_dir, request, suite):
    if suite.key == "iat":
        manifest = deploy_dir / f"nexios-image-{deploy_dir.name}.manifest"
        if manifest.is_file() and not any(line.startswith("ts-psa-iat-api-test ")
                                          for line in manifest.read_text().splitlines()):
            pytest.skip("ts-psa-iat-api-test absent from the product manifest")
    session_manager = request.getfixturevalue("session_manager")
    output = session_manager.run_cmd("ap", _suite_command(suite), 2400)
    assert _suite_passes(output, suite), output[-1000:]
