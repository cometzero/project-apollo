/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <public/grant_table.h>
#include <public/memory.h>
#include <public/hvm/hvm_op.h>
#include <public/hvm/params.h>
#include <zephyr/arch/arm64/hypercall.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/barrier.h>
#include <zephyr/sys/printk.h>
#include "guest.h"

#define PAGE_SHIFT 12U
#define PAGE_BYTES (1U << PAGE_SHIFT)
#define WINDOW_PAGES 16U
#define CONSOLE_PFN (GUEST_MAGIC_BASE >> PAGE_SHIFT)
#define STORE_PFN (CONSOLE_PFN + 1)
static uint8_t window[WINDOW_PAGES * PAGE_BYTES] __aligned(PAGE_BYTES);
static bool reserved;
static bool unusable;
struct xen_domctl guest_op(domid_t id, uint32_t command)
{
	return (struct xen_domctl){.cmd = command, .domain = id,
				   .interface_version = XEN_DOMCTL_INTERFACE_VERSION};
}
int guest_state(const struct apollo_guest *guest, uint16_t *state)
{
	struct xen_domctl op = {.cmd = XEN_DOMCTL_get_domain_state, .domain = guest->id};
	int rc = HYPERVISOR_domctl(&op);
	if (!rc && (!(op.u.get_domain_state.state & XEN_DOMCTL_GETDOMSTATE_STATE_EXIST) ||
		    op.u.get_domain_state.unique_id != guest->unique)) {
		rc = -ESRCH;
	}
	*state = rc ? 0 : op.u.get_domain_state.state;
	return rc;
}
static int reservation(domid_t id, unsigned cmd, xen_pfn_t *pfns, unsigned n, unsigned order)
{
	struct xen_memory_reservation r = {.domid = id, .nr_extents = n, .extent_order = order};
	set_xen_guest_handle(r.extent_start, pfns);
	return HYPERVISOR_memory_op(cmd, &r);
}
static int window_init(void)
{
	if (unusable) {
		return -EIO;
	}
	if (reserved) {
		return 0;
	}
	xen_pfn_t pfns[WINDOW_PAGES];
	for (size_t i = 0; i < ARRAY_SIZE(pfns); i++) {
		pfns[i] = ((uintptr_t)window >> PAGE_SHIFT) + i;
	}
	int n = reservation(DOMID_SELF, XENMEM_decrease_reservation, pfns, WINDOW_PAGES, 0);
	if (n != WINDOW_PAGES) {
		unusable = true;
		return n < 0 ? n : -ENOMEM;
	}
	reserved = true; /* These GFNs exclusively belong to this builder's mapping window. */
	return 0;
}
static int unmap_window(unsigned count, const int *errors)
{
	int first = 0;
	for (unsigned i = 0; i < count; i++) {
		if (errors && errors[i]) {
			continue;
		}
		struct xen_remove_from_physmap op = {.domid = DOMID_SELF,
			.gpfn = ((uintptr_t)window >> PAGE_SHIFT) + i};
		int rc = HYPERVISOR_memory_op(XENMEM_remove_from_physmap, &op);
		if (rc && !first) {
			first = rc;
		}
	}
	unusable |= first != 0;
	return first;
}
static int copy_into(domid_t id, uint64_t ipa, const struct apollo_payload_image *image,
		     const void *memory, size_t len)
{
	if ((ipa & (PAGE_BYTES - 1)) || (!image && !memory)) {
		return -EINVAL;
	}
	for (size_t done = 0; done < len; ) {
		size_t bytes = MIN(len - done, sizeof(window));
		unsigned n = DIV_ROUND_UP(bytes, PAGE_BYTES);
		xen_ulong_t foreign[WINDOW_PAGES];
		xen_pfn_t local[WINDOW_PAGES];
		int errors[WINDOW_PAGES];
		for (unsigned i = 0; i < n; i++) {
			foreign[i] = ((ipa + done) >> PAGE_SHIFT) + i;
			local[i] = ((uintptr_t)window >> PAGE_SHIFT) + i;
			errors[i] = -ENOENT;
		}
		struct xen_add_to_physmap_batch map = {.domid = DOMID_SELF,
			.space = XENMAPSPACE_gmfn_foreign, .u.foreign_domid = id, .size = n};
		set_xen_guest_handle(map.idxs, foreign);
		set_xen_guest_handle(map.gpfns, local);
		set_xen_guest_handle(map.errs, errors);
		int rc = HYPERVISOR_memory_op(XENMEM_add_to_physmap_batch, &map);
		for (unsigned i = 0; !rc && i < n; i++) {
			rc = errors[i];
		}
		if (!rc) {
			if (image) {
				rc = apollo_payload_read(image, done, window, bytes);
			} else {
				memcpy(window, (const uint8_t *)memory + done, bytes);
			}
			barrier_dmem_fence_full();
		}
		int clean = unmap_window(n, errors);
		if (rc || clean) {
			return rc ? rc : clean;
		}
		done += bytes;
		apollo_xs_poll();
		guest_console_poll();
	}
	struct xen_domctl flush = guest_op(id, XEN_DOMCTL_cacheflush);
	flush.u.cacheflush.start_pfn = ipa >> PAGE_SHIFT;
	flush.u.cacheflush.nr_pfns = DIV_ROUND_UP(len, PAGE_BYTES);
	return HYPERVISOR_domctl(&flush);
}
static int populate(domid_t id, xen_pfn_t base, unsigned pages)
{
	xen_pfn_t gfns[WINDOW_PAGES];
	unsigned order = 9;
	while (pages) {
		if (pages < BIT(order) || (base & (BIT(order) - 1))) {
			order = 0;
		}
		unsigned n = MIN(pages >> order, ARRAY_SIZE(gfns));
		for (unsigned i = 0; i < n; i++) {
			gfns[i] = base + (i << order);
		}
		int done = reservation(id, XENMEM_populate_physmap, gfns, n, order);
		if (done < 0) {
			return done;
		}
		if (done > n) {
			return -EIO;
		}
		unsigned installed = (unsigned)done << order;
		base += installed;
		pages -= installed;
		if ((unsigned)done < n) {
			if (!order) {
				return -ENOMEM;
			}
			order = 0;
		}
		apollo_xs_poll();
	}
	return 0;
}
static int seed_grants(domid_t guest, domid_t service)
{
	xen_pfn_t pfn = (uintptr_t)window >> PAGE_SHIFT;
	struct xen_mem_acquire_resource op = {.domid = guest, .type = XENMEM_resource_grant_table,
		.id = XENMEM_resource_grant_table_id_shared, .nr_frames = 1};
	set_xen_guest_handle(op.frame_list, &pfn);
	int rc = HYPERVISOR_memory_op(XENMEM_acquire_resource, &op);
	if (rc) {
		return rc;
	}
	struct grant_entry_v1 *shared = (struct grant_entry_v1 *)window;
	shared[GNTTAB_RESERVED_CONSOLE] = (struct grant_entry_v1){.domid = service, .frame = CONSOLE_PFN};
	shared[GNTTAB_RESERVED_XENSTORE] = (struct grant_entry_v1){.domid = service, .frame = STORE_PFN};
	barrier_dmem_fence_full();
	shared[GNTTAB_RESERVED_CONSOLE].flags = GTF_permit_access;
	shared[GNTTAB_RESERVED_XENSTORE].flags = GTF_permit_access;
	barrier_dmem_fence_full();
	return unmap_window(1, NULL);
}
static int service_channel(domid_t guest, domid_t service, uint32_t pfn_index,
			   uint32_t event_index, uint64_t pfn)
{
	struct evtchn_alloc_unbound event = {.dom = guest, .remote_dom = service};
	int rc = HYPERVISOR_event_channel_op(EVTCHNOP_alloc_unbound, &event);
	if (rc) {
		return rc;
	}
	struct xen_hvm_param p = {.domid = guest, .index = pfn_index, .value = pfn};
	rc = HYPERVISOR_hvm_op(HVMOP_set_param, &p);
	if (!rc) {
		p.index = event_index;
		p.value = event.port;
		rc = HYPERVISOR_hvm_op(HVMOP_set_param, &p);
	}
	return rc;
}
static int pin(domid_t id, enum guest_role role, unsigned vcpus)
{
	for (unsigned i = 0; i < vcpus; i++) {
		uint32_t mask = role == DRIVER ? 2U << i : 8U;
		struct xen_domctl op = guest_op(id, XEN_DOMCTL_setvcpuaffinity);
		op.u.vcpuaffinity.vcpu = i;
		op.u.vcpuaffinity.flags = XEN_VCPUAFFINITY_HARD;
		op.u.vcpuaffinity.cpumap_hard.nr_bits = 32;
		set_xen_guest_handle(op.u.vcpuaffinity.cpumap_hard.bitmap, (uint8_t *)&mask);
		int rc = HYPERVISOR_domctl(&op);
		if (rc) {
			return rc;
		}
	}
	return 0;
}
static int set_initial_context(domid_t id, const struct guest_boot *b)
{
	struct vcpu_guest_context ctx = {.flags = VGCF_online, .sctlr = SCTLR_GUEST_INIT,
		.user_regs = {.pc64 = b->entry, .x0 = b->dtb, .cpsr = PSR_GUEST64_INIT}};
	struct xen_domctl op = guest_op(id, XEN_DOMCTL_setvcpucontext);
	op.u.vcpucontext.vcpu = 0;
	set_xen_guest_handle(op.u.vcpucontext.ctxt, &ctx);
	return HYPERVISOR_domctl(&op);
}
static int map_uart(domid_t id, const struct guest_resources *u)
{
	if (!u->pages) {
		return 0;
	}
	struct xen_domctl perm = guest_op(id, XEN_DOMCTL_iomem_permission);
	perm.u.iomem_permission.first_mfn = u->host >> PAGE_SHIFT;
	perm.u.iomem_permission.nr_mfns = u->pages;
	perm.u.iomem_permission.allow_access = 1;
	struct xen_domctl map = guest_op(id, XEN_DOMCTL_memory_mapping);
	map.u.memory_mapping = (struct xen_domctl_memory_mapping){
		.first_gfn = u->guest >> PAGE_SHIFT, .first_mfn = u->host >> PAGE_SHIFT,
		.nr_mfns = u->pages, .add_mapping = DPCI_ADD_MAPPING};
	int rc = HYPERVISOR_domctl(&perm);
	if (rc) {
		return rc;
	}
	while (map.u.memory_mapping.nr_mfns) {
		int mapped = HYPERVISOR_domctl(&map);
		if (mapped == 0) {
			break;
		}
		if (mapped < 0 || mapped > map.u.memory_mapping.nr_mfns) {
			return mapped < 0 ? mapped : -EIO;
		}
		map.u.memory_mapping.first_gfn += mapped;
		map.u.memory_mapping.first_mfn += mapped;
		map.u.memory_mapping.nr_mfns -= mapped;
	}
	return 0;
}
int guest_route_uart(domid_t id, uint32_t irq)
{
	struct xen_domctl op = guest_op(id, XEN_DOMCTL_bind_pt_irq);
	op.u.bind_pt_irq = (struct xen_domctl_bind_pt_irq){.machine_irq = irq,
		.irq_type = PT_IRQ_TYPE_SPI, .u.spi.spi = irq};
	return HYPERVISOR_domctl(&op);
}
#define REQUIRE(label, expr) do { rc = (expr); if (rc) { failed = (label); goto fail; } } while (0)
int guest_build(enum guest_role role, uint32_t pool, struct apollo_guest *guest, uint32_t *uart_irq)
{
	struct guest_boot b;
	const char *failed = "image";
	int rc = guest_prepare(role, &b);
	if (rc) {
		goto fail;
	}
	REQUIRE("window", window_init());
	struct xen_domctl op = guest_op(DOMID_INVALID, XEN_DOMCTL_createdomain);
	op.u.createdomain = (struct xen_domctl_createdomain){.flags = XEN_DOMCTL_CDF_hvm | XEN_DOMCTL_CDF_hap |
		XEN_DOMCTL_CDF_trap_unmapped_accesses,
		.max_vcpus = b.vcpus, .max_evtchn_port = 1023, .max_grant_frames = 32,
		.max_maptrack_frames = 64, .grant_opts = XEN_DOMCTL_GRANT_version(1), .cpupool_id = pool,
		/* Match the cold domains in the Apollo aarch64 host DT. */
		.arch = {.gic_version = XEN_DOMCTL_CONFIG_GIC_V3, .nr_spis = 352, .sve_vl = 0}};
	unsigned int sve_bits = op.u.createdomain.arch.sve_vl * 128U;
	REQUIRE("create", HYPERVISOR_domctl(&op));
	domid_t id = op.domain;
	*guest = (struct apollo_guest){.id = id, .cpupool = pool};
	op = (struct xen_domctl){.cmd = XEN_DOMCTL_get_domain_state, .domain = id};
	REQUIRE("identity", HYPERVISOR_domctl(&op));
	guest->unique = op.u.get_domain_state.unique_id;
	if (!guest->unique || op.u.get_domain_state.caps) {
		rc = -EPERM;
		failed = "identity";
		goto fail;
	}
	op = guest_op(id, XEN_DOMCTL_set_paging_mempool_size);
	op.u.paging_mempool.size = 8 * 1024 * 1024;
	REQUIRE("paging_pool", HYPERVISOR_domctl(&op));
	op = guest_op(id, XEN_DOMCTL_max_mem);
	op.u.max_mem.max_memkb = b.ram / 1024 + 1024; /* Magic pages and grant frames. */
	REQUIRE("max_mem", HYPERVISOR_domctl(&op));
	op = guest_op(id, XEN_DOMCTL_max_vcpus);
	op.u.max_vcpus.max = b.vcpus;
	REQUIRE("vcpus", HYPERVISOR_domctl(&op));
	/* Xen Arm switches the execution state of each already-created vCPU. */
	op = guest_op(id, XEN_DOMCTL_set_address_size);
	op.u.address_size.size = 64;
	REQUIRE("address_size", HYPERVISOR_domctl(&op));
	REQUIRE("hard_affinity", pin(id, role, b.vcpus));
	REQUIRE("ram", populate(id, GUEST_RAM0_BASE >> PAGE_SHIFT, b.ram >> PAGE_SHIFT));
	REQUIRE("magic", populate(id, CONSOLE_PFN, 2));
	REQUIRE("kernel", copy_into(id, b.entry, b.kernel, NULL, b.kernel->size));
	if (b.ramdisk) {
		REQUIRE("initrd", copy_into(id, b.initrd, b.ramdisk, NULL, b.ramdisk->size));
	}
	REQUIRE("fdt", copy_into(id, b.dtb, NULL, guest_fdt(), b.fdt_size));
	struct xen_hvm_param callback = {.domid = id, .index = HVM_PARAM_CALLBACK_IRQ,
		.value = FIELD_PREP(HVM_PARAM_CALLBACK_IRQ_TYPE_MASK, HVM_PARAM_CALLBACK_TYPE_PPI) |
			FIELD_PREP(HVM_PARAM_CALLBACK_TYPE_PPI_FLAG_MASK,
				   HVM_PARAM_CALLBACK_TYPE_PPI_FLAG_LOW_LEVEL) | GUEST_EVTCHN_PPI};
	REQUIRE("event_ppi", HYPERVISOR_hvm_op(HVMOP_set_param, &callback));
	REQUIRE("grants", seed_grants(id, apollo_platform.self));
	REQUIRE("store_evtchn", service_channel(id, apollo_platform.self,
		HVM_PARAM_STORE_PFN, HVM_PARAM_STORE_EVTCHN, STORE_PFN));
	REQUIRE("console_evtchn", service_channel(id, apollo_platform.self,
		HVM_PARAM_CONSOLE_PFN, HVM_PARAM_CONSOLE_EVTCHN, CONSOLE_PFN));
	REQUIRE("uart_map", map_uart(id, &b.uart));
	REQUIRE("context", set_initial_context(id, &b));
	*uart_irq = b.uart.irq;
	printk("APOLLO_DOMC recovered domid=%u unique=%llu pool=%u vcpus=%u ram=%u irq=%u sve_bits=%u\n",
	       id, (unsigned long long)guest->unique, pool, b.vcpus, (unsigned)(b.ram >> 20),
	       b.uart.irq, sve_bits);
	return 0;
fail:
	printk("APOLLO_DOMC build_failure role=%s step=%s rc=%d\n",
	       role == DRIVER ? "domd" : "domu", failed, rc);
	return rc; /* The lifecycle owner tears down any partial stopped domain. */
}
