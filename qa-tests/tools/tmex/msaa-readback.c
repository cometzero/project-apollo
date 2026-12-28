// SPDX-License-Identifier: BSD-3-Clause
// GLES3 MSAA check for the native Panfrost render-to-texture path.
// Build with the opengl-demos recipe sysroot, -lEGL and -lGLESv2.
#include <EGL/egl.h>
#include <GLES3/gl3.h>
#include <GLES2/gl2ext.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int width = 16, height = 16;
static int requested = 4, depth_bits, sample_id, alpha_coverage, blit, reload, stencil, retain;

static int gl_ok(const char *stage)
{
    const GLenum error = glGetError();
    if (error == GL_NO_ERROR)
        return 1;
    fprintf(stderr, "MSAA %s GL error 0x%x\n", stage, error);
    return 0;
}

static GLuint shader(GLenum type, const char *src)
{
    const GLuint id = glCreateShader(type);
    GLint ok;
    glShaderSource(id, 1, &src, NULL);
    glCompileShader(id);
    glGetShaderiv(id, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char log[512] = {0};
        glGetShaderInfoLog(id, sizeof(log), NULL, log);
        fprintf(stderr, "MSAA shader compilation failed %s\n", log);
        glDeleteShader(id);
        return 0;
    }
    return id;
}

// Reference the sums and first position of each Mesa pan_samples.c grid
// in units of 1/16 pixel. The first sample is selected by glSampleCoverage.
static void sample_color(unsigned pass, int rgba[4])
{
    const int n = requested;
    const int first[] = {0, n == 2 ? 12 : n == 4 ? 6 : 9,
                           n == 2 ? 12 : n == 4 ? 2 : n == 8 ? 5 : 9};
    const int sum = n == 16 ? 120 : 8 * n;
    const int all[] = {n * (n - 1) / 2, sum, sum};
    for (int c = 0; c < 3; ++c) {
        const int s = pass == 0 ? all[c] : pass == 1 ? first[c] : all[c] - first[c];
        rgba[c] = (255 * s + 8 * n) / (16 * n);
    }
}

// Separate jobs reuse one multisampled depth attachment. Only the first
// clears Z. Reads after each pass prevent the driver from coalescing them.
static void draw_reload(unsigned pass, GLint uniform)
{
    if (pass < 2) {
        glEnable(GL_SCISSOR_TEST);
        if (!pass)
            glScissor(2, 3, 12, 10);
        else
            glScissor(1, 2, 14, 12);
    }
    glUniform4f(uniform, pass == 0, pass == 2, pass == 1, 1.f);
    glDrawArrays(GL_TRIANGLES, 3 * pass, 3);
    glDisable(GL_SCISSOR_TEST);
    glFinish();
}

static void reload_color(int x, int y, unsigned pass, int rgba[4])
{
    const int clipped = x >= 2 && x < 14 && y >= 3 && y < 13;
    const int inside = x >= 1 && x < 15 && y >= 2 && y < 14;
    const int near = !clipped ? 0 : requested == 1 ? (x < width / 2 ? 255 : 0) :
                     x + y > 15 ? 0 : x + y == 15 ? 128 : 255;
    rgba[0] = pass ? 0 : near;
    rgba[1] = pass == 2 && !inside ? 255 : 0;
    rgba[2] = pass == 1 && inside ? 255 - near : 0;
}

// Store 0xab on covered samples, preserving the high nibble of 0xa5.
// A back face selects those samples and increments the rest to 0xa6.
// The last job selects just the incremented samples after a second reload.
static void draw_stencil(unsigned pass, GLint uniform)
{
    const GLenum face = pass == 1 ? GL_BACK : GL_FRONT;
    glFrontFace(pass == 1 ? GL_CW : GL_CCW);
    glStencilFunc(GL_NEVER, 0, 0xff);
    glStencilOp(GL_KEEP, GL_KEEP, GL_KEEP);
    glStencilMask(0x0f);
    glStencilFuncSeparate(face, pass ? GL_EQUAL : GL_ALWAYS,
                          pass == 0 ? 0x3b : pass == 1 ? 0xab : 0xa6, 0xff);
    glStencilOpSeparate(face, pass == 1 ? GL_INCR : GL_KEEP, GL_ZERO,
                        pass == 0 ? GL_REPLACE : pass == 1 ? GL_INVERT : GL_KEEP);
    glDepthFunc(pass == 0 ? GL_LESS : pass == 1 ? GL_GREATER : GL_ALWAYS);
    glUniform4f(uniform, pass == 0, pass == 2, pass == 1, 1.f);
    // The blue pass must load red from the matching sample and add it.
    if (retain && pass == 1) {
        glEnable(GL_BLEND);
        glBlendFunc(GL_ONE, GL_ONE);
    }
    glDrawArrays(GL_TRIANGLES, pass ? 3 : 0, 3);
    if (retain && pass == 1)
        glDisable(GL_BLEND);
    glFinish();
}

