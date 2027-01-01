/*
 * Skeuse - iOS 6.1.4 on iPhone SE (1st gen, A9).
 * Copyright (C) 2026  KiwiOnGit
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 2 of the License, or
 * (at your option) any later version.
 */

/* libSkeuSECC10Shim: loaded into the iOS 10.2.1 CommCenter (skeuse_commcenter10, dyld64).
 * os_log goes nowhere under iOS 6, and the 32-bit ReportCrash can't read arm64 crashes:
 * this decodes os_log calls to /var/tmp/cc10.log and writes a backtrace there on a fatal signal. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <signal.h>
#include <fcntl.h>
#include <unistd.h>
#include <dlfcn.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdlib.h>
#include <sys/ucontext.h>

#define LOG_PATH "/private/var/tmp/cc10.log"
#define DYLD_INTERPOSE(_r, _e) \
    __attribute__((used)) static struct { const void *r; const void *e; } _interpose_##_e \
    __attribute__((section("__DATA,__interpose"))) = { (const void *)&_r, (const void *)&_e };

static int g_fd = -1;
static int g_verbose;  /* /private/var/tmp/cc10_verbose: log everything (about 1 MB a minute); otherwise only errors and crashes */

static void out(const char *s, size_t n) {
    if (g_fd < 0) return;
    if (write(g_fd, s, n) > 0 && lseek(g_fd, 0, SEEK_CUR) > (16 << 20)) {  /* keep <= 2 x 16 MB */
        rename(LOG_PATH, LOG_PATH ".old");
        int fd = open(LOG_PATH, O_WRONLY | O_CREAT | O_APPEND, 0644), old = g_fd;
        g_fd = fd;
        close(old);
    }
}

static void outf(const char *fmt, ...) {
    char b[1024];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(b, sizeof b, fmt, ap);
    va_end(ap);
    if (n > 0) out(b, (size_t)n < sizeof b ? (size_t)n : sizeof b - 1);
}

/* --- os_log --- */
typedef const void *CFTypeRef;
extern void _os_log_impl(void *dso, void *log, uint8_t type, const char *fmt, uint8_t *buf, uint32_t size);

static void obj_desc(const void *o, char *d, size_t cap) {
    static CFTypeRef (*copyDesc)(CFTypeRef);
    static int (*getC)(CFTypeRef, char *, long, uint32_t);
    static void (*rel)(CFTypeRef);
    if (!copyDesc) {
        copyDesc = (CFTypeRef (*)(CFTypeRef))dlsym(RTLD_DEFAULT, "CFCopyDescription");
        getC = (int (*)(CFTypeRef, char *, long, uint32_t))dlsym(RTLD_DEFAULT, "CFStringGetCString");
        rel = (void (*)(CFTypeRef))dlsym(RTLD_DEFAULT, "CFRelease");
    }
    snprintf(d, cap, "%p", o);
    if (!o || !copyDesc || !getC || !rel) return;
    CFTypeRef s = copyDesc(o);
    if (s) { if (!getC(s, d, (long)cap, 0x08000100)) snprintf(d, cap, "%p", o); rel(s); }
}

/* buf: [flags][count] then per arg [desc: type<<4 | flags][size][data] */
static void render(const char *tag, const char *fmt, const uint8_t *buf, uint32_t size) {
    char line[2048];
    size_t L = 0;
    const uint8_t *p = buf ? buf + 2 : 0, *end = buf ? buf + size : 0;
    int n = (buf && size >= 2) ? buf[1] : 0;
    L += (size_t)snprintf(line, sizeof line, "%s ", tag);
    for (const char *f = fmt ? fmt : "(null)"; *f && L < sizeof line - 64; f++) {
        if (*f != '%') { line[L++] = *f; continue; }
        if (f[1] == '%') { line[L++] = '%'; f++; continue; }
        f++;
        if (*f == '{') { while (*f && *f != '}') f++; if (*f) f++; }
        while (*f && strchr("-+ #0123456789.*hlqjztL", *f)) f++;
        char conv = *f ? *f : 's';
        if (!*f) f--;
        if (n <= 0 || !p || p + 2 > end) { L += (size_t)snprintf(line + L, sizeof line - L, "<?>"); continue; }
        uint8_t desc = p[0], sz = p[1];
        const uint8_t *d = p + 2;
        p += 2 + sz; n--;
        if (p > end) break;
        uint64_t v = 0;
        memcpy(&v, d, sz > 8 ? 8 : sz);
        char tmp[512];
        int type = desc >> 4;
        if (type == 2 && v)               snprintf(tmp, sizeof tmp, "%s", (const char *)(uintptr_t)v);
        else if (type == 4)               obj_desc((const void *)(uintptr_t)v, tmp, sizeof tmp);
        else if (conv == 'x' || conv == 'X' || conv == 'p') snprintf(tmp, sizeof tmp, "0x%llx", (unsigned long long)v);
        else if (conv == 'u')             snprintf(tmp, sizeof tmp, "%llu", (unsigned long long)v);
        else if (sz == 4)                 snprintf(tmp, sizeof tmp, "%d", (int32_t)v);
        else                              snprintf(tmp, sizeof tmp, "%lld", (long long)v);
        L += (size_t)snprintf(line + L, sizeof line - L, "%s", tmp);
        if (L >= sizeof line - 2) L = sizeof line - 2;
    }
    line[L++] = '\n';
    out(line, L);
}

