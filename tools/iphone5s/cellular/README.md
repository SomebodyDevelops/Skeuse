# Phone service on the 5s

`build_iphone5s.sh` builds the parts and `port_rootfs_5s.py --built DIR --cellular` installs them. The service is off until
`/usr/libexec/skeuse-phone on` and a restart. Tested on one phone, on one network: calls with sound, texts, 3G and LTE data.

Not handled by the scripts, because the files are signed for one phone: the modem firmware in
`/usr/local/standalone/firmware/Baseband/Mav7Mav8` with its `bbticket.der`, from that phone's own restore, and the activation ticket
(`skeuse_ctticket FILE`, with `ActivationTicket` from the phone's own activation record). Never share these.

What the 5s needs beyond the SE:

- **iOS 10's SCHelper, CommCenterMobileHelper and CommCenterRootHelper**, relinked. They make the carrier links and bring up `pdp_ip0`.
  `skeuse_xpc6launch.c` uses them only where they are installed, so nothing changes on other phones.
- **Short CommCenter entitlements** (`commcenter10.ent`): iOS 6 services ignore a client's entitlements above about 4 KB.
- **`spi` and `notify-all`** for the iOS 6 programs that talk to the service (`CLIENTS` in `port_rootfs_5s.py`). Without them there is no call sound.
- **`cc10_shim.c`** translates call states, event numbers and call notices between iOS 10 and iOS 6, and confirms the voice format.
- **`SkeuseSIMPrompt`** passes SIM changes to SpringBoard, so the PIN prompt appears. NOT YET TESTED after a restart in this version, which
  uses SpringBoard's objects on the main thread only.
- **`skeuse_simready.sh`** reloads SpringBoard once when the SIM is locked, so that the PIN reaches the SIM.

Known problems: iOS 6's `timed` crashes on the network time, so set the time zone by hand. A text that cannot be sent is tried three times.
