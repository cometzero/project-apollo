/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <stdio.h>
#include <zephyr/arch/arm64/hypercall.h>
#include <zephyr/sys/printk.h>
#include "store.h"

struct apollo_platform apollo_platform;
uint32_t apollo_binding_generation = 1;
static int node(const char *path, const char *value, domid_t owner, domid_t r1, domid_t r2)
{
	int rc = apollo_xs_local(path, value, owner, r1);
	return rc || r2 == DOMID_INVALID ? rc : apollo_xs_allow_read(path, r2);
}

static int relative(domid_t dom, const char *suffix, const char *value,
		    domid_t owner, domid_t r1, domid_t r2)
{
	char path[XS_PATH_SIZE];
	int len = snprintf(path, sizeof(path), "/local/domain/%u%s%s",
			   dom, *suffix ? "/" : "", suffix);
	return len < 0 || len >= sizeof(path) ? -E2BIG : node(path, value, owner, r1, r2);
}

static int seed_domain(const struct apollo_platform *p, const struct apollo_guest *guest,
		       const char *name, domid_t other)
{
	domid_t self = p->self, id = guest->id;
	char number[12];
	const char *roots[] = {"device", "backend", "control", "data", "feature"};
	int rc;

	snprintf(number, sizeof(number), "%u", id);
	rc = relative(id, "", "", self, id, other);
	if (rc == 0) {
		rc = relative(id, "domid", number, self, id, other);
	}
	if (rc == 0) {
		rc = relative(id, "name", name, self, id, other);
	}
	for (size_t i = 0; !rc && i < ARRAY_SIZE(roots); i++) {
		rc = relative(id, roots[i], "", id, other, DOMID_INVALID);
	}
	if (!rc) {
		rc = relative(id, "control/shutdown", "", id, DOMID_INVALID, DOMID_INVALID);
	}
	if (!rc) {
		rc = relative(id, "data/apollo", "", id, DOMID_INVALID, DOMID_INVALID);
	}
	if (!rc) {
		rc = relative(id, "data/apollo/ready", "", id, other, DOMID_INVALID);
	}
	if (!rc && id == p->domd.id) {
		rc = relative(id, "data/apollo/heartbeat", "", id, DOMID_INVALID, DOMID_INVALID);
	}
	return rc;
}

static int seed_pair(const struct apollo_platform *p, unsigned dev)
{
	domid_t self = p->self, d = p->domd.id, u = p->domu.id;
	char prefix[XS_PATH_SIZE], fe[XS_PATH_SIZE], be[XS_PATH_SIZE], child[XS_PATH_SIZE];
	char ds[8], us[8];
	int rc;

	snprintf(prefix, sizeof(prefix), "/local/domain/%u/backend/virtio/%u", d, u);
	snprintf(fe, sizeof(fe), "/local/domain/%u/device/virtio/%u", u, dev);
	snprintf(be, sizeof(be), "/local/domain/%u/backend/virtio/%u/%u", d, u, dev);
	snprintf(ds, sizeof(ds), "%u", d);
	snprintf(us, sizeof(us), "%u", u);
	rc = node(prefix, "", self, d, u);
	if (!rc) {
		rc = node(fe, "", self, u, d);
	}
	if (!rc) {
		rc = node(be, "", self, d, u);
	}
	struct {
		const char *base, *name, *value;
		domid_t owner, reader, reader2;
	} keys[] = {
		{fe, "backend", be, self, u, d}, {fe, "backend-id", ds, self, u, d},
		{fe, "state", "1", u, d, DOMID_INVALID},
		{fe, "quiesced", "", u, d, DOMID_INVALID},
		{be, "frontend", fe, self, d, u}, {be, "frontend-id", us, self, d, u},
		{be, "state", "1", d, u, DOMID_INVALID},
	};
	for (size_t i = 0; !rc && i < ARRAY_SIZE(keys); i++) {
		int len = snprintf(child, sizeof(child), "%s/%s", keys[i].base, keys[i].name);
		rc = len >= sizeof(child) ? -E2BIG : node(child, keys[i].value, keys[i].owner,
							  keys[i].reader, keys[i].reader2);
	}
	return rc;
}