static int readback(const GLuint *fb, unsigned pass, GLint uniform)
{
    GLubyte out[height][width][4];
    memset(out, 0, sizeof(out));
    const char *normal[] = {sample_id ? "sample-id" : "edge", "coverage", "inverted"};
    const char *alpha[] = {"alpha-0", "alpha-half", "alpha-1"};
    const char *depth[] = {"near-red", "far-blue", "outer-green"};
    const char *faces[] = {"front-write", "back-select", "front-select"};
    const char *name = stencil ? faces[pass] : reload ? depth[pass] : alpha_coverage ? alpha[pass] : normal[pass];
    glBindFramebuffer(GL_FRAMEBUFFER, fb[0]);
    if (!retain || !pass) {
        // Retain dark green on untouched samples until the third draw.
        glClearColor(0, retain ? .5f : 0.f, 0, 1);
        glClear(GL_COLOR_BUFFER_BIT |
                (depth_bits && (!(reload || stencil) || !pass) ? GL_DEPTH_BUFFER_BIT : 0) |
                (stencil && !pass ? GL_STENCIL_BUFFER_BIT : 0));
    }
    if (stencil) {
        draw_stencil(pass, uniform);
    } else if (reload) {
        draw_reload(pass, uniform);
    } else {
        if (alpha_coverage) {
            glEnable(GL_SAMPLE_ALPHA_TO_COVERAGE);
            glUniform4f(uniform, 1, 0, 0, pass * .5f);
        } else if (pass) {
            glEnable(GL_SAMPLE_COVERAGE);
            glSampleCoverage(1.f / requested, pass == 2);
        }
        if (depth_bits)
            glUniform4f(uniform, 1, 0, 0, 1);
        glDrawArrays(GL_TRIANGLES, pass || sample_id || alpha_coverage ? 3 : 0, 3);
        if (!pass && depth_bits) {
            // The far blue triangle must fill only samples missed by near red.
            glUniform4f(uniform, 0, 0, 1, 1);
            glDrawArrays(GL_TRIANGLES, 3, 3);
        }
    }
    if (!gl_ok("draw"))
        return 0;

    // Explicitly resolve a multisampled renderbuffer, or switch FBOs to
    // trigger the implicit resolve of the same texture under EXT_msrt.
    if (blit) {
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, fb[1]);
        glBlitFramebuffer(0, 0, width, height, 0, 0, width, height,
                          GL_COLOR_BUFFER_BIT, GL_NEAREST);
        if (!gl_ok("blit"))
            return 0;
    }
    glBindFramebuffer(GL_FRAMEBUFFER, fb[1]);
    glReadPixels(0, 0, width, height, GL_RGBA, GL_UNSIGNED_BYTE, out);
    if (!gl_ok("read"))
        return 0;

    const int interior = reload ? 4 : 1;
    const int component = (reload || stencil) && pass ? 3 - pass : 0;
    printf("MSAA %s interior=%u edge=%u exterior=%u\n", name,
           out[interior][interior][component], out[height / 2 - 1][width / 2][component], out[height - 2][width - 2][component]);
    for (int y = 0; y < height; ++y) {
        for (int x = 0; x < width; ++x) {
            const int step = (255 + requested / 2) / requested;
            const int delta = requested == 4 ? x + y - (width - 1) : x - width / 2;
            const int expected = pass == 1 ? step : pass == 2 ? 255 - step :
                                 delta < 0 ? 255 : delta == 0 ? 128 : 0;
            int ref[] = {expected, 0, !pass && depth_bits ? 255 - expected : 0, 255};
            if (reload)
                reload_color(x, y, pass, ref);
            if (stencil) {
                const int near = delta < 0 ? 255 : delta == 0 && requested > 1 ? 128 : 0;
                ref[0] = !pass || retain ? near : 0;
                ref[1] = pass == 2 ? 255 - near : retain ? (256 - near) / 2 : 0;
                ref[2] = pass == 1 || (pass && retain) ? near : 0;
            }
            if (sample_id)
                sample_color(pass, ref);
            if (alpha_coverage) {
                ref[0] = (255 * pass + 1) / 2;
                ref[3] = pass == 1 ? 191 : 255;
            }
            const GLubyte *p = out[y][x];
            if (abs(p[0] - ref[0]) > 1 || abs(p[1] - ref[1]) > (sample_id || stencil) ||
                abs(p[2] - ref[2]) > 1 || abs(p[3] - ref[3]) > alpha_coverage) {
                fprintf(stderr, "MSAA %s (%d,%d) expected=%d,%d,%d,%d got=%u,%u,%u,%u\n",
                        name, x, y, ref[0], ref[1], ref[2], ref[3], p[0], p[1], p[2], p[3]);
                return 0;
            }
        }
    }
    return 1;
}

