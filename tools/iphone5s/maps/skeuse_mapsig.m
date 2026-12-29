/* SPDX-License-Identifier: GPL-2.0-or-later
 * iOS 6 signs map tile addresses itself (sid, tk, mapkey). Skeuse then adds Apple's current signature (sid, accessKey), and the
 * server answers 403 when it finds both. The old routine, _GEOURLAuthenticationGenerateURL in GeoServices, returns the address
 * unchanged when the manifest manager has no token, so hide the token from GeoServices only. Skeuse's own signer still gets it.
 * Loaded into geod with DYLD_INSERT_LIBRARIES; the order does not matter. */
#import <Foundation/Foundation.h>
#include <objc/runtime.h>
#include <dlfcn.h>
#include <string.h>

static id (*orig_token)(id, SEL);

static id token(id self, SEL _cmd) {
    Dl_info d;
    if (dladdr(__builtin_return_address(0), &d) && d.dli_fname) {
        const char *n = strrchr(d.dli_fname, '/');
        if (n && !strcmp(n + 1, "GeoServices")) return nil;
    }
    return orig_token(self, _cmd);
}

__attribute__((constructor)) static void init(void) {
    Class c = objc_getClass("GEOResourceManifestManager");
    Method m = c ? class_getInstanceMethod(c, sel_registerName("authToken")) : NULL;
    if (m) orig_token = (id (*)(id, SEL))method_setImplementation(m, (IMP)token);
}
