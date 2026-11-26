/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <libfdt.h>
#include <stdio.h>
#include <string.h>
#include <zephyr/sys/byteorder.h>
#include "guest.h"

#define FDT_BYTES 65536
static uint8_t blob[FDT_BYTES] __aligned(8);
const void *guest_fdt(void) { return blob; }

static int load_partial(enum guest_role role, struct guest_resources *uart)
{
	const struct apollo_payload_image *p = apollo_recovery_get(role == DRIVER ? DOMD_FDT : DOMU_FDT);
	if (!p || p->size > sizeof(blob)) {
		return -EINVAL;
	}
	int rc = apollo_payload_read(p, 0, blob, p->size);
	if (rc || fdt_check_full(blob, p->size) || fdt_open_into(blob, blob, sizeof(blob))) {
		return rc ? rc : -EINVAL;
	}
	int bus = fdt_path_offset(blob, "/passthrough"), node;
	if (bus < 0) {
		return -EINVAL;
	}
	*uart = (struct guest_resources){0};
	fdt_for_each_subnode(node, blob, bus) {
		int len;
		const fdt32_t *r = fdt_getprop(blob, node, "xen,reg", &len);
		if (!r) {
			if (fdt_getprop(blob, node, "xen,path", NULL)) {
				return -EINVAL;
			}
			continue;
		}
		uint32_t host = role == DRIVER ? 0x301d0000 : 0x301c0000;
		uint32_t ipa = role == DRIVER ? 0x34010000 : 0x34000000;
		uint32_t irq = role == DRIVER ? 365 : 364;
		if (uart->pages || len != 6 * sizeof(*r) || fdt32_to_cpu(r[0]) ||
		    fdt32_to_cpu(r[1]) != host || fdt32_to_cpu(r[2]) ||
		    fdt32_to_cpu(r[3]) != 0x10000 || fdt32_to_cpu(r[4]) ||
		    fdt32_to_cpu(r[5]) != ipa) {
			return -EINVAL;
		}
		const fdt32_t *irq_spec = fdt_getprop(blob, node, "interrupts", &len);
		if (!irq_spec || len != 12 || fdt32_to_cpu(irq_spec[0]) ||
		    fdt32_to_cpu(irq_spec[1]) != irq - 32 || fdt32_to_cpu(irq_spec[2]) != 4 ||
		    !fdt_getprop(blob, node, "xen,force-assign-without-iommu", NULL)) {
			return -EINVAL;
		}
		*uart = (struct guest_resources){host, ipa, 16, irq};
		if (fdt_delprop(blob, node, "xen,reg") || fdt_delprop(blob, node, "xen,path") ||
		    fdt_delprop(blob, node, "xen,force-assign-without-iommu")) {
			return -EINVAL;
		}
	}
	return node == -FDT_ERR_NOTFOUND ? 0 : -EINVAL;
}
static int cells(int node, const char *name, const uint32_t *vals, size_t count)
{
	fdt32_t data[12];
	if (count > ARRAY_SIZE(data)) {
		return -EINVAL;
	}
	for (size_t i = 0; i < count; i++) {
		data[i] = cpu_to_fdt32(vals[i]);
	}
	return fdt_setprop(blob, node, name, data, count * sizeof(*data));
}
#define CELLS(node, name, ...) cells(node, name, (const uint32_t[]){__VA_ARGS__}, \
				    sizeof((const uint32_t[]){__VA_ARGS__}) / sizeof(uint32_t))
/* Keep each offset only while writing that node or later children. libfdt
 * invalidates offsets beyond a property or node insertion. */
