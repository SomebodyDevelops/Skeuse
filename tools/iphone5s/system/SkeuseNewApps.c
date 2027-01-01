/* SPDX-License-Identifier: GPL-2.0-or-later
 * SpringBoard: a newly installed app always gets its icon.
 * The "application registered" signal can arrive some 30 ms before this process sees the new app registry. SpringBoard reads the registry once
 * per signal, so it then finds nothing (new app: no icon, and it cannot be opened) or the deleted folder of the version before
 * ("SpringBoard expects an application bundle at ...", the icon goes away) until it is restarted. SpringBoard reads it on a background
 * queue, in -[SBApplicationDataLookupOperation main]: wait there until every registered app has a folder that exists, 5 s at most. */
#include <dlfcn.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>
#define S(r, n, ...) r (*n)(__VA_ARGS__) = dlsym(RTLD_DEFAULT, #n)
static void (*main0)(void *, void *);
static void *send(void *o, const char *m, void *a) {
    S(void *, sel_registerName, const char *); S(void *, objc_msgSend, void *, void *, void *);
    return o ? objc_msgSend(o, sel_registerName(m), a) : 0;
}
static void *cls(const char *n) { S(void *, objc_getClass, const char *); return objc_getClass(n); }
static int ready(void *ids) {                          /* ids: NSArray of bundle identifiers */
    S(void *, CFStringCreateWithCString, void *, const char *, unsigned); S(unsigned char, CFStringGetCString, void *, char *, long, unsigned);
    static void *key; if (!key) key = CFStringCreateWithCString(0, "Path", 0x08000100);
    void *all = send(send(cls("LSApplicationWorkspace"), "defaultWorkspace", 0), "installedApplications", 0);
    for (long i = 0, n = (long)send(ids, "count", 0); i < n; i++) {
        char p[1024]; void *path = send(send(all, "objectForKey:", send(ids, "objectAtIndex:", (void *)i)), "objectForKey:", key);
        if (!path || !CFStringGetCString(path, p, sizeof p, 0x08000100) || access(p, F_OK)) return 0;
    }
    return 1;
}
static void main1(void *self, void *sel) {
    S(void *, object_getInstanceVariable, void *, const char *, void **); S(void *, objc_autoreleasePoolPush, void); S(void, objc_autoreleasePoolPop, void *);
    void *set = 0, *pool = objc_autoreleasePoolPush(); object_getInstanceVariable(self, "_registeredBundleIDs", &set);
    S(void *, sel_registerName, const char *); S(void *, objc_msgSend, void *, void *, void *);
    void *all = sel_registerName("allObjects"), *ids = set && ((long)objc_msgSend(set, sel_registerName("respondsToSelector:"), all) & 0xff) ? objc_msgSend(set, all, 0) : 0;
    if (send(ids, "count", 0)) {
        int i = 0, ok = 0; usleep(200000);
        for (; i < 24 && !(ok = ready(ids)); i++) usleep(200000);
        if (i) { FILE *f = fopen("/private/var/tmp/newapps.log", "a"); if (f) { fprintf(f, "%ld registry was late: %d ms%s\n", (long)time(0), 200 + i * 200, ok ? "" : ", gave up"); fclose(f); } }
    }
    objc_autoreleasePoolPop(pool); main0(self, sel);
}
__attribute__((constructor)) static void start(void) {
    S(void *, class_getInstanceMethod, void *, void *); S(void *, method_setImplementation, void *, void *); S(void *, sel_registerName, const char *);
    void *c = cls("SBApplicationDataLookupOperation"), *m = c ? class_getInstanceMethod(c, sel_registerName("main")) : 0;
    if (m) main0 = method_setImplementation(m, main1);
}
