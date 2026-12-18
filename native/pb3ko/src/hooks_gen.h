/* Generated - see tramp.S.  SPDX-License-Identifier: MIT */
#ifndef PB3KO_HOOKS_GEN_H
#define PB3KO_HOOKS_GEN_H
#include <stdint.h>
enum {
    HK_DRAW = 0,
    HK_MEASURE = 1,
    HK_MEASURE_N = 2,
    HK_DRAW2 = 3,
    HK_PLAYSOUND = 4,
    HK_ADDSOUND = 5,
    HK_COUNT = 6
};
static const struct { const char *name; uint32_t off; uint32_t insn[4]; } hk_sites[HK_COUNT] = {
    {"draw", 0x22c564, {0x6db63bef, 0x6d0133ed, 0x6d022beb, 0x6d0323e9}},
    {"measure", 0x22bdb4, {0xfc1a0fe8, 0xa900fbfd, 0xf9000ffc, 0xa90267fa}},
    {"measure_n", 0x22c220, {0xfc1a0fe8, 0xa900fbfd, 0xf9000ffc, 0xa90267fa}},
    {"draw2", 0x22d1c8, {0xfc160fee, 0x6d0133ed, 0x6d022beb, 0x6d0323e9}},
    {"playsound", 0x1c9028, {0xa9bd7bfd, 0xf9000bf5, 0xa9024ff4, 0x910003fd}},
    {"addsound", 0x1c9ec0, {0xfc1a0fe8, 0xa900fbfd, 0xf9000ffb, 0xa90267fa}},
};
#endif
