/* SPDX-License-Identifier: MIT */
/* Host substitutes for TF-A platform headers, shared by the BL31 sources. */
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <lib/smccc.h>

typedef uintptr_t u_register_t;
typedef struct plat_psci_ops plat_psci_ops_t;
#define __unused __attribute__((unused))
#define PLATFORM_CORE_COUNT 4
#define PLAT_ARM_CLUSTER_COUNT 1
#define PLAT_MAX_CPUS_PER_CLUSTER 4
#define PLAT_ARM_SCMI_PFDI_MONITOR_CHANNEL_COUNT 16
#define HW_ASSISTED_COHERENCY 1
#define PFDI_VENDOR_ID 0
#define PFDI_LIBRARY_ID 0
#define PFDI_MAJOR_VERSION 0
#define PFDI_MINOR_VERSION 0
#define MPIDR_AFFLVL_MASK 0xff
#define MPIDR_AFFLVL0 0
#define MPIDR_AFF1_SHIFT 8
#define MPIDR_AFF2_SHIFT 16
#define ARM_DRAM1_BASE 0x80000000
#define PSCI_E_SUCCESS 0
#define PSCI_E_INTERN_FAIL (-6)
#define AFF_STATE_ON 0
#define AFF_STATE_OFF 1
#define ERROR(...) fprintf(stderr, __VA_ARGS__)
#define WARN ERROR
#define NOTICE printf
#define INFO printf
#define VERBOSE(...)
#define udelay(us) abort()
#define plat_arm_get_cluster_core_count(mpidr) PLATFORM_CORE_COUNT
#define plat_is_my_cpu_primary() (plat_my_core_pos() == 0)

_Noreturn void panic(void);
unsigned int plat_my_core_pos(void);
int plat_core_pos_by_mpidr(u_register_t mpidr);
int psci_cpu_on(u_register_t mpidr, uintptr_t entry, u_register_t context);
int psci_cpu_off(void);
int psci_affinity_info(u_register_t mpidr, unsigned int level);
