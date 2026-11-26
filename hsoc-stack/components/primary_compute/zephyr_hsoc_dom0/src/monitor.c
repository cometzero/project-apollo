/* SPDX-License-Identifier: Apache-2.0 */
#include <string.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>
#include <zephyr/sys/sys_io.h>
#include "guest.h"

static void command(domid_t self, char *line)
{
	if (strcmp(line, "list") == 0 || strcmp(line, "status") == 0) {
		int rc = apollo_inventory(self);
		lifecycle_report();

		printk("APOLLO_DOMC command=%s rc=%d\n", line, rc);
	} else if (strcmp(line, "help") == 0) {
		printk("APOLLO_DOMC commands: list | status | start ROLE | stop ROLE [UNIQUE] | reboot ROLE UNIQUE | recover domd UNIQUE | platform-reboot | help\n");
	} else {
		int rc = lifecycle_command(line);
		printk("APOLLO_DOMC command=%s rc=%d\n", line, rc);
	}
}

void apollo_monitor(domid_t self, const struct apollo_boot_info *boot)
{
	char line[48];
	size_t used = 0;
	bool overflow = false;
	int64_t next = k_uptime_get() + 5000;

	for (;;) {
		/* Xen delivers selected non-hardware guest RX to the virtual PL011. */
		while (boot->console && !(sys_read32(boot->console + 0x18) & BIT(4))) {
			char c = sys_read32(boot->console) & 0xff;

			if (c == '\r' || c == '\n') {
				if (overflow) {
					printk("APOLLO_DOMC command_error line_too_long\n");
				} else if (used) {
					line[used] = '\0';
					command(self, line);
				}
				used = 0;
				overflow = false;
			} else if (!overflow && c >= ' ' && c <= '~') {
				if (used < sizeof(line) - 1) {
					line[used++] = c;
				} else {
					overflow = true;
				}
			}
		}
		int64_t now = k_uptime_get();

		if (now >= next) {
			printk("APOLLO_DOMC heartbeat domid=%u uptime_ms=%lld\n", self, now);
			guest_health_poll(now);
			next = now + 5000;
		}
		apollo_xs_poll();
		guest_console_poll();
		lifecycle_poll();
		apollo_xs_sleep();
	}
}
