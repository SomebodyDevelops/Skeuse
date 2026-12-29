#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-or-later
# SpringBoard keeps the phone service connection it opened first. If that was before iOS 10's CommCenter knew the SIM, a PIN
# typed in SpringBoard never reaches the SIM and the screen stays on "Unlocking..." (no PIN try is used). So: wait until the
# service reports a locked SIM, then reload SpringBoard once. imagent (texts) and mediaserverd (call sound) also keep a dead connection
# when they started before the service, so they are restarted too. Runs at boot (com.skeuse.simready) and from "skeuse-phone restart".
PATH=/bin:/usr/bin:/sbin:/usr/sbin
pid() { launchctl list "$1" 2>/dev/null | sed -n 's/.*"PID" = \([0-9][0-9]*\);.*/\1/p'; }
again() { for s in com.apple.imagent com.apple.mediaserverd; do [ -z "$(pid $s)" ] || launchctl stop $s; done; }
i=0
while [ $i -lt 300 ]; do
    i=$((i+1)); sleep 2
    [ -n "$(pid com.apple.CommCenter)" ] && [ -n "$(pid com.apple.SpringBoard)" ] || continue
    case "$(/usr/libexec/skeuse_simstatus </dev/null 2>/dev/null)" in
    *StatusReady) echo "SIM ready, restarting messages and sound"; again; exit 0 ;;
    *StatusPINLocked) break ;;
    esac
done
[ $i -lt 300 ] || { echo "no SIM state after 10 minutes"; exit 0; }
again; sleep 3
old=$(pid com.apple.SpringBoard)
[ -n "$old" ] || exit 0
echo "SIM locked after about $((i*2)) s, reloading SpringBoard ($old)"
launchctl stop com.apple.SpringBoard
