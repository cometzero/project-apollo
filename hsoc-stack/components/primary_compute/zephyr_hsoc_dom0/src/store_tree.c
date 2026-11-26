/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "store.h"

#define XS_NODES 192
#define XS_PER_PEER_NODES 48
#define XS_VALUE_SIZE 256
#define XS_ACLS 4
#define XS_TRANSACTIONS 4
#define XS_WATCHES 48
#define XS_TOKEN_SIZE 96
#define READ_ACCESS 1
#define WRITE_ACCESS 2

struct acl { uint16_t id; uint8_t bits; };
struct node {
	char path[XS_PATH_SIZE];
	uint8_t value[XS_VALUE_SIZE];
	uint16_t length;
	uint8_t permissions;
	struct acl acl[XS_ACLS];
};
struct tree { struct node nodes[XS_NODES]; };
struct transaction { uint32_t id; domid_t peer; uint64_t base; struct tree view; };
struct watch {
	domid_t peer;
	char path[XS_PATH_SIZE], original[XS_PATH_SIZE], token[XS_TOKEN_SIZE], changed[XS_PATH_SIZE];
	bool pending;
};

static struct tree live;
static struct transaction transactions[XS_TRANSACTIONS];
static struct watch watches[XS_WATCHES];
static domid_t manager;
static uint64_t sequence;
static uint32_t next_tx;
static struct tree before; /* One cooperative server owns every operation. */

static struct node *lookup(struct tree *t, const char *path)
{
	for (size_t i = 0; i < XS_NODES; ++i) {
		if (!strcmp(t->nodes[i].path, path)) {
			return &t->nodes[i];
		}
	}
	return NULL;
}

static int access_to(const struct node *n, domid_t id)
{
	if (id == manager || n->acl[0].id == id) {
		return READ_ACCESS | WRITE_ACCESS;
	}
	for (size_t i = 1; i < n->permissions; ++i) {
		if (n->acl[i].id == id) {
			return n->acl[i].bits;
		}
	}
	return n->acl[0].bits;
}

static bool beneath(const char *child, const char *root)
{
	size_t len = strlen(root);

	return !strcmp(root, "/") || (!strncmp(child, root, len) &&
					    (child[len] == '/' || child[len] == '\0'));
}

static void parent_of(char *p)
{
	char *last = strrchr(p, '/');

	if (last == p) {
		p[1] = '\0';
	} else if (last) {
		*last = '\0';
	}
}

static int path_for(domid_t id, const char *path, char p[XS_PATH_SIZE])
{
	int len;

	if (*path == '/') {
		len = snprintf(p, XS_PATH_SIZE, "%s", path);
	} else {
		len = snprintf(p, XS_PATH_SIZE, "/local/domain/%u%s%s", id, *path ? "/" : "", path);
	}
	if (len < 0 || len >= XS_PATH_SIZE) {
		return -E2BIG;
	}
	if (strstr(p, "//") || strstr(p, "/../") || strstr(p, "/./") ||
	    (len > 1 && (p[len - 1] == '/' || !strcmp(strrchr(p, '/'), "/..") ||
			 !strcmp(strrchr(p, '/'), "/.")))) {
		return -EINVAL;
	}
	return 0;
}

static int insert(struct tree *t, const char *path, domid_t caller, struct node **result)
{
	char parent_path[XS_PATH_SIZE];
	struct node *parent, *n = NULL;
	size_t owned = 0;

	strcpy(parent_path, path);
	parent_of(parent_path);
	parent = lookup(t, parent_path);
	if (!parent) {
		return -ENOENT;
	}
	if (!(access_to(parent, caller) & WRITE_ACCESS)) {
		return -EACCES;
	}
	for (size_t i = 0; i < XS_NODES; ++i) {
		if (!t->nodes[i].path[0] && !n) {
			n = &t->nodes[i];
		} else if (t->nodes[i].path[0] && t->nodes[i].acl[0].id == caller) {
			++owned;
		}
	}
	if (!n || (caller != manager && owned >= XS_PER_PEER_NODES)) {
		return -ENOSPC;
	}
	memset(n, 0, sizeof(*n));
	strcpy(n->path, path);
	n->permissions = parent->permissions;
	memcpy(n->acl, parent->acl, sizeof(n->acl));
	/* Newly created nodes inherit the parent's ACL, including ownership. */
	*result = n;
	return 0;
}

