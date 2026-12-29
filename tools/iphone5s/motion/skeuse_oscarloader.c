/* skeuse_oscarloader: loads the iPhone 5s motion coprocessor (M7, "Oscar") firmware on iOS 6 userland, as iOS 10's oscard does:
 * open AppleOscarFirmware (type 0) and pass the image as the input structure of selector 0. Stays running and loads it again
 * whenever the chip restarts and the kernel publishes the service again.
 *   skeuse_oscarloader [-n]     -n: only report what it would do */
typedef unsigned u; typedef unsigned long Z; typedef const void *R;
int printf(const char *, ...); int open(const char *, int, ...); long read(int, void *, Z); long long lseek(int, long long, int); int close(int);
void *malloc(Z); void free(void *); int strcmp(const char *, const char *); int fflush(void *); u sleep(u);
extern u kIOMasterPortDefault, mach_task_self_; extern R kCFRunLoopDefaultMode;
R IOServiceMatching(const char *); int IOServiceOpen(u, u, u, u *); int IOServiceClose(u); int IOObjectRelease(u); u IOIteratorNext(u);
int IOConnectCallStructMethod(u, u, const void *, Z, void *, Z *); R IORegistryEntryCreateCFProperty(u, R, R, u);
R IONotificationPortCreate(u); R IONotificationPortGetRunLoopSource(R); int IOServiceAddMatchingNotification(R, const char *, R, void *, void *, u *);
R CFStringCreateWithCString(R, const char *, u); int CFStringGetCString(R, char *, long, u); void CFRelease(R); Z CFGetTypeID(R); Z CFStringGetTypeID(void);
R CFRunLoopGetCurrent(void); void CFRunLoopAddSource(R, R, R); void CFRunLoopRun(void);
#define DIR "/usr/standalone/firmware/oscar/"
static int dry;
static void prop(u s, const char *k) {
    R ks = CFStringCreateWithCString(0, k, 0x08000100), v = IORegistryEntryCreateCFProperty(s, ks, 0, 0); char b[256] = "(not a string)";
    if (v) { if (CFGetTypeID(v) == CFStringGetTypeID()) CFStringGetCString(v, b, sizeof b, 0x08000100); printf("  %s = %s\n", k, b); CFRelease(v); } else printf("  %s: none\n", k);
    CFRelease(ks);
}
static void load(u s) {
    prop(s, "firmware-image-path"); prop(s, "firmware-image"); prop(s, "reason");
    int fd = open(DIR "CoreMotionOscarFirmware.image", 0); if (fd < 0) { printf("no firmware file\n"); return; }
    long n = (long)lseek(fd, 0, 2); lseek(fd, 0, 0); void *p = malloc(n); long got = read(fd, p, n); close(fd);
    printf("  image %ld bytes, read %ld\n", n, got);
    if (got == n && !dry) { u c = 0; int e = IOServiceOpen(s, mach_task_self_, 0, &c); printf("  open 0x%x\n", e);
        if (!e) { e = IOConnectCallStructMethod(c, 0, p, n, 0, 0); printf("  load 0x%x\n", e); IOServiceClose(c); } }
    free(p);
}
static void found(void *ctx, u it) { u s; while ((s = IOIteratorNext(it))) { printf("motion chip wants firmware\n"); load(s); IOObjectRelease(s); fflush(0); } }
int main(int argc, char **argv) {
    dry = argc > 1 && !strcmp(argv[1], "-n");
    R port = IONotificationPortCreate(kIOMasterPortDefault); u it = 0;
    int e = IOServiceAddMatchingNotification(port, "IOServiceMatched", IOServiceMatching("AppleOscarFirmware"), found, 0, &it);
    if (e) { printf("notification 0x%x\n", e); fflush(0); sleep(10); return 1; }
    found(0, it); fflush(0); if (dry) return 0;
    CFRunLoopAddSource(CFRunLoopGetCurrent(), IONotificationPortGetRunLoopSource(port), kCFRunLoopDefaultMode); CFRunLoopRun(); return 0;
}