static __thread int g_in_log;  /* CF description calls can log themselves */
static void my_os_log_impl(void *dso, void *log, uint8_t type, const char *fmt, uint8_t *buf, uint32_t size) {
    (void)dso; (void)log;
    if (g_in_log) return;
    if (!g_verbose && type != 0x10 && type != 0x11) return;
    if (!g_verbose) {  /* iOS 10-only services that never exist here */
        static unsigned quiet_n; if (++quiet_n > 2000) return;
    }
    g_in_log = 1;
    render(type == 0x10 ? "E" : type == 0x11 ? "F" : type == 2 ? "D" : type == 1 ? "i" : "I", fmt, buf, size);
    g_in_log = 0;
}
/* info/debug are off without logd: enable everything so ABM/baseband logging shows up */
extern _Bool os_log_type_enabled(void *log, uint8_t type);
static _Bool my_os_log_type_enabled(void *log, uint8_t type) { (void)log; return g_verbose || type >= 0x10; }
DYLD_INTERPOSE(my_os_log_type_enabled, os_log_type_enabled)

/* --- notify: log each result; a failed registration gets a placeholder token (no deliveries) --- */
typedef void *dispatch_queue_t;
extern uint32_t notify_register_dispatch(const char *name, int *tok, dispatch_queue_t q, void *handler);
extern uint32_t notify_register_check(const char *name, int *tok);
extern uint32_t notify_register_mach_port(const char *name, uint32_t *port, int flags, int *tok);
extern uint32_t notify_post(const char *name);
static int g_fake_tok = 0x7f000000;

static uint32_t my_notify_register_dispatch(const char *name, int *tok, dispatch_queue_t q, void *h) {
    uint32_t st = notify_register_dispatch(name, tok, q, h);
    outf("N register_dispatch %s -> %u%s\n", name, st, st ? " FALLBACK" : "");
    if (st && tok) { *tok = __sync_add_and_fetch(&g_fake_tok, 1); st = 0; }
    return st;
}
static uint32_t my_notify_register_check(const char *name, int *tok) {
    uint32_t st = notify_register_check(name, tok);
    outf("N register_check %s -> %u%s\n", name, st, st ? " FALLBACK" : "");
    if (st && tok) { *tok = __sync_add_and_fetch(&g_fake_tok, 1); st = 0; }
    return st;
}
static uint32_t my_notify_register_mach_port(const char *name, uint32_t *port, int flags, int *tok) {
    uint32_t st = notify_register_mach_port(name, port, flags, tok);
    outf("N register_mach_port %s -> %u\n", name, st);
    return st;
}
static uint32_t my_notify_post(const char *name) {
    uint32_t st = notify_post(name);
    outf("N post %s -> %u\n", name, st);
    return st;
}
DYLD_INTERPOSE(my_notify_register_dispatch, notify_register_dispatch)
DYLD_INTERPOSE(my_notify_register_check, notify_register_check)
DYLD_INTERPOSE(my_notify_register_mach_port, notify_register_mach_port)
DYLD_INTERPOSE(my_notify_post, notify_post)

