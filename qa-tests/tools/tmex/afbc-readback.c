// SPDX-License-Identifier: BSD-3-Clause
// Share a modifier-constrained Panfrost BO with EGL, then check both views.
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <GLES2/gl2ext.h>
#include <fcntl.h>
#include <gbm.h>
#include <inttypes.h>
#include <libdrm/drm_fourcc.h>
#include <linux/dma-buf.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

enum { width = 128, height = 128 };

static bool inspect(int fd, bool gradient)
{
    const off_t size = lseek(fd, 0, SEEK_END);
    if (size < 4096) return false;
    struct dma_buf_sync sync = { .flags = DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ };
    const uint32_t *h = mmap(NULL, size, PROT_READ, MAP_SHARED, fd, 0);
    if (h == MAP_FAILED) return false;
    bool ok = !ioctl(fd, DMA_BUF_IOCTL_SYNC, &sync);
    if (ok) {
        printf("AFBC block0=%08x %08x %08x %08x block1=%08x %08x %08x %08x\n",
               h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);
        // A stripe in block 0 requires a body. Block 1 can be a solid header.
        ok = h[0] >= width * height / 16 && h[0] < size && !(h[0] & 15) &&
             (h[1] || h[2] || h[3]) && memcmp(h, h + 4, 16);
        if (gradient) {
            // Codes 0 and 1 mean copy and raw, respectively.
            const unsigned length = h[1] & 63;
            printf("AFBC gradient bytes=%u\n", length);
            ok = ok && length > 1 && length <= (uint64_t)size - h[0];
        }
        sync.flags = DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ;
        if (ioctl(fd, DMA_BUF_IOCTL_SYNC, &sync)) ok = false;
    }
    munmap((void *)h, size);
    return ok;
}