int apollo_xs_seed(const struct apollo_platform *p, uint64_t generation, unsigned fresh)
{
	domid_t self = p->self, d = p->domd.id, u = p->domu.id;
	char gen[24], target[8];
	int rc;

	bool have_driver = p->domd.unique != 0, rt = p->domu.unique != 0;
	if ((!have_driver && !rt) || (have_driver && self == d) || (rt && self == u) ||
	    (have_driver && rt && d == u)) {
		return -ENODEV;
	}
	d = have_driver ? d : DOMID_INVALID;
	u = rt ? u : DOMID_INVALID;
	gen[0] = target[0] = 0;
	if (generation) {
		snprintf(gen, sizeof(gen), "%llu", (unsigned long long)generation);
		snprintf(target, sizeof(target), "%u", u);
	}
	rc = node("/local", "", self, d, u);
	if (!rc) {
		rc = node("/local/domain", "", self, d, u);
	}
	if (!rc && have_driver && (fresh & 1)) {
		rc = seed_domain(p, &p->domd, "apollo-domd", u);
	}
	if (!rc && rt && (fresh & 2)) {
		rc = seed_domain(p, &p->domu, "apollo-domu", d);
	}
	if (rc || !have_driver || !rt) {
		return rc;
	}
	/* A surviving peer keeps its data and its outstanding store connection. */
	const char *shared[] = {"", "domid", "name", "device", "backend", "data/apollo/ready"};
	for (unsigned slot = 0; slot < 2 && !rc; slot++) {
		if (fresh & BIT(slot)) {
			continue;
		}
		for (size_t i = 0; i < ARRAY_SIZE(shared) && !rc; i++) {
			char path[XS_PATH_SIZE];
			snprintf(path, sizeof(path), "/local/domain/%u%s%s", slot ? u : d,
				 *shared[i] ? "/" : "", shared[i]);
			rc = apollo_xs_allow_read(path, slot ? d : u);
		}
	}
	if (!rc) {
		rc = relative(u, "device/virtio", "", self, u, d);
	}
	if (!rc) {
		rc = relative(d, "backend/virtio", "", self, d, u);
	}
	/* QEMU xenpvh publishes device-model state relative to DomD's XS home. */
	if (!rc) {
		rc = relative(d, "device-model", "", self, d, DOMID_INVALID);
	}
	char model[48];
	snprintf(model, sizeof(model), "device-model/%u", u);
	if (!rc) {
		rc = relative(d, model, "", self, d, DOMID_INVALID);
	}
	snprintf(model, sizeof(model), "device-model/%u/state", u);
	if (!rc) {
		rc = relative(d, model, "", d, DOMID_INVALID, DOMID_INVALID);
	}
	snprintf(model, sizeof(model), "device-model/%u/backends", u);
	if (!rc) {
		rc = relative(d, model, "", d, DOMID_INVALID, DOMID_INVALID);
	}
	for (unsigned int i = 0; !rc && i < 2; ++i) {
		rc = seed_pair(p, i);
	}
	struct {
		const char *key, *value;
		domid_t owner, reader, reader2;
	} driver[] = {
		{"apollo", "", self, d, u}, {"apollo/virtio", "", self, d, u},
		{"apollo/virtio/frontend-id", target, self, d, u},
		{"apollo/virtio/generation", gen, self, d, u},
		{"apollo/virtio/ready", "", d, u, DOMID_INVALID},
		{"apollo/virtio/quiesce", "", self, d, u},
		{"apollo/virtio/quiesced", "", d, u, DOMID_INVALID},
	};
	for (size_t i = 0; !rc && i < ARRAY_SIZE(driver); i++) {
		rc = relative(d, driver[i].key, driver[i].value,
			      driver[i].owner, driver[i].reader, driver[i].reader2);
	}
	return rc;
}

int apollo_xs_start(void)
{
	struct apollo_platform *p = &apollo_platform;
	if (!p->domu.unique || !p->domd.unique) {
		return -ENODEV;
	}
	apollo_xs_init(p->self);
	int bound = apollo_bind_device_model(p);
	printk("APOLLO_DOMC device_model domd=%u domu=%u generation=%u rc=%d\n",
	       p->domd.id, p->domu.id, apollo_binding_generation, bound);
	int rc = apollo_xs_seed(p, bound == 0 ? apollo_binding_generation : 0, 3);
	if (!rc) {
		rc = apollo_xs_attach(0, &p->domd);
	}
	if (!rc) {
		rc = apollo_xs_attach(1, &p->domu);
		if (rc) {
			apollo_xs_detach(0);
		}
	}
	return rc;
}
