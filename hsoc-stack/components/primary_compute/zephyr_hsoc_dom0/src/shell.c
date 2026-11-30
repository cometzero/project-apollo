/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <string.h>
#include <zephyr/drivers/uart.h>
#include <zephyr/kernel.h>
#include <zephyr/shell/shell.h>
#include <zephyr/shell/shell_uart.h>
#include <zephyr/sys/sys_io.h>
#include "guest.h"

static atomic_ptr_t rx_base;

static int poll_in(const struct device *dev, unsigned char *c)
{
	uintptr_t rx = (uintptr_t)atomic_ptr_get(&rx_base);

	if (!rx || (sys_read32(rx + 0x18) & BIT(4))) { /* PL011 UARTFR.RXFE */
		return -1;
	}
	*c = sys_read32(rx) & 0xff;
	return 0;
}

static void poll_out(const struct device *dev, unsigned char c)
{
	uart_poll_out(DEVICE_DT_GET(DT_CHOSEN(zephyr_console)), c);
}

static DEVICE_API(uart, api) = {.poll_in = poll_in, .poll_out = poll_out};
DEVICE_DT_DEFINE(DT_CHOSEN(zephyr_shell_uart), NULL, NULL, NULL, NULL,
		 PRE_KERNEL_1, CONFIG_XEN_HVC_INIT_PRIORITY, &api);

struct request {
	char line[176]; /* console ROLE + uint64 decimal identity + 64 hex-encoded bytes */
	struct k_sem complete;
	int rc;
};

K_MSGQ_DEFINE(requests, sizeof(struct request *), 1, sizeof(void *));

static int submit(const struct shell *sh, size_t argc, char **argv)
{
	struct request req;
	struct request *ptr = &req;
	size_t used = 0;

	for (size_t i = 0; i < argc; ++i) {
		size_t len = strlen(argv[i]);
		if (used + !!i + len >= sizeof(req.line)) {
			shell_error(sh, "APOLLO_DOMC command_error line_too_long");
			return -E2BIG;
		}
		if (i) {
			req.line[used++] = ' ';
		}
		memcpy(req.line + used, argv[i], len);
		used += len;
	}
	req.line[used] = 0;
	k_sem_init(&req.complete, 0, 1);
	k_msgq_put(&requests, &ptr, K_FOREVER);
	k_sem_take(&req.complete, K_FOREVER);
	return req.rc;
}

SHELL_CMD_ARG_REGISTER(status, NULL, "Show domains, vCPUs and health.", submit, 1, 0);
SHELL_CMD_ARG_REGISTER(list, NULL, "List domains and vCPUs.", submit, 1, 0);
SHELL_CMD_ARG_REGISTER(start, NULL, "Start ROLE.", submit, 2, 0);
SHELL_CMD_ARG_REGISTER(stop, NULL, "Stop ROLE [UNIQUE].", submit, 2, 1);
SHELL_CMD_ARG_REGISTER(reboot, NULL, "Reboot ROLE UNIQUE.", submit, 3, 0);
SHELL_CMD_ARG_REGISTER(recover, NULL, "Recover domd UNIQUE.", submit, 3, 0);
SHELL_CMD_ARG_REGISTER(console, NULL, "Write HEX to the PV console of ROLE UNIQUE.", submit, 4, 0);

/* The public command contains a dash, which cannot be used as a C symbol. */
static const struct shell_static_entry reset_cmd =
	SHELL_CMD_ARG(platform-reboot, NULL, "Reboot the platform.", submit, 1, 0);
static const TYPE_SECTION_ITERABLE(union shell_cmd_entry, shell_cmd_platform_reboot,
				   shell_root_cmds, shell_cmd_platform_reboot) = {.entry = &reset_cmd};

void apollo_shell_start(uintptr_t rx)
{
	const struct shell *sh = shell_backend_uart_get_ptr();

	atomic_ptr_set(&rx_base, (void *)rx);
	/* End each prompt record so Xen forwards it before the next command. */
	shell_prompt_change(sh, "domc:~$ \n");
	shell_start(sh);
}

void apollo_shell_poll(domid_t self)
{
	struct request *req;

	if (k_msgq_get(&requests, &req, K_NO_WAIT)) {
		return;
	}
	if (!strcmp(req->line, "list") || !strcmp(req->line, "status")) {
		req->rc = apollo_inventory(self);
		lifecycle_report();
	} else {
		req->rc = lifecycle_command(req->line);
	}
	printk("APOLLO_DOMC command=%s rc=%d\n", req->line, req->rc);
	k_sem_give(&req->complete);
}