static int write_value(struct tree *t, const char *path, const void *data, size_t len,
		       domid_t caller, bool only_mkdir)
{
	struct node *n = lookup(t, path);
	int rc;

	if (len > XS_VALUE_SIZE) {
		return -E2BIG;
	}
	if (!n) {
		rc = insert(t, path, caller, &n);
		if (rc) {
			return rc;
		}
	} else if (!(access_to(n, caller) & WRITE_ACCESS)) {
		return -EACCES;
	}
	if (!only_mkdir) {
		n->length = len;
		if (len) {
			memcpy(n->value, data, len);
		}
	}
	return 0;
}

static void notify_path(const struct node *visible)
{
	for (size_t i = 0; i < XS_WATCHES; ++i) {
		struct watch *w = &watches[i];
		const char *path = visible->path;

		if (!w->path[0] || !(access_to(visible, w->peer) & READ_ACCESS) ||
		    (!beneath(path, w->path) && !beneath(w->path, path))) {
			continue;
		}
		/* A coalesced parent event tells the watcher to re-read its subtree. */
		const char *changed = (w->pending || !beneath(path, w->path)) ? w->path : path;
		strcpy(w->changed, changed);
		w->pending = true;
	}
}

static void publish_changes(const struct tree *old)
{
	bool changed = false;
	for (size_t i = 0; i < XS_NODES; ++i) {
		const struct node *a = &old->nodes[i], *b = &live.nodes[i];

		if (memcmp(a, b, sizeof(*a))) {
			if (a->path[0]) {
				notify_path(a);
			}
			if (b->path[0] && strcmp(a->path, b->path)) {
				notify_path(b);
			}
			changed = true;
		}
	}
	sequence += changed;
}

void apollo_xs_init(domid_t self)
{
	manager = self;
	live.nodes[0] = (struct node){.path = "/", .permissions = 1, .acl = {{self, 0}}};
}

int apollo_xs_local(const char *path, const char *value, domid_t owner, domid_t reader)
{
	size_t len = strlen(value);
	struct node *n;
	int rc;

	if (strlen(path) >= XS_PATH_SIZE) {
		return -E2BIG;
	}
	rc = write_value(&live, path, value, len, manager, false);
	if (rc != 0) {
		return rc;
	}
	n = lookup(&live, path);
	n->acl[0] = (struct acl){.id = owner};
	n->permissions = 1;
	if (reader != DOMID_INVALID && reader != owner) {
		n->acl[1] = (struct acl){.id = reader, .bits = READ_ACCESS};
		n->permissions = 2;
	}
	sequence++;
	notify_path(n);
	return 0;
}

int apollo_xs_update(const char *path, const char *value)
{
	struct node *n = lookup(&live, path);
	if (!n) {
		return -ENOENT;
	}
	int rc = write_value(&live, path, value, strlen(value), manager, false);
	if (!rc) {
		sequence++;
		notify_path(n);
	}
	return rc;
}

void apollo_xs_erase(const char *prefix)
{
	for (unsigned i = 0; i < XS_NODES; i++) {
		struct node *n = &live.nodes[i];
		if (n->path[0] && beneath(n->path, prefix)) {
			notify_path(n);
			memset(n, 0, sizeof(*n));
			sequence++;
		}
	}
}

void apollo_xs_forget(domid_t id)
{
	char path[XS_PATH_SIZE];
	snprintf(path, sizeof(path), "/local/domain/%u", id);
	apollo_xs_erase(path);
	apollo_xs_reset_peer(id);
	for (unsigned i = 0; i < XS_NODES; i++) {
		struct node *n = &live.nodes[i];
		if (!n->path[0]) {
			continue;
		}
		if (n->acl[0].id == id) {
			notify_path(n);
			memset(n, 0, sizeof(*n));
			sequence++;
			continue;
		}
		for (unsigned j = 1; j < n->permissions; j++) {
			if (n->acl[j].id == id) {
				n->acl[j] = n->acl[--n->permissions];
				sequence++;
				break;
			}
		}
	}
}