#ifndef LOG_ONLY  /* -DLOG_ONLY (libSkeuSELog10): just the os_log capture, for other iOS 10 daemons */
/* --- carrier bundle signature check: log what CarrierBundleUtilities reports --- */
typedef void (*cb_log_fn)(const char *);
extern void _ZN19CBSignUtilityLogger14setLogFunctionEPFvPKcE(void *self, cb_log_fn fn);
extern int SecKeyRawVerify(const void *key, uint32_t pad, const uint8_t *signed_data, size_t signed_len,
                           const uint8_t *sig, size_t sig_len);
static void cb_log(const char *m) { outf("CB %s\n", m ? m : "(null)"); }
static void my_cb_set_log(void *self, cb_log_fn fn) {
    (void)fn;
    _ZN19CBSignUtilityLogger14setLogFunctionEPFvPKcE(self, cb_log);
}
static int my_SecKeyRawVerify(const void *key, uint32_t pad, const uint8_t *d, size_t dl, const uint8_t *sg, size_t sl) {
    int st = SecKeyRawVerify(key, pad, d, dl, sg, sl);
    outf("CB SecKeyRawVerify pad=%u dlen=%zu siglen=%zu -> %d\n", pad, dl, sl, st);
    return st;
}
DYLD_INTERPOSE(my_cb_set_log, _ZN19CBSignUtilityLogger14setLogFunctionEPFvPKcE)
DYLD_INTERPOSE(my_SecKeyRawVerify, SecKeyRawVerify)

/* --- iOS 6 CoreTelephony -> iOS 10 CommCenter request names (kRequest values) --- */
extern const char *xpc_string_get_string_ptr(void *str);
static const char *req_map[][2] = {
    { "kPostponemenGetStatus",    "kPostponementGetStatus" },   /* iOS 6 typo */
    { "kPostponementIssueTicket", "kPostponementSetTicket" },
};
static const char *my_xpc_string_get_string_ptr(void *str) {
    const char *v = xpc_string_get_string_ptr(str);
    if (!v || v[0] != 'k') return v;
    for (unsigned i = 0; i < sizeof req_map / sizeof req_map[0]; i++)
        if (!strcmp(v, req_map[i][0])) { outf("R %s -> %s\n", v, req_map[i][1]); return req_map[i][1]; }
    return v;
}
DYLD_INTERPOSE(my_xpc_string_get_string_ptr, xpc_string_get_string_ptr)

/* --- call state in kCallFlags (low 4 bits) ---
 * iOS 10: 0 active, 1 held, 2 waiting to dial, 3 dialing, 4 ringing, 5 disconnected, 6 alerting, 7 waiting.
 * iOS 6 has no "waiting to dial": 2 dialing, 3 ringing, 4 disconnected, 5 alerting, 6 waiting. Unchanged, an outgoing call looks
 * like an incoming one and an ended call like one that still rings. All other bits are the same in both. */
extern uint32_t _ZNK8CallInfo14getLegacyFlagsEv(const void *self);
static uint32_t my_legacy_flags(const void *self) {
    uint32_t f = _ZNK8CallInfo14getLegacyFlagsEv(self), s = f & 15;
    return s >= 3 && s <= 7 ? f - 1 : f;
}
DYLD_INTERPOSE(my_legacy_flags, _ZNK8CallInfo14getLegacyFlagsEv)

/* --- event numbers --- iOS 6 and iOS 10 number their CoreTelephony events differently (iOS 6's 24 "message received" is
 * iOS 10's "SMS received", 30 is the right one), so iOS 6 programs subscribed to the wrong events and misread the ones they got.
 * Translate for iOS 6's own CoreTelephony only: the arm64 helpers and Skeuse's SkeuseCTSignal / SkeuseCTSMS, which open their
 * own connections, already use iOS 10 numbers. iOS 6's CoreTelephony is recognised by its check-in message (kWhois with kName).
 * 0 = the other side has no such event. */
