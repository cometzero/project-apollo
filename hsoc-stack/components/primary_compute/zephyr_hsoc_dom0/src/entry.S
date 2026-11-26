/* SPDX-License-Identifier: Apache-2.0 */
#define __ASSEMBLY__ 1
#include <public/xen.h>

.text
.balign 4
.global __wrap___start
.type __wrap___start, %function
__wrap___start:
	/* Arm64 Image ABI: x0 holds the guest FDT IPA before Zephyr reuses it. */
	adrp x9, apollo_boot_fdt
	str x0, [x9, :lo12:apollo_boot_fdt]
	b __real___start
.size __wrap___start, .-__wrap___start

.global apollo_sysctl
.type apollo_sysctl, %function
apollo_sysctl:
	mov x16, #__HYPERVISOR_sysctl
	hvc #XEN_HYPERCALL_TAG
	ret
.size apollo_sysctl, .-apollo_sysctl

.global apollo_xsm
.type apollo_xsm, %function
apollo_xsm:
	mov x16, #__HYPERVISOR_xsm_op
	hvc #XEN_HYPERCALL_TAG
	ret
.size apollo_xsm, .-apollo_xsm
