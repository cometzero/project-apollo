import pytest

from scripts.run.qbox_apollo_runtime import patch_boot_entry_options, prepare_rootfs_for_qbox


def test_vmcu_preserves_bsp_entry_and_replaces_only_its_argument():
    entry = "linux /Image\noptions root=PARTUUID=123 init=/init rw apollo.vmcu=0\ndevicetree /board.dtb\n"
    patched, _, _ = patch_boot_entry_options(entry, profile="none", vmcu=True)
    assert patched == entry.replace("vmcu=0", "vmcu=1")
    assert patch_boot_entry_options(patched, profile="none", vmcu=True)[0] == patched


def test_vmcu_requires_bsp_init():
    with pytest.raises(RuntimeError, match="BSP boot entry"):
        patch_boot_entry_options("options root=PARTUUID=123 rw", profile="none", vmcu=True)


def test_product_disk_is_untouched_with_vmcu(tmp_path, monkeypatch):
    monkeypatch.setenv("QBOX_APOLLO_VMCU_UART_ENDPOINT", "test")
    disk = tmp_path / "nexios-image-apollo-qvp.wic"
    result, info = prepare_rootfs_for_qbox(disk, tmp_path, profile="none")
    assert result == disk and not info["changed"]
