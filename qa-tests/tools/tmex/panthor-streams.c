// SPDX-License-Identifier: MIT
// Panthor v15 firmware-scheduler, paired command streams.
// Build against the matching downstream Panthor UAPI. No libdrm required.
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include "panthor_drm.h"

enum { BO_SIZE = 65536, CODE_VA = 0x1000000, SHADER_VA = 0x1400000, CS_BYTES = 256 };
enum { MOV48 = 1, ADD32 = 37, WAIT32 = 39, ADD64 = 51, WAIT64 = 53 };
enum { ARMED = 0, GATE = 16, DONE = 32, START = 48, SLOT_BYTES = 64 };
enum { READY_MS = 60000, COMPLETE_MS = 120000 };
static int fd;
static uint32_t group;
static uint64_t *cs;
static uint64_t sync_offset;
static volatile uint32_t *sync_map;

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

static void *buffer(uint32_t vm, unsigned va, unsigned size)
{
    const bool sync = !va;
    struct drm_panthor_bo_create bo = {
        .size = size, .exclusive_vm_id = vm,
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
            .bo_handle = bo.handle, .va = va, .size = bo.size,
            .flags = va == SHADER_VA ? DRM_PANTHOR_VM_BIND_OP_MAP_READONLY :
                                      DRM_PANTHOR_VM_BIND_OP_MAP_NOEXEC,
        };
        struct drm_panthor_vm_bind bind = {
            .vm_id = vm, .ops = DRM_PANTHOR_OBJ_ARRAY(1, &op),
        };
        DRMCALL(PANTHOR_VM_BIND, bind);
    }
    return p;
}

// v15.xml CS MOVE48 to r0:r1 and r2:r3, SYNC_ADD*.system.propagate_err
// or SYNC_WAIT*.gt.reject_err. Values and offsets fit MOVE48.
static uint64_t *emit(uint64_t *p, unsigned op, unsigned offset, uint64_t value)
{
    *p++ = ((uint64_t)MOV48 << 56) | (sync_offset + offset);
    *p++ = ((uint64_t)MOV48 << 56) | (2ULL << 48) | value;
    *p++ = ((uint64_t)op << 56) | (2ULL << 32) | 1 |
           ((op == WAIT32 || op == WAIT64) ? (1ULL << 28) : 0);
    return p;
}

static uint32_t submit(uint32_t handle, unsigned q, uint64_t *begin, uint64_t *end)
{
    struct drm_syncobj_create fence = {0};
    DRMCALL(SYNCOBJ_CREATE, fence);
    struct drm_panthor_sync_op signal = {
        .handle = fence.handle, .flags = DRM_PANTHOR_SYNC_OP_SIGNAL,
    };
    struct drm_panthor_queue_submit job = {
        .queue_index = q, .stream_size = (end - begin) * sizeof(*begin),
        .stream_addr = CODE_VA + (begin - cs) * sizeof(*begin),
        .syncs = DRM_PANTHOR_OBJ_ARRAY(1, &signal),
    };
    struct drm_panthor_group_submit args = {
        .group_handle = handle, .queue_submits = DRM_PANTHOR_OBJ_ARRAY(1, &job),
    };
    __sync_synchronize();
    DRMCALL(PANTHOR_GROUP_SUBMIT, args);
    return fence.handle;
}

static bool wait_all(uint32_t *fences, unsigned count, int ms)
{
    struct drm_syncobj_wait wait = {
        .handles = (uintptr_t)fences, .count_handles = count,
        .flags = DRM_SYNCOBJ_WAIT_FLAGS_WAIT_ALL,
        .timeout_nsec = now_ns() + ms * 1000000LL,
    };
    while (ioctl(fd, DRM_IOCTL_SYNCOBJ_WAIT, &wait) < 0) {
        if (errno == ETIME) return false;
        if (errno != EINTR) die("SYNCOBJ_WAIT");
    }
    return true;
}

