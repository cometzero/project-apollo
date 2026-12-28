// SPDX-License-Identifier: MIT
// Direct v15 Panthor tiler heap test. Uses the Linux DRM UAPI, no libdrm.
// Submit indexed quads. By default the first draw must request Linux growth
// from one to two chunks, and the second must reuse the returned chunk.
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include "panthor_drm.h"

enum {
    DATA = 0x1000000, CODE = 0x1400000, BO_SIZE = 65536, CHUNK = 128 * 1024,
    CONTEXT = 0x1000, HEAP = 0x1100, RT = 0x1200, COLOR = 0x1400,
    INDEX = 0x6000, VERTEX = 0x5000, SRT = 0x5100, SPD = 0x5200,
    DEPTH = 0x5300, BLEND = 0x5340, SR = 0x5400, FS = 0x5500,
    VERTICES = 4104, MANY_VERTICES = 3 * VERTICES,
    OOM = 0x1900, FIRST = 0x1a00, MIDDLE = 0x1a80, LAST = 0x1b00,
    DUMP = 0x1c00, HANDLER = 0x3000, STRIPS = 0x4000, PART = 3072,
    STRIP_VERTICES = ((CHUNK - 64) / (3 * 32)) * 3,
    FAN_TRIANGLES = (CHUNK - 64) / 32 - 2,
};
_Static_assert(INDEX + MANY_VERTICES * sizeof(uint16_t) <= BO_SIZE, "index buffer");
_Static_assert(STRIP_VERTICES % 6 == 0 && MANY_VERTICES / STRIP_VERTICES == 3, "strip layout");
_Static_assert((MANY_VERTICES - 3) / FAN_TRIANGLES == 3, "fan layout");
static int fd;

static void die(const char *what)
{
    perror(what);
    exit(1);
}

