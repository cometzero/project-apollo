/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <libfdt.h>
#include <zephyr/kernel.h>
#include <zephyr/kernel/internal/mm.h>
#include <zephyr/sys/sys_io.h>
#include "control.h"

__noinit uintptr_t apollo_boot_fdt;

static uint64_t fdt_address(const void *fdt, int node, const char *name)
{
	int size;
	const void *value = fdt_getprop(fdt, node, name, &size);

	if (value && size == sizeof(fdt64_t)) {
		return fdt64_ld(value);
	}
	if (value && size == sizeof(fdt32_t)) {
		return fdt32_ld(value);
	}
	return 0;
}

int apollo_boot_info(struct apollo_boot_info *boot, uint64_t pages)
{
	uint64_t ram_end = GUEST_RAM0_BASE + MIN(pages << 12, GUEST_RAM0_SIZE);
	uint8_t *fdt;
	size_t size;
	int rc;

	if ((apollo_boot_fdt & 7) || apollo_boot_fdt < GUEST_RAM0_BASE ||
	    apollo_boot_fdt > ram_end - sizeof(struct fdt_header)) {
		return -ERANGE;
	}
	k_mem_map_phys_bare(&fdt, apollo_boot_fdt, sizeof(struct fdt_header), K_MEM_CACHE_WB);
	rc = fdt_check_header(fdt);
	size = fdt_totalsize(fdt);
	k_mem_unmap_phys_bare(fdt, sizeof(struct fdt_header));
	if (rc != 0 || size > 2 * 1024 * 1024 || size > ram_end - apollo_boot_fdt) {
		return -EINVAL;
	}
	k_mem_map_phys_bare(&fdt, apollo_boot_fdt, size, K_MEM_CACHE_WB);
	rc = fdt_check_full(fdt, size);
	if (rc == 0) {
		int node = fdt_node_offset_by_compatible(fdt, -1, "arm,sbsa-uart");
		int chosen = fdt_path_offset(fdt, "/chosen");
		int length;
		const fdt64_t *reg = fdt_getprop(fdt, node, "reg", &length);

		if (reg && length == 2 * sizeof(*reg) && fdt64_ld(reg) == GUEST_PL011_BASE &&
		    fdt64_ld(reg + 1) == GUEST_PL011_SIZE) {
			uint8_t *uart;

			k_mem_map_phys_bare(&uart, GUEST_PL011_BASE, GUEST_PL011_SIZE,
					    K_MEM_CACHE_NONE | K_MEM_PERM_RW);
			boot->console = (uintptr_t)uart;
		}
		boot->initrd_start = fdt_address(fdt, chosen, "linux,initrd-start");
		boot->initrd_end = fdt_address(fdt, chosen, "linux,initrd-end");
		if ((boot->initrd_start || boot->initrd_end) &&
		    (boot->initrd_start < GUEST_RAM0_BASE || boot->initrd_end > ram_end ||
		     boot->initrd_end <= boot->initrd_start)) {
			rc = -ERANGE;
		}
	}
	k_mem_unmap_phys_bare(fdt, size);
	return rc;
}
