/*
 * kotext.c - UTF-8 -> borrowed-byte conversion and sprite swapping.
 * No libc dependencies; unit tested on the host (tests/test_kotext.c).
 *
 * SPDX-License-Identifier: MIT
 */
#include "kotext.h"

static const uint16_t cp1252_hi[32] = {
    0x20AC, 0, 0x201A, 0x0192, 0x201E, 0x2026, 0x2020, 0x2021,
    0x02C6, 0x2030, 0x0160, 0x2039, 0x0152, 0, 0x017D, 0,
    0, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2013, 0x2014,
    0x02DC, 0x2122, 0x0161, 0x203A, 0x0153, 0, 0x017E, 0x0178,
};

int ko_cp1252_byte(uint32_t cp)
{
    if (cp < 0x80)
        return (int)cp;
    if (cp >= 0xA0 && cp <= 0xFF)
        return (int)cp;
    for (int i = 0; i < 32; i++)
        if (cp1252_hi[i] && cp1252_hi[i] == cp)
            return 0x80 + i;
    return -1;
}

int ko_map_valid(const ko_map_header *m)
{
    static const char magic[8] = KO_MAP_MAGIC;
    if (!m)
        return 0;
    for (int i = 0; i < 8; i++)
        if (m->magic[i] != magic[i])
            return 0;
    return m->version == KO_MAP_VERSION && m->count > 0 && m->tex_w > 0 &&
           m->tex_h > 0 && m->k > 0.0f && m->ref_h > 0.0f;
}

/* Decode one UTF-8 sequence.  Returns the length (1..4) and sets *cp,
 * 0 at the terminating NUL (or end), -1 for a byte that does not start a
 * valid sequence, -2 for a sequence cut off by the end of the string. */
static int dec(const uint8_t *p, const uint8_t *end, uint32_t *cp)
{
    if ((end && p >= end) || !p[0])
        return 0;
    uint8_t c = p[0];
    if (c < 0x80) {
        *cp = c;
        return 1;
    }
    int n;
    uint32_t v, min;
    if (c >= 0xC2 && c <= 0xDF) { n = 2; v = c & 0x1F; min = 0x80; }
    else if (c >= 0xE0 && c <= 0xEF) { n = 3; v = c & 0x0F; min = 0x800; }
    else if (c >= 0xF0 && c <= 0xF4) { n = 4; v = c & 0x07; min = 0x10000; }
    else return -1;
    for (int i = 1; i < n; i++) {
        if ((end && p + i >= end) || !p[i])
            return -2;
        if ((p[i] & 0xC0) != 0x80)
            return -1;
        v = (v << 6) | (p[i] & 0x3F);
    }
    if (v < min || v > 0x10FFFF || (v >= 0xD800 && v <= 0xDFFF))
        return -1;
    *cp = v;
    return n;
}

int ko_needs_conversion_n(const uint8_t *s, int n)
{
    if (!s)
        return 0;
    const uint8_t *end = n >= 0 ? s + n : 0;
    for (const uint8_t *p = s; (!end || p < end) && *p; p++) {
        if (*p < 0xC4)  /* lead bytes below 0xC4 only encode < U+0100 */
            continue;
        uint32_t cp;
        int r = dec(p, end, &cp);
        if (r > 1 && cp >= 0x100)
            return 1;
    }
    return 0;
}

int ko_needs_conversion(const uint8_t *s)
{
    return ko_needs_conversion_n(s, -1);
}

int ko_find_glyph(const ko_ctx *ctx, uint32_t cp)
{
    int lo = 0, hi = (int)ctx->map->count - 1;
    while (lo <= hi) {
        int mid = (lo + hi) >> 1;
        uint32_t v = ctx->glyphs[mid].cp;
        if (v == cp)
            return mid;
        if (v < cp)
            lo = mid + 1;
        else
            hi = mid - 1;
    }
    return -1;
}

static int is_color(int b)
{
    return (b >= 1 && b <= 6) || b == 9 || b == 0x0B || b == 0x0F;
}

/* Byte value a character of the string occupies, or -1 if it needs a
 * borrowed byte (or '?'). */
static int fixed_byte(uint32_t cp)
{
    return ko_cp1252_byte(cp);
}

