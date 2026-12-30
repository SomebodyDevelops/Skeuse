#!/usr/bin/env python3
# Skeuse - iOS 6.1.4 on iPhone 5s (A7).
# Copyright (C) 2026  KiwiOnGit
# SPDX-License-Identifier: GPL-2.0-or-later
"""The finished iPhone 5s system as differences against Apple's own firmware.

  overlay5s.py make  --root-tar R --data-tar D --ios6 DIR --ios10 DIR --out skeuse-5s-overlay.tar
  overlay5s.py build --overlay skeuse-5s-overlay.tar --ios6 ROOT.hfs --ios10 ROOT.dmg --out DIR [--pubkey FILE]

`make` (for a release) compares the images of build_flash_image.py with the extracted iOS 6.1.4 of the iPhone 5 and iOS 10.2.1 of the
iPhone 5s. A file equal to one of Apple's is only a reference, a changed one is a difference, and only Skeuse's own files are stored.
`build` (for an install) needs nothing but Python: it reads both of Apple's disk images directly, so nothing is unpacked or mounted, and
writes root.tar, data.tar and manifest.txt for flash_skeuse_5s.sh. Every file is checked against its SHA-1."""
import argparse, gzip, hashlib, io, json, lzma, os, struct, subprocess, sys, tarfile, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
DSC64 = "System/Library/Caches/com.apple.dyld/dyld_shared_cache_arm64"
DSC32 = "System/Library/Caches/com.apple.dyld/dyld_shared_cache_armv7s"
# Skeuse's 32-bit copies of iOS 10 libraries, under names of the same length
FROM32 = ("Metal", "GLEngin1", "IOAccelerat10", "IOAccelerator", "OpenGLES", "OpenGLE1", "libGLProgrammabilit1.dylib", "libGFXShar10.dylib", "libmetal_timestamp.dylib")
RIDGES = "System/Library/PrivateFrameworks/BiometricKitUI.framework/Bundles/TwoSteps.fpenroll/"
CAMERA = "System/Library/MediaCapture/H6ISP.mediacapture"
GZ = "System/Library/PrivateFrameworks/H6ISPServices.framework/adc-athena.bin.gz"
CT = "System/Library/Frameworks/CoreTelephony.framework/Support/"
KINDS = {tarfile.REGTYPE: "f", tarfile.DIRTYPE: "d", tarfile.SYMTYPE: "l", tarfile.LNKTYPE: "h"}
TYPES = {v: k for k, v in KINDS.items()}
sha1 = lambda b: hashlib.sha1(b).hexdigest()


# ---- differences: runs of changed bytes for files of the same size, else copies from the source plus new bytes, packed with lzma
def runs(src, dst):
    out, o, n = [], 0, len(dst)
    while o < n:
        if src[o:o + 4096] == dst[o:o + 4096]:
            o += 4096
            continue
        for i in range(o, min(o + 4096, n)):
            if src[i] != dst[i]:
                if out and i - out[-1][1] <= 12:
                    out[-1][1] = i + 1
                else:
                    out.append([i, i + 1])
        o += 4096
    return b"R" + lzma.compress(b"".join(struct.pack("<QI", a, b - a) + dst[a:b] for a, b in out))


