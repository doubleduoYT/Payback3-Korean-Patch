/*
 * config.h - patch-time defaults (patched into the .so by pb3kpatch) and the
 * optional run-time override file pb3ko.ini.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef PB3KO_CONFIG_H
#define PB3KO_CONFIG_H

#include <stdint.h>

#define KO_CFG_MAGIC "PB3KOCF1"
#define KO_NUM_SAMPLES 128

enum { TOUCH_OFF = 0, TOUCH_BUTTONS = 1, TOUCH_ALL = 2 };
enum { CAT_NONE = 0, CAT_SHOOT = 1, CAT_HIT = 2, CAT_CRASH = 3, CAT_UI = 4, CAT_COUNT = 5 };

typedef struct {
    char magic[8];             /* "PB3KOCF1" */
    uint8_t text;              /* Korean text layer on/off */
    uint8_t haptics;           /* master switch */
    uint8_t touch;             /* TOUCH_OFF / TOUCH_BUTTONS / TOUCH_ALL */
    uint8_t events;            /* vibrate on mapped game sounds */
    uint8_t strength;          /* 0..100 */
    uint8_t log_sounds;        /* log sample ids to logcat (for mapping) */
    uint8_t min_vol3d;         /* 0..100, ignore quieter 3D sounds */
    uint8_t reserved0;
    uint16_t ms[CAT_COUNT];    /* vibration length per category (ms) */
    uint16_t min_interval_ms;  /* rate limit between vibrations */
    uint8_t reserved1[4];
    uint8_t sample_cat[KO_NUM_SAMPLES];
} ko_config;                   /* 8+8+10+2+4+128 = 160 bytes */

#endif
