/* SPDX-License-Identifier: GPL-2.0-or-later
 * SpringBoard tweak: open iOS 6's own SIM PIN screen when the Darwin notification "com.skeuse.simprompt" arrives, by calling
 * what the "Unlock" button of its SIM alert calls. The PIN goes straight from that screen to the phone service; it is never
 * read or logged here. iOS 10's phone service does not deliver iOS 6's "SIM status changed" message, so SpringBoard kept its
 * first answer: no alert for a locked SIM, and "Unlocking..." for ever after a right PIN. A thread asks for the real state
 * (every 3 s until the SIM is ready, then every 10 s) and hands changes to SpringBoard's own setter. The state that decides whether iOS 6 shows its alert is written to /private/var/tmp/simprompt.log. */
#include <dlfcn.h>
#include <stdio.h>
#include <string.h>
#include <pthread.h>
#include <unistd.h>
#define S(r, n, ...) r (*n)(__VA_ARGS__) = dlsym(RTLD_DEFAULT, #n)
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
    ((void *(*)(void *, void *, void *))objc_msgSend)(t, sel_registerName("_setSIMStatus:"), now);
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
    pthread_t th; if (!pthread_create(&th, 0, watch, 0)) pthread_detach(th);
}
