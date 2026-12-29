#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Add what the home screen needs to the n51 kernel delta (iOS 10.2.1, 14D27): starting the security chip over USB, and
tweaks. The patches are from Skeuse pull request 26 (sepkern.py, tweakfix.py) by SomebodyDevelops.
usage: port_kernel_n51_ui.py <stock n51 kernel raw> <n51 delta> <out delta>
Every old value is checked before it is changed."""
import struct, sys
K = 0xfffffff000000000
b26 = lambda a, t: 0x14000000 | (t - a >> 2) & 0x3ffffff
WORDS = [  # address, old, new, why
    (0x657552c, 0xf9406c00, 0x12b00000, "SEP call 7 (automatic loader): wait instead of loading"),
    (0x6575530, 0xf9402041, b26(0x6575530, 0x74652e0), "  ... by jumping to IOSleep"),
    (0x6575550, 0x320003e3, 0x52800003, "SEP call 8: plain restore-style load"),
    (0x6579e88, 0x94002119, 0xd503201f, "SEP status message: no panic on a second load"),
    (0x651dc9c, 0x320003f5, 0x52800015, "AMFI: let programs started by scripts and tweaks inherit ports")]
PROFILE, OPS = 0x6388600, [(13, 0xee, "file-map-executable"), (94, 0xb6, "process-exec*"), (95, 0xb4, "process-exec-interpreter")]
def need(c, m):
    if not c: sys.exit("STOP: " + m)
def runs(d):
    need(d[:4] == b"SKR1", "not a delta"); p = 4
    while p < len(d): o, n = struct.unpack_from("<QI", d, p); p += 12; yield o, d[p:p + n]; p += n
def main():
    if len(sys.argv) != 4: sys.exit(__doc__)
    a = open(sys.argv[1], "rb").read(); b = bytearray(a)
    for o, x in runs(open(sys.argv[2], "rb").read()): b[o:o + len(x)] = x
    base = bytes(b); g = []; o = 32
    for _ in range(struct.unpack_from("<I", a, 16)[0]):
        c, s = struct.unpack_from("<II", a, o)
        if c == 0x19: g.append(struct.unpack_from("<QQQQ", a, o + 24))
        o += s
    f = lambda v: next(K + v - vm + fo for vm, vs, fo, fs in g if vm <= K + v < vm + fs)
    for v, old, new, why in WORDS:
        need(struct.unpack_from("<I", b, f(v))[0] == old, f"unexpected code at {v:#x}"); struct.pack_into("<I", b, f(v), new); print(f"{v:#x} {why}")
    q = f(PROFILE); need(b[q:q + 10].hex() == "0000fa000300fb000000" and b[q + 0x7c8:q + 0x7d0].hex() == "0100000000000000", "sandbox profile not found")
    for op, old, name in OPS:
        need(struct.unpack_from("<H", b, q + 10 + 2 * op)[0] == old, name + " differs"); struct.pack_into("<H", b, q + 10 + 2 * op, 0xf9); print("sandbox", name, "allowed")
    b = bytes(b); out = [b"SKR1"]; i = 0
    while i < len(a):
        if a[i:i + 4096] == b[i:i + 4096]: i += 4096; continue
        e = min(i + 4096, len(a)); k = i
        while k < e:
            if a[k] == b[k]: k += 1; continue
            j = last = k
            while j < e and j - last < 16:
                if a[j] != b[j]: last = j
                j += 1
            out.append(struct.pack("<QI", k, last + 1 - k) + b[k:last + 1]); k = last + 1
        i = e
    out = b"".join(out); t = bytearray(a)
    for o, x in runs(out): t[o:o + len(x)] = x
    need(bytes(t) == b, "the new delta does not rebuild the kernel"); n = sum(x != y for x, y in zip(base, b)); open(sys.argv[3], "wb").write(out)
    print("bytes changed on top of the old patches:", n, "| new delta", len(out), "bytes, rebuilds exactly")
main()
