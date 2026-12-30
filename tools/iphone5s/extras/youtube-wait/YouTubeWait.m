// TubeReplacer waits whole seconds, dropping the fraction, when YouTube asks it
// to back off. On a fast connection it then spends all 10 retries before the
// wait is over and shows "Playback error". Round the wait up instead.
#import <Foundation/Foundation.h>
#include <objc/runtime.h>
#include <dispatch/dispatch.h>

static void (*orig)(id, SEL, id);
static void setBackoffTill(id self, SEL cmd, NSDate *date)
{
    NSTimeInterval left = [date timeIntervalSinceNow];
    if (left > 0.01) {
        NSLog(@"YouTubeWait: asked to wait %.2f s", left);
        date = [date dateByAddingTimeInterval:0.999];
    }
    orig(self, cmd, date);
}

__attribute__((constructor)) static void start(void)
{
    // TubeReplacer may load after this file, so look for it once the app runs.
    dispatch_async(dispatch_get_main_queue(), ^{
        Method m = class_getInstanceMethod(objc_getClass("TRSabrStream"), sel_registerName("setBackoffTill:"));
        if (m) orig = (void *)method_setImplementation(m, (IMP)setBackoffTill);
        NSLog(@"YouTubeWait: %s", m ? "ready" : "TubeReplacer not found");
    });
}
