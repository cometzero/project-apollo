---
name: arm-auto-solutions
description: Resolve Apollo cross-repository ownership, firmware handoffs and QVP/FVP integration workflows.
---

# Apollo integration

Start with AGENTS.md and the [project map](references/project-map.md).
Resolve the requested machine, image and active build configuration before
selecting artifacts. Use Yocto for integration. `hsoc-stack/tools/buildroot`
is retained for reference.

For Arm Zena CSS v2.3 Cfg2 Baremetal, distinguish three targets.

- Vanilla `fvp-rd-aspen` uses the Arm reference checkout and `aas-image`.
- `apollo-fvp` uses its own DTB, firmware and `.fvpconf` on Arm FVP.
- `apollo-qvp` uses a four-core DTB and `.qboxconf` on QBox. It provisions
  its own RSE OTP. Do not require the Arm model for this path.

Compare the same boot stage and image class across targets. Identify
the model, firmware generation, Linux device tree and guest command
behind each result. Keep virtualization and SystemReady outside Cfg2
Baremetal test selection.

Trace the affected hardware/firmware contract using the relevant Zena guide
section, owning sources and matching runtime artifacts. Select domain specialists
only for independently useful work. Do not require a whole-platform build for a
documentation or isolated tooling change.

Completion means the requested change and proportionate evidence, with explicit
unimplemented behavior. QBox boot/login markers alone are not driver or full
post-login qualification.
