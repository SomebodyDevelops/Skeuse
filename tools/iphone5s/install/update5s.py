#!/usr/bin/env python3
# Skeuse - iOS 6.1.4 on iPhone 5s (A7).
# Copyright (C) 2026  KiwiOnGit
# SPDX-License-Identifier: GPL-2.0-or-later
"""Update an iPhone 5s that already runs iOS 6 from this installer. Apps, photos, messages, settings and the modem files stay.

  update5s.py make  --old OVERLAY --new OVERLAY --from NAME --to NAME --ios6 DIR --ios10 DIR --out skeuse-5s-update.tar
  update5s.py apply --package skeuse-5s-update.tar --backups DIR [--port 6414]     with Legacy iOS Kit's SSH ramdisk menu open
  update5s.py undo  --backups DIR [--port 6414]                                    the same

`make` (for a release) compares two overlays of overlay5s.py. Skeuse's own files go in whole; for a changed file of Apple's there is only the
difference to the version before, which is on the phone already. So an update needs none of Apple's firmware, and contains none.
`apply` first reads every file it is about to change and saves it on this computer, writes the new ones beside the old ones, reads them back,
and only then puts them in place, each in one step. If it is interrupted, run it again. A file that is neither the old version's nor the
new one's was changed on the phone, by a tweak or by its owner: outside the system folders it stays as it is."""
import argparse, collections, gzip, io, json, lzma, os, re, secrets, shutil, struct, subprocess, sys, tarfile, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import overlay5s as O
TOOLS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
MOUNT = {"root": "/mnt1", "data": "/mnt2"}
STAGE, VERSION, PHONE = ".skeuse_update", "./skeuse/5s-version", "./skeuse/update-id"
# `skeuse-phone on` copies this file; the copy has to follow
COPIES = {"./usr/libexec/skeuse_ccstart.plist": "./System/Library/LaunchDaemons/com.skeuse.commcenter10.plist"}
# only in installs of 5s-overlay-2 and later. An older one has no version file and is not updated.
FIRST = "./usr/libexec/skeuse-phone"


def stop(m):
    sys.exit("STOP: " + m)


def add(t, m, data=b""):
    m.size = len(data)
    t.addfile(m, io.BytesIO(data))


def info(name, e):
    m = tarfile.TarInfo(name)
    m.type, m.uid, m.gid, m.mode, m.mtime, m.linkname = O.TYPES[e["t"]], e["u"], e["g"], e["m"], e["d"], e.get("l", "")
    return m


def look(m, data):
    """What counts when two files are compared."""
    e = {"t": O.KINDS.get(m.type, "?"), "u": m.uid, "g": m.gid, "m": m.mode & 0o7777, "d": int(m.mtime)}
    if e["t"] == "f":
        e["h"] = O.sha1(data)
    elif m.linkname:
        e["l"] = m.linkname
    return e


content = lambda e: e.get("h") or e.get("l") or e["t"]
same = lambda a, b: a["t"] == b["t"] and content(a) == content(b) and (a["t"] == "l" or all(a[k] == b[k] for k in "ugm"))


# ---- make
class Overlay:
    def __init__(self, path, dirs):
        self.t, self.dirs = tarfile.open(path), dirs
        self.names = {m.name: m for m in self.t}
        self.parts = {n: {e["n"]: e for e in es} for n, es in json.loads(lzma.decompress(self.blob("manifest.json.xz")))["parts"]}

    def blob(self, n):
        return self.t.extractfile(self.names[n]).read()

    def data(self, e):
        b = self.blob("blobs/%d" % e["b"]) if "b" in e else b""
        if b[:1] == b"W":
            d = lzma.decompress(b[1:])
        else:
            d = b""
            if "s" in e:
                kind, rel = e["s"]
                if kind not in ("ios6", "ios10", "ios10z"):
                    stop(f"{e['n']}: made from {kind}, which an update cannot carry")
                with open(os.path.join(self.dirs[kind[:5]] if kind != "ios6" else self.dirs["ios6"], rel), "rb") as f:
                    d = f.read()
                d = gzip.decompress(d) if kind == "ios10z" else d
                d = O.patched(d, b) if b else d
        if O.sha1(d) != e["h"]:
            stop(f"{e['n']}: wrong checksum")
        return d


