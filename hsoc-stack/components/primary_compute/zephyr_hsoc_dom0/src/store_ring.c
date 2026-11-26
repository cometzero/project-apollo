/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <public/grant_table.h>
#include <public/hvm/hvm_op.h>
#include <public/hvm/params.h>
#include <public/memory.h>
#include <zephyr/arch/arm64/hypercall.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/barrier.h>
#include <zephyr/sys/printk.h>
#include <zephyr/xen/events.h>
#include "store.h"

struct ring_peer {
	struct apollo_guest guest;
	struct xenstore_domain_interface *ring;
	grant_handle_t grant;
	evtchn_port_t local;
	struct store_message rx, tx;
	size_t received, transmitted, pending;
	bool released_page, mapped, connected, fault;
};
static struct ring_peer peers[XS_PEERS];
static uint8_t ring_pages[XS_PEERS][4096] __aligned(4096);
K_SEM_DEFINE(store_event, 0, 1);

static void signal_peer(evtchn_port_t port)
{
	struct evtchn_send send = {.port = port};
	HYPERVISOR_event_channel_op(EVTCHNOP_send, &send);
}
static void ring_evt(void *unused)
{
	ARG_UNUSED(unused);
	k_sem_give(&store_event);
}

static int hvm_get(domid_t guest, uint32_t index, uint64_t *value)
{
	struct xen_hvm_param p = {.domid = guest, .index = index};
	int rc = HYPERVISOR_hvm_op(HVMOP_get_param, &p);
	*value = p.value;
	return rc;
}

static int reserve_page(unsigned int slot, int cmd)
{
	xen_pfn_t pfn = ((uintptr_t)ring_pages[slot]) >> 12;
	struct xen_memory_reservation res = {.nr_extents = 1, .domid = DOMID_SELF};
	set_xen_guest_handle(res.extent_start, &pfn);
	int rc = HYPERVISOR_memory_op(cmd, &res);
	return rc == 1 ? 0 : rc < 0 ? rc : -ENOMEM;
}

int apollo_xs_detach(unsigned int slot)
{
	struct ring_peer *p = &peers[slot];
	int rc;

	p->connected = false;
	if (p->local) {
		unbind_event_channel(p->local);
		rc = evtchn_close(p->local);
		if (rc) {
			return rc;
		}
		p->local = 0;
	}
	if (p->mapped) {
		struct gnttab_unmap_grant_ref unmap = {
			.host_addr = (uintptr_t)ring_pages[slot], .handle = p->grant,
		};
		rc = HYPERVISOR_grant_table_op(GNTTABOP_unmap_grant_ref, &unmap, 1);
		if (rc || unmap.status != GNTST_okay) {
			return rc ? rc : -EIO;
		}
		p->mapped = false;
	}
	if (p->released_page) {
		rc = reserve_page(slot, XENMEM_populate_physmap);
		if (rc) {
			return rc;
		}
		p->released_page = false;
	}
	apollo_xs_reset_peer(p->guest.id);
	memset(p, 0, sizeof(*p));
	return 0;
}

int apollo_xs_attach(unsigned int slot, const struct apollo_guest *guest)
{
	struct ring_peer *p = &peers[slot];
	struct gnttab_map_grant_ref map = {
		.host_addr = (uintptr_t)ring_pages[slot], .flags = GNTMAP_host_map,
		.ref = GNTTAB_RESERVED_XENSTORE, .dom = guest->id,
	};
	uint64_t pfn = 0, port = 0;
	int rc;

	if (p->connected) {
		return p->guest.unique == guest->unique && p->guest.id == guest->id ? 0 : -EBUSY;
	}
	rc = hvm_get(guest->id, HVM_PARAM_STORE_PFN, &pfn);
	if (rc || !pfn || pfn == UINT64_MAX) {
		return rc ? rc : -ENODEV;
	}
	rc = hvm_get(guest->id, HVM_PARAM_STORE_EVTCHN, &port);
	if (rc || !port || port > UINT32_MAX) {
		return rc ? rc : -ENODEV;
	}
	p->guest = *guest;
	rc = reserve_page(slot, XENMEM_decrease_reservation);
	if (rc) {
		return rc;
	}
	p->released_page = true;
	rc = HYPERVISOR_grant_table_op(GNTTABOP_map_grant_ref, &map, 1);
	if (rc || map.status != GNTST_okay) {
		rc = rc ? rc : -EACCES;
		goto fail;
	}
	p->mapped = true;
	p->grant = map.handle;
	p->ring = (struct xenstore_domain_interface *)ring_pages[slot];
	struct evtchn_bind_interdomain bind = {.remote_dom = guest->id, .remote_port = port};
	rc = HYPERVISOR_event_channel_op(EVTCHNOP_bind_interdomain, &bind);
	if (rc) {
		goto fail;
	}
	p->local = bind.local_port;
	rc = bind_event_channel(p->local, ring_evt, p);
	if (rc) {
		goto fail;
	}
	p->ring->server_features = XENSTORE_SERVER_FEATURE_ERROR;
	p->ring->error = XENSTORE_ERROR_NONE;
	barrier_dmem_fence_full();
	p->ring->connection = XENSTORE_CONNECTED;
	barrier_dmem_fence_full();
	p->connected = true;
	signal_peer(p->local);
	printk("APOLLO_DOMC xenstore domid=%u unique=%llu pfn=0x%llx remote_port=%llu local_port=%u\n",
	       guest->id, (unsigned long long)guest->unique, (unsigned long long)pfn,
	       (unsigned long long)port, p->local);
	return 0;
fail:
	if (apollo_xs_detach(slot)) {
		p->fault = true;
	}
	return rc;
}

