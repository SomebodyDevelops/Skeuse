/* SPDX-License-Identifier: GPL-2.0-or-later
 * SpringBoard tweak: play the lock sound on the iOS 10.2.1 kernel.
 * -[SpringBoard lockButtonUp:] calls the lock source "keyboard" (1) when the event type is 1023, and iOS 6 locks silently for
 * keyboards. The phone's own Power button arrives that way here, so treat source 1 as the lock button (0). A real keyboard's
 * lock key makes the sound too. Each lock is noted in the system log. */
#include <dlfcn.h>
#include <syslog.h>
typedef void (*lock_t)(void *, void *, int, signed char);
static lock_t orig;
static void lock(void *self, void *sel, int source, signed char drop) {
    syslog(LOG_NOTICE, "SkeuseLockSound: lock source %d", source);
    orig(self, sel, source == 1 ? 0 : source, drop);
}
__attribute__((constructor)) static void start(void) {
    void *(*cls)(const char *) = dlsym(RTLD_DEFAULT, "objc_getClass"), *(*sel)(const char *) = dlsym(RTLD_DEFAULT, "sel_registerName");
    void *(*get)(void *, void *) = dlsym(RTLD_DEFAULT, "class_getInstanceMethod"), *(*set)(void *, void *) = dlsym(RTLD_DEFAULT, "method_setImplementation");
    void *(*imp)(void *) = dlsym(RTLD_DEFAULT, "method_getImplementation");
    void *c = cls ? cls("SBUIController") : 0, *m = c && get && sel ? get(c, sel("lockFromSource:disconnectingCallIfNecessary:")) : 0;
    if (!m || !set || !imp) { syslog(LOG_ERR, "SkeuseLockSound: method not found"); return; }
    orig = (lock_t)imp(m); set(m, (void *)lock);
    syslog(LOG_NOTICE, "SkeuseLockSound: loaded");
}
