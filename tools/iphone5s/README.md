# iPhone 5s (iPhone6,1, N51AP, A7) port: working files

To put it on a phone, see [INSTALL.md](INSTALL.md): `tools/install_5s.py` does everything from Apple's two firmware files. [gui](gui) is a window for it.

## Building a system

    tools/build_iphone5s.sh <iOS 10.2.1 root of the 5s>        # -> deploy/iphone5s/root (ours) and deploy/iphone5s/apple (Apple's: never share)
    tools/port_rootfs_5s.py --stage DIR --ios10 DIR --owners owners.json --built deploy/iphone5s [--cellular]

This needs macOS with Xcode, plus numpy and capstone for Python. The kernel is `tools/port_kernel_n51.py` (from the SE's delta), then
`tools/port_kernel_n51_ui.py`. The boot is tethered: `boot/build_diskboot.py`, `boot/sepimage.py`, `boot/boot-ui.sh`.
`boot-ui.sh` runs on Linux and macOS and needs `irecovery`, `gaster` and `tsschecker`: from `~/surrealra1n/bin` and `~/Legacy-iOS-Kit` if those
exist, else from `PATH`, or set `IRECOVERY`, `GASTER` and `TSSCHECKER`. It also needs the 10.3.3 SEP firmware and BuildManifest for the
iPhone 5s (`SEP_FIRMWARE`, `BUILD_MANIFEST`; by default the ones Legacy iOS Kit saved). `./boot-ui.sh check` says what is missing.

Working on the one phone tested (2026-12-29): touch, Wi-Fi, sound, GPU, both cameras, video recording and playback, motion, Touch ID service,
lock sound, app installs, activation, and with `--cellular` calls, texts and LTE. The worker fix (`worker-stacks.md`)
and the SIM prompt were confirmed after a restart. Maps and Safari (with its iOS 10 helper) load too. A system made by these scripts from start to finish has not
been booted: its files were compared with that phone, where most changes had been made by hand.

- `system/`, `motion/`, `audio/`, `maps/`, `video/`, `camera/`, `cellular/`: what the 5s needs, each explained at the top of its source.

## Earlier working files

Skeuse on the iOS 10.2.1 kernel, tethered. State on 2026-12-23, before the parts above: Setup, touch, Wi-Fi, audio, microphone and the GPU work on the
one phone tested. Not working: camera, Touch ID, cellular, motion. These scripts are as used and expect the layout of the machine they
were written on (`~/skeuse5s`, Legacy iOS Kit in `~/Legacy-iOS-Kit`); no Apple files, tickets or keys are included.

- `kernel/`: `port_kernel_n51.py` moves the SE kernel patches to n51, minus those that only suit 16K pages or the A9. `sepkern.py`
  adds the SEP restore-load change.
- `boot/`: `boot5s.sh` boots a phone in pwned DFU. It gets a SEP ticket for this boot's nonce, loads the SEP firmware tagged `rsep`
  and makes a new system keybag, so keychain items do not survive a reboot yet.
- `gpu/`: the A7 has no OpenGL on Metal, so this uses iOS 10's `AGXGLDriver`. `skeuse_glcd` (arm64) compiles shaders for it and
  `libSkeuSEGLC` connects the two and flushes frames before a swap. `skeuse_gpu` switches the UI between GPU and software drawing.
- `diag/`: small on-device probes.

The 5s kernel gives 32-bit apps 4K pages. SE patches that assume 16K (in `patch_dyld_cache_16k.py`: JavaScriptCore getpagesize and
QuartzCore Shmem) must be left at their stock bytes, or apps crash and the screen stays black below the status bar.
