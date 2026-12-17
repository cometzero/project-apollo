# Yocto Layer And Recipe Review Reference

Use this reference when a task adds or reviews Yocto metadata from the current
project top directory. Use relative paths in commands and reports.

## First Choice Agent

Route Yocto metadata reviews to `yocto-expert`. Route runtime-only failures to
`test-expert` or `debug-expert` after build evidence exists.

## Source Boundaries

- `hsoc-stack/yocto/meta-hsoc-bsp`: Apollo machines, RSE, boot media,
  kernel, FVP installation and QBox provider.
- `hsoc-stack/yocto/meta-hsoc-auto-solutions`: Apollo templates, distro,
  images and launch metadata.
- `arm-zena-css/yocto/meta-zena-css-bsp`: RD-Aspen BSP, firmware, machine,
  kernel, FVP.
- `arm-zena-css/yocto/meta-zena-css-safety-island`: Safety Island Zephyr.
- `sw-ref-stack/yocto/meta-arm-auto-solutions`: images, HIPC, PFDI, Xen, demos,
  OEQA.
- `layers/*`: pinned external sources; avoid direct edits unless requested.

## Review Protocol

1. Read `build/conf/local.conf`, `build/conf/bblayers.conf`, and
   `build/conf/templateconf.cfg` to confirm the target build configuration.
2. Inspect `conf/layer.conf` for `BBFILES`, `BBFILE_COLLECTIONS`,
   `LAYERDEPENDS`, `LAYERSERIES_COMPAT`, and dynamic-layer behavior.
3. Inspect recipes for identity, license, reproducible source fetch, patch
   status, correct class inheritance, dependency scope, package contents, and
   package-scoped QA exceptions.
4. Source `layers/openembedded-core/oe-init-build-env build`, then use
   `bitbake-layers show-*` for layer graph and append/overlay evidence.
5. Use `bitbake <recipe> -c package_qa` and `-c populate_lic` before claiming
   recipe validation.
6. Use `yocto-check-layer` for new layers or compatibility-sensitive changes
   when the tool is available in the initialized Yocto environment.
7. For optional static lint, verify that the installed tool supports Wrynose.

## Closeout

Separate static, parse, BitBake task, image, and runtime evidence. Mention
skipped optional tools separately from failed required checks.