def windows(src, dst):
    """The parts of a very large source that hold pieces of dst."""
    if len(src) < 1 << 25:
        return [(0, len(src))]
    found = set()
    for o in range(0, len(dst) - 32, max(4096, len(dst) // 60)):
        piece = dst[o:o + 32]
        if len(set(piece)) > 10:
            at = src.find(piece)
            if at >= 0:
                found.add(at >> 20)
    return [(max(0, (m - 1) << 20), min(len(src), (m + 2) << 20)) for m in sorted(found)]


def copies(src, dst):
    K, index = 16, {}
    for a, b in windows(src, dst):
        for o in range(a & ~3, b - K, 4):
            index.setdefault(src[o:o + K], o)
    ops, lit, p, n = [], 0, 0, len(dst)

    def literal(a, b):
        if b > a:
            ops.append(b"\1" + struct.pack("<I", b - a) + dst[a:b])
    while p < n:
        at = index.get(dst[p:p + K]) if p + K <= n else None
        if at is None:
            p += 4 - p % 4
            continue
        k = K
        while p + k < n and at + k < len(src) and src[at + k:at + k + 64] == dst[p + k:p + k + 64] and len(dst) - p - k >= 64:
            k += 64
        while p + k < n and at + k < len(src) and src[at + k] == dst[p + k]:
            k += 1
        literal(lit, p)
        ops.append(b"\0" + struct.pack("<QI", at, k))
        p += k
        lit = p
    literal(lit, n)
    return b"C" + lzma.compress(b"".join(ops))


def patched(src, blob):
    body, p = lzma.decompress(blob[1:]), 0
    if blob[:1] == b"R":
        out = bytearray(src)
        while p < len(body):
            o, n = struct.unpack_from("<QI", body, p)
            out[o:o + n] = body[p + 12:p + 12 + n]
            p += 12 + n
        return bytes(out)
    out = []
    while p < len(body):
        if body[p]:
            n = struct.unpack_from("<I", body, p + 1)[0]
            out.append(body[p + 5:p + 5 + n])
            p += 5 + n
        else:
            o, n = struct.unpack_from("<QI", body, p + 1)
            out.append(src[o:o + n])
            p += 13
    return b"".join(out)


def ridges(read):
    """The enrollment drawing as touchid/build_touchid.sh converts it."""
    tools = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "touchid", "tools")
    call = lambda *a: subprocess.run([sys.executable, "-I", *a], check=True, stdout=subprocess.PIPE).stdout
    with tempfile.TemporaryDirectory() as t:
        p = [os.path.join(t, n) for n in ("drawing.svg", "extended.svg", "raw")]
        for q in p[:2]:
            with open(q, "wb") as f:
                f.write(read(RIDGES + os.path.basename(q)))
        out = call(os.path.join(tools, "svg2ridges.py"), *p[:2])
        with open(p[2], "wb") as f:
            f.write(out)
        return call(os.path.join(tools, "ridges_for_bundle.py"), p[2])


# ---- make
def index(root):
    out = {}
    for d, _, names in os.walk(root):
        for n in names:
            p = os.path.join(d, n)
            if os.path.isfile(p) and not os.path.islink(p) and os.access(p, os.R_OK):
                with open(p, "rb") as f:
                    out.setdefault(sha1(f.read()), os.path.relpath(p, root))
    return out


def sources(n, base):
    """Apple files that a changed file may have come from, best first."""
    if base in ("AGXGLDriver", "AGXCompilerConnection", "libGPUSupportMercur1.dylib"):
        yield "ios10", DSC64
    if base in FROM32:
        yield "ios10", DSC32
    if base.endswith(".hcd"):
        yield "ios10", "usr/sbin/BlueTool"
    if base.startswith(("IMX164_", "OV9762_")):
        yield "ios10", CAMERA
    if base == "adc-athena.bin":
        yield "ios10z", GZ
    if base == "Weather":
        yield "ios6", "Applications/Weather.app/Weather"
    yield "ios6", n
    yield "ios10", n
    for board in ("N41", "N51"):
        yield "ios6", n.replace("/N69/", f"/{board}/")
        yield "ios10", n.replace("/N69/", f"/{board}/")
    for new, old in (("skeuse_biometrickitd10", "usr/libexec/biometrickitd"), ("skeuse_schelper10", "System/Library/Frameworks/SystemConfiguration.framework/SCHelper"),
                     ("skeuse_mobilehelper10", CT + "CommCenterMobileHelper"), ("skeuse_roothelper10", CT + "CommCenterRootHelper"),
                     ("skeuse_commcenter10", CT + "CommCenter"), ("skeuse_adid10", "usr/libexec/adid"), ("dyld64", "usr/lib/dyld"), ("skeuse_mghelper10", "usr/libexec/MobileGestaltHelper"),
                     ("skeuse_securityd10", "usr/libexec/securityd"), ("skeuse_cfprefsd10", "usr/sbin/cfprefsd"),
                     ("skeuse_mobileactivationd10", "usr/libexec/mobileactivationd"), ("skeuse_fairplayd10", "usr/sbin/fairplayd.H2")):
        if base == new:
            yield "ios10", old


def make(a):
    print("reading Apple's files ...", flush=True)
    root = {"ios6": a.ios6, "ios10": a.ios10, "ios10z": a.ios10}
    have = {"ios6": index(a.ios6), "ios10": index(a.ios10)}
    parts, blobs, count, whole = [], [], {}, []

    def load(kind, rel):
        with open(os.path.join(root[kind], rel), "rb") as f:
            b = f.read()
        return gzip.decompress(b) if kind == "ios10z" else b

    def store(b):
        blobs.append(b)
        return len(blobs) - 1
    for name, path in (("root", a.root_tar), ("data", a.data_tar)):
        entries = []
        with tarfile.open(path) as t:
            for m in t:
                e = {"n": m.name, "t": KINDS[m.type], "u": m.uid, "g": m.gid, "m": m.mode, "d": int(m.mtime)}
                entries.append(e)
                if m.linkname:
                    e["l"] = m.linkname
                if e["t"] != "f":
                    continue
                data = t.extractfile(m).read()
                h = e["h"] = sha1(data)
                rel = os.path.normpath(("" if name == "root" else "private/var/") + m.name)
                how = "empty"
                if not data:
                    pass
                elif h in have["ios6"]:
                    how, e["s"] = "ios6", ["ios6", have["ios6"][h]]
                elif h in have["ios10"]:
                    how, e["s"] = "ios10", ["ios10", have["ios10"][h]]
                elif rel.endswith("/touchid_ridges.txt"):   # Apple's fingerprint drawing, converted
                    how, e["s"] = "ridges", ["ridges", RIDGES]
                    if ridges(lambda p: load("ios10", p)) != data:
                        sys.exit(f"{rel}: not what touchid/tools makes")
                else:
                    best = None
                    for kind, src in sources(rel, os.path.basename(rel)):
                        if len(data) < 512 or not os.access(os.path.join(root[kind], src), os.R_OK) or not os.path.isfile(os.path.join(root[kind], src)):
                            continue
                        s = load(kind, src)
                        d = runs(s, data) if len(s) == len(data) else copies(s, data)
                        if len(d) < len(data) * 3 // 4 and (best is None or len(d) < len(best[1])):
                            if patched(s, d) != data:
                                sys.exit(f"{rel}: the difference does not work")
                            best = ([kind, src], d)
                            if len(d) < len(data) // 20:
                                break
                    if best:
                        how, e["s"], e["b"] = "changed", best[0], store(best[1])
                        print("  changed %9d -> %7d  %s <- %s" % (len(data), len(best[1]), rel, best[0][1]), flush=True)
                    else:
                        how, e["b"] = "whole", store(b"W" + lzma.compress(data))
                        whole.append((len(data), rel, h))
                count[how] = count.get(how, 0) + 1
        parts.append([name, entries])
    man = json.dumps({"format": 1, "device": "iPhone6,1", "ios6": "10B350", "ios10": "14D27", "parts": parts}, separators=(",", ":")).encode()
    with tarfile.open(a.out, "w", format=tarfile.GNU_FORMAT) as o:
        for n, b in [("manifest.json.xz", lzma.compress(man))] + [("blobs/%d" % i, b) for i, b in enumerate(blobs)]:
            m = tarfile.TarInfo(n)
            m.size = len(b)
            o.addfile(m, io.BytesIO(b))
    with open(a.out + ".whole.txt", "w") as f:   # for a look before publishing: nothing of Apple's may be in here
        f.writelines("%9d %s %s\n" % (n, h, p) for n, p, h in sorted(whole, reverse=True))
    print(count, "overlay", os.path.getsize(a.out), "bytes")


# ---- build
class Disk:
    def __init__(self, path):
        import dmgio, hfsx
        with open(path, "rb") as f:
            f.seek(-512, 2)
            udif = f.read(4) == b"koly"
        if udif:
            d = dmgio.Dmg(path)
            self.h = hfsx.HfsReader(dmgio.DmgFile(d), d.hfs_offset())
        else:
            self.h = hfsx.HfsReader(open(path, "rb", buffering=1 << 20), 0)
        self.files = {e.path: e for e in self.h.walk() if e.kind not in ("d", "l")}
        self.last = (None, b"")

    def read(self, rel):
        if self.last[0] == rel:
            return self.last[1]
        if rel not in self.files:
            sys.exit(f"{rel}: not in Apple's disk image. Is this the right firmware?")
        b = self.h.read(self.files[rel])
        if len(b) > 1 << 22:
            self.last = (rel, b)
        return b


def build(a):
    print("reading Apple's disk images ...", flush=True)
    disk = {"ios6": Disk(a.ios6), "ios10": Disk(a.ios10)}
    ov = tarfile.open(a.overlay)
    members = {m.name: m for m in ov}
    get = lambda n: ov.extractfile(members[n]).read()
    man = json.loads(lzma.decompress(get("manifest.json.xz")))
    if man.get("format") != 1 or man.get("device") != "iPhone6,1":
        sys.exit("this is not an iPhone 5s overlay that this version understands")
    os.makedirs(a.out, exist_ok=True)
    key = open(a.pubkey, "rb").read() if a.pubkey else None
    lines = []
    for name, entries in man["parts"]:
        path, total = os.path.join(a.out, name + ".tar"), len(entries)
        with tarfile.open(path + ".part", "w", format=tarfile.GNU_FORMAT) as t:
            for i, e in enumerate(entries):
                m = tarfile.TarInfo(e["n"])
                m.type, m.uid, m.gid, m.mode, m.mtime, m.linkname = TYPES[e["t"]], e["u"], e["g"], e["m"], e["d"], e.get("l", "")
                if e["t"] != "f":
                    t.addfile(m)
                    continue
                data = b""
                if "s" in e and e["s"][0] == "ridges":
                    data = ridges(disk["ios10"].read)
                elif "s" in e:
                    kind, rel = e["s"]
                    data = disk[kind[:5] if kind == "ios10z" else kind].read(rel)
                    if kind == "ios10z":
                        data = gzip.decompress(data)
                if "b" in e:
                    b = get("blobs/%d" % e["b"])
                    data = lzma.decompress(b[1:]) if b[:1] == b"W" else patched(data, b)
                if sha1(data) != e["h"]:
                    sys.exit(f"{e['n']}: wrong checksum. Is this the right firmware, and is the overlay complete?")
                m.size = len(data)
                t.addfile(m, io.BytesIO(data))
                if i % 10000 == 9999:
                    print(f"  {name}: {i + 1} of {total}", flush=True)
            if name == "data" and key:   # lets boot-ui.sh in over USB
                for n, b, mode in (("./root/.ssh", None, 0o700), ("./root/.ssh/authorized_keys", key, 0o600)):
                    m = tarfile.TarInfo(n)
                    m.type, m.mode, m.size, m.mtime = (tarfile.REGTYPE if b else tarfile.DIRTYPE), mode, len(b or b""), entries[0]["d"]
                    t.addfile(m, io.BytesIO(b) if b else None)
                    total += 1
        os.replace(path + ".part", path)
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
        lines.append(f"{name}.tar entries={total} bytes={os.path.getsize(path)} sha256={h.hexdigest()}\n")
    with open(os.path.join(a.out, "manifest.txt"), "w") as f:
        f.writelines(lines)
    print("".join(lines), end="")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd")
    s.required = True
    m, b = s.add_parser("make"), s.add_parser("build")
    for n in ("--root-tar", "--data-tar", "--ios6", "--ios10", "--out"):
        m.add_argument(n, required=True)
    for n in ("--overlay", "--ios6", "--ios10", "--out"):
        b.add_argument(n, required=True)
    b.add_argument("--pubkey")
    a = p.parse_args()
    (make if a.cmd == "make" else build)(a)


if __name__ == "__main__":
    main()
