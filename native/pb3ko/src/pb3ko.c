/*
 * pb3ko.c - libpb3ko.so: Korean text layer and optional haptics for
 * Payback 3 3.0.3 (arm64-v8a).
 *
 * Loaded as a DT_NEEDED dependency of libpayback3.so (the patch tool renames
 * one of its NEEDED entries), so the constructor below runs after
 * libpayback3.so is mapped and relocated but before its own initialisers.
 * The constructor
 *   1. finds libpayback3.so with dl_iterate_phdr,
 *   2. checks that every hook site still holds the expected 3.0.3 prologue
 *      (any mismatch disables the hooks - nothing is patched),
 *   3. redirects the text draw / measure functions (and, if enabled, the
 *      sound functions and the touch JNI entry point) to the functions here.
 * Nothing here touches licensing, billing, ads, networking or anti-cheat.
 *
 * SPDX-License-Identifier: MIT
 */
#include "sys.h"
#include "kotext.h"
#include "config.h"
#include "hooks_gen.h"

/* ---- libpayback3.so 3.0.3 layout (ELF virtual addresses) ---------------- */
#define PB3_SPRITES 0x2f96e04u     /* float[0x311][7] FE sprite table (.bss) */
#define PB3_NSPRITES 0x311
#define PB3_FONT_BASE 0x4e020u     /* int32[2] {0x212, 0x5e} */
#define PB3_UPPER 0x6dde0u         /* uint8[256] upper-case table */
#define PB3_LOWER 0x6dee0u         /* uint8[256] lower-case table */
#define PB3_TOUCH_NAME 0x5c6f68u   /* JNINativeMethod {name, sig, fn} */
#define PB3_TOUCH_NAME_VAL 0x616f3u /* "onTouchEventNative" */
#define PB3_TOUCH_FN_VAL 0x56f22cu
/* Menu/UI buttons play 2D sample 0x20 when pressed (92 call sites, all button handlers).
 * The in-game HUD icons (exit vehicle, weapon selector, ...) use it too; their code lies in
 * 0x208a0c..0x20f6c8 and counts as controls, so it is left out. */
#define PB3_UI_CLICK 0x20u
#define PB3_HUD_LO 0x208a0cu
#define PB3_HUD_HI 0x20f6c8u

/* ---- blobs patched by pb3kpatch ----------------------------------------- */
#define GLYPH_CAPACITY 12000
#define GLYPH_BLOB_SIZE (32 + 64 + 12 * GLYPH_CAPACITY)
__attribute__((used, aligned(16), section(".rodata.pb3ko_blob")))
const uint8_t pb3ko_glyph_blob[GLYPH_BLOB_SIZE] = "PB3KO-GLYPHBLOB";

#define CFG_BLOB_SIZE (16 + sizeof(ko_config))
__attribute__((used, aligned(16), section(".rodata.pb3ko_blob")))
const uint8_t pb3ko_config_blob[CFG_BLOB_SIZE] = "PB3KO-CONFIGBLB";

static const void *launder(const void *p)
{
    __asm__("" : "+r"(p));
    return p;
}

/* ---- state -------------------------------------------------------------- */
static uintptr_t g_base;
static ko_ctx g_ctx;
static int g_text_on;
static ko_config g_cfg;

extern uintptr_t g_cont_draw, g_cont_measure, g_cont_measure_n, g_cont_draw2,
    g_cont_playsound, g_cont_addsound;

typedef void (*draw_fn)(float, float, unsigned, const uint8_t *, uint64_t, unsigned);
typedef float (*measure_fn)(unsigned, const uint8_t *, unsigned);
typedef float (*measure_n_fn)(unsigned, const uint8_t *, int, unsigned);
typedef void (*draw2_fn)(float, float, float, float, unsigned, const uint8_t *, uint64_t, unsigned);
typedef int (*playsound_fn)(unsigned, int);
typedef uint64_t (*addsound_fn)(float, unsigned, int, int, float *);

void o_draw(float, float, unsigned, const uint8_t *, uint64_t, unsigned);
float o_measure(unsigned, const uint8_t *, unsigned);
float o_measure_n(unsigned, const uint8_t *, int, unsigned);
void o_draw2(float, float, float, float, unsigned, const uint8_t *, uint64_t, unsigned);
int o_playsound(unsigned, int);
uint64_t o_addsound(float, unsigned, int, int, float *);

/* ---- recursive lock (the renderer is effectively single threaded) ------- */
static volatile int g_owner;
static int g_logged_missing;