static int supports(GLenum format)
{
    if (requested == 1)
        return 1;
    GLint n = 0, counts[32];
    glGetInternalformativ(GL_RENDERBUFFER, format, GL_NUM_SAMPLE_COUNTS, 1, &n);
    if (!gl_ok("query number of sample counts") || n < 0 || n > 32)
        return -1;
    if (!n)
        return 0;
    glGetInternalformativ(GL_RENDERBUFFER, format, GL_SAMPLES, n, counts);
    if (!gl_ok("query sample counts"))
        return -1;
    int found = 0;
    printf("MSAA format=0x%x supported=", format);
    for (int i = 0; i < n; ++i) {
        printf("%s%d", i ? "," : "", counts[i]);
        found |= counts[i] == requested;
    }
    puts("");
    return found;
}

static int run(void)
{
    GLfloat tri[][4] = {
        {-1,-1,0,1}, {1,-1,0,1}, {-1,1,0,1},
        {-1,-1,0,1}, {3,-1,0,1}, {-1,3,0,1},
        {-1,-1,.75f,1}, {3,-1,.75f,1}, {-1,3,.75f,1}
    };
    if (requested != 4) {
        // At x=width/2+15/32 exactly half of Mesa's rotated 2x and D3D 8x/16x
        // samples are covered. Avoid samples on the diagonal's boundary.
        tri[0][0] = -3;
        tri[1][0] = tri[2][0] = 15.f / (16.f * width);
        tri[2][1] = 3;
    }
    if (depth_bits)
        for (unsigned i = 0; i < 6; ++i)
            tri[i][2] = i < 3 ? -.5f : .5f;
    const char *extensions = (const char *)glGetString(GL_EXTENSIONS);
    const PFNGLFRAMEBUFFERTEXTURE2DMULTISAMPLEEXTPROC attach =
        (PFNGLFRAMEBUFFERTEXTURE2DMULTISAMPLEEXTPROC)
            eglGetProcAddress("glFramebufferTexture2DMultisampleEXT");
    printf("MSAA renderer=%s version=%s\n", glGetString(GL_RENDERER), glGetString(GL_VERSION));
    if (!blit && (!attach || !extensions ||
                  !strstr(extensions, "GL_EXT_multisampled_render_to_texture"))) {
        fprintf(stderr, "MSAA missing GL_EXT_multisampled_render_to_texture\n");
        return 77;
    }
    const GLenum depth_format = stencil && !depth_bits ? GL_STENCIL_INDEX8 :
                                stencil && depth_bits == 32 ? GL_DEPTH32F_STENCIL8 :
                                stencil ? GL_DEPTH24_STENCIL8 :
                                depth_bits == 16 ? GL_DEPTH_COMPONENT16 :
                                depth_bits == 24 ? GL_DEPTH_COMPONENT24 : GL_DEPTH_COMPONENT32F;
    if (sample_id && (!extensions || !strstr(extensions, "GL_OES_sample_variables"))) {
        fprintf(stderr, "MSAA missing GL_OES_sample_variables\n");
        return 77;
    }
    const int color_ok = supports(GL_RGBA8);
    const int depth_ok = (depth_bits || stencil) ? supports(depth_format) : 1;
    if (color_ok < 0 || depth_ok < 0)
        return 2;
    if (!color_ok || !depth_ok)
        return 77;

    const int ms = requested == 1 ? 0 : requested;
    GLuint fb[2], tex, vbo;
    glGenTextures(1, &tex);
    glBindTexture(GL_TEXTURE_2D, tex);
    glTexStorage2D(GL_TEXTURE_2D, 1, GL_RGBA8, width, height);
    glGenFramebuffers(2, fb);
    glBindFramebuffer(GL_FRAMEBUFFER, fb[1]);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0);
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
        return 2;
    glBindFramebuffer(GL_FRAMEBUFFER, fb[0]);
    if (blit) {
        GLuint color;
        glGenRenderbuffers(1, &color);
        glBindRenderbuffer(GL_RENDERBUFFER, color);
        glRenderbufferStorageMultisample(GL_RENDERBUFFER, ms, GL_RGBA8, width, height);
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER, color);
    } else {
        attach(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex, 0, requested);
    }
    if (depth_bits || stencil) {
        GLuint depth;
        glGenRenderbuffers(1, &depth);
        glBindRenderbuffer(GL_RENDERBUFFER, depth);
        glRenderbufferStorageMultisample(GL_RENDERBUFFER, ms, depth_format, width, height);
        const GLenum attachment = !stencil ? GL_DEPTH_ATTACHMENT :
                                  depth_bits ? GL_DEPTH_STENCIL_ATTACHMENT : GL_STENCIL_ATTACHMENT;
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, attachment, GL_RENDERBUFFER, depth);
        if (stencil) {
            glEnable(GL_STENCIL_TEST);
            glClearStencil(0xa5);
        }
        if (depth_bits) {
            glClearDepthf(1.f);
            glDepthFunc(GL_LESS);
            glEnable(GL_DEPTH_TEST);
        }
    }
    if (!gl_ok("attach") || glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE)
        return 3;
    GLint samples = 0, buffers = 0, depth = 0;
    glGetIntegerv(GL_SAMPLES, &samples);
    glGetIntegerv(GL_SAMPLE_BUFFERS, &buffers);
    glGetIntegerv(GL_DEPTH_BITS, &depth);
    if (stencil) {
        GLint bits = 0;
        glGetIntegerv(GL_STENCIL_BITS, &bits);
        printf("MSAA stencil=%d\n", bits);
        if (bits != 8)
            return 4;
    }
    printf("MSAA samples=%d buffers=%d depth=%d\n", samples, buffers, depth);
    if (!gl_ok("sample count") || samples != ms || buffers != !!ms || depth != depth_bits)
        return 4;

    const GLuint vs = shader(GL_VERTEX_SHADER, sample_id ?
        "#version 310 es\nlayout(location=0) in vec4 pos; void main(){gl_Position=pos;}" :
        "#version 300 es\nlayout(location=0) in vec4 pos; void main(){gl_Position=pos;}");
    const GLuint fs = shader(GL_FRAGMENT_SHADER, sample_id ?
        "#version 310 es\n#extension GL_OES_sample_variables : require\n"
        "precision highp float; out vec4 c; void main(){"
        "c=vec4(float(gl_SampleID)/16.0,gl_SamplePosition,1);}" :
        depth_bits || alpha_coverage || stencil ?
        "#version 300 es\nprecision mediump float; uniform vec4 color; out vec4 c; void main(){c=color;}" :
        "#version 300 es\nprecision mediump float; out vec4 c; void main(){c=vec4(1,0,0,1);}");
    if (!vs || !fs)
        return 5;
    const GLuint program = glCreateProgram();
    glAttachShader(program, vs);
    glAttachShader(program, fs);
    glLinkProgram(program);
    GLint linked;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    if (!linked) {
        char log[512] = {0};
        glGetProgramInfoLog(program, sizeof(log), NULL, log);
        fprintf(stderr, "MSAA program link failed %s\n", log);
        return 6;
    }
    glUseProgram(program);
    const GLint uniform = glGetUniformLocation(program, "color");
    if ((depth_bits || alpha_coverage || stencil) && uniform < 0)
        return 6;
    glGenBuffers(1, &vbo);
    glBindBuffer(GL_ARRAY_BUFFER, vbo);
    glBufferData(GL_ARRAY_BUFFER, (reload ? 9 : 6) * sizeof(tri[0]), tri, GL_STATIC_DRAW);
    glVertexAttribPointer(0, 4, GL_FLOAT, GL_FALSE, sizeof(tri[0]), NULL);
    glEnableVertexAttribArray(0);
    glDisable(GL_DITHER);
    glViewport(0, 0, width, height);
    for (unsigned i = 0; i < 3; ++i)
        if (!readback(fb, i, uniform))
            return 7 + i;
    printf("MSAA PASS samples=%d pixels=%d passes=3 depth=%d sample_id=%d alpha=%d blit=%d%s%s\n",
           requested, width * height, depth_bits, sample_id, alpha_coverage, blit, stencil ? " stencil=8" : reload ? " reload=1" : "",
           retain ? " retain=1" : "");
    return 0;
}

