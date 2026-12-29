/*
 * Skeuse - iOS 6.1.4 on iPhone SE (1st gen, A9).
 * Copyright (C) 2026  KiwiOnGit
 *
 * This program is free software: you can redistribute it and/or modify
 * it under the terms of the GNU General Public License as published by
 * the Free Software Foundation, either version 2 of the License, or
 * (at your option) any later version.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program.  If not, see <https://www.gnu.org/licenses/>.
 */
/* H264H2.videodecoder for the iPhone 5s: iOS 6 VideoToolbox plug-in that hands H.264 samples to the 64-bit helper
 * (gpu_games_camera_vtd), which decodes them on the decoder chip (AppleVXD393) with iOS 10's VideoToolbox. The answer is an
 * IOSurface ID; the picture is shown from that surface without a copy. If the helper is not there when the codec registers, or
 * /private/var/tmp/skeuse_no_hwdec exists, the software decoder (H264SW.videodecoder) registers instead. */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include <stdarg.h>
#include <fcntl.h>
#include <unistd.h>
#include <dlfcn.h>
#include <pthread.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>
#include "gpu_games_camera_vtd_ipc.h"

typedef const void *CF;
typedef int32_t OSStatus;
typedef struct { int32_t width, height; } Dims;

#define F(ret, name, args) static ret (*p_##name) args
F(void *, CMBaseObjectGetDerivedStorage, (void *));
F(OSStatus, CMDerivedObjectCreate, (CF, const void *, uint32_t, void **));
F(CF, CMFormatDescriptionGetExtension, (CF, CF));
F(Dims, CMVideoFormatDescriptionGetDimensions, (CF));
F(CF, CMSampleBufferGetDataBuffer, (CF));
F(size_t, CMBlockBufferGetDataLength, (CF));
F(OSStatus, CMBlockBufferCopyDataBytes, (CF, size_t, size_t, void *));
F(CF, CFDictionaryGetValue, (CF, CF));
F(void *, CFDictionaryCreateMutable, (CF, long, const void *, const void *));
F(void, CFDictionarySetValue, (void *, CF, CF));
F(CF, CFNumberCreate, (CF, long, const void *));
F(CF, CFStringCreateWithCString, (CF, const char *, uint32_t));
F(const uint8_t *, CFDataGetBytePtr, (CF));
F(long, CFDataGetLength, (CF));
F(unsigned long, CFGetTypeID, (CF));
F(unsigned long, CFDataGetTypeID, (void));
F(void, CFRelease, (CF));
F(CF, CFCopyDescription, (CF));
F(int, CFStringGetCString, (CF, char *, long, uint32_t));
F(OSStatus, CVPixelBufferPoolCreatePixelBuffer, (CF, CF, void **));
F(OSStatus, CVPixelBufferLockBaseAddress, (CF, unsigned long));
F(OSStatus, CVPixelBufferUnlockBaseAddress, (CF, unsigned long));
F(void *, CVPixelBufferGetBaseAddressOfPlane, (CF, size_t));
F(size_t, CVPixelBufferGetBytesPerRowOfPlane, (CF, size_t));
F(size_t, CVPixelBufferGetHeightOfPlane, (CF, size_t));
F(size_t, CVPixelBufferGetWidthOfPlane, (CF, size_t));
F(void, CVBufferRelease, (CF));
F(OSStatus, CVPixelBufferCreateWithIOSurface, (CF, void *, CF, void **));
F(void *, IOSurfaceLookup, (uint32_t));
F(uint32_t, VTVideoDecoderGetClassID, (void));
F(OSStatus, VTRegisterVideoDecoder, (uint32_t, OSStatus (*)(uint32_t, CF, void **)));
F(OSStatus, VTDecoderSessionSetPixelBufferAttributes, (void *, CF));
F(CF, VTDecoderSessionGetPixelBufferPool, (void *));
F(OSStatus, VTDecoderSessionEmitDecodedFrame, (void *, void *, OSStatus, uint32_t, CF));
static CF *p_kCFAllocatorDefault, *p_kCFTypeDictionaryKeyCallBacks, *p_kCFTypeDictionaryValueCallBacks;
static CF *p_kAtoms, *p_kCVPixelBufferPixelFormatTypeKey, *p_kCVPixelBufferWidthKey, *p_kCVPixelBufferHeightKey, *p_kCVPixelBufferIOSurfacePropertiesKey;

