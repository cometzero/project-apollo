/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <public/errno.h>
#include <stdio.h>
#include <string.h>
#include <zephyr/arch/arm64/hypercall.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>
#include "guest.h"

enum phase { IDLE, QUIESCE, SHUTDOWN, DESTROY, DRAIN, BUILD, ROUTE, ROLLBACK, BACKEND, GUEST_READY, BLOCKED };
static const char *const phase_name[] = {"idle", "quiesce", "shutdown", "destroy", "drain", "build", "uart-route", "rollback",
					"backend", "guest-ready", "blocked"};
static const char *const names[] = {"domd", "domu"};
static uint32_t pools[GUEST_ROLES];
static bool known[GUEST_ROLES];
static bool console_created[GUEST_ROLES];
static enum phase phase;
static uint64_t fenced_unique;
static int64_t monitor_at;
static struct {
	enum guest_role role;
	bool restart, timeout_logged, lost, published;
	uint32_t uart_irq, generation;
	uint64_t original;
	int64_t deadline, check;
} job;

static struct apollo_guest *peer(enum guest_role role)
{
	return role == DRIVER ? &apollo_platform.domd : &apollo_platform.domu;
}
static int get(enum guest_role role, const char *key, char *out, size_t n)
{
	char path[XS_PATH_SIZE];
	snprintf(path, sizeof(path), "/local/domain/%u/%s", peer(role)->id, key);
	return apollo_xs_read(path, out, n);
}
static int put(enum guest_role role, const char *key, const char *s)
{
	char path[XS_PATH_SIZE];
	snprintf(path, sizeof(path), "/local/domain/%u/%s", peer(role)->id, key);
	return apollo_xs_update(path, s);
}
static void step(enum phase next, unsigned int seconds)
{
	phase = next;
	job.deadline = k_uptime_get() + seconds * 1000LL;
	job.check = 0;
	job.timeout_logged = false;
}
static void block(const char *why, int rc)
{
	printk("APOLLO_DOMC lifecycle blocked role=%s phase=%s reason=%s rc=%d original=%llu\n",
	       names[job.role], phase_name[phase], why, rc, (unsigned long long)job.original);
	step(BLOCKED, 0);
}
static int token(const char *s, uint64_t *value)
{
	uint64_t v = 0;
	if (!s || !*s) {
		return -EINVAL;
	}
	for (; *s; s++) {
		if (*s < '0' || *s > '9' || v > (UINT64_MAX - (unsigned)(*s - '0')) / 10) {
			return -EINVAL;
		}
		v = 10 * v + (*s - '0');
	}
	*value = v;
	return v ? 0 : -EINVAL;
}
static bool generation(char gen[16])
{
	return peer(DRIVER)->unique && peer(REALTIME)->unique &&
	       !get(DRIVER, "apollo/virtio/generation", gen, 16) && gen[0];
}
static bool equal(enum guest_role role, const char *key, const char *expected)
{
	char s[32];
	return !get(role, key, s, sizeof(s)) && !strcmp(s, expected);
}
/* A shutdown Xen domain cannot service MMIO. State 6 lets the frontend
 * retire its grants without touching that absent device model. Peer ACKs
 * always originate in that peer's ring. */