static bool run(unsigned consumer, bool wide)
{
    const unsigned slot = consumer + wide;
    const unsigned offset = SLOT_BYTES * (1 + slot);
    volatile uint32_t *v = sync_map + offset / 4;
    uint64_t *a = cs + 2 * slot * CS_BYTES / 8;
    uint64_t *b = a + CS_BYTES / 8;
    // A truncated 64-bit add or compare would leave the 64-bit consumer blocked.
    const uint64_t release = wide ? (1ULL << 32) : 1;
    uint64_t *ap = emit(a, ADD32, offset + ARMED, 1);
    ap = emit(ap, wide ? WAIT64 : WAIT32, offset + GATE, release - 1);
    ap = emit(ap, ADD32, offset + DONE, 1);
    uint64_t *bp = emit(b, wide ? ADD64 : ADD32, offset + GATE, release);

    // Wait for the consumer before submitting the producer. Require both an
    // unsignaled DRM fence and an untouched marker after the wait instruction.
    uint32_t fences[2] = { submit(group, consumer, a, ap), 0 };
    const int64_t deadline = now_ns() + READY_MS * 1000000LL;
    while (!v[ARMED/4] && now_ns() < deadline) usleep(1000);
    const bool pending = !wait_all(fences, 1, 10);
    bool blocked = pending && v[ARMED/4] == 1 && !v[GATE/4] &&
                   !v[GATE/4 + 1] && !v[DONE/4];
    printf("WAIT%u before CS%u armed=%u done=%u pending=%d blocked=%d\n",
           wide ? 64 : 32, consumer + 1, v[ARMED/4], v[DONE/4], pending, blocked);

    fences[1] = submit(group, consumer + 1, b, bp);
    bool completed = wait_all(fences, 2, COMPLETE_MS);
    struct drm_panthor_group_get_state state = { .group_handle = group };
    DRMCALL(PANTHOR_GROUP_GET_STATE, state);
    __sync_synchronize();
    uint64_t gate = v[GATE/4] | ((uint64_t)v[GATE/4 + 1] << 32);
    uint32_t errors = v[ARMED/4 + 1] | v[GATE/4 + (wide ? 2 : 1)] | v[DONE/4 + 1];
    bool ok = blocked && completed && !state.state && !state.fatal_queues &&
              !state.fault_queues && v[ARMED/4] == 1 && gate == release &&
              v[DONE/4] == 1 && !errors;
    printf("WAIT%u after CS%u fences=%d armed=%u gate=%#" PRIx64 " done=%u "
           "errors=%#x group_state=%#x fatal=%#x fault=%#x %s\n",
           wide ? 64 : 32, consumer + 1, completed, v[ARMED/4], gate, v[DONE/4], errors,
           state.state, state.fatal_queues, state.fault_queues, ok ? "PASS" : "FAIL");
    return ok;
}

// The short dispatch must span several turns even when it runs first.
// Both sizes also require a final partial slice of one work item.
enum {
    WORK = 524289, PEER_WORK = 16385, OUTPUT = 0x10000, PEER_OUTPUT = 0x300000,
    SNAPSHOT = 0x800, SPD = 0x1000, PEER_SPD = 0x1100,
};

static uint64_t *dispatch(uint64_t *p, unsigned count, unsigned spd, unsigned output,
                          unsigned program, unsigned lanes)
{
    // One preload (global x), 32 registers and one 64-bit FAU address.
    const uint64_t descriptor[] = {
        0x0000000100300018ULL, program, 0, 0, CODE_VA + output,
    };
    memcpy(cs + spd / 8, descriptor, sizeof(descriptor));
    *p++ = 0x0100000000000000ULL;
    *p++ = 0x0108000000000000ULL | (CODE_VA + spd + 32);
    *p++ = 0x0209000001000000ULL;
    *p++ = 0x0110000000000000ULL | (CODE_VA + spd);
    *p++ = 0x0118000000000000ULL;
    *p++ = 0x0120000000000000ULL | ((uint64_t)(lanes - 1) << 32); // SR33: local x
    *p++ = 0x0122000000000000ULL;
    *p++ = 0x0224000000000000ULL;
    *p++ = 0x0225000000000000ULL | count;
    *p++ = 0x0226000000000001ULL;
    *p++ = 0x0227000000000001ULL;
    *p++ = 0x0400000000000001ULL; // RUN_COMPUTE
    return p;
}

