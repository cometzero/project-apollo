import stat
import struct
from scripts.run import run_qbox_apollo_fvp_full as runner

import pytest

from scripts.run import provision_qvp_rse_otp as otp


def generated_image():
    image = bytearray(otp.OTP_SIZE)
    struct.pack_into("<4I", image, 0xe0, 0xffff, 1, 0x800, 1)
    struct.pack_into("<HH", image, 0x100, 0x654, 0x13c)
    image[0x660:0x690] = bytes(range(48))
    return image


@pytest.mark.parametrize("failure", [None, "exit", "order", "authentication", "otp"])
def test_provision_publishes_only_authenticated_private_image(tmp_path, monkeypatch, failure):
    output = tmp_path / "session-otp"
    output.touch()
    deployed = tmp_path / "deploy" / "otp"
    deployed.parent.mkdir()
    deployed.touch()
    args = runner.parse_args(["--out-dir", str(tmp_path / "run"), "--rse-otp", str(deployed)])
    args.out_dir.mkdir()
    monkeypatch.setenv("FVP_CSS_ZENA_CFG2", "/nonexistent")

    def run(child, images):
        assert child.rse_flash_state is None and not child.no_copy_writable_flash
        assert child.provision_blank_rse_otp and not child.keep_running_after_pass
        assert "platform.rse_lcm_regs.lcs=0xcccc3c3c" in child.platform_param
        assert "platform.rse_lcm_regs.tp_mode=0x33cc" in child.platform_param
        assert images["rse_otp"].read_bytes() == bytes(otp.OTP_SIZE)
        candidate = child.out_dir / "writable-images" / images["rse_otp"].name
        candidate.parent.mkdir()
        candidate.write_bytes(generated_image() if failure != "otp" else bytes(otp.OTP_SIZE))
        markers = list(otp.MILESTONES)
        if failure == "order":
            markers.reverse()
        if failure == "authentication":
            markers.pop(-2)
        (child.out_dir / "qbox-rse.log").write_text("\n".join(markers))
        return int(failure == "exit"), []

    monkeypatch.setattr(runner, "run_child", run)
    if failure:
        with pytest.raises(RuntimeError):
            runner.provision_otp(output, args, {"rse_otp": deployed})
        assert output.read_bytes() == b""
    else:
        runner.provision_otp(output, args, {"rse_otp": deployed})
        assert output.read_bytes() == generated_image()
        assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert deployed.read_bytes() == b""


def test_refuses_to_replace_nonblank_or_symlink(tmp_path):
    current = tmp_path / "current"
    current.write_bytes(generated_image())
    link = tmp_path / "link"
    link.symlink_to(current)
    for path in (current, link):
        with pytest.raises(RuntimeError, match="refusing to replace"):
            otp.publish_otp(path, tmp_path / "candidate", "")
    assert current.read_bytes() == generated_image() and link.is_symlink()


def test_invalid_header_cannot_be_reused(tmp_path):
    path = tmp_path / "otp"
    assert not otp.is_provisioned_otp(path)
    image = generated_image()
    image[0x660:0x690] = bytes(48)
    path.write_bytes(image)
    assert not otp.is_provisioned_otp(path)
    struct.pack_into("<HH", image, 0x100, 0xfff0, 0x100)
    path.write_bytes(image)
    assert not otp.is_provisioned_otp(path)
