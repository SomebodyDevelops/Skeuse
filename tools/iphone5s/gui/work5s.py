# Skeuse - iOS 6.1.4 on iPhone 5s (A7): the work behind the window. Runs the same commands as in INSTALL.md and answers their questions.
# Copyright (C) 2026  KiwiOnGit
# SPDX-License-Identifier: GPL-2.0-or-later
# Based on Skeuse Manager (github.com/KiwiOnGit/SkeuseManager), GPL-2.0-or-later.
import glob, json, os, platform, re, select, shlex, shutil, signal, subprocess, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WORK = os.path.join(REPO, "work")
LOGS = os.path.join(WORK, "logs")
INSTALLER = os.path.join(REPO, "tools", "install_5s.py")
MAC = sys.platform == "darwin"
KIT_URL = "https://github.com/LukeZGD/Legacy-iOS-Kit.git"
KIT_HOME = os.path.expanduser("~/Legacy-iOS-Kit")

# key, title, description, parts
STEPS = [
    ("prepare", "Get ready", "Tools and free space", [("tools", "Check this computer"), ("kit", "Legacy iOS Kit")]),
    ("build", "Make iOS 6", "Downloads 3.4 GB from Apple", [("files", "Download and check"), ("unpack", "Unpack Apple's systems"),
     ("system", "Make iOS 6 for the 5s"), ("bootfiles", "Make the start files")]),
    ("connect1", "Connect the phone", "DFU mode", [("dfu", "DFU mode"), ("ramdisk", "Start the helper system")]),
    ("erase", "Save and erase", "Modem files, new partitions", [("modem", "Save the modem files"), ("erase", "Erase the phone")]),
    ("connect2", "Connect again", "DFU mode, a second time", [("dfu", "DFU mode"), ("ramdisk", "Start the helper system")]),
    ("install", "Install iOS 6", "Copies the system", [("copy", "Copy iOS 6 and check it"), ("phone", "Calls and mobile data"), ("verify", "Check the disk")]),
    ("boot", "Start iOS 6", "Once more in DFU mode", [("dfu", "DFU mode"), ("start", "Start it"), ("sep", "Security chip and home screen")]),
]
KEYS = [s[0] for s in STEPS]
UPDATE = [
    STEPS[0],
    ("connect", "Connect the phone", "DFU mode", [("dfu", "DFU mode"), ("ramdisk", "Start the helper system")]),
    ("update", "Update", "Everything on it stays", [("compare", "Check the phone"), ("save", "Save the old files"), ("write", "Write the new files"), ("verify", "Check the disk")]),
    STEPS[-1],
]


class Cancelled(Exception):
    pass


class StepError(Exception):
    pass


class State(dict):
    """Where the last run stopped. The demo never writes it."""
    def __init__(self, path):
        super().__init__()
        self.path = path
        try:
            with open(path) as f:
                self.update(json.load(f))
        except (OSError, ValueError, TypeError):
            pass

    def set(self, k, v):
        self[k] = v
        if self.path:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".new", "w") as f:
                json.dump(self, f, indent=1)
            os.replace(self.path + ".new", self.path)


def clean(s):
    """What may be shown and logged: no escape codes, no numbers that identify the phone, no home folder."""
    s = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", s).replace("\x07", "").rstrip()
    s = re.sub(r"(?i)\b(ECID|UDID|SRNM|IMEI|MEID|SNON|NONC|APNONCE|SEPNONCE|serial(?: number)?)(\W{1,4})[0-9a-f][0-9a-fx-]{7,}", r"\1\2***", s)
    s = re.sub(r"(?i)\b(SRNM|serial(?: number)?)(\s*[:=]\W{0,3})[0-9a-z]{8,}", r"\1\2***", s)
    s = re.sub(r"\b(0x)?(?=[0-9a-fA-F]*\d)[0-9a-fA-F]{40}\b|\b0x[0-9a-fA-F]{9,}\b|\b\d{12,}\b", "***", s)
    s = re.sub(r"\b[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b", "***", s)
    return s.replace(os.path.expanduser("~"), "~")


