/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <public/grant_table.h>
#include <public/hvm/hvm_op.h>
#include <public/hvm/params.h>
#include <public/io/console.h>
#include <public/memory.h>
#include <zephyr/arch/arm64/hypercall.h>
#include <zephyr/sys/printk.h>
#include <zephyr/xen/events.h>
#include "guest.h"

static uint8_t pages[GUEST_ROLES][4096] __aligned(4096);
static struct console {
	domid_t domain;
	evtchn_port_t port;
	grant_handle_t handle;
	bool reserved, mapped, active;
	char line[256];
	unsigned used;
} consoles[GUEST_ROLES];

static int reserve(enum guest_role role, unsigned cmd)
{
	xen_pfn_t pfn = (uintptr_t)pages[role] >> 12;
	struct xen_memory_reservation r = {.domid = DOMID_SELF, .nr_extents = 1};
	set_xen_guest_handle(r.extent_start, &pfn);
	int n = HYPERVISOR_memory_op(cmd, &r);
	return n == 1 ? 0 : n < 0 ? n : -ENOMEM;
}
int guest_console_detach(enum guest_role role)
{
	struct console *c = &consoles[role];
	c->active = false;
	if (c->port) {
		int rc = evtchn_close(c->port);
		if (rc) {
			return rc;
		}
		c->port = 0;
	}
	if (c->mapped) {
		struct gnttab_unmap_grant_ref unmap = {.host_addr = (uintptr_t)pages[role],
			.handle = c->handle};
		int rc = HYPERVISOR_grant_table_op(GNTTABOP_unmap_grant_ref, &unmap, 1);
		if (rc || unmap.status) {
			return rc ? rc : -EIO;
		}
		c->mapped = false;
	}
	if (c->reserved) {
		int rc = reserve(role, XENMEM_populate_physmap);
		if (rc) {
			return rc;
		}
	}
	*c = (struct console){0};
	return 0;
}
int guest_console_attach(enum guest_role role, domid_t domain)
{
	struct console *c = &consoles[role];
	if (c->reserved || c->active) {
		return -EBUSY;
	}
	struct xen_hvm_param evt = {.domid = domain, .index = HVM_PARAM_CONSOLE_EVTCHN};
	int rc = HYPERVISOR_hvm_op(HVMOP_get_param, &evt);
	if (rc || !evt.value || evt.value > UINT32_MAX) {
		return rc ? rc : -ENODEV;
	}
	rc = reserve(role, XENMEM_decrease_reservation);
	if (rc) {
		return rc;
	}
	c->reserved = true;
	struct gnttab_map_grant_ref map = {.host_addr = (uintptr_t)pages[role],
		.flags = GNTMAP_host_map, .ref = GNTTAB_RESERVED_CONSOLE, .dom = domain};
	rc = HYPERVISOR_grant_table_op(GNTTABOP_map_grant_ref, &map, 1);
	if (rc || map.status) {
		return rc ? rc : -EACCES;
	}
	c->mapped = true;
	c->handle = map.handle;
	struct evtchn_bind_interdomain bind = {.remote_dom = domain, .remote_port = evt.value};
	rc = HYPERVISOR_event_channel_op(EVTCHNOP_bind_interdomain, &bind);
	if (rc) {
		return rc;
	}
	c->port = bind.local_port;
	c->domain = domain;
	c->active = true;
	struct xencons_interface *r = (void *)pages[role];
	__atomic_store_n(&r->connection, XENCONSOLE_CONNECTED, __ATOMIC_RELEASE);
	return 0;
}

int guest_console_write(enum guest_role role, domid_t domain, const char *hex)
{
	struct console *c = &consoles[role];
	uint8_t bytes[64];
	size_t len = strlen(hex);

	if (!c->active || c->domain != domain) {
		return -ENOTCONN;
	}
	if (!len || (len & 1) || len > 2 * sizeof(bytes) ||
	    !hex2bin(hex, len, bytes, sizeof(bytes))) {
		return -EINVAL;
	}
	size_t n = len / 2;
	struct xencons_interface *r = (void *)pages[role];
	uint32_t prod = __atomic_load_n(&r->in_prod, __ATOMIC_RELAXED);
	uint32_t cons = __atomic_load_n(&r->in_cons, __ATOMIC_ACQUIRE);
	uint32_t used = prod - cons;

	if (used > sizeof(r->in)) {
		return -EIO;
	}
	if (n > sizeof(r->in) - used) {
		return -EAGAIN;
	}
	for (size_t i = 0; i < n; ++i) {
		r->in[MASK_XENCONS_IDX(prod + i, r->in)] = bytes[i];
	}
	__atomic_store_n(&r->in_prod, prod + n, __ATOMIC_RELEASE);
	struct evtchn_send send = {.port = c->port};
	return HYPERVISOR_event_channel_op(EVTCHNOP_send, &send);
}

void guest_console_poll(void)
{
	for (unsigned role = 0; role < GUEST_ROLES; role++) {
		struct console *c = &consoles[role];
		if (!c->active) {
			continue;
		}
		struct xencons_interface *r = (void *)pages[role];
		uint32_t cons = __atomic_load_n(&r->out_cons, __ATOMIC_RELAXED);
		uint32_t avail = __atomic_load_n(&r->out_prod, __ATOMIC_ACQUIRE) - cons;
		if (avail > sizeof(r->out)) {
			c->active = false;
			printk("APOLLO_DOMC guest_console_fault domid=%u\n", c->domain);
			continue;
		}
		unsigned n = MIN(avail, 256U);
		for (unsigned i = 0; i < n; ++i) {
			uint8_t ch = r->out[MASK_XENCONS_IDX(cons + i, r->out)];
			if (ch >= 32 && ch < 127) {
				c->line[c->used++] = ch;
			}
			if (ch == '\n' || c->used == sizeof(c->line) - 1) {
				c->line[c->used] = 0;
				printk("APOLLO_DOMC guest_console domid=%u %s\n", c->domain, c->line);
				c->used = 0;
			}
		}
		if (n) {
			__atomic_store_n(&r->out_cons, cons + n, __ATOMIC_RELEASE);
			struct evtchn_send send = {.port = c->port};
			HYPERVISOR_event_channel_op(EVTCHNOP_send, &send);
		}
	}
}
