# Phone service on the 5s

`build_iphone5s.sh` builds the parts and `port_rootfs_5s.py --built DIR --cellular` installs them, switched off. `/usr/libexec/skeuse-phone on`
and a restart turn the service on. Tested on one phone, on one network: calls with sound, texts, 3G and LTE data.

Two things belong to one phone only. Never share them:

- **The modem firmware**: eight files in `/usr/local/standalone/firmware/Baseband/Mav7Mav8`, with `bbticket.der` signed for that phone.
  `flash_skeuse_5s.sh` reads them from the phone's iOS 12 before it erases it, writes them to `/private/var/skeuse/Baseband` and turns the
  service on. iOS 12.5 has version 10.80.02, the one that was tested.
- **The activation ticket**: `skeuse_ctticket auto` takes it from the activation record iOS 6 got, and hands it to the modem. `com.skeuse.ticket`
  runs it at each start and whenever the record changes, because after a new activation the service refuses texts until it has the ticket.
  iOS 12's own ticket has another format and is not used. On the first phone it was run by hand: after a restart of the
  phone service the modem was still activated and a text arrived. The job that starts it was not tried on a phone yet.

What the 5s needs beyond the SE:

- **iOS 10's SCHelper, CommCenterMobileHelper and CommCenterRootHelper**, relinked. They make the carrier links and bring up `pdp_ip0`.
  `skeuse_xpc6launch.c` uses them only where they are installed, so nothing changes on other phones.
- **Short CommCenter entitlements** (`commcenter10.ent`): iOS 6 services ignore a client's entitlements above about 4 KB.
- **`spi` and `notify-all`** for the iOS 6 programs that talk to the service (`CLIENTS` in `port_rootfs_5s.py`). Without them there is no call sound.
- **`cc10_shim.c`** translates call states, event numbers and call notices between iOS 10 and iOS 6, and confirms the voice format.
- **`SkeuseSIMPrompt`** passes SIM changes to SpringBoard, so the PIN prompt appears. Confirmed after a restart. It uses
  SpringBoard's objects on the main thread only.
- **`skeuse_simready.sh`** reloads SpringBoard once when the SIM is locked, so that the PIN reaches the SIM.

Known problems: iOS 6's `timed` crashes on the network time, so set the time zone by hand. A text that cannot be sent is tried three times.
