/* Host unit test for kotext.c:  cc -I../src test_kotext.c ../src/kotext.c */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "kotext.h"

static int fails;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); fails++; } } while (0)

static float sprites[0x311 * 7];
static const int32_t font_base[2] = {0x212, 0x5e};
static uint8_t upper[256], lower[256];
static unsigned char blob[64 + 12 * 400];

static ko_ctx make_ctx(int nglyphs)
{
    ko_map_header *h = (ko_map_header *)blob;
    memset(blob, 0, sizeof blob);
    memcpy(h->magic, KO_MAP_MAGIC, 8);
    h->version = KO_MAP_VERSION;
    h->count = nglyphs;
    h->tex_w = 2048;
    h->tex_h = 4096;
    h->k = 0.8f;
    h->glyph_center = 14.0f;
    h->cap_center = 11.0f;
    h->ref_h = 22.0f;
    ko_glyph *g = (ko_glyph *)(blob + 64);
    for (int i = 0; i < nglyphs; i++) {
        g[i].cp = 0xAC00 + i; /* 가, 각, 갂, ... */
        g[i].x = (i % 60) * 30;
        g[i].y = 2048 + (i / 60) * 30;
        g[i].w = 28;
        g[i].h = 28;
    }
    for (int b = 0; b < 256; b++) {
        upper[b] = (b >= 'a' && b <= 'z') || (b >= 0xE0 && b <= 0xFE && b != 0xF7) ? b - 0x20 : b;
        lower[b] = (b >= 'A' && b <= 'Z') || (b >= 0xC0 && b <= 0xDE && b != 0xD7) ? b + 0x20 : b;
    }
    for (int i = 0; i < 0x311 * 7; i++)
        sprites[i] = (float)i;
    /* font 0 'A': yoff 0, h (21+1)*2 at UI scale 2 */
    float *A = sprites + 7 * (0x211 + 'A');
    A[0] = 0.0f; A[6] = 44.0f;
    float *A1 = sprites + 7 * (0x5d + 'A');
    A1[0] = 50.0f; A1[6] = 82.0f;
    ko_ctx c = {sprites, 0x311, font_base, upper, lower, (ko_map_header *)blob, g};
    return c;
}

static char *utf8(uint32_t cp, char *o)
{
    if (cp < 0x80) *o++ = cp;
    else if (cp < 0x800) { *o++ = 0xC0 | cp >> 6; *o++ = 0x80 | (cp & 63); }
    else { *o++ = 0xE0 | cp >> 12; *o++ = 0x80 | (cp >> 6 & 63); *o++ = 0x80 | (cp & 63); }
    *o = 0;
    return o;
}

