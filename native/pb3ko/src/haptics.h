/*
 * haptics.h - vibration through android.os.Vibrator, driven from a worker
 * thread so that game / audio / input threads never block on JNI.
 * Included by pb3ko.c (single translation unit).
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef PB3KO_HAPTICS_H
#define PB3KO_HAPTICS_H

typedef void *jobject;
typedef void *jmethodID;

/* JNIEnv / JavaVM function table slots (jni.h order). */
#define JNI_FindClass 6
#define JNI_ExceptionClear 17
#define JNI_NewGlobalRef 21
#define JNI_DeleteLocalRef 23
#define JNI_GetMethodID 33
#define JNI_CallObjectMethod 34
#define JNI_CallBooleanMethod 37
#define JNI_CallVoidMethod 61
#define JNI_GetStaticMethodID 113
#define JNI_CallStaticObjectMethod 114
#define JNI_NewStringUTF 167
#define JNI_GetJavaVM 219
#define JNI_ExceptionCheck 228
#define JVM_AttachCurrentThreadAsDaemon 7

#define JFN(env, idx) ((*(void ***)(env))[idx])

static void *volatile h_vm;
static const ko_config *h_cfg;
static volatile int h_seq;
static volatile int h_ms, h_amp;
static int64_t h_last_ms;

static void haptics_set_env(void *env)
{
    if (h_vm || !env)
        return;
    void *vm = 0;
    if (((int (*)(void *, void **))JFN(env, JNI_GetJavaVM))(env, &vm) == 0 && vm)
        h_vm = vm;
}

static void futex_wake(volatile int *a) { ko_syscall6(SYS_futex, (long)a, 129, 1, 0, 0, 0); }
static void futex_wait(volatile int *a, int v, long ms)
{
    struct { long s, ns; } ts = {ms / 1000, (ms % 1000) * 1000000};
    ko_syscall6(SYS_futex, (long)a, 128, v, (long)&ts, 0, 0);
}

static void haptics_post(int ms, int strength)
{
    if (!h_cfg || !h_cfg->haptics || ms <= 0 || strength <= 0)
        return;
    int64_t now = ko_now_ms();
    if (now - h_last_ms < h_cfg->min_interval_ms)
        return;
    h_last_ms = now;
    if (strength > 100)
        strength = 100;
    h_ms = ms;
    h_amp = (strength * 255 + 50) / 100;
    if (h_amp < 1)
        h_amp = 1;
    __atomic_add_fetch(&h_seq, 1, __ATOMIC_RELEASE);
    futex_wake(&h_seq);
}

static void haptics_touch(void)
{
    if (h_cfg && h_cfg->touch)
        haptics_post(h_cfg->ms[0], h_cfg->strength);
}

static void haptics_event(int cat, float vol)
{
    if (!h_cfg || !h_cfg->events || cat <= 0 || cat >= CAT_COUNT)
        return;
    int s = h_cfg->strength;
    if (cat == CAT_HIT || cat == CAT_CRASH)
        s = s * 5 / 4; /* hits and crashes a little stronger */
    if (vol < 1.0f && vol > 0.0f)
        s = (int)((float)s * (0.5f + 0.5f * vol));
    haptics_post(h_cfg->ms[cat], s);
}

/* Java side, used only by the worker thread. */
static void *j_env;
static jobject j_vibrator, j_ve_cls;
static jmethodID j_create, j_vibrate;
static int j_amp_ctl;

static int jexc(void)
{
    if (((uint8_t (*)(void *))JFN(j_env, JNI_ExceptionCheck))(j_env)) {
        ((void (*)(void *))JFN(j_env, JNI_ExceptionClear))(j_env);
        return 1;
    }
    return 0;
}