extern void *xpc_dictionary_get_value(void *d, const char *key);
extern const char *xpc_dictionary_get_string(void *d, const char *key);
extern void *xpc_dictionary_get_remote_connection(void *d);
extern void xpc_dictionary_set_int64(void *d, const char *key, int64_t v);
extern int64_t xpc_int64_get_value(void *o);
extern void *xpc_int64_create(int64_t v);
extern void *xpc_copy(void *o);
extern void xpc_release(void *o);
extern int xpc_connection_get_pid(void *c);
extern void xpc_connection_send_message(void *c, void *m);
extern void xpc_connection_set_event_handler(void *c, void *h);
extern void *xpc_dictionary_create(const char *const *k, void *const *v, size_t n);
extern void xpc_dictionary_set_value(void *d, const char *key, void *v);
extern void xpc_dictionary_set_bool(void *d, const char *key, _Bool v);
extern void xpc_dictionary_set_string(void *d, const char *key, const char *v);
extern void xpc_dictionary_set_data(void *d, const char *key, const void *b, size_t n);
extern int64_t xpc_dictionary_get_int64(void *d, const char *key);
extern const uint8_t *xpc_dictionary_get_uuid(void *d, const char *key);
extern void *xpc_array_create(void *const *v, size_t n);
extern void xpc_array_set_int64(void *a, size_t i, int64_t v);
extern uint64_t dispatch_time(uint64_t when, int64_t delta);
extern void *dispatch_get_global_queue(long prio, unsigned long flags);
extern void dispatch_after_f(uint64_t when, void *q, void *ctx, void (*f)(void *));
extern int64_t xpc_array_get_int64(void *a, size_t i);
extern size_t xpc_array_get_count(void *a);
extern int uuid_parse(const char *in, uint8_t out[16]);
extern int proc_pidinfo(int pid, int flavor, uint64_t arg, void *buf, int size);

extern const void *_dyld_get_image_header(uint32_t image_index);
#define EV_NONE 0xfe  /* a number iOS 10 never sends */
static const uint8_t ev_6to10[144] = {
    0, 1, 4, 5, 6, 7, 11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35,
    36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66,
    67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 0, 0, 91, 0, 92, 93,
    94, 95, 96, 97, 98, 99, 100, 101, 102, 0, 103, 105, 106, 107, 108, 109, 110, 112, 113, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123, 124,
    125, 126, 127, 128, 129, 130, 132, 133, 134, 135, 0, 136, 137, 138, 139, 140, 141, 142, 143, 144,
    145, 146, 147, 148,
};

static int client_is_ios6(void *conn) {
    struct { uint32_t pid, ppid, pgid, status; char comm[16]; uint32_t flags, ids[6], rfu; } bi;
    int pid = conn ? xpc_connection_get_pid(conn) : 0;
    if (pid <= 0 || pid == getpid()) return 0;
    memset(&bi, 0, sizeof bi);
    if (proc_pidinfo(pid, 13 /* PROC_PIDT_SHORTBSDINFO */, 0, &bi, sizeof bi) <= 0) return 1;
    /* The arm64 programs are started by a 32-bit launcher that switches mode: the kernel still calls them 32-bit, under its name. */
    return !(bi.flags & 0x10 /* PROC_FLAG_LP64 */) && strncmp(bi.comm, "skeuse_cc_launc", 15) && strncmp(bi.comm, "skeuse_xpc6laun", 15);
}

/* Connections of iOS 6's CoreTelephony. Marked at check-in, cleared when the address is used for a new connection. */
static void *ct6[512];
static unsigned ct6_next;
static pthread_mutex_t ct6_lock = PTHREAD_MUTEX_INITIALIZER;
static int ct6_find(void *c) {  /* lock held */
    for (int i = 0; i < 512; i++) if (ct6[i] == c) return i;
    return -1;
}
static int ct6_is(void *c) {
    pthread_mutex_lock(&ct6_lock);
    int r = c && ct6_find(c) >= 0;
    pthread_mutex_unlock(&ct6_lock);
    return r;
}
static void ct6_set(void *c, int on) {
    if (!c) return;
    pthread_mutex_lock(&ct6_lock);
    int i = ct6_find(c);
    if (!on && i >= 0) ct6[i] = 0;
    if (on && i < 0) {
        if ((i = ct6_find(0)) < 0) i = ct6_next++ % 512;
        ct6[i] = c;
    }
    pthread_mutex_unlock(&ct6_lock);
}
static void my_xpc_connection_set_event_handler(void *c, void *h) {
    ct6_set(c, 0);
    xpc_connection_set_event_handler(c, h);
}

