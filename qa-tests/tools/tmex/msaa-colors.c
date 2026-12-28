// SPDX-License-Identifier: BSD-3-Clause
// Panfrost render target diagnostic. Draw into RT0 then resolve into an arbitrary draw buffer.
#include <EGL/egl.h>
#include <GLES3/gl31.h>
#include <stdio.h>
#include <string.h>

enum { width = 16, height = 16 };
static const struct color {
    const char *name;
    GLenum format;
    unsigned channels, fp;
} formats[] = {
    {"r8", GL_R8, 1, 0},
    {"rg8", GL_RG8, 2, 0},
    {"rgba8", GL_RGBA8, 4, 0},
    {"srgb", GL_SRGB8_ALPHA8, 4, 0},
    {"rgba4", GL_RGBA4, 4, 0},
    {"rgb5a1", GL_RGB5_A1, 4, 0},
    {"rgb11f", GL_R11F_G11F_B10F, 3, 1},
    {"rg16f", GL_RG16F, 2, 1},
    {"r16f", GL_R16F, 1, 1},
    {"rgb8", GL_RGB8, 3, 0},
    {"rgb10a2", GL_RGB10_A2, 4, 0},
    {"rgb565", GL_RGB565, 3, 0},
};
#define CHECK(stage)                                                                               \
    do {                                                                                           \
        GLenum err = glGetError();                                                                 \
        if (err) {                                                                                 \
            printf("GL error %s = %#x\n", stage, err);                                             \
            return 1;                                                                              \
        }                                                                                          \
    } while (0)

static int run(const struct color *c, unsigned slot, unsigned rbo)
{
    printf("START %s format=%#x slot=%u rbo=%u\n", c->name, c->format, slot, rbo);
    static const int colors[4][4] = {{0, 0, 1, 1}, {1, 1, 1, 1}, {1, 0, 0, 1}, {0, 1, 0, 1}};
    GLuint f[2], t[2], rb[2];
    glGenFramebuffers(2, f);
    glGenTextures(2, t);
    glGenRenderbuffers(2, rb);
    for (int i = 0; i < 2; i++) {
        GLenum target = i ? GL_TEXTURE_2D : GL_TEXTURE_2D_MULTISAMPLE;
        glBindFramebuffer(GL_FRAMEBUFFER, f[i]);
        if (rbo & (1 << i)) {
            glBindRenderbuffer(GL_RENDERBUFFER, rb[i]);
            glRenderbufferStorageMultisample(GL_RENDERBUFFER, i ? 0 : 4, c->format, width, height);
            glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, rb[i]);
        } else {
            glBindTexture(target, t[i]);
            if (i)
                glTexStorage2D(target, 1, c->format, width, height);
            else
                glTexStorage2DMultisample(target, 4, c->format, width, height, GL_TRUE);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, target, t[i], 0);
        }
        CHECK("storage");
        if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
            return 1;
        GLint samples = -1;
        glGetIntegerv(GL_SAMPLES, &samples);
        CHECK("samples");
        if (samples != (i ? 0 : 4))
            return 1;
        if (!i) {
            glEnable(GL_SCISSOR_TEST);
            for (int j = 0; j < 4; j++) {
                glScissor(8 * (j % 2), 8 * (j / 2), 8, 8);
                glClearColor(colors[j][0], colors[j][1], colors[j][2], 1);
                glClear(GL_COLOR_BUFFER_BIT);
            }
            glDisable(GL_SCISSOR_TEST);
            CHECK("quadrants");
        } else {
            glClearColor(0, 0, 0, 1);
            glClear(GL_COLOR_BUFFER_BIT);
            union {
                GLfloat f[4];
                GLubyte u[4];
            } p;
            glReadPixels(7, 7, 1, 1, GL_RGBA, c->fp ? GL_FLOAT : GL_UNSIGNED_BYTE, &p);
            CHECK("clear read");
            for (unsigned k = 0; k < c->channels; k++)
                if (c->fp ? p.f[k] != (k == 3) : p.u[k] != (k == 3 ? 255 : 0))
                    return 1;
        }
        if (slot) {
            GLenum a = GL_COLOR_ATTACHMENT0 + slot;
            if (rbo & (1 << i))
                glFramebufferRenderbuffer(GL_FRAMEBUFFER, a, GL_RENDERBUFFER, rb[i]);
            else
                glFramebufferTexture2D(GL_FRAMEBUFFER, a, target, t[i], 0);
            glReadBuffer(a);
            if (i) {
                GLenum draw[8] = {0};
                draw[slot] = a;
                glDrawBuffers(slot + 1, draw);
            }
            CHECK("slot");
            if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
                return 1;
        }
    }
    glBindFramebuffer(GL_READ_FRAMEBUFFER, f[0]);
    glBlitFramebuffer(0, 0, width, height, 0, 0, width, height,
                      GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT | GL_STENCIL_BUFFER_BIT,
                      GL_NEAREST);
    CHECK("blit");
    glBindFramebuffer(GL_READ_FRAMEBUFFER, f[1]);
    union {
        GLfloat f[height][width][4];
        GLubyte u[height][width][4];
    } out;
    glReadPixels(0, 0, width, height, GL_RGBA, c->fp ? GL_FLOAT : GL_UNSIGNED_BYTE, &out);
    CHECK("result");
    unsigned bad = 0;
    for (unsigned y = 0; y < height; y++)
        for (unsigned x = 0; x < width; x++)
            for (unsigned k = 0; k < c->channels; k++) {
                int v = colors[(y / 8) * 2 + x / 8][k];
                if (c->fp ? out.f[y][x][k] != v : out.u[y][x][k] != v * 255) {
                    if (!bad)
                        printf("BAD at %u,%u c%u expected=%d got=%f\n", x, y, k, v,
                               c->fp ? out.f[y][x][k] : out.u[y][x][k] / 255.f);
                    ++bad;
                }
            }
    glDeleteFramebuffers(2, f);
    glDeleteTextures(2, t);
    glDeleteRenderbuffers(2, rb);
    printf("END %s bad=%u pixels=256\n", c->name, bad);
    return bad != 0;
}

