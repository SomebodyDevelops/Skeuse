# Skeuse - iOS 6.1.4 on iPhone 5s (A7): a pretend phone for the window's demo.
# Copyright (C) 2026  KiwiOnGit
# SPDX-License-Identifier: GPL-2.0-or-later
# Prints what the real commands print, faster, and waits for the same answers. It opens no file and no connection.
import sys, time

what, cell = sys.argv[1], "--no-cellular" not in sys.argv


def say(s, wait=0.35):
    print(s, flush=True)
    time.sleep(wait)


def ask(s):
    print(s, end="", flush=True)
    return sys.stdin.readline().strip()


def download(name, size):
    say(f"downloading {name} ({size})")
    say("  % Total    % Received % Xferd  Average Speed   Time    Time     Time  Current", 0)
    for n in range(0, 101, 4):
        print(f"\r{n:3d} 1000M  {n:3d} {n * 10:4d}M    0     0  25.0M      0  0:00:40  0:00:{n * 4 // 10:02d}  0:00:{40 - n * 4 // 10:02d} 25.0M", end="", flush=True)
        time.sleep(0.12)
    say("", 0)


def build():
    say("== 1/5 files")
    download("5s-overlay-2.tar", "0.0 GB")
    download("iPhone5,1_6.1.4_10B350_Restore.ipsw", "1.0 GB")
    download("iPhone_4.0_64bit_10.2.1_14D27_Restore.ipsw", "2.3 GB")
    say("getting the security chip firmware", 1)
    say("== 2/5 unpacking Apple's systems", 3)
    say("== 3/5 your key", 1)
    say("== 4/5 iOS 6 for the 5s (some minutes)", 1)
    say("reading Apple's disk images ...", 1)
    for n in range(10000, 60000, 10000):
        say(f"  root: {n} of 59016", 0.9)
    say("root.tar entries=59016 bytes=2546319360")
    say("data.tar entries=162 bytes=191313920")
    say("== 5/5 boot files")
    for n, k, b in (("iBSS.img4", "ibss", 164889), ("iBEC.img4", "ibec", 627737), ("DeviceTree.img4", "rdtr", 107951), ("Kernel-ui.img4", "rkrn", 11955740)):
        say(f"{n:22s} {k}  {b:8d} bytes, reads back identical")
    say("Ready. Nothing was done to any phone yet. Next: install_5s.py flash")


def ramdisk():
    say(" *** Legacy iOS Kit ***")
    say("[Log] Finding device in DFU mode...")
    say("[Log] Found device in DFU mode.")
    say("[Input] Version Select Option", 0)
    say("* iOS 12 SSH Ramdisk is selected by default and is recommended.", 0)
    ask("[Input] Select Y for iOS 12, N for iOS 8 (Y/n): ")
    for c in ("iBSS", "iBEC", "DeviceTree", "Kernelcache", "Trustcache", "RestoreRamdisk"):
        say("[Log] " + c, 0.3)
    say("[Log] Placing device to pwnDFU mode using gaster", 2)
    say("Unplug and replug the device now (at least 2 times)", 5)
    say("[Log] Found device in pwned DFU mode.")
    say("[Log] Entering pwned recovery mode... (Attempt 1 of 3)", 1)
    say("[Log] Booting, please wait...", 3)
    say("[Log] Waiting for device...", 2)
    say("* SSH Ramdisk Menu", 0)
    say("1) Connect to SSH  2) Dump Blobs  3) Reboot Device  4) Exit", 0)
    ask("#? ")


def erase():
    print("\nThis ERASES THE WHOLE PHONE (every OS and all data) and makes it iOS 6 only.")
    if ask("Type ERASE to continue: ") != "ERASE":
        say("cancelled, nothing was changed")
        sys.exit(1)


def flash(run):
    say("Connecting to the SSH ramdisk on port 6414. Its password is: alpine")
    ask("root@127.0.0.1's password: ")
    say("")
    say("GPT state: " + ("stock" if run == 1 else "clean"), 1)
    if run == 1:
        if cell:
            say("Saving this phone's modem files (50 MB)...", 3)
            say("Saved and compared: work/modem/Mav7Mav8.tar. It works on this phone only; do not share it.")
        erase()
        time.sleep(2)
        say("New partitions written and read back. The phone restarts now and shows nothing useful: put it in DFU mode, start the SSH ramdisk again and run this once more.")
        return
    say("Second run: writes the system.")
    erase()
    say("writing root.tar (2.4G)...", 6)
    say("writing data.tar...", 2)
    say("root entries 59016 (tar 59016), data entries 162 (tar 162)")
    if cell:
        say("writing the modem files and turning the phone service on...", 2)
        say("phone service: on")
    say("unmounted", 2)
    say("** The volume SkeuSE_Root appears to be OK.")
    say("** The volume Data appears to be OK.")
    say("Installed. The phone restarts now. Put it in DFU mode and run work/boot5s/boot-ui.sh boot")


def update(undo):
    say("Connecting to the SSH ramdisk on port 6414. Its password is: alpine")
    ask("root@127.0.0.1's password: ")
    say("")
    say("checking the phone's disk...", 2)
    if undo:
        say("putting back 3 files, removing 3...", 2)
    else:
        say("The phone has 5s-overlay-2. Comparing...", 2)
        say("Saved the 3 old files on this computer.", 1)
        say("writing 6 files, removing 0...", 2)
    say("checking the phone's disk...", 2)
    say(("The update to 5s-overlay-3 is undone." if undo else "Updated to 5s-overlay-3.") + " The phone restarts now. Put it in DFU mode and start iOS 6 as usual.")


def boot():
    say("==> gaster (it will tell you when to replug)", 2)
    say("  >>> REPLUG THE CABLE NOW: unplug it, wait 2 seconds, plug it back in. Twice is normal. <<<  ", 5)
    for s, t in (("iBSS", 2), ("iBEC", 2), ("Ticket from Apple for this boot", 2), ("Device tree", 1), ("Kernel", 2), ("Sent. iOS 6 starts now", 1),
                 ("Waiting for iOS 6 (up to 3 minutes)", 5), ("Security chip", 3), ("Keys", 3), ("Done, 31 s after iOS 6 was started", 0)):
        say("==> " + s, t)


{"build": build, "ramdisk": ramdisk, "flash1": lambda: flash(1), "flash2": lambda: flash(2), "boot": boot, "update": lambda: update(False), "undo": lambda: update(True)}[what]()