def make(a):
    old, new = (Overlay(p, {"ios6": a.ios6, "ios10": a.ios10}) for p in (a.old, a.new))
    files, blobs = [], []
    if old.parts["root"].get(FIRST, {}).get("t") != "f":
        stop("the old overlay is from before version 2")
    for part in ("root", "data"):
        A, B = old.parts[part], new.parts[part]
        for n in sorted(set(A) | set(B)):
            x, y = A.get(n), B.get(n)
            if x and y and same(x, y):
                continue
            if x and y and x["t"] != y["t"] or "h" in (y or x)["t"]:
                stop(f"{n}: an update cannot change its kind")
            f = {"part": part, "n": n}
            if x:
                f["old"] = content(x)
            if not y:
                if x["t"] != "d":            # a folder may hold other files by now
                    files.append(dict(f, t=x["t"], gone=1))
                continue
            f.update({k: y[k] for k in ("t", "u", "g", "m", "d", "h", "l") if k in y})
            if y["t"] == "f" and not (x and x["h"] == y["h"]):
                data = new.data(y)
                if "s" not in y:
                    b = b"W" + lzma.compress(data)
                elif x and x.get("s") == y["s"] and "b" in y:
                    was = old.data(x)
                    b = O.runs(was, data) if len(was) == len(data) else O.copies(was, data)
                    if O.patched(was, b) != data:
                        stop(f"{n}: the difference does not work")
                else:
                    stop(f"{n}: comes from Apple's firmware and was not on the phone before. This version needs a new install.")
                f["b"] = len(blobs)
                blobs.append(b)
            files.append(f)
            if n in COPIES:
                files.append(dict(f, n=COPIES[n], quiet=1))
    if not files:
        stop("the two overlays are the same")
    man = {"format": 1, "device": "iPhone6,1", "from": a.old_name, "to": a.new_name, "first": old.parts["root"][FIRST]["h"], "files": files}
    with tarfile.open(a.out, "w", format=tarfile.GNU_FORMAT) as t:
        for n, b in [("update.json", json.dumps(man, indent=1).encode())] + [("blobs/%d" % i, b) for i, b in enumerate(blobs)]:
            add(t, tarfile.TarInfo(n), b)
    for f in files:
        print("  %-7s %s" % ("remove" if f.get("gone") else "change" if "old" in f else "add", f["n"]))
    print(f"{len(files)} files, {os.path.getsize(a.out)} bytes")