int main(int argc, char **argv)
{
    int stencil_only = 0;
    for (int i = 1; i < argc; ++i) {
        char extra;
        int n;
        if (sscanf(argv[i], "--samples=%d%c", &n, &extra) == 1 &&
            (n == 1 || n == 2 || n == 4 || n == 8 || n == 16))
            requested = n;
        else if (sscanf(argv[i], "--size=%d%c", &n, &extra) == 1 && (n == 32 || n == 128))
            width = height = n;
        else if (sscanf(argv[i], "--depth=%d%c", &n, &extra) == 1 &&
                 (n == 16 || n == 24 || n == 32))
            depth_bits = n;
        else if (!strcmp(argv[i], "--sample-id"))
            sample_id = 1;
        else if (!strcmp(argv[i], "--alpha"))
            alpha_coverage = 1;
        else if (!strcmp(argv[i], "--blit"))
            blit = 1;
        else if (!strcmp(argv[i], "--retain"))
            retain = 1;
        else if (!strcmp(argv[i], "--stencil"))
            stencil = 1;
        else if (!strcmp(argv[i], "--stencil-only"))
            stencil_only = 1;
        else if (!strcmp(argv[i], "--reload"))
            reload = 1;
        else {
            fprintf(stderr, "usage: %s [--samples=1|2|4|8|16] [--size=32|128] [--blit] "
                            "[--depth=16|24|32|--sample-id|--alpha] [--reload|--stencil|--stencil-only] [--retain]\n", argv[0]);
            return 64;
        }
    }
    // Single-sample renderbuffers larger than one tile let Panfrost
    // choose sparse or tiled AFBC without requesting a modifier.
    if (width != 16 && requested != 1)
        return 64;
    if ((retain || (requested == 1 && !reload)) && !stencil && !stencil_only)
        return 64;
    if (stencil_only && (depth_bits || stencil))
        return 64;
    if (stencil || stencil_only) {
        if ((requested != 1 && requested != 4) || reload || depth_bits == 16)
            return 64;
        if (!depth_bits && !stencil_only)
            depth_bits = 24;
        stencil = blit = 1;
    }
    if (!!(depth_bits || stencil) + sample_id + alpha_coverage > 1)
        return 64;
    if (reload && ((requested != 1 && requested != 4) || !blit || !depth_bits)) {
        fprintf(stderr, "--reload requires --blit, --depth=16|24|32, and 1 or 4 samples\n");
        return 64;
    }
    const EGLint attr[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
                           EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT, EGL_NONE};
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
    const int rc = run();
    eglMakeCurrent(dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroyContext(dpy, ctx);
    eglDestroySurface(dpy, surface);
    eglTerminate(dpy);
    return rc;
}