static int fence_driver(void)
{
	struct apollo_guest *d = peer(DRIVER);
	char gen[16], suffix[64];
	if (fenced_unique == d->unique) {
		return 0;
	}
	if (generation(gen)) {
		int rc = put(DRIVER, "apollo/virtio/ready", "");
		for (unsigned i = 0; i < 2 && !rc; i++) {
			snprintf(suffix, sizeof(suffix), "backend/virtio/%u/%u/state",
				 peer(REALTIME)->id, i);
			rc = put(DRIVER, suffix, "6");
		}
		if (!rc) {
			rc = put(DRIVER, "apollo/virtio/quiesce", gen);
		}
		if (rc) {
			return rc;
		}
	}
	fenced_unique = d->unique;
	printk("APOLLO_DOMC backend_loss domid=%u unique=%llu action=withdraw\n",
	       d->id, (unsigned long long)d->unique);
	return 0;
}
static void monitor_driver(int64_t now)
{
	struct apollo_guest *d = peer(DRIVER);
	if (!d->unique || d->unique == fenced_unique || now < monitor_at || phase != IDLE) {
		return;
	}
	monitor_at = now + 250;
	uint16_t state;
	if (!guest_state(d, &state) && (state & XEN_DOMCTL_GETDOMSTATE_STATE_SHUTDOWN)) {
		fence_driver();
	}
}
static int shutdown_request(void)
{
	int rc = put(job.role, "control/shutdown", job.restart ? "reboot" : "poweroff");
	if (!rc) {
		step(SHUTDOWN, 30);
		printk("APOLLO_DOMC shutdown_requested role=%s domid=%u unique=%llu reason=%s\n",
		       names[job.role], peer(job.role)->id, (unsigned long long)job.original,
		       job.restart ? "reboot" : "poweroff");
	}
	return rc;
}
static void forget_binding(void)
{
	char path[XS_PATH_SIZE];
	if (peer(DRIVER)->unique && peer(REALTIME)->unique) {
		snprintf(path, sizeof(path), "/local/domain/%u/device-model/%u", peer(DRIVER)->id, peer(REALTIME)->id);
		apollo_xs_erase(path);
		snprintf(path, sizeof(path), "/local/domain/%u/backend/virtio/%u", peer(DRIVER)->id, peer(REALTIME)->id);
		apollo_xs_erase(path);
		snprintf(path, sizeof(path), "/local/domain/%u/device/virtio", peer(REALTIME)->id);
		apollo_xs_erase(path);
		snprintf(path, sizeof(path), "/local/domain/%u/apollo/virtio", peer(DRIVER)->id);
		apollo_xs_erase(path);
	}
}
static int prepare_stop(void)
{
	char gen[16];
	if (!generation(gen)) {
		return shutdown_request();
	}
	int rc = put(DRIVER, "apollo/virtio/quiesce", gen);
	if (!rc) {
		step(QUIESCE, 30);
		printk("APOLLO_DOMC quiesce_requested generation=%s role=%s unique=%llu\n",
		       gen, names[job.role], (unsigned long long)job.original);
	}
	return rc;
}
static int release_shutdown_guest(struct apollo_guest *g)
{
	struct xen_domctl info = guest_op(g->id, XEN_DOMCTL_getdomaininfo);
	int rc = HYPERVISOR_domctl(&info);
	if (rc) {
		return rc;
	}
	unsigned reason = (info.u.getdomaininfo.flags >> XEN_DOMINF_shutdownshift) &
			  XEN_DOMINF_shutdownmask;
	printk("APOLLO_DOMC shutdown_observed role=%s domid=%u unique=%llu reason=%u\n",
	       names[job.role], g->id, (unsigned long long)g->unique, reason);
	/* On Arm release_guest_irq requires a dying domain. Xen destroys
	 * the old p2m and VGIC routing as part of domain destruction. */
	rc = apollo_xs_detach(job.role);
	if (!rc && console_created[job.role]) {
		rc = guest_console_detach(job.role);
		if (!rc) {
			console_created[job.role] = false;
		}
	}
	if (rc) {
		return rc;
	}
	struct xen_domctl op = guest_op(g->id, XEN_DOMCTL_destroydomain);
	rc = HYPERVISOR_domctl(&op);
	if (!rc || rc == -ESRCH) {
		step(DESTROY, 30);
		return 0;
	}
	return rc;
}
static void stopped(struct apollo_guest *g)
{
	forget_binding();
	apollo_xs_forget(g->id);
	printk("APOLLO_DOMC stopped role=%s domid=%u unique=%llu\n",
	       names[job.role], g->id, (unsigned long long)g->unique);
	*g = (struct apollo_guest){.id = DOMID_INVALID, .cpupool = pools[job.role]};
	step(job.restart ? BUILD : IDLE, 0);
}
static int recover_driver(uint64_t expected)
{
	struct apollo_guest *d = peer(DRIVER);
	uint16_t state;
	if (!known[DRIVER] || !apollo_recovery_get(DOMD_IMAGE) || expected != d->unique) {
		return -EACCES;
	}
	int rc = guest_state(d, &state);
	if (rc || !(state & XEN_DOMCTL_GETDOMSTATE_STATE_SHUTDOWN)) {
		return rc ? rc : -EBUSY;
	}
	if (phase != IDLE && !(job.role == DRIVER &&
	    (phase == QUIESCE || phase == SHUTDOWN))) {
		return -EBUSY;
	}
	job.role = DRIVER;
	job.restart = true;
	job.lost = true;
	job.original = expected;
	char gen[16];
	job.published = generation(gen);
	rc = fence_driver();
	if (!rc) {
		/* Xen releases every grant map owned by the old driver here. A frontend
		 * may need that teardown to complete before it can truthfully ACK. */
		rc = release_shutdown_guest(d);
	}
	if (rc) {
		block("release_lost_driver", rc);
	}
	return rc;
}
static int unpause(struct apollo_guest *g)
{
	uint16_t state;
	int rc = guest_state(g, &state);
	if (!rc) {
		struct xen_domctl run = guest_op(g->id, XEN_DOMCTL_unpausedomain);
		rc = HYPERVISOR_domctl(&run);
	}
	if (!rc) {
		step(GUEST_READY, 60);
		printk("APOLLO_DOMC started role=%s domid=%u unique=%llu previous=%llu\n",
		       names[job.role], g->id, (unsigned long long)g->unique,
		       (unsigned long long)job.original);
	}
	return rc;
}
/* No peer can have observed a provisional policy: this single server does
 * not poll rings while publishing a pair or rolling it back. A domain which
 * has already started never enters this path. */
