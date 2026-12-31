#!/bin/bash
# Skeuse - iOS 6.1.4 on iPhone 5s (A7).
# Copyright (C) 2026  KiwiOnGit
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 2 of the License, or
# (at your option) any later version.  See the LICENSE file.

# Builds what tools/port_rootfs_5s.py installs for the iPhone 5s (macOS with Xcode).
#
#   tools/build_iphone5s.sh                    Skeuse's own programs    -> deploy/iphone5s/root/  (may be shipped in a release)
#   tools/build_iphone5s.sh <5s iOS 10.2.1 root>  also Apple's programs, converted -> deploy/iphone5s/apple/  (never share these)
#
# The iOS 10 root is the 5s's own (058-67191-028.dmg of iPhone_4.0_64bit_10.2.1_14D27_Restore.ipsw), mounted or extracted.
set -euo pipefail
IOS10=${1:-}; [ -z "$IOS10" ] || IOS10=$(cd "$IOS10" && pwd)
cd "$(dirname "$0")"; # relative paths from here on: they never contain spaces
OUT=../deploy/iphone5s; ROOT=$OUT/root; D=iphone5s; O=ondevice
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
rm -rf "$ROOT"; mkdir -p "$ROOT"
SDK=$(xcrun --sdk iphoneos --show-sdk-path); RT=$(xcrun clang -print-resource-dir)/lib/darwin/libclang_rt.ios.a

# stubs ARCH OBJECT [symbols the program finds elsewhere]: one stub library per Apple library the object needs, into $LIBS
stubs() {
    local arch=$1 obj=$2 own=${3:-} syms; rm -rf "$T/s"; mkdir "$T/s"; LIBS=()
    syms=$(nm -u "$obj" | sed 's/^ *//' | grep -v '^___aeabi\|^___.*[sd]i3$\|^_dyld_stub' | sort -u)
    [ -z "$own" ] || syms=$(printf '%s\n' "$syms" | grep -vxF "$own")
    lib() { # name, install name, pattern
        local s; s=$(printf '%s\n' "$syms" | grep -E "$3" || true); syms=$(printf '%s\n' "$syms" | grep -vE "$3" || true)
        [ "$1" != sys ] || s=$(printf '%s\ndyld_stub_binder\n' "$s")
        [ -n "$s" ] || return 0
        printf -- '--- !tapi-tbd\ntbd-version: 4\ntargets: [ %s-ios ]\ninstall-name: %s\nexports:\n  - targets: [ %s-ios ]\n    symbols: [ %s ]\n...\n' \
            "$arch" "$2" "$arch" "$(printf '%s\n' "$s" | grep . | paste -sd, -)" > "$T/s/$1.tbd"; LIBS+=("$T/s/$1.tbd")
    }
    local F=/System/Library/Frameworks P=/System/Library/PrivateFrameworks
    lib surf $P/IOSurface.framework/IOSurface '^_IOSurface'; lib iokit $F/IOKit.framework/Versions/A/IOKit '^_k?IO'
    lib sbs $P/SpringBoardServices.framework/SpringBoardServices '^_SBS'; lib mg /usr/lib/libMobileGestalt.dylib '^_MG'
    lib cf $F/CoreFoundation.framework/CoreFoundation '^(_k?CF|___CF)'; lib sys /usr/lib/libSystem.B.dylib .
}
cc32() { xcrun clang -target armv7s-apple-ios6.0 -marm -fno-stack-protector -D_FORTIFY_SOURCE=0 -Wno-everything "$@"; }
dest() { mkdir -p "$(dirname "$ROOT/$1")"; }
exe32() { # source, place in the system, entitlements or -, compiler flags
    local src=$1 rel=$2 ent=$3; shift 3; dest "$rel"
    cc32 -Os -fno-builtin "$@" -c "$src" -o "$T/o.o"; stubs armv7s "$T/o.o"
    xcrun ld -arch armv7s -platform_version ios 6.0 6.0 -bind_at_load -e _main -o "$ROOT/$rel" "$T/o.o" "${LIBS[@]}" "$RT"
    if [ "$ent" = - ]; then codesign -f -s - "$ROOT/$rel"; else codesign -f -s - -i "com.skeuse.$(basename "$rel" | sed 's/^skeuse[_-]//')" --entitlements "$ent" "$ROOT/$rel"; fi
}
dylib32() { # source, place, linker flags or "", compiler flags
    local src=$1 rel=$2 lf=$3; shift 3; dest "$rel"
    cc32 -isysroot "$SDK" "$@" -c "$src" -o "$T/o.o"; stubs armv7s "$T/o.o"
    # shellcheck disable=SC2086
    xcrun ld -arch armv7s -dylib -platform_version ios 6.0 6.0 -not_for_dyld_shared_cache -bind_at_load -install_name "/$rel" $lf \
        -o "$ROOT/$rel" "$T/o.o" "${LIBS[@]}" "$RT"
    codesign -f -s - "$ROOT/$rel"
}
objc32() { # place, frameworks, sources: Objective-C, symbols looked up when it loads (the SDK has no 32-bit libraries)
    local rel=$1 fw=$2 objs=() L=() l x n=0 src; shift 2; dest "$rel"
    for src in "$@"; do n=$((n + 1)); xcrun clang -target armv7s-apple-ios6.0 -isysroot "$SDK" -O2 -fno-objc-arc -fno-stack-protector -Wno-everything -c "$src" -o "$T/m$n.o"; objs+=("$T/m$n.o"); done
    for l in /usr/lib/libSystem.B.dylib /usr/lib/libobjc.A.dylib $(for f in $fw; do case $f in (Preferences) echo /System/Library/PrivateFrameworks/$f.framework/$f;; (*) echo /System/Library/Frameworks/$f.framework/$f;; esac; done); do
        x=x; [ "$l" != /usr/lib/libSystem.B.dylib ] || x=dyld_stub_binder; n=$((n + 1)); L+=("$T/m$n.tbd")
        printf -- '--- !tapi-tbd\ntbd-version: 4\ntargets: [ armv7s-ios ]\ninstall-name: %s\nexports:\n  - targets: [ armv7s-ios ]\n    symbols: [ %s ]\n...\n' "$l" $x > "$T/m$n.tbd"
    done
    xcrun ld -arch armv7s -dylib -platform_version ios 6.0 6.0 -not_for_dyld_shared_cache -undefined dynamic_lookup -install_name "/$rel" \
        -o "$ROOT/$rel" "${objs[@]}" "${L[@]}" "$RT" 2>&1 | grep -v "deprecated on iOS" || true
    codesign -f -s - "$ROOT/$rel"
}
exe64() { # source, place, compiler flags: arm64 program started through /usr/lib/dyld64
    dest "$2"; xcrun clang -target arm64-apple-ios10.0 -isysroot "$SDK" -O2 -fno-stack-protector -D_FORTIFY_SOURCE=0 -Wno-everything "${@:3}" -c "$1" -o "$T/o.o"
    stubs arm64 "$T/o.o"
    xcrun ld -arch arm64 -platform_version ios 10.0 10.0 -bind_at_load -e _main -o "$ROOT/$2" "$T/o.o" "${LIBS[@]}"
    perl -0777 -pi -e 's{/usr/lib/dyld\0\0\0}{/usr/lib/dyld64\0} or die "no room for the loader path"' "$ROOT/$2"; codesign -f -s - "$ROOT/$2"
}
put() { dest "$2"; cp "$1" "$ROOT/$2"; }
LD=System/Library/LaunchDaemons; TW=Library/MobileSubstrate/DynamicLibraries

