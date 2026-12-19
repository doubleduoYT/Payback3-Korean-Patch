/*
 * ini.h - optional run-time settings file, read once at start-up from
 *   /data/data/<package>/files/pb3ko.ini
 *   /storage/emulated/0/Android/data/<package>/files/pb3ko.ini
 * (later file wins).  Format: key=value lines, '#' or ';' comments.
 * Included by pb3ko.c.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef PB3KO_INI_H
#define PB3KO_INI_H

static int ko_open(const char *path)
{
    return (int)ko_syscall6(SYS_openat, AT_FDCWD, (long)path, 0 /* O_RDONLY */, 0, 0, 0);
}

static int read_file(const char *path, char *buf, int cap)
{
    int fd = ko_open(path);
    if (fd < 0)
        return -1;
    int n = 0;
    while (n < cap - 1) {
        long r = ko_syscall6(SYS_read, fd, (long)(buf + n), cap - 1 - n, 0, 0, 0);
        if (r <= 0)
            break;
        n += (int)r;
    }
    ko_syscall6(SYS_close, fd, 0, 0, 0, 0, 0);
    buf[n] = 0;
    return n;
}

static int str_eq(const char *a, int alen, const char *b)
{
    int i = 0;
    for (; i < alen && b[i]; i++)
        if (a[i] != b[i])
            return 0;
    return i == alen && !b[i];
}

static int parse_int(const char *s, int len, int *out)
{
    int v = 0, any = 0;
    for (int i = 0; i < len; i++) {
        if (s[i] >= '0' && s[i] <= '9') {
            v = v * 10 + (s[i] - '0');
            any = 1;
            if (v > 100000)
                return 0;
        } else if (s[i] != ' ' && s[i] != '\t') {
            return 0;
        }
    }
    if (any)
        *out = v;
    return any;
}

static void set_cat_list(ko_config *c, int cat, const char *v, int vlen)
{
    for (int i = 0; i < KO_NUM_SAMPLES; i++)
        if (c->sample_cat[i] == cat)
            c->sample_cat[i] = 0;
    int start = 0;
    for (int i = 0; i <= vlen; i++) {
        if (i == vlen || v[i] == ',') {
            int id;
            if (parse_int(v + start, i - start, &id) && id < KO_NUM_SAMPLES)
                c->sample_cat[id] = (uint8_t)cat;
            start = i + 1;
        }
    }
}

static void apply_kv(ko_config *c, const char *k, int klen, const char *v, int vlen)
{
    static const struct { const char *name; int cat; } lists[] = {
        {"shoot", CAT_SHOOT}, {"hit", CAT_HIT}, {"crash", CAT_CRASH}, {"ui", CAT_UI}};
    for (unsigned i = 0; i < sizeof lists / sizeof lists[0]; i++)
        if (str_eq(k, klen, lists[i].name)) {
            set_cat_list(c, lists[i].cat, v, vlen);
            return;
        }
    int x;
    if (!parse_int(v, vlen, &x))
        return;
    if (str_eq(k, klen, "text")) c->text = x != 0;
    else if (str_eq(k, klen, "haptics")) c->haptics = x != 0;
    else if (str_eq(k, klen, "touch")) c->touch = (uint8_t)(x < 0 ? 0 : x > TOUCH_ALL ? TOUCH_ALL : x);
    else if (str_eq(k, klen, "events")) c->events = x != 0;
    else if (str_eq(k, klen, "strength")) c->strength = (uint8_t)(x > 100 ? 100 : x);
    else if (str_eq(k, klen, "log_sounds")) c->log_sounds = x != 0;
    else if (str_eq(k, klen, "min_vol3d")) c->min_vol3d = (uint8_t)(x > 100 ? 100 : x);
    else if (str_eq(k, klen, "touch_ms")) c->ms[0] = (uint16_t)(x > 500 ? 500 : x);
    else if (str_eq(k, klen, "shoot_ms")) c->ms[CAT_SHOOT] = (uint16_t)(x > 500 ? 500 : x);
    else if (str_eq(k, klen, "hit_ms")) c->ms[CAT_HIT] = (uint16_t)(x > 500 ? 500 : x);
    else if (str_eq(k, klen, "crash_ms")) c->ms[CAT_CRASH] = (uint16_t)(x > 500 ? 500 : x);
    else if (str_eq(k, klen, "ui_ms")) c->ms[CAT_UI] = (uint16_t)(x > 500 ? 500 : x);
    else if (str_eq(k, klen, "min_interval_ms")) c->min_interval_ms = (uint16_t)(x > 5000 ? 5000 : x);
}

static void parse_ini(ko_config *c, const char *buf)
{
    const char *p = buf;
    while (*p) {
        const char *line = p;
        while (*p && *p != '\n')
            p++;
        const char *end = p;
        if (*p)
            p++;
        while (line < end && (*line == ' ' || *line == '\t'))
            line++;
        while (end > line && (end[-1] == '\r' || end[-1] == ' ' || end[-1] == '\t'))
            end--;
        if (line >= end || *line == '#' || *line == ';' || *line == '[')
            continue;
        const char *eq = line;
        while (eq < end && *eq != '=')
            eq++;
        if (eq >= end)
            continue;
        const char *ke = eq;
        while (ke > line && (ke[-1] == ' ' || ke[-1] == '\t'))
            ke--;
        const char *vs = eq + 1;
        while (vs < end && (*vs == ' ' || *vs == '\t'))
            vs++;
        apply_kv(c, line, (int)(ke - line), vs, (int)(end - vs));
    }
}

static void load_ini(ko_config *c)
{
    char pkg[128];
    int n = read_file("/proc/self/cmdline", pkg, sizeof pkg);
    if (n <= 0)
        return;
    for (int i = 0; i < n; i++)
        if (pkg[i] == ':' || pkg[i] == '/') { /* ":process" suffix or a path */
            pkg[i] = 0;
            break;
        }
    static const char *const pre[2] = {"/data/data/", "/storage/emulated/0/Android/data/"};
    char path[256], buf[4096];
    for (int k = 0; k < 2; k++) {
        int l = 0;
        for (const char *s = pre[k]; *s && l < 200; s++)
            path[l++] = *s;
        for (const char *s = pkg; *s && l < 230; s++)
            path[l++] = *s;
        for (const char *s = "/files/pb3ko.ini"; *s && l < 254; s++)
            path[l++] = *s;
        path[l] = 0;
        if (read_file(path, buf, sizeof buf) > 0) {
            parse_ini(c, buf);
            LOGI("settings read from %s", path);
        }
    }
}

#endif