/* Voice format. The modem reports it when a call starts and repeats that until it is confirmed. iOS 6's sound plug-in confirms
 * only when the format changed. If no confirmation came 0.3 s after a notice in a call, give it here: CommCenter's handler for
 * kAudioSampleRateSwitchDidComplete fills in what the request leaves out with the format it told us. */
static volatile int call_on;
static volatile unsigned voice_seq, voice_acked;
static void voice_confirm(void *seq) {
    static const uint8_t code[16] = { 0xf6, 0x57, 0xbd, 0xa9, 0xf4, 0x4f, 0x01, 0xa9, 0xfd, 0x7b, 0x02, 0xa9, 0xfd, 0x83, 0x00, 0x91 };
    unsigned n = (unsigned)(uintptr_t)seq;
    if (n != voice_seq || voice_acked == n || !call_on) return;
    uint8_t *f = (uint8_t *)(uintptr_t)_dyld_get_image_header(0) + 0x704864;
    if (memcmp(f, code, 16)) { outf("GATE voice format: original bytes mismatch\n"); return; }
    void *m = xpc_dictionary_create(0, 0, 0), *i = xpc_dictionary_create(0, 0, 0);
    xpc_dictionary_set_value(m, "kAudioVocoderInfo", i);
    outf("--- voice format confirmed\n");
    ((void (*)(void *, void *, void **))f)(0, 0, &m);
    xpc_release(i);
    xpc_release(m);
}

static void *my_xpc_dictionary_get_value(void *d, const char *key) {
    void *v = xpc_dictionary_get_value(d, key);
    if (!v || !key || key[0] != 'k') return v;
    if (!strcmp(key, "kAudioVocoderInfo")) {
        const char *q = xpc_dictionary_get_string(d, "kRequest");
        if (q && !strcmp(q, "kAudioSampleRateSwitchDidComplete")) { voice_acked = voice_seq; outf("--- voice format confirmed by iOS 6\n"); }
        return v;
    }
    int name = !strcmp(key, "kRequest") || !strcmp(key, "kName");  /* kRequest is read as the message arrives, in order */
    if (!name && strcmp(key, "kEvent")) return v;
    const char *rq = xpc_dictionary_get_string(d, "kRequest");
    if (!rq) return v;
    void *c = xpc_dictionary_get_remote_connection(d);
    if (name) {
        if (!strcmp(rq, "kWhois") && xpc_dictionary_get_value(d, "kName") && client_is_ios6(c)) ct6_set(c, 1);
        return v;
    }
    if (strcmp(rq, "kRegisterNotification") && strcmp(rq, "kUnregisterNotification")) return v;
    int64_t e = xpc_int64_get_value(v);
    if (e <= 0 || !ct6_is(c)) return v;  /* negative: all / none */
    static void *num[256];  /* one object per number, kept: the caller does not own the result */
    int n = e < (int64_t)sizeof ev_6to10 && ev_6to10[e] ? ev_6to10[e] : EV_NONE;
    if (!num[n]) {
        void *o = xpc_int64_create(n);
        if (!__sync_bool_compare_and_swap(&num[n], 0, o)) xpc_release(o);
    }
    return num[n];
}

/* Call notices. iOS 10 describes the call in a dictionary, iOS 6 only takes them in the older form with a list of numbers and does
 * not hear of a call otherwise. The order is that of __CTCallCreateFromCallInfo's callers in iOS 6. */
static void *call_notice(void *m, int event) {
    void *x = xpc_dictionary_get_value(m, "kNotificationAdditional");
    void *i = x ? xpc_dictionary_get_value(x, "kCTCallProcessing") : 0;
    if (!i) return 0;
    uint8_t id[16];
    const char *s = xpc_dictionary_get_string(i, "kUuid");
    const uint8_t *u = s ? 0 : xpc_dictionary_get_uuid(i, "kUuid");
    if (u) memcpy(id, u, 16);
    else if (!s || uuid_parse(s, id)) return 0;
    int64_t a[16] = { xpc_dictionary_get_int64(i, "kCallStartTime"), xpc_dictionary_get_int64(i, "kCallDuration"), -1,
                      (int32_t)xpc_dictionary_get_int64(i, "kCallFlags"), xpc_dictionary_get_int64(i, "kExternalId"), 0,
                      xpc_dictionary_get_int64(i, "kCallSessionStart") };
    void *k = xpc_dictionary_create(0, 0, 0), *l = xpc_array_create(0, 0);
    for (int j = 0; j < 16; j++) xpc_array_set_int64(l, (size_t)-1 /* append */, a[j]);
    xpc_dictionary_set_bool(k, "kNotificationFlag", 1);
    xpc_dictionary_set_int64(k, "kEvent", event);
    xpc_dictionary_set_data(k, "kUuid", id, 16);
    xpc_dictionary_set_value(k, "kArgs", l);
    xpc_release(l);
    const char *t = xpc_dictionary_get_string(i, "kPhoneNumber");
    xpc_dictionary_set_string(k, "kStr1", t ? t : "");
    t = xpc_dictionary_get_string(i, "kCallName");
    xpc_dictionary_set_string(k, "kStr2", t ? t : "");
    xpc_dictionary_set_string(k, "kLStr", "");
    if (event == 1) call_on = (a[3] & 15) != 4;
    if (g_verbose) outf("--- call notice %d, state %d\n", event, (int)(a[3] & 15));
    return k;
}

