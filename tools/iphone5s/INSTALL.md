# iOS 6.1.4 on an iPhone 5s: installing

**Experimental.** Everything here was used on one phone. That phone was set up by hand; this installer makes the same system, but a phone
set up by the installer has not been started yet. If it goes wrong you restore iOS 12 (below), so only use a phone you can erase.

## Before you start

- An iPhone 5s **iPhone6,1** (A1433, A1453, A1533). iPhone6,2 does not work.
- **It erases the whole phone.** Back up what you want to keep. Turn off Find My iPhone and sign out of iCloud first: iOS 6 has to be activated
  again afterwards, and a locked phone cannot be.
- **The phone has to be on iOS 12.** With an older or downgraded system, restore iOS 12 first: the installer refuses other partitions.
- **It is tethered.** After every shutdown or empty battery the phone needs this computer to start again.
- **No calls, texts or mobile data** with this installer: the phone service needs files made for each phone, which it does not make yet.
- A computer with Linux, or an Intel Mac, about 11 GB of free space, and a USB-A cable (or adapter).
- [Legacy iOS Kit](https://github.com/LukeZGD/Legacy-iOS-Kit) in `~/Legacy-iOS-Kit`, opened once so that it has set itself up.
- Python 3.8 or newer and git. On a Mac: `xcode-select --install`. Xcode itself is not needed.

Step 1 was tested completely on Linux, step 2 only against a simulated phone. On macOS only parts were tested.

## 1. Make the files (no phone needed)

    git clone -b iphone5s-fixes <address of this repository> skeuse-5s
    cd skeuse-5s
    python3 tools/install_5s.py build

This downloads iOS 6.1.4 for the iPhone 5 and iOS 10.2.1 for the iPhone 5s from Apple (3.4 GB), checks them and makes `work/flash` and
`work/boot5s`. If it is interrupted, run it again: it goes on where it stopped. Already have the files? Add `--ipsw6 FILE --ipsw10 FILE`.

`work/` then contains Apple's software and the key to your phone. Do not share it.

## 2. Install

1. Phone in DFU mode. In Legacy iOS Kit: Useful Utilities, SSH Ramdisk, iOS 12. Wait for its menu and leave it open.
2. In another terminal: `python3 tools/install_5s.py flash`. The ramdisk's password is `alpine`. Type `ERASE` when it asks.
   It makes the new partitions and restarts the phone.
3. Put the phone in DFU mode again, start the SSH ramdisk again, and run the same command once more. This time it writes the system
   (some minutes) and checks it.

If it stops with a message, nothing further was written. Do not force it; report the message.

## 3. Start iOS 6

Phone in DFU mode, then:

    python3 tools/install_5s.py boot

It says when to unplug and replug the cable. A lot of text on the phone is normal. After about a minute Setup appears.
You need this every time the phone has been off. To restart only the home screen, use the respring in your tweak or in Cydia.

Then connect to Wi-Fi and activate in Setup. **Change the default password** (`alpine`), or anyone on your Wi-Fi can open the phone:
over SSH, run `passwd` and `passwd mobile`.

"Erase All Content and Settings" is disabled, because it would leave the phone unable to start.

## Back to iOS 12

DFU mode, then restore in Finder or iTunes, or with Legacy iOS Kit. Apple still signs iOS 12 for the 5s.

## If something fails

- `boot` says a file or tool is missing: `work/boot5s/boot-ui.sh check` names it.
- Finder or iTunes offers to restore whenever the phone is in DFU mode: cancel, and close it.
- iOS 6 started but the home screen does not appear: leave the cable in and run `work/boot5s/boot-ui.sh finish`.
- The phone restarts during the text: take a photo of the last lines and report it.

## For whoever publishes a release

    tools/build_iphone5s.sh <iOS 10.2.1 root of the 5s>                     # macOS with Xcode
    tools/overlay.py apply ...                                              # Skeuse's own overlay on iOS 6.1.4 (needs the SE's iOS 10.2.1)
    tools/port_rootfs_5s.py --stage DIR --ios10 DIR --owners owners.json --built deploy/iphone5s
    tools/build_flash_image.py --no-jb --staging DIR --owners owners.json ... --out IMG
    tools/iphone5s/install/overlay5s.py make --root-tar IMG/root.tar --data-tar IMG/data.tar --ios6 DIR --ios10 DIR --out skeuse-5s-overlay.tar

Read `skeuse-5s-overlay.tar.whole.txt` (files stored completely: none may be Apple's), put the overlay's SHA-256 in `install/overlay.sha256`,
and attach `skeuse-5s-overlay.tar` to a GitHub release named `5s-overlay-1` in the repository people clone.
