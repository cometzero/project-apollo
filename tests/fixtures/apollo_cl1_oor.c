/* Host fixture for QVP CL1. No Zephyr scheduler or physical MHU is involved. */
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>

#define CONFIG_MP_MAX_NUM_CPUS 4
#define CONFIG_SMP 1
#define CONFIG_PFDI_OOR_ENABLE 1
#define CONFIG_PFDI_FAILSAFE_RETURN 1
#define CONFIG_PLAT_PFDI_POST_RUN_HOOK 1
#define CONFIG_PFDI_ONL_EVENT_TRIGGERED 0
#define CONFIG_PFDI_NUM_ITER 0

struct device { const void *api, *config; void *data; };
struct mbox_dt_spec { const struct device *dev; uint32_t channel_id; };
struct mbox_msg { size_t size; };
struct k_mutex { bool locked; };
static struct device agent, mhu;
static struct { unsigned id; } cpu;
static int mbox_send(const struct device *, uint32_t, const struct mbox_msg *);

typedef int atomic_t;
#define atomic_get(p) (*(p))
#define atomic_set(p, v) (*(p) = (v))
#define arch_curr_cpu() (&cpu)
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define ARG_UNUSED(x) ((void)(x))
#define IS_ENABLED(x) (x)
#define __ASSERT(cond, ...) assert(cond)
#define __subsystem
#define __weak
#define DEVICE_DEFINE(...)
#define DEVICE_DT_INST_GET(i) (&agent)
#define DT_INST_FOREACH_STATUS_OKAY(...)
#define BUILD_ASSERT(...)
#define device_is_ready(dev) ((dev) != NULL)
#define printk printf
#define LOG_MODULE_REGISTER(...)
#define LOG_DBG(...)
#define LOG_INF(...)
#define LOG_ERR(fmt, ...) fprintf(stderr, "%s\n", fmt)
#define k_mutex_init(m) ((m)->locked = false, 0)
#define k_mutex_lock(m, wait) (assert(!(m)->locked), (m)->locked = true, 0)
#define k_mutex_unlock(m) (assert((m)->locked), (m)->locked = false)
#define k_uptime_get_32() 0U
#define k_busy_wait(us) abort() /* The test peer always responds synchronously. */
#define barrier_dmem_fence_full() ((void)0)

#include "drivers/pfdi/pfdi_module.c"
#include "soc/arm/fvp_aemv8r/aarch64/soc.c"
#include "drivers/pfdi_agent/pfdi_agent.c"

/* Keep the reference stub's normal statistics. Inject only at the test library. */
#define pfdi_lib_run healthy_run
#include "lib/pfdi/pfdi_weak_cpu_tests.c"
#undef pfdi_lib_run

static int fault;
static bool reject;
static unsigned char *ram;
static struct pfdi_agent_data data;
static unsigned requests[CONFIG_MP_MAX_NUM_CPUS];

pfdi_status_t pfdi_lib_run(const pfdi_run_configs_t *cfg, const pfdi_run_params_t *params,
			   pfdi_run_stats_t *stats)
{
	assert(cfg->failsafe_mode == PFDI_FAILSAFE_RETURN);
	assert(cfg->exec_mode == (requests[cpu.id] == 1 ? PFDI_MODE_OOR : PFDI_MODE_OLT));
	assert(healthy_run(cfg, params, stats) == PFDI_SUCCESS);
	assert(stats->scheduled == 100);
	if (cfg->exec_mode == PFDI_MODE_OOR && (int)cpu.id == fault) {
		stats->success--;
		stats->failed = true;
		stats->f_blk_id = 11;
		stats->f_part_id = 9;
		return PFDI_FAULT_FOUND;
	}
	return PFDI_SUCCESS;
}

/* Check the CL0-facing layout independently of the driver's packing macros. */
_Static_assert(offsetof(struct scmi_shmem, msg_header) == 24, "SCMI header offset");
_Static_assert(offsetof(struct scmi_shmem, payload) == 28, "SCMI payload offset");

static struct scmi_shmem *channel(unsigned core)
{
	return (struct scmi_shmem *)(ram + core * 40);
}

static int mbox_send(const struct device *dev, uint32_t id, const struct mbox_msg *msg)
{
	assert(dev == &mhu && msg->size == 0);
	assert(id >= 64 && id <= 160 && id % 32 == 0);
	unsigned core = (id - 64) / 32;
	struct scmi_shmem *s = channel(core);
	unsigned step = requests[core]++;
	bool failed = step == 1 && (int)core == fault;

	assert(s->t_hdr.channel_status == 0 && s->t_hdr.flags == 0);
	assert(step < 3);
	if (step == 0) {
		assert(s->msg_header == (0x90U << 10)); /* PROTOCOL_VERSION */
		assert(s->t_hdr.message_length == 4);
		s->t_hdr.message_length = 12;
		s->payload[1] = 0x00020000;
	} else {
		assert(core == cpu.id);
		assert(data.channel_lock[core].locked == (step == 2));
		assert(s->msg_header == ((0x90U << 10) | (step == 1 ? 3U : 4U)));
		assert(s->t_hdr.message_length == 8);
		assert((int32_t)s->payload[0] == (failed ? -3 : 0));
	}
	s->payload[0] = failed && reject ? -1 : 0;
	s->t_hdr.channel_status = 1;
	return 0;
}

int main(int argc, char **argv)
{
	const struct device provider = { .api = &pfdi_api };
	struct mbox_dt_spec mboxes[CONFIG_MP_MAX_NUM_CPUS];
	pfdi_oor_result_t result;

	assert(argc == 6 || argc == 7);
	fault = atoi(argv[5]);
	reject = argc == 7;
	ram = calloc(ARRAY_SIZE(mboxes), 40);
	assert(ram);
	for (unsigned i = 0; i < ARRAY_SIZE(mboxes); i++) {
		mboxes[i] = (struct mbox_dt_spec){ &mhu, atoi(argv[1 + i]) };
		channel(i)->t_hdr.channel_status = 1;
	}
	const struct pfdi_agent_config cfg = { mboxes, ARRAY_SIZE(mboxes), (uintptr_t)ram };
	agent.config = &cfg;
	agent.data = &data;
	soc_per_core_init_hook(); /* CPU0 defers OoR until POST_KERNEL. */
	assert(pfdi_result(&result) == PFDI_NOT_RUN);
	assert(pfdi_agent_init(&agent) == 0);
	assert(pfdi_dev_init(&provider) == 0);
	for (cpu.id = 1; cpu.id < ARRAY_SIZE(mboxes); cpu.id++) {
		assert(pfdi_result(&result) == PFDI_NOT_RUN);
		soc_per_core_init_hook();
	}

	for (cpu.id = 0; cpu.id < ARRAY_SIZE(mboxes); cpu.id++) {
		const pfdi_run_params_t all = { -1, -1, -1 };
		pfdi_run_stats_t stats;
		bool failed = (int)cpu.id == fault;

		assert(requests[cpu.id] == 2);
		assert(pfdi_run(NULL, &all, &stats) == PFDI_SUCCESS);
		assert(requests[cpu.id] == 3 && !data.channel_lock[cpu.id].locked);
		assert(pfdi_result(&result) == PFDI_SUCCESS);
		assert(result.status == (failed ? PFDI_FAULT_FOUND : PFDI_SUCCESS));
		assert(result.stat.failed == failed && result.stat.success == (failed ? 99 : 100));
		if (failed)
			assert(result.stat.f_blk_id == 11 && result.stat.f_part_id == 9);
	}
	free(ram);
	return 0;
}
