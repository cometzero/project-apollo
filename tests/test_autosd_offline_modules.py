"""Offline staging validates archive boundaries and enables early PFDI."""
import io
import hashlib
from pathlib import Path
import sys
import shlex
import stat
import tarfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/run"))
import autosd_offline_modules as offline

DRIVERS = ("remoteproc/arm_si_rproc.ko", "net/rpmsg_net.ko", "misc/pfdi_misc.ko")


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    entries = {Path(driver).stem: {"release": "test", "vermagic": "test SMP", "sha256": hashlib.sha256(b"test").hexdigest(),
                                   "target": "/usr/lib/modules/test/kernel/drivers/" + driver}
               for driver in DRIVERS}
    cli = tmp_path / "pfdi-cli"
    cli.write_bytes(b"tool")
    pfdi = entries.pop("pfdi_misc")
    monkeypatch.setattr(offline, "module_inputs", lambda _: entries)
    monkeypatch.setattr(offline, "pfdi_inputs", lambda _: {"pfdi_misc.ko": pfdi, "pfdi-cli": {
        "path": str(cli), "target": "/usr/bin/pfdi-cli", "mode": "0755"}})
    return tmp_path / "modules.tgz"


def archive(path, extra=None, drivers=DRIVERS):
    with tarfile.open(path, "w:gz") as target:
        for driver in drivers:
            entry = tarfile.TarInfo("lib/modules/test/kernel/drivers/" + driver)
            entry.size = 4
            target.addfile(entry, io.BytesIO(b"test"))
        if extra:
            target.addfile(extra)


def test_preboot_payload_and_selinux_relabel(inputs, monkeypatch):
    archive(inputs)
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        if command[0] == "depmod":
            root = Path(command[2])
            assert (root / "lib/modules/test/kernel/drivers/net/rpmsg_net.ko").read_bytes() == b"test"
        elif "--rw" in command:
            lines = kwargs["input"].splitlines()
            tar_index = next(i for i, line in enumerate(lines) if line.startswith("tar-in "))
            assert all(line.startswith("mkdir-p ") for line in lines[:tar_index])
            with tarfile.open(shlex.split(lines[tar_index])[1]) as payload:
                assert "etc/systemd/system/multi-user.target.wants/apollo-pfdi.service" in payload.getnames()
                assert "usr/libexec/apollo-pfdi-check" in payload.getnames()
                assert payload.extractfile("usr/bin/pfdi-cli").read() == b"tool"
                assert not any("/updates/" in member.name for member in payload)
                assert "lib" not in payload.getnames()
                assert all(member.uid == member.gid == 0 for member in payload)
            assert set(lines[tar_index + 1:tar_index + 4]) == {
                "rm-f /usr/lib/modules/test/updates/" + Path(driver).name for driver in DRIVERS}
            assert all(line.startswith("lsetxattr security.selinux ") for line in lines[tar_index + 4:])
        else:
            assert "download" in command
            Path(command[-1]).write_text("/.* system_u:object_r:default_t:s0\n")
    monkeypatch.setattr(offline.subprocess, "run", run)
    def output(command, **kwargs):
        if "is-file" in command:
            assert command[-1] == "followsymlinks:true"
        if "is-file" in command and command[-2].endswith((".local", ".subs", ".subs_dist")):
            return "false\n"
        if command[-1] == "/etc/selinux/config":
            return "SELINUX=enforcing\nSELINUXTYPE=automotive\n"
        return "/dev/sda3: ext4\n" if command[-1] == "list-filesystems" else "ID=autosd\n" if "cat" in command else "true\n"
    monkeypatch.setattr(offline.subprocess, "check_output", output)
    result = offline.prepare("private.wic", inputs, "build")
    assert result["status"] == "INSTALLED"
    assert calls[-1][0] == "guestfish"


@pytest.mark.parametrize("name,link", [("lib/modules/test/../../escape", None), ("lib/modules/test/updates/pfdi_misc.ko", None),
    ("lib/modules/test/evil", "/etc/passwd"), ("lib/modules/test/evil", "../../../escape")])
def test_unsafe_archive_rejected_before_disk_access(inputs, monkeypatch, name, link):
    entry = tarfile.TarInfo(name)
    if link:
        entry.type, entry.linkname = tarfile.SYMTYPE, link
    archive(inputs, entry)
    monkeypatch.setattr(offline.subprocess, "run", lambda *a, **k: pytest.fail("disk or depmod accessed"))
    with pytest.raises(ValueError, match="archive"):
        offline.prepare("private.wic", inputs, "build")


def test_archive_requires_matching_in_tree_modules(inputs, monkeypatch):
    archive(inputs, drivers=DRIVERS[:-1])
    monkeypatch.setattr(offline.subprocess, "run", lambda *a, **k: pytest.fail("disk or depmod accessed"))
    with pytest.raises(ValueError, match="archive.*pfdi_misc.ko"):
        offline.prepare("private.wic", inputs, "build")


def test_guest_policy_labels_files_and_symlinks(tmp_path):
    policy = tmp_path / "file_contexts"
    policy.write_text("/usr/libexec/.* -- system_u:object_r:bin_t:s0\n/etc/.* system_u:object_r:etc_t:s0\n")
    assert offline.file_contexts(policy, [("/usr/libexec/apollo-pfdi-check", stat.S_IFREG | 0o755),
        ("/etc/systemd/system/multi-user.target.wants/apollo-pfdi.service", stat.S_IFLNK | 0o777)]) == [
        ("/usr/libexec/apollo-pfdi-check", "system_u:object_r:bin_t:s0"),
        ("/etc/systemd/system/multi-user.target.wants/apollo-pfdi.service", "system_u:object_r:etc_t:s0")]