#define DRMCALL(name, arg) do { \
    if (ioctl(fd, DRM_IOCTL_##name, &(arg)) < 0) die(#name); \
} while (0)

static uint8_t *buffer(uint32_t vm, uint64_t va)
{
    struct drm_panthor_bo_create bo = { .size = BO_SIZE, .exclusive_vm_id = vm };
    DRMCALL(PANTHOR_BO_CREATE, bo);
    struct drm_panthor_bo_mmap_offset map = { .handle = bo.handle };
    DRMCALL(PANTHOR_BO_MMAP_OFFSET, map);
    void *p = mmap(NULL, bo.size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, map.offset);
    if (p == MAP_FAILED) die("mmap");
    struct drm_panthor_vm_bind_op op = {
        .bo_handle = bo.handle, .va = va, .size = bo.size,
        .flags = va == CODE ? DRM_PANTHOR_VM_BIND_OP_MAP_READONLY :
                             DRM_PANTHOR_VM_BIND_OP_MAP_NOEXEC,
    };
    struct drm_panthor_vm_bind bind = { .vm_id = vm, .ops = DRM_PANTHOR_OBJ_ARRAY(1, &op) };
    DRMCALL(PANTHOR_VM_BIND, bind);
    return p;
}

// Generated with Mesa pan_csf.c csf_oom_handler_init and cs_builder.h
// for v15, 128 CS registers and four kernel registers.
// Copyright (C) 2023 Collabora Ltd.
// Copyright (C) 2026 Arm Ltd.
static const uint64_t handler[] = {
    0x147e4c0000030044ULL, 0x0300000000010000ULL, 0x15007e00ffff0000ULL, 0x15107e00ffff0040ULL,
    0x15207e00ffff0080ULL, 0x15307e0033ef00c0ULL, 0x15407e00000f00ecULL, 0x0300000000010000ULL,
    0x1c00000100000000ULL, 0x141f4c0000010000ULL, 0x0300000000010000ULL, 0x16001f0000000002ULL,
    0x14364c000003001cULL, 0x1600000060000002ULL, 0x0300000000010000ULL, 0x14364c000003000cULL,
    0x141c4c0000010034ULL, 0x141d4c0000010038ULL, 0x0102000000000000ULL, 0x0204000000000000ULL,
    0x0300000000010000ULL, 0x141e360000010038ULL, 0x142c360000030040ULL, 0x1421360000010048ULL,
    0x1420360000010010ULL, 0x1422360000010014ULL, 0x1423360000010018ULL, 0x1424360000030000ULL,
    0x1426360000030030ULL, 0x1428360000030028ULL, 0x142a360000030008ULL, 0x142e360000030020ULL,
    0x0130000000000000ULL, 0x0205000000000000ULL, 0x0200000000000000ULL, 0x0201000000000000ULL,
    0x0106000000000000ULL, 0x0108000000000000ULL, 0x010a000000000000ULL, 0x010c000000000000ULL,
    0x010e000000000000ULL, 0x0110000000000000ULL, 0x0112000000000000ULL, 0x0114000000000000ULL,
    0x0116000000000000ULL, 0x0118000000000000ULL, 0x011a000000000000ULL, 0x0132000000000000ULL,
    0x0235000000000000ULL, 0x1c00000000000004ULL, 0x0300000000010000ULL, 0x0e000000381c0000ULL,
    0x0300000000100000ULL, 0x101f1f0000000001ULL, 0x151f4c0000010000ULL, 0x143c4c000003003cULL,
    0x0300000000010000ULL, 0x14403c00000f0028ULL, 0x0300000000010000ULL, 0x0b00404200000000ULL,
    0x0138000000000000ULL, 0x15383c0000030000ULL, 0x15383c0000030028ULL, 0x15383c0000030030ULL,
    0x24003a0000000200ULL, 0x0300000000010000ULL, 0x1c00000000000002ULL, 0x147e4c0000030044ULL,
    0x0300000000010000ULL, 0x14007e00ffff0000ULL, 0x14107e00ffff0040ULL, 0x14207e00ffff0080ULL,
    0x14307e0033ef00c0ULL, 0x14407e00000f00ecULL, 0x0300000000010000ULL, 0x0000000000000000ULL,
    0x0000000000000000ULL, 0x0000000000000000ULL, 0x0000000000000000ULL, 0x0000000000000000ULL,
};

static void setup_partial(uint8_t *data, uint8_t *code)
{
    // Mesa's packed pan_csf_tiler_oom_ctx. VA fields can be 4-byte aligned.
    uint32_t *ctx = (uint32_t *)(data + OOM);
    ctx[3] = DATA + FIRST;
    ctx[7] = DATA + MIDDLE;
    ctx[11] = DATA + LAST;
    ctx[14] = 0x30003;
    ctx[15] = DATA + CONTEXT;
    ctx[17] = DATA + DUMP;
    memcpy(data + HANDLER, handler, sizeof(handler));

    // First pass clears the tile. Middle and final passes preload color.
    uint32_t *rt = (uint32_t *)(data + RT);
    rt[1] = 0x86888199;
    rt[10] = rt[11] = 1024;
    memcpy(data + RT + 64, rt, 64);
    rt[17] &= ~(1u << 31);
    for (unsigned i = 0; i < 3; ++i) {
        uint32_t *f = (uint32_t *)(data + FIRST + 128 * i);
        f[0] = DATA + CONTEXT;
        f[4] = i ? 0x7002 : 0x7000;
        f[5] = 0x10000;
        f[8] = i ? DATA + 0x2000 : 0;
        f[12] = DATA + RT + (i ? 64 : 0);
        f[14] = 0x30003;
        f[18] = 0x10001800;
    }
    // Captured Mesa v15 pre-frame DCD, four screen coordinates and a
    // single tiled RGBA8 texture, as in tmex_tiler_tests.h.
    const uint32_t state[] = {
        [0] = 0x203, 0x1ffff, [10] = DATA + 0x2080, [12] = DATA + 0x20c1,
        [24] = DATA + 0x2104, [26] = DATA + 0x2140,
        [0x80/4] = 0x024f24f7, 0xffffffff, 0, 0, 0xe4800000,
        [0xc0/4] = 0xa00, 0xf0122122, 0x19, 0xed000,
        [0x100/4] = DATA + 0x2160, 1u << 24, 32, 0, DATA + 0x2180, 1u << 24, 32, 0,
                    DATA + 0x21a0, 1u << 24, 32, 0, DATA + 0x21c0, 1u << 24, 32, 0,
        [0x140/4] = 0x300128, 1, CODE + 128,
        [0x160/4] = 0x2dc04015, 1, 0, 0, 16,
        [0x180/4] = 0x19, 64, DATA + 0x2200,
        [0x1a0/4] = 0x1c299901,
        [0x1c0/4] = 0x2ec00022, 0x30003, 0x1688, 0, DATA + 0x21e0,
        [0x1e0/4] = 0x0200011a, 1024, DATA + COLOR, 0, 1024, 0, 0, 0x30003,
    };
    memcpy(data + 0x2000, state, sizeof(state));
    const float coords[] = {0,0,0,1, 4,0,0,1, 0,4,0,1, 4,4,0,1};
    memcpy(data + 0x2200, coords, sizeof(coords));
    const uint64_t preload[] = {
        0x3710020212000000ULL, 0x006d0118001000c0ULL, 0x0060040000200081ULL,
        0x04610500002000c0ULL, 0x275002da5f020084ULL, 0x3f1b0284b28000f0ULL,
    };
    memcpy(code + 128, preload, sizeof(preload));
}

// Arm's 16x16 tiled layout interleaves the four low bits of X^Y and Y.
static unsigned tiled(unsigned x, unsigned y)
{
    return ((x ^ y) & 1) | ((y & 1) << 1) | (((x ^ y) & 2) << 1) | ((y & 2) << 2);
}

static size_t setup(uint8_t *data, uint8_t *code, const struct drm_panthor_tiler_heap_create *heap,
                    unsigned count, bool split, bool fan)
{
    // v15 two vec4 attributes, vertex position and color. LD_ATTR, LEA_BUF,
    // STORE; fragment loads the interpolated color then writes opaque RGBA8.
    const uint64_t vs[] = {
        0x0384040432110100ULL, 0x0308080200000d02ULL, 0x0320049c00000008ULL,
        0x0384040432210100ULL, 0x0308080200001d02ULL, 0x3f20049c00000008ULL,
    };
    const uint64_t fs[] = {0x37100244ba000000ULL, 0x3f1b0284320000f0ULL};
    memcpy(code, vs, sizeof(vs));
    memcpy(code + 64, fs, sizeof(fs));
    const float vertices[][8] = {
        {0, 0, .5, 1, 0, 0, 0, 1}, {4, 0, .5, 1, 1, 0, 0, 1},
        {4, 4, .5, 1, 1, 1, 0, 1}, {0, 4, .5, 1, 0, 1, 0, 1},
    };
    const uint16_t quad[] = {0, 1, 2, 0, 2, 3};
    for (unsigned i = 0; i < count / 6; ++i)
        memcpy(data + INDEX + i * sizeof(quad), quad, sizeof(quad));
    memcpy(data + VERTEX, vertices, sizeof(vertices));
    const uint64_t resources[] = {
        (1ULL << 56) | (DATA + SRT + 64), 32, (1ULL << 56) | (DATA + SRT + 128), 96,
    };
    memcpy(data + SRT, resources, sizeof(resources));
    uint32_t *buf = (uint32_t *)(data + SRT + 64);
    buf[0] = 0x19;
    buf[1] = sizeof(vertices);
    buf[2] = DATA + VERTEX;
    if (fan) {
        // The last triangle in pass one and the first in each later pass
        // each provide one quarter of the image. Other triangles degenerate.
        const float hub[] = {2, 2, .5, 1, .5, .5, 0, 1};
        memcpy(data + VERTEX + sizeof(vertices), hub, sizeof(hub));
        buf[1] += sizeof(hub);
        uint16_t *idx = (uint16_t *)(data + INDEX);
        idx[0] = 4;
        for (unsigned i = 1; i <= FAN_TRIANGLES; ++i) idx[i] = 0;
        idx[FAN_TRIANGLES + 1] = 1;
        for (unsigned i = FAN_TRIANGLES + 2; i < count; ++i)
            idx[i] = (1 + (i - 2) / FAN_TRIANGLES) % 4;
    } else if (split) {
        // One IDVS spanning four partial frames. Every prefix needed by the
        // next fragment covers a distinct column of the color gradient.
        uint16_t *idx = (uint16_t *)(data + INDEX);
        for (unsigned i = 0; i < count; ++i) idx[i] += (i / STRIP_VERTICES) * 4;
        for (unsigned x = 0; x < 4; ++x) {
            float strip[4][8];
            memcpy(strip, vertices, sizeof(strip));
            for (unsigned i = 0; i < 4; ++i) {
                strip[i][0] = x + strip[i][4];
                strip[i][4] = strip[i][0] / 4;
            }
            memcpy(data + STRIPS + x * sizeof(strip), strip, sizeof(strip));
        }
        buf[1] = sizeof(vertices) * 4;
        buf[2] = DATA + STRIPS;
    }
    for (unsigned i = 0; i < 2; ++i) {
        uint32_t *attr = (uint32_t *)(data + SRT + 160 + i * 32);
        attr[0] = (191u << 22) | 0x115;
        attr[2] = i * 16;
        attr[4] = 32;
    }
    const uint32_t programs[16] = {
        0x100038, 7, CODE, 0, 0, 0, 0, 0, 0x100128, 1, CODE + 64,
    };
    const uint32_t depth[8] = {7, 0, 0, 0, 0xe4c00000};
    const uint32_t blend[4] = {0x200, 0, 0x19, 237u << 12};
    const uint32_t target[16] = {
        1u << 26, 0x86888299, 0, 0, 0, 0, 0, 0, DATA + COLOR, 0, 64,
    };
    memcpy(data + SPD, programs, sizeof(programs));
    memcpy(data + DEPTH, depth, sizeof(depth));
    memcpy(data + BLEND, blend, sizeof(blend));
    memcpy(data + RT, target, sizeof(target));
    uint64_t base = heap->first_heap_chunk_gpu_va;
    const uint64_t desc[4] = {((uint64_t)CHUNK << 32) | 0x29, base, base + 64, base + CHUNK};
    memcpy(data + HEAP, desc, sizeof(desc));
    uint32_t *tile = (uint32_t *)(data + CONTEXT);
    tile[2] = 1;
    tile[3] = 0x30003;
    tile[6] = DATA + HEAP;
    const uint32_t idvs[64] = {
        [0] = (DATA + SRT) | 2, [16] = DATA + SPD, [18] = DATA + SPD + 32,
        [33] = count, [34] = 1, [40] = DATA + CONTEXT, [43] = 0x30003,
        [45] = 0x40004, [47] = 0x3f800000, [48] = DATA + INDEX, [50] = count * 2,
        [51] = 16, [52] = DATA + DEPTH, [54] = (DATA + BLEND) | 1,
        [56] = 0x430000, [58] = 0x1ffff,
    };
    const uint32_t frag[64] = {
        [29] = 0x30003, [30] = 0x30003, [36] = DATA + CONTEXT, [38] = DATA + RT,
    };
    memcpy(data + SR, idvs, sizeof(idvs));
    memcpy(data + FS, frag, sizeof(frag));
    const bool partial = split || count == PART;
    uint64_t *cs = (uint64_t *)data;
    if (partial) {
        setup_partial(data, code);
        *cs++ = 0x014c000000000000ULL | (DATA + OOM);
        *cs++ = 0x0156000000000000ULL | (DATA + HANDLER);
        *cs++ = 0x0258000000000000ULL | sizeof(handler);
        *cs++ = 0x1900565800000002ULL; // SET_EXCEPTION_HANDLER TILER_OOM
    }
    *cs++ = 0x0148000000000000ULL | heap->tiler_heap_ctx_gpu_va;
    *cs++ = 0x3000480000000000ULL; // HEAP_SET SR72
    *cs++ = 0x220000000000000fULL; // REQ_RESOURCE
    *cs++ = 0x3100000000000000ULL; // VT_START
    for (unsigned phase = 0; phase < 2; ++phase) {
        *cs++ = 0x0148000000000000ULL | (DATA + (phase ? FS : SR));
        for (unsigned i = 0; i < 4; ++i)
            *cs++ = 0x14004800ffff0000ULL | ((uint64_t)i << 52) | (i * 64);
        *cs++ = 0x0300000000010000ULL; // WAIT
        if (!phase) {
            if (partial && !split) {
                // Three strips. A single chunk only holds one draw.
                const unsigned stop[] = {0, 1, 3, 4};
                for (unsigned j = 0; j < 3; ++j) {
                    *cs++ = 0x022a000000000000ULL | stop[j];
                    *cs++ = 0x022b000000030000ULL | (stop[j + 1] - 1);
                    *cs++ = 0x0c00000200000208ULL;
                }
            } else *cs++ = fan ? 0x0c0000020000020cULL : 0x0c00000200000208ULL; // RUN_IDVS2
            *cs++ = 0x0900000000000000ULL; // FINISH_TILING
            *cs++ = 0x3100000100000000ULL; // VT_END
        }
    }
    if (partial) {
        // Select LAST when the handler counter advanced. Reuse the Mesa
        // cs_emit_fragment_state sequence after loading FBD into SR54.
        *cs++ = 0x0136000000000000ULL | (DATA + FIRST);
        *cs++ = 0x144e4c0000010000ULL;
        *cs++ = 0x0300000000010000ULL;
        *cs++ = 0x16004e0000000001ULL;
        *cs++ = 0x14364c000003002cULL;
        *cs++ = 0x0300000000010000ULL;
        for (unsigned j = 21; j <= 48; ++j) *cs++ = handler[j];
        *cs++ = 0x0300000000010000ULL;
    }
    *cs++ = 0x0e000000381c0000ULL; // RUN_FRAGMENT2
    *cs++ = 0x015a000000000000ULL | (DATA + CONTEXT);
    *cs++ = 0x14565a00000f0028ULL; // LOAD_MULTIPLE completed_top/bottom
    *cs++ = 0x0300000000010000ULL;
    *cs++ = 0x0b00565800000001ULL; // FINISH_FRAGMENT and increment
    *cs++ = 0x2200000000000000ULL; // release resources
    return (uint8_t *)cs - data;
}

static bool submit(uint32_t group, unsigned size, bool exhausted)
{
    struct drm_syncobj_create fence = {0};
    DRMCALL(SYNCOBJ_CREATE, fence);
    struct drm_panthor_sync_op signal = {
        .handle = fence.handle, .flags = DRM_PANTHOR_SYNC_OP_SIGNAL,
    };
    struct drm_panthor_queue_submit job = {
        .stream_addr = DATA, .stream_size = size, .syncs = DRM_PANTHOR_OBJ_ARRAY(1, &signal),
    };
    struct drm_panthor_group_submit args = {
        .group_handle = group, .queue_submits = DRM_PANTHOR_OBJ_ARRAY(1, &job),
    };
    __sync_synchronize();
    DRMCALL(PANTHOR_GROUP_SUBMIT, args);
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) die("clock");
    struct drm_syncobj_wait wait = {
        .handles = (uintptr_t)&fence.handle, .count_handles = 1,
        .flags = DRM_SYNCOBJ_WAIT_FLAGS_WAIT_ALL,
        .timeout_nsec = (t.tv_sec + 60) * 1000000000LL + t.tv_nsec,
    };
    int rc;
    do rc = ioctl(fd, DRM_IOCTL_SYNCOBJ_WAIT, &wait); while (rc && errno == EINTR);
    if (rc) perror("SYNCOBJ_WAIT");
    struct drm_syncobj_destroy done = { .handle = fence.handle };
    DRMCALL(SYNCOBJ_DESTROY, done);
    struct drm_panthor_group_get_state state = { .group_handle = group };
    DRMCALL(PANTHOR_GROUP_GET_STATE, state);
    __sync_synchronize();
    printf("wait=%d state=%#x fatal=%#x fault=%#x\n", rc, state.state,
           state.fatal_queues, state.fault_queues);
    if (exhausted) {
        if (rc || state.state != DRM_PANTHOR_GROUP_STATE_QUEUE_FATAL ||
            state.fatal_queues != 1 || state.fault_queues || state.faults.count != 1)
            return false;
        struct drm_panthor_queue_event event = {0};
        state.faults = (struct drm_panthor_obj_array)DRM_PANTHOR_OBJ_ARRAY(1, &event);
        DRMCALL(PANTHOR_GROUP_GET_STATE, state);
        printf("queue=%u event=%#x exception=%#x\n", event.queue_id,
               event.event_type, event.exception_type);
        return event.group_handle == group && event.queue_id == 0 &&
               event.event_type == DRM_PANTHOR_QUEUE_FATAL_EVENT &&
               event.exception_type == 0x60; // DRM_PANTHOR_EXCEPTION_OUT_OF_MEMORY
    }
    return !rc && !state.state && !state.fatal_queues && !state.fault_queues;
}

