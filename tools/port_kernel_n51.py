#!/usr/bin/env python3
# Port of the Skeuse n69 (iPhone SE) kernel delta to n51 (iPhone 5s), iOS 10.2.1 (14D27).
# Derived from Skeuse's tools/port_kernel_n71.py, Copyright (C) 2026 KiwiOnGit and contributors.
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU General Public License as published by the Free Software Foundation, either version 2 of the
# License, or (at your option) any later version. It comes with ABSOLUTELY NO WARRANTY.
"""Every patched place, branch target and data reference is located on its own by its surrounding code. Anything that
cannot be located exactly is an error; nothing is guessed. The A7 kernel is switched to 4 KB pages for 32-bit
programs, so Skeuse's workarounds for the A9's 16 KB pages are left out (see DROP).

usage: port_kernel_n51.py --skeuse DIR n69.raw skeuse-kernel.delta n51.raw out.delta
"""
import argparse, struct, sys
import numpy as np

H = 0xfffffff000000000
# n69 sites that are not ported, and why
DROP = {
    0x70cb6bc: "commpage +0x1000 hook (4 KB page is mapped at 0xFFFF1000 directly)",
    0x70cb9e0: "commpage mirror for 64-bit programs (page+0 already holds the data)",
    0x7388854: "16 KB user stack alignment",
    0x7394fc4: "mmap 4K-on-16K", 0x7395090: "mmap 4K-on-16K", 0x7395394: "mmap 4K-on-16K", 0x7395624: "mmap 4K-on-16K",
    0x7395af0: "sub-16 KB mprotect no-op",
    0x654711c: "iomfb_pa: AppleH8ADBE0 only, no such switch in AppleH6ADBE0",
    0x6a8700c: "RTBuddy firmware unwrapping: only for the A9's built-in motion coprocessor",
    0x6a8e338: "RTBuddy firmware wait: only for the A9's built-in motion coprocessor",
    0x6a9bd9c: "AppleSPU: no such coprocessor on the 5s",
}
DROP_CAVES = [(0x74fb430, 0x74fb800), (0x74fbc00, 0x74fbc40)]
# sites whose surroundings differ too much for automatic matching; each was compared by hand
SITES = {0x70cb694: 0x70cb73c, 0x70cb6a8: 0x70cb750, 0x704a4d4: 0x704a4e2,
         0x6e90ce8: 0x6f2eda8, 0x6e90d78: 0x6f2ee38}
# replacement words that differ on the 5s: n69 VA -> new word
WORDS = {0x70cb694: 0x129dffe1, 0x70cb6a8: 0x129dffe1}          # mov w1, #0xffff1000
# extra 5s-only patches: n51 VA -> (old, new, why)
EXTRA = {0x7185b4c: (0x321f0be8, 0x52800188, "page_shift_user32 = 12 (4 KB pages for 32-bit programs)")}


# variables in zero-fill memory: n69 VA -> n51 VA, read from the same instructions in each kernel
GLOBALS = {0x75b2ca8: 0x75b6ca8}                                # PE_halt_restart


def sx(v, b): return v - (1 << b) if v >> (b - 1) else v


def decode(w, pc):
    if w & 0x7c000000 == 0x14000000: return "b", pc + sx(w & 0x3ffffff, 26) * 4
    if w & 0x9f000000 == 0x90000000: return "adrp", ((pc >> 12) + sx(((w >> 5) & 0x7ffff) << 2 | (w >> 29) & 3, 21)) << 12
    if w & 0x9f000000 == 0x10000000: return "adr", pc + sx(((w >> 5) & 0x7ffff) << 2 | (w >> 29) & 3, 21)
    if w & 0xff000010 == 0x54000000 or w & 0x7e000000 == 0x34000000 or w & 0x3b000000 == 0x18000000:
        return "i19", pc + sx((w >> 5) & 0x7ffff, 19) * 4
    if w & 0x7e000000 == 0x36000000: return "t14", pc + sx((w >> 5) & 0x3fff, 14) * 4
    return None, None


