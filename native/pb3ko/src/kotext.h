/*
 * kotext.h - platform independent part of the Payback 3 Korean text layer.
 *
 * The game's text renderer (draw / measure) only understands one byte per
 * character and maps every byte b of font f to sprite (font_base[f]-1+b) of
 * the FE sprite table (7 floats per sprite: yoff, u0, v0, u1, v1, w, h).
 *
 * To draw UTF-8 Korean without rewriting the renderer, each call is
 * converted: ASCII / CP1252 characters stay as they are and every other
 * character that has a glyph in our atlas is given a temporarily *borrowed*
 * byte value.  The sprite entries of the borrowed bytes are swapped to the
 * Korean glyph rectangles for the duration of the original call and restored
 * afterwards.  This file holds the conversion and sprite-swap logic so it can
 * be unit tested on the build host.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef PB3KO_KOTEXT_H
#define PB3KO_KOTEXT_H

#include <stdint.h>

#define KO_MAP_MAGIC "PB3KOGM1"
#define KO_MAP_VERSION 1u
#define KO_OUT_MAX 1000        /* engine copies strings into 1024-byte buffers */
#define KO_MAX_SLOTS 160

/* Glyph map, written by the patch tool into a reserved blob of the .so. */
typedef struct {
    char magic[8];             /* "PB3KOGM1" */
    uint32_t version;          /* KO_MAP_VERSION */
    uint32_t count;            /* number of ko_glyph records */
    uint16_t tex_w, tex_h;     /* FE atlas size in pixels */
    float k;                   /* atlas px -> font-0 px scale */
    float glyph_center;        /* ink centre, quad-relative atlas px */
    float cap_center;          /* cap centre of 'A', quad-relative font-0 px */
    float ref_h;               /* sprite h of font-0 'A' at scale 1 (=22) */
    uint32_t flags;
    uint8_t reserved[24];
} ko_map_header;               /* 64 bytes */

typedef struct {
    uint32_t cp;               /* Unicode code point, records sorted by cp */
    uint16_t x, y, w, h;       /* rectangle in the atlas (pixels) */
} ko_glyph;                    /* 12 bytes */

typedef struct {
    float *sprites;            /* FE sprite table, 7 floats per sprite */
    int nsprites;              /* 0x311 */
    const int32_t *font_base;  /* {0x212, 0x5e} */
    const uint8_t *upper;      /* engine's upper-case table (256 bytes) */
    const uint8_t *lower;      /* engine's lower-case table (256 bytes) */
    const ko_map_header *map;
    const ko_glyph *glyphs;
} ko_ctx;

typedef struct {
    uint8_t byte;
    uint16_t glyph;            /* index into ctx->glyphs */
} ko_slot;

typedef struct {
    const ko_ctx *ctx;
    const uint8_t *src;        /* original string */
    const uint8_t *next;       /* start of the next chunk, NULL when done */
    unsigned flags;
    uint8_t used[256];         /* bytes the string itself needs */
    uint8_t pool[256];
    int npool;
    uint8_t color;             /* last colour control byte seen (0 = none) */
    /* current chunk */
    uint8_t out[KO_OUT_MAX + 8];
    int out_len;
    ko_slot slots[KO_MAX_SLOTS];
    int nslots;
    int missing;               /* characters replaced by '?' */
    float saved[KO_MAX_SLOTS][7];
    int saved_font;
} ko_conv;

/* 1 if the map blob is valid. */
int ko_map_valid(const ko_map_header *m);

/* 1 if s (NUL terminated) contains a valid UTF-8 multi-byte sequence for a
 * code point >= U+0100, i.e. it must be converted.  CP1252 text never does. */
int ko_needs_conversion(const uint8_t *s);

/* Same, looking at no more than n bytes. */
int ko_needs_conversion_n(const uint8_t *s, int n);

/* Prepare a conversion of s.  flags are the engine's text flags (case bits
 * 0x10/0x20 restrict the borrowable bytes). */
void ko_conv_init(ko_conv *cv, const ko_ctx *ctx, const uint8_t *s, unsigned flags);

/* Convert the next chunk into cv->out.  Returns 0 when there is nothing
 * left.  When the borrowable bytes run out the chunk ends early and
 * cv->next points to the remainder. */
int ko_conv_chunk(ko_conv *cv);

/* Swap the sprite entries of the current chunk's slots for font f /
 * restore them. */
void ko_apply(ko_conv *cv, unsigned font);
void ko_restore(ko_conv *cv);

/* Sprite entry the glyph gets for font f (exposed for tests). */
void ko_glyph_entry(const ko_ctx *ctx, unsigned font, const ko_glyph *g, float out[7]);

/* Converted bytes of the current chunk (NUL terminated). */
const uint8_t *ko_conv_output(const ko_conv *cv);

/* Binary search; -1 if absent. */
int ko_find_glyph(const ko_ctx *ctx, uint32_t cp);

/* CP1252 byte for a code point, or -1. */
int ko_cp1252_byte(uint32_t cp);

#endif