# ---- the phone
class Phone:
    def __init__(self, port):
        self.opt = ["-F", "/dev/null", "-p", str(port), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "HostKeyAlgorithms=+ssh-rsa",
                    "-o", "LogLevel=ERROR", "-o", "ServerAliveInterval=15"]
        self.open = False
        self.tmp = tempfile.mkdtemp(prefix="skeuse.", dir="/tmp")     # short: a socket path has a length limit
        self.opt += ["-S", os.path.join(self.tmp, "s")]
        print(f"Connecting to the SSH ramdisk on port {port}. Its password is: alpine", flush=True)
        if subprocess.run(["ssh", *self.opt, "-M", "-o", "ControlPersist=yes", "-o", "PreferredAuthentications=password,keyboard-interactive", "-fN", "root@127.0.0.1"]).returncode:
            self.close()
            stop(f"no SSH ramdisk on port {port}: start it in Legacy iOS Kit (Useful Utilities, SSH Ramdisk) and leave its menu open")

    def close(self):
        if self.open:              # stopped half-way: leave the volumes closed, so that it can be run again
            self.run("/bin/sync; /sbin/umount /mnt2; /sbin/umount /mnt1", may_fail=True)
        subprocess.run(["ssh", *self.opt, "-O", "exit", "root@127.0.0.1"], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run(self, script, data=b"", may_fail=False):
        r = subprocess.run(["ssh", *self.opt, "root@127.0.0.1", script], input=data, stdout=subprocess.PIPE)
        if r.returncode and not may_fail:
            out = r.stdout.decode("utf-8", "replace").strip()
            stop("the phone reported a problem" + (": " + out[-400:] if out else ""))
        return b"" if r.returncode else r.stdout

    def check(self):
        self.run("""for c in /bin/dd /bin/sync /bin/mkdir /bin/mv /bin/rm /sbin/mount /sbin/umount /sbin/mount_hfs /sbin/fsck_hfs /sbin/reboot /usr/bin/tar; do
            [ -x $c ] || { echo "the ramdisk has no $c"; exit 1; }; done; [ -c /dev/rdisk0 ] || { echo "this is no SSH ramdisk"; exit 1; }""")
        m = self.run("/usr/bin/uname -m").decode().strip()
        if m != "iPhone6,1":
            stop(f"this is an {m}: only the iPhone6,1 (A1433, A1453, A1533) works")
        head = self.run("/bin/dd if=/dev/rdisk0 bs=4096 count=6 2>/dev/null")
        alt = struct.unpack_from("<Q", head, 4096 + 32)[0]
        tail = self.run(f"/bin/dd if=/dev/rdisk0 bs=4096 skip={alt - 4} count=5 2>/dev/null")
        p = [os.path.join(self.tmp, n) for n in ("head", "tail")]
        for q, b in zip(p, (head, tail)):
            with open(q, "wb") as f:
                f.write(b)
        r = subprocess.run([sys.executable, "-I", os.path.join(TOOLS, "skeuse_gpt.py"), "state", *p], stdout=subprocess.PIPE)
        if r.stdout.decode().strip() != "clean":
            stop("this phone has no iOS 6 from this installer, so there is nothing to update. Nothing was changed.")
        if re.search(r"disk[01]s", self.run("/sbin/mount").decode()):
            stop("a volume of the phone is in use: restart the ramdisk")
        self.mount()               # replays the journal after an empty battery; the check would complain otherwise
        self.unmount()
        self.fsck("Nothing was changed.")
        self.mount()

    def mount(self):
        self.open = True
        self.run("""for m in /mnt1 /mnt2; do [ -d $m ] || /bin/mkdir $m || exit 1; done
            /sbin/mount_hfs /dev/disk0s2 /mnt1 >&2 && /sbin/mount_hfs /dev/disk0s1 /mnt2 >&2 || { echo "the phone's system cannot be opened"; exit 1; }""")

    def unmount(self):
        self.run('/bin/sync; /sbin/umount /mnt2 && /sbin/umount /mnt1 || { echo "umount failed; do not restart the phone"; exit 1; }; /bin/sync')
        self.open = False

    def fsck(self, what):
        print("checking the phone's disk...", flush=True)
        for d in ("/dev/rdisk0s2", "/dev/rdisk0s1"):
            if not self.run(f"/sbin/fsck_hfs -n {d} 2>&1 && echo fine", may_fail=True):
                stop(f"the phone's disk ({d}) has errors. {what} Start iOS 6 once, which repairs small ones, turn it off with the slider, then try again.")

    def read(self, part, names):
        """{name: (what it is, content)} for those that exist. None as the kind means something in the way, like a folder."""
        out, names = {}, list(names)
        if not names:
            return out
        lines = "".join(n + "\n" for n in names).encode()
        have = self.run(f'cd {MOUNT[part]} && while IFS= read -r p; do if [ -e "$p" ] || [ -L "$p" ]; then echo "$p"; fi; done', lines)
        if not have.strip():
            return out
        raw = self.run(f"cd {MOUNT[part]} && COPYFILE_DISABLE=1 /usr/bin/tar --numeric-owner --no-recursion -cf - -T -", have)
        with tarfile.open(fileobj=io.BytesIO(raw)) as t:
            for m in t:
                n = m.name if m.name.startswith("./") else "./" + m.name
                d = t.extractfile(m).read() if m.isreg() else b""
                out[n] = (look(m, d), d)
        if len(out) != len(have.splitlines()):
            stop("not every file could be read")
        return out

    def write(self, work):
        """work: {part: (puts, gone)}, puts: [(name, what it is, content)]. First all beside the old ones, on both volumes, and checked;
        then each into place with one rename."""
        for part, (puts, _) in work.items():
            self.stage(part, puts)
        self.run("/bin/sync")
        for part, (puts, gone) in work.items():
            self.swap(part, puts, gone)

    def stage(self, part, puts):
        base = MOUNT[part]
        self.run(f"cd {base} && /bin/rm -rf ./{STAGE} && /bin/mkdir ./{STAGE}")
        files = [p for p in puts if p[1]["t"] != "d"]
        self.send(f"{base}/{STAGE}", [(str(i), e, d) for i, (_, e, d) in enumerate(files)])
        back = self.read(part, [f"./{STAGE}/{i}" for i in range(len(files))])
        for i, (n, e, _) in enumerate(files):
            got = back.get(f"./{STAGE}/{i}")
            if not got or not same(got[0], e):
                self.run(" ".join(["/bin/rm -rf"] + [f"{m}/{STAGE}" for m in MOUNT.values()]))
                stop(f"{n} did not arrive complete. The files in use were not changed.")

    def send(self, where, group):
        if group:
            raw = io.BytesIO()
            with tarfile.open(fileobj=raw, mode="w", format=tarfile.GNU_FORMAT) as t:
                for n, e, d in group:
                    add(t, info(n, e), d)
            self.run(f"cd {where} && /usr/bin/tar --numeric-owner -xpf -", raw.getvalue())

    def swap(self, part, puts, gone):
        base, files = MOUNT[part], [p for p in puts if p[1]["t"] != "d"]
        self.send(base, [p for p in puts if p[1]["t"] == "d"])
        self.run(f'cd {base} && while read -r i p; do /bin/mv -f "./{STAGE}/$i" "$p" || {{ echo "$p could not be replaced. Run this again before you start the phone."; exit 1; }}; done',
                 "".join(f"{i} {n}\n" for i, (n, _, _) in enumerate(files)).encode())
        if gone:
            self.run(f'cd {base} && while IFS= read -r p; do /bin/rm -f "$p" || exit 1; done', "".join(n + "\n" for n in gone).encode())
        self.run(f"/bin/rm -rf {base}/{STAGE}; /bin/sync")
        now = self.read(part, [n for n, _, _ in puts] + list(gone))
        bad = [n for n, e, _ in puts if n not in now or not same(now[n][0], e)] + [n for n in gone if n in now]
        if bad:
            stop("not as it should be after writing: " + ", ".join(bad[:5]) + ". Run this again before you start the phone.")


# ---- apply
def text(s):
    return {"t": "f", "u": 0, "g": 0, "m": 0o644, "d": int(time.time()), "h": O.sha1(s)}


def plan(files, blob, have):
    """What to do with each file: (puts, gone, kept)."""
    puts, gone, kept = [], [], []
    for f in files:
        n, e, was = f["n"], {k: f[k] for k in ("t", "u", "g", "m", "d", "h", "l") if k in f}, have.get(f["n"])
        ours = f["part"] == "root" and (re.match(r"\./(System|usr/libexec|sbin|usr/sbin)/", n) or "skeuse" in os.path.basename(n).lower())
        if f.get("gone"):
            if was and was[0]["t"] == f["t"] and content(was[0]) == f["old"]:
                gone.append(n)
            elif was:
                kept.append((n, "changed on this phone"))
            continue
        if was and same(was[0], e):
            continue
        if not was and "old" in f:
            if not f.get("quiet"):
                kept.append((n, "removed on this phone"))
            continue
        if was and was[0]["t"] != e["t"]:
            kept.append((n, "something else is in its place"))
            continue
        known = not was or content(was[0]) in (f.get("old"), content(e))
        b = blob(f["b"]) if "b" in f else None
        if not known and (not ours or b is None or b[:1] != b"W"):
            kept.append((n, "changed on this phone"))
            continue
        data = b""
        if e["t"] == "f":
            data = was[1] if was and was[0]["h"] == e["h"] else lzma.decompress(b[1:]) if b[:1] == b"W" else O.patched(was[1], b)
            if O.sha1(data) != e["h"]:
                stop(f"{n}: wrong checksum. Nothing was changed. Is the update file complete?")
        puts.append((n, e, data))
    return puts, gone, kept


def save(path, man, have):
    """The backup: what is there now, in one file that is complete or not there at all."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    with tarfile.open(path + ".part", "w", format=tarfile.GNU_FORMAT) as t:
        add(t, tarfile.TarInfo("backup.json"), json.dumps(man, indent=1).encode())
        for (part, n), (e, d) in have.items():
            add(t, info(part + "/" + n[2:], e), d)
    with tarfile.open(path + ".part") as t:
        for m in t:
            if m.isreg() and m.name != "backup.json":
                part, _, n = m.name.partition("/")
                if O.sha1(t.extractfile(m).read()) != have[part, "./" + n][0]["h"]:
                    stop("the backup could not be saved. Nothing was changed.")
    os.replace(path + ".part", path)


def finish(ph, said):
    ph.unmount()
    ph.fsck("Do not start the phone; run this again, or undo it.")
    print(said + " The phone restarts now. Put it in DFU mode and start iOS 6 as usual.", flush=True)
    ph.run("/sbin/reboot", may_fail=True)


def apply(a):
    with tarfile.open(a.package) as t:
        blobs = {m.name: t.extractfile(m).read() for m in t}
    man = json.loads(blobs["update.json"])
    if man.get("format") != 1 or man.get("device") != "iPhone6,1":
        stop("this is not an iPhone 5s update that this version understands")
    ph = Phone(a.port)
    try:
        ph.check()
        info_ = ph.read("data", [VERSION, PHONE])
        version = info_[VERSION][1].decode().strip() if VERSION in info_ else ""
        if not version:
            first = ph.read("root", [FIRST]).get(FIRST)
            version = man["from"] if first and first[0].get("h") == man["first"] else "an older version"
        if version not in (man["from"], man["to"]):
            stop(f"this phone has {version}, and this update is for {man['from']}. Nothing was changed.")
        print(f"The phone has {version}. Comparing...", flush=True)
        phone = info_[PHONE][1].decode().strip() if PHONE in info_ else ""
        phone = phone if re.fullmatch(r"[0-9a-f]{12}", phone) else secrets.token_hex(6)
        work, saved, kept = {}, collections.OrderedDict(), []
        for part in MOUNT:
            files = [f for f in man["files"] if f["part"] == part]
            have = ph.read(part, [f["n"] for f in files])
            puts, gone, k = plan(files, lambda i: blobs["blobs/%d" % i], have)
            work[part], kept = [puts, gone], kept + k
        for n, why in kept:
            print(f"  left alone, {why}: {n[2:]}")
        if not any(p or g for p, g in work.values()) and version == man["to"] and VERSION in info_:
            ph.unmount()
            print(f"This phone already has {man['to']}. Nothing was changed.")
            return ph.run("/sbin/reboot", may_fail=True)
        if PHONE not in info_:              # before anything else: an interrupted update finds its saved files by it
            folder = [("./skeuse", {"t": "d", "u": 0, "g": 0, "m": 0o755, "d": int(time.time())}, b"")]
            line = phone.encode() + b"\n"
            ph.write({"data": (([] if ph.read("data", ["./skeuse"]) else folder) + [(PHONE, text(line), line)], [])})
        if version != man["to"] or VERSION not in info_:
            s = man["to"].encode() + b"\n"
            work["data"][0].append((VERSION, text(s), s))
        for part, (puts, gone) in work.items():
            for n, v in ph.read(part, [n for n, e, _ in puts if e["t"] != "d"] + gone).items():
                saved[part, n] = v
        added = [[part, n, content(e)] for part, (puts, _) in work.items() for n, e, _ in puts if e["t"] != "d" and (part, n) not in saved]
        path = os.path.join(a.backups, phone, time.strftime("%Y%m%d-%H%M%S") + ".tar")
        save(path, {"format": 1, "from": version, "to": man["to"], "phone": phone, "added": added}, saved)
        print(f"Saved the {len(saved)} old files on this computer.", flush=True)
        print(f"writing {sum(len(p) for p, _ in work.values())} files, removing {sum(len(g) for _, g in work.values())}...", flush=True)
        ph.write(work)                      # root first: the version, on the other volume, is the last thing written
        finish(ph, f"Updated to {man['to']}.")
    finally:
        ph.close()


def undo(a):
    ph = Phone(a.port)
    try:
        ph.check()
        got = ph.read("data", [PHONE]).get(PHONE)
        phone = got[1].decode().strip() if got else ""
        d = os.path.join(a.backups, phone)
        todo = sorted((n for n in os.listdir(d) if n.endswith(".tar")), reverse=True) if re.fullmatch(r"[0-9a-f]{12}", phone) and os.path.isdir(d) else []
        if not todo:
            stop("there is no saved update of this phone on this computer. Nothing was changed.")
        last = None
        for name in todo:               # an interrupted update leaves more than one
            with tarfile.open(os.path.join(d, name)) as t:
                man = json.loads(t.extractfile("backup.json").read())
                if last and (man["to"] != last["to"]):
                    break
                last, work = man, {p: [[], []] for p in MOUNT}
                for m in t:
                    if m.name != "backup.json":
                        part, _, n = m.name.partition("/")
                        data = t.extractfile(m).read() if m.isreg() else b""
                        work[part][0].append(("./" + n, look(m, data), data))
            for part in MOUNT:
                names = [(n, c) for p, n, c in man["added"] if p == part]
                now = ph.read(part, [n for n, _ in names])
                work[part][1] = [n for n, c in names if n in now and content(now[n][0]) == c]
            print(f"putting back {sum(len(p) for p, _ in work.values())} files, removing {sum(len(g) for _, g in work.values())}...", flush=True)
            ph.write(work)
            os.replace(os.path.join(d, name), os.path.join(d, name + ".undone"))
        finish(ph, f"The update to {last['to']} is undone.")
    finally:
        ph.close()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd")
    s.required = True
    m, b, u = s.add_parser("make"), s.add_parser("apply"), s.add_parser("undo")
    for n in ("--old", "--new", "--ios6", "--ios10", "--out"):
        m.add_argument(n, required=True)
    m.add_argument("--from", dest="old_name", required=True)
    m.add_argument("--to", dest="new_name", required=True)
    b.add_argument("--package", required=True)
    for q in (b, u):
        q.add_argument("--backups", required=True)
        q.add_argument("--port", type=int, default=6414)
    a = p.parse_args()
    {"make": make, "apply": apply, "undo": undo}[a.cmd](a)


if __name__ == "__main__":
    main()
