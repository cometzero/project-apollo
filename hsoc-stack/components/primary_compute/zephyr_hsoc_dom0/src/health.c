/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <zephyr/sys/printk.h>
#include "guest.h"

/* The RT window and DomD supervisor normally advance every two seconds. */
#define PROGRESS_DEADLINE_MS 15000

static struct health {
	uint64_t unique;
	uint64_t last_value;
	int64_t advanced_ms;
	bool sampled, warned;
} samples[GUEST_ROLES];

static bool decimal(const char **cursor, uint64_t *value)
{
	const char *s = *cursor;
	uint64_t n = 0;

	if (*s < '0' || *s > '9') {
		return false;
	}
	do {
		unsigned digit = *s++ - '0';
		if (n > (UINT64_MAX - digit) / 10) {
			return false;
		}
		n = n * 10 + digit;
	} while (*s >= '0' && *s <= '9');
	*cursor = s;
	*value = n;
	return true;
}
static bool sample(enum guest_role role, domid_t id, uint64_t *counter)
{
	char path[XS_PATH_SIZE], text[128];
	const char *p = text;
	snprintf(path, sizeof(path), "/local/domain/%u/data/apollo/%s", id,
		 role == DRIVER ? "heartbeat" : "ready");
	if (apollo_xs_read(path, text, sizeof(text))) {
		return false;
	}
	if (role == DRIVER) {
		return decimal(&p, counter) && *p == 0;
	}
	uint64_t reported_id;
	const char id_prefix[] = "domid=", window_prefix[] = " window=";
	if (strncmp(p, id_prefix, sizeof(id_prefix) - 1)) {
		return false;
	}
	p += sizeof(id_prefix) - 1;
	if (!decimal(&p, &reported_id) || reported_id != id ||
	    strncmp(p, window_prefix, sizeof(window_prefix) - 1)) {
		return false;
	}
	p += sizeof(window_prefix) - 1;
	return decimal(&p, counter) && *counter && (*p == 0 || *p == ' ');
}

void guest_health_poll(int64_t now)
{
	for (enum guest_role role = DRIVER; role < GUEST_ROLES; role++) {
		const char *name = role == DRIVER ? "domd" : "domu";
		const struct apollo_guest *g = role == DRIVER ? &apollo_platform.domd : &apollo_platform.domu;
		struct health *h = &samples[role];
		if (!g->unique) {
			*h = (struct health){0};
			continue;
		}
		if (g->unique != h->unique) {
			*h = (struct health){.unique = g->unique, .advanced_ms = now};
		}
		uint16_t state = 0;
		int rc = guest_state(g, &state);
		bool active = !rc && state == XEN_DOMCTL_GETDOMSTATE_STATE_EXIST;
		uint64_t value;
		bool valid = active && sample(role, g->id, &value);
		int64_t age = now - h->advanced_ms;
		if (valid && (!h->sampled || value > h->last_value)) {
			if (h->warned) {
				printk("APOLLO_DOMC %s role=%s domid=%u unique=%llu "
				       "previous_age_ms=%lld progress=%llu\n",
				       h->sampled ? "health_recovered" : "health_started", name, g->id,
				       (unsigned long long)g->unique, (long long)age, (unsigned long long)value);
			}
			h->last_value = value;
			h->advanced_ms = now;
			h->sampled = true;
			h->warned = false;
			age = 0;
		}
		if (active && !h->warned && age >= PROGRESS_DEADLINE_MS) {
			h->warned = true;
			printk("APOLLO_DOMC %s role=%s domid=%u unique=%llu age_ms=%lld "
			       "deadline_ms=%u action=observe\n",
			       h->sampled ? "health_stale" : "health_startup_timeout", name, g->id,
			       (unsigned long long)g->unique, (long long)age, PROGRESS_DEADLINE_MS);
		}
		const char *status = rc ? "unavailable" : !active ? "offline" :
			h->warned ? (h->sampled ? "stale" : "starting-late") : !h->sampled ? "starting" :
			!valid || value < h->last_value ? "invalid" : "ok";
		printk("APOLLO_DOMC health role=%s domid=%u unique=%llu state=0x%x "
		       "progress=%llu age_ms=%lld status=%s\n", name, g->id,
		       (unsigned long long)g->unique, state, (unsigned long long)h->last_value,
		       (long long)age, status);
	}
}
