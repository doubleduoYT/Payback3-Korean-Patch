/*
 * sys.h - the few libc / Android declarations libpb3ko needs.  The library
 * is built without an NDK sysroot (only clang + lld), so the prototypes are
 * declared here and resolved at run time from the device's libc/libdl/liblog.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef PB3KO_SYS_H
#define PB3KO_SYS_H

#include <stddef.h>
#include <stdint.h>
#include <stdarg.h>

#define PROT_READ 1
#define PROT_WRITE 2
#define PROT_EXEC 4

#define ANDROID_LOG_INFO 4
#define ANDROID_LOG_WARN 5
#define ANDROID_LOG_ERROR 6

typedef uint64_t Elf64_Addr;
typedef uint16_t Elf64_Half;
typedef uint32_t Elf64_Word;
typedef uint64_t Elf64_Xword;
typedef uint64_t Elf64_Off;
typedef struct {
    Elf64_Word p_type, p_flags;
    Elf64_Off p_offset;
    Elf64_Addr p_vaddr, p_paddr;
    Elf64_Xword p_filesz, p_memsz, p_align;
} Elf64_Phdr;

struct dl_phdr_info {
    Elf64_Addr dlpi_addr;
    const char *dlpi_name;
    const Elf64_Phdr *dlpi_phdr;
    Elf64_Half dlpi_phnum;
};

typedef long pthread_t;

/* libc / libdl / liblog */
int dl_iterate_phdr(int (*cb)(struct dl_phdr_info *, size_t, void *), void *data);
void *dlopen(const char *name, int flags);
void *dlsym(void *handle, const char *sym);
int pthread_create(pthread_t *t, const void *attr, void *(*fn)(void *), void *arg);
int pthread_detach(pthread_t t);
int __android_log_print(int prio, const char *tag, const char *fmt, ...);
int __android_log_vprint(int prio, const char *tag, const char *fmt, va_list ap);
void *memcpy(void *d, const void *s, size_t n);
void *memset(void *d, int c, size_t n);

/* raw syscalls (arm64 numbers) */
static inline long ko_syscall6(long n, long a, long b, long c, long d, long e, long f)
{
    register long x8 __asm__("x8") = n;
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e;
    register long x5 __asm__("x5") = f;
    __asm__ volatile("svc #0"
                     : "+r"(x0)
                     : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5)
                     : "memory", "cc");
    return x0;
}
#define SYS_openat 56
#define SYS_close 57
#define SYS_read 63
#define SYS_futex 98
#define SYS_nanosleep 101
#define SYS_sched_yield 124
#define SYS_gettid 178
#define SYS_mprotect 226
#define SYS_clock_gettime 113
#define AT_FDCWD (-100)

static inline int ko_gettid(void) { return (int)ko_syscall6(SYS_gettid, 0, 0, 0, 0, 0, 0); }
static inline long ko_mprotect(void *a, size_t len, int prot)
{
    return ko_syscall6(SYS_mprotect, (long)a, (long)len, prot, 0, 0, 0);
}
static inline void ko_yield(void) { ko_syscall6(SYS_sched_yield, 0, 0, 0, 0, 0, 0); }

static inline int64_t ko_now_ms(void)
{
    struct { long s, ns; } ts = {0, 0};
    ko_syscall6(SYS_clock_gettime, 1 /* CLOCK_MONOTONIC */, (long)&ts, 0, 0, 0, 0);
    return (int64_t)ts.s * 1000 + ts.ns / 1000000;
}

#define LOGI(...) __android_log_print(ANDROID_LOG_INFO, "pb3ko", __VA_ARGS__)
#define LOGW(...) __android_log_print(ANDROID_LOG_WARN, "pb3ko", __VA_ARGS__)
#define LOGE(...) __android_log_print(ANDROID_LOG_ERROR, "pb3ko", __VA_ARGS__)

#endif
