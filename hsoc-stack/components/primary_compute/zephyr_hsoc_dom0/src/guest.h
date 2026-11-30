/* SPDX-License-Identifier: Apache-2.0 */
#ifndef APOLLO_GUEST_H
#define APOLLO_GUEST_H
#include "recovery.h"
#include "store.h"
enum guest_role { DRIVER, REALTIME, GUEST_ROLES };
struct guest_resources {
	uint64_t host, guest, pages;
	uint32_t irq;
};
struct guest_boot {
	uint64_t entry, dtb, initrd;
	size_t ram, fdt_size;
	unsigned vcpus;
	const struct apollo_payload_image *kernel, *ramdisk;
	struct guest_resources uart;
};
struct xen_domctl guest_op(domid_t id, uint32_t command);
int guest_state(const struct apollo_guest *guest, uint16_t *state);
int guest_prepare(enum guest_role role, struct guest_boot *boot);
int guest_build(enum guest_role role, uint32_t pool, struct apollo_guest *guest, uint32_t *uart_irq);
int guest_route_uart(domid_t id, uint32_t irq);
const void *guest_fdt(void);
int guest_console_attach(enum guest_role role, domid_t domain);
int guest_console_detach(enum guest_role role);
int guest_console_write(enum guest_role role, domid_t domain, const char *hex);
void guest_console_poll(void);
void guest_health_poll(int64_t now);
void lifecycle_init(void);
void lifecycle_poll(void);
int lifecycle_command(char *line);
void lifecycle_report(void);
#endif
