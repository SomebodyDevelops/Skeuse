# iOS 6.1.4 on an iPhone 5s: installing

**Experimental.** Two phones run this: one was set up by hand, and one went from iOS 12 to iOS 6 with this installer. If it goes wrong you
restore iOS 12 (below), so only use a phone you can erase.

## Before you start

- An iPhone 5s **iPhone6,1** (A1433, A1453, A1533). iPhone6,2 does not work.
- **It erases the whole phone.** Back up what you want to keep. Turn off Find My iPhone and sign out of iCloud first: iOS 6 has to be activated
  again afterwards, and a locked phone cannot be.
- **The phone has to be on iOS 12.** With an older or downgraded system, restore iOS 12 first: the installer refuses other partitions.
- **It is tethered.** After every shutdown or empty battery the phone needs this computer to start again.
- **Calls, texts and mobile data are the newest part.** They work on one phone, set up by hand. The modem only takes firmware that Apple
  signed for that same phone, so step 2 copies it from the phone's iOS 12 (50 MB, into `work/modem`) before it erases anything. If your
  SIM has a PIN, you need it after every start. Emergency calls were never tested: do not make this your only phone.
- A computer with Linux, or an Intel Mac, about 11 GB of free space, and a USB-A cable (or adapter).
- [Legacy iOS Kit](https://github.com/LukeZGD/Legacy-iOS-Kit) in `~/Legacy-iOS-Kit`, opened once so that it has set itself up.
- Python 3.8 or newer and git. On a Mac: `xcode-select --install`. Xcode itself is not needed.

All three steps have worked on a real phone, with the window, on a 2013 iMac with macOS 10.15 (Catalina). On Linux, step 1 was tested
completely and step 3 on a real phone, but step 2 only against a simulated phone. Not confirmed yet: calls, texts and mobile data on a phone
set up by this installer, so with the modem files from its own iOS 12 (the first phone uses the same version, 10.80.02).

## The window

    git clone -b iphone5s-fixes <address of this repository> skeuse-5s
    skeuse-5s/tools/iphone5s/gui/launch.sh

On a Mac you can also open `Skeuse 5s.app` in `tools/iphone5s/gui`. It does steps 1 to 3 below with buttons: it gets Legacy iOS Kit if it
is missing, starts the SSH ramdisk, counts the seconds for DFU mode, says when to replug the cable, asks before it erases, and later starts
iOS 6 with "Boot my phone". `launch.sh --demo` shows all of it with a pretend phone. `launch.sh --ssh
USER@COMPUTER:FOLDER` only starts iOS 6, on a phone that is plugged into another computer with the start files in FOLDER. If the computer has no Python with Tk 8.6, it
downloads one (about 25 MB, checked) into `work/python`. The logs in `work/logs` leave out the numbers that identify the phone.

The window looks and works like [Skeuse Manager](https://github.com/KiwiOnGit/SkeuseManager), on which it is based. It has
installed and started iOS 6 on a real phone. The rest of this page is for the terminal, and explains what the window does.

## 1. Make the files (no phone needed)

    git clone -b iphone5s-fixes <address of this repository> skeuse-5s
    cd skeuse-5s
    python3 tools/install_5s.py build

This downloads iOS 6.1.4 for the iPhone 5 and iOS 10.2.1 for the iPhone 5s from Apple (3.4 GB), checks them and makes `work/flash` and
`work/boot5s`. If it is interrupted, run it again: it goes on where it stopped. Already have the files? Add `--ipsw6 FILE --ipsw10 FILE`.

`work/` then contains Apple's software and the key to your phone, and after step 2 its modem files. Do not share it.

## 2. Install

1. Phone in DFU mode. In Legacy iOS Kit: Useful Utilities, SSH Ramdisk, iOS 12. Wait for its menu and leave it open.
2. In another terminal: `python3 tools/install_5s.py flash`. The ramdisk's password is `alpine`. Type `ERASE` when it asks.
   It first saves the phone's modem files and stops if it cannot, then makes the new partitions and restarts the phone.
   Only Wi-Fi is enough for you? Add `--no-cellular`, both times.
3. Put the phone in DFU mode again, start the SSH ramdisk again, and run the same command once more. This time it writes the system
   (some minutes), puts the modem files back and checks everything. Use the same folder on the same computer as the first time.

If it stops with a message, nothing further was written. Do not force it; report the message.

## 3. Start iOS 6

Phone in DFU mode, then:

    python3 tools/install_5s.py boot

It says when to unplug the cable, wait 2 seconds and plug it back in, usually twice. On a Mac the tool that needs it never asks: do it when
nothing new shows for 15 seconds. A lot of text on the phone is normal. After about a minute Setup appears.
You need this every time the phone has been off. To restart only the home screen, use the respring in your tweak or in Cydia.

Then connect to Wi-Fi and activate in Setup. **Change the default password** (`alpine`), or anyone on your Wi-Fi can open the phone:
over SSH, run `passwd` and `passwd mobile`.

### Calls, texts and mobile data

- The SIM's PIN prompt comes up to a minute after the home screen, which reloads once when the SIM is locked.
- After you activate the phone, it hands the activation ticket to the modem by itself, within about a minute. `/var/tmp/ticket.log` then says
  "the modem is activated". Until that is done, texts do not go out.
- To turn it off or on again, over SSH: `/usr/libexec/skeuse-phone off` (or `on`), then start the phone again.
- Known problems: a text that cannot be sent is tried three times, a message about an unapproved SIM can appear and go away by itself, and
  the time zone has to be set by hand.

"Erase All Content and Settings" is disabled, because it would leave the phone unable to start.

## Updating

`git pull` first. Fixes for starting the phone work right away. When a new version changes iOS 6 itself, the phone can be updated **without
erasing it**: apps, photos, messages, settings, passwords and the modem files stay. An update is small and needs none of Apple's firmware.

In the window: **Update my phone**. In the terminal:

1. Turn the phone off, DFU mode, then Legacy iOS Kit's SSH ramdisk as in step 2 above. Leave its menu open.
2. In another terminal: `python3 tools/install_5s.py update`. The ramdisk's password is `alpine`.
3. DFU mode again, then start iOS 6 as in step 3.

- The files it replaces are saved in `work/updates` first. To go back: `python3 tools/install_5s.py undo`, the same way, on the same computer
  (in the window: Settings).
- Tweaks and files that you changed or removed yourself stay as they are, and it lists them.
- Interrupted? Run the same command again before you start the phone.
- It works from version `5s-overlay-2`, one version at a time. An older install has to be made again; it also has no saved modem files, so for calls
  restore iOS 12 first.

**Not used on a real phone yet**: tested only against a pretend one, including interrupted updates and going back.

## Back to iOS 12

DFU mode, then restore in Finder or iTunes, or with Legacy iOS Kit. Apple still signs iOS 12 for the 5s.

## If something fails

- "iBEC gave no security chip nonce": an old copy of this installer with a new Legacy iOS Kit. `git pull`, then start again; no new install.
- `boot` says a file or tool is missing: `work/boot5s/boot-ui.sh check` names it.
- Finder or iTunes offers to restore whenever the phone is in DFU mode: cancel, and close it.
- iOS 6 started but the home screen does not appear: leave the cable in and run `work/boot5s/boot-ui.sh finish`.
- The phone restarts during the text: take a photo of the last lines and report it.

## For whoever publishes a release

    tools/build_iphone5s.sh <iOS 10.2.1 root of the 5s>                     # macOS with Xcode
    tools/overlay.py apply ...                                              # Skeuse's own overlay on iOS 6.1.4 (needs the SE's iOS 10.2.1)
    tools/port_rootfs_5s.py --stage DIR --ios10 DIR --owners owners.json --built deploy/iphone5s --cellular
    tools/build_flash_image.py --no-jb --staging DIR --owners owners.json ... --out IMG
    tools/iphone5s/install/overlay5s.py make --root-tar IMG/root.tar --data-tar IMG/data.tar --ios6 DIR --ios10 DIR --out skeuse-5s-overlay.tar

    tools/iphone5s/install/update5s.py make --old LAST-OVERLAY --new skeuse-5s-overlay.tar --from 5s-overlay-2 --to 5s-overlay-3 \
        --ios6 DIR --ios10 DIR --out skeuse-5s-update.tar

Read `skeuse-5s-overlay.tar.whole.txt` (files stored completely: none may be Apple's), put the overlay's SHA-256 in `install/overlay.sha256`,
and attach `skeuse-5s-overlay.tar` to a GitHub release named `5s-overlay-2` (`RELEASE` in `install_5s.py`) in the repository people clone. For updates,
put the SHA-256 of `skeuse-5s-update.tar` in `install/update.sha256` and attach it to the same release. Without `update.sha256` no update is offered.