void ko_conv_init(ko_conv *cv, const ko_ctx *ctx, const uint8_t *s, unsigned flags)
{
    cv->ctx = ctx;
    cv->src = s;
    cv->next = s;
    cv->flags = flags;
    cv->color = 0;
    cv->out_len = 0;
    cv->nslots = 0;
    cv->missing = 0;
    cv->saved_font = -1;
    for (int i = 0; i < 256; i++)
        cv->used[i] = 0;
    const uint8_t *p = s;
    for (;;) {
        uint32_t cp;
        int n = dec(p, 0, &cp);
        if (n == 0 || n == -2)
            break;
        if (n < 0) { p++; continue; }
        int b = fixed_byte(cp);
        if (b >= 0)
            cv->used[b] = 1;
        p += n;
    }
    cv->used['?'] = 1;
    int case_mode = (flags & 0xF0) == 0x10 || (flags & 0xF0) == 0x20;
    cv->npool = 0;
    for (int b = 0x16; b < 0x100; b++) {
        if (b >= 0x20 && b < 0x7F)
            continue;
        if (b == 0xA0 || cv->used[b])
            continue;
        if (case_mode && (ctx->upper[b] != b || ctx->lower[b] != b))
            continue;
        cv->pool[cv->npool++] = (uint8_t)b;
    }
}

int ko_conv_chunk(ko_conv *cv)
{
    const ko_ctx *ctx = cv->ctx;
    const uint8_t *p = cv->next;
    if (!p)
        return 0;
    cv->out_len = 0;
    cv->nslots = 0;
    if (p != cv->src && cv->color)
        cv->out[cv->out_len++] = cv->color;
    int had_char = 0;
    for (;;) {
        if (cv->out_len >= KO_OUT_MAX) {
            cv->next = p;
            break;
        }
        uint32_t cp;
        int n = dec(p, 0, &cp);
        if (n == 0 || n == -2) {
            cv->next = 0;
            break;
        }
        if (n < 0) {          /* stray byte (e.g. a line split inside a char) */
            p++;
            continue;
        }
        int b = fixed_byte(cp);
        if (b < 0) {
            int gi = ko_find_glyph(ctx, cp);
            if (gi < 0) {
                b = '?';
                cv->missing++;
            } else {
                int s;
                for (s = 0; s < cv->nslots; s++)
                    if (cv->slots[s].glyph == gi)
                        break;
                if (s < cv->nslots) {
                    b = cv->slots[s].byte;
                } else if (cv->nslots < cv->npool && cv->nslots < KO_MAX_SLOTS) {
                    cv->slots[s].byte = cv->pool[cv->nslots];
                    cv->slots[s].glyph = (uint16_t)gi;
                    cv->nslots++;
                    b = cv->slots[s].byte;
                } else if (had_char) {
                    cv->next = p;  /* out of bytes: continue in the next chunk */
                    break;
                } else {
                    b = '?';
                    cv->missing++;
                }
            }
        }
        if (is_color(b))
            cv->color = (b == 1) ? 0 : (uint8_t)b;
        cv->out[cv->out_len++] = (uint8_t)b;
        had_char = 1;
        p += n;
    }
    cv->out[cv->out_len] = 0;
    return 1;
}

const uint8_t *ko_conv_output(const ko_conv *cv)
{
    return cv->out;
}

void ko_glyph_entry(const ko_ctx *ctx, unsigned font, const ko_glyph *g, float out[7])
{
    const ko_map_header *m = ctx->map;
    const float *A = ctx->sprites + 7 * (ctx->font_base[font] - 1 + 'A');
    float ratio = A[6] > 0.0f ? A[6] / m->ref_h : 1.0f;
    float s = ratio * m->k;
    float tw = (float)m->tex_w, th = (float)m->tex_h;
    out[0] = A[0] + ratio * m->cap_center - s * m->glyph_center;
    out[1] = (float)g->x / tw;
    out[2] = ((float)g->y - 0.5f) / th;
    out[3] = (float)(g->x + g->w) / tw;
    out[4] = ((float)(g->y + g->h) + 0.5f) / th;
    out[5] = s * (float)g->w;
    out[6] = s * (float)(g->h + 1);
}

void ko_apply(ko_conv *cv, unsigned font)
{
    const ko_ctx *ctx = cv->ctx;
    cv->saved_font = (int)font;
    for (int i = 0; i < cv->nslots; i++) {
        int idx = ctx->font_base[font] - 1 + cv->slots[i].byte;
        if (idx < 0 || idx >= ctx->nsprites)
            continue;
        float *e = ctx->sprites + 7 * idx;
        for (int j = 0; j < 7; j++)
            cv->saved[i][j] = e[j];
        float ne[7];
        ko_glyph_entry(ctx, font, &ctx->glyphs[cv->slots[i].glyph], ne);
        for (int j = 0; j < 7; j++)
            e[j] = ne[j];
    }
}

void ko_restore(ko_conv *cv)
{
    const ko_ctx *ctx = cv->ctx;
    if (cv->saved_font < 0)
        return;
    for (int i = cv->nslots - 1; i >= 0; i--) {
        int idx = ctx->font_base[cv->saved_font] - 1 + cv->slots[i].byte;
        if (idx < 0 || idx >= ctx->nsprites)
            continue;
        float *e = ctx->sprites + 7 * idx;
        for (int j = 0; j < 7; j++)
            e[j] = cv->saved[i][j];
    }
    cv->saved_font = -1;
}