static bool overlap(uint32_t vm, bool compete, uint32_t peer_group, bool instruction)
{
    const uint64_t shader[] = {
        0x0291040020470000ULL, // r4:r5 = u0 + global_x * 4
        0x0320009900000004ULL, 0x0320009900000004ULL,
        0x0320009900000004ULL, 0x0320009900000004ULL,
        0x3f20009900000004ULL, // STORE.i32.end r0, [r4:r5]
    };
    // Interleave each lane's stores. CS1 has to catch the same lane between
    // its second and last stores, without relying on AP or firmware latency.
    enum { LANES = 16, ROWS = 6501 };
    const unsigned lanes = instruction ? LANES : 1;
    const unsigned outputs = instruction ? LANES * ROWS : WORK;
    const uint64_t loop[] = {
        0x006d0200000000c0ULL | ((uint64_t)(ROWS - 1) << 8), // r2 = iterations
        0x0291040020470000ULL, // r4:r5 = u0 + r0 * 4
        0x0320009900000004ULL, // STORE.i32 r0, [r4:r5]
        0x006c000000000000ULL | (LANES << 8), // r0 += LANES
        0x006c02ffffffff02ULL, // r2--
        0x2ab80007fffffb02ULL, // BRANCHZ.ne r2, -5
        0x0291040020470000ULL,
        0x3f20009900000004ULL,
    };
    uint64_t *program = buffer(vm, SHADER_VA, BO_SIZE);
    memcpy(program, shader, sizeof(shader));
    if (instruction) memcpy(program + 8, loop, sizeof(loop));
    volatile uint32_t *dst = (uint32_t *)(cs + OUTPUT / 8);
    volatile uint32_t *peer = (uint32_t *)(cs + PEER_OUTPUT / 8);
    volatile uint32_t *stamp = (uint32_t *)(cs + SNAPSHOT / 8);
    volatile uint32_t *v = sync_map + SLOT_BYTES / 4;
    memset((void *)dst, 0xff, outputs * 4);
    memset((void *)peer, 0xff, PEER_WORK * 4);
    memset((void *)stamp, 0x55, lanes * 8);
    uint64_t *a = cs, *b = cs + CS_BYTES / 8;
    // Arm the peer before submitting CS0. A descheduled CPU can otherwise
    // submit CS1 only after the last store has already retired.
    uint64_t *ap = a, *bp = b;
    *ap++ = 0x2200000000000001ULL; // REQ_RESOURCE.Compute before waking the peer
    if (compete) {
        bp = emit(bp, ADD32, SLOT_BYTES + ARMED, 1);
        bp = emit(bp, WAIT32, SLOT_BYTES + START, 0);
        *bp++ = 0x2200000000000001ULL;
        ap = emit(ap, ADD32, SLOT_BYTES + START, 1);
    }
    ap = dispatch(ap, instruction ? 1 : WORK, SPD, OUTPUT,
                  instruction ? SHADER_VA + 64 : SHADER_VA, lanes);
    ap = emit(ap, ADD32, SLOT_BYTES + DONE, 1);
    // CS1 itself observes CS0 progress. The CPU timestamp alone cannot
    // demonstrate that the GPU serviced another queue during the dispatch.
    // In the competing case, take the snapshot after the short dispatch
    // so a peer that merely starts before CS0 completes cannot pass.
    if (compete) bp = dispatch(bp, PEER_WORK, PEER_SPD, PEER_OUTPUT, SHADER_VA, 1);
    const uint64_t mask = ((1ULL << lanes) - 1) << 16;
    for (unsigned row = 0; row < 2; ++row) {
        const unsigned index = row ? outputs - lanes : lanes;
        *bp++ = 0x0100000000000000ULL | (CODE_VA + OUTPUT + 4 * index);
        *bp++ = 0x1402000000000000ULL | mask; // LOAD_MULTIPLE r2...
        *bp++ = 0x0100000000000000ULL | (CODE_VA + SNAPSHOT + 4 * row * lanes);
        *bp++ = 0x1502000000000000ULL | mask; // STORE_MULTIPLE
    }
    if (!compete) bp = emit(bp, ADD32, SLOT_BYTES + ARMED, 1);
    bp = emit(bp, ADD32, SLOT_BYTES + GATE, 1);

    if (ap - a > CS_BYTES / 8 || bp - b > CS_BYTES / 8) return false;
    uint32_t fences[2];
    fences[0] = compete ? submit(peer_group, 1, b, bp) : submit(group, 0, a, ap);
    const int64_t deadline = now_ns() + READY_MS * 1000000LL;
    volatile uint32_t *ready = compete ? v + ARMED/4 : dst + lanes;
    const unsigned expected = compete ? 1 : lanes;
    while (*ready != expected && now_ns() < deadline) usleep(200);
    if (*ready != expected || (compete && v[GATE/4])) {
        printf("CS%u progress after %d ms: ready=%#x gate=%#x\n",
               compete, READY_MS, *ready, v[GATE/4]);
        return false;
    }
    fences[1] = compete ? submit(group, 0, a, ap) : submit(peer_group, 1, b, bp);
    bool finished = wait_all(fences, 2, COMPLETE_MS);
    struct drm_panthor_group_get_state state = { .group_handle = group };
    DRMCALL(PANTHOR_GROUP_GET_STATE, state);
    if (peer_group != group) {
        struct drm_panthor_group_get_state other = { .group_handle = peer_group };
        DRMCALL(PANTHOR_GROUP_GET_STATE, other);
        printf("peer group=%u state=%#x fatal=%#x fault=%#x\n", peer_group,
               other.state, other.fatal_queues, other.fault_queues);
        if (other.state || other.fatal_queues || other.fault_queues) return false;
    }
    __sync_synchronize();
    unsigned errors = 0;
    for (unsigned i = 0; i < outputs; i++) errors += dst[i] != i;
    if (compete)
        for (unsigned i = 0; i < PEER_WORK; i++) errors += peer[i] != i;
    unsigned lane = 0;
    while (lane < lanes && (stamp[lane] != lanes + lane || stamp[lanes + lane] != UINT32_MAX))
        lane++;
    bool during = lane < lanes;
    if (!during) lane = 0;
    bool ok = during && finished && !state.state && !state.fatal_queues &&
              !state.fault_queues && v[ARMED/4] == 1 && v[GATE/4] == 1 &&
              v[DONE/4] == 1 && !v[ARMED/4 + 1] && !v[GATE/4 + 1] &&
              !v[DONE/4 + 1] && v[START/4] == compete && !v[START/4 + 1] && !errors;
    if (instruction) printf("INSTRUCTION workgroups=1 lanes=%u lane=%u ", lanes, lane);
    printf("OVERLAP competing_compute=%d fences=%d group_state=%#x fatal=%#x fault=%#x "
           "armed=%u gate=%u done=%u CS1_saw=(%#x,%#x) final=(%#x,%#x) "
           "outputs=%u errors=%u interleaved=%d %s\n",
           compete, finished, state.state, state.fatal_queues, state.fault_queues,
           v[ARMED/4], v[GATE/4], v[DONE/4], stamp[lane], stamp[lanes + lane],
           dst[lanes + lane], dst[outputs - lanes + lane],
           outputs + (compete ? PEER_WORK : 0), errors, during, ok ? "PASS" : "FAIL");
    return ok;
}