static int lock_mine(void) { return __atomic_load_n(&g_owner, __ATOMIC_ACQUIRE) == ko_gettid(); }
static void lock(void)
{
    int t = ko_gettid();
    for (;;) {
        int z = 0;
        if (__atomic_compare_exchange_n(&g_owner, &z, t, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED))
            return;
        ko_yield();
    }
}
static void unlock(void) { __atomic_store_n(&g_owner, 0, __ATOMIC_RELEASE); }

static void note_missing(ko_conv *cv)
{
    if (cv->missing && g_logged_missing < 20) {
        g_logged_missing++;
        LOGW("%d character(s) without glyph or slot drawn as '?'", cv->missing);
    }
}

/* ---- text hooks --------------------------------------------------------- */
/* Width of the whole converted string (sum over chunks). */
static float measure_chunks(unsigned font, const uint8_t *s, unsigned flags, ko_conv *cv)
{
    float w = 0.0f;
    ko_conv_init(cv, &g_ctx, s, flags);
    while (ko_conv_chunk(cv)) {
        ko_apply(cv, font);
        w += o_measure(font, cv->out, flags);
        ko_restore(cv);
    }
    note_missing(cv);
    return w;
}

static void hk_draw(float x, float y, unsigned font, const uint8_t *s, uint64_t color, unsigned flags)
{
    if (!g_text_on || font > 1 || !s || lock_mine() || !ko_needs_conversion(s)) {
        o_draw(x, y, font, s, color, flags);
        return;
    }
    lock();
    ko_conv cv;
    ko_conv_init(&cv, &g_ctx, s, flags);
    ko_conv_chunk(&cv);
    if (!cv.next || (flags & 0x600)) {
        /* common case: one chunk (scaled 0x600 variants are never split) */
        ko_apply(&cv, font);
        o_draw(x, y, font, cv.out, color, flags);
        ko_restore(&cv);
    } else {
        /* more distinct characters than borrowable bytes: draw in pieces */
        unsigned f = flags & ~0xFu;
        float total = measure_chunks(font, s, f, &cv);
        float cx = x;
        if ((flags & 0xF) == 1)
            cx = x - total * 0.5f;
        else if ((flags & 0xF) == 2)
            cx = x - total;
        ko_conv_init(&cv, &g_ctx, s, flags);
        while (ko_conv_chunk(&cv)) {
            ko_apply(&cv, font);
            float w = o_measure(font, cv.out, f);
            o_draw(cx, y, font, cv.out, color, f);
            ko_restore(&cv);
            cx += w;
        }
    }
    note_missing(&cv);
    unlock();
}

static float hk_measure(unsigned font, const uint8_t *s, unsigned flags)
{
    if (!g_text_on || font > 1 || !s || lock_mine() || !ko_needs_conversion(s))
        return o_measure(font, s, flags);
    lock();
    ko_conv cv;
    float w = measure_chunks(font, s, flags, &cv);
    unlock();
    return w;
}

static float hk_measure_n(unsigned font, const uint8_t *s, int n, unsigned flags)
{
    if (!g_text_on || font > 1 || !s || n <= 0 || lock_mine() || !ko_needs_conversion_n(s, n))
        return o_measure_n(font, s, n, flags);
    uint8_t tmp[KO_OUT_MAX + 1];
    int i;
    for (i = 0; i < n && i < KO_OUT_MAX && s[i]; i++)
        tmp[i] = s[i];
    tmp[i] = 0;
    return hk_measure(font, tmp, flags);
}

static void hk_draw2(float a, float b, float c, float d, unsigned font, const uint8_t *s,
                     uint64_t color, unsigned flags)
{
    if (!g_text_on || font > 1 || !s || lock_mine() || !ko_needs_conversion(s)) {
        o_draw2(a, b, c, d, font, s, color, flags);
        return;
    }
    lock();
    ko_conv cv;
    ko_conv_init(&cv, &g_ctx, s, flags);
    ko_conv_chunk(&cv);
    if (cv.next)
        cv.missing++; /* not split: the rest of an over-long string is dropped */
    ko_apply(&cv, font);
    o_draw2(a, b, c, d, font, cv.out, color, flags);
    ko_restore(&cv);
    note_missing(&cv);
    unlock();
}

/* ---- haptics ------------------------------------------------------------ */
#include "haptics.h"

static int hk_playsound(unsigned s, int vol)
{
    uintptr_t ra = (uintptr_t)__builtin_return_address(0) - g_base;
    if (g_cfg.log_sounds)
        LOGI("sound2d sample=%u vol=%d from=0x%lx", s, vol, (unsigned long)ra);
    if (s == PB3_UI_CLICK && g_cfg.touch == TOUCH_BUTTONS && !(ra >= PB3_HUD_LO && ra < PB3_HUD_HI))
        haptics_touch();
    if (s < KO_NUM_SAMPLES && g_cfg.sample_cat[s])
        haptics_event(g_cfg.sample_cat[s], 1.0f);
    return o_playsound(s, vol);
}

