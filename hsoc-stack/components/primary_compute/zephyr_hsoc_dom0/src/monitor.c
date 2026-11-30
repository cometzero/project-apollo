/* SPDX-License-Identifier: Apache-2.0 */
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>
#include "guest.h"

void apollo_monitor(domid_t self, const struct apollo_boot_info *boot)
{
	int64_t next = k_uptime_get() + 5000;

	apollo_shell_start(boot->console);
	for (;;) {
		apollo_shell_poll(self);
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
