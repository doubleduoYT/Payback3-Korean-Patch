/* Link-time stub (never shipped).  libpb3ko.so takes over the libOpenSLES.so
 * DT_NEEDED slot of libpayback3.so, so it must pull libOpenSLES.so in itself. */
int slCreateEngine(void) { return 0; }