echo "== system"
exe32 $D/boot/septool.c usr/libexec/septool $O/skeuse_seploader.ent.plist -I$O -O2 -fbuiltin
exe32 $O/skeuse_mtwatch.c usr/libexec/skeuse_mtwatch -
exe32 $O/skeuse_wifiloader.c usr/libexec/skeuse_wifiloader $O/skeuse_wifiloader.ent.plist   # the overlay's own does not know the A7 driver
dylib32 $D/system/skeuse_noprotect.c usr/lib/libSkeuseNoProtect.dylib "" -O2
dylib32 $D/system/skeuse_installdhook.c usr/lib/skeuse_installdhook.dylib "" -Os
dylib32 $D/system/skeuse_lockbot.c usr/lib/skeuse_lockbot.dylib "" -Os
dylib32 $D/system/SkeuseLockSound.c $TW/SkeuseLockSound.dylib "" -Os
put $D/system/SkeuseLockSound.plist $TW/SkeuseLockSound.plist
dylib32 $D/system/SkeuseNewApps.c $TW/SkeuseNewApps.dylib "" -Os
put $D/system/SkeuseNewApps.plist $TW/SkeuseNewApps.plist
echo "== motion, sound, graphics, camera, video"
exe32 $D/motion/skeuse_oscarloader.c usr/libexec/skeuse_oscarloader -
dylib32 $D/audio/skeuse_callaudio.c usr/lib/skeuse_callaudio.dylib "" -Os -mthumb
dylib32 $D/gpu/libSkeuSEGLC.c usr/lib/libSkeuSEGLC.dylib "-compatibility_version 1.0 -current_version 1.0" -Os -fno-builtin
exe64 $D/gpu/skeuse_glcd.c usr/libexec/skeuse_glcd -Os -fstack-protector; put $D/gpu/skeuse_gpu usr/libexec/skeuse_gpu
dylib32 $D/camera/camfix6.c usr/lib/skeuse_camfix6.dylib "" -O2
dylib32 $O/h6isp_mediacapture.c System/Library/MediaCapture/H6ISP.mediacapture "-exported_symbol _H6ISPCaptureDeviceCreate" -O2 -DSKEUSE_5S
exe64 $O/gpu_games_camera_vtd.c usr/libexec/gpu_games_camera_vtd
dylib32 $O/gpu_games_camera_h264h2_enc.c System/Library/VideoEncoders/H264H2.videoencoder "-exported_symbol _H264H2EncoderRegister" -O2
dylib32 $O/h264hw_videodecoder.c System/Library/VideoDecoders/H264H2.videodecoder "" -O2
echo "== maps"
objc32 usr/lib/skeuse_mapsig.dylib "CoreFoundation Foundation" $D/maps/skeuse_mapsig.m
echo "== Touch ID (the iOS 6 side; Theos is not needed)"
I=touchid/ios6; FW="UIKit Foundation CoreFoundation AudioToolbox Security CoreGraphics QuartzCore"
objc32 $TW/SkeuseTouchIDSB.dylib "$FW" $I/springboard/SkeuseTouchIDSB.m $I/common/SKTouchIDClient.m $I/common/SKPasscodeStore.m
objc32 $TW/SkeuseTouchIDPasscode.dylib "$FW Preferences" $I/common/SKPasscodeStore.m $I/prefs/SKPasscodeHook.m $I/prefs/SKTouchIDListController.m \
    $I/prefs/SKEnrollController.m $I/prefs/SKFingerprintView.m $I/common/SKTouchIDClient.m
