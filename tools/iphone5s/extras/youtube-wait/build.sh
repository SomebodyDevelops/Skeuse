#!/bin/bash
# build.sh out src : armv7s for iOS 6; symbols are looked up at run time
set -e; T=$(mktemp -d); O=$1; S=$2
xcrun clang -target armv7s-apple-ios6.0 -isysroot "$(xcrun --sdk iphoneos --show-sdk-path)" -O2 -fno-stack-protector -Wno-everything -c "$S" -o $T/o.o
L=; i=0; for l in /usr/lib/libSystem.B.dylib /usr/lib/libobjc.A.dylib /System/Library/Frameworks/{Foundation.framework/Foundation,CoreFoundation.framework/CoreFoundation,CoreVideo.framework/CoreVideo,CoreMedia.framework/CoreMedia}; do i=$((i+1)); x=; [ $i = 1 ] && x=dyld_stub_binder
printf -- "--- !tapi-tbd-v3\narchs: [ armv7s ]\nplatform: ios\ninstall-name: '%s'\ncurrent-version: 1\ncompatibility-version: 1\nexports:\n  - archs: [ armv7s ]\n    symbols: [ %s ]\n...\n" $l "$x" > $T/$i.tbd; L="$L $T/$i.tbd"; done
xcrun ld -arch armv7s -platform_version ios 6.0 6.0 -not_for_dyld_shared_cache -undefined dynamic_lookup -dylib -install_name /usr/lib/YouTubeWait.dylib -o "$O" $T/o.o $L "$(xcrun clang -print-resource-dir)/lib/darwin/libclang_rt.ios.a" 2>&1 | grep -v warning || true
rm -r $T; codesign -f -s - "$O" 2>/dev/null; file "$O"
