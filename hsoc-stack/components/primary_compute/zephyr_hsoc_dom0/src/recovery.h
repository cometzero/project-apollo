/* SPDX-License-Identifier: Apache-2.0 */
#ifndef APOLLO_DOMC_RECOVERY_H
#define APOLLO_DOMC_RECOVERY_H

#include "control.h"
enum apollo_payload { DOMD_IMAGE, DOMD_INITRD, DOMD_FDT, DOMU_IMAGE, DOMU_FDT, PAYLOAD_COUNT };
struct apollo_payload_image { uintptr_t ipa; size_t size; };
int apollo_recovery_verify(const struct apollo_boot_info *boot);
const struct apollo_payload_image *apollo_recovery_get(enum apollo_payload id);
int apollo_payload_read(const struct apollo_payload_image *image, size_t offset,
			void *dest, size_t size);
#endif
