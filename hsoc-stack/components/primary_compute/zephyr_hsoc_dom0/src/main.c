/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <stdint.h>

#include <public/domctl.h>
#include <zephyr/arch/arm64/hypercall.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>
#include "store.h"
#include "guest.h"

/* get_domain_state needs an actual domid. Xen resolves the peer of a
 * self-addressed event channel even when Xenstore is unavailable.
 */
static int get_self_domid(domid_t *domid)
{
	struct evtchn_alloc_unbound alloc = { .dom = DOMID_SELF, .remote_dom = DOMID_SELF };
	struct evtchn_status status = { .dom = DOMID_SELF };
	struct evtchn_close close;
	int rc;
	int close_rc;

	rc = HYPERVISOR_event_channel_op(EVTCHNOP_alloc_unbound, &alloc);
	if (rc != 0) {
		return rc;
	}
	status.port = alloc.port;
	rc = HYPERVISOR_event_channel_op(EVTCHNOP_status, &status);
	close.port = alloc.port;
	close_rc = HYPERVISOR_event_channel_op(EVTCHNOP_close, &close);
	if (rc != 0) {
		return rc;
	}
	if (close_rc != 0) {
		return close_rc;
	}
	if (status.status != EVTCHNSTAT_unbound || status.u.unbound.dom >= DOMID_FIRST_RESERVED) {
		return -EINVAL;
	}
	*domid = status.u.unbound.dom;
	return 0;
}

int main(void)
{
	struct xen_domctl op = {
		.cmd = XEN_DOMCTL_get_domain_state,
		.interface_version = 0, /* Stable domctl operation. */
	};
	const struct xen_domctl_get_domain_state *state = &op.u.get_domain_state;
	const uint32_t required_caps = XEN_DOMCTL_GETDOMSTATE_CAP_CONTROL |
				       XEN_DOMCTL_GETDOMSTATE_CAP_XENSTORE;
	int rc;

	printk("APOLLO_DOMC boot\n");
	rc = get_self_domid(&op.domain);
	if (rc != 0) {
		printk("APOLLO_DOMC self_id_error rc=%d\n", rc);
		return rc;
	}
	rc = HYPERVISOR_domctl(&op);
	if (rc != 0) {
		printk("APOLLO_DOMC domain_state_error domid=%u rc=%d\n", op.domain, rc);
		return rc;
	}
	printk("APOLLO_DOMC role domid=%u control=%u hardware=%u xenstore=%u\n", op.domain,
	       !!(state->caps & XEN_DOMCTL_GETDOMSTATE_CAP_CONTROL),
	       !!(state->caps & XEN_DOMCTL_GETDOMSTATE_CAP_HARDWARE),
	       !!(state->caps & XEN_DOMCTL_GETDOMSTATE_CAP_XENSTORE));
	if (op.domain == 0 || !(state->state & XEN_DOMCTL_GETDOMSTATE_STATE_EXIST) ||
	    (state->caps & required_caps) != required_caps ||
	    (state->caps & XEN_DOMCTL_GETDOMSTATE_CAP_HARDWARE)) {
		printk("APOLLO_DOMC role_mismatch state=0x%x caps=0x%x\n", state->state, state->caps);
		return -EPERM;
	}
	struct apollo_boot_info boot = {0};
	domid_t self = op.domain;

	op = (struct xen_domctl){.cmd = XEN_DOMCTL_getdomaininfo,
		.interface_version = XEN_DOMCTL_INTERFACE_VERSION, .domain = self};
	rc = HYPERVISOR_domctl(&op);
	if (rc == 0) {
		rc = apollo_boot_info(&boot, op.u.getdomaininfo.tot_pages);
	}
	if (rc != 0) {
		printk("APOLLO_DOMC boot_info_error rc=%d\n", rc);
		return rc;
	}
	printk("APOLLO_DOMC guest_fdt vpl011=%u initrd_bytes=%llu\n", !!boot.console,
	       (unsigned long long)(boot.initrd_end - boot.initrd_start));
	rc = apollo_recovery_verify(&boot);
	printk("APOLLO_DOMC recovery verified=%u rc=%d\n", rc == 0, rc);
	rc = apollo_inventory(self);
	if (rc != 0) {
		printk("APOLLO_DOMC inventory_error rc=%d\n", rc);
		return rc;
	}
	lifecycle_init();
	rc = apollo_xs_start();
	printk("APOLLO_DOMC xenstore_start rc=%d\n", rc);
	printk("APOLLO_DOMC ready domid=%u counter_hz=%u\n", self,
	       sys_clock_hw_cycles_per_sec());
	apollo_monitor(self, &boot);
	return 0;
}