def kit_ok(d):
    return bool(d) and os.path.isfile(os.path.join(d, "restore.sh")) and os.path.isdir(os.path.join(d, "resources"))


def find_kit(given=None):
    for d in (given, KIT_HOME, os.path.join(REPO, "..", "Legacy-iOS-Kit"), os.path.expanduser("~/Downloads/Legacy-iOS-Kit")):
        if kit_ok(d):
            return os.path.abspath(d)
    return None


def tools_dir(kit):
    arch = {"aarch64": "arm64", "amd64": "x86_64"}.get(platform.machine(), platform.machine())
    return os.path.join(kit, "bin", "macos" if MAC else "linux/" + arch)


def environment():
    env = dict(os.environ, TERM="xterm", PYTHONUNBUFFERED="1")
    env["PATH"] = os.pathsep.join([os.path.dirname(sys.executable), env.get("PATH", ""), "/usr/bin", "/bin", "/usr/sbin", "/sbin"])
    return env


# On a Mac, a process with a window must not fork: Tk's part in the copy can crash it. Python uses posix_spawn instead when it gets a full path,
# close_fds=False, no cwd and no new session, so this small program does the last two. ssh also needs the controlling terminal to ask for a password.
TTY = ("import fcntl,os,sys,termios; os.setsid(); fcntl.ioctl(0,termios.TIOCSCTTY,0); d=sys.argv[1]; d and os.chdir(d); "
       "os.execvp(sys.argv[2],sys.argv[2:])")


CURL = re.compile(r"^\s*(\d{1,3})\s+[\d.]+[kMGT]?\s")   # a line of curl's progress table


def ask(cmd, timeout, env=None):
    """What a short command prints, or '' when it fails to answer."""
    env = env or environment()
    try:
        return subprocess.run([shutil.which(cmd[0], path=env["PATH"]) or cmd[0]] + cmd[1:], env=env, close_fds=False, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace", timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


class Proc:
    """A command on a terminal of its own: prints live, can be answered and stopped."""
    def __init__(self, cmd, cwd=None, env=None):
        import fcntl, pty, struct, termios
        m, s = pty.openpty()
        fcntl.ioctl(s, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 200, 0, 0))
        self.p = subprocess.Popen([sys.executable, "-I", "-c", TTY, cwd or ""] + cmd, env=env or environment(), stdin=s, stdout=s, stderr=s, close_fds=False)
        os.close(s)
        self.m, self.lines, self.open = m, [], True

    def send(self, text):
        try:
            os.write(self.m, text.encode())
        except OSError:
            pass

    def pump(self, on_line, on_prompt, cancel, until=None):
        """Read until the end (gives the exit code) or until until() is true (gives None). A prompt is text without a line end, then silence."""
        buf, seen, idle = b"", None, 0.0
        while True:
            if cancel.is_set():
                raise Cancelled()
            if until and until():
                return None
            data = b""
            if select.select([self.m], [], [], 0.1)[0]:
                try:
                    data = os.read(self.m, 65536)
                except OSError:   # Linux reports the end this way
                    data = b""
                if not data:
                    if self.p.poll() is None:
                        time.sleep(0.05)
                        continue
                    break
                buf += data
                parts = re.split(rb"[\r\n]+", buf)
                buf = parts.pop()
                for raw in parts:
                    self._line(raw, on_line)
            elif self.p.poll() is not None:
                break
            if buf.strip():
                if buf != seen:
                    seen, idle = buf, time.time()
                elif time.time() - idle > 0.6:
                    raw, buf, seen = buf, b"", None
                    text = raw.decode("utf-8", "replace")
                    if CURL.match(text):     # curl ends its progress line only when it writes the next one, a second later
                        self._line(raw, on_line)
                    else:
                        on_prompt(re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text).strip())
        self._line(buf, on_line)
        self.close()
        return self.p.wait()

    def _line(self, raw, on_line):
        s = clean(raw.decode("utf-8", "replace"))
        if s.strip():
            self.lines = self.lines[-400:] + [s]
            on_line(s)

    def close(self):
        if self.open:
            self.open = False
            os.close(self.m)

    def kill(self):
        for sig, wait in ((signal.SIGINT, 5), (signal.SIGTERM, 3), (signal.SIGKILL, 1)):
            if self.p.poll() is not None:
                break
            try:
                os.killpg(self.p.pid, sig)
                self.p.wait(wait)
            except (OSError, subprocess.TimeoutExpired):
                pass
        self.close()


