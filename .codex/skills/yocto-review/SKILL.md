---
name: yocto-review
description: Review Apollo Yocto metadata changes for reachable build, packaging and deployment defects.
---

# Yocto metadata review

Review the affected layer/provider and effective BitBake overrides.
Review `hsoc-stack/yocto/meta-hsoc-bsp` and `meta-hsoc-auto-solutions`.
Both machines inherit RD-Aspen overrides. Check that FVP installation
stays scoped to Apollo FVP and QVP still builds without the Arm model.
Check affected dependencies, task signatures, licenses, patch ordering,
package ownership, services/permissions and deployment contracts.

Use [review checklist](references/review-checklist.md) or
doc/yocto-layer-recipe-review.md when the review needs those details.
Select parse/task checks that resolve uncertainty; do not fetch, rebuild or
boot every image as an automatic review ritual.

Return actionable findings with file/line and reachable failure path.
Distinguish static inference, parsed values, task results and runtime evidence.
A review request alone does not authorize fixes.
