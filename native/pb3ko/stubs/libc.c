/* Link-time stubs only (never shipped): give lld the DT_NEEDED names and
 * symbols that the device's bionic libraries provide at run time. */
void *memcpy(void *d, const void *s, unsigned long n) { return d; }
void *memset(void *d, int c, unsigned long n) { return d; }
int memcmp(const void *a, const void *b, unsigned long n) { return 0; }
int pthread_create(void *t, const void *a, void *(*f)(void *), void *x) { return 0; }
int pthread_detach(long t) { return 0; }
int dl_iterate_phdr(void *cb, void *d) { return 0; }