static int render(EGLDisplay display, struct gbm_bo *bo, int fd, uint64_t modifier, bool gradient)
{
    const EGLint attr[] = {
        EGL_WIDTH, width, EGL_HEIGHT, height,
        EGL_LINUX_DRM_FOURCC_EXT, (EGLint)gbm_bo_get_format(bo),
        EGL_DMA_BUF_PLANE0_FD_EXT, fd,
        EGL_DMA_BUF_PLANE0_OFFSET_EXT, 0,
        EGL_DMA_BUF_PLANE0_PITCH_EXT, (EGLint)gbm_bo_get_stride(bo),
        EGL_DMA_BUF_PLANE0_MODIFIER_LO_EXT, (EGLint)modifier,
        EGL_DMA_BUF_PLANE0_MODIFIER_HI_EXT, (EGLint)(modifier >> 32),
        EGL_NONE,
    };
    PFNEGLCREATEIMAGEKHRPROC create =
        (PFNEGLCREATEIMAGEKHRPROC)eglGetProcAddress("eglCreateImageKHR");
    PFNEGLDESTROYIMAGEKHRPROC destroy =
        (PFNEGLDESTROYIMAGEKHRPROC)eglGetProcAddress("eglDestroyImageKHR");
    PFNGLEGLIMAGETARGETTEXTURE2DOESPROC attach =
        (PFNGLEGLIMAGETARGETTEXTURE2DOESPROC)eglGetProcAddress("glEGLImageTargetTexture2DOES");
    if (!create || !destroy || !attach) return 77;
    EGLImageKHR image = create(display, EGL_NO_CONTEXT, EGL_LINUX_DMA_BUF_EXT, NULL, attr);
    if (image == EGL_NO_IMAGE_KHR) return 1;
    GLuint tex, fb;
    glGenTextures(1, &tex);
    glBindTexture(GL_TEXTURE_2D, tex);
    attach(GL_TEXTURE_2D, image);
    glGenFramebuffers(1, &fb);
    glBindFramebuffer(GL_FRAMEBUFFER, fb);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0);
    int rc = 1;
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) goto out;
    glClearColor(1, 0, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    glEnable(GL_SCISSOR_TEST);
    glScissor(4, 0, 4, height);
    glClearColor(0, 0, 1, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    if (gradient) {
        // The 4x4 area at (4,4) is subblock zero of a 16x16 superblock.
        glDisable(GL_DITHER);
        for (int i = 0; i < 16; i++) {
            const float v = i / 255.f;
            glScissor(4 + i % 4, 4 + i / 4, 1, 1);
            glClearColor(v, v, v, 1);
            glClear(GL_COLOR_BUFFER_BIT);
        }
    }
    glDisable(GL_SCISSOR_TEST);
    glFinish();
    if (glGetError() != GL_NO_ERROR || !inspect(fd, gradient)) goto out;
    GLubyte rgba[height][width][4];
    glReadPixels(0, 0, width, height, GL_RGBA, GL_UNSIGNED_BYTE, rgba);
    if (glGetError() != GL_NO_ERROR) goto out;
    for (int y = 0; y < height; y++) {
        for (int x = 0; x < width; x++) {
            const GLubyte *p = rgba[y][x];
            const unsigned blue = x >= 4 && x < 8 ? 255 : 0;
            const bool gray = gradient && blue && y >= 4 && y < 8;
            const unsigned value = gray ? (y - 4) * 4 + x - 4 : 0;
            if (p[0] != (gray ? value : 255 - blue) || p[1] != value ||
                p[2] != (gray ? value : blue) || p[3] != 255) {
                fprintf(stderr, "AFBC mismatch at %d,%d RGBA=%u,%u,%u,%u\n",
                        x, y, p[0], p[1], p[2], p[3]);
                goto out;
            }
        }
    }
    rc = 0;
out:
    glDeleteFramebuffers(1, &fb);
    glDeleteTextures(1, &tex);
    destroy(display, image);
    return rc;
}

int main(int argc, char **argv)
{
    bool tiled = false, rgb565 = false, gradient = false;
    for (int i = 1; i < argc; ++i) {
        if (!strcmp(argv[i], "--tiled")) tiled = true;
        else if (!strcmp(argv[i], "--rgb565")) rgb565 = true;
        else if (!strcmp(argv[i], "--gradient")) gradient = true;
        else return 64;
    }
    if (gradient && rgb565) return 64;
    const uint32_t format = rgb565 ? GBM_FORMAT_RGB565 : GBM_FORMAT_ABGR8888;
    const uint64_t modifier = DRM_FORMAT_MOD_ARM_AFBC(
        AFBC_FORMAT_MOD_BLOCK_SIZE_16x16 | AFBC_FORMAT_MOD_SPARSE |
        (rgb565 ? 0 : AFBC_FORMAT_MOD_YTR) |
        (tiled ? AFBC_FORMAT_MOD_TILED | AFBC_FORMAT_MOD_SC : 0));
    const EGLint config[] = {EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT,
                             EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_NONE};
    const EGLint version[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    EGLConfig cfg;
    EGLint n;
    if (!eglInitialize(display, NULL, NULL) || !eglBindAPI(EGL_OPENGL_ES_API) ||
        !eglChooseConfig(display, config, &cfg, 1, &n) || !n) return 1;
    EGLContext ctx = eglCreateContext(display, cfg, EGL_NO_CONTEXT, version);
    if (!eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, ctx)) return 1;
    printf("AFBC renderer=%s format=%.4s modifier=%#" PRIx64 "\n",
           glGetString(GL_RENDERER), (const char *)&format, modifier);
    int card = open("/dev/dri/renderD128", O_RDWR | O_CLOEXEC);
    if (card < 0) return 1;
    struct gbm_device *dev = gbm_create_device(card);
    if (!dev) return 1;
    struct gbm_bo *bo = gbm_bo_create_with_modifiers2(dev, width, height, format,
                                                      &modifier, 1, GBM_BO_USE_RENDERING);
    if (!bo) {
        perror("gbm_bo_create_with_modifiers2");
        return 1;
    }
    int fd = gbm_bo_get_fd(bo);
    int rc = fd >= 0 && gbm_bo_get_modifier(bo) == modifier && !gbm_bo_get_offset(bo, 0)
                 ? render(display, bo, fd, modifier, gradient) : 1;
    if (!rc) printf("AFBC PASS pixels=%d format=%.4s tiled=%d\n",
                    width * height, (const char *)&format, tiled);
    else fprintf(stderr, "AFBC rc=%d EGL=%#x GL=%#x\n", rc, eglGetError(), glGetError());
    if (fd >= 0) close(fd);
    gbm_bo_destroy(bo);
    gbm_device_destroy(dev);
    close(card);
    eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(display, ctx);
    eglTerminate(display);
    return rc;
}