class Real:
    """The real commands and the real phone."""
    demo = False
    remote = ""

    def __init__(self, state):
        self.state = state
        self.link = None

    def build(self):
        cmd = [sys.executable, INSTALLER, "build", "--legacy", self.kit()]
        for k in ("ipsw6", "ipsw10"):
            if self.state.get(k):
                cmd += ["--" + k, self.state[k]]
        return cmd

    def flash(self):
        return [sys.executable, INSTALLER, "flash"] + ([] if self.state.get("cellular", True) else ["--no-cellular"])

    def update(self, undo):
        return [sys.executable, INSTALLER, "undo" if undo else "update"]

    def can_update(self):
        """'' or the version that this phone can be brought to."""
        new = release()
        return new if update_id() and self.can_boot() == "yes" and not self.state.get("startfiles") and self.state.get("version") != new else ""

    def can_undo(self):
        return bool(glob.glob(os.path.join(WORK, "updates", "*", "*.tar")))

    def boot(self):
        if self.state.get("startfiles"):
            return ["env", "LEGACY_DIR=" + self.kit(), "bash", os.path.join(self.state["startfiles"], "boot-ui.sh"), "boot"]
        return [sys.executable, INSTALLER, "boot", "--legacy", self.kit()]

    def kit(self):
        d = find_kit(self.state.get("kit"))
        if not d:
            raise StepError("Legacy iOS Kit is missing. Start again from the first step.")
        if " " not in d:
            return d
        if not self.link:   # Legacy iOS Kit does not work in a folder with a space in its path
            self.link = os.path.join(tempfile.mkdtemp(prefix="skeuse5s.", dir="/tmp"), "kit")
            os.symlink(d, self.link)
        return self.link

    def ramdisk(self):
        d = self.kit()
        return ["bash", os.path.join(d, "restore.sh"), "--no-version-check", "--no-color", "--old-menu", "--sshrd"], d

    def mode(self):
        """'DFU', 'Recovery', ... or '' without a phone."""
        t = tools_dir(self.kit())
        env = environment()
        if not MAC:
            env["LD_LIBRARY_PATH"] = os.path.join(t, "lib")
        m = re.search(r"^MODE: (\S+)", ask([os.path.join(t, "irecovery"), "-q"], 4, env), re.M)
        return m.group(1) if m else ""

    def dfu_hint(self, seconds):
        pass

    def built(self):
        return self.state.get("built") == overlay_id() and all(
            os.path.exists(os.path.join(WORK, p)) for p in ("flash/root.tar", "flash/data.tar", "flash/manifest.txt", "boot5s/boot-ui.sh"))

    def can_boot(self):
        """'yes' after an install with this window or with start files chosen in Settings, 'maybe' when the files are there from the terminal."""
        if self.state.get("startfiles"):
            return "yes" if os.path.exists(os.path.join(self.state["startfiles"], "boot-ui.sh")) else ""
        if not os.path.exists(os.path.join(WORK, "boot5s", "boot-ui.sh")):
            return ""
        return "yes" if self.state.get("installed") else "" if self.state.get("step") else "maybe"

    def close(self):
        if self.link:
            shutil.rmtree(os.path.dirname(self.link), ignore_errors=True)
            self.link = None