put $I/springboard/SkeuseTouchIDSB.plist $TW/SkeuseTouchIDSB.plist; put $I/prefs/SkeuseTouchIDPasscode.plist $TW/SkeuseTouchIDPasscode.plist
put $D/system/skeuse_touchid_start usr/libexec/skeuse_touchid_start
echo "== cellular"
exe32 $O/skeuse_xpc6launch.c usr/libexec/skeuse_cc_launch - -I$O; exe32 $O/skeuse_ccwait.c usr/libexec/skeuse_ccwait - -I$O
exe32 $D/cellular/skeuse_simstatus.c usr/libexec/skeuse_simstatus $D/cellular/spi.plist
exe32 $D/cellular/skeuse_ctticket.c usr/libexec/skeuse_ctticket $D/cellular/spi.plist
dylib32 $D/cellular/SkeuseSIMPrompt.c $TW/SkeuseSIMPrompt.dylib "" -Os -fno-builtin; put $D/cellular/SkeuseSIMPrompt.plist $TW/SkeuseSIMPrompt.plist
sh $O/commcenter/build.sh
for n in SkeuseCTShared SkeuseCTSignal SkeuseCTSMS; do put $O/out/commcenter/$n.dylib $TW/$n.dylib; put $O/out/commcenter/$n.plist $TW/$n.plist; done
put $O/out/commcenter/skeuse_data usr/libexec/skeuse_data; put $O/commcenter/com.skeuse.data.plist $LD/com.skeuse.data.plist
put $O/skeuse_ccstart.sh usr/libexec/skeuse_ccstart.sh; put $O/skeuse_ccstart.plist usr/libexec/skeuse_ccstart.plist
put $O/commcenter/service.plist usr/libexec/skeuse_cc_service.plist
put $D/cellular/skeuse-phone usr/libexec/skeuse-phone; put $D/cellular/skeuse_simready.sh usr/libexec/skeuse_simready.sh
xcrun clang -target arm64-apple-ios10.0 -isysroot "$SDK" -O2 -fno-stack-protector -Wno-everything -c $O/cc10_shim.c -o "$T/m.o"
own=$(printf '%s\n' _SecKeyRawVerify __ZN19CBSignUtilityLogger14setLogFunctionEPFvPKcE __ZNK8CallInfo14getLegacyFlagsEv); stubs arm64 "$T/m.o" "$own"
u=(); for s in $own; do u+=(-U "$s"); done; n=usr/lib/libSkeuSECC10Shim.dylib
xcrun ld -arch arm64 -platform_version ios 10.0 10.0 -dylib -not_for_dyld_shared_cache -no_warn_inits -install_name /$n -compatibility_version 1.0.0 \
    -current_version 1.0.0 -bind_at_load "${u[@]}" -o "$ROOT/$n" "$T/m.o" "${LIBS[@]}"; codesign -f -s - "$ROOT/$n"