static uint64_t hk_addsound(float vol, unsigned s, int p3, int p4, float *pos)
{
    if (g_cfg.log_sounds)
        LOGI("sound3d sample=%u vol=%.2f", s, (double)vol);
    if (s < KO_NUM_SAMPLES && g_cfg.sample_cat[s] && vol * 100.0f >= (float)g_cfg.min_vol3d)
        haptics_event(g_cfg.sample_cat[s], vol);
    return o_addsound(vol, s, p3, p4, pos);
}

typedef uint8_t (*touch_fn)(void *, void *, int64_t, void *, int32_t, int32_t, int32_t, int32_t,
                            int32_t, int64_t, int64_t, int32_t, int32_t, int32_t, int32_t, int32_t,
                            int32_t, float, float);
static touch_fn o_touch;

static uint8_t hk_touch(void *env, void *thiz, int64_t handle, void *ev, int32_t pointers,
                        int32_t history, int32_t device, int32_t source, int32_t action,
                        int64_t etime, int64_t dtime, int32_t fl, int32_t meta, int32_t abtn,
                        int32_t bstate, int32_t cls, int32_t edge, float px, float py)
{
    haptics_set_env(env); /* JavaVM for the vibration thread */
    int a = action & 0xFF;
    if (g_cfg.touch == TOUCH_ALL && (a == 0 /* ACTION_DOWN */ || a == 5 /* ACTION_POINTER_DOWN */))
        haptics_touch();
    return o_touch(env, thiz, handle, ev, pointers, history, device, source, action, etime, dtime,
                   fl, meta, abtn, bstate, cls, edge, px, py);
}

/* ---- patching helpers --------------------------------------------------- */
static void flush_icache(uintptr_t a, size_t n)
{
    uint64_t ctr;
    __asm__ volatile("mrs %0, ctr_el0" : "=r"(ctr));
    uintptr_t dline = 4u << ((ctr >> 16) & 0xF), iline = 4u << (ctr & 0xF);
    for (uintptr_t p = a & ~(dline - 1); p < a + n; p += dline)
        __asm__ volatile("dc cvau, %0" ::"r"(p) : "memory");
    __asm__ volatile("dsb ish" ::: "memory");
    for (uintptr_t p = a & ~(iline - 1); p < a + n; p += iline)
        __asm__ volatile("ic ivau, %0" ::"r"(p) : "memory");
    __asm__ volatile("dsb ish\n\tisb" ::: "memory");
}

#define PAGE_ALIGN_DOWN(a) ((a) & ~(uintptr_t)0x3FFF) /* 16 KiB covers 4 KiB pages too */

static int write_code(uintptr_t at, const uint32_t *words, int n)
{
    uintptr_t pg = PAGE_ALIGN_DOWN(at);
    size_t len = PAGE_ALIGN_DOWN(at + 4 * n - 1) + 0x4000 - pg;
    if (ko_mprotect((void *)pg, len, PROT_READ | PROT_WRITE | PROT_EXEC) != 0)
        return -1;
    volatile uint32_t *dst = (volatile uint32_t *)at;
    for (int i = 0; i < n; i++)
        dst[i] = words[i];
    ko_mprotect((void *)pg, len, PROT_READ | PROT_EXEC);
    flush_icache(at, 4 * n);
    return 0;
}

static int site_ok(int i)
{
    const uint32_t *code = (const uint32_t *)(g_base + hk_sites[i].off);
    for (int j = 0; j < 4; j++)
        if (code[j] != hk_sites[i].insn[j])
            return 0;
    return 1;
}

static int install(int i, void *fn, uintptr_t *cont)
{
    uintptr_t at = g_base + hk_sites[i].off;
    *cont = at + 16;
    uint32_t w[4];
    w[0] = 0x58000050u; /* ldr x16, #8 */
    w[1] = 0xd61f0200u; /* br x16 */
    w[2] = (uint32_t)(uintptr_t)fn;
    w[3] = (uint32_t)((uintptr_t)fn >> 32);
    if (write_code(at, w, 4) != 0) {
        LOGE("mprotect failed for %s", hk_sites[i].name);
        return -1;
    }
    return 0;
}

static int install_touch(void)
{
    uintptr_t *ent = (uintptr_t *)(g_base + PB3_TOUCH_NAME);
    if (ent[0] != g_base + PB3_TOUCH_NAME_VAL || ent[2] != g_base + PB3_TOUCH_FN_VAL) {
        LOGW("touch entry not as expected; touch haptics disabled");
        return -1;
    }
    uintptr_t pg = PAGE_ALIGN_DOWN((uintptr_t)&ent[2]);
    if (ko_mprotect((void *)pg, 0x4000, PROT_READ | PROT_WRITE) != 0) {
        LOGW("mprotect(relro) failed; touch haptics disabled");
        return -1;
    }
    o_touch = (touch_fn)ent[2];
    ent[2] = (uintptr_t)&hk_touch;
    ko_mprotect((void *)pg, 0x4000, PROT_READ);
    return 0;
}