int apollo_xs_read(const char *path, char *result, size_t capacity)
{
	const struct node *n = lookup(&live, path);

	if (!n) {
		return -ENOENT;
	}
	if (n->length >= capacity) {
		return -E2BIG;
	}
	memcpy(result, n->value, n->length);
	result[n->length] = '\0';
	return 0;
}

static bool numeric(const char *s, uint32_t *out)
{
	uint32_t n = 0;

	if (!*s) {
		return false;
	}
	for (; *s; ++s) {
		if (*s < '0' || *s > '9' || n > (UINT32_MAX - (*s - '0')) / 10) {
			return false;
		}
		n = n * 10 + (*s - '0');
	}
	*out = n;
	return true;
}

static int append(struct store_message *reply, const void *data, size_t len)
{
	if (len > XENSTORE_PAYLOAD_MAX - reply->header.len) {
		return -E2BIG;
	}
	memcpy(reply->data + reply->header.len, data, len);
	reply->header.len += len;
	return 0;
}

static int string_arg(const uint8_t **p, size_t *left, const char **value)
{
	size_t n = strnlen((const char *)*p, *left);

	if (n == *left) {
		return -EINVAL;
	}
	*value = (const char *)*p;
	*p += n + 1;
	*left -= n + 1;
	return 0;
}

static int permissions(struct node *n, domid_t id, const uint8_t *p, size_t left)
{
	static const char chars[] = "nrwb";
	struct acl acl[XS_ACLS];
	size_t count = 0;

	if (n->acl[0].id != id && id != manager) {
		return -EACCES;
	}
	while (left) {
		const char *entry, *mode;
		uint32_t peer;

		if (count == XS_ACLS || string_arg(&p, &left, &entry) || !*entry ||
		    !(mode = strchr(chars, *entry)) || !numeric(entry + 1, &peer) ||
		    peer >= DOMID_FIRST_RESERVED) {
			return -EINVAL;
		}
		acl[count++] = (struct acl){.id = peer, .bits = mode - chars};
	}
	if (!count || (id != manager && acl[0].id != id)) {
		return -EACCES;
	}
	memcpy(n->acl, acl, count * sizeof(*acl));
	n->permissions = count;
	return 0;
}

static int tree_request(struct tree *t, domid_t id, uint32_t type, const uint8_t *p, size_t left,
			struct store_message *reply)
{
	char path[XS_PATH_SIZE], child[XS_PATH_SIZE];
	const char *arg;
	struct node *n;
	int rc;

	if (string_arg(&p, &left, &arg) || (rc = path_for(id, arg, path)) != 0) {
		return -EINVAL;
	}
	n = lookup(t, path);
	if (type == XS_WRITE || type == XS_MKDIR) {
		return write_value(t, path, p, left, id, type == XS_MKDIR);
	}
	if (!n) {
		return -ENOENT;
	}
	if (type == XS_SET_PERMS) {
		return permissions(n, id, p, left);
	}
	if (type == XS_RM) {
		if (!strcmp(path, "/")) {
			return -EACCES;
		}
		for (size_t i = 0; i < XS_NODES; ++i) {
			const struct node *sub = &t->nodes[i];
			if (sub->path[0] && beneath(sub->path, path) &&
			    !(access_to(sub, id) & WRITE_ACCESS)) {
				return -EACCES;
			}
		}
		for (size_t i = 0; i < XS_NODES; ++i) {
			if (t->nodes[i].path[0] && beneath(t->nodes[i].path, path)) {
				memset(&t->nodes[i], 0, sizeof(t->nodes[i]));
			}
		}
		return 0;
	}
	if (!(access_to(n, id) & READ_ACCESS)) {
		return -EACCES;
	}
	switch (type) {
	case XS_READ:
		return append(reply, n->value, n->length);
	case XS_DIRECTORY:
		for (size_t i = 0; i < XS_NODES; ++i) {
			const char *name = t->nodes[i].path;
			if (!*name || !strcmp(name, "/")) {
				continue;
			}
			strcpy(child, name);
			parent_of(child);
			if (!strcmp(child, path) && (access_to(&t->nodes[i], id) & READ_ACCESS)) {
				const char *base = strrchr(name, '/') + 1;
				rc = append(reply, base, strlen(base) + 1);
				if (rc) {
					return rc;
				}
			}
		}
		return 0;
	case XS_GET_PERMS:
		for (size_t i = 0; i < n->permissions; ++i) {
			char perm[12];
			int len = snprintf(perm, sizeof(perm), "%c%u", "nrwb"[n->acl[i].bits],
					   n->acl[i].id);
			rc = append(reply, perm, len + 1);
			if (rc) {
				return rc;
			}
		}
		return 0;
	default:
		return -ENOSYS;
	}
}

