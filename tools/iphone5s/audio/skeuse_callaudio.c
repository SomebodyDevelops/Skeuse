// Call audio for iOS 6 on an iPhone 5s (loaded into mediaserverd).
//
// iOS 6 runs the sound of a phone call itself: AudioToolbox's "Faceplanter" starts the microphone,
// earpiece and modem devices when the route becomes a voice call. GetFPDeviceType() limits it to
// hw.model N94, N41 and N42, so on any other model a call connects and stays silent.
// The function caches its answer in a variable; this fills the variable in with N41's answer (iPhone 5,
// which the rest of the iOS 6 sound code already treats this phone as) before anything asks.
#include <dlfcn.h>
#include <stdint.h>
#include <string.h>

#define KNOWN   "AudioServicesPlaySystemSound"  // exported function, to find how far the cache moved
#define FN      0x30b58ff0u                     // GetFPDeviceType in iOS 6.1.4 (10B350), armv7s
#define TYPE_N41 3

// push {r4,r5,r7,lr}; add r7,sp,#8; sub sp,#0x10; mov r4,sp; bic r4,r4,#7; mov sp,r4;
// movw r5,#0x4a0a; movt r5,#0x891; add r5,pc; ldr r4,[r5]
static const uint16_t want[] = { 0xb5b0, 0xaf02, 0xb084, 0x466c, 0xf024, 0x0407, 0x46a5, 0xf644, 0x250a, 0xf6c0, 0x0591, 0x447d, 0x682c };

int *callaudio_slot(void) {
    void *h = dlopen("/System/Library/Frameworks/AudioToolbox.framework/AudioToolbox", RTLD_LAZY);
    uintptr_t k = h ? (uintptr_t)dlsym(h, KNOWN) & ~1u : 0;
    if (!k) return 0;
    uintptr_t fn = FN + (k - 0x30c1b4f0u);
    if (memcmp((void *)fn, want, sizeof want)) return 0;      // another iOS version: leave it alone
    return (int *)(fn + 0x1a + 0x08914a0a);                   // pc of the add at +0x16, plus movw/movt
}

__attribute__((constructor)) static void init(void) {
    int *slot = callaudio_slot();
    if (slot && *slot == 0) *slot = TYPE_N41;
}