class Remote(Real):
    """The phone is plugged into another computer, which has start files: "Boot my phone" runs there over ssh, with a key. Never installs."""
    SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8"]

    def __init__(self, where):
        super().__init__(State(None))
        self.remote, _, folder = where.partition(":")
        if not self.remote or self.remote.startswith("-") or not folder:
            raise SystemExit("usage: launch.sh --ssh USER@COMPUTER:FOLDER   (the folder with boot-ui.sh)")
        self.folder = shlex.quote(folder)

    def boot(self):
        return self.SSH + ["-tt", self.remote, f"cd {self.folder} && exec bash ./boot-ui.sh boot"]

    def kit(self):
        return ""

    def mode(self):
        find = ('for i in "$HOME/surrealra1n/bin/irecovery" "$HOME/Legacy-iOS-Kit/bin/linux/$(uname -m)/irecovery" "$HOME/Legacy-iOS-Kit/bin/macos/irecovery" '
                'irecovery; do command -v "$i" >/dev/null && exec "$i" -q; done')
        m = re.search(r"^MODE: (\S+)", ask(self.SSH + [self.remote, find], 12), re.M)
        return m.group(1) if m else ""

    def can_boot(self):
        return "yes"

    def can_update(self):
        return ""

    def can_undo(self):
        return False


class Demo(Real):
    """A pretend phone: replays what the commands print. Nothing is downloaded, written or sent to a phone."""
    demo = True

    def __init__(self, state):
        super().__init__(state)
        self.held = 0

    def tool(self, what):
        return [sys.executable, os.path.join(HERE, "demo5s.py"), what] + ([] if self.state.get("cellular", True) else ["--no-cellular"])

    def build(self):
        return self.tool("build")

    def flash(self):
        self.runs = getattr(self, "runs", 0) + 1
        return self.tool("flash1" if self.runs == 1 else "flash2")

    def boot(self):
        return self.tool("boot")

    def update(self, undo):
        return self.tool("undo" if undo else "update")

    def can_update(self):
        return "a newer version" if self.state.get("installed") and not self.state.get("version") else ""

    def can_undo(self):
        return bool(self.state.get("version"))

    def kit(self):
        return "/demo"

    def ramdisk(self):
        return self.tool("ramdisk"), None

    def mode(self):
        return "DFU" if self.held >= 14 else ""

    def dfu_hint(self, seconds):
        self.held = seconds

    def built(self):
        return False

    def can_boot(self):
        return "yes" if self.state.get("installed") else ""


def overlay_id(name="overlay.sha256"):
    try:
        with open(os.path.join(REPO, "tools", "iphone5s", "install", name)) as f:
            return f.read().split()[0]
    except (OSError, IndexError):
        return ""


def update_id():
    return overlay_id("update.sha256")


def release():
    with open(INSTALLER) as f:
        return re.search(r'^RELEASE = "([^"]+)"', f.read(), re.M).group(1)


class Quiet:
    """Says when to replug while gaster works. On Linux it asks for that itself; on a Mac it only waits, so silence counts as asking."""
    def __init__(self, ui):
        self.ui, self.since, self.shown = ui, 0.0, 0.0     # shown: since when
        self.stuck = False

    def line(self, s):
        if re.search(r"Unplug and replug the device now|REPLUG THE CABLE NOW", s):
            self.show()
        elif self.since:
            self.since = time.time()

    def begin(self):
        self.since = time.time()

    def end(self):
        self.since, self.shown, self.stuck = 0.0, 0.0, False
        self.ui.replug(False)

    def tick(self, limit=15):
        if self.since and time.time() - self.since > limit:
            self.show()
        if self.shown and not self.stuck and time.time() - self.shown > 30:   # the phone is gone from USB: seen once on a real one
            self.stuck = True
            self.ui.log("(still nothing: the window says how to start over)")
            self.ui.replug(True, True)
        return False

    def show(self):
        if not self.shown:
            self.shown = time.time()
            self.ui.log("(the window asks to replug the cable)")
            self.ui.replug(True)