def encode(w, k, pc, t):
    d = (t >> 12) - (pc >> 12) if k == "adrp" else t - pc if k == "adr" else (t - pc) >> 2
    bits = {"b": 26, "adrp": 21, "adr": 21, "i19": 19, "t14": 14}[k]
    assert k in ("adr", "adrp") or (t - pc) % 4 == 0
    assert -(1 << bits - 1) <= d < 1 << bits - 1, "branch out of range"
    if k == "b": return w & 0xfc000000 | d & 0x3ffffff
    if k in ("adrp", "adr"): return w & 0x9f00001f | (d & 3) << 29 | (d >> 2 & 0x7ffff) << 5
    if k == "i19": return w & 0xff00001f | (d & 0x7ffff) << 5
    return w & 0xfff8001f | (d & 0x3fff) << 5


def lo12(w):
    """scale of the 12-bit page offset in add-immediate / load / store, else None"""
    if w & 0xffc00000 == 0x91000000: return 1
    if w & 0x3b000000 == 0x39000000: return 1 << (w >> 30 | ((w >> 23 & 1) << 2 if w >> 26 & 1 else 0))


class Img:
    def __init__(self, p, data):
        self.b = data
        self.segs, self.ranges = p.kext_map(data)
        self.w, self.m = p.masked(data)
        self.mb = self.m.astype("<u4").tobytes()

    def fo(self, va):
        for n, vm, vs, fo, fs in self.segs:
            if fs and vm <= va < vm + fs: return fo + va - vm
        raise KeyError(hex(va))

    def va(self, fo):
        for n, vm, vs, f, fs in self.segs:
            if fs and f <= fo < f + fs: return vm + fo - f

    def seg(self, va):
        return next((n for n, vm, vs, f, fs in self.segs if vm <= va < vm + vs), None)

    def u32(self, va): return struct.unpack_from("<I", self.b, self.fo(va))[0]

    def find(self, pat, limit=2, masked=False):
        out, i, buf = [], -1, self.mb if masked else self.b
        while len(out) < limit and (i := buf.find(pat, i + 1)) >= 0:
            if not masked or i % 4 == 0: out.append(i)
        return out