static int rollback(struct apollo_guest *g, bool built, int cause)
{
	printk("APOLLO_DOMC build_rollback role=%s domid=%u cause=%d\n",
	       names[job.role], g->id, cause);
	if (g->id >= DOMID_FIRST_RESERVED) {
		step(IDLE, 0);
		return 0;
	}
	int rc;
	if (built) {
		forget_binding();
		apollo_xs_forget(g->id);
		rc = apollo_xs_detach(job.role);
		if (!rc && console_created[job.role]) {
			rc = guest_console_detach(job.role);
			if (!rc) {
				console_created[job.role] = false;
			}
		}
		if (rc) {
			return rc;
		}
	}
	if (g->unique) {
		uint16_t state;
		rc = guest_state(g, &state);
		if (rc && rc != -ESRCH) {
			return rc;
		}
		if (rc == -ESRCH) {
			*g = (struct apollo_guest){.id = DOMID_INVALID, .cpupool = pools[job.role]};
			step(IDLE, 0);
			return 0;
		}
	}
	struct xen_domctl kill = guest_op(g->id, XEN_DOMCTL_destroydomain);
	rc = HYPERVISOR_domctl(&kill);
	if (!rc || rc == -ESRCH) {
		step(ROLLBACK, 30);
		return 0;
	}
	return rc;
}

