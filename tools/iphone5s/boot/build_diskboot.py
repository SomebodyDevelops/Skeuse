#!/usr/bin/env python3
"""Build the files for booting iOS 6 from its own partition on the iPhone 5s (n51), iOS 10.2.1.
usage: build_diskboot.py <apple files> <stock kernel im4p> <kernel delta> <ticket im4m> <keys txt> <tools dir> <out>
apple files: iBSS.im4p iBEC.im4p DeviceTree.im4p;  tools dir: img4 iBoot64Patcher kerneldiff
Same iBSS, device tree and patched kernel as the memory boot; only iBEC differs (root on its own partition, no ramdisk). No ramdisk
is produced. Every output is unpacked again and compared with what went in."""
import hashlib, os, struct, subprocess, sys, tempfile
SHA1 = {"iBSS.im4p": "6132608081ac47a64ef2ab53a370953d81d90ca6", "iBEC.im4p": "35cffec1413eed8739a0d4c9f564598f4a9d80a4",
        "DeviceTree.im4p": "f4178916d997e82bb8728dd038df4bbfb4211040"}
KERNEL = "54f4e01f0f782713cec4e405e6e215df94c0dc57fcd487432bfe26c5c3cdbc3e"
# Root on the iOS 6 system partition, storage writable. debug=0x14a prints a panic on the screen, saves it and restarts.
# Not 0x14e as in Skeuse's scripts: with bit 2 (0x4) this kernel stops at "We are hanging here" and never restarts, so
# iBoot gets no chance to move the panic text from memory to storage.
# ROOT: disk0s2 is what flash_skeuse_5s.sh makes; disk0s1s3 is a phone set up for two systems.
ROOT = os.environ.get("SKEUSE_ROOT", "disk0s2")
ARGS = f"rd={ROOT} -v wdt=-1 amfi_get_out_of_my_way=1 cs_enforcement_disable=1 keepsyms=1 debug=0x14a"
def run(*a):
    r = subprocess.run([str(x) for x in a], capture_output=True)
    if r.returncode: sys.exit(f"{os.path.basename(str(a[0]))} failed: {(r.stdout + r.stderr).decode(errors='replace')[-800:]}")
    return (r.stdout + r.stderr).decode(errors="replace")
rd = lambda p: open(p, "rb").read()
def need(c, m):
    if not c: sys.exit("STOP: " + m)
def refs(b, t):
    """number of adr instructions, adrp+add pairs and pointers that refer to offset t (iBEC is loaded at 0x830000000)"""
    r = b.count(struct.pack("<Q", 0x830000000 + t)); w = struct.unpack(f"<{len(b) // 4}I", b[:len(b) & ~3])
    for i, x in enumerate(w[:-1]):
        if x & 0x1f000000 != 0x10000000: continue
        d = (x >> 5 & 0x7ffff) << 2 | x >> 29 & 3; d -= (d >> 20 & 1) << 21
        if x >> 31 == 0: r += i * 4 + d == t
        elif w[i + 1] & 0xffc00000 == 0x91000000: r += (i * 4 & ~0xfff) + (d << 12) + (w[i + 1] >> 10 & 0xfff) == t
    return r
def main():
    if len(sys.argv) != 8: sys.exit(__doc__)
    apple, kern, delta, ticket, keys, tools, out = sys.argv[1:]
    T = lambda n: os.path.join(tools, n)
    os.makedirs(out)                                   # must be new
    for n, h in SHA1.items(): need(hashlib.sha1(rd(os.path.join(apple, n))).hexdigest() == h, n + " is not Apple's 10.2.1 file")
    key = {l.split(":")[0].strip(): l.split(":")[1].strip() for l in open(keys) if l.count(":") == 1}
    with tempfile.TemporaryDirectory() as t:
        p = lambda n: os.path.join(t, n)
        def pack(src, name, tag, *extra, want):
            o = os.path.join(out, name); run(T("img4"), "-i", src, "-o", o, "-T", tag, "-M", ticket, *extra)
            need(rd(o)[:64].find(b"IMG4") > 0 and tag.encode() in rd(o)[:64], name + " has the wrong type")
            run(T("img4"), "-i", o, "-o", p("back")); need(rd(p("back")) == want, name + " does not unpack to what went in")
            run(T("img4"), "-i", o, "-m", p("tick")); need(rd(p("tick")) == rd(ticket), name + " has a different ticket")
            print(f"{name:22} {tag} {os.path.getsize(o):>9} bytes, reads back identical")
        # bootloaders
        for n, tag, extra in (("iBSS", "ibss", []), ("iBEC", "ibec", ["-b", ARGS])):
            run(T("img4"), "-i", os.path.join(apple, n + ".im4p"), "-o", p(n), "-k", key[n.lower() + "-10.2.1"])
            need(b"iBoot-3406.42.5" in rd(p(n)), n + " did not decrypt")
            run(T("iBoot64Patcher"), p(n), p(n + ".pat"), *extra)
            a, b = rd(p(n)), rd(p(n + ".pat")); need(len(a) == len(b), n + " changed size")
            words = sorted({i & ~3 for i in range(len(a)) if a[i] != b[i]})
            text = [w for w in words if extra and b.find(ARGS.encode()) - 4 < w <= b.find(ARGS.encode()) + len(ARGS)]
            need(len(words) - len(text) == (5 if extra else 1), f"{n}: unexpected changes at {[hex(w) for w in words if w not in text]}")
            if extra:                                  # both boot paths use our options, none Apple's restore options
                need(b.count(ARGS.encode() + b"\0") == 1 and refs(b, b.find(ARGS.encode())) == 2, "our boot options are not in use")
                q = b.find(b"rd=md0 nand-enable-reformat=1"); need(q > 0 and refs(a, q) == 1 and refs(b, q) == 0, "Apple's restore options still in use")
            pack(p(n + ".pat"), n + ".img4", tag, "-A", want=b)
        # device tree, unchanged
        dt = os.path.join(apple, "DeviceTree.im4p"); run(T("img4"), "-i", dt, "-o", p("dt")); pack(dt, "DeviceTree.img4", "rdtr", want=rd(p("dt")))
        # patched kernel only (iOS 6 userland needs the patches)
        run(T("img4"), "-i", kern, "-o", p("k")); k = rd(p("k")); need(hashlib.sha256(k).hexdigest() == KERNEL, "stock kernel")
        d = rd(delta); r = bytearray(k); need(d[:4] == b"SKR1", "delta"); o = 4
        while o < len(d): a, n = struct.unpack_from("<QI", d, o); o += 12; r[a:a + n] = d[o:o + n]; o += n
        wr = p("kp"); open(wr, "wb").write(r); run(T("kerneldiff"), p("k"), wr, p("kd")); pack(kern, "Kernel-ui.img4", "rkrn", "-P", p("kd"), want=bytes(r))
    print("boot-args:", ARGS)
main()