static void my_xpc_connection_send_message(void *c, void *m) {
    void *v = m && ct6_is(c) ? xpc_dictionary_get_value(m, "kEvent") : 0;
    int64_t e = v ? xpc_int64_get_value(v) : 0;
    if (e <= 0) { xpc_connection_send_message(c, m); return; }
    int n = 0, flag = xpc_dictionary_get_value(m, "kNotificationFlag") != 0;
    for (int i = 1; i < (int)sizeof ev_6to10; i++) if (ev_6to10[i] == e) { n = i; break; }
    if (e == 2) n = 1;  /* "ringing at the other end" is a call status change for iOS 6 */
    void *k = 0;
    if (!flag && (n == 1 || n == 2)) k = call_notice(m, n);
    /* The dictionary form: iOS 6 knows these events in it and logs an error for each other one. */
    else if (flag || n == 22 || n == 103 || n == 110 || n == 133 || n >= 139) {
        k = n ? xpc_copy(m) : 0;  /* the same message goes to every client */
        if (k) xpc_dictionary_set_int64(k, "kEvent", n);
        if (k && !flag) xpc_dictionary_set_int64(k, "kNotificationEvent", n);
    }
    if (g_verbose) outf("--- event %d%s -> iOS 6 %d%s for pid %d\n", (int)e, flag ? "" : " (dictionary)", n, k ? "" : " dropped", xpc_connection_get_pid(c));
    if (!k) return;
    void *l = e == 143 ? xpc_dictionary_get_value(m, "kArgs") : 0;
    if (l && xpc_array_get_count(l) >= 2) {  /* voice format: iOS 10 adds the clock rate, iOS 6 takes codec and rate only */
        void *t = xpc_array_create(0, 0);
        for (int j = 0; j < 2; j++) xpc_array_set_int64(t, (size_t)-1, xpc_array_get_int64(l, j));
        xpc_dictionary_set_value(k, "kArgs", t);
        xpc_release(t);
        unsigned q = __sync_add_and_fetch(&voice_seq, 1);
        dispatch_after_f(dispatch_time(0, 300000000), dispatch_get_global_queue(0, 0), (void *)(uintptr_t)q, voice_confirm);
    }
    xpc_connection_send_message(c, k);
    xpc_release(k);
}
DYLD_INTERPOSE(my_xpc_connection_set_event_handler, xpc_connection_set_event_handler)
DYLD_INTERPOSE(my_xpc_dictionary_get_value, xpc_dictionary_get_value)
DYLD_INTERPOSE(my_xpc_connection_send_message, xpc_connection_send_message)

#endif

/* --- crash --- */
static void sym(const char *what, uint64_t a) {
    Dl_info i;
    if (a && dladdr((const void *)(uintptr_t)a, &i) && i.dli_fname) {
        const char *b = strrchr(i.dli_fname, '/');
        outf("  %s 0x%llx %s`%s+0x%llx (base 0x%llx)\n", what, (unsigned long long)a, b ? b + 1 : i.dli_fname,
             i.dli_sname ? i.dli_sname : "?", (unsigned long long)(a - (uint64_t)(uintptr_t)(i.dli_saddr ? i.dli_saddr : i.dli_fbase)),
             (unsigned long long)(uintptr_t)i.dli_fbase);
    } else {
        outf("  %s 0x%llx\n", what, (unsigned long long)a);
    }
}

