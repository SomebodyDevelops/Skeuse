#!/usr/bin/env python3
# Independent check of the n51 delta. SPDX-License-Identifier: GPL-2.0-or-later
"""usage: check_n51.py n69.raw n69.delta n51.raw n51.delta   (writes a side-by-side listing to stdout)
Shares no code with the porter: own Mach-O parsing, and comparison on disassembled text."""
import struct, sys, re, collections
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
S, D, T, E = (open(f, "rb").read() for f in sys.argv[1:5])
def apply(b, d):
    r = bytearray(b); p = 4; tot = 0
    while p < len(d):
        o, n = struct.unpack_from("<QI", d, p); p += 12; r[o:o + n] = d[p:p + n]; p += n; tot += n
    return bytes(r)
def segs(b):
    n, = struct.unpack_from("<I", b, 16); o = 32; r = []
    for _ in range(n):
        c, z = struct.unpack_from("<II", b, o)
        if c == 0x19: r.append((b[o + 8:o + 24].rstrip(b"\0").decode(), *struct.unpack_from("<4Q", b, o + 24)))
        o += z
    return r
P, R = apply(S, D), apply(T, E); assert len(R) == len(T)
sS, sT = segs(S), segs(T); assert segs(R) == sT
print("segments unchanged: ok")
def va(sg, o): return next(((n, v + o - f) for n, v, vs, f, fs in sg if fs and f <= o < f + fs), ("?", 0))
def fo(sg, a): return next((f + a - v for n, v, vs, f, fs in sg if fs and v <= a < v + fs), None)
def dis(b, o, a):
    q = next(md.disasm(b[o:o + 4], a), None); return f"{q.mnemonic} {q.op_str}" if q else ".word " + b[o:o + 4].hex()
def clusters(a, b):
    c = []
    for o in range(0, len(a) & ~3, 4096):
        if a[o:o + 4096] == b[o:o + 4096]: continue
        for i in range(o, min(o + 4096, len(a) & ~3), 4):
            if a[i:i + 4] != b[i:i + 4]:
                if c and i - c[-1][-1] <= 16: c[-1].append(i)
                else: c.append([i])
    return c
hexa = re.compile(r"#0xf{7}00[0-9a-f]+")
def func(b, sg, a, n=24):
    """text of n instructions at a, addresses removed and page offsets of adrp'd registers removed"""
    o = fo(sg, a); out = []; pg = set()
    if o is None: return ["zero-fill"]
    for i in range(n):
        t = dis(b, o + 4 * i, a + 4 * i)
        for r in list(pg):
            if re.search(rf"\[{r}, #|, {r}, #", t): t = re.sub(r"#0x[0-9a-f]+", "#PO", t)
        m = re.match(r"adrp (x\d+)", t)
        d = re.match(r"\w+ ([wx]\d+)", t)
        if d and "x" + d[1][1:] in pg and not t.startswith(("str", "cb", "tb")): pg.discard("x" + d[1][1:])
        if m: pg.add(m[1])
        out.append(hexa.sub("#ADDR", t))
    return out
cs = clusters(T, R); print("changed places in the 5s kernel:", len(cs), " words:", sum(map(len, cs)))
bad = 0
for c in cs:
    seg, a = va(sT, c[0]); code = "TEXT_EXEC" in seg; cave = not any(T[o:o + 4] != b"\0" * 4 for o in c)
    print(f"\n## {'CAVE' if cave else 'SITE'} {seg} {a:x}")
    if not code: print("  -", T[c[0] - 8:c[-1] + 12]); print("  +", R[c[0] - 8:c[-1] + 12]); continue
    lo, hi = (c[0], c[-1]) if cave else (c[0] - 12, c[-1] + 12)
    for o in range(lo, hi + 4, 4):
        x, y = dis(T, o, va(sT, o)[1]), dis(R, o, va(sT, o)[1])
        print(f"  {va(sT, o)[1]:x} " + (y if cave else x + (f"   =>  {y}" if x != y else "")))
# every pc-relative instruction that changed must point into code of the same shape as in the SE kernel
def key(b, sg, o): return re.sub(r"#.*", "", hexa.sub("A", dis(b, o, va(sg, o)[1])))
print("\n== jump targets of changed code")
def targets(b, base, sg):
    r = []
    for c in clusters(base, b):
        seg, a = va(sg, c[0])
        if "TEXT_EXEC" not in seg: continue
        for o in c:
            t = dis(b, o, va(sg, o)[1]); m = re.search(r"#(0xf{7}00[0-9a-f]+)$", t)
            if m and re.match(r"(b|bl|cb|tb)", t):
                r.append((va(sg, o)[1], t.split()[0], int(m[1], 16)))
    return r
ts, tt = targets(P, S, sS), targets(R, T, sT)
fs = collections.defaultdict(set)
for a, op, t in ts: fs[tuple(func(P, sS, t))].add(t)
ok = 0
for a, op, t in tt:
    f = tuple(func(R, sT, t))
    if f in fs: ok += 1
    else:
        best = max(fs, key=lambda k: sum(x == y for x, y in zip(k, f))); n = sum(x == y for x, y in zip(best, f))
        print(f"  {a:x} {op} -> {t:x}: {n}/{len(f)} equal, SE {sorted(map(hex, fs[best]))}")
        for x, y in zip(best, f):
            if x != y: print(f"       SE {x:45s} 5s {y}")
print(f"targets identical to the SE's: {ok}/{len(tt)}")
