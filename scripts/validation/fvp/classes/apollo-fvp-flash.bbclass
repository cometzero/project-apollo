# SPDX-License-Identifier: MIT

HSOC_FVP_WRITABLE_FLASH_DIR = "${TMPDIR}/fvp-writable/${PN}/${IMAGE_LINK_NAME}"
HSOC_WRITABLE_FLASH_MACHINES = "apollo-fvp apollo-qvp"
FVP_CONFIG[css.smb.rseil.rse_flashloader.fnameWrite] = "${HSOC_FVP_WRITABLE_FLASH_DIR}/rse-flash-image.img"
FVP_CONFIG[ros.flash_loader.fnameWrite] = "${HSOC_FVP_WRITABLE_FLASH_DIR}/ap-flash-image.img"

do_testimage[prefuncs] += "hsoc_prepare_fvp_writable_flash"
do_testimage[cleandirs] += "${HSOC_FVP_WRITABLE_FLASH_DIR}"

python hsoc_prepare_fvp_writable_flash() {
    import os
    import shutil

    if d.getVar("MACHINE") not in (d.getVar("HSOC_WRITABLE_FLASH_MACHINES") or "").split():
        return

    writable_dir = d.getVar("HSOC_FVP_WRITABLE_FLASH_DIR")
    bb.utils.mkdirhier(writable_dir)
    deploy_dir = d.getVar("DEPLOY_DIR_IMAGE")

    for name in ("rse-flash-image.img", "ap-flash-image.img"):
        src = os.path.join(deploy_dir, name)
        dst = os.path.join(writable_dir, name)
        if not os.path.exists(src):
            bb.fatal("Missing Apollo writable flash image for OEQA: %s" % src)
        shutil.copy2(src, dst)
}
