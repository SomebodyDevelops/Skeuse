#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Start the iOS 6 home-screen system on an iPhone 5s (iPhone6,1). Linux and macOS.
# usage: ./boot-ui.sh check    check files and tools only: no phone, no internet
#        ./boot-ui.sh boot     start it with a security chip ticket for this boot, then do "finish"
#        ./boot-ui.sh finish   iOS 6 already shows its boot text: start the security chip and keys over USB
# "boot" sends the phone's ECID to Apple's signing server: the chip only accepts firmware signed for this phone and boot.
# The chip is started over SSH with the key in phone-key. Phone in DFU mode, after a clean shutdown of the other system.
set -uo pipefail; umask 077
PORT="${PORT:-2222}"; proxy=""; trap 'ssh -p "$PORT" -o ControlPath="$here/.ssh-%p" -O exit root@127.0.0.1 2>/dev/null; [[ -z "$proxy" ]] || kill "$proxy" 2>/dev/null' EXIT
here="$(cd "$(dirname "$0")" && pwd)"; cd "$here"
S="${SURREALRA1N_DIR:-$HOME/surrealra1n}"; L="${LEGACY_DIR:-$HOME/Legacy-iOS-Kit}"
# Tools: the path in the variable, else the copy in the surrealra1n or Legacy iOS Kit folder, else the one in PATH.
OS=linux/$(uname -m); [[ "$(uname)" != Darwin ]] || OS=macos; B="$L/bin/$OS"
have() { command -v "$1" >/dev/null 2>&1; }
have timeout || timeout() { perl -e 'alarm shift; exec @ARGV or exit 127' "$@"; }                    # macOS has none of these three
have sha1sum || sha1sum() { shasum -a 1 "$@"; }
sums() { if have sha256sum; then sha256sum -c "$1"; else shasum -a 256 -c "$1"; fi >/dev/null 2>&1; }
tool() { if [[ -n "$1" ]]; then echo "$1"; elif [[ -x "$2" ]]; then echo "$2"; elif [[ -x "$B/${2##*/}" ]]; then echo "$B/${2##*/}"; else command -v "${2##*/}"; fi; }
IR="$(tool "${IRECOVERY:-}" "$S/bin/irecovery")"; G="$(tool "${GASTER:-}" "$S/bin/gaster")"
TSS="$(tool "${TSSCHECKER:-}" "$B/tsschecker")"; IPROXY="$(tool "${IPROXY:-}" "/usr/bin/iproxy")"
FW="${SEP_FIRMWARE:-$here/sep-firmware.im4p}"; [[ -f "$FW" ]] || FW="$L/saved/iPhone6,1/sep-firmware.n51.RELEASE-14G60.im4p"
BM="${BUILD_MANIFEST:-$here/BuildManifest.plist}"; [[ -f "$BM" ]] || BM="$L/saved/iPhone6,1/14G60.plist"
stop() { echo "STOP: $*" >&2; exit 1; }
case "${1:-}" in check|boot|finish) ;; *) sed -n '4,9p' "$0" | cut -c3-; exit 2;; esac
sums SHA256SUMS || stop "the boot files are damaged"
[[ -f "$IR" && -x "$IR" ]] || stop "no irecovery: install it, or set IRECOVERY=/path/to/irecovery"
[[ -f "$G" && -x "$G" ]] || stop "no gaster: put it in PATH, or set GASTER=/path/to/gaster"
[[ -f "$TSS" && -x "$TSS" ]] || stop "no tsschecker: put it in PATH, or set TSSCHECKER=/path/to/tsschecker"
for c in script nc perl python3; do have $c || stop "missing the $c command"; done; [[ -x "$IPROXY" ]] || stop "no iproxy: install it, or set IPROXY=/path/to/iproxy"
[[ -f "$FW" && "$(sha1sum < "$FW" | cut -c1-40)" == ee02aa8723a04aa323abdc4fc7d9d24c33907ea2 ]] || stop "no iPhone 5s 10.3.3 security chip firmware at $FW (or set SEP_FIRMWARE)"
[[ -s "$BM" ]] || stop "no iPhone 5s 10.3.3 BuildManifest at $BM (or set BUILD_MANIFEST)"
[[ "$1" != check ]] || { echo "Files and tools are fine. Nothing was sent anywhere."; exit 0; }
q() { timeout 6 "$IR" -q 2>/dev/null | awk -F': ' -v k="$1" '$1==k{sub(/ .*/, "", $2); print $2}'; }   # newer versions print "ECID: 0x1a (26)"
send() { timeout 120 "$IR" "$@" >/dev/null || stop "sending failed: ${*##*/}"; }
ph() { ssh -i phone-key -o IdentitiesOnly=yes -p "$PORT" -o HostKeyAlias=ios6-5s -o UserKnownHostsFile="$here/known_hosts" \
    -o StrictHostKeyChecking="$hostkey" -o BatchMode=yes -o ConnectTimeout=6 -o ServerAliveInterval=10 -o LogLevel=ERROR \
    -o ControlMaster=auto -o ControlPath="$here/.ssh-%p" -o ControlPersist=20 \
    -o HostKeyAlgorithms=+ssh-rsa -o IgnoreUnknown=PubkeyAcceptedAlgorithms -o PubkeyAcceptedAlgorithms=+ssh-rsa root@127.0.0.1 "$@"; }
