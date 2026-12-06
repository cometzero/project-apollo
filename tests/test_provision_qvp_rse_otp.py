import stat
import struct
import subprocess

import pytest

from scripts.run import provision_qvp_rse_otp as otp


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    model = tmp_path / "install/bin" / otp.MODEL
    model.parent.mkdir(parents=True)
    model.touch(mode=0o700)
    plugins = model.parent.parent / "plugins"
    plugins.mkdir()
    (plugins / "Crypto.so").touch()
    monkeypatch.setenv("FVP_CSS_ZENA_CFG2", str(model))
    inputs = [tmp_path / name for name in ("rom", "flash", "bundle")]
    for path in inputs:
        path.write_bytes(path.name.encode())
    return inputs


def generated_image():
    image = bytearray(otp.OTP_SIZE)
    struct.pack_into("<4I", image, 0xe0, 0xffff, 1, 0x800, 1)
    struct.pack_into("<HH", image, 0x100, 0x654, 0x13c)
    image[0x660:0x690] = bytes(range(48))
    return image


@pytest.mark.parametrize("failure", [None, "version", "timeout", "authentication", "otp"])
def test_provision_publishes_only_authenticated_private_image(tmp_path, monkeypatch, inputs, failure):
    output = tmp_path / "session-otp"
    output.touch()
    expected = generated_image()
    monkeypatch.setenv("LD_LIBRARY_PATH", "/yocto/qbox/lib")

    def run(command, **options):
        assert command[:4] == ["unshare", "--user", "--net", "--"]
        assert "LD_LIBRARY_PATH" not in options["env"]
        assert options["env"]["FVP_CSS_ZENA_CFG2"] == str(tmp_path / "install/bin" / otp.MODEL)
        work = options["cwd"]
        assert work.parent == output.parent and work != output.parent
        if "--version" in command:
            version = b"11.31.25" if failure == "version" else otp.RELEASE.encode()
            return subprocess.CompletedProcess(command, 0, stdout=version, stderr=b"")
        assert options["stdin"] == subprocess.DEVNULL and options["timeout"] > 0
        assert command[command.index("--data") + 1] == f"css.smb.rseil.rse.sram1={inputs[2]}@0x20000"
        assert "css.smb.rseil.rse_flashloader.fname=flash.img" in command
        assert (work / "flash.img").read_bytes() == inputs[1].read_bytes()
        (work / "flash.img").write_bytes(b"model changed its copy")
        (work / "otp.img").write_bytes(expected if failure != "otp" else bytes(otp.OTP_SIZE))
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, options["timeout"])
        markers = [otp.SE, otp.VALIDATED, otp.DECRYPTED]
        if failure == "authentication":
            markers.reverse()
        (work / "rse.log").write_bytes(b"\r\n".join(b"[INF] " + m for m in markers))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(otp.subprocess, "run", run)
    if failure:
        with pytest.raises(RuntimeError):
            otp.provision_otp(output, *inputs)
        assert output.read_bytes() == b""
    else:
        otp.provision_otp(output, *inputs)
        assert output.read_bytes() == expected
        assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert not list(tmp_path.glob(".rse-otp-*"))
    assert inputs[1].read_bytes() == b"flash"


def test_refuses_to_replace_nonblank_or_symlink(tmp_path, inputs):
    current = tmp_path / "current"
    current.write_bytes(generated_image())
    link = tmp_path / "link"
    link.symlink_to(current)
    for path in (current, link):
        with pytest.raises(RuntimeError, match="refusing to replace"):
            otp.provision_otp(path, *inputs)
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
