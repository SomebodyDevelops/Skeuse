/* NoNumberText: stops iOS 6's imagent from texting Apple to register the phone number for iMessage.
 * Active only while /private/var/mobile/Library/Preferences/no-number-text exists. Apple ID iMessage is not affected. */
#import <Foundation/Foundation.h>
#import <objc/runtime.h>
#include <dlfcn.h>
#include <unistd.h>
#include <fcntl.h>
#include <time.h>
static IMP orig;
static void L(const char *s) {
    char b[120]; time_t t = time(0); struct tm m; localtime_r(&t, &m);
    int n = snprintf(b, sizeof b, "%02d:%02d:%02d %s\n", m.tm_hour, m.tm_min, m.tm_sec, s);
    int d = open("/private/var/mobile/Library/Logs/NoNumberText.log", O_WRONLY | O_CREAT | O_TRUNC, 0600);
    if (d >= 0) { write(d, b, n); close(d); }
}
static void send_text(id self, SEL cmd) {
    if (!access("/private/var/mobile/Library/Preferences/no-number-text", F_OK)) { L("registration text blocked"); return; }
    ((void (*)(id, SEL))orig)(self, cmd);
}
static void go(void) {
    Class c = objc_getClass("IMDAppleSMSRegistrationCenter");
    Method m = c && !orig ? class_getInstanceMethod(c, sel_registerName("_sendSMSVerification")) : 0;
    if (m) { orig = method_getImplementation(m); method_setImplementation(m, (IMP)send_text); L("ready"); }
}
__attribute__((constructor)) static void start(void) {
    dlopen("/System/Library/PrivateFrameworks/IMDAppleServices.framework/IMDAppleServices", 1); go();
}
