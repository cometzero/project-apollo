/* SPDX-License-Identifier: Apache-2.0 */
#include <stddef.h>
#include "store.h"
#include <public/xsm/silo.h>

BUILD_ASSERT(sizeof(struct xen_silo_ioreq) == 56);
BUILD_ASSERT(offsetof(struct xen_silo_ioreq, backend_unique_id) == 16);
BUILD_ASSERT(offsetof(struct xen_silo_ioreq, mmio_start) == 32);
BUILD_ASSERT(offsetof(struct xen_silo_ioreq, irq_first) == 48);
extern int apollo_xsm(struct xen_silo_ioreq *op);

int apollo_bind_device_model(const struct apollo_platform *p)
{
	struct xen_silo_ioreq op = {
		.cmd = XEN_SILO_BIND_IOREQ, .version = XEN_SILO_IOREQ_VERSION,
		.backend_domid = p->domd.id, .frontend_domid = p->domu.id,
		.backend_unique_id = p->domd.unique, .frontend_unique_id = p->domu.unique,
		.mmio_start = 0x02000000, .mmio_end = 0x020003ff, .irq_first = 33, .irq_last = 34,
	};
	return apollo_xsm(&op);
}