int main(void)
{
    ko_ctx c = make_ctx(400);
    CHECK(ko_map_valid(c.map));

    /* detection */
    CHECK(!ko_needs_conversion((const uint8_t *)"Hello"));
    CHECK(!ko_needs_conversion((const uint8_t *)"Caf\xe9 \xfc" "ber"));          /* CP1252 */
    CHECK(!ko_needs_conversion((const uint8_t *)"Caf\xc3\xa9"));              /* UTF-8 < U+100 */
    CHECK(ko_needs_conversion((const uint8_t *)"\xea\xb0\x80"));              /* 가 */
    CHECK(!ko_needs_conversion_n((const uint8_t *)"ab\xea\xb0\x80", 3));     /* cut */
    CHECK(ko_needs_conversion_n((const uint8_t *)"ab\xea\xb0\x80", 5));

    /* simple conversion: "A가B가각 é" */
    const uint8_t s1[] = "A\xea\xb0\x80" "B\xea\xb0\x80\xea\xb0\x81 \xc3\xa9\x02!";
    ko_conv cv;
    ko_conv_init(&cv, &c, s1, 0);
    CHECK(ko_conv_chunk(&cv) == 1);
    CHECK(cv.next == NULL);
    CHECK(cv.nslots == 2);
    CHECK(cv.out_len == 9);
    CHECK(cv.out[0] == 'A' && cv.out[2] == 'B');
    CHECK(cv.out[1] == cv.out[3] && cv.out[1] != cv.out[4]);
    CHECK(cv.out[6] == 0xE9 && cv.out[7] == 0x02 && cv.out[8] == '!');
    CHECK(cv.out[1] != 0xE9 && cv.out[4] != 0xE9 && cv.out[1] != 0xA0);
    CHECK(!ko_conv_chunk(&cv));

    /* apply / restore */
    float before[0x311 * 7];
    memcpy(before, sprites, sizeof sprites);
    ko_conv_init(&cv, &c, s1, 0);
    ko_conv_chunk(&cv);
    ko_apply(&cv, 0);
    float *e = sprites + 7 * (0x211 + cv.out[1]);
    CHECK(e[5] > 44.0f && e[5] < 46.0f);                 /* 28 * 0.8 * 2 = 44.8 */
    CHECK(e[1] == 0.0f && e[3] == 28.0f / 2048.0f);
    CHECK(e[2] == (2048.0f - 0.5f) / 4096.0f);
    CHECK(e[0] == 0.0f + 2.0f * 11.0f - 1.6f * 14.0f);
    CHECK(memcmp(before, sprites, sizeof sprites) != 0);
    ko_restore(&cv);
    CHECK(memcmp(before, sprites, sizeof sprites) == 0);

    /* font 1 uses its own sprite range and 'A' metrics */
    ko_apply(&cv, 1);
    e = sprites + 7 * (0x5d + cv.out[1]);
    CHECK(e[5] > 0.0f && e[0] != (float)(7 * (0x5d + cv.out[1])));
    ko_restore(&cv);
    CHECK(memcmp(before, sprites, sizeof sprites) == 0);

    /* case flags restrict the pool to bytes the case tables keep */
    ko_conv_init(&cv, &c, s1, 0x10);
    for (int i = 0; i < cv.npool; i++)
        CHECK(upper[cv.pool[i]] == cv.pool[i] && lower[cv.pool[i]] == cv.pool[i]);
    int small_pool = cv.npool;
    ko_conv_init(&cv, &c, s1, 0);
    CHECK(cv.npool > small_pool);

    /* chunking when there are more distinct glyphs than free bytes */
    char big[4000], *o = big;
    *o++ = 0x03; /* colour */
    for (int i = 0; i < 300; i++)
        o = utf8(0xAC00 + i, o);
    ko_conv_init(&cv, &c, (uint8_t *)big, 0);
    int chunks = 0, chars = 0;
    while (ko_conv_chunk(&cv)) {
        chunks++;
        if (chunks > 1)
            CHECK(cv.out[0] == 0x03); /* colour carried over */
        chars += cv.out_len - (chunks > 1 ? 1 : 0) - (chunks == 1 ? 1 : 0);
        CHECK(cv.nslots <= cv.npool);
    }
    CHECK(chunks == 3);
    CHECK(chars == 300);
    CHECK(cv.missing == 0);

    /* unknown characters and truncated / stray bytes */
    const uint8_t s2[] = "\xe4\xb8\x80x\xea\xb0\x80\xea";     /* 一 (no glyph), x, 가, cut */
    ko_conv_init(&cv, &c, s2, 0);
    ko_conv_chunk(&cv);
    CHECK(cv.out_len == 3 && cv.out[0] == '?' && cv.out[1] == 'x');
    CHECK(cv.missing == 1);
    const uint8_t s3[] = "\x80\xea\xb0\x80";                   /* stray continuation */
    ko_conv_init(&cv, &c, s3, 0);
    ko_conv_chunk(&cv);
    CHECK(cv.out_len == 1);

    /* CP1252 specials map to their bytes */
    CHECK(ko_cp1252_byte(0x2026) == 0x85 && ko_cp1252_byte(0x20AC) == 0x80);
    CHECK(ko_cp1252_byte(0xAC00) == -1);

    if (fails) {
        printf("%d failure(s)\n", fails);
        return 1;
    }
    printf("kotext: all tests passed\n");
    return 0;
}