class Porter:
    def __init__(self, p, S, T, runs):
        self.S, self.T = Img(p, S), Img(p, T)
        P = bytearray(S)
        for o, x in runs: P[o:o + len(x)] = x
        self.P = bytes(P); self.wP = np.frombuffer(self.P[:len(P) // 4 * 4], "<u4")
        self.p = p; self.memo = {}; self.err = []; self.log = []; self.out = {}
        ch = [int(i) for i in np.nonzero(self.S.w != self.wP)[0]]
        self.cl = []
        for w in ch:
            # an n69 cluster never spans two caves or a cave and a site
            if self.cl and w - self.cl[-1][-1] <= 4: self.cl[-1].append(w)
            else: self.cl.append([w])

    def cave(self, c): return not self.S.w[c].any()

    def match(self, va):
        """n51 address of an n69 code address, by unique surrounding code"""
        if va in self.memo: return self.memo[va]
        w = self.S.fo(va) // 4; r = None
        for L in (40, 24, 16, 12, 8):
            hits = set()
            for back in sorted(range(0, L), key=lambda x: abs(x - L // 2)):
                pat = self.S.m[w - back:w - back + L]
                if np.count_nonzero(pat) < L * .7: continue
                h = self.T.find(pat.astype("<u4").tobytes(), 2, True)
                if len(h) == 1:
                    hits.add(h[0] + 4 * back)
                    if L < 16 and len(hits) < 2 and back: continue
                    break
            if len(hits) == 1: r = self.T.va(hits.pop()); break
            if len(hits) > 1: break
        self.memo[va] = r
        return r

    def data_ref(self, va):
        """n51 address of a string constant"""
        o = self.S.fo(va); e = self.S.b.find(b"\0", o); s = self.S.b[o:e + 1]
        if len(s) < 5 or not s[:-1].isascii(): return None
        pre = b"\0" if self.S.b[o - 1] == 0 else b""
        h = self.T.find(pre + s)
        own = lambda I, f: self.p.owner(I.ranges, f)
        if len(h) != 1:
            h = [i for i in self.T.find(pre + s, 64) if own(self.T, i) == own(self.S, o)]
        return self.T.va(h[0] + len(pre)) if len(h) == 1 else None

    def target(self, va, what, pc=None, npc=None):
        if va - H in GLOBALS: return H + GLOBALS[va - H]
        if pc and abs(va - pc) <= 0x1000 and not self.in_cave(pc) and not self.in_cave(va):
            a, e = sorted((self.S.fo(pc) // 4, self.S.fo(va) // 4)); d = (self.T.fo(npc) - self.S.fo(pc)) // 4
            if (self.S.m[a:e + 4] == self.T.m[a + d:e + 4 + d]).all(): return va + npc - pc
        if self.S.seg(va) in ("__TEXT_EXEC", "__PLK_TEXT_EXEC"):
            for a, e, d in self.caves:
                if a <= va < e: return va + d
            t = self.match(va)
        else:
            t = self.data_ref(va)
        if t is None: self.err.append(f"{what}: cannot locate target {va:#x}")
        return t

    def in_cave(self, va): return any(a <= va < e for a, e, d in self.caves)

    def words(self, c, base, dst, orig=True):
        """port the words of cluster c; base/dst: n69/n51 VA of its first word"""
        skip = {}
        for w in c:
            pc = base + 4 * (w - c[0]); npc = dst + 4 * (w - c[0]); new = int(self.wP[w]); lo = pc - H
            what = f"{pc:#x}->{npc:#x}"
            if w in skip: new = skip[w]
            elif lo in WORDS: new = WORDS[lo]
            elif self.S.seg(pc) in ("__TEXT_EXEC", "__PLK_TEXT_EXEC") and pc not in self.raw:
                k, t = decode(new, pc)
                if k == "adrp":
                    rd = new & 31
                    for j in range(1, 7):
                        x = int(self.wP[w + j]); s = lo12(x)
                        if s and x >> 5 & 31 == rd: break
                    else: self.err.append(f"{what}: adrp without partner"); continue
                    full = t + (x >> 10 & 0xfff) * s
                    t = self.refs.get(pc - H) or self.target(full, what)
                    if t is None: continue
                    nx = x & ~(0xfff << 10) | ((t & 0xfff) // s) << 10
                    assert t % s == 0
                    if w + j in c: skip[w + j] = nx
                    elif nx != self.T.u32(npc + 4 * j): self.err.append(f"{what}: partner outside patch"); continue
                    new = encode(new, k, npc, t)
                elif k:
                    t = self.target(t, what, pc, npc)
                    if t is None: continue
                    new = encode(new, k, npc, t)
            if orig:
                a, b = int(self.S.m[w]), int(self.T.m[self.T.fo(npc) // 4])
                if a != b: self.err.append(f"{what}: original word differs {a:08x} {b:08x}")
            self.out[npc] = new

    def run(self):
        S, T = self.S, self.T
        # caves keep their layout and move as one block per segment
        self.caves = []; self.raw = set(); self.refs = {}
        cl = [c for c in self.cl if self.cave(c)]
        keep = [c for c in cl if not any(a <= S.va(c[0] * 4) - H < e for a, e in DROP_CAVES)]
        # one cluster (0x74fb780..) holds two dropped caves and one kept cave at 0x74fb800
        for c in cl:
            if S.va(c[0] * 4) - H == 0x74fb780: keep.append([w for w in c if S.va(w * 4) - H >= 0x74fb800])
        for seg in ("__TEXT_EXEC", "__PLK_TEXT_EXEC"):
            cs = [c for c in keep if S.seg(S.va(c[0] * 4)) == seg]
            lo = min(S.va(c[0] * 4) for c in cs); hi = max(S.va(c[-1] * 4) + 4 for c in cs)
            n, vm, vs, fo, fs = next(s for s in T.segs if s[0] == seg)
            end = fo + fs; z = end
            while T.b[z - 1] == 0: z -= 1
            need = hi - lo; at = (vm + z - fo + 0x7f & ~0x3f) + 0x40
            at += (lo - at) % 0x40
            if at + need + 0x40 > vm + fs: sys.exit(f"{seg}: {need:#x} bytes of caves do not fit in {end - z:#x}")
            self.caves.append((lo & ~0x3f, hi, at - lo))
            self.log.append(f"caves {seg}: {lo:#x}..{hi:#x} -> {at:#x} (free from {vm + z - fo:#x} to {vm + fs:#x})")
        # inline strings inside caves are data
        for c in keep:
            for w in range(c[0], c[-1] + 1):
                if self.P[w * 4:].startswith((b"/usr/sbin/", b"DisablePowerForUILock\0", b"AppleMultitouchN1SPI")):
                    e = self.P.index(b"\0", w * 4)
                    self.raw |= {S.va(i) for i in range(w * 4, e + 1, 4)}
        for c in self.cl:
            if self.cave(c): continue
            va = S.va(c[0] * 4); lo = va - H
            if lo in DROP: self.log.append(f"drop {va:#x}: {DROP[lo]}"); continue
            self.site(c, va, lo)
        for c in keep:
            va = S.va(c[0] * 4); d = next(d for a, e, d in self.caves if a <= va < e)
            self.words(c, va, va + d, orig=False)
        for va, (old, new, why) in EXTRA.items():
            if T.u32(H + va) != old: self.err.append(f"extra {va:#x}: found {T.u32(H + va):#x}")
            self.out[H + va] = new; self.log.append(f"extra {H + va:#x}: {why}")

    def site(self, c, va, lo):
        S, T = self.S, self.T; seg = S.seg(va)
        if lo in SITES: dst = H + SITES[lo]
        elif "TEXT_EXEC" in seg:
            dst = self.match(va)
            if dst is None: self.err.append(f"site {va:#x}: not located"); return
        else:
            return self.data(c, va, seg)
        if lo in (0x704a4d4, 0x6e90ce8, 0x6e90d78): return self.data(c, va, seg, dst)
        self.log.append(f"site {va:#x} -> {dst:#x} ({len(c)})")
        self.words(c, va, dst)

    def data(self, c, va, seg, dst=None):
        S, T = self.S, self.T; o = c[0] * 4; n = (c[-1] - c[0] + 1) * 4
        if dst is None:
            hits = []
            for r in (256, 128, 96, 64, 48, 32, 24, 16, 8):
                a = o // 4 - r // 4; e = a + (n + 2 * r) // 4
                if seg == "__PLK_DATA_CONST" or seg == "__DATA_CONST":
                    h = T.find(S.m[a:e].astype("<u4").tobytes(), 3, True)
                else: h = T.find(S.b[o - r:o + n + r], 3)
                if h: hits = [x + r for x in h]; break
            if len(hits) != 1: self.err.append(f"data {va:#x} {seg}: {len(hits)} places {[hex(T.va(x) or x) for x in hits]}"); return
            dst = T.va(hits[0])
        d = T.fo(dst)
        for i in range(0, n, 4):
            old, new = self.S.b[o + i:o + i + 4], self.P[o + i:o + i + 4]
            if old == new: continue
            v = struct.unpack("<I", new)[0]
            if self.P[o + i + 4:o + i + 8] == b"\xf0\xff\xff\xff":           # pointer
                t = self.target(H + v, f"pointer {va + i:#x}")
                if t is None: continue
                new = struct.pack("<I", t - H)
            elif any(T.b[d + i + k] != old[k] for k in range(4) if old[k] != new[k]): self.err.append(f"data {va + i:#x}->{dst + i:#x}: {old.hex()} != {T.b[d + i:d + i + 4].hex()}")
            for k in range(4):
                if self.P[o + i + k] != self.S.b[o + i + k] or v >> 24 == 7 or self.P[o + i + 4:o + i + 8] == b"\xf0\xff\xff\xff":
                    self.bytes[dst + i + k] = new[k]
        self.log.append(f"data {va:#x} -> {dst:#x} ({len(c)})")


def main():
    a = argparse.ArgumentParser(); a.add_argument("--skeuse", required=True)
    for x in ("n69", "delta", "n51", "out"): a.add_argument(x)
    a = a.parse_args(); sys.path.insert(0, a.skeuse + "/tools")
    import port_kernel_n71 as p
    S, D, T = (open(f, "rb").read() for f in (a.n69, a.delta, a.n51))
    q = Porter(p, S, T, p.runs(D)); q.bytes = {}; q.run()
    print("\n".join(q.log))
    if q.err: print("\nUNRESOLVED:\n" + "\n".join(q.err)); sys.exit(1)
    R = bytearray(T)
    for va, w in q.out.items(): struct.pack_into("<I", R, q.T.fo(va), w)
    for va, b in q.bytes.items(): R[q.T.fo(va)] = b
    diff = np.nonzero(np.frombuffer(bytes(R), "u1") != np.frombuffer(T, "u1"))[0].tolist()
    runs = []
    for i in diff:
        if runs and i - runs[-1][1] < 12: runs[-1][1] = i
        else: runs.append([i, i])
    open(a.out, "wb").write(b"SKR1" + b"".join(struct.pack("<QI", x, y - x + 1) + bytes(R[x:y + 1]) for x, y in runs))
    print(f"wrote {len(runs)} runs, {len(diff)} changed bytes")


if __name__ == "__main__": main()