static void dlog(const char *fmt, ...) {
    char b[200]; va_list ap; va_start(ap, fmt); int n = vsnprintf(b, sizeof b, fmt, ap); va_end(ap);
    if (n <= 0) return; if (n >= (int)sizeof b) n = sizeof b - 1;
    int fd = open("/private/var/tmp/skeuse_h264hwdec.log", O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd >= 0) { write(fd, b, n); close(fd); }
}

#define LS(h, n) do { p_##n = dlsym(h, #n); if (!p_##n) { dlog("missing %s\n", #n); return -1; } } while (0)
static int resolve(void) {
    static int done;
    if (done) return 0;
    void *cf = dlopen("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation", RTLD_LAZY);
    void *cm = dlopen("/System/Library/Frameworks/CoreMedia.framework/CoreMedia", RTLD_LAZY);
    void *cv = dlopen("/System/Library/Frameworks/CoreVideo.framework/CoreVideo", RTLD_LAZY);
    void *vt = dlopen("/System/Library/Frameworks/VideoToolbox.framework/VideoToolbox", RTLD_LAZY);
    if (!cf || !cm || !cv || !vt) return -1;
    LS(cf, kCFAllocatorDefault); LS(cf, kCFTypeDictionaryKeyCallBacks); LS(cf, kCFTypeDictionaryValueCallBacks);
    LS(cf, CFDictionaryGetValue); LS(cf, CFDictionaryCreateMutable); LS(cf, CFDictionarySetValue); LS(cf, CFNumberCreate);
    LS(cf, CFStringCreateWithCString); LS(cf, CFDataGetBytePtr); LS(cf, CFDataGetLength); LS(cf, CFGetTypeID);
    LS(cf, CFDataGetTypeID); LS(cf, CFRelease); LS(cf, CFCopyDescription); LS(cf, CFStringGetCString);
    LS(cm, CMBaseObjectGetDerivedStorage); LS(cm, CMDerivedObjectCreate); LS(cm, CMFormatDescriptionGetExtension);
    LS(cm, CMVideoFormatDescriptionGetDimensions); LS(cm, CMSampleBufferGetDataBuffer); LS(cm, CMBlockBufferGetDataLength);
    LS(cm, CMBlockBufferCopyDataBytes);
    p_kAtoms = dlsym(cm, "kCMFormatDescriptionExtension_SampleDescriptionExtensionAtoms");
    LS(cv, CVPixelBufferPoolCreatePixelBuffer); LS(cv, CVPixelBufferLockBaseAddress); LS(cv, CVPixelBufferUnlockBaseAddress);
    LS(cv, CVPixelBufferGetBaseAddressOfPlane); LS(cv, CVPixelBufferGetBytesPerRowOfPlane); LS(cv, CVPixelBufferGetHeightOfPlane);
    LS(cv, CVPixelBufferGetWidthOfPlane); LS(cv, CVBufferRelease); LS(cv, CVPixelBufferCreateWithIOSurface);
    void *io = dlopen("/System/Library/PrivateFrameworks/IOSurface.framework/IOSurface", RTLD_LAZY);
    if (!io) return -1;
    LS(io, IOSurfaceLookup);
    LS(cv, kCVPixelBufferPixelFormatTypeKey); LS(cv, kCVPixelBufferWidthKey); LS(cv, kCVPixelBufferHeightKey);
    LS(cv, kCVPixelBufferIOSurfacePropertiesKey);
    LS(vt, VTVideoDecoderGetClassID); LS(vt, VTRegisterVideoDecoder); LS(vt, VTDecoderSessionSetPixelBufferAttributes);
    LS(vt, VTDecoderSessionGetPixelBufferPool); LS(vt, VTDecoderSessionEmitDecodedFrame);
    if (!p_kAtoms) return -1;
    done = 1;
    return 0;
}

typedef struct { void *session; int w, h, fd; uint32_t sid; uint32_t frames, errors; uint8_t *buf; size_t cap; pthread_mutex_t mu; int mu_ok; } Dec;

static int helper_connect(void) {
    if (access("/private/var/tmp/skeuse_no_hwdec", F_OK) == 0) return -1;
    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    int one = 1; struct timeval tv = { 2, 0 };
    (void)setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof one);
    (void)setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    (void)setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
    struct sockaddr_un sa; memset(&sa, 0, sizeof sa); sa.sun_family = AF_UNIX;
    strncpy(sa.sun_path, SKEUSE_VTD_SOCK_PATH, sizeof sa.sun_path - 1);
    if (connect(fd, (struct sockaddr *)&sa, sizeof sa) != 0) { close(fd); return -1; }
    return fd;
}

