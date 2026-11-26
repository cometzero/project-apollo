/* SPDX-License-Identifier: Apache-2.0 */
#include <stdint.h>
#include <stddef.h>
#include <zephyr/sys/util.h>
#include "store.h"

/* Apollo's opt-in SILO ABI. Xen matches both domain incarnations and enforces
 * the two VirtIO MMIO windows and SPIs when the device model issues DMOPs. */
struct apollo_silo_ioreq {
	uint32_t magic, version;
	uint16_t backend, frontend;
	uint32_t reserved;
	uint64_t backend_unique, frontend_unique, mmio_first, mmio_last;
	uint32_t irq_first, irq_last;
};
BUILD_ASSERT(sizeof(struct apollo_silo_ioreq) == 56);
BUILD_ASSERT(offsetof(struct apollo_silo_ioreq, backend_unique) == 16);
BUILD_ASSERT(offsetof(struct apollo_silo_ioreq, mmio_first) == 32);
BUILD_ASSERT(offsetof(struct apollo_silo_ioreq, irq_first) == 48);
extern int apollo_xsm(struct apollo_silo_ioreq *op);

int apollo_bind_device_model(const struct apollo_platform *p)
{
	struct apollo_silo_ioreq op = {
		.magic = 0x53494f50, .version = 1, .backend = p->domd.id, .frontend = p->domu.id,
		.backend_unique = p->domd.unique, .frontend_unique = p->domu.unique,
		.mmio_first = 0x02000000, .mmio_last = 0x020003ff, .irq_first = 33, .irq_last = 34,
	};
	return apollo_xsm(&op);
}
