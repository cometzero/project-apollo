from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import subprocess


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "run_qbox_yocto.sh"


def touch_file(path: Path, content: str = "x\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def create_provider(yocto_build: Path) -> dict[str, str]:
    provider_root = (
        yocto_build
        / "tmp/sysroots-components/x86_64/qbox-apollo-qvp-native/usr"
    )
    bindir = provider_root / "bin"
    libdir = provider_root / "lib"
    module_dir = libdir / "qbox/modules"
    data_dir = provider_root / "share/qbox"
    recipe_sysroot_native = (
        yocto_build
        / "tmp/work/x86_64-linux/qbox-apollo-qvp-native/1.0/recipe-sysroot-native"
    )

    touch_file(bindir / "platforms-vp")
    (bindir / "platforms-vp").chmod(0o755)
    touch_file(data_dir / "platforms/apollo/apollo-qvp.lua", "return {}\n")
    module_dir.mkdir(parents=True, exist_ok=True)
    recipe_sysroot_native.mkdir(parents=True, exist_ok=True)
    return {
        "bindir": str(bindir),
        "libdir": str(libdir),
        "module_dir": str(module_dir),
        "data_dir": str(data_dir),
        "recipe_sysroot_native": str(recipe_sysroot_native),
    }


def create_deploy_artifacts(deploy: Path, work: Path) -> None:
    for path in (
        deploy / "efi-capsule-update-disk-image-apollo-qvp.img",
        deploy / "rse-rom-image.img",
        deploy / "rse-flash-image.img",
        deploy / "rse-otp-image.img",
        deploy / "ap-flash-image.img",
        deploy / "bl2.elf",
        deploy / "combined_provisioning_message.bin",
        deploy / "apollo-qvp.dtb",
        deploy / "si0_ramfw.bin",
        deploy / "zephyr-demos-cl1.bin",
        deploy / "zephyr-demos-cl1.elf",
        work / "trusted-firmware-m/2.2.2+git/build/bin/bl1_2.elf",
        work / "trusted-firmware-m/2.2.2+git/build/bin/bl2.elf",
    ):
        touch_file(path)
    (deploy / "rse-otp-image.img").write_bytes(b"otp")


def write_qboxconf(
    qboxconf: Path,
    yocto_build: Path,
    images: dict[str, str],
) -> None:
    provider = create_provider(yocto_build)
    payload = {
        "provider": {
            "name": "qbox-apollo-qvp-native",
            "bindir": provider["bindir"],
            "libdir": provider["libdir"],
            "module_dir": provider["module_dir"],
            "data_dir": provider["data_dir"],
        },
        "sysroot": {
            "components_dir": str(yocto_build / "tmp/sysroots-components"),
            "recipe_sysroot_native": provider["recipe_sysroot_native"],
        },
        "exe": "platforms-vp",
        "config": "platforms/apollo/apollo-qvp.lua",
        "images": images,
    }
    qboxconf.parent.mkdir(parents=True, exist_ok=True)
    qboxconf.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def create_tree(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    yocto_build = tmp_path / "build"
    deploy = yocto_build / "tmp/deploy/images/apollo-qvp"
    work = yocto_build / "tmp/work/apollo_qvp-poky-linux"
    imgdeploy = work / "nexios-image/1.0/deploy-nexios-image-image-complete"
    create_deploy_artifacts(deploy, work)
    return yocto_build, deploy, work, imgdeploy


def run_script(
    yocto_build: Path,
    *,
    args: list[str] | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    clean_env = os.environ.copy()
    for name in (
        "DEPLOY_DIR",
        "YOCTO_WORK_DIR",
        "ARTIFACT_ROOT",
        "QBOX_TOOL_DIR",
        "QBOX_BUILD_DIR",
        "QBOX_CONF",
        "QBOX_CONF_FILE",
        "ROOTFS",
        "EFI_CAPSULE_DISK",
    ):
        clean_env.pop(name, None)
    clean_env.update(
        {
            "TMUX_SESSION": "pytest-qboxconf-images",
            "SSH_PORT_START": "25500",
            "SSH_PORT_END": "25599",
        }
    )
    if env:
        clean_env.update(env)
    command = [
        str(SCRIPT),
        "--machine",
        "apollo-qvp",
        "--build-dir",
        str(yocto_build),
        "--headless",
        "--dry-run",
        *(args or []),
    ]
    return subprocess.run(
        command,
        cwd=ROOT,
        env=clean_env,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def dry_run_argv(output: str) -> list[str]:
    lines = output.splitlines()
    index = lines.index("Headless QBox runner command:")
    return shlex.split(lines[index + 1])


def test_qboxconf_images_with_non_default_names_are_used_by_dry_run(
    tmp_path: Path,
) -> None:
    # Given: qboxconf names a WIC artifact that does not match deploy defaults.
    yocto_build, deploy, _work, _imgdeploy = create_tree(tmp_path)
    custom_rootfs = deploy / "custom-rootfs.wic"
    touch_file(custom_rootfs)
    write_qboxconf(
        deploy / "nexios-image-apollo-qvp.qboxconf",
        yocto_build,
        {"wic": custom_rootfs.name},
    )

    # When: the runner is driven through the public dry-run surface.
    result = run_script(yocto_build)

    # Then: the qboxconf image contract supplies the rootfs path.
    assert result.returncode == 0, result.stderr
    argv = dry_run_argv(result.stdout)
    assert argv[argv.index("--rootfs") + 1] == str(custom_rootfs)


def test_release_boot_without_ap_bl2_debug_elf(tmp_path: Path) -> None:
    build, deploy, _, _ = create_tree(tmp_path)
    (deploy / "bl2.elf").unlink()
    (deploy / "rse-otp-image.img").write_bytes(b"")
    touch_file(deploy / "nexios-image-apollo-qvp.wic")
    write_qboxconf(deploy / "nexios-image-apollo-qvp.qboxconf", build,
                   {"ap_bl2_elf": "missing-debug.elf",
                    "rootfs_wic": "nexios-image-apollo-qvp.wic"})

    result = run_script(build)
    assert result.returncode == 0, result.stderr
    assert "--ap-bl2-elf" not in dry_run_argv(result.stdout)

    result = run_script(build, args=["--ap-bl2-elf", str(deploy / "bad.elf")])
    assert result.returncode != 0
    assert "bad.elf" in result.stderr


def test_explicit_cli_and_env_overrides_win_over_qboxconf_images(
    tmp_path: Path,
) -> None:
    # Given: qboxconf image defaults and explicit operator overrides.
    yocto_build, deploy, _work, _imgdeploy = create_tree(tmp_path)
    qboxconf_rootfs = deploy / "qboxconf-rootfs.wic"
    explicit_rootfs = deploy / "explicit-rootfs.wic"
    env_efi = deploy / "env-efi.img"
    for path in (qboxconf_rootfs, explicit_rootfs, env_efi):
        touch_file(path)
    write_qboxconf(
        deploy / "nexios-image-apollo-qvp.qboxconf",
        yocto_build,
        {
            "rootfs_wic": qboxconf_rootfs.name,
            "efi_capsule_disk": "qboxconf-efi.img",
        },
    )

    # When: CLI rootfs and environment EFI overrides are supplied.
    result = run_script(
        yocto_build,
        args=["--rootfs", str(explicit_rootfs)],
        env={"EFI_CAPSULE_DISK": str(env_efi)},
    )

    # Then: explicit values are passed to the child runner.
    assert result.returncode == 0, result.stderr
    argv = dry_run_argv(result.stdout)
    assert argv[argv.index("--rootfs") + 1] == str(explicit_rootfs)
    assert argv[argv.index("--efi-capsule-disk") + 1] == str(env_efi)


def test_default_qvp_dry_run_discovers_imgdeploy_qboxconf_fallback(
    tmp_path: Path,
) -> None:
    # Given: final deploy has no qboxconf, but targeted do_write_qboxboot_conf output exists.
    yocto_build, _deploy, _work, imgdeploy = create_tree(tmp_path)
    timestamped_rootfs = imgdeploy / "nexios-image-apollo-qvp-20260707142156.wic"
    touch_file(timestamped_rootfs)
    qboxconf = imgdeploy / "nexios-image-apollo-qvp-20260707142156.qboxconf"
    write_qboxconf(
        qboxconf,
        yocto_build,
        {"rootfs_wic": "nexios-image-apollo-qvp.wic"},
    )

    # When: no --qboxconf override is supplied.
    result = run_script(yocto_build)

    # Then: default discovery finds IMGDEPLOYDIR qboxconf and timestamped WIC.
    assert result.returncode == 0, result.stderr
    assert f"qboxconf:      {qboxconf}" in result.stdout
    argv = dry_run_argv(result.stdout)
    assert argv[argv.index("--rootfs") + 1] == str(timestamped_rootfs)


def test_imgdeploy_timestamped_rootfs_wins_over_stale_final_deploy_fixed(
    tmp_path: Path,
) -> None:
    # Given: IMGDEPLOYDIR qboxconf names the fixed rootfs, but only its
    # timestamped sibling exists there while final deploy has a stale fixed WIC.
    yocto_build, deploy, _work, imgdeploy = create_tree(tmp_path)
    timestamped_rootfs = imgdeploy / "nexios-image-apollo-qvp-20260707142156.wic"
    stale_rootfs = deploy / "nexios-image-apollo-qvp.wic"
    for path in (timestamped_rootfs, stale_rootfs):
        touch_file(path)
    write_qboxconf(
        imgdeploy / "nexios-image-apollo-qvp.qboxconf",
        yocto_build,
        {"rootfs_wic": "nexios-image-apollo-qvp.wic"},
    )

    # When: the default qboxconf image resolver runs through dry-run.
    result = run_script(yocto_build)

    # Then: qboxconf-local timestamped WIC is exhausted before final deploy.
    assert result.returncode == 0, result.stderr
    argv = dry_run_argv(result.stdout)
    assert argv[argv.index("--rootfs") + 1] == str(timestamped_rootfs)


def test_explicit_missing_qboxconf_fails_clearly(tmp_path: Path) -> None:
    # Given: an operator points directly at a missing qboxconf.
    yocto_build, _deploy, _work, _imgdeploy = create_tree(tmp_path)
    missing = tmp_path / "missing.qboxconf"

    # When: the runner is invoked with the explicit missing file.
    result = run_script(yocto_build, args=["--qboxconf", str(missing)])

    # Then: it fails on that file instead of falling back to defaults.
    assert result.returncode != 0
    assert f"qboxconf not found: {missing}" in result.stderr


def test_dtb_manifest_and_explicit_override_precede_canonical_fallback(tmp_path: Path) -> None:
    yocto_build, deploy, _work, _imgdeploy = create_tree(tmp_path)
    rootfs = deploy / "nexios-image-apollo-qvp.wic"
    touch_file(rootfs)
    legacy = deploy / "alternate.dtb"
    legacy.symlink_to("apollo-qvp.dtb")
    write_qboxconf(
        deploy / "nexios-image-apollo-qvp.qboxconf", yocto_build,
        {"wic": rootfs.name, "dtb": legacy.name},
    )
    result = run_script(yocto_build)
    assert result.returncode == 0, result.stderr
    argv = dry_run_argv(result.stdout)
    assert argv[argv.index("--ap-dtb") + 1] == str(legacy)

    explicit = deploy / "profile.dtb"
    touch_file(explicit)
    result = run_script(yocto_build, args=["--ap-dtb", str(explicit)])
    assert result.returncode == 0, result.stderr
    argv = dry_run_argv(result.stdout)
    assert argv[argv.index("--ap-dtb") + 1] == str(explicit)


def test_xen_uses_its_own_provider_and_disk(tmp_path: Path) -> None:
    build, deploy, _, _ = create_tree(tmp_path)
    name = "apollo-qvp-xen-image-apollo-qvp"
    touch_file(deploy / (name + ".wic"))
    conf = deploy / (name + ".qboxconf")
    write_qboxconf(conf, build, {"rootfs_wic": name + ".wic"})
    conf.write_text(conf.read_text().replace(f"{build}/tmp/", f"{build}/tmp_xen/"))
    (build / "tmp").rename(build / "tmp_xen")

    result = run_script(build, args=["--xen"])
    assert result.returncode == 0, result.stderr
    argv = dry_run_argv(result.stdout)
    assert "--xen-domains" in argv
    disk = build / "tmp_xen/deploy/images/apollo-qvp" / (name + ".wic")
    assert argv[argv.index("--rootfs") + 1] == str(disk)


def test_qboxconf_rejects_invalid_gpu_control(tmp_path: Path) -> None:
    build, deploy, _, _ = create_tree(tmp_path)
    conf = deploy / "nexios-image-apollo-qvp.qboxconf"
    write_qboxconf(conf, build, {})
    payload = json.loads(conf.read_text())
    payload["env"] = {"QBOX_APOLLO_GPU_CONTROL": "yes"}
    conf.write_text(json.dumps(payload))
    result = run_script(build)
    assert result.returncode != 0
    assert "QBOX_APOLLO_GPU_CONTROL" in result.stderr


def test_qboxconf_selects_native_window_only_for_panthor(tmp_path: Path) -> None:
    build, deploy, _, _ = create_tree(tmp_path)
    conf = deploy / "nexios-image-apollo-qvp.qboxconf"
    for suffix, control, native in [("gpu", "1", "0"), ("panthor", "1", "1"), ("panthor", "0", "0")]:
        write_qboxconf(conf, build, {"dtb": f"apollo-qvp-{suffix}.dtb"})
        payload = json.loads(conf.read_text())
        payload["env"] = {"QBOX_APOLLO_GPU_CONTROL": control}
        conf.write_text(json.dumps(payload))
        output = subprocess.check_output(
            ["bash", "-c", 'source scripts/run/qbox_qboxconf_common.sh; read_qboxconf_shell_assignments "$1"', "test", str(conf)],
            cwd=ROOT, env={**os.environ, "YOCTO_BUILD_DIR": str(build)}, text=True,
        )
        assert f"QBOXCONF_GPU_NATIVE={native}" in output.splitlines()


def test_ufs_boot_selection_and_missing_media(tmp_path):
    build, deploy, _, _ = create_tree(tmp_path)
    images = {"ufs_boot0": "A.img", "ufs_boot1": "B.img", "ufs_rpmb": "rpmb.img"}
    touch_file(deploy / "nexios-image-apollo-qvp.wic")
    for name in images.values():
        touch_file(deploy / name)
    (deploy / "rpmb.img").write_bytes(bytes(1049600))
    write_qboxconf(deploy / "nexios-image-apollo-qvp.qboxconf", build, images)
    args = ["--ufs-boot-lu", "1", "--out-dir", str(tmp_path / "run")]
    run = run_script(build, args=args)
    assert run.returncode == 0, run.stderr
    assert "Apollo UFS BootLU1" in run.stdout
    assert not (tmp_path / "run/state/ufs-rpmb.img").exists()
    (deploy / "B.img").unlink()
    run = run_script(build, args=args)
    assert run.returncode != 0 and "missing UFS BootLU1" in run.stderr
    assert run_script(build, args=["--ufs-boot-lu", "2"]).returncode != 0


def test_ufs_rpmb_capacity_and_state_compatibility(tmp_path):
    import pytest
    from scripts.run.qbox_ufs import prepare_ufs

    boot, seed = tmp_path / "boot.img", tmp_path / "seed.img"
    boot.touch()
    args = (boot, boot, seed, tmp_path, tmp_path / "state", "0")
    for size in (0, 1024, 1049601, 1024 + 2 * 129 * 128 * 1024):
        with seed.open("wb") as stream:
            stream.truncate(size)
        with pytest.raises(ValueError, match="invalid Apollo"):
            prepare_ufs(*args, dry_run=True)
    seed.write_bytes(bytes(1024 + 2 * 128 * 1024))
    backing = Path(prepare_ufs(*args)["QBOX_APOLLO_UFS_RPMB"])
    original = backing.read_bytes()
    with seed.open("wb") as stream:
        stream.truncate(1024 + 2 * 128 * 128 * 1024)
    with pytest.raises(ValueError, match="incompatible"):
        prepare_ufs(*args)
    assert backing.read_bytes() == original


def test_ufs_and_virtio_media_are_isolated_on_reuse(tmp_path):
    from scripts.run.qbox_ufs import prepare_ufs

    seed, state = tmp_path / "fresh.img", tmp_path / "state"
    seed.write_bytes(bytes(1049600))
    for slot in ("0", "1"):
        boot = tmp_path / f"boot{slot}.img"
        boot.write_bytes(slot.encode())
    args = (tmp_path / "boot0.img", tmp_path / "boot1.img", seed, tmp_path, state)
    prepare_ufs(*args, "0", dry_run=True)
    assert not (tmp_path / "input-images").exists()
    env = prepare_ufs(*args, "0")
    disks = [Path(env["QBOX_APOLLO_VIRTIO_DIR"]) / f"virtio-blk{i}.raw" for i in range(4)]
    assert len({disk.stat().st_ino for disk in disks}) == 4
    assert all(disk.stat().st_size == 16 * 1024 * 1024 for disk in disks)
    with disks[0].open("r+b") as stream:
        stream.write(b"scratch")
    assert env["QBOX_APOLLO_UFS_BOOT_LUN"] == "1"
    backing = Path(env["QBOX_APOLLO_UFS_RPMB"])
    assert backing.stat().st_mode & 0o777 == 0o600
    with backing.open("r+b") as stream:
        stream.write(b"state")
    assert prepare_ufs(*args, "1")["QBOX_APOLLO_UFS_BOOT_LUN"] == "2"
    with disks[0].open("rb") as stream:
        assert stream.read(7) == b"scratch"
    assert backing.read_bytes().startswith(b"state") and not any(seed.read_bytes())
    backing.unlink()
    backing.symlink_to(seed)
    import pytest
    with pytest.raises(ValueError, match="unsafe"):
        prepare_ufs(*args, "0")
    backing.unlink()
    disks[1].unlink()
    disks[1].symlink_to(disks[0])
    with pytest.raises(ValueError, match="unsafe virtio"):
        prepare_ufs(*args, "0")
