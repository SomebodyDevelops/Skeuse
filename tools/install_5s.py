#!/usr/bin/env python3
# Skeuse - iOS 6.1.4 on iPhone 5s (A7).
# Copyright (C) 2026  KiwiOnGit
# SPDX-License-Identifier: GPL-2.0-or-later
"""Make everything an iPhone 5s (iPhone6,1) needs for iOS 6, on Linux or macOS. EXPERIMENTAL. See tools/iphone5s/INSTALL.md.

  install_5s.py build     get Apple's firmware, make the system (work/flash) and the boot files (work/boot5s). No phone needed.
  install_5s.py flash     erase the phone and install it. Run it twice, each time with Legacy iOS Kit's SSH ramdisk menu open.
  install_5s.py update    bring a phone that runs an earlier version up to this one, with everything on it. Same SSH ramdisk menu.
  install_5s.py undo      take the last update back.
  install_5s.py boot      start iOS 6. Needed after every shutdown, with the phone in DFU mode.

Both firmware files (3.4 GB) come from Apple's servers and are checked. If you have them already: --ipsw6 FILE --ipsw10 FILE.
The tools come from Legacy iOS Kit: --legacy DIR if it is not in ~/Legacy-iOS-Kit. Nothing about your phone is sent anywhere, except
by `boot`: Apple signs the security chip firmware for each start, and for that gets the phone's ECID, as in any restore."""
import argparse, glob, hashlib, io, os, platform, re, shutil, subprocess, sys, urllib.request, zipfile
if sys.version_info < (3, 8):
    sys.exit("this needs Python 3.8 or newer")
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
FIVE = os.path.join(HERE, "iphone5s")
WORK = os.path.join(REPO, "work")
IPSW6 = ("https://secure-appldnld.apple.com/iOS6.1/091-3403.20130502.Xerz1/iPhone5,1_6.1.4_10B350_Restore.ipsw", 1037550400,
         "02f6073dbef688185f721455b795efd9501babd2976c8d2def70fdd9abadf20e")
IPSW10 = ("http://appldnld.apple.com/ios10.2.1/031-96807-20170112-6155686C-D81D-11E6-BDB8-FB01D55B5B9D/iPhone_4.0_64bit_10.2.1_14D27_Restore.ipsw",
          2343173563, "2411c0dccb0d18476d5fd65e2b2777d0afeaed12f60cc58aa4627f3281d775ec")
# only the security chip firmware is read from this one, about 5 MB
IPSW1033 = "http://appldnld.apple.com/ios10.3.3/091-23133-20170719-CA8E78E6-6977-11E7-968B-2B9100BA0AE3/iPhone_4.0_64bit_10.3.3_14G60_Restore.ipsw"
SEP = ("Firmware/all_flash/sep-firmware.n51.RELEASE.im4p", "ee02aa8723a04aa323abdc4fc7d9d24c33907ea2")
MANIFEST = ("resources/manifest/BuildManifest_iPhone6,1_10.3.3.plist", "ec28cb5939dbade38a94e8e03150389cdd166f57")
ROOT6, ROOT10 = "048-2939-001.dmg", "058-67191-028.dmg"
RELEASE = "5s-overlay-2"
OVERLAY = "skeuse-5s-overlay.tar"
UPDATE = "skeuse-5s-update.tar"            # in the same release; from the version before


def stop(m):
    sys.exit("STOP: " + m)


def digest(path, kind="sha256"):
    h = hashlib.new(kind)
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def run(*a, **k):
    if subprocess.run([str(x) for x in a], **k).returncode:
        stop(f"{os.path.basename(str(a[0]))} failed")


def fetch(url, path, sha, size=None):
    """Download with curl, which continues where a broken download stopped, then check."""
    if not os.path.exists(path):
        print(f"downloading {os.path.basename(path)}" + (f" ({size / 1e9:.1f} GB)" if size else ""), flush=True)
        part = path + ".part"
        if not (size and os.path.exists(part) and os.path.getsize(part) == size):
            run("curl", "-fL", "--retry", "5", "-C", "-", "-o", part, url)
        if digest(part) != sha:
            os.remove(part)
            stop(f"{os.path.basename(path)}: the download is damaged and was removed. Run this again.")
        os.replace(part, path)


