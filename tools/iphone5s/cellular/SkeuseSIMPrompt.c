/* SPDX-License-Identifier: GPL-2.0-or-later
 * SpringBoard tweak: open iOS 6's own SIM PIN screen when the Darwin notification "com.skeuse.simprompt" arrives, by calling
 * what the "Unlock" button of its SIM alert calls. The PIN goes straight from that screen to the phone service; it is never
 * read or logged here. iOS 10's phone service does not deliver iOS 6's "SIM status changed" message, so SpringBoard kept its
 * first answer: no alert for a locked SIM, and "Unlocking..." for ever after a right PIN. A thread asks for the real state
 * (every 3 s until the SIM is ready, then every 10 s) and hands changes to SpringBoard's own setter. Any other state than ready that
 * SpringBoard gets by itself is checked with the phone service first: SpringBoard's own connection sometimes gives a wrong one, which
 * showed "This iPhone must be used with an approved SIM" for some seconds with a working SIM. The state that decides whether iOS 6 shows its alert is written to /private/var/tmp/simprompt.log. */
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <string.h>
#include <pthread.h>
#include <unistd.h>
#define S(r, n, ...) r (*n)(__VA_ARGS__) = dlsym(RTLD_DEFAULT, #n)
static void (*set0)(void *, void *, const void *), (*update0)(void *, void *, int);   /* SpringBoard's own methods */
static void *cls(const char *n) { S(void *, objc_getClass, const char *); return objc_getClass(n); }
static void *call(void *o, const char *m) { S(void *, sel_registerName, const char *); S(void *, objc_msgSend, void *, void *); return o ? objc_msgSend(o, sel_registerName(m)) : 0; }
static void *iv(void *o, const char *n) {
    S(void *, object_getClass, void *); S(void *, class_getInstanceVariable, void *, const char *); S(long, ivar_getOffset, void *);
    void *v = o ? class_getInstanceVariable(object_getClass(o), n) : 0; return v ? (char *)o + ivar_getOffset(v) : 0;
}
static int b(void *p) { return p ? *(signed char *)p : -9; }
static int w(void *p) { return p ? *(int *)p : -9; }
static void ask(void *c, void *o, const void *n, const void *x, const void *i) {
    void *m = call(cls("SBSIMLockManager"), "sharedInstance"), *t = call(cls("SBTelephonyManager"), "sharedTelephonyManager");
    char s[80] = ""; void *q = call(t, "SIMStatus"); S(unsigned char, CFStringGetCString, const void *, char *, long, unsigned);
    if (q) CFStringGetCString(q, s, 79, 0x08000100);
    FILE *f = fopen("/private/var/tmp/simprompt.log", "a");
    if (f) {
        fprintf(f, "manager %d SIM %s fromCT %d status %d wasActivated %d neededUIM %d hadSIM %d suppress %d airplane %d alert %d entry %d\n", m != 0, s,
            (int)call(m, "_statusFromCT"), w(iv(m, "_status")), b(iv(m, "_wasActivated")), b(iv(m, "_neededUIM")), b(iv(m, "_hasHadSIMWhileNotBricked")),
            (int)call(m, "_shouldSuppressAlert") & 255, (int)call(t, "isInAirplaneMode") & 255, w(iv(m, "_currentAlert")) != 0, w(iv(m, "_lockEntryAlert")) != 0);
        fclose(f);
    }
    if (m && strstr(s, "PINLocked")) call(m, "attemptUnlock");
}
/* A new connection each time: the framework's own one keeps its last answer after the phone service restarts. */
typedef struct { int domain, code; } Result;
static void quiet(void) {}
static void *current(void) {
    S(void *, _CTServerConnectionCreate, void *, void (*)(void), void *); S(Result, _CTServerConnectionGetSIMStatus, void *, void **); S(void, CFRelease, void *);
    void *c = _CTServerConnectionCreate && _CTServerConnectionGetSIMStatus ? _CTServerConnectionCreate(0, quiet, 0) : 0, *s = 0;
    if (!c) return 0;
    Result e = _CTServerConnectionGetSIMStatus(c, &s); CFRelease(c);
    return e.domain || e.code ? 0 : s;                 /* one of the framework's constant strings */
}
/* Everything that touches SpringBoard's objects runs on its main thread. "sharedTelephonyManager" creates the manager if SpringBoard has not
 * done so yet, and creating it updates the status bar: from another thread, during a slow start, that aborted SpringBoard, again and
 * again. So: ask for the manager without creating it, and try again at the next check if there is none. */
static void apply(void *now) {
    S(unsigned char, CFEqual, const void *, const void *); S(void *, sel_registerName, const char *); S(void *, objc_msgSend, void *, void *, ...);
    S(unsigned char, CFStringGetCString, const void *, char *, long, unsigned);
    void *k = cls("SBTelephonyManager"), *t = k ? ((void *(*)(void *, void *, int))objc_msgSend)(k, sel_registerName("sharedTelephonyManagerCreatingIfNecessary:"), 0) : 0;
    void *had = call(t, "SIMStatus");
    if (!t || !had || CFEqual(now, had)) return;
    char a[80] = ""; CFStringGetCString(now, a, 79, 0x08000100);
    FILE *f = fopen("/private/var/tmp/simprompt.log", "a"); if (f) { fprintf(f, "SIM changed to %s\n", a); fclose(f); }
    if (set0) set0(t, sel_registerName("_setSIMStatus:"), now);
    else ((void *(*)(void *, void *, void *))objc_msgSend)(t, sel_registerName("_setSIMStatus:"), now);
}
/* SpringBoard's two entry points for a new state, both on its main thread. A state other than ready waits until a thread has asked the
 * phone service; then the real one goes to the original method, or the first one if there was no answer. */