int main(int argc, char **argv)
{
    setbuf(stdout, NULL);
    const char *name = argc > 1 ? argv[1] : "all";
    if (argc > 4 || (argc > 2 && (strlen(argv[2]) != 1 || !strchr("01234567", argv[2][0]))) ||
        (argc > 3 && (strlen(argv[3]) != 1 || !strchr("0123", argv[3][0])))) {
        fprintf(stderr, "Usage: %s [all|FORMAT [slot 0-7 [renderbuffer mask 0-3]]]\n", argv[0]);
        return 64;
    }
    const int slot = argc > 2 ? argv[2][0] - '0' : 0;
    const int rbo = argc > 3 ? argv[3][0] - '0' : 0;
    const EGLint attr[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE,
                           EGL_OPENGL_ES3_BIT, EGL_NONE};
    const EGLint size[] = {EGL_WIDTH, width, EGL_HEIGHT, height, EGL_NONE};
    const EGLint version[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
    EGLConfig cfg;
    EGLint count;
    EGLDisplay dpy = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (!eglInitialize(dpy, NULL, NULL) || !eglBindAPI(EGL_OPENGL_ES_API) ||
        !eglChooseConfig(dpy, attr, &cfg, 1, &count) || !count)
        return 1;
    EGLSurface surface = eglCreatePbufferSurface(dpy, cfg, size);
    EGLContext ctx = eglCreateContext(dpy, cfg, EGL_NO_CONTEXT, version);
    if (surface == EGL_NO_SURFACE || ctx == EGL_NO_CONTEXT ||
        !eglMakeCurrent(dpy, surface, surface, ctx))
        return 1;
    GLint max;
    glGetIntegerv(GL_MAX_DRAW_BUFFERS, &max);
    printf("MSAA renderer=%s version=%s slots=%d\n", glGetString(GL_RENDERER),
           glGetString(GL_VERSION), max);
    if (slot >= max)
        return 77;
    unsigned count_ok = 0;
    for (unsigned i = 0; i < sizeof(formats) / sizeof(formats[0]); i++) {
        if (strcmp(name, "all") && strcmp(name, formats[i].name))
            continue;
        if (run(formats + i, slot, rbo))
            return 1;
        ++count_ok;
    }
    if (!count_ok)
        return 64;
    eglMakeCurrent(dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(dpy, ctx);
    eglDestroySurface(dpy, surface);
    eglTerminate(dpy);
    printf("MSAA COLORS PASS tests=%u slot=%d rbo=%d\n", count_ok, slot, rbo);
    return 0;
}