for p in $D/gpu/com.skeuse.*.plist $D/motion/com.skeuse.*.plist $D/video/com.skeuse.*.plist $D/cellular/com.skeuse.*.plist $D/system/com.skeuse.*.plist; do put "$p" $LD/$(basename "$p"); done
find "$ROOT" -type f | while read -r f; do ! file -b "$f" | grep -q Mach-O || codesign -v "$f" || { echo "bad signature: $f"; exit 1; }; done
echo "built $(find "$ROOT" -type f | wc -l | tr -d ' ') files in deploy/iphone5s/root"

[ -n "$IOS10" ] || { echo "no iOS 10 root given: Apple's programs were not converted"; exit 0; }
HERE=$PWD; A=$OUT/apple; rm -rf "$A"; mkdir -p "$A/usr/libexec" "$A/usr/share/skeuse"
echo "== Apple: graphics driver"
G=$T/gpu; SL=System/Library; H=$G/deploy/se_hardware/$SL
mkdir -p "$G/work" "$H/Extensions/AGXGLDriver.bundle" "$H/Frameworks/Metal.framework" "$H"/PrivateFrameworks/{GPUSupport,AGXCompilerConnection,IOAccelerat10,GPUCompiler}.framework
ln -s "$IOS10" "$G/work/mnt_ios10"
F=("$H/Extensions/AGXGLDriver.bundle/AGXGLDriver" "$H/PrivateFrameworks/GPUSupport.framework/libGPUSupportMercur1.dylib" "$H/PrivateFrameworks/AGXCompilerConnection.framework/AGXCompilerConnection")
( cd "$G"; B=$HERE/iphone5s/gpu/rebuild
  python3 "$B/extract_gles10.py"; python3 "$B/link_se_gpu_compat.py" "${F[@]}"; python3 "$B/rebuild_gpu_dyld_info.py"; python3 "$HERE/compact_gpu_dylib.py" "${F[@]}"
  for f in "${F[@]}"; do codesign --remove-signature "$f"; done
  python3 "$B/cpfix.py" "${F[@]}"; python3 "$B/strlast.py" "${F[@]}" ) > "$T/gpu.log" 2>&1 || { tail -20 "$T/gpu.log"; exit 1; }
for f in "${F[@]}"; do codesign -f -s - "$f"; r=${f#"$G/deploy/se_hardware/"}; mkdir -p "$A/$(dirname "$r")"; cp "$f" "$A/$r"; done
for r in $SL/Extensions/AGXGLDriver.bundle/Info.plist $SL/PrivateFrameworks/AGXCompilerConnection.framework/Info.plist; do cp "$IOS10/$r" "$A/$r"; done
echo "== Apple: Touch ID service and phone service helpers"
IOS10=$IOS10 THEOS= bash touchid/build_touchid.sh > "$T/tid.log" 2>&1 || { tail -20 "$T/tid.log"; exit 1; }
cp touchid/out/{skeuse_biometrickitd10,skeuse_touchidd} "$A/usr/libexec/"; mkdir -p "$A/usr/bin"; cp touchid/out/tidctl "$A/usr/bin/"; cp touchid/out/touchid_ridges.txt "$A/usr/share/skeuse/"
K=$SL/Extensions/AppleBiometricSensor.kext/PlugIns; mkdir -p "$A/$K"; cp -R touchid/out/AppleMesaLib.plugin "$A/$K/"
CT=$SL/Frameworks/CoreTelephony.framework/Support
for p in $SL/Frameworks/SystemConfiguration.framework/SCHelper:schelper10:com.apple.schelper $CT/CommCenterMobileHelper:mobilehelper10:com.apple.commcentermobilehelper \
         $CT/CommCenterRootHelper:roothelper10:com.apple.commcenterroothelper; do
    IFS=: read -r src name id <<< "$p"; o=$A/usr/libexec/skeuse_$name; cp "$IOS10/$src" "$o"; chmod 755 "$o"
    codesign -d --entitlements - --xml "$IOS10/$src" > "$T/e" 2>/dev/null || true
    python3 -I ondevice/macho64_relink.py "$o"
    if [ -s "$T/e" ]; then codesign -f -s - -i $id --entitlements "$T/e" "$o"; else codesign -f -s - -i $id "$o"; fi
done
echo "converted $(find "$A" -type f | wc -l | tr -d ' ') files in deploy/iphone5s/apple (Apple's: do not share)"
