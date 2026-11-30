/* SPDX-License-Identifier: Apache-2.0 */
#ifndef APOLLO_DOMC_CONTROL_H
#define APOLLO_DOMC_CONTROL_H

#include <stdint.h>
#include <public/domctl.h>
#include <public/sysctl.h>

struct apollo_boot_info {
	uintptr_t console;
	uintptr_t initrd_start;
	uintptr_t initrd_end;
};

int apollo_sysctl(struct xen_sysctl *op);
int apollo_inventory(domid_t self);
int apollo_boot_info(struct apollo_boot_info *boot, uint64_t pages);
void apollo_shell_start(uintptr_t rx);
void apollo_shell_poll(domid_t self);
void apollo_monitor(domid_t self, const struct apollo_boot_info *boot);
#endif
