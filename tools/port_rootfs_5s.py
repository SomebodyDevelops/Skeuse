#!/usr/bin/env python3
# Skeuse - iOS 6.1.4 on iPhone 5s (A7).
# Copyright (C) 2026  KiwiOnGit
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""iPhone 5s (N51AP, iPhone6,1) hardware step for a staged Skeuse rootfs. EXPERIMENTAL: used on one phone.

  tools/port_rootfs_5s.py --stage DIR --ios10 DIR --owners owners.json [--built deploy/iphone5s [--cellular]]

Run after `overlay.py apply`. --ios10 is the 5s's own iOS 10.2.1 system (058-67191-028.dmg of
iPhone_4.0_64bit_10.2.1_14D27_Restore.ipsw). What differs from the SE:

  1. MobileGestalt / SpringBoard capabilities N51AP, N51DEV, iPhone6,1 = N69AP.plist (itself the iPhone 5's).
     The panel is 640x1136 like the iPhone 5's, so none of the 6s display work is needed.
  2. MediaToolbox.framework and Library/Audio/Tunings: N51 -> N69.
  3. Multitouch: N51.mtprops, with DisablePowerForUILock=true.
  4. Wi-Fi: BCM43342 (usr/share/firmware/wifi/43342a0).
  5. Board prefix N69 -> N51 in CoreLocation, CoreMotion, locationd, VirtualAudio.
  6. Bluetooth: BCM43342A1 "Chardonnay" HCDs from the 5s's BlueTool, scripts for product-id dcd1fcb1...
  7. Software compositing. A7 has no GL-on-Metal: iOS 10 drives it with AGXGLDriver, and the overlay's
     AGXMetalA9/AppleMetalGLRenderer are for the A9. skeuse_mtlcd (its shader compiler) is parked as well.
  8. AOP: the A7 has none (its motion coprocessor is Oscar, on uart2): skeuse_aoploader is parked.
  9. The SE's sepOS must not stay in the image; the restore writes the phone's own sep-firmware.img4.

With --built (made by `tools/build_iphone5s.sh <iOS 10 root>`), also:

 10. 32-bit cache: 4 KB pages, and dispatch workers that free their whole stack (iphone5s/worker-stacks.md).
 11. 64-bit cache: the 5s's own, with the libxpc patches of patch_dsc64_xpc6.py.
 12. GPU drawing, camera, H.264 in hardware, motion, Touch ID, Maps, Safari, call sound, lock sound, app installs.
 13. FairPlay and activation: fairplayd.N41 may run on iPhone6,1, lockdownd gets its entitlements back.
 14. The home screen comes back after a respring (launchd job and sbreload).
 --cellular adds iOS 10's phone service and signs the iOS 6 programs that use it. It stays off until
 `/usr/libexec/skeuse-phone on`. It needs the modem firmware signed for that one phone: flash_skeuse_5s.sh saves it before it erases.

Every step checks what it finds before it changes anything, and may be repeated.
"""
import argparse
import hashlib
import json
import os
import plistlib
import shutil
import stat
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import port_rootfs_6s as P6

N51 = b"N51\0"
CAPS = ("N51AP.plist", "N51DEV.plist", "iPhone6,1.plist")
MTPROPS = "usr/share/firmware/multitouch/N51.mtprops"
WIFI = "usr/share/firmware/wifi/43342a0"
LD = "System/Library/LaunchDaemons"
PARK = ".skeuse_backup/n51_disabled"
BT_ID = "dcd1fcb1ee141995ffe4c593b7fdce9a30b5ab01"   # /product/product-id in DeviceTree.n51ap
BT_HCDS = [("BCM43342A1_14.3.1090.2393_Chardonnay_OS_MUR_20161108.hcd", 0xF082A, 68645, "55afbd4d5e42525b"),
           ("BCM43342A1_14.3.1090.2394_Chardonnay_OS_TDK_20161108.hcd", 0x101450, 68642, "3124cbd3d66d4918"),
           ("BCM43342A1_14.3.1090.2395_Chardonnay_OS_USI_20161108.hcd", 0x112073, 68642, "093f3ad67b1c2dc7")]

HERE = os.path.dirname(os.path.abspath(__file__))
DSC64 = "System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64"
DSC32_SIZE = 244601807
# The overlay gives 32-bit programs 16 KB pages, for the A9. The A7's kernel gives them 4 KB pages, as iOS 6 did.
PAGES = [(0x51B4224, "0109a0e31eff2fe1", "04c09fe50cc08fe0"), (0x2DB5176, "43f6ff7a", "40f6ff7a"),
         (0x2DB518C, "6ff30d02", "6ff30b02"), (0x2DB5194, "6ff30d06", "6ff30b06")]
# iOS 10's kernel puts a worker's pthread_t 0x3000 above its 0x80000 stack. _pthread_wqthread: mov.w r3, #0x80000 -> #0x83000
WORKERS = [(0x92AE6DC, "4ff40023", "4ff40323")]
# The released Safari helper, built before webkit10_webd2.c knew the 5s: colour table address (twice) and the idle run loop.
WEBD2 = "usr/libexec/skeuse_webd2"
WEBD2_SITES = [(0x5AD0, "08c59952e883a472", "08c58d52a884a472"), (0x6010, "08c59952e883a472", "08c58d52a884a472"),
               (0xCD30, "9a9999999999a93f", "000000000000f03f")]
COMPAT, NOPROTECT = "/usr/lib/libSkeuSECompat.dylib", "/usr/lib/libSkeuseNoProtect.dylib"
INSERT = {"com.apple.mobile.installd": [NOPROTECT, "/usr/lib/skeuse_installdhook.dylib", COMPAT],
          "com.apple.geod": [COMPAT, NOPROTECT, "/usr/lib/skeuse_mapsig.dylib"],
          "com.apple.mobile.lockbot": [COMPAT, NOPROTECT, "/usr/lib/skeuse_lockbot.dylib"],
          "com.apple.mediaserverd": [COMPAT, "/usr/lib/skeuse_camfix6.dylib", "/usr/lib/skeuse_callaudio.dylib"]}
OSCAR = "usr/standalone/firmware/oscar"
COLORS = "System/Library/ColorSync/Profiles"
CARRIERS = "System/Library/Carrier Bundles/iPhone"
# Files of the iPhone SE's own iOS 10 in the overlay that no 5s part uses: Wi-Fi, NFC, A9 graphics, camera, motion chip.
SE_ONLY = ("usr/share/firmware/wifi/C-43452__s-A2", "usr/share/firmware/wifi/C-43452__s-A3", "usr/libexec/skeuse_nfcd10",
           "System/Library/LaunchDaemons/com.skeuse.nfcd10.plist",
           "System/Library/Extensions/AGXMetalA9.bundle", "System/Library/Extensions/AppleMetalGLRenderer.bundle",
           "usr/share/firmware/multitouch/N69.mtprops", "usr/share/firmware/multitouch/N69.mtprops.r27bak",
           "usr/standalone/firmware/aopfw.bundle", "System/Library/MediaCapture/H6ISP/adc-poseidon.bin",
           *(f"System/Library/MediaCapture/H6ISP/IMX247_setfile_{n}XX.bin" for n in ("9611_01", "9611_03", "9612_01", "9613_01", "9613_03")))
# iOS 6's "Erase All Content" has a disk name built in that is another partition here: it would leave the phone unable to start.
ERASER = ("usr/libexec/mobile_obliterator", f"{LD}/com.apple.mobile.obliteration.plist")
FINE = "com.apple.CommCenter.fine-grained"
# iOS 6 programs that talk to iOS 10's CommCenter. notify-all: they ask for all events, call sound depends on it.
CLIENTS = {"System/Library/CoreServices/SpringBoard.app/SpringBoard": 2, "Applications/Preferences.app/Preferences": 2,
           "Applications/MobileSMS.app/MobileSMS": 2, "Applications/MobilePhone.app/MobilePhone": 2, "usr/sbin/mediaserverd": 2,
           "System/Library/PrivateFrameworks/IMCore.framework/imagent.app/imagent": 2, "Applications/MobileMail.app/MobileMail": 1,
           "System/Library/PrivateFrameworks/ApplePushService.framework/apsd": 1, "usr/libexec/locationd": 1, "usr/libexec/networkd": 1,
           "System/Library/PrivateFrameworks/AssistantServices.framework/assistantd": 1, "usr/libexec/UserEventAgent": 1}
# files of build_iphone5s.sh that belong to the phone service
CELL = ("SkeuseCT", "SkeuseSIMPrompt", "skeuse_cc", "skeuse_ct", "skeuse_sim", "skeuse_data", "skeuse-phone", "com.skeuse.data.", "com.skeuse.simready.", "com.skeuse.ticket.",
        "libSkeuSECC10Shim", "helper10")


def blob(path, want):
    """One part of a program's signature, or None. ldid -h crashes on Apple's older signatures, and codesign shows no entitlements
    for a file signed by ldid ("invalid entitlements blob"), so it is read here."""
    with open(path, "rb") as f:
        d = f.read()
    magic = d[:4]
    if magic not in (b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe"):
        sys.exit(f"{path}: not a program for one processor type")
    off = 32 if magic[0] == 0xCF else 28
    for _ in range(struct.unpack_from("<I", d, 16)[0]):
        cmd, size = struct.unpack_from("<II", d, off)
        if cmd == 0x1D:   # LC_CODE_SIGNATURE
            sig = struct.unpack_from("<I", d, off + 8)[0]
            if struct.unpack_from(">I", d, sig)[0] != 0xFADE0CC0:
                sys.exit(f"{path}: unknown signature format")
            for i in range(struct.unpack_from(">I", d, sig + 8)[0]):
                kind, at = struct.unpack_from(">II", d, sig + 12 + 8 * i)
                if kind == want:
                    m, n = struct.unpack_from(">II", d, sig + at)
                    if m != {0: 0xFADE0C02, 5: 0xFADE7171}[want]:
                        sys.exit(f"{path}: unknown signature part {m:#x}")
                    return d[sig + at:sig + at + n]
        off += size
    return None


def entitlements(path):
    text = (blob(path, 5) or b"")[8:].rstrip(b"\0")
    return plistlib.loads(text) if text.strip() else {}


def identifier_of(path):
    b = blob(path, 0)
    if not b:
        sys.exit(f"{path}: not signed, its identifier is unknown")
    at = struct.unpack_from(">I", b, 20)[0]
    return b[at:b.index(b"\0", at)].decode()


def sign(path, ent, identifier=None):
    """Ad-hoc signature with exactly these entitlements; the identifier is kept unless given. Without codesign (Linux) uses ldid."""
    st = os.stat(path)
    ldid = None if shutil.which("codesign") else os.environ.get("LDID") or shutil.which("ldid")
    if ldid is None and not shutil.which("codesign"):
        sys.exit("no codesign and no ldid: set LDID=/path/to/ldid")
    identifier = identifier or identifier_of(path)
    with tempfile.TemporaryDirectory() as td:
        tmp, e = os.path.join(td, os.path.basename(path)), os.path.join(td, "ent.plist")
        shutil.copyfile(path, tmp)
        cmd = ["codesign", "-f", "-s", "-", "--identifier", identifier]
        if ent:
            with open(e, "wb") as f:
                plistlib.dump(ent, f, sort_keys=False)
            cmd += ["--entitlements", e]
        if ldid:
            cmd = [ldid, "-S" + e if ent else "-S", "-I" + identifier]
        subprocess.run(cmd + [tmp], check=True, capture_output=True)
        if entitlements(tmp) != ent:
            sys.exit(f"{path}: entitlements changed while signing")
        shutil.copyfile(tmp, path)
    os.chmod(path, st.st_mode)


class Port5s(P6.Port):
    def park(self, rel):
        if os.path.lexists(self.s(f"{PARK}/{os.path.basename(rel)}")) and not os.path.lexists(self.s(rel)):
            return   # done before
        if not os.path.lexists(self.s(rel)):
            self.warn(f"{rel} missing, nothing to park")
            return
        self.mkdirs(PARK)
        dst = f"{PARK}/{os.path.basename(rel)}"
        os.replace(self.s(rel), self.s(dst))
        self.owners[dst] = self.owners.pop(rel, [0, 0, 0o644, stat.S_IFREG])
        self.say(f"parked {rel}")

    def write_plist(self, rel, d):
        mode = stat.S_IMODE(os.stat(self.s(rel)).st_mode)
        with open(self.s(rel), "wb") as f:
            plistlib.dump(d, f, fmt=plistlib.FMT_BINARY)
        os.chmod(self.s(rel), mode)

    def capabilities(self):
        src = self.s(f"{P6.SB}/N69AP.plist")
        plistlib.load(open(src, "rb"))
        for n in CAPS:
            self.copy(src, f"{P6.SB}/{n}")
        self.say("capabilities: " + ", ".join(CAPS))

    def aliases(self):
        for base in (P6.MT, P6.TUN):
            if not os.path.isdir(self.s(f"{base}/N69")):
                sys.exit(f"missing {base}/N69: run this on a staged Skeuse rootfs")
            self.link(f"{base}/N51", "N69")
        self.say("aliases: N51 -> N69")

    def multitouch(self):
        d = plistlib.load(open(os.path.join(self.ios10, MTPROPS), "rb"))
        ctl = [v for v in d.values() if isinstance(v, dict)]
        if not ctl:
            sys.exit(f"{MTPROPS}: no touch controller entries")
        for v in ctl:
            v["DisablePowerForUILock"] = True
        self.mkdirs(os.path.dirname(MTPROPS))
        with open(self.s(MTPROPS), "wb") as f:
            plistlib.dump(d, f, fmt=plistlib.FMT_XML)
        os.chmod(self.s(MTPROPS), 0o644)
        self.own(MTPROPS, 0o644, stat.S_IFREG)
        self.say(f"multitouch: {', '.join(k for k, v in d.items() if isinstance(v, dict))}")

    def wifi(self):
        self.mkdirs(WIFI)
        self.own(WIFI, 0o755, stat.S_IFDIR)
        names = sorted(os.listdir(os.path.join(self.ios10, WIFI)))
        if "chardonnay.trx" not in names:
            sys.exit(f"{WIFI}/chardonnay.trx missing in --ios10")
        for n in names:
            self.copy(os.path.join(self.ios10, WIFI, n), f"{WIFI}/{n}")
        self.say(f"wifi: {len(names)} files")

    def board_names(self):
        for rel in dict.fromkeys(r for r, _, _ in P6.BOARD_SITES):
            sites = [(o, d) for r, o, d in P6.BOARD_SITES if r == rel]
            with open(self.s(rel), "r+b") as f:
                for off, desc in sites:
                    f.seek(off)
                    cur = f.read(4)
                    if cur not in (P6.N69, N51):
                        sys.exit(f"{desc}: unexpected bytes {cur.hex()} at 0x{off:x}")
                    f.seek(off)
                    f.write(N51)
            if rel != P6.DSC:
                sign(self.s(rel), entitlements(self.s(rel)), "com.apple." + os.path.basename(rel))
            self.say(f"board name: {rel} -> N51 ({len(sites)})")

    def bluetooth(self):
        data = open(os.path.join(self.ios10, P6.BLUETOOL), "rb").read()
        self.mkdirs(P6.BT_DIR)
        for name, off, size, sha in BT_HCDS:
            blob = data[off:off + size]
            if hashlib.sha256(blob).hexdigest()[:16] != sha:
                sys.exit(f"bluetooth: {name} is not at 0x{off:x}")
            with open(self.s(f"{P6.BT_DIR}/{name}"), "wb") as f:
                f.write(blob)
            os.chmod(self.s(f"{P6.BT_DIR}/{name}"), 0o644)
            self.own(f"{P6.BT_DIR}/{name}", 0o644, stat.S_IFREG)
        for st, text in P6.BT_SCRIPTS.items():
            rel = f"{P6.BT_DIR}/{BT_ID}.{st}.script"
            with open(self.s(rel), "w") as f:
                f.write(text.replace(P6.BT_HCDS[0][0], BT_HCDS[0][0]))
            os.chmod(self.s(rel), 0o644)
            self.own(rel, 0o644, stat.S_IFREG)
        self.say("bluetooth: Chardonnay firmware + scripts")

    def software_rendering(self):
        rel = f"{LD}/com.apple.backboardd.plist"
        d = plistlib.load(open(self.s(rel), "rb"))
        env = d.setdefault("EnvironmentVariables", {})
        env.update({"CA_NO_ACCEL": "1", "CA_ENABLE_OGL": "0", "CI_NO_ACCEL": "1"})
        self.write_plist(rel, d)
        self.park(f"{LD}/com.skeuse.mtlcd.plist")
        self.say(f"backboardd: {env}")

    def sepos(self):
        rel = "usr/standalone/firmware/sep-firmware.img4"
        if os.path.lexists(self.s(rel)):
            self.park(rel)
        else:
            self.say("no sep-firmware.img4 in the stage (expected)")

    # ---- with --built ----

    def patch(self, rel, sites):
        """True if anything was written. Stops before writing when one place holds something else."""
        with open(self.s(rel), "r+b") as f:
            todo = []
            for off, old, new in sites:
                f.seek(off)
                cur = f.read(len(new) // 2).hex()
                if cur not in (old, new):
                    sys.exit(f"{rel} {off:#x}: unexpected bytes {cur}")
                if cur == old:
                    todo.append((off, new))
            for off, new in todo:
                f.seek(off)
                f.write(bytes.fromhex(new))
        return bool(todo)

    def caches(self):
        size = os.path.getsize(self.s(P6.DSC))
        if size != DSC32_SIZE:
            sys.exit(f"{P6.DSC}: unexpected size {size}")
        self.patch(P6.DSC, PAGES + WORKERS)
        self.say("32-bit cache: 4 KB pages, worker stacks freed completely")
        src, tool = os.path.join(self.ios10, DSC64), os.path.join(HERE, "patch_dsc64_xpc6.py")
        self.copy(src, DSC64)
        subprocess.run([sys.executable, "-I", tool, self.s(DSC64), "--apply"], check=True, stdout=subprocess.DEVNULL)
        out = subprocess.run([sys.executable, "-I", tool, self.s(DSC64), "--check"], check=True, capture_output=True, text=True).stdout
        if out.strip() != "patched":
            sys.exit(f"{DSC64}: {out.strip()}")
        self.say("64-bit cache: the 5s's own, libxpc patched")

    def programs(self, built, cellular):
        decoder = "System/Library/VideoDecoders/H264%s.videodecoder"
        if not os.path.exists(self.s(decoder % "SW")):   # ours falls back to Skeuse's software decoder
            self.copy(self.s(decoder % "H2"), decoder % "SW", 0o755)
        sb = "usr/bin/sbreload"
        if os.path.exists(self.s(sb)) and not os.path.exists(self.s(sb + ".orig")):
            self.copy(self.s(sb), sb + ".orig", 0o755)
        n = 0
        for part in ("root", "apple"):
            top = os.path.join(built, part)
            if not os.path.isdir(top):
                sys.exit(f"{top} missing: run tools/build_iphone5s.sh <iOS 10.2.1 root>")
            for d, _, files in sorted(os.walk(top)):
                for name in sorted(files):
                    if name.startswith(".") or (not cellular and any(c in name for c in CELL)):
                        continue
                    src = os.path.join(d, name)
                    rel = os.path.relpath(src, top)
                    self.mkdirs(os.path.dirname(rel))
                    with open(src, "rb") as f:
                        head = f.read(4)
                    code = head in (b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe") or head[:2] == b"#!"
                    self.copy(src, rel, 0o755 if code else 0o644)
                    n += 1
        self.copy(os.path.join(HERE, "iphone5s/system/sbreload"), sb, 0o755)
        rel = f"{LD}/com.skeuse.biometrickitd10.plist"
        self.copy(os.path.join(HERE, "touchid/daemon/com.skeuse.biometrickitd10.plist"), rel)
        self.mkdirs("private/var/skeuse/biometrickitd10")
        admin = [d for d in ("private/var/lib/dpkg", "Library/dpkg") if os.path.isdir(self.s(d))]
        if admin:   # same as dpkg-divert, so an update of the package keeps our sbreload
            rel, entry = f"{admin[0]}/diversions", "/usr/bin/sbreload\n/usr/bin/sbreload.orig\n:\n"
            old = open(self.s(rel)).read() if os.path.exists(self.s(rel)) else ""
            if entry not in old:
                with open(self.s(rel), "w") as f:
                    f.write(old + entry)
                os.chmod(self.s(rel), 0o644)
                self.own(rel, 0o644, stat.S_IFREG)
        else:
            self.warn("no dpkg database in the stage: an update of UIKit Tools would bring the old sbreload back")
        self.say(f"programs: {n} files" + ("" if cellular else ", without the phone service"))

    def apple_files(self):
        """Files copied unchanged from the phone's own iOS 10."""
        n = 0
        self.mkdirs(OSCAR)
        self.mkdirs(COLORS)
        for d in (OSCAR, COLORS):
            for name in sorted(os.listdir(os.path.join(self.ios10, d))):
                src = os.path.join(self.ios10, d, name)
                if os.path.isfile(src) and not (d == COLORS and os.path.exists(self.s(f"{d}/{name}"))):
                    self.copy(src, f"{d}/{name}")
                    n += 1
        cam = "System/Library/MediaCapture/H6ISP"
        self.mkdirs(cam)
        with tempfile.TemporaryDirectory() as td:
            subprocess.run([sys.executable, "-I", os.path.join(HERE, "iphone5s/camera/get_sensor_files.py"), self.ios10, td], check=True)
            for name in sorted(os.listdir(td)):
                self.copy(os.path.join(td, name), f"{cam}/{name}")
                n += 1
        self.say(f"from iOS 10: {n} files (motion firmware, colour profiles, camera settings)")

    def jobs(self):
        def edit(name, fn):
            rel = f"{LD}/{name}.plist"
            with open(self.s(rel), "rb") as f:
                d = plistlib.load(f)
            fn(d)
            self.write_plist(rel, d)
            return d
        for name, libs in INSERT.items():
            edit(name, lambda d: d.setdefault("EnvironmentVariables", {}).update(DYLD_INSERT_LIBRARIES=":".join(libs)))
        edit("com.apple.SpringBoard", lambda d: d.update(KeepAlive={"AfterInitialDemand": True}))

        def fairplay(d):
            machines = d["LimitLoadToHardware"]["machine"]
            if "iPhone6,1" not in machines:
                machines.append("iPhone6,1")
        edit("com.apple.fairplayd.N41", fairplay)

        def everywhere(d):   # the libraries every program gets
            old = [a for a in d["ProgramArguments"] if "setenv DYLD_INSERT_LIBRARIES" in a]
            if len(old) != 1:
                sys.exit("com.skeuse.substrate: unexpected program")
            if NOPROTECT not in old[0]:
                d["ProgramArguments"] = [a.replace(f"DYLD_INSERT_LIBRARIES {COMPAT}", f"DYLD_INSERT_LIBRARIES {COMPAT}:{NOPROTECT}")
                                         for a in d["ProgramArguments"]]
            if not any(NOPROTECT in a for a in d["ProgramArguments"]):
                sys.exit("com.skeuse.substrate: the library list was not found")
        edit("com.skeuse.substrate", everywhere)

        # GPU drawing. skeuse_gpu switches between these two copies.
        home = "private/var/root/gpu"
        self.mkdirs(home)
        self.copy(self.s(f"{LD}/com.apple.backboardd.plist"), f"{home}/bb.soft.plist")
        d = edit("com.apple.backboardd", lambda d: d["EnvironmentVariables"].update(CA_NO_ACCEL="0", CA_ENABLE_OGL="1", CA_ENABLE_TILING="0"))
        self.copy(self.s(f"{LD}/com.apple.backboardd.plist"), f"{home}/bb.gpu.plist")
        self.say(f"jobs edited; backboardd: {d['EnvironmentVariables']}")

    def signatures(self, cellular):
        with open(self.s(WEBD2), "rb") as f:
            data = f.read()
        known = all(data[o:o + len(n) // 2].hex() in (a, n) for o, a, n in WEBD2_SITES)
        if not known:
            self.warn(f"{WEBD2} is not the released build; it must be built from a webkit10_webd2.c that knows the 5s")
        elif self.patch(WEBD2, WEBD2_SITES):
            sign(self.s(WEBD2), entitlements(self.s(WEBD2)))
        with open(os.path.join(HERE, "iphone5s/system/lockdownd.entitlements.plist"), "rb") as f:
            sign(self.s("usr/libexec/lockdownd"), plistlib.load(f), "com.apple.lockdownd")
        self.say("signed: Safari helper, lockdownd")
        if not cellular:
            return
        for rel, level in CLIENTS.items():
            ent = entitlements(self.s(rel))
            have = ent.get(FINE, [])
            missing = [g for g in ("spi", "notify-all")[:level] if g not in have]
            if missing:
                ent[FINE] = have + missing
                sign(self.s(rel), ent)
        cc = "usr/libexec/skeuse_commcenter10"
        if not os.path.exists(self.s(cc)):
            sys.exit(f"{cc} missing: --cellular needs a stage with Skeuse's CommCenter (tools/ondevice/cc10_build.sh)")
        path = os.path.join(HERE, "iphone5s/cellular/commcenter10.ent")
        if os.path.getsize(path) >= 4000:
            sys.exit("commcenter10.ent: iOS 6 reads entitlements only up to 4 KB")
        with open(path, "rb") as f:
            sign(self.s(cc), plistlib.load(f), "com.apple.coretelephony")
        self.say(f"signed: CommCenter and {len(CLIENTS)} programs that use it")

    def phone(self):
        """The modem firmware is signed for one phone: flash_skeuse_5s.sh takes it from the phone itself. Until then the service stays off."""
        if os.path.lexists(self.s(f"{LD}/com.skeuse.commcenter10.plist")):
            sys.exit("com.skeuse.commcenter10.plist is in the stage: the phone service must be off in an image")
        self.mkdirs("usr/local/standalone/firmware")
        self.link("usr/local/standalone/firmware/Baseband", "/private/var/skeuse/Baseband")

    def remove(self, rel):
        """Take a file or folder out of the stage and out of the owners table."""
        p = self.s(rel)
        if os.path.isdir(p) and not os.path.islink(p):
            shutil.rmtree(p)
        elif os.path.lexists(p):
            os.remove(p)
        for k in [k for k in self.owners if k == rel or k.startswith(rel + "/")]:
            del self.owners[k]

    def leftovers(self):
        for rel in SE_ONLY:
            self.remove(rel)
        for rel in ERASER:
            self.park(rel)
        self.say(f"removed {len(SE_ONLY)} iPhone SE items; erasing from Settings disabled")

    def carriers(self):
        """The 5s's carrier settings instead of the SE's."""
        for d, dirs, files in os.walk(self.s(CARRIERS), topdown=False):
            for name in files + dirs:
                p = os.path.join(d, name)
                os.rmdir(p) if os.path.isdir(p) and not os.path.islink(p) else os.remove(p)
                self.owners.pop(os.path.relpath(p, self.s(".")), None)
        n, top = 0, os.path.join(self.ios10, CARRIERS)
        for d, dirs, files in os.walk(top):
            for name in dirs + files:
                src = os.path.join(d, name)
                rel = f"{CARRIERS}/{os.path.relpath(src, top)}"
                if os.path.islink(src):
                    self.link(rel, os.readlink(src))
                elif os.path.isdir(src):
                    self.mkdirs(rel)
                else:
                    self.copy(src, rel)
                    n += 1
        self.say(f"carrier settings: {n} files")

    def finish(self, built, cellular):
        self.caches()
        self.programs(built, cellular)
        self.apple_files()
        self.jobs()
        self.signatures(cellular)
        self.carriers()
        self.leftovers()
        if cellular:
            self.phone()

    def run(self, built=None, cellular=False):
        self.capabilities()
        self.aliases()
        self.multitouch()
        self.wifi()
        self.board_names()
        self.bluetooth()
        self.software_rendering()
        self.park(f"{LD}/com.skeuse.aoploader.plist")
        self.sepos()
        if built:
            self.finish(built, cellular)
        with open(self.owners_path + ".tmp", "w") as f:
            json.dump(self.owners, f)
        os.replace(self.owners_path + ".tmp", self.owners_path)
        print(f"iPhone 5s rootfs step done, {len(self.warnings)} warning(s)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stage", required=True)
    ap.add_argument("--ios10", required=True)
    ap.add_argument("--owners", required=True)
    ap.add_argument("--built", help="output of tools/build_iphone5s.sh (deploy/iphone5s)")
    ap.add_argument("--cellular", action="store_true", help="also install iOS 10's phone service (needs --built)")
    a = ap.parse_args()
    if a.cellular and not a.built:
        ap.error("--cellular needs --built")
    for d in (a.stage, a.ios10):
        if not os.path.isdir(os.path.join(d, "System")):
            sys.exit(f"{d}: not a root filesystem")
    Port5s(a.stage, a.ios10, a.owners, False).run(a.built, a.cellular)


if __name__ == "__main__":
    main()