/* The peer may change indices asynchronously. Bound every copy by the sampled
 * producer/consumer distance, destination size and ring wrap boundary. */
static int transfer(struct ring_peer *p, bool write, uint8_t *bytes, size_t len)
{
	struct xenstore_domain_interface *r = p->ring;
	uint32_t prod = write ? __atomic_load_n(&r->rsp_prod, __ATOMIC_RELAXED) :
				__atomic_load_n(&r->req_prod, __ATOMIC_ACQUIRE);
	uint32_t cons = write ? __atomic_load_n(&r->rsp_cons, __ATOMIC_ACQUIRE) :
				__atomic_load_n(&r->req_cons, __ATOMIC_RELAXED);
	uint32_t used = prod - cons;
	size_t index = MASK_XENSTORE_IDX(write ? prod : cons);
	if (used > XENSTORE_RING_SIZE) {
		return -EIO;
	}
	len = MIN(len, (size_t)(write ? XENSTORE_RING_SIZE - used : used));
	len = MIN(len, XENSTORE_RING_SIZE - index);
	if (len) {
		if (write) {
			memcpy(&r->rsp[index], bytes, len);
			__atomic_store_n(&r->rsp_prod, prod + len, __ATOMIC_RELEASE);
		} else {
			memcpy(bytes, &r->req[index], len);
			__atomic_store_n(&r->req_cons, cons + len, __ATOMIC_RELEASE);
		}
		signal_peer(p->local);
	}
	return len;
}

static int drive(struct ring_peer *p)
{
	const size_t h = sizeof(struct xsd_sockmsg);
	if (p->pending) {
		int n = transfer(p, true, (uint8_t *)&p->tx + p->transmitted, p->pending);
		if (n > 0) {
			p->transmitted += n;
			p->pending -= n;
		}
		return n;
	}
	if (p->received < h) {
		int n = transfer(p, false, (uint8_t *)&p->rx + p->received, h - p->received);
		if (n < 0) {
			return n;
		}
		p->received += n;
		if (p->received < h) {
			if (!p->received && apollo_xs_watch_event(p->guest.id, &p->tx)) {
				p->transmitted = 0;
				p->pending = h + p->tx.header.len;
				return 1;
			}
			return n;
		}
	}
	if (p->rx.header.len > XENSTORE_PAYLOAD_MAX) {
		return -E2BIG;
	}
	size_t total = h + p->rx.header.len;
	if (p->received < total) {
		int n = transfer(p, false, (uint8_t *)&p->rx + p->received, total - p->received);
		if (n <= 0) {
			return n;
		}
		p->received += n;
		if (p->received < total) {
			return n;
		}
	}
	apollo_xs_request(p->guest.id, &p->rx, &p->tx);
	p->transmitted = 0;
	p->pending = h + p->tx.header.len;
	p->received = 0;
	return 1;
}

void apollo_xs_poll(void)
{
	for (size_t i = 0; i < XS_PEERS; i++) {
		struct ring_peer *p = &peers[i];

		if (!p->connected || p->fault) {
			continue;
		}
		for (unsigned n = 0; n < 64; ++n) {
			int rc = drive(p);
			if (rc < 0) {
				p->fault = true;
				p->ring->error = rc == -E2BIG ? XENSTORE_ERROR_PROTO : XENSTORE_ERROR_RINGIDX;
				signal_peer(p->local);
				printk("APOLLO_DOMC xenstore_fault domid=%u rc=%d\n", p->guest.id, rc);
			}
			if (rc <= 0) {
				break;
			}
		}
	}
}

void apollo_xs_sleep(void)
{
	k_sem_take(&store_event, K_MSEC(10));
}