def ipsw(given, want, name):
    if given:
        print("checking", os.path.basename(given), flush=True)
        if digest(given) != want[2]:
            stop(f"{given} is not Apple's {name}")
        return given
    path = os.path.join(WORK, "ipsw", name)
    fetch(want[0], path, want[2], want[1])
    return path


class Remote(io.RawIOBase):
    """A file on a web server, read in pieces, so that zipfile can take one member out of a large archive."""
    def __init__(self, url):
        self.url, self.pos = url, 0
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as r:
            self.size = int(r.headers["Content-Length"])

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, o, whence=0):
        self.pos = o + (0, self.pos, self.size)[whence]
        return self.pos

    def readinto(self, b):
        n = min(len(b), self.size - self.pos)
        if n <= 0:
            return 0
        q = urllib.request.Request(self.url, headers={"Range": f"bytes={self.pos}-{self.pos + n - 1}"})
        with urllib.request.urlopen(q, timeout=60) as r:
            if r.status != 206:
                raise OSError("the server sends whole files only")
            d = r.read()
        b[:len(d)] = d
        self.pos += len(d)
        return len(d)


def legacy(given):
    for d in [given] if given else [os.path.expanduser("~/Legacy-iOS-Kit"), os.path.join(REPO, "..", "Legacy-iOS-Kit"), os.path.expanduser("~/Downloads/Legacy-iOS-Kit")]:
        d = os.path.abspath(os.path.expanduser(d))
        if os.path.exists(os.path.join(d, "restore.sh")):
            arch = {"aarch64": "arm64", "amd64": "x86_64"}.get(platform.machine(), platform.machine())
            tools = os.path.join(d, "bin", "macos" if sys.platform == "darwin" else "linux/" + arch)
            for t in ("dmg", "img4", "iBoot64Patcher", "kerneldiff", "irecovery", "gaster", "tsschecker", "iproxy"):
                if not os.access(os.path.join(tools, t), os.X_OK):
                    stop(f"Legacy iOS Kit has no {t} in {tools}: update it")
            return d, tools
    stop("Legacy iOS Kit not found: give its folder with --legacy")


def member(z, name, out):
    """Unpack one file of a zip archive, unless it is there already with the right size."""
    i = z.getinfo(name)
    if not (os.path.exists(out) and os.path.getsize(out) == i.file_size):
        with z.open(i) as a, open(out + ".part", "wb") as b:
            shutil.copyfileobj(a, b, 1 << 20)
        os.replace(out + ".part", out)
    return out


def keys(name):
    with open(os.path.join(REPO, "docs", name)) as f:
        return dict(re.findall(r"^ \| (\w+) *= *(\S+)", f.read(), re.M))


def asset(given, file, option, sums, name):
    """A file of this version's release, checked."""
    path = given or os.path.join(WORK, name)
    with open(os.path.join(FIVE, "install", sums)) as f:
        want = f.read().split()[0]
    if not given and not os.path.exists(path):
        r = subprocess.run(["git", "-C", REPO, "remote", "get-url", "origin"], capture_output=True, text=True)
        m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(\.git)?$", r.stdout.strip())
        if not m:
            stop(f"get {file} from the release {RELEASE} and give it with {option}")
        fetch(f"https://github.com/{m.group(1)}/releases/download/{RELEASE}/{file}", path, want)
    elif digest(path) != want:
        stop(f"{path} does not belong to this version of the scripts")
    return path


def update(a):
    if not os.path.exists(os.path.join(FIVE, "install", "update.sha256")):
        stop(f"there is no update to {RELEASE}: it needs a new install")
    os.makedirs(WORK, exist_ok=True)
    return ["apply", "--package", asset(a.package, UPDATE, "--package", "update.sha256", RELEASE + "-update.tar")]