class Pipeline(threading.Thread):
    """Runs the steps. ui: log, step, sub, progress, replug, critical, confirm, message, question, dfu, finished."""
    def __init__(self, ui, state, back, first=0, mode="install"):
        super().__init__(daemon=True)
        self.ui, self.state, self.back = ui, state, back
        self.cancel = threading.Event()
        self.mode, self.only_boot = mode, mode == "boot"      # install, boot, update or undo
        self.steps = UPDATE if mode in ("update", "undo") else STEPS
        self.first = KEYS.index("boot") if self.only_boot else first
        self.rd = self.rd_thread = None
        self.ready = False      # said that the phone is prepared
        self.agreed = False     # said yes to erasing in this run
        self.proc = None

    # ------------------------------------------------------------ running
    def run(self):
        result, text = "done", ""
        try:
            i = self.first
            while i < len(self.steps):
                if self.cancel.is_set():
                    raise Cancelled()
                self.ui.step(i)
                try:
                    jump = getattr(self, "do_" + self.steps[i][0])()
                except StepError as e:
                    self.ui.critical(False)
                    self.ui.replug(False)
                    self.stop_ramdisk()
                    self.ui.log("FAILED: " + str(e))
                    if not self.ui.confirm("That didn't work", str(e), "Try again", "Stop"):
                        raise Cancelled()
                    if self.steps[i][0] in ("erase", "install", "update"):   # these need the helper system again
                        i -= 1
                    continue
                i = KEYS.index(jump) if jump else i + 1
        except Cancelled:
            result = "stopped"
        except Exception as e:   # noqa: BLE001 - shown to the person
            result, text = "failed", f"{type(e).__name__}: {e}"
        finally:
            self.stop_ramdisk()
            self.back.close()
        self.ui.finished(result, clean(text))

    def command(self, cmd, on_line=None, on_prompt=None, cwd=None, tick=None):
        self.proc = p = Proc(cmd, cwd=cwd)

        def line(s):
            if not re.match(r"^\s*(\d{1,3}\s+[\d.]+[kMG]?\s|% Total|Dload)", s) and not re.match(r"^\s*--:--|^\s*Dload", s):
                self.ui.log(s)
            if on_line:
                on_line(s)
        try:
            rc = p.pump(line, on_prompt or (lambda t: self.ui.log(clean(t))), self.cancel, tick)
        except BaseException:
            p.kill()
            raise
        finally:
            self.proc = None
        return rc, p.lines

    def fail(self, lines, what):
        """The command's own last words are the best explanation."""
        tail = [s.strip() for s in lines if s.strip() and not re.match(r"^\s*(\d{1,3}\s+[\d.]+[kMG]?\s|% Total|Dload|--:--)", s)][-5:]
        raise StepError(what + "\n\n" + "\n".join(tail))

    # ------------------------------------------------------------ steps
    def do_prepare(self):
        self.ui.sub("tools")
        if self.back.demo:
            time.sleep(1.2)
            self.ui.sub("kit")
            time.sleep(1.2)
            return
        missing = [c for c in ("bash", "curl", "git", "ssh", "ssh-keygen", "xxd", "zip", "unzip", "perl", "nc", "script") if not shutil.which(c, path=environment()["PATH"])]
        if MAC and not ask(["xcode-select", "-p"], 10).strip():
            raise StepError("Apple's command line tools are missing. Open Terminal, run  xcode-select --install , wait until it is done, then try again.")
        if missing:
            raise StepError("These programs are missing on this computer: " + ", ".join(missing) + ". Install them, then try again.")
        self.ui.sub("kit")
        if not find_kit(self.state.get("kit")):
            if not self.ui.confirm("Get Legacy iOS Kit?", "Its tools start the helper system on the phone. It comes from github.com/LukeZGD/Legacy-iOS-Kit "
                                   "and goes into the folder Legacy-iOS-Kit in your home folder.", "Download", "Stop"):
                raise Cancelled()
            if os.path.exists(KIT_HOME):
                raise StepError("The folder Legacy-iOS-Kit in your home folder is not complete. Move it away, then try again.")
            self.ui.progress(None, "Downloading Legacy iOS Kit...")
            part = KIT_HOME + ".part"
            shutil.rmtree(part, ignore_errors=True)
            rc, out = self.command(["git", "clone", "--progress", "--depth", "1", KIT_URL, part])
            if rc or not kit_ok(part):
                shutil.rmtree(part, ignore_errors=True)
                self.fail(out, "Legacy iOS Kit could not be downloaded.")
            os.replace(part, KIT_HOME)

    def do_build(self):
        if self.back.built():
            self.ui.log("iOS 6 for the 5s was already made with this version.")
            return
        name = [""]

        def line(s):
            m = re.match(r"== (\d)/5", s)
            if m:
                self.ui.sub({"1": "files", "2": "unpack", "3": "system", "4": "system", "5": "bootfiles"}[m.group(1)])
                self.ui.progress(None, {"1": "Checking the files...", "2": "Unpacking...", "5": "Almost done..."}.get(m.group(1), "This takes a few minutes..."))
                return
            m = re.match(r"(?:downloading|checking) (.+)", s)
            if m:
                name[0] = m.group(1)
                self.ui.progress(None, s[0].upper() + s[1:] + "...")
                return
            m = CURL.match(s)
            if m and name[0]:
                f = s.split()
                left = f", {f[10]} left" if len(f) == 12 and f[10][0].isdigit() else ""
                self.ui.progress(int(m.group(1)), f"Downloading {name[0]}{left}")
                return
            m = re.match(r"\s*root: (\d+) of (\d+)", s)
            if m:
                self.ui.progress(100 * int(m.group(1)) // int(m.group(2)), f"File {int(m.group(1)):,} of {int(m.group(2)):,}")
        rc, out = self.command(self.back.build(), line)
        if rc or not any("Ready. Nothing was done to any phone yet" in s for s in out):
            self.fail(out, "iOS 6 could not be made. Nothing was done to the phone.")
        self.state.set("built", overlay_id())
        self.state.set("step", KEYS.index("connect1"))

    def do_connect1(self):
        if not self.ready and not self.ui.confirm("Is the phone ready?", "This is what the phone needs before you go on:\n\n"
                               "•  It is an iPhone 5s A1433, A1453 or A1533 (iPhone6,1), on iOS 12.\n"
                               "•  Find My iPhone is off, and iCloud is signed out.\n"
                               "•  Everything you want to keep is backed up.\n\n"
                               "Nothing is erased yet: you are asked once more before that.", "It's ready", "Stop"):
            raise Cancelled()
        self.ready = True
        self.connect()

    def do_connect(self):
        if not self.ready and not self.ui.confirm("Is the phone ready?", "Your apps, photos, messages and settings stay on the phone. Still, back up what you can't lose.\n\n"
                               "•  It runs iOS 6 from this installer.\n"
                               "•  Its battery is at least half full.\n"
                               "•  It is turned off with the slider.\n"
                               "•  The cable is a good one: the connection must not drop.", "It's ready", "Stop"):
            raise Cancelled()
        self.ready = True
        self.connect()

    def do_update(self):
        undo = self.mode == "undo"
        ok = [False]

        def line(s):
            for text, sub, msg in (("The phone has", "compare", "Comparing the files..."), ("Saved the", "save", "Saved."),
                                   ("writing ", "write", "Writing..."), ("putting back", "write", "Putting the old files back...")):
                if s.startswith(text):
                    self.ui.sub(sub)
                    self.ui.progress(None, msg)
                    if sub == "write":
                        self.ui.critical(True)
                        self.written = True
            if s.startswith("checking the phone's disk"):
                self.ui.sub("verify" if self.written else "compare")
                self.ui.progress(None, "Checking the disk...")
            if s.startswith(("Updated to", "This phone already has", "The update to")):
                ok[0] = True

        def prompt(t):
            if re.search(r"password:$", t, re.I):
                self.proc.send("alpine\n")   # the helper system's fixed password, not a secret
            else:
                self.ui.log(clean(t))
        self.written = False
        self.ui.sub("compare")
        self.ui.progress(None, "Checking the phone...")
        rc, out = self.command(self.back.update(undo), line, prompt)
        self.ui.critical(False)
        if rc or not ok[0]:
            self.fail(out, "The last update was not taken back." if undo else "The phone was not updated.")
        self.state.set("version", None if undo else release())
        self.stop_ramdisk()

    def do_connect2(self):
        self.connect()

    def dfu(self, again=False):
        self.ui.sub("dfu")
        self.ui.progress(None, "Waiting for DFU mode...")
        self.back.held = 0
        if again or self.back.mode() != "DFU":
            while True:
                r = self.ui.dfu(self.back, again)
                if r == "ok":
                    break
                if r == "cancel":
                    raise Cancelled()

    def connect(self):
        """DFU mode, then Legacy iOS Kit's SSH ramdisk. Its process stays alive: it holds the connection to the phone."""
        self.stop_ramdisk()
        self.dfu()
        for attempt in (1, 2):   # the first ever start may only set the kit up and end
            self.ui.sub("ramdisk")
            self.ui.progress(None, "Starting the helper system. The first time, a few files come from Apple...")
            if self.start_ramdisk():
                self.ui.replug(False)
                self.ui.progress(100, "The helper system runs.")
                return
        raise StepError("Legacy iOS Kit ended before the helper system was up.")

    def start_ramdisk(self):
        cmd, cwd = self.back.ramdisk()
        self.rd = rd = Proc(cmd, cwd=cwd)
        self.rd_exit, up, setup = None, [False], [False]
        quiet = Quiet(self.ui)

        def line(s):
            self.ui.log(s)
            m = re.search(r"\b(\d+)\) Exit\b", s)
            if m:
                self.rd_exit = m.group(1)
            quiet.line(s)
            if "Install script done" in s:
                setup[0] = True
            elif "to pwnDFU mode" in s:
                quiet.begin()
                self.ui.progress(None, "Getting into the phone. This can take a minute...")
            elif "in pwned DFU mode" in s or "Entering pwned recovery" in s:
                quiet.end()
            elif "Booting, please wait" in s:
                self.ui.progress(None, "Sending the helper system to the phone...")
            elif "Waiting for device" in s:
                quiet.begin()
                self.ui.progress(None, "Waiting for the phone to answer...")

        def prompt(t):
            self.ui.log(clean(t))
            if t.endswith("#?"):          # the ramdisk's menu: everything is up
                up[0] = True
            elif "Y for iOS 12" in t:
                rd.send("y\n")
            elif "Press Enter" in t:
                rd.send("\n")
            elif re.search(r"password.*:$", t, re.I):
                rd.send((self.ui.question("Your computer's password", "Legacy iOS Kit asks for the password of your user on this computer (sudo). "
                                          "It goes only to that program and is not saved.", True) or "") + "\n")
            elif re.search(r"\([Yy]/[Nn]\)", t):
                rd.send("y\n" if self.ui.confirm("Legacy iOS Kit asks", clean(t), "Yes", "No") else "n\n")
        t0 = time.time()
        try:
            rc = rd.pump(line, prompt, self.cancel, lambda: quiet.tick() or up[0] or time.time() - t0 > 1500)
        except BaseException:
            self.rd = None
            rd.kill()
            raise
        if up[0]:
            # keep reading, or the program stops when the terminal is full
            self.rd_stop = threading.Event()

            def drain():
                try:
                    rd.pump(lambda s: None, lambda t: None, self.rd_stop)
                except Cancelled:
                    pass
            self.rd_thread = threading.Thread(target=drain, daemon=True)
            self.rd_thread.start()
            return True
        self.rd = None
        rd.kill()
        if rc == 0 and setup[0]:
            return False
        self.fail(rd.lines, "The helper system did not start. Put the phone in DFU mode again, then try once more." if rc is not None else
                  "The phone did not answer in time. Put it in DFU mode again, then try once more.")

    def stop_ramdisk(self):
        """Leave the kit's menu properly, so that it cleans up behind itself (its port, and Finder's phone detection)."""
        rd, self.rd = self.rd, None
        if not rd:
            return
        if self.rd_exit and rd.p.poll() is None:
            rd.send(self.rd_exit + "\n")
            try:
                rd.p.wait(6)
            except subprocess.TimeoutExpired:
                pass
        self.rd_stop.set()
        self.rd_thread.join(2)
        rd.kill()

    def flash(self):
        """tools/flash_skeuse_5s.sh. Gives 'erased' after its first run and 'installed' after its second."""
        got = [None]
        declined = [False]

        def line(s):
            for text, sub, msg in (("Saving this phone's modem files", "modem", "Reading the modem files twice (50 MB each)..."),
                                   ("Saved and compared", "erase", "Saved."),
                                   ("writing root.tar", "copy", "Copying iOS 6 (2.5 GB). This takes several minutes..."),
                                   ("writing data.tar", "copy", "Copying the rest..."),
                                   ("writing the modem files", "phone", "Putting the modem files back..."),
                                   ("unmounted", "verify", "Checking the disk...")):
                if s.startswith(text):
                    self.ui.sub(sub)
                    self.ui.progress(None, msg)
            if s.startswith("New partitions written"):
                got[0] = "erased"
            elif s.startswith("Installed."):
                got[0] = "installed"

        def prompt(t):
            if re.search(r"password:$", t, re.I):
                self.proc.send("alpine\n")   # the helper system's fixed password, not a secret
            elif t.startswith("Type ERASE to continue"):
                if not self.agreed:
                    saved = "The modem files are saved.\n\n" if self.state.get("cellular", True) else ""
                    self.agreed = self.ui.confirm("Erase the whole phone?", saved + "This deletes iOS 12, every app and all data, and makes the phone iOS 6 only. "
                                                  "It can't be undone: to go back, you restore iOS 12.", "Erase my phone", "Stop", True)
                if self.agreed:
                    self.ui.critical(True)
                    self.ui.progress(None, "Erasing...")
                    self.proc.send("ERASE\n")
                else:
                    declined[0] = True
                    self.proc.send("no\n")
            else:
                self.ui.log(clean(t))
        self.ui.progress(None, "Checking the phone...")
        rc, out = self.command(self.back.flash(), line, prompt)
        self.ui.critical(False)
        if declined[0]:
            raise Cancelled()
        if rc or not got[0]:
            self.fail(out, "The phone was not finished.")
        self.stop_ramdisk()
        return got[0]

    def do_erase(self):
        if self.flash() == "installed":   # the phone was erased in an earlier run
            return self.installed()
        self.state.set("step", KEYS.index("connect2"))

    def do_install(self):
        self.ui.sub("copy")
        if self.flash() == "erased":
            return "connect2"
        return self.installed()

    def installed(self):
        self.state.set("installed", True)
        self.state.set("version", release())
        self.state.set("step", KEYS.index("boot"))
        return "boot"

    def do_boot(self):
        if self.only_boot and not self.back.demo and not self.back.remote and not find_kit(self.state.get("kit")):
            self.do_prepare()
        self.dfu()
        self.ui.sub("start")
        self.ui.progress(None, "Starting iOS 6...")

        quiet = Quiet(self.ui)

        def line(s):
            quiet.line(s)
            if s.startswith("==> gaster"):
                quiet.begin()
                self.ui.progress(None, "Getting into the phone. This can take a minute...")
            elif s.startswith("==> "):
                quiet.end()
                self.ui.progress(None, s[4:] + ("" if s.endswith(")") else "..."))
                if s.startswith("==> Waiting for iOS 6"):
                    self.ui.sub("sep")
                elif s.startswith("==> Done"):
                    self.ui.progress(100, "iOS 6 runs.")
        rc, out = self.command(self.back.boot(), line, tick=quiet.tick)
        self.ui.replug(False)
        if rc or not any(s.startswith("==> Done") for s in out):
            self.fail(out, "iOS 6 did not start. Put the phone in DFU mode again, then try once more.")
        self.state.set("step", 0)
        self.state.set("installed", True)