static int watch_request(domid_t id, uint32_t type, const uint8_t *p, size_t left)
{
	const char *arg, *token;
	char path[XS_PATH_SIZE], ancestor[XS_PATH_SIZE];
	struct watch *empty = NULL;
	struct node *n;
	unsigned occupied = 0;

	if (string_arg(&p, &left, &arg) || string_arg(&p, &left, &token) || left ||
	    strlen(token) >= XS_TOKEN_SIZE || path_for(id, arg, path)) {
		return -EINVAL;
	}
	strcpy(ancestor, path);
	while (!(n = lookup(&live, ancestor)) && strcmp(ancestor, "/")) {
		parent_of(ancestor);
	}
	if (!n || !(access_to(n, id) & READ_ACCESS)) {
		return -EACCES;
	}
	for (size_t i = 0; i < XS_WATCHES; ++i) {
		struct watch *w = &watches[i];

		if (!w->path[0]) {
			if (!empty) {
				empty = w;
			}
		} else if (w->peer == id) {
			occupied++;
			if (!strcmp(w->path, path) && !strcmp(w->token, token)) {
				if (type == XS_UNWATCH) {
					memset(w, 0, sizeof(*w));
					return 0;
				}
				return -EEXIST;
			}
		}
	}
	if (type == XS_UNWATCH) {
		return -ENOENT;
	}
	if (!empty || occupied >= XS_WATCHES / XS_PEERS) {
		return -ENOSPC;
	}
	empty->peer = id;
	strcpy(empty->path, path);
	strcpy(empty->original, arg);
	strcpy(empty->token, token);
	strcpy(empty->changed, path);
	empty->pending = true;
	return 0;
}

bool apollo_xs_watch_event(domid_t id, struct store_message *reply)
{
	for (size_t i = 0; i < XS_WATCHES; ++i) {
		struct watch *w = &watches[i];
		if (w->pending && w->peer == id) {
			char reported[XS_PATH_SIZE];
			reply->header = (struct xsd_sockmsg){.type = XS_WATCH_EVENT};
			const char *suffix = w->changed + strlen(w->path);
			int len = snprintf(reported, sizeof(reported), "%s%s", w->original, suffix);
			if (len < 0 || len >= sizeof(reported)) {
				strcpy(reported, w->original);
			}
			append(reply, reported, strlen(reported) + 1);
			append(reply, w->token, strlen(w->token) + 1);
			w->pending = false;
			return true;
		}
	}
	return false;
}

void apollo_xs_reset_peer(domid_t id)
{
	for (size_t i = 0; i < XS_TRANSACTIONS; ++i) {
		if (transactions[i].id && transactions[i].peer == id) {
			transactions[i].id = 0;
		}
	}
	for (size_t i = 0; i < XS_WATCHES; ++i) {
		if (watches[i].peer == id) {
			memset(&watches[i], 0, sizeof(watches[i]));
		}
	}
}

