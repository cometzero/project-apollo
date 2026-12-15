from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DISTRO_CONFIG = (
    ROOT
    / "hsoc-stack/yocto/meta-hsoc-auto-solutions/conf/distro/auto-ad-nexios.conf"
)
BSP_RECIPE = (
    ROOT
    / "hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/images/"
    "nexios-bsp-initramfs.bb"
)
PRODUCT_RECIPE = (
    ROOT
    / "hsoc-stack/yocto/meta-hsoc-auto-solutions/recipes-core/images/"
    "nexios-image.bb"
)


def test_product_and_bsp_use_the_machine_disk_layout() -> None:
    for path in (DISTRO_CONFIG, PRODUCT_RECIPE, BSP_RECIPE):
        config = path.read_text()
        for obsolete in ("DM_VERITY", "auto-ad-nexios-uki", "WKS_FILE:", "overlayfs-etc"):
            assert obsolete not in config
    assert "require recipes-core/images/aas-image.bb" in PRODUCT_RECIPE.read_text()
    assert "init=/init rw" in BSP_RECIPE.read_text()