/* One request, one answer. Answers to decode commands carry no payload. */
static OSStatus call(int fd, uint32_t cmd, uint32_t sid, uint32_t a0, uint32_t a1, const void *p, size_t n, VtdRspHdr *rsp) {
    VtdReqHdr q = { SKEUSE_VTD_MAGIC_REQ, cmd, sid, a0, a1, (uint32_t)n };
    if (n > SKEUSE_VTD_MAX_PAYLOAD || vtd_write_full(fd, &q, sizeof q) != 0 || (n && vtd_write_full(fd, p, n) != 0) ||
        vtd_read_full(fd, rsp, sizeof *rsp) != 0 || vtd_validate_rsp_hdr(rsp) != 0 || rsp->payload_len != 0) return -12903;
    return rsp->status;
}

static void dec_finalize(void *o) {
    Dec *d = p_CMBaseObjectGetDerivedStorage(o);
    VtdRspHdr r;
    if (d->sid) { (void)call(d->fd, VTD_CMD_DEC_DESTROY, d->sid, 0, 0, NULL, 0, &r); close(d->fd); dlog("end: %u frames, %u errors\n", d->frames, d->errors); }
    free(d->buf);
    if (d->mu_ok) pthread_mutex_destroy(&d->mu);
}
static CF dec_debug(void *o) { (void)o; return NULL; }
static OSStatus dec_copy_prop(void *o, CF k, CF a, void *out) { (void)o; (void)k; (void)a; (void)out; return -12784; }
static OSStatus dec_set_prop(void *o, CF k, CF v) { (void)o; (void)k; (void)v; return 0; }

static OSStatus dec_start(void *o, void *session, CF fd) {
    Dec *d = p_CMBaseObjectGetDerivedStorage(o);
    d->session = session;
    Dims dm = p_CMVideoFormatDescriptionGetDimensions(fd);
    d->w = dm.width; d->h = dm.height;
    CF key = p_CFStringCreateWithCString(*p_kCFAllocatorDefault, "avcC", 0x08000100);
    CF atoms = p_CMFormatDescriptionGetExtension(fd, *p_kAtoms);
    CF avcc = atoms ? p_CFDictionaryGetValue(atoms, key) : NULL;
    p_CFRelease(key);
    if (!avcc || p_CFGetTypeID(avcc) != p_CFDataGetTypeID()) { dlog("no avcC\n"); return -12911; }
    VtdRspHdr r;
    int c = helper_connect();
    if (c < 0) { dlog("no helper\n"); return -12911; }
    OSStatus e = call(c, VTD_CMD_DEC_CREATE, 0, (uint32_t)d->w, (uint32_t)d->h, p_CFDataGetBytePtr(avcc), (size_t)p_CFDataGetLength(avcc), &r);
    if (e != 0 || r.session_id == 0) { close(c); dlog("start %dx%d refused: %d\n", d->w, d->h, (int)e); return -12911; }
    d->fd = c; d->sid = r.session_id;
    d->mu_ok = pthread_mutex_init(&d->mu, NULL) == 0;
    int32_t v;
    void *at = p_CFDictionaryCreateMutable(*p_kCFAllocatorDefault, 0, p_kCFTypeDictionaryKeyCallBacks, p_kCFTypeDictionaryValueCallBacks);
    void *io = p_CFDictionaryCreateMutable(*p_kCFAllocatorDefault, 0, p_kCFTypeDictionaryKeyCallBacks, p_kCFTypeDictionaryValueCallBacks);
    CF nw, nh, nf;
    v = d->w; nw = p_CFNumberCreate(*p_kCFAllocatorDefault, 3, &v);
    v = d->h; nh = p_CFNumberCreate(*p_kCFAllocatorDefault, 3, &v);
    v = 0x34323076; nf = p_CFNumberCreate(*p_kCFAllocatorDefault, 3, &v);   /* '420v' */
    p_CFDictionarySetValue(at, *p_kCVPixelBufferWidthKey, nw); p_CFDictionarySetValue(at, *p_kCVPixelBufferHeightKey, nh);
    p_CFDictionarySetValue(at, *p_kCVPixelBufferPixelFormatTypeKey, nf); p_CFDictionarySetValue(at, *p_kCVPixelBufferIOSurfacePropertiesKey, io);
    OSStatus s = p_VTDecoderSessionSetPixelBufferAttributes(session, at);
    p_CFRelease(nw); p_CFRelease(nh); p_CFRelease(nf); p_CFRelease(io); p_CFRelease(at);
    dlog("start %dx%d session %u attrs %d\n", d->w, d->h, d->sid, (int)s);
    return s;
}