static int publish_guest(struct apollo_guest *g)
{
	int rc = apollo_xs_seed(&apollo_platform, job.generation, BIT(job.role));
	if (rc) {
		return rollback(g, true, rc);
	}
	if (job.role == REALTIME && job.generation) {
		step(BACKEND, 60);
		return 0;
	}
	rc = unpause(g);
	return rc ? rollback(g, true, rc) : 0;
}
static int construct(void)
{
	struct apollo_guest *g = peer(job.role);
	*g = (struct apollo_guest){.id = DOMID_INVALID, .cpupool = pools[job.role]};
	job.uart_irq = 0;
	job.generation = 0;
	int rc = guest_build(job.role, pools[job.role], g, &job.uart_irq);
	if (rc) {
		return rollback(g, false, rc);
	}
	rc = apollo_xs_attach(job.role, g);
	if (!rc) {
		console_created[job.role] = true;
		rc = guest_console_attach(job.role, g->id);
	}
	bool paired = peer(DRIVER)->unique && peer(REALTIME)->unique;
	if (!rc && paired) {
		if (apollo_binding_generation == UINT32_MAX) {
			return rollback(g, true, -EOVERFLOW);
		}
		rc = apollo_bind_device_model(&apollo_platform);
		printk("APOLLO_DOMC device_model domd=%u domu=%u generation=%u rc=%d\n",
		       peer(DRIVER)->id, peer(REALTIME)->id, apollo_binding_generation + 1, rc);
		if (!rc) {
			job.generation = ++apollo_binding_generation;
		} else if (rc == -XEN_ENOSYS) {
			rc = 0;
		}
	}
	if (rc) {
		return rollback(g, true, rc);
	}
	if (job.uart_irq) {
		/* Rebinding a device model can drop the final reference to a dead
		 * driver. Its VGIC releases the SPI in Xen's RCU callback. The new
		 * guest remains paused and unpublished until its own bind succeeds. */
		step(ROUTE, 30);
		return 0;
	}
	return publish_guest(g);
}
void lifecycle_poll(void)
{
	int64_t now = k_uptime_get();
	monitor_driver(now);
	if (phase == IDLE || phase == BLOCKED || now < job.check) {
		return;
	}
	job.check = now + 20;
	struct apollo_guest *g = peer(job.role);
	uint16_t state = 0;
	int rc = 0;
	char gen[16];
	switch (phase) {
	case QUIESCE:
		if (generation(gen) && equal(DRIVER, "apollo/virtio/quiesced", gen) &&
		    equal(REALTIME, "device/virtio/0/quiesced", gen) &&
		    equal(REALTIME, "device/virtio/1/quiesced", gen)) {
			printk("APOLLO_DOMC quiesced generation=%s fe=2 be=1\n", gen);
			rc = shutdown_request();
		}
		break;
	case SHUTDOWN:
		rc = guest_state(g, &state);
		if (!rc && (state & XEN_DOMCTL_GETDOMSTATE_STATE_SHUTDOWN)) {
			rc = release_shutdown_guest(g);
		}
		break;
	case DESTROY:
		rc = guest_state(g, &state);
		if (rc == -ESRCH || (!rc && (state & XEN_DOMCTL_GETDOMSTATE_STATE_DEAD))) {
			if (job.lost && job.published) {
				step(DRAIN, 30);
				printk("APOLLO_DOMC driver_destroyed domid=%u unique=%llu waiting=frontend\n",
				       g->id, (unsigned long long)g->unique);
			} else {
				stopped(g);
			}
			rc = 0;
		}
		break;
	case DRAIN:
		if (generation(gen) && equal(REALTIME, "device/virtio/0/quiesced", gen) &&
		    equal(REALTIME, "device/virtio/1/quiesced", gen)) {
			printk("APOLLO_DOMC crash_drained generation=%s fe=2 xen_driver_dead=1\n", gen);
			stopped(g);
		}
		break;
	case BUILD:
		rc = construct();
		break;
	case ROUTE:
		rc = guest_route_uart(g->id, job.uart_irq);
		if (rc == -EBUSY && now < job.deadline) {
			job.check = now + 100;
			rc = 0;
			break;
		}
		printk("APOLLO_DOMC uart_route role=%s domid=%u irq=%u rc=%d\n",
		       names[job.role], g->id, job.uart_irq, rc);
		rc = rc ? rollback(g, true, rc) : publish_guest(g);
		break;
	case ROLLBACK:
		rc = guest_state(g, &state);
		if (rc == -ESRCH || (!rc && (state & XEN_DOMCTL_GETDOMSTATE_STATE_DEAD))) {
			printk("APOLLO_DOMC build_rollback_complete role=%s domid=%u unique=%llu\n",
			       names[job.role], g->id, (unsigned long long)g->unique);
			*g = (struct apollo_guest){.id = DOMID_INVALID, .cpupool = pools[job.role]};
			step(IDLE, 0);
			rc = 0;
		}
		break;
	case BACKEND:
		if (generation(gen) && equal(DRIVER, "apollo/virtio/ready", gen)) {
			rc = unpause(g);
		}
		break;
	case GUEST_READY: {
		char health[96], expected[32];
		int n = snprintf(expected, sizeof(expected), "domid=%u window=", g->id);
		if (!get(job.role, "data/apollo/ready", health, sizeof(health)) &&
		    ((job.role == DRIVER && !strcmp(health, "1")) ||
		     (job.role == REALTIME && !strncmp(health, expected, n)))) {
			printk("APOLLO_DOMC lifecycle completed role=%s domid=%u unique=%llu health=%s\n",
			       names[job.role], g->id, (unsigned long long)g->unique, health);
			step(IDLE, 0);
		}
		break;
	}
	default:
		break;
	}
	if (rc) {
		block("operation", rc);
	} else if (phase != IDLE && phase != BLOCKED && phase != BUILD &&
		   !job.timeout_logged && now >= job.deadline) {
		printk("APOLLO_DOMC lifecycle timeout role=%s phase=%s unique=%llu action=hold\n",
		       names[job.role], phase_name[phase], (unsigned long long)job.original);
		job.timeout_logged = true; /* Late acknowledgements still complete the same job. */
	}
}
void lifecycle_init(void)
{
	for (enum guest_role r = DRIVER; r < GUEST_ROLES; r++) {
		known[r] = peer(r)->unique != 0;
		pools[r] = peer(r)->cpupool;
	}
}
void lifecycle_report(void)
{
	for (enum guest_role r = DRIVER; r < GUEST_ROLES; r++) {
		char health[96] = "";
		struct apollo_guest *g = peer(r);
		uint16_t state = 0;
		int rc = g->unique ? guest_state(g, &state) : -ESRCH;
		if (!rc) {
			get(r, "data/apollo/ready", health, sizeof(health));
		}
		printk("APOLLO_DOMC lifecycle role=%s present=%u id=%u unique=%llu state=0x%x health=%s phase=%s\n",
		       names[r], !rc, g->id, (unsigned long long)g->unique, state, health,
		       r == job.role ? phase_name[phase] : "idle");
	}
}
int lifecycle_command(char *line)
{
	if (!strcmp(line, "platform-reboot")) {
		static const char reboot_key = 'R';
		struct xen_sysctl op = {.cmd = XEN_SYSCTL_debug_keys,
			.interface_version = XEN_SYSCTL_INTERFACE_VERSION, .u.debug_keys.nr_keys = 1};
		set_xen_guest_handle(op.u.debug_keys.keys, &reboot_key);
		printk("APOLLO_DOMC platform_reset reason=operator recovery=%u phase=%s\n",
		       !!apollo_recovery_get(DOMU_IMAGE), phase_name[phase]);
		return apollo_sysctl(&op);
	}
	char *role = strchr(line, ' ');
	if (!role) {
		return -EINVAL;
	}
	*role++ = 0;
	char *identity = strchr(role, ' ');
	if (identity) {
		*identity++ = 0;
	}
	enum guest_role r;
	if (!strcmp(role, "domd")) {
		r = DRIVER;
	} else if (!strcmp(role, "domu")) {
		r = REALTIME;
	} else {
		return -EINVAL;
	}
	if (!strcmp(line, "console")) {
		char *hex = identity ? strchr(identity, ' ') : NULL;
		uint64_t expected = 0;
		uint16_t state;
		struct apollo_guest *g = peer(r);
		int rc = -EINVAL;

		if (hex) {
			*hex++ = 0;
			rc = token(identity, &expected);
			if (!rc) {
				rc = expected == g->unique ? guest_state(g, &state) : -ESTALE;
			}
			if (!rc) {
				rc = guest_console_write(r, g->id, hex);
			}
		}
		printk("APOLLO_DOMC console_input role=%s unique=%llu rc=%d\n",
		       role, (unsigned long long)expected, rc);
		return rc;
	}
	bool start = !strcmp(line, "start"), stop = !strcmp(line, "stop"), reboot = !strcmp(line, "reboot");
	bool recover = !strcmp(line, "recover");
	if ((!start && !stop && !reboot && !recover) || ((reboot || recover) && !identity) ||
	    (recover && r != DRIVER) || (start && identity)) {
		return -EINVAL;
	}
	struct apollo_guest *g = peer(r);
	uint64_t expected = 0;
	if (identity && (token(identity, &expected) || expected != g->unique)) {
		return -ESTALE;
	}
	if (recover) {
		if (job.lost && phase != IDLE && job.original == expected) {
			return 0;
		}
		return recover_driver(expected);
	}
	if (phase != IDLE) {
		return r == job.role && ((reboot && job.restart && expected == job.original) ||
			(stop && !job.restart)) ? 0 : -EBUSY;
	}
	if (!known[r] || !apollo_recovery_get(DOMU_IMAGE)) {
		return -EACCES;
	}
	if ((start && g->unique) || (stop && !g->unique)) {
		printk("APOLLO_DOMC lifecycle already role=%s desired=%s\n", names[r], start ? "running" : "stopped");
		return 0;
	}
	if (reboot && !g->unique) {
		return -ESRCH;
	}
	if (reboot) {
		/* Validate the signed guest layout before disrupting a running VM. */
		struct guest_boot check;
		int rc = guest_prepare(r, &check);
		if (rc) {
			printk("APOLLO_DOMC recovery_preflight role=%s rc=%d\n", names[r], rc);
			return rc;
		}
	}
	job.role = r;
	job.lost = false;
	job.published = false;
	job.restart = reboot || start;
	job.original = g->unique;
	if (start) {
		step(BUILD, 0);
		return 0;
	}
	uint16_t state;
	int rc = guest_state(g, &state);
	if (rc) {
		return rc;
	}
	return prepare_stop();
}