# iproxy accepts at once even when the phone is not ready, so wait for the phone's own SSH greeting
greets() { ( exec 3<>"/dev/tcp/127.0.0.1/$PORT" && IFS= read -r -t 1 -u 3 l && [[ "$l" == SSH-* ]] ) 2>/dev/null; }
finish() {
    [[ -s "sep-live.img4" ]] || stop "no sep-live.img4: it is made by boot, for one boot only"
    nc -z 127.0.0.1 "$PORT" 2>/dev/null || { "$IPROXY" "$PORT" 22 >/dev/null 2>&1 & proxy=$!; }
    echo "==> Waiting for iOS 6 (up to 3 minutes)"
    local t0=$SECONDS; while ((SECONDS - t0 < 180)); do greets && ph true 2>/dev/null && break; sleep 0.5; done
    echo "    answered after $((SECONDS - t0)) s"
    ph 'mount | grep -qE "^/dev/disk0s(1s3|2) on / "' || stop "no answer from iOS 6 over USB"
    # The kernel log forgets old lines, so a launchd variable, gone after a restart, marks a successful start.
    if ph '[ "$(launchctl getenv SKEUSE_SEP_STARTED)" = 1 ]'; then echo "==> Security chip already running"; else
        echo "==> Security chip"
        ph 'cat > /private/var/root/sep-live.img4; sync' < "sep-live.img4" || stop "copying the security chip firmware failed"
        [[ "$(ph 'sha1sum < /private/var/root/sep-live.img4' | cut -c1-40)" == "$(sha1sum < "sep-live.img4" | cut -c1-40)" ]] || stop "the copy differs"
        ph 'cd /private/var/root; (/usr/libexec/septool restore /private/var/root/sep-live.img4 > sepload.log 2>&1 < /dev/null &)
            for i in {1..60}; do sleep 0.5; dmesg | grep -q "OS is alive" && { launchctl setenv SKEUSE_SEP_STARTED 1; exit 0; }; done; cat sepload.log; exit 1' ||
            stop "the security chip did not start"
    fi
    echo "==> Keys"
    ph '[ -s /private/var/keybags/systembag.kb ] || /usr/libexec/septool bag; sync
        P=/System/Library/SkeuSELaunchDaemons/com.apple.mobile.keybagd.plist
        launchctl list | grep -q "com.apple.mobile.keybagd$" || launchctl load $P
        for i in {1..48}; do launchctl list | grep SpringBoard | grep -q "^[0-9]" && break; sleep 0.5; done
        launchctl list | grep -E "keybagd|SpringBoard"; mount | grep " /private/var "
        launchctl list | grep SpringBoard | grep -q "^[0-9]"' || stop "keys or home screen did not start"
    echo "==> Done, $((SECONDS - t0)) s after iOS 6 was started"
}
pwn() {   # run gaster, show its stages as they come and say clearly when it wants the cable replugged ("script" stops it buffering)
    [[ "$(uname)" != Darwin ]] || echo "    If nothing new shows for 15 seconds, unplug the cable, wait 2 seconds and plug it back in. Twice is normal."   # gaster itself never says it on a Mac
    if [[ "$(uname)" == Darwin ]]; then timeout 180 script -q /dev/null "$G" pwn </dev/null; else script -qefc "timeout 180 '$G' pwn" /dev/null </dev/null; fi | while IFS= read -r l; do
        l="${l%$'\r'}"
        case "$l" in
            *[Rr]eplug*) printf '\a\n\033[1;30;43m  >>> REPLUG THE CABLE NOW: unplug it, wait 2 seconds, plug it back in. Twice is normal. <<<  \033[0m\n\n';;
            *Stage:*|*Found*) echo "    $l";;
        esac
    done
    return "${PIPESTATUS[0]}"
}
[[ -s phone-key ]] || stop "no phone-key here: the phone must accept that SSH key as root"
# the first start makes the phone's own key, which is remembered from then on
if [[ -s known_hosts ]]; then hostkey=yes; else hostkey=accept-new; fi
if [[ "$1" == finish ]]; then finish; exit; fi
rm -f sep-live.img4
[[ "$(q MODE)" == DFU ]] || echo "Put the phone in DFU mode: Power + Home 10 seconds, release Power, keep Home 8-10 more."
for ((i = 0; i < 300; i++)); do [[ "$(q MODE)" == DFU ]] && break; sleep 2; done
[[ "$(q MODE)" == DFU && "$(q PRODUCT)" == iPhone6,1 ]] || stop "no iPhone 5s in DFU mode"
if [[ -z "$(q PWND)" ]]; then echo "==> gaster (it will tell you when to replug)"; pwn || stop "gaster failed; enter DFU mode again"; fi
timeout 30 "$G" reset >/dev/null; sleep 3; [[ -n "$(q PWND)" ]] || stop "not pwned; enter DFU mode again"
echo "==> iBSS"; send -f iBSS.img4; sleep 5
echo "==> iBEC"; send -f iBEC.img4
for ((i = 0; i < 20; i++)); do sleep 1; [[ "$(q MODE)" == Recovery ]] && break; done
[[ "$(q MODE)" == Recovery ]] || stop "iBEC did not start"
N="$(q SNON)"; E="$(q ECID)"; E="${E#0x}"
[[ "$N" =~ ^[0-9a-fA-F]{40}$ && "$E" =~ ^[0-9a-fA-F]+$ ]] || stop "iBEC gave no security chip nonce. iOS 6 was not started."
echo "==> Ticket from Apple for this boot"
T="$(mktemp -d "$here/ticket.XXXX")"
(cd "$T" && unset LD_LIBRARY_PATH && timeout 60 "$TSS" -d iPhone6,1 -B n51ap -i 10.3.3 -o -b -s -e "0x$E" -m "$BM" -g 0x1111111111111111 --sepnonce "$N" >log 2>&1)
B="$(ls "$T"/*.shsh* 2>/dev/null | head -1)"
[[ -n "$B" ]] || { sed -E "s/$E/ECID/Ig" "$T/log" | tail -5; stop "Apple gave no ticket. iOS 6 was not started: hold Power + Home to leave."; }
python3 -I sepimage.py "$B" "$FW" "$N" "$E" sep-live.img4 || stop "bad ticket. iOS 6 was not started."
rm -r "$T"
echo "==> Device tree"; send -f DeviceTree.img4; send -c devicetree
echo "==> Kernel"; send -f Kernel-ui.img4; send -c bootx
echo "==> Sent. iOS 6 starts now"; finish