def build(a):
    lk, tools = legacy(a.legacy)
    env = dict(os.environ)
    if sys.platform != "darwin":
        env["LD_LIBRARY_PATH"] = os.path.join(tools, "lib")
    tmp, img, boot = os.path.join(WORK, "tmp5s"), os.path.join(WORK, "flash"), os.path.join(WORK, "boot5s")
    for d in (tmp, img, os.path.join(WORK, "ipsw")):
        os.makedirs(d, exist_ok=True)
    need = 6.5e9 + (0 if a.ipsw6 else IPSW6[1]) + (0 if a.ipsw10 else IPSW10[1])
    for d in (tmp, img, os.path.join(WORK, "ipsw")):   # what an earlier run left counts
        need -= sum(os.path.getsize(p) for p in glob.glob(os.path.join(d, "*")))
    if shutil.disk_usage(WORK).free < need:
        stop(f"not enough free space: {need / 1e9:.1f} GB more are needed")
    print("== 1/5 files")
    ov = asset(a.overlay, OVERLAY, "--overlay", "overlay.sha256", RELEASE + ".tar")
    z6 = zipfile.ZipFile(ipsw(a.ipsw6, IPSW6, "iPhone5,1_6.1.4_10B350_Restore.ipsw"))
    z10 = zipfile.ZipFile(ipsw(a.ipsw10, IPSW10, "iPhone_4.0_64bit_10.2.1_14D27_Restore.ipsw"))
    T = lambda n: os.path.join(tmp, n)
    if not (os.path.exists(T("sep-firmware.im4p")) and digest(T("sep-firmware.im4p"), "sha1") == SEP[1]):
        print("getting the security chip firmware", flush=True)
        try:
            with zipfile.ZipFile(io.BufferedReader(Remote(IPSW1033), 1 << 18)) as z:
                member(z, SEP[0], T("sep-firmware.im4p"))
        except OSError as e:
            stop(f"no answer from Apple's server ({e}). Run this again.")
    shutil.copyfile(os.path.join(lk, MANIFEST[0]), T("BuildManifest.plist"))
    for n, h in (("sep-firmware.im4p", SEP[1]), ("BuildManifest.plist", MANIFEST[1])):
        if digest(T(n), "sha1") != h:
            stop(f"{n} is not the expected file")

    print("== 2/5 unpacking Apple's systems", flush=True)
    if not os.path.exists(T("root6.hfs")):
        run(os.path.join(tools, "dmg"), "extract", member(z6, ROOT6, T("root6.dmg")), T("root6.part"),
            "-k", keys("keys_6.1.4_iPhone5,1.txt")["RootFSKey"], env=env, stdout=subprocess.DEVNULL)
        with open(T("root6.part"), "rb") as f:
            f.seek(1024)
            if f.read(2) not in (b"HX", b"H+"):
                stop("the iOS 6 system did not decrypt")
        os.replace(T("root6.part"), T("root6.hfs"))
        os.remove(T("root6.dmg"))
    member(z10, ROOT10, T("root10.dmg"))
    names = {"iBSS.im4p": r"/iBSS\.(iphone6|n51)\.RELEASE\.im4p$", "iBEC.im4p": r"/iBEC\.(iphone6|n51)\.RELEASE\.im4p$",
             "DeviceTree.im4p": r"/DeviceTree\.n51ap\.im4p$", "kernelcache": r"^kernelcache\.release\.(iphone6|n51)$"}
    for out, pattern in names.items():
        found = [n for n in z10.namelist() if re.search(pattern, n)]
        if len(found) != 1:
            stop(f"{out}: {len(found)} matches in the 10.2.1 firmware")
        member(z10, found[0], T(out))

    print("== 3/5 your key", flush=True)
    key = os.path.join(WORK, "phone-key")
    if a.pubkey:
        pub = a.pubkey
    else:   # lets boot-ui.sh in over USB; made here, never leaves this computer
        if not os.path.exists(key):
            run("ssh-keygen", "-q", "-t", "rsa", "-b", "3072", "-m", "PEM", "-N", "", "-C", "skeuse-5s", "-f", key)
        pub = key + ".pub"

    print("== 4/5 iOS 6 for the 5s (some minutes)", flush=True)
    run(sys.executable, "-I", os.path.join(FIVE, "install", "overlay5s.py"), "build", "--overlay", ov, "--ios6", T("root6.hfs"), "--ios10", T("root10.dmg"),
        "--out", img, "--pubkey", pub)

    with open(os.path.join(img, "version"), "w") as f:
        f.write(RELEASE + "\n")

    print("== 5/5 boot files", flush=True)
    k = keys("keys_10.2.1_iPhone6,1.txt")
    with open(T("keys.txt"), "w") as f:
        for n in ("iBSS", "iBEC"):
            f.write(f"{n.lower()}-10.2.1: {k[n + 'IV']}{k[n + 'Key']}\n")
    shutil.rmtree(boot + ".new", ignore_errors=True)
    run(sys.executable, "-I", os.path.join(FIVE, "boot", "build_diskboot.py"), tmp, T("kernelcache"), os.path.join(FIVE, "kernel", "n51-14D27.delta"),
        os.path.join(lk, "resources", "sshrd", "IM4M7"), T("keys.txt"), tools, boot + ".new", env=env)
    with open(os.path.join(boot + ".new", "SHA256SUMS"), "w") as f:
        for p in sorted(glob.glob(os.path.join(boot + ".new", "*.img4"))):
            f.write(f"{digest(p)}  {os.path.basename(p)}\n")
    for p in (os.path.join(FIVE, "boot", "boot-ui.sh"), os.path.join(FIVE, "boot", "sepimage.py"), T("sep-firmware.im4p"), T("BuildManifest.plist")) + (() if a.pubkey else (key,)):
        shutil.copy2(p, boot + ".new")
    if os.path.exists(os.path.join(boot, "known_hosts")):
        shutil.copy2(os.path.join(boot, "known_hosts"), boot + ".new")
    shutil.rmtree(boot, ignore_errors=True)
    os.replace(boot + ".new", boot)
    if not a.keep:
        shutil.rmtree(tmp)
    print("Ready. Nothing was done to any phone yet. Next: install_5s.py flash")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=("build", "flash", "update", "undo", "boot"))
    for n, h in (("--ipsw6", "iPhone 5 iOS 6.1.4 (iPhone5,1)"), ("--ipsw10", "iPhone 5s iOS 10.2.1 (iPhone6,1)"), ("--overlay", OVERLAY), ("--package", UPDATE),
                 ("--legacy", "Legacy iOS Kit folder"), ("--pubkey", "use this SSH public key instead of making one")):
        p.add_argument(n, help=h)
    p.add_argument("--no-cellular", action="store_true", help="flash: install without calls, texts and mobile data")
    p.add_argument("--keep", action="store_true", help="keep the unpacked Apple files (4 GB)")
    a = p.parse_args()
    if a.what == "build":
        return build(a)
    if a.what == "flash":
        os.execv("/bin/bash", ["bash", os.path.join(HERE, "flash_skeuse_5s.sh")] + (["--no-cellular"] if a.no_cellular else []))
    if a.what in ("update", "undo"):
        os.execv(sys.executable, [sys.executable, "-I", os.path.join(FIVE, "install", "update5s.py")] + (update(a) if a.what == "update" else ["undo"]) +
                 ["--backups", os.path.join(WORK, "updates")])
    if not os.path.exists(os.path.join(WORK, "boot5s", "boot-ui.sh")):
        stop("no boot files: run install_5s.py build")
    shutil.copy2(os.path.join(FIVE, "boot", "boot-ui.sh"), os.path.join(WORK, "boot5s"))   # fixes arrive with git pull, without a new build
    os.environ["LEGACY_DIR"] = legacy(a.legacy)[0]
    os.execv("/bin/bash", ["bash", os.path.join(WORK, "boot5s", "boot-ui.sh"), "boot"])


if __name__ == "__main__":
    main()
