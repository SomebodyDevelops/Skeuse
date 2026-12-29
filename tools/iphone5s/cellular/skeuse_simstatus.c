/* SPDX-License-Identifier: GPL-2.0-or-later
 * Print the SIM status over a new connection (iOS 6, 32-bit). Exit 0 with a status, 1 without. Gives up after 5 s: a call
 * to a phone service that has not checked in yet would wait for it. Sign with spi.plist. */
typedef struct { int domain, code; } Result;
extern int printf(const char *, ...); extern unsigned alarm(unsigned); extern void *dlopen(const char *, int), *dlsym(void *, const char *);
extern unsigned char CFStringGetCString(const void *, char *, long, unsigned);
static void quiet(void) {}
int main(void) {
    alarm(5);
    void *h = dlopen("/System/Library/Frameworks/CoreTelephony.framework/CoreTelephony", 1);
    void *(*create)(void *, void (*)(void), void *) = dlsym(h, "_CTServerConnectionCreate");
    Result (*get)(void *, const void **) = dlsym(h, "_CTServerConnectionGetSIMStatus");
    const void *s = 0; void *c = create && get ? create(0, quiet, 0) : 0; char b[80] = "";
    if (!c) return 1;
    Result r = get(c, &s);
    if (r.domain || r.code || !s || !CFStringGetCString(s, b, 79, 0x08000100)) return 1;
    printf("%s\n", b); return 0;
}