static void destroy_group(uint32_t handle)
{
    struct drm_panthor_group_destroy gd = { .group_handle = handle };
    DRMCALL(PANTHOR_GROUP_DESTROY, gd);
}

int main(int argc, char **argv)
{
    setbuf(stdout, NULL);
    const bool prealloc = argc == 2 && !strcmp(argv[1], "--preallocated");
    const bool exhausted = argc == 2 && !strcmp(argv[1], "--exhausted");
    const bool multi = argc == 2 && !strcmp(argv[1], "--multi");
    const bool recover = argc == 2 && !strcmp(argv[1], "--recover");
    const bool fan = argc == 2 && !strcmp(argv[1], "--fan");
    const bool split = fan || (argc == 2 && !strcmp(argv[1], "--split"));
    const bool partial = split || (argc == 2 && !strcmp(argv[1], "--incremental"));
    if (argc > 1 && !prealloc && !exhausted && !multi && !recover && !partial) {
        fprintf(stderr, "Usage: %s [--preallocated|--multi|--exhausted|--recover|--incremental|--split|--fan]\n", argv[0]);
        return 2;
    }
    fd = open("/dev/dri/renderD128", O_RDWR | O_CLOEXEC);
    if (fd < 0) die("open Panthor");
    struct drm_panthor_vm_create vm = {0};
    DRMCALL(PANTHOR_VM_CREATE, vm);
    uint8_t *data = buffer(vm.id, DATA), *code = buffer(vm.id, CODE);
    struct drm_panthor_tiler_heap_create heap = {
        .vm_id = vm.id, .initial_chunk_count = prealloc ? 2 : 1,
        .max_chunks = partial || exhausted ? 1 : multi ? 4 : 2, .chunk_size = CHUNK, .target_in_flight = 1,
    };
    DRMCALL(PANTHOR_TILER_HEAP_CREATE, heap);
    struct drm_panthor_queue_create queue = { .priority = 1, .ringbuf_size = 65536 };
    struct drm_panthor_group_create gc = {
        .vm_id = vm.id, .priority = PANTHOR_GROUP_PRIORITY_MEDIUM,
        .queues = DRM_PANTHOR_OBJ_ARRAY(1, &queue),
        .compute_core_mask = 1, .max_compute_cores = 1,
        .fragment_core_mask = 1, .max_fragment_cores = 1,
        .tiler_core_mask = 1, .max_tiler_cores = 1,
        // Request a zero-address reply on denial. Only the incremental
        // rendering cases register a handler in their CS stream.
        .flags = partial || exhausted || recover ? DRM_PANTHOR_GROUP_CREATE_USER_TILER_OOM_HANDLER_ENABLED : 0,
    };
    DRMCALL(PANTHOR_GROUP_CREATE, gc);
    const unsigned count = split || multi || recover ? MANY_VERTICES : partial ? PART : VERTICES;
    const size_t size = setup(data, code, &heap, count, split, fan);
    uint64_t original = heap.first_heap_chunk_gpu_va;
    uint64_t previous = original, *desc = (uint64_t *)(data + HEAP);
    uint64_t *completed = (uint64_t *)(data + CONTEXT + 40);
    uint64_t first_top = 0;
    uint32_t *pixels = (uint32_t *)(data + COLOR);
    bool ok = true;
    printf("Panthor heap context=%#llx first=%#llx initial=%u max=%u\n",
           heap.tiler_heap_ctx_gpu_va, heap.first_heap_chunk_gpu_va,
           heap.initial_chunk_count, heap.max_chunks);
    for (unsigned pass = 1; pass <= 2; ++pass) {
        memset(pixels, 0, partial ? 1024 : 4 * 64);
        uint32_t *counter = (uint32_t *)(data + OOM);
        if (partial) *counter = 0;
        completed[0] = completed[1] = 0;
        const bool denied = exhausted || (recover && pass == 1);
        ok = submit(gc.group_handle, size, denied);
        printf("pass=%u resident=%#lx completed=%#lx/%#lx pixels=%#x,%#x\n",
               pass, desc[1], completed[0], completed[1], pixels[0], pixels[partial ? tiled(3, 3) : 51]);
        ok &= desc[1] && !(desc[1] & 4095) && desc[2] == desc[1] + 64 &&
              desc[3] == desc[1] + CHUNK;
        if (denied) {
            ok &= (recover ? desc[1] != original : desc[1] == original) &&
                  !completed[0] && !completed[1];
            for (unsigned i = 0; i < 64; ++i) ok &= !pixels[i];
            if (!ok || exhausted) break;
            // Keep the original VM, heap and descriptors. A smaller draw in
            // a new group must reuse the two already mapped chunks at the cap.
            previous = desc[1];
            destroy_group(gc.group_handle);
            gc.group_handle = 0;
            gc.flags = 0;
            DRMCALL(PANTHOR_GROUP_CREATE, gc);
            uint32_t *sr = (uint32_t *)(data + SR);
            sr[33] = VERTICES;
            sr[50] = VERTICES * 2;
            continue;
        }
        if (partial) {
            printf("OOM counter=%u saved-SR33=%u\n", *counter, ((uint32_t *)(data + DUMP))[33]);
            ok &= *counter == (split ? 3u : 2u) && ((uint32_t *)(data + DUMP))[33] == count &&
                  desc[1] == original && !completed[0] && !completed[1];
        } else {
            ok &= desc[1] != previous && (pass == 1 || desc[1] == original) &&
                  completed[1] == (previous | (CHUNK >> 12));
        }
        if (multi) {
            // A,B,C,D -> resident D, completed C..A. The second invocation
            // reverses that chain and must expose B..D alongside resident A.
            uint64_t top = completed[0] & ~4095ULL;
            ok &= (completed[0] & 4095) == (CHUNK >> 12) && top && top != previous &&
                  top != desc[1] && top != first_top;
            first_top = top;
        } else {
            ok &= completed[0] == completed[1];
        }
        for (unsigned y = 0; y < 4; ++y)
            for (unsigned x = 0; x < 4; ++x)
                ok &= pixels[partial ? tiled(x, y) : y * 16 + x] == (0xff000000u | ((2*x+1)*255+4)/8 |
                                             ((((2*y+1)*255+4)/8) << 8));
        if (!ok) break;
        previous = desc[1];
    }
    destroy_group(gc.group_handle);
    struct drm_panthor_tiler_heap_destroy hd = { .handle = heap.handle };
    DRMCALL(PANTHOR_TILER_HEAP_DESTROY, hd);
    close(fd);
    printf("%s Panthor tiler %s\n", ok ? "PASS" : "FAIL",
           fan ? "fan rendering" : split ? "split rendering" : partial ? "incremental rendering" :
           exhausted ? "exhaustion" : recover ? "recovery after denial" :
           multi ? "multi-chunk growth and reuse" :
           prealloc ? "preallocation and reuse" : "growth and reuse");
    return ok ? 0 : 1;
}
