/* SPDX-License-Identifier: Apache-2.0 */
#include <errno.h>
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <tinycrypt/sha256.h>
#include <tinycrypt/ecc_dsa.h>
#include <zephyr/kernel.h>
#include <zephyr/kernel/internal/mm.h>
#include "apollo-recovery-key.h"
#include "recovery.h"

#define MANIFEST_ID PAYLOAD_COUNT
#define SIGNATURE_ID (PAYLOAD_COUNT + 1)
#define NEWC_HEADER 110
#define HASH_WINDOW (64u * 1024u)

static const char *const names[] = {
	"domd.Image", "domd.cpio.gz", "domd.dtb", "domu.bin", "domu.dtb",
	"manifest.sha256", "manifest.sig",
};
static struct apollo_payload_image bundle[ARRAY_SIZE(names)];
static bool verified;

static void map_read(uintptr_t ipa, void *dest, size_t len)
{
	uint8_t *mapped;

	if (len) {
		k_mem_map_phys_bare(&mapped, ipa, len, K_MEM_CACHE_WB);
		memcpy(dest, mapped, len);
		k_mem_unmap_phys_bare(mapped, len);
	}
}

int apollo_payload_read(const struct apollo_payload_image *image, size_t offset,
			void *dest, size_t size)
{
	if (!verified || !image || offset > image->size || size > image->size - offset) {
		return -EINVAL;
	}
	map_read(image->ipa + offset, dest, size);
	return 0;
}

const struct apollo_payload_image *apollo_recovery_get(enum apollo_payload id)
{
	return verified && (unsigned)id < PAYLOAD_COUNT ? &bundle[id] : NULL;
}

static int hex_digit(char c)
{
	if (c >= '0' && c <= '9') {
		return c - '0';
	}
	if (c >= 'A' && c <= 'F') {
		return 10 + c - 'A';
	}
	return c >= 'a' && c <= 'f' ? 10 + c - 'a' : -1;
}

static int newc_number(const char *s, uint32_t *out)
{
	uint32_t n = 0;

	for (size_t i = 0; i < 8; ++i) {
		int v = hex_digit(s[i]);

		if (v < 0) {
			return -EINVAL;
		}
		n = (n << 4) | (uint32_t)v;
	}
	*out = n;
	return 0;
}

static int index_archive(uintptr_t start, uintptr_t end)
{
	uintptr_t pos = start;

	while (end - pos >= NEWC_HEADER) {
		char h[NEWC_HEADER], name[48];
		uint32_t length, size, mode;

		map_read(pos, h, sizeof(h));
		if (memcmp(h, "070701", 6) || newc_number(h + 14, &mode) ||
		    newc_number(h + 54, &size) || newc_number(h + 94, &length)) {
			return -EINVAL;
		}
		pos += NEWC_HEADER;
		if (!length || length > sizeof(name) || length > end - pos) {
			return -EINVAL;
		}
		map_read(pos, name, length);
		if (name[length - 1] != 0 || strnlen(name, length) != length - 1) {
			return -EINVAL;
		}
		pos = start + ROUND_UP(pos - start + length, 4);
		if (pos > end || size > end - pos) {
			return -ERANGE;
		}
		if (!strcmp(name, "TRAILER!!!")) {
			if (size) {
				return -EINVAL;
			}
			for (size_t i = 0; i < ARRAY_SIZE(names); ++i) {
				if (!bundle[i].size) {
					return -ENOENT;
				}
			}
			return 0;
		}
		if ((mode & 0170000) != 0100000 || !size) {
			return -EINVAL;
		}
		size_t i;
		for (i = 0; i < ARRAY_SIZE(names); ++i) {
			if (!strcmp(names[i], name)) {
				break;
			}
		}
		if (i == ARRAY_SIZE(names) || bundle[i].size) {
			return -EINVAL;
		}
		bundle[i] = (struct apollo_payload_image){.ipa = pos, .size = size};
		pos = start + ROUND_UP(pos - start + size, 4);
		if (pos > end) {
			return -ERANGE;
		}
	}
	return -EINVAL;
}

static void hash_image(const struct apollo_payload_image *image, uint8_t hash[32])
{
	struct tc_sha256_state_struct sha;

	tc_sha256_init(&sha);
	for (size_t off = 0; off < image->size;) {
		size_t count = MIN(HASH_WINDOW, image->size - off);
		uint8_t *mapped;

		k_mem_map_phys_bare(&mapped, image->ipa + off, count, K_MEM_CACHE_WB);
		tc_sha256_update(&sha, mapped, count);
		k_mem_unmap_phys_bare(mapped, count);
		off += count;
		k_yield();
	}
	tc_sha256_final(hash, &sha);
}

int apollo_recovery_verify(const struct apollo_boot_info *boot)
{
	static const char magic[] = "APOLLO-XEN-RECOVERY 1\n";
	static const char hex[] = "0123456789abcdef";
	char manifest[512];
	uint8_t hash[32], sig[64];
	size_t cursor = sizeof(magic) - 1;
	int rc;

	verified = false;
	memset(bundle, 0, sizeof(bundle));
	if (!boot->initrd_start) {
		return -ENOENT;
	}
	rc = index_archive(boot->initrd_start, boot->initrd_end);
	if (rc < 0) {
		return rc;
	}
	const size_t len = bundle[MANIFEST_ID].size;
	if (len < cursor || len > sizeof(manifest) || bundle[SIGNATURE_ID].size != sizeof(sig)) {
		return -EINVAL;
	}
	map_read(bundle[MANIFEST_ID].ipa, manifest, len);
	map_read(bundle[SIGNATURE_ID].ipa, sig, sizeof(sig));
	hash_image(&bundle[MANIFEST_ID], hash);
	if (!uECC_verify(apollo_recovery_public_key, hash, sizeof(hash), sig, uECC_secp256r1())) {
		return -EACCES;
	}
	if (memcmp(manifest, magic, cursor)) {
		return -EINVAL;
	}
	for (size_t i = 0; i < PAYLOAD_COUNT; i++) {
		size_t n = strlen(names[i]);

		if (len - cursor < 64 + 2 + n + 1) {
			return -EINVAL;
		}
		hash_image(&bundle[i], hash);
		for (size_t j = 0; j < sizeof(hash); j++) {
			if (manifest[cursor++] != hex[hash[j] >> 4] ||
			    manifest[cursor++] != hex[hash[j] & 15]) {
				return -EBADMSG;
			}
		}
		if (memcmp(manifest + cursor, "  ", 2) ||
		    memcmp(manifest + cursor + 2, names[i], n) || manifest[cursor + 2 + n] != '\n') {
			return -EINVAL;
		}
		cursor += 2 + n + 1;
	}
	verified = cursor == len;
	return verified ? 0 : -EINVAL;
}