enum { READY = 2 };                                    /* -[SBSIMLockManager _CTToSBSIMStatus:] */
typedef struct { void *self, *sel; const void *text; int number, lock; void *real; } Check;
static void answer(void *x) {
    Check *c = x; S(void, CFRelease, const void *); S(void *, sel_registerName, const char *); S(void *, objc_msgSend, void *, void *, ...);
    if (c->lock) {
        int n = c->real ? ((int (*)(void *, void *, void *))objc_msgSend)(c->self, sel_registerName("_CTToSBSIMStatus:"), c->real) : c->number;
        update0(c->self, c->sel, n);
    } else set0(c->self, c->sel, c->real ? c->real : c->text);
    if (c->text) CFRelease(c->text);
    CFRelease(c->self); free(c);
}
static void *verify(void *x) {
    Check *c = x; S(void *, objc_autoreleasePoolPush, void); S(void, objc_autoreleasePoolPop, void *);
    S(unsigned char, CFStringGetCString, const void *, char *, long, unsigned); S(void, dispatch_async_f, void *, void *, void (*)(void *));
    void *pool = objc_autoreleasePoolPush(); c->real = current();
    char a[80] = "none", g[80] = "no answer"; if (c->text) CFStringGetCString(c->text, a, 79, 0x08000100); else snprintf(a, 80, "%d", c->number);
    if (c->real) CFStringGetCString(c->real, g, 79, 0x08000100);
    time_t t = time(0); char d[24]; struct tm m; strftime(d, 24, "%m-%d %H:%M:%S", localtime_r(&t, &m));
    FILE *f = fopen("/private/var/tmp/simprompt.log", "a"); if (f) { fprintf(f, "%s SpringBoard got %s, real %s\n", d, a, g); fclose(f); }
    dispatch_async_f(dlsym(RTLD_DEFAULT, "_dispatch_main_q"), c, answer);
    objc_autoreleasePoolPop(pool); return 0;
}
static int check(void *self, void *sel, const void *text, int number, int lock) {
    S(const void *, CFRetain, const void *);
    Check *c = calloc(1, sizeof *c); pthread_t th; pthread_attr_t a; if (!c) return 0;
    c->self = self; c->sel = sel; c->text = text; c->number = number; c->lock = lock; CFRetain(self); if (text) CFRetain(text);
    pthread_attr_init(&a); pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    int bad = pthread_create(&th, &a, verify, c); pthread_attr_destroy(&a);
    if (bad) { S(void, CFRelease, const void *); if (text) CFRelease(text); CFRelease(self); free(c); }
    return !bad;
}
static void set1(void *self, void *sel, const void *now) {
    S(unsigned char, CFStringGetCString, const void *, char *, long, unsigned);
    char a[80] = ""; if (now) CFStringGetCString(now, a, 79, 0x08000100);
    if (strstr(a, "StatusReady") || !check(self, sel, now, 0, 0)) set0(self, sel, now);
}
static void update1(void *self, void *sel, int now) { if (now == READY || !check(self, sel, 0, now, 1)) update0(self, sel, now); }
static void *original(const char *k, const char *m) {
    S(void *, class_getInstanceMethod, void *, void *); S(void *, method_getImplementation, void *);
    S(void *, sel_registerName, const char *); void *c = cls(k), *h = c ? class_getInstanceMethod(c, sel_registerName(m)) : 0;
    return h ? method_getImplementation(h) : 0;
}
static void put(const char *k, const char *m, void *f) {
    S(void *, class_getInstanceMethod, void *, void *); S(void *, method_setImplementation, void *, void *); S(void *, sel_registerName, const char *);
    method_setImplementation(class_getInstanceMethod(cls(k), sel_registerName(m)), f);
}
static void *watch(void *x) {
    sleep(12);                                         /* let SpringBoard finish starting */
    S(void *, objc_autoreleasePoolPush, void); S(void, objc_autoreleasePoolPop, void *);
    S(unsigned char, CFStringGetCString, const void *, char *, long, unsigned); S(void, dispatch_sync_f, void *, void *, void (*)(void *));
    void *mainq = dlsym(RTLD_DEFAULT, "_dispatch_main_q");
    if (!mainq || !dispatch_sync_f) return 0;
    for (int ready = 0;; sleep(ready ? 10 : 3)) {
        void *pool = objc_autoreleasePoolPush(), *now = current();   /* the question to the phone service can be slow: not on the main thread */
        char a[80] = ""; if (now) CFStringGetCString(now, a, 79, 0x08000100);
        ready = strstr(a, "StatusReady") != 0;
        if (now) dispatch_sync_f(mainq, now, apply);   /* waits while SpringBoard is still starting or busy */
        objc_autoreleasePoolPop(pool);
    }
}
__attribute__((constructor)) static void start(void) {
    S(void *, CFNotificationCenterGetDarwinNotifyCenter, void); S(const void *, CFStringCreateWithCString, const void *, const char *, unsigned);
    S(void, CFNotificationCenterAddObserver, void *, const void *, void *, const void *, const void *, long);
    if (CFNotificationCenterGetDarwinNotifyCenter && CFStringCreateWithCString && CFNotificationCenterAddObserver)
        CFNotificationCenterAddObserver(CFNotificationCenterGetDarwinNotifyCenter(), (void *)start, (void *)ask, CFStringCreateWithCString(0, "com.skeuse.simprompt", 0x08000100), 0, 4);
    if ((set0 = original("SBTelephonyManager", "_setSIMStatus:"))) put("SBTelephonyManager", "_setSIMStatus:", set1);
    if ((update0 = original("SBSIMLockManager", "_updateToStatus:"))) put("SBSIMLockManager", "_updateToStatus:", update1);
    pthread_t th; if (!pthread_create(&th, 0, watch, 0)) pthread_detach(th);
}
