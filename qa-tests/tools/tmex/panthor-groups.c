// SPDX-License-Identifier: MIT
// Panthor v15 firmware scheduler. Keep 15 groups alive across four CSHWIFs.
// Each submission signals a different system sync word and a DRM fence.
// Build against the matching downstream Panthor UAPI. No libdrm required.
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include "panthor_drm.h"

enum { BO_SIZE = 65536, CODE_VA = 0x1000000, CS_BYTES = 256 };
enum { GROUPS = 15, SLOT_BYTES = 64, MOV48 = 1, ADD32 = 37 };
static int fd;
static uint64_t sync_offset;

static void die(const char *what)
{
    perror(what);
    exit(1);
}

#define DRMCALL(name, arg) do { \
    if (ioctl(fd, DRM_IOCTL_##name, &(arg)) < 0) die(#name); \
} while (0)

static int64_t now_ns(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts)) die("clock_gettime");
    return ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

static void *buffer(uint32_t vm, bool sync)
{
    struct drm_panthor_bo_create bo = {
        .size = BO_SIZE, .exclusive_vm_id = vm,
        .flags = sync ? DRM_PANTHOR_BO_FOR_SYNC_MEM : 0,
    };
    DRMCALL(PANTHOR_BO_CREATE, bo);
    struct drm_panthor_bo_mmap_offset m = { .handle = bo.handle };
    DRMCALL(PANTHOR_BO_MMAP_OFFSET, m);
    void *p = mmap(NULL, bo.size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, m.offset);
    if (p == MAP_FAILED) die("mmap");
    if (sync) {
        // The kernel maps this BO in AS0, CS SYNC_* takes a VM-relative offset.
        sync_offset = bo.sync_offset;
    } else {
        struct drm_panthor_vm_bind_op op = {
            .bo_handle = bo.handle, .va = CODE_VA, .size = bo.size,
            .flags = DRM_PANTHOR_VM_BIND_OP_MAP_NOEXEC,
        };
        struct drm_panthor_vm_bind bind = {
            .vm_id = vm, .ops = DRM_PANTHOR_OBJ_ARRAY(1, &op),
        };
        DRMCALL(PANTHOR_VM_BIND, bind);
    }
    return p;
}

static bool submit(uint32_t group, unsigned index, uint64_t *code)
{
    // Mesa v15.xml. MOVE48 the system offset and value into r0:r1 and r2:r3.
    uint64_t *stream = code + index * CS_BYTES / sizeof(*stream);
    stream[0] = ((uint64_t)MOV48 << 56) | (sync_offset + SLOT_BYTES * (index + 1));
    stream[1] = ((uint64_t)MOV48 << 56) | (2ULL << 48) | 1;
    stream[2] = ((uint64_t)ADD32 << 56) | (2ULL << 32) | 1; // propagate errors
    struct drm_syncobj_create fence = {0};
    DRMCALL(SYNCOBJ_CREATE, fence);
    struct drm_panthor_sync_op signal = {
        .handle = fence.handle, .flags = DRM_PANTHOR_SYNC_OP_SIGNAL,
    };
    struct drm_panthor_queue_submit job = {
        .queue_index = 0, .stream_size = 3 * sizeof(*stream),
        .stream_addr = CODE_VA + index * CS_BYTES,
        .syncs = DRM_PANTHOR_OBJ_ARRAY(1, &signal),
    };
    struct drm_panthor_group_submit args = {
        .group_handle = group, .queue_submits = DRM_PANTHOR_OBJ_ARRAY(1, &job),
    };
    __sync_synchronize();
    DRMCALL(PANTHOR_GROUP_SUBMIT, args);
    struct drm_syncobj_wait wait = {
        .handles = (uintptr_t)&fence.handle, .count_handles = 1,
        .timeout_nsec = now_ns() + 5000000000LL,
    };
    while (ioctl(fd, DRM_IOCTL_SYNCOBJ_WAIT, &wait) < 0) {
        if (errno == ETIME) return false;
        if (errno != EINTR) die("SYNCOBJ_WAIT");
    }
    return true;
}

int main(int argc, char **argv)
{
    setbuf(stdout, NULL);
    fd = open(argc > 1 ? argv[1] : "/dev/dri/renderD128", O_RDWR | O_CLOEXEC);
    if (fd < 0) die("open Panthor render node");
    struct drm_panthor_csif_info info = {0};
    struct drm_panthor_dev_query q = {
        .type = DRM_PANTHOR_DEV_QUERY_CSIF_INFO,
        .size = sizeof(info), .pointer = (uintptr_t)&info,
    };
    DRMCALL(PANTHOR_DEV_QUERY, q);
    printf("Panthor CSG=%u CS/group=%u regs=%u\n",
           info.csg_slot_count, info.cs_slot_count, info.cs_reg_count);
    if (!info.cs_slot_count || info.csg_slot_count < GROUPS) return 77;
    struct drm_panthor_vm_create vm = {0};
    DRMCALL(PANTHOR_VM_CREATE, vm);
    uint64_t *cs = buffer(vm.id, false);
    volatile uint32_t *sync_map = buffer(vm.id, true);
    uint32_t groups[GROUPS];
    for (unsigned i = 0; i < GROUPS; ++i) {
        struct drm_panthor_queue_create queue = { .priority = 1, .ringbuf_size = 65536 };
        struct drm_panthor_group_create gc = {
            .vm_id = vm.id, .priority = PANTHOR_GROUP_PRIORITY_MEDIUM,
            .queues = DRM_PANTHOR_OBJ_ARRAY(1, &queue),
            .compute_core_mask = 0x1010101, .max_compute_cores = 4,
            .fragment_core_mask = 0x1010101, .max_fragment_cores = 4,
            .tiler_core_mask = 1, .max_tiler_cores = 1,
            .flags = DRM_PANTHOR_GROUP_CREATE_USER_TILER_OOM_HANDLER_ENABLED,
        };
        DRMCALL(PANTHOR_GROUP_CREATE, gc);
        groups[i] = gc.group_handle;
        printf("group %u: ", gc.group_handle);
        if (!submit(groups[i], i, cs)) {
            puts("TIMEOUT");
            return 1;
        }
        const unsigned word = SLOT_BYTES * (i + 1) / 4;
        __sync_synchronize();
        if (sync_map[word] != 1 || sync_map[word + 1]) {
            printf("FAIL value=%u error=%u\n", sync_map[word], sync_map[word + 1]);
            return 1;
        }
        puts("PASS");
    }
    for (unsigned i = 0; i < GROUPS; ++i) {
        struct drm_panthor_group_destroy destroy = { .group_handle = groups[i] };
        DRMCALL(PANTHOR_GROUP_DESTROY, destroy);
    }
    close(fd);
    return 0;
}