static void crash(int sig, siginfo_t *si, void *ctx) {
    ucontext_t *uc = (ucontext_t *)ctx;
    outf("CRASH sig=%d addr=%p thread=%p\n", sig, si ? si->si_addr : 0, (void *)pthread_self());
    if (uc && uc->uc_mcontext) {
        struct __darwin_arm_thread_state64 *ts = &uc->uc_mcontext->__ss;
        sym("pc", ts->__pc);
        sym("lr", ts->__lr);
        for (int r = 0; r < 4; r++) outf("  x%d=0x%llx\n", r, (unsigned long long)ts->__x[r]);
        uint64_t *fp = (uint64_t *)(uintptr_t)ts->__fp;
        for (int k = 0; k < 40 && fp && ((uintptr_t)fp & 7) == 0; k++) {
            sym("bt", fp[1]);
            uint64_t *nx = (uint64_t *)(uintptr_t)fp[0];
            if (nx <= fp) break;
            fp = nx;
        }
    }
    signal(sig, SIG_DFL);
    raise(sig);
}

/* Write code in a shared-cache page (private copy of the page). */
extern int vm_protect(uint32_t task, uint64_t addr, uint64_t size, int set_max, int prot);
extern uint32_t mach_task_self_;
extern void sys_icache_invalidate(void *start, size_t len);
static int poke(uint8_t *f, const void *bytes, size_t n) {
    uint64_t pg = (uint64_t)(uintptr_t)f & ~0x3fffULL;
    size_t len = ((uint64_t)(uintptr_t)f + n > pg + 0x4000) ? 0x8000 : 0x4000;
    int kr = vm_protect(mach_task_self_, pg, len, 0, 0x1 | 0x2 | 0x10 /* R|W|COPY */);
    if (kr) return kr;
    memcpy(f, bytes, n);
    vm_protect(mach_task_self_, pg, len, 0, 0x1 | 0x4 /* R|X */);
    sys_icache_invalidate(f, n);
    return 0;
}

#ifndef LOG_ONLY
extern const void *_dyld_get_image_header(uint32_t image_index);

static void patch_main(uint64_t offset, const char *name,
                       const uint8_t *old, const uint8_t *new_, size_t n) {
    uint8_t *f = (uint8_t *)(uintptr_t)_dyld_get_image_header(0) + offset;
    if (memcmp(f, old, n)) {
        outf("GATE %s: original bytes mismatch\n", name);
        return;
    }
    outf("GATE %s: poke -> %d\n", name, poke(f, new_, n));
}

static void radio_stability(void) {
    static const uint8_t bt1_old[] = { 0x00, 0xf1, 0x44, 0xf9 };
    static const uint8_t bt2_old[] = { 0x20, 0xf3, 0x44, 0xf9 };
    static const uint8_t bt_new[] = { 0xe0, 0x03, 0x1f, 0xaa };
    static const uint8_t rat_old[] = { 0x42, 0x40, 0x36, 0x91 };
    static const uint8_t rat_new[] = { 0x42, 0x40, 0x34, 0x91 };
    static const uint8_t wd_old[] = { 0xfd, 0x7b, 0xbf, 0xa9 };
    static const uint8_t wd_new[] = { 0xc0, 0x03, 0x5f, 0xd6 };
    patch_main(0x5c1ebc, "bluetooth-1", bt1_old, bt_new, 4);
    patch_main(0x5c3c60, "bluetooth-2", bt2_old, bt_new, 4);
    patch_main(0x5c3c88, "bluetooth-3", bt2_old, bt_new, 4);
    patch_main(0x7de478, "rat-1", rat_old, rat_new, 4);
    patch_main(0x7e261c, "rat-2", rat_old, rat_new, 4);
    patch_main(0x26750c, "watchdog", wd_old, wd_new, 4);
    /* Internet setPolicy: iOS 6 has no nehelper, so every attempt fails after about 9 s, is repeated for ever and holds up the
     * queue that starts mobile data. No caller uses the result: return at once. */
    static const uint8_t pol_old[] = { 0xfc, 0x6f, 0xba, 0xa9 };
    patch_main(0x427cfc, "network policy", pol_old, wd_new, 4);
    /* -[TelephonyProviderDelegate providerDidReset:] ends every call. CallKit's host is missing on iOS 6, so CallKit reports a
     * reset every few seconds and calls died as soon as the other phone began to ring. The method does nothing else. */
    patch_main(0x2fb8e8, "provider reset", pol_old, wd_new, 4);
}
#endif