static int dispatch(domid_t id, const struct store_message *req, struct store_message *reply)
{
	const uint8_t *arg = req->data;
	size_t left = req->header.len;
	uint32_t type = req->header.type, tx = req->header.tx_id;
	struct transaction *current = NULL, *available = NULL;
	unsigned int occupied = 0;
	char tmp[XS_PATH_SIZE];
	const char *str;
	int rc;

	for (size_t i = 0; i < XS_TRANSACTIONS; ++i) {
		struct transaction *t = &transactions[i];
		if (!t->id) {
			available = t;
		} else if (t->peer == id) {
			occupied++;
			if (t->id == tx) {
				current = t;
			}
		}
	}
	if (tx && !current) {
		return -ENOENT;
	}
	if (type == XS_TRANSACTION_START) {
		if (tx || !available || occupied >= XS_TRANSACTIONS / XS_PEERS) {
			return -ENOSPC;
		}
		if (++next_tx == 0) {
			++next_tx;
		}
		available->id = next_tx;
		available->base = sequence;
		available->peer = id;
		available->view = live;
		int n = snprintf(tmp, sizeof(tmp), "%u", next_tx);
		return append(reply, tmp, n + 1);
	}
	if (type == XS_TRANSACTION_END) {
		if (!current || left != 2 || arg[1] || (*arg != 'T' && *arg != 'F')) {
			return -EINVAL;
		}
		current->id = 0;
		if (*arg == 'T') {
			if (current->base != sequence) {
				return -EAGAIN;
			}
			before = live;
			live = current->view;
			publish_changes(&before);
		}
		return 0;
	}
	if (type == XS_GET_DOMAIN_PATH || type == XS_IS_DOMAIN_INTRODUCED) {
		uint32_t target;
		if (string_arg(&arg, &left, &str) || left || !numeric(str, &target) ||
		    target >= DOMID_FIRST_RESERVED) {
			return -EINVAL;
		}
		int len = snprintf(tmp, sizeof(tmp), "/local/domain/%u", target);
		struct tree *tree = current ? &current->view : &live;
		if (type == XS_IS_DOMAIN_INTRODUCED) {
			return append(reply, lookup(tree, tmp) ? "T" : "F", 2);
		}
		if (!lookup(tree, tmp)) {
			return -ENOENT;
		}
		return append(reply, tmp, len + 1);
	}
	if (type == XS_WATCH || type == XS_UNWATCH) {
		return tx ? -EINVAL : watch_request(id, type, arg, left);
	}
	if (type == XS_RESET_WATCHES) {
		if (tx) {
			return -EINVAL;
		}
		apollo_xs_reset_peer(id);
		return 0;
	}
	bool writes = type == XS_MKDIR || type == XS_WRITE || type == XS_RM || type == XS_SET_PERMS;
	if (!current && writes) {
		before = live;
	}
	rc = tree_request(current ? &current->view : &live, id, type, arg, left, reply);
	if (!current && writes && rc == 0) {
		publish_changes(&before);
	}
	return rc;
}

void apollo_xs_request(domid_t id, const struct store_message *req, struct store_message *reply)
{
	reply->header = (struct xsd_sockmsg){.type = req->header.type,
			.req_id = req->header.req_id, .tx_id = req->header.tx_id};
	int rc = dispatch(id, req, reply);
	if (rc) {
		const char *error = "EINVAL";
		for (size_t i = 0; i < ARRAY_SIZE(xsd_errors); ++i) {
			if (xsd_errors[i].errnum == -rc) {
				error = xsd_errors[i].errstring;
				break;
			}
		}
		reply->header.type = XS_ERROR;
		reply->header.len = 0;
		append(reply, error, strlen(error) + 1);
	}
}

int apollo_xs_allow_read(const char *path, domid_t id)
{
	struct node *n = lookup(&live, path);

	if (!n || n->permissions >= XS_ACLS) {
		return -ENOSPC;
	}
	if (access_to(n, id) & READ_ACCESS) {
		return 0;
	}
	n->acl[n->permissions++] = (struct acl){.id = id, .bits = READ_ACCESS};
	sequence++;
	return 0;
}