static int java_init(void)
{
    void *env = j_env;
    jobject (*FindClass)(void *, const char *) = JFN(env, JNI_FindClass);
    jmethodID (*GetStaticMethodID)(void *, jobject, const char *, const char *) =
        JFN(env, JNI_GetStaticMethodID);
    jmethodID (*GetMethodID)(void *, jobject, const char *, const char *) = JFN(env, JNI_GetMethodID);
    jobject (*CallStaticObject)(void *, jobject, jmethodID, ...) = JFN(env, JNI_CallStaticObjectMethod);
    jobject (*CallObject)(void *, jobject, jmethodID, ...) = JFN(env, JNI_CallObjectMethod);
    uint8_t (*CallBoolean)(void *, jobject, jmethodID, ...) = JFN(env, JNI_CallBooleanMethod);
    jobject (*NewGlobalRef)(void *, jobject) = JFN(env, JNI_NewGlobalRef);
    jobject (*NewStringUTF)(void *, const char *) = JFN(env, JNI_NewStringUTF);

    jobject at = FindClass(env, "android/app/ActivityThread");
    if (jexc() || !at) return -1;
    jmethodID cur = GetStaticMethodID(env, at, "currentApplication", "()Landroid/app/Application;");
    if (jexc() || !cur) return -1;
    jobject app = CallStaticObject(env, at, cur);
    if (jexc() || !app) return 1; /* not yet: retry later */
    jobject ctx = FindClass(env, "android/content/Context");
    jmethodID gss = GetMethodID(env, ctx, "getSystemService", "(Ljava/lang/String;)Ljava/lang/Object;");
    if (jexc() || !gss) return -1;
    jobject vib = CallObject(env, app, gss, NewStringUTF(env, "vibrator"));
    if (jexc() || !vib) return -1;
    jobject vcls = FindClass(env, "android/os/Vibrator");
    jmethodID has = GetMethodID(env, vcls, "hasVibrator", "()Z");
    if (jexc() || !has || !CallBoolean(env, vib, has) || jexc()) {
        LOGW("device has no vibrator");
        return -1;
    }
    jmethodID hac = GetMethodID(env, vcls, "hasAmplitudeControl", "()Z");
    j_amp_ctl = hac && !jexc() && CallBoolean(env, vib, hac) && !jexc();
    j_vibrate = GetMethodID(env, vcls, "vibrate", "(Landroid/os/VibrationEffect;)V");
    jobject ve = FindClass(env, "android/os/VibrationEffect");
    if (jexc() || !ve || !j_vibrate) return -1;
    j_create = GetStaticMethodID(env, ve, "createOneShot", "(JI)Landroid/os/VibrationEffect;");
    if (jexc() || !j_create) return -1;
    j_vibrator = NewGlobalRef(env, vib);
    j_ve_cls = NewGlobalRef(env, ve);
    LOGI("haptics ready (amplitude control: %d)", j_amp_ctl);
    return 0;
}

static void java_vibrate(int ms, int amp)
{
    void *env = j_env;
    jobject (*CallStaticObject)(void *, jobject, jmethodID, ...) = JFN(env, JNI_CallStaticObjectMethod);
    void (*CallVoid)(void *, jobject, jmethodID, ...) = JFN(env, JNI_CallVoidMethod);
    void (*DeleteLocalRef)(void *, jobject) = JFN(env, JNI_DeleteLocalRef);
    if (!j_amp_ctl) {
        /* no amplitude control: express strength through the length */
        ms = ms * amp / 255;
        if (ms < 5)
            ms = 5;
        amp = -1; /* VibrationEffect.DEFAULT_AMPLITUDE */
    }
    jobject eff = CallStaticObject(env, j_ve_cls, j_create, (int64_t)ms, (int32_t)amp);
    if (jexc() || !eff)
        return;
    CallVoid(env, j_vibrator, j_vibrate, eff);
    jexc();
    DeleteLocalRef(env, eff);
}

static void *find_vm(void)
{
    if (h_vm)
        return h_vm;
    void *nh = dlopen("libnativehelper.so", 2 /* RTLD_NOW */);
    if (nh) {
        int (*get)(void **, int, int *) = dlsym(nh, "JNI_GetCreatedJavaVMs");
        void *vm = 0;
        int n = 0;
        if (get && get(&vm, 1, &n) == 0 && n > 0)
            h_vm = vm;
    }
    return h_vm;
}

static void sleep_ms(long ms)
{
    struct { long s, ns; } ts = {ms / 1000, (ms % 1000) * 1000000};
    ko_syscall6(SYS_nanosleep, (long)&ts, 0, 0, 0, 0, 0);
}

static void *haptics_thread(void *arg)
{
    (void)arg;
    void *vm;
    int tries = 0;
    while (!(vm = find_vm())) {
        sleep_ms(500);
        if (++tries > 240) { /* 2 minutes */
            LOGW("no JavaVM; haptics off");
            return 0;
        }
    }
    struct { int version; const char *name; void *group; } args = {0x00010006, "pb3ko-haptics", 0};
    int (*attach)(void *, void **, void *) = (*(void ***)vm)[JVM_AttachCurrentThreadAsDaemon];
    if (attach(vm, &j_env, &args) != 0 || !j_env) {
        LOGW("AttachCurrentThread failed; haptics off");
        return 0;
    }
    int r;
    tries = 0;
    while ((r = java_init()) == 1 && ++tries < 240)
        sleep_ms(500);
    if (r != 0) {
        LOGW("vibrator unavailable; haptics off");
        return 0;
    }
    int last = h_seq;
    for (;;) {
        int s = __atomic_load_n(&h_seq, __ATOMIC_ACQUIRE);
        if (s == last) {
            futex_wait(&h_seq, s, 1000);
            continue;
        }
        last = s;
        java_vibrate(h_ms, h_amp);
    }
    return 0;
}

static void haptics_start(const ko_config *cfg)
{
    h_cfg = cfg;
    if (!cfg->haptics || (!cfg->touch && !cfg->events))
        return;
    pthread_t t;
    if (pthread_create(&t, 0, haptics_thread, 0) == 0)
        pthread_detach(t);
    else
        LOGW("pthread_create failed; haptics off");
}

#endif
