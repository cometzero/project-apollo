/* SPDX-License-Identifier: MIT */
/* Exercise TF-A's AP OoR flow with synchronous PSCI and SCMI peers. */
#include <setjmp.h>
#include <drivers/arm/css/scmi.h>
#include "cpu_self_test.h"
#include "scmi_private.h"

static int fault, cpu;
static unsigned reports[PLATFORM_CORE_COUNT], starts[PLATFORM_CORE_COUNT];
static bool off[PLATFORM_CORE_COUNT];
static jmp_buf boot;
static scmi_channel_plat_info_t channels[PLATFORM_CORE_COUNT];
plat_pfdi_func_desc_t plat_pfdi_func_desc;

unsigned int plat_my_core_pos(void)
{
	return cpu;
}

int plat_core_pos_by_mpidr(u_register_t mpidr)
{
	assert(mpidr % 256 == 0 && mpidr / 256 < PLATFORM_CORE_COUNT);
	return mpidr / 256;
}

_Noreturn void panic(void)
{
	longjmp(boot, 1);
}

/* Only the weak test library is replaced. TF-A owns the per-core results. */
pfdi_status_t cpu_self_test_run(uint32_t core, uint32_t mode, uint64_t start,
				uint64_t end, uint64_t *ft_id)
{
	assert(core == cpu && mode == PFDI_OOR_MODE && start == 0 && end == 40);
	*ft_id = cpu == fault ? 7 : 0;
	return cpu == fault ? PFDI_FAULT_FOUND : PFDI_SUCCESS;
}

static void doorbell(scmi_channel_plat_info_t *info)
{
	abort(); /* scmi_send_sync_command() is the host boundary. */
}

scmi_channel_plat_info_t *plat_css_get_scmi_pfdi_monitor_info(unsigned int id)
{
	assert(id < PLATFORM_CORE_COUNT);
	channels[id] = (scmi_channel_plat_info_t){
		.scmi_mbx_mem = (uintptr_t)calloc(1, sizeof(mailbox_mem_t) + sizeof(uint32_t)),
		.db_reg_addr = 1, .db_modify_mask = 1, .db_preserve_mask = ~1U,
		.ring_doorbell = doorbell,
	};
	return &channels[id];
}

int scmi_proto_version(void *ch, uint32_t protocol, uint32_t *version)
{
	assert(protocol == 0x90);
	*version = 0x20000;
	return SCMI_E_SUCCESS;
}

void scmi_get_channel(scmi_channel_t *ch)
{
	/* Detect omitted writes even for success and polling (both zero). */
	mailbox_mem_t *msg = (mailbox_mem_t *)ch->info->scmi_mbx_mem;
	msg->flags = msg->payload[0] = UINT32_MAX;
}

void scmi_put_channel(scmi_channel_t *ch) {}

void scmi_send_sync_command(scmi_channel_t *ch)
{
	mailbox_mem_t *msg = (mailbox_mem_t *)ch->info->scmi_mbx_mem;

	assert(ch->info == &channels[cpu]);
	assert(msg->msg_header == ((0x90U << 10) | 3U));
	assert(msg->len == 8 && msg->flags == 0);
	assert((int32_t)msg->payload[0] == (cpu == fault ? -4 : 0));
	reports[cpu]++;
}

static void css_scp_on(u_register_t mpidr)
{
	starts[plat_core_pos_by_mpidr(mpidr)]++;
}

#include "power_on.inc"

int psci_cpu_on(u_register_t mpidr, uintptr_t entry, u_register_t context)
{
	assert(cpu == 0 && entry == ARM_DRAM1_BASE && context == 0);
	assert(apollo_qvp_pwr_domain_on(mpidr) == PSCI_E_SUCCESS);
	cpu = plat_core_pos_by_mpidr(mpidr);
	assert(cpu != 0 && !off[cpu]);
	pfdi_pe_oor_test_run(); /* Secondary warm entry, run synchronously. */
	assert(off[cpu]);
	cpu = 0;
	return PSCI_E_SUCCESS;
}

int psci_cpu_off(void)
{
	assert(cpu != 0 && reports[cpu] == 1);
	off[cpu] = true;
	return PSCI_E_SUCCESS;
}

int psci_affinity_info(u_register_t mpidr, unsigned int level)
{
	assert(level == 0 && off[plat_core_pos_by_mpidr(mpidr)]);
	return AFF_STATE_OFF;
}

int main(int argc, char **argv)
{
	assert(argc == 2);
	fault = atoi(argv[1]);
	plat_scmi_pfdi_monitor_setup();
	if (setjmp(boot) == 0) {
		plat_pfdi_pe_init();
		assert(fault != 0);
	} else {
		assert(fault == 0);
	}

	for (int i = 0; i < PLATFORM_CORE_COUNT; i++) {
		uint64_t id;
		pfdi_status_t status = pfdi_func_desc.result(i, &id);

		if (fault == 0 && i > 0) {
			assert(status == PFDI_NOT_RUN && id == UINT64_MAX);
			assert(!reports[i] && !starts[i]);
			continue;
		}
		assert(status == (i == fault ? PFDI_FAULT_FOUND : PFDI_SUCCESS));
		assert(reports[i] == 1 && id == (i == fault ? 7 : 0));
		if (i > 0) {
			assert(off[i] && starts[i] == 1);
			/* A later OS CPU_ON must never reach SCP for a failed PE. */
			int rc = apollo_qvp_pwr_domain_on(i << MPIDR_AFF1_SHIFT);
			assert(rc == (i == fault ? PSCI_E_INTERN_FAIL : PSCI_E_SUCCESS));
			assert(starts[i] == (i == fault ? 1 : 2));
		}
	}
	for (int i = 0; i < PLATFORM_CORE_COUNT; i++)
		free((void *)channels[i].scmi_mbx_mem);
	return 0;
}