/* Interposing misses calls made inside the shared cache (ABM, ctu loggers). Redirect _os_log_impl itself:
 * "ldr x16, #8; br x16; .quad my_os_log_impl" over its entry. */
static void hook_os_log_impl(void) {
    void *h = dlopen("/usr/lib/system/libsystem_trace.dylib", RTLD_NOW | RTLD_NOLOAD);
    uint8_t *f = h ? (uint8_t *)dlsym(h, "_os_log_impl") : 0;
    uint32_t tramp[4] = { 0x58000050 /* ldr x16, #8 */, 0xd61f0200 /* br x16 */ };
    uint64_t tgt = (uint64_t)(uintptr_t)&my_os_log_impl;
    memcpy(&tramp[2], &tgt, 8);
    outf("--- os_log hook: %p -> %d\n", f, f ? poke(f, tramp, 16) : -1);
}

/* Until the boot maps a cache patched by tools/patch_dsc64_xpc6.py: same libxpc wire-version fix in memory. */
static void xpc_accept_v3(void) {
    void *h = dlopen("/usr/lib/system/libxpc.dylib", RTLD_NOW | RTLD_NOLOAD);
    uint8_t *ref = h ? (uint8_t *)dlsym(h, "xpc_dictionary_set_date") : 0;  /* 0x18075200c unslid */
    if (!ref) return;
    uint8_t *f = ref - 0x18075200cULL + 0x1807469b4ULL;
    static const uint8_t old[4] = { 0x80, 0x09, 0x45, 0x7a }, new_[4] = { 0x80, 0x01, 0x4c, 0x7a };
    if (memcmp(f, old, 4)) return;
    outf("--- xpc wire v3: poke -> %d\n", poke(f, new_, 4));
}

/* AudioToolbox waits for mediaserverd to come back by checking every 100 ms until its PID lookup is answered. iOS 6's
 * mediaserverd never answers it, so the check runs for ever, and each mediaserverd restart adds another one. It keeps
 * this process, launchd and mediaserverd awake: return at once from PV_CheckForServerUpStatus. */
static void stop_audio_server_poll(void) {
    void *h = dlopen("/System/Library/Frameworks/AudioToolbox.framework/AudioToolbox", RTLD_NOW | RTLD_NOLOAD);
    uint8_t *ref = h ? (uint8_t *)dlsym(h, "AudioSessionSetActive") : 0;  /* 0x1846915ec unslid */
    if (!ref) { outf("--- audio server poll: no AudioToolbox\n"); return; }
    uint8_t *f = ref - 0x1846915ecULL + 0x18465793cULL;
    static const uint8_t old[12] = { 0xf6, 0x57, 0xbd, 0xa9, 0xf4, 0x4f, 0x01, 0xa9, 0xfd, 0x7b, 0x02, 0xa9 };
    static const uint8_t ret[4] = { 0xc0, 0x03, 0x5f, 0xd6 };
    if (memcmp(f, old, 12)) { outf("--- audio server poll: original bytes mismatch\n"); return; }
    outf("--- audio server poll: poke -> %d\n", poke(f, ret, 4));
}

__attribute__((constructor)) static void cc10_init(void) {
    const char *lp = getenv("SKEUSE_SHIM_LOG");
    g_verbose = lp || access("/private/var/tmp/cc10_verbose", F_OK) == 0;
    g_fd = open(lp ? lp : LOG_PATH, O_WRONLY | O_CREAT | O_APPEND, 0644);
    outf("--- cc10 start pid=%d\n", getpid());
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_sigaction = crash;
    sa.sa_flags = SA_SIGINFO | SA_ONSTACK;
    int sigs[] = { SIGSEGV, SIGBUS, SIGABRT, SIGILL, SIGTRAP, SIGFPE };
    for (unsigned i = 0; i < sizeof sigs / sizeof sigs[0]; i++) sigaction(sigs[i], &sa, 0);
    hook_os_log_impl();
    xpc_accept_v3();
#ifndef LOG_ONLY
    radio_stability();
    stop_audio_server_poll();
#endif
}
