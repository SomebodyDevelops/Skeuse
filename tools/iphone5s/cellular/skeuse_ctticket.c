/* skeuse_ctticket <file>: hands iOS 10's CommCenter this phone's Apple-signed activation ticket (base64 text, from the phone's own
 * activation record). iOS 6 lockdownd sends its older format, which iOS 10 doesn't accept. Without a file: prints the status only. */

typedef void *X; int printf(const char *, ...); void *dlopen(const char *, int); void *dlsym(void *, const char *); int open(const char *, int, ...); long read(int, void *, unsigned long); int close(int);
static void ev(void *b, X e) {}
static struct { unsigned long r, size; } bd = {0, 20}; static struct { void *isa; int fl, res; void *inv; void *d; } blk = {0, 1 << 28, 0, ev, &bd};
int main(int c, char **v) {
    void *x = dlopen("/usr/lib/libSystem.B.dylib", 1);
#define F(r, n, a) r(*n) a = dlsym(x, #n)
    F(X, xpc_connection_create_mach_service, (const char *, void *, unsigned long long)); F(void, xpc_connection_set_event_handler, (X, void *)); F(void, xpc_connection_resume, (X));
    F(X, xpc_dictionary_create, (void *, void *, unsigned long)); F(void, xpc_dictionary_set_string, (X, const char *, const char *)); F(void, xpc_dictionary_set_value, (X, const char *, X));
    F(X, xpc_connection_send_message_with_reply_sync, (X, X)); F(char *, xpc_copy_description, (X));
    blk.isa = dlsym(x, "_NSConcreteGlobalBlock"); static char t[4096]; long n = 0;
    if (c > 1) { int f = open(v[1], 0); if (f < 0) { printf("no ticket file\n"); return 1; } n = read(f, t, sizeof t - 1); close(f); while (n > 0 && t[n - 1] <= ' ') t[--n] = 0; if (n < 100) return 1; }
    X k = xpc_connection_create_mach_service("com.apple.commcenter.xpc", 0, 0); xpc_connection_set_event_handler(k, &blk); xpc_connection_resume(k);
    X m = xpc_dictionary_create(0, 0, 0); xpc_dictionary_set_string(m, "kRequest", n ? "kPostponementSetTicket" : "kPostponementGetStatus");
    if (n) { X d = xpc_dictionary_create(0, 0, 0); xpc_dictionary_set_string(d, "ActivationTicket", t); xpc_dictionary_set_string(d, "ActivationState", "Activated"); xpc_dictionary_set_value(m, "kPostponementTicket", d); }
    X r = xpc_connection_send_message_with_reply_sync(k, m); printf("%s\n", r ? xpc_copy_description(r) : "no reply"); return 0;
}