static int device_tree(struct guest_boot *b)
{
	int n = fdt_path_offset(blob, "/gic");
	if (n < 0) {
		return -EINVAL;
	}
	uint32_t ph = fdt_get_phandle(blob, n);
	if (!ph || fdt_setprop_string(blob, n, "compatible", "arm,gic-v3") ||
	    CELLS(n, "reg", 0, GUEST_GICV3_GICD_BASE, 0, GUEST_GICV3_GICD_SIZE,
		  0, GUEST_GICV3_GICR0_BASE, 0, GUEST_GICV3_GICR0_SIZE) ||
	    fdt_setprop_u32(blob, 0, "interrupt-parent", ph) ||
	    fdt_setprop_string(blob, 0, "compatible", "xen,xenvm")) {
		return -EINVAL;
	}
	n = fdt_add_subnode(blob, 0, "cpus");
	if (n < 0 || fdt_setprop_u32(blob, n, "#address-cells", 1) ||
	    fdt_setprop_u32(blob, n, "#size-cells", 0)) {
		return -EINVAL;
	}
	for (unsigned v = 0; v < b->vcpus; ++v) {
		char name[20];
		snprintf(name, sizeof(name), "cpu@%u", v);
		int cpu = fdt_add_subnode(blob, n, name);
		if (cpu < 0 || fdt_setprop_string(blob, cpu, "device_type", "cpu") ||
		    fdt_setprop_string(blob, cpu, "compatible", "arm,armv8") ||
		    fdt_setprop_string(blob, cpu, "enable-method", "psci") ||
		    fdt_setprop_u32(blob, cpu, "reg", v)) {
			return -EINVAL;
		}
	}
	n = fdt_add_subnode(blob, 0, "psci");
	if (n < 0 || fdt_setprop_string(blob, n, "compatible", "arm,psci-1.0") ||
	    fdt_setprop_string(blob, n, "method", "hvc")) {
		return -EINVAL;
	}
	n = fdt_add_subnode(blob, 0, "timer");
	if (n < 0 || fdt_setprop_string(blob, n, "compatible", "arm,armv8-timer") ||
	    CELLS(n, "interrupts", 1, GUEST_TIMER_PHYS_S_PPI - 16, 0xf08,
		  1, GUEST_TIMER_PHYS_NS_PPI - 16, 0xf08, 1, GUEST_TIMER_VIRT_PPI - 16, 0xf08)) {
		return -EINVAL;
	}
	n = fdt_add_subnode(blob, 0, "memory@40000000");
	if (n < 0 || fdt_setprop_string(blob, n, "device_type", "memory") ||
	    CELLS(n, "reg", 0, GUEST_RAM0_BASE, 0, b->ram)) {
		return -EINVAL;
	}
	static const char hypervisor[] = "xen,xen-4.21\0xen,xen";
	n = fdt_add_subnode(blob, 0, "hypervisor");
	if (n < 0 || fdt_setprop(blob, n, "compatible", hypervisor, sizeof(hypervisor)) ||
	    CELLS(n, "reg", 0, GUEST_GNTTAB_BASE, 0, GUEST_GNTTAB_SIZE,
		  0, GUEST_RAM0_BASE + b->ram, 0, GUEST_RAM0_SIZE - b->ram) ||
	    CELLS(n, "interrupts", 1, GUEST_EVTCHN_PPI - 16, 0xf08)) {
		return -EINVAL;
	}
	n = fdt_add_subnode(blob, 0, "chosen");
	if (n < 0 || (b->ramdisk &&
	    (fdt_setprop_string(blob, n, "bootargs", "console=hvc0 rdinit=/init") ||
	     fdt_setprop_u64(blob, n, "linux,initrd-start", b->initrd) ||
	     fdt_setprop_u64(blob, n, "linux,initrd-end", b->initrd + b->ramdisk->size)))) {
		return -EINVAL;
	}
	if (fdt_pack(blob)) {
		return -EINVAL;
	}
	b->fdt_size = fdt_totalsize(blob);
	return 0;
}
int guest_prepare(enum guest_role role, struct guest_boot *b)
{
	uint8_t hdr[64];
	bool driver = role == DRIVER;
	*b = (struct guest_boot){.ram = (driver ? 512U : 64U) * 1024 * 1024,
		.vcpus = driver ? 2 : 1, .kernel = apollo_recovery_get(driver ? DOMD_IMAGE : DOMU_IMAGE),
		.ramdisk = driver ? apollo_recovery_get(DOMD_INITRD) : NULL};
	if (!b->kernel || (driver && !b->ramdisk)) {
		return -EACCES;
	}
	int rc = load_partial(role, &b->uart);
	if (rc || (rc = apollo_payload_read(b->kernel, 0, hdr, sizeof(hdr)))) {
		return rc;
	}
	if (memcmp(hdr + 56, "ARM\x64", 4)) {
		return -ENOEXEC;
	}
	size_t offset = sys_get_le64(hdr + 8), footprint = sys_get_le64(hdr + 16);
	if (offset > b->ram || b->kernel->size > b->ram - offset ||
	    footprint > b->ram - offset || (b->ramdisk && b->ramdisk->size > b->ram - FDT_BYTES)) {
		return -E2BIG;
	}
	b->entry = GUEST_RAM0_BASE + offset;
	b->dtb = GUEST_RAM0_BASE + b->ram - FDT_BYTES;
	b->initrd = b->ramdisk ? ROUND_DOWN(b->dtb - b->ramdisk->size, 4096) : b->dtb;
	if (b->entry + MAX(footprint, b->kernel->size) > b->initrd) {
		return -E2BIG;
	}
	return device_tree(b);
}
