/* SPDX-License-Identifier: Apache-2.0 */
#ifndef APOLLO_DOMC_STORE_H
#define APOLLO_DOMC_STORE_H

#include <stdbool.h>
#include <zephyr/sys/util.h>
#include "control.h"
#include <public/io/xs_wire.h>

#define XS_PEERS 2
#define XS_PATH_SIZE 192
struct apollo_guest {
	domid_t id;
	uint64_t unique;
	uint32_t cpupool;
};
struct apollo_platform {
	domid_t self;
	struct apollo_guest domd;
	struct apollo_guest domu;
};
struct store_message {
	struct xsd_sockmsg header;
	uint8_t data[XENSTORE_PAYLOAD_MAX + 1];
};
extern uint32_t apollo_binding_generation;
int apollo_bind_device_model(const struct apollo_platform *p);
int apollo_xs_start(void);
void apollo_xs_init(domid_t self);
int apollo_xs_attach(unsigned int slot, const struct apollo_guest *guest);
int apollo_xs_detach(unsigned int slot);
void apollo_xs_poll(void);
void apollo_xs_sleep(void);
int apollo_xs_allow_read(const char *path, domid_t id);
int apollo_xs_seed(const struct apollo_platform *p, uint64_t generation, unsigned fresh);
int apollo_xs_local(const char *path, const char *value, domid_t owner, domid_t reader);
void apollo_xs_erase(const char *prefix);
void apollo_xs_forget(domid_t id);
int apollo_xs_update(const char *path, const char *value);
int apollo_xs_read(const char *path, char *result, size_t capacity);
void apollo_xs_reset_peer(domid_t id);
void apollo_xs_request(domid_t id, const struct store_message *request, struct store_message *reply);
bool apollo_xs_watch_event(domid_t id, struct store_message *reply);
extern struct apollo_platform apollo_platform;
#endif