/* ---- config ------------------------------------------------------------- */
#include "ini.h"

/* ---- init --------------------------------------------------------------- */
static int find_cb(struct dl_phdr_info *info, size_t sz, void *data)
{
    (void)sz;
    (void)data;
    const char *n = info->dlpi_name;
    if (!n)
        return 0;
    size_t l = 0;
    while (n[l])
        l++;
    static const char want[] = "libpayback3.so";
    size_t wl = sizeof(want) - 1;
    if (l < wl)
        return 0;
    for (size_t i = 0; i < wl; i++)
        if (n[l - wl + i] != want[i])
            return 0;
    if (l > wl && n[l - wl - 1] != '/' && n[l - wl - 1] != '!')
        return 0;
    g_base = info->dlpi_addr;
    return 1;
}

__attribute__((constructor)) static void pb3ko_init(void)
{
    const uint8_t *cb = launder(pb3ko_config_blob);
    memcpy(&g_cfg, cb + 16, sizeof g_cfg);
    if (__builtin_memcmp(g_cfg.magic, KO_CFG_MAGIC, 8) != 0) {
        memset(&g_cfg, 0, sizeof g_cfg);
        g_cfg.text = 1;
    }
    load_ini(&g_cfg);

    dl_iterate_phdr(find_cb, 0);
    if (!g_base) {
        LOGE("libpayback3.so not found; nothing hooked");
        return;
    }
    for (int i = 0; i < HK_COUNT; i++) {
        if (!site_ok(i)) {
            LOGE("unexpected code at %s (+0x%x): not Payback 3 3.0.3 arm64? nothing hooked",
                 hk_sites[i].name, hk_sites[i].off);
            return;
        }
    }

    const uint8_t *gb = launder(pb3ko_glyph_blob);
    const ko_map_header *map = (const ko_map_header *)(gb + 32);
    if (g_cfg.text && ko_map_valid(map) && map->count <= GLYPH_CAPACITY) {
        g_ctx.sprites = (float *)(g_base + PB3_SPRITES);
        g_ctx.nsprites = PB3_NSPRITES;
        g_ctx.font_base = (const int32_t *)(g_base + PB3_FONT_BASE);
        g_ctx.upper = (const uint8_t *)(g_base + PB3_UPPER);
        g_ctx.lower = (const uint8_t *)(g_base + PB3_LOWER);
        g_ctx.map = map;
        g_ctx.glyphs = (const ko_glyph *)(gb + 32 + 64);
        if (g_ctx.font_base[0] != 0x212 || g_ctx.font_base[1] != 0x5e) {
            LOGE("font table mismatch; text layer off");
        } else if (install(HK_DRAW, (void *)hk_draw, &g_cont_draw) == 0 &&
                   install(HK_MEASURE, (void *)hk_measure, &g_cont_measure) == 0 &&
                   install(HK_MEASURE_N, (void *)hk_measure_n, &g_cont_measure_n) == 0 &&
                   install(HK_DRAW2, (void *)hk_draw2, &g_cont_draw2) == 0) {
            g_text_on = 1;
            LOGI("text layer on: %u glyphs, atlas %ux%u", map->count, map->tex_w, map->tex_h);
        }
    } else if (g_cfg.text) {
        LOGE("glyph map missing or invalid; text layer off");
    }

    if (g_cfg.haptics) {
        if (g_cfg.events || g_cfg.log_sounds || g_cfg.touch == TOUCH_BUTTONS) {
            if (install(HK_PLAYSOUND, (void *)hk_playsound, &g_cont_playsound) == 0 &&
                install(HK_ADDSOUND, (void *)hk_addsound, &g_cont_addsound) == 0)
                LOGI("sound hooks on (events=%d log=%d buttons=%d)", g_cfg.events, g_cfg.log_sounds,
                     g_cfg.touch == TOUCH_BUTTONS);
        }
        if (g_cfg.touch || g_cfg.events)
            install_touch(); /* also hands the JavaVM to the vibration thread */
        haptics_start(&g_cfg);
    }
    LOGI("pb3ko %s ready (text=%d haptics=%d touch=%d events=%d strength=%d)", PB3KO_VERSION,
         g_text_on, g_cfg.haptics, g_cfg.touch, g_cfg.events, g_cfg.strength);
}