int main(int argc, char **argv)
{
    setbuf(stdout, NULL);
    bool instruction = argc > 1 && !strcmp(argv[1], "--instruction");
    int option = instruction ? 2 : 1;
    bool cross = argc > option && !strcmp(argv[option], "--cross-group");
    bool compete = cross || instruction || (argc > 1 && !strcmp(argv[1], "--compete"));
    bool measure = compete || (argc > 1 && !strcmp(argv[1], "--overlap"));
    bool all = argc > 1 && !strcmp(argv[1], "--all-streams");
    unsigned count = all ? 8 : 2;
    int node = (cross && instruction) ? 3 : (measure || all) ? 2 : 1;
    if (argc > node + 1 || (argc > node && argv[node][0] == '-')) {
        fprintf(stderr, "Usage: %s [--overlap|--compete|--all-streams|[--instruction] [--cross-group]] [/dev/dri/renderD128]\n", argv[0]);
        return 1;
    }
    fd = open(argc > node ? argv[node] : "/dev/dri/renderD128", O_RDWR | O_CLOEXEC);
    if (fd < 0) die("open Panthor render node");
    struct drm_panthor_csif_info info = {0};
    struct drm_panthor_dev_query q = {
        .type = DRM_PANTHOR_DEV_QUERY_CSIF_INFO,
        .size = sizeof(info), .pointer = (uintptr_t)&info,
    };
    DRMCALL(PANTHOR_DEV_QUERY, q);
    printf("Panthor CSG=%u CS/group=%u regs=%u\n",
           info.csg_slot_count, info.cs_slot_count, info.cs_reg_count);
    if (info.cs_slot_count < count || (cross && info.csg_slot_count < 2)) return 77;
    struct drm_panthor_vm_create vm = {0};
    DRMCALL(PANTHOR_VM_CREATE, vm);
    cs = buffer(vm.id, CODE_VA, measure ? 4u << 20 : BO_SIZE);
    sync_map = buffer(vm.id, 0, BO_SIZE);
    struct drm_panthor_queue_create queues[8] = {0};
    for (unsigned i = 0; i < count; ++i) {
        queues[i].priority = 1;
        queues[i].ringbuf_size = 65536;
    }
    struct drm_panthor_group_create gc = {
        .vm_id = vm.id,
        .priority = cross ? PANTHOR_GROUP_PRIORITY_LOW : PANTHOR_GROUP_PRIORITY_MEDIUM,
        .queues = DRM_PANTHOR_OBJ_ARRAY(count, queues),
        .compute_core_mask = 1, .max_compute_cores = 1,
        .fragment_core_mask = 1, .max_fragment_cores = 1,
        .tiler_core_mask = 1, .max_tiler_cores = 1,
        .flags = DRM_PANTHOR_GROUP_CREATE_USER_TILER_OOM_HANDLER_ENABLED,
    };
    DRMCALL(PANTHOR_GROUP_CREATE, gc);
    group = gc.group_handle;
    printf("vm=%u group=%u sync_offset=%#" PRIx64 "\n", vm.id, group, sync_offset);
    bool ok = true;
    if (measure) {
        if (cross) {
            gc.priority = PANTHOR_GROUP_PRIORITY_MEDIUM;
            gc.group_handle = 0;
            DRMCALL(PANTHOR_GROUP_CREATE, gc);
        }
        ok = overlap(vm.id, compete, gc.group_handle, instruction);
        if (cross) {
            struct drm_panthor_group_destroy peer = { .group_handle = gc.group_handle };
            DRMCALL(PANTHOR_GROUP_DESTROY, peer);
        }
    } else {
        for (unsigned i = 0; ok && i < count; i += 2)
            ok = run(i, false) && run(i, true);
    }
    struct drm_panthor_group_destroy destroy = { .group_handle = group };
    DRMCALL(PANTHOR_GROUP_DESTROY, destroy);
    close(fd); // VM, GEM handles and syncobjs are private to this invocation.
    return ok ? 0 : 1;
}
