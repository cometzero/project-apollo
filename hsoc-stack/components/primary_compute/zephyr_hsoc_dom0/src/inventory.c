/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <string.h>
#include <zephyr/arch/arm64/hypercall.h>
#include <zephyr/sys/printk.h>
#include "store.h"

static int pool_info(uint32_t id, uint32_t *cpus, uint32_t *sched)
{
	struct xen_sysctl op = {
		.cmd = XEN_SYSCTL_cpupool_op, .interface_version = XEN_SYSCTL_INTERFACE_VERSION,
		.u.cpupool_op = {
			.op = XEN_SYSCTL_CPUPOOL_OP_INFO, .cpupool_id = id,
			.cpumap.nr_bits = sizeof(*cpus) * 8,
		},
	};
	int rc;

	*cpus = 0;
	set_xen_guest_handle(op.u.cpupool_op.cpumap.bitmap, (uint8_t *)cpus);
	rc = apollo_sysctl(&op);
	if (rc == 0 && op.u.cpupool_op.cpupool_id != id) {
		rc = -ENOENT; /* INFO returns the next existing pool. */
	}
	*sched = op.u.cpupool_op.sched_id;
	return rc;
}

static int report_vcpu(domid_t domain, uint32_t id, uint32_t pool_cpus, uint32_t *actual_hard)
{
	struct xen_domctl op = {
		.cmd = XEN_DOMCTL_getvcpuaffinity, .interface_version = XEN_DOMCTL_INTERFACE_VERSION,
		.domain = domain, .u.vcpuaffinity = {
			.vcpu = id, .flags = XEN_VCPUAFFINITY_HARD, .cpumap_hard.nr_bits = 32,
		},
	};
	uint32_t hard = 0;
	int rc;

	set_xen_guest_handle(op.u.vcpuaffinity.cpumap_hard.bitmap, (uint8_t *)&hard);
	rc = HYPERVISOR_domctl(&op);
	if (rc != 0) {
		return rc;
	}
	*actual_hard = hard;
	op = (struct xen_domctl){
		.cmd = XEN_DOMCTL_getvcpuinfo, .interface_version = XEN_DOMCTL_INTERFACE_VERSION,
		.domain = domain, .u.getvcpuinfo.vcpu = id,
	};
	rc = HYPERVISOR_domctl(&op);
	if (rc == 0) {
		const struct xen_domctl_getvcpuinfo *v = &op.u.getvcpuinfo;

		printk("APOLLO_DOMC vcpu domid=%u vcpu=%u hard=0x%x effective=0x%x "
		       "pcpu=%u online=%u running=%u blocked=%u cpu_ns=%llu\n",
		       domain, id, hard, hard & pool_cpus, v->cpu, v->online, v->running,
		       v->blocked, (unsigned long long)v->cpu_time);
	}
	return rc;
}

static int report_domain(struct apollo_platform *found, domid_t self, const struct xen_domctl_getdomaininfo *d)
{
	struct xen_domctl state = {.cmd = XEN_DOMCTL_get_domain_state, .domain = d->domain};
	uint32_t mask, sched;
	int rc = HYPERVISOR_domctl(&state);

	if (rc != 0) {
		return rc;
	}
	rc = pool_info(d->cpupool, &mask, &sched);
	if (rc != 0) {
		return rc;
	}
	struct apollo_guest *peer = NULL;
	if (d->domain != self && state.u.get_domain_state.caps == 0 &&
	    !(state.u.get_domain_state.state & (XEN_DOMCTL_GETDOMSTATE_STATE_DYING |
					   XEN_DOMCTL_GETDOMSTATE_STATE_DEAD))) {
		if (mask == 6 && d->max_vcpu_id == 1) {
			peer = &found->domd;
		} else if (mask == 8 && d->max_vcpu_id == 0) {
			peer = &found->domu;
		}
	}
	const char *role = d->domain == self ? "domc" : mask == 6 ? "domd" :
			   mask == 8 ? "domu" : "unassigned";
	printk("APOLLO_DOMC domain domid=%u role=%s unique=%llu caps=0x%x state=0x%x "
	       "flags=0x%x cpupool=%u pool_cpus=0x%x scheduler=%u online_vcpus=%u\n",
	       d->domain, role, (unsigned long long)state.u.get_domain_state.unique_id,
	       state.u.get_domain_state.caps, state.u.get_domain_state.state, d->flags,
	       d->cpupool, mask, sched, d->nr_online_vcpus);
	for (uint32_t id = 0; d->max_vcpu_id != XEN_INVALID_MAX_VCPU_ID &&
				    id <= d->max_vcpu_id; ++id) {
		uint32_t hard = 0;
		rc = report_vcpu(d->domain, id, mask, &hard);
		if (!rc && peer && hard != (mask == 6 ? 2U << id : 8U)) {
			rc = -EINVAL;
		}
		if (rc != 0) {
			return rc;
		}
	}
	if (peer) {
		if (peer->unique && peer->id != d->domain) {
			return -EEXIST;
		}
		*peer = (struct apollo_guest){d->domain, state.u.get_domain_state.unique_id, d->cpupool};
	}
	return 0;
}

int apollo_inventory(domid_t self)
{
	struct xen_sysctl op = {.cmd = XEN_SYSCTL_physinfo,
				.interface_version = XEN_SYSCTL_INTERFACE_VERSION};
	domid_t first = 0;
	struct apollo_platform found = {.self = self};
	unsigned int count = 0;
	int rc = apollo_sysctl(&op);

	if (rc != 0) {
		return rc;
	}
	const struct xen_sysctl_physinfo *phys = &op.u.physinfo;
	if (phys->max_cpu_id >= 32) {
		return -E2BIG;
	}
	printk("APOLLO_DOMC platform cpus=%u max_pcpu=%u total_pages=%llu free_pages=%llu\n",
	       phys->nr_cpus, phys->max_cpu_id, (unsigned long long)phys->total_pages,
	       (unsigned long long)phys->free_pages);
	while (first < DOMID_FIRST_RESERVED) {
		struct xen_domctl_getdomaininfo info;

		op = (struct xen_sysctl){.cmd = XEN_SYSCTL_getdomaininfolist,
			.interface_version = XEN_SYSCTL_INTERFACE_VERSION,
			.u.getdomaininfolist = {.first_domain = first, .max_domains = 1}};
		set_xen_guest_handle(op.u.getdomaininfolist.buffer, &info);
		rc = apollo_sysctl(&op);
		if (rc != 0 || op.u.getdomaininfolist.num_domains == 0) {
			break;
		}
		if (info.domain >= DOMID_FIRST_RESERVED) {
			break;
		}
		if (info.domain < first || op.u.getdomaininfolist.num_domains != 1) {
			return -EIO;
		}
		rc = report_domain(&found, self, &info);
		if (rc != 0 && rc != -ESRCH) {
			return rc;
		}
		count += rc == 0;
		first = info.domain + 1;
	}
	if (rc == 0) {
		if (!apollo_platform.domd.unique && !apollo_platform.domu.unique && !apollo_platform.self) {
			apollo_platform = found;
		}
		printk("APOLLO_DOMC inventory domains=%u\n", count);
	}
	return rc;
}