static OSStatus dec_decode(void *o, void *frameRef, CF sbuf, uint32_t flags, uint32_t *infoOut) {
    Dec *d = p_CMBaseObjectGetDerivedStorage(o);
    (void)flags;
    if (infoOut) *infoOut = 0;
    void *pb = NULL; OSStatus err = -12909;
    pthread_mutex_lock(&d->mu);
    CF bb = p_CMSampleBufferGetDataBuffer(sbuf);
    size_t n = bb ? p_CMBlockBufferGetDataLength(bb) : 0;
    if (n > d->cap && n <= SKEUSE_VTD_MAX_PAYLOAD) { free(d->buf); d->cap = n + n / 2; if (!(d->buf = malloc(d->cap))) d->cap = 0; }
    if (n >= 5 && n <= d->cap && p_CMBlockBufferCopyDataBytes(bb, 0, n, d->buf) == 0) {
        VtdRspHdr r;
        err = call(d->fd, VTD_CMD_DEC_FRAME, d->sid, d->frames * 33, 0, d->buf, n, &r);
        if (err == 0) {
            void *surf = p_IOSurfaceLookup(r.arg0);
            err = surf ? p_CVPixelBufferCreateWithIOSurface(*p_kCFAllocatorDefault, surf, NULL, &pb) : -12909;
            if (surf) p_CFRelease(surf);
            if (d->frames == 0) dlog("first frame: surface %u, %ux%u, err %d\n", r.arg0, r.arg1 >> 16, r.arg1 & 0xffff, (int)err);
        }
    }
    d->frames++;
    if (err != 0 && d->errors++ < 5) dlog("frame %u (%lu bytes): %d\n", d->frames, (unsigned long)n, (int)err);
    pthread_mutex_unlock(&d->mu);
    p_VTDecoderSessionEmitDecodedFrame(d->session, frameRef, err, err ? 2 /* FrameDropped */ : 0, err ? NULL : pb);
    if (pb) p_CVBufferRelease(pb);
    return 0;
}

/* Every frame is answered before dec_decode returns: nothing to flush. */
static OSStatus dec_finish(void *o) { (void)o; return 0; }

static OSStatus dec_copy_supported(void *o, CF *out) {
    (void)o;
    if (out) *out = p_CFDictionaryCreateMutable(*p_kCFAllocatorDefault, 0, p_kCFTypeDictionaryKeyCallBacks, p_kCFTypeDictionaryValueCallBacks);
    return 0;
}

static const struct { size_t version, storage; void *eq, *fmt; void (*fin)(void *); CF (*dbg)(void *);
    OSStatus (*cp)(void *, CF, CF, void *); OSStatus (*sp)(void *, CF, CF); void *rsv; } kBase = {
    1, sizeof(Dec), 0, 0, dec_finalize, dec_debug, dec_copy_prop, dec_set_prop, 0 };
static const struct { size_t version; OSStatus (*start)(void *, void *, CF); OSStatus (*decode)(void *, void *, CF, uint32_t, uint32_t *);
    OSStatus (*supported)(void *, CF *); void *rsv[3]; OSStatus (*finish)(void *); } kDecClass =
    { 2, dec_start, dec_decode, dec_copy_supported, { 0, 0, 0 }, dec_finish };
static const struct { size_t version; const void *base, *dec; } kVTable = { 0, &kBase, &kDecClass };

static OSStatus dec_create(uint32_t type, CF alloc, void **out) {
    (void)type;
    if (!out) return -12902;
    *out = NULL;
    return p_CMDerivedObjectCreate(alloc, &kVTable, p_VTVideoDecoderGetClassID(), out);
}

__attribute__((visibility("default")))
void H264H2Register(void) {
    int fd = resolve() == 0 ? helper_connect() : -1;
    if (fd < 0) {
        void *sw = dlopen("/System/Library/VideoDecoders/H264SW.videodecoder", RTLD_NOW);
        void (*reg)(void) = sw ? (void (*)(void))dlsym(sw, "H264H2Register") : NULL;
        dlog("helper not available, software decoder %s\n", reg ? "used" : "missing");
        if (reg) reg();
        return;
    }
    close(fd);
    dlog("register avc1 -> %d\n", (int)p_VTRegisterVideoDecoder(0x61766331 /* avc1 */, dec_create));
}
