# Optional tweaks

Not installed by the installer. `youtube-wait/build.sh OUT.dylib SOURCE.m` builds either one; put the result in
`/Library/MobileSubstrate/DynamicLibraries/` with its `.plist` under the same name, then restart the home screen.

- **youtube-wait/YouTubeWait**: TubeReplacer drops the fraction of a second when YouTube asks it to wait, runs out of tries and shows
  "Playback error". This rounds the wait up. In use on one phone; that it cures the error is not confirmed.
- **imessage-number-text/NoNumberText**: stops iOS 6 from texting Apple again and again to register the number for iMessage, for a SIM
  without credit. Works only while `/private/var/mobile/Library/Preferences/no-number-text` exists. iMessage with an Apple ID is not affected.
