/* skeuse_ctticket: hands iOS 10's CommCenter this phone's Apple-signed activation ticket. iOS 6 lockdownd sends its older format, which
 * iOS 10 doesn't accept.   skeuse_ctticket         prints the status only
 *                          skeuse_ctticket FILE    sends the ticket in FILE (base64 text)
 *                          skeuse_ctticket auto    takes it from the activation record that iOS 6 got when this phone was activated,
 * and sends it if this one was not accepted yet. com.skeuse.ticket runs that at each start and after each activation. Never prints a ticket. */

typedef void *X; typedef unsigned long L;
int printf(const char *, ...); void *dlopen(const char *, int); void *dlsym(void *, const char *); int open(const char *, int, ...); long read(int, void *, L); int close(int);
long write(int, const void *, L); int access(const char *, int); unsigned sleep(unsigned); int rename(const char *, const char *); int memcmp(const void *, const void *, L);
char *strstr(const char *, const char *); L strlen(const char *); void free(void *); int strcmp(const char *, const char *);
#ifndef DIR
#define DIR "/private/var/root/Library/Lockdown/"
#define ON "/System/Library/LaunchDaemons/com.skeuse.commcenter10.plist"
#endif
#define SENT DIR "skeuse_ticket.sent"
static void ev(void *b, X e) {}
static struct { L r, size; } bd = {0, 20}; static struct { void *isa; int fl, res; void *inv; void *d; } blk = {0, 1 << 28, 0, ev, &bd};
static char rec[65536], raw[49152], t[4096], old[4096];

static long load(const char *f, char *b, long max) {
    long n = 0, k; int d = open(f, 0);
    if (d < 0) return -1;
    while (n < max - 1 && (k = read(d, b + n, max - 1 - n)) > 0) n += k;
    close(d); b[n] = 0; return n;
}
static const char *find(const char *b, long n, const char *w) {
    long k = strlen(w);
    for (long i = 0; i + k <= n; i++) if (!memcmp(b + i, w, k)) return b + i;
    return 0;
}
static int value(int c) { return c >= 'A' && c <= 'Z' ? c - 'A' : c >= 'a' && c <= 'z' ? c - 71 : c >= '0' && c <= '9' ? c + 4 : c == '+' ? 62 : c == '/' ? 63 : -1; }
/* "ActivationTicket" = "BASE64"; in the account token, which is base64 itself when the record is an XML file. Length, or 0. */
static long ticket(void) {
    long n = load(DIR "activation_records/activation_record.plist", rec, sizeof rec), m = 0, k = 0;
    if (n < 100) return 0;
    const char *b = rec, *p = find(b, n, "\"ActivationTicket\"");
    if (!p) {
        if (!(p = find(rec, n, "<key>AccountToken</key>")) || !(p = strstr(p, "<data>"))) return 0;
        unsigned acc = 0; int bits = 0, v;
        for (p += 6; *p && *p != '<' && m < (long)sizeof raw - 1; p++) if ((v = value(*p)) >= 0) {
            acc = acc << 6 | v; if ((bits += 6) >= 8) raw[m++] = acc >> (bits -= 8);
        }
        raw[m] = 0; b = raw; n = m;
        if (!(p = find(b, n, "\"ActivationTicket\""))) return 0;
    }
    const char *end = b + n;
    for (p += 18; p < end && (*p == ' ' || *p == '='); p++) ;
    if (p >= end || *p++ != '"') return 0;
    for (; p < end && *p != '"'; p++) {
        if (*p == '\\' && p + 1 < end && p[1] == 'n') { p++; continue; }
        if (*p <= ' ') continue;
        if ((value(*p) < 0 && *p != '=') || k >= (long)sizeof t - 1) return 0;
        t[k++] = *p;
    }
    t[k] = 0; return p < end && k >= 100 ? k : 0;
}

static X k; static X (*dict)(void *, void *, L), (*ask)(X, X); static void (*str)(X, const char *, const char *), (*set)(X, const char *, X), (*drop)(X); static char *(*text)(X);
static char *request(int send) {   /* the service's answer as text, or 0 */
    X m = dict(0, 0, 0); str(m, "kRequest", send ? "kPostponementSetTicket" : "kPostponementGetStatus");
    if (send) { X d = dict(0, 0, 0); str(d, "ActivationTicket", t); str(d, "ActivationState", "Activated"); set(m, "kPostponementTicket", d); drop(d); }
    X r = ask(k, m); char *s = r ? text(r) : 0;
    drop(m); if (r) drop(r);
    return s;
}

static int automatic(long n) {
    int sent = 0, up = 0;
    for (int i = 0; i < 90 && sent < 5; i++, sleep(10)) {
        char *s = request(0); int on = s && strstr(s, "kCTPostponementStatusActivated\"");
        up = s && strstr(s, "kCTPostponementStatus\""); free(s);
        int same = load(SENT, old, sizeof old) == n && !memcmp(old, t, n);
        if (up && on && (same || sent)) {
            if (!same) {
                int f = open(SENT ".new", 0x601, 0600), bad = f < 0 || write(f, t, n) != n;
                if (f >= 0) close(f);
                if (bad || rename(SENT ".new", SENT)) printf("cannot write " SENT "\n");
            }
            printf("the modem is activated\n"); return 0;
        }
        if (up && i % 3 == 0) { free(request(1)); sent++; printf("ticket sent\n"); }   /* half a minute between tries */
    }
    printf(up ? "the modem did not accept the ticket\n" : "the phone service does not answer\n"); return 1;
}

int main(int c, char **v) {
    void *x = dlopen("/usr/lib/libSystem.B.dylib", 1); long n = 0; int is = c > 1 && !strcmp(v[1], "auto");
    X (*service)(const char *, void *, unsigned long long) = dlsym(x, "xpc_connection_create_mach_service");
    void (*handler)(X, void *) = dlsym(x, "xpc_connection_set_event_handler"), (*resume)(X) = dlsym(x, "xpc_connection_resume");
    dict = dlsym(x, "xpc_dictionary_create"); str = dlsym(x, "xpc_dictionary_set_string"); set = dlsym(x, "xpc_dictionary_set_value"); drop = dlsym(x, "xpc_release");
    ask = dlsym(x, "xpc_connection_send_message_with_reply_sync"); text = dlsym(x, "xpc_copy_description"); blk.isa = dlsym(x, "_NSConcreteGlobalBlock");
    if (is) {
        if (access(ON, 0)) return 0;   /* the phone service is off */
        for (int i = 0; !(n = ticket()); i++) { if (i == 60) { printf("not activated yet\n"); return 0; } sleep(5); }
    } else if (c > 1) {
        if ((n = load(v[1], t, sizeof t)) < 0) { printf("no ticket file\n"); return 1; }
        while (n > 0 && t[n - 1] <= ' ') t[--n] = 0;
        if (n < 100) return 1;
    }
    k = service("com.apple.commcenter.xpc", 0, 0); handler(k, &blk); resume(k);
    if (is) return automatic(n);
    char *s = request(n > 0); printf("%s\n", s ? s : "no reply"); return 0;
}
