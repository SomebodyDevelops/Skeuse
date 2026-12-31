#!/bin/bash
# Skeuse - iOS 6.1.4 on iPhone 5s (A7, N51AP).
# Copyright (C) 2026  KiwiOnGit
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

# iPhone 5s port of tools/flash_skeuse.sh.  Differences from the SE original:
#   - the SSH ramdisk may be iOS 12/13/14/15 (the SE flow pinned iOS 14); the 5s
#     ramdisk Legacy iOS Kit builds for N51AP is iOS 12.0.  /dev/rdisk0 and the
#     HFS+ tooling the script needs are present on all of them.
#   - runs on Linux and macOS with the system's ssh, through the port Legacy iOS Kit opens for its SSH ramdisk.
#   - GPT work uses the unmodified upstream tools/skeuse_gpt.py; the 5s GPT has
#     the same 4096-byte blocks and the same stock single-APFS-container shape
#     the SE has, so that tool needs no porting.
# Everything else - layout, erase guard, read-back check and every post-extract
# verification - is upstream's, unchanged.
#   - keeps the phone's own modem firmware, which Apple signed for this phone only: run 1 reads it from iOS 12 before anything is
#     erased (work/modem, never share it), run 2 puts it into the new system and turns the phone service on.
#   - refuses anything but an iPhone6,1 and checks the ramdisk's commands before it writes.
#
# usage: flash_skeuse_5s.sh [--port 6414] [--image work/flash] [--no-cellular] [--yes]     with Legacy iOS Kit's SSH ramdisk menu open
set -euo pipefail
YES=; PORT=6414; SOCK=; CELL=yes
REPO="$(cd "$(dirname "$0")/.." && pwd)"
IMG="$REPO/work/flash"
while [ $# -gt 0 ]; do
  case "$1" in
    --yes) YES=--yes;; --no-cellular) CELL=;; --port) PORT="$2"; shift;; --image) IMG="$2"; shift;;
    *) [ -S "$1" ] || { sed -n 's/^# usage: /usage: /p' "$0"; exit 2; }; SOCK="$1";;   # an open ssh control socket
  esac; shift
done
W="$REPO/work/flash_gpt"
MODEM="$REPO/work/modem"; BB="apps.mbn bbticket.der dsp1.mbn dsp2.mbn dsp3.mbn rpm.mbn sbl1.mbn sbl2.mbn"
mkdir -p "$W"
for t in root.tar data.tar manifest.txt; do [ -f "$IMG/$t" ] || { echo "missing $IMG/$t: run tools/install_5s.py build"; exit 1; }; done
OPT=(-F /dev/null -p "$PORT" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o HostKeyAlgorithms=+ssh-rsa -o LogLevel=ERROR -o ServerAliveInterval=15)
if [ -z "$SOCK" ]; then
  T="$(mktemp -d /tmp/skeuse.XXXXXX)"; SOCK="$T/s"   # short: a socket path has a length limit
  trap 'ssh "${OPT[@]}" -S "$SOCK" -O exit root@127.0.0.1 2>/dev/null || true; rm -rf "$T"' EXIT
  echo "Connecting to the SSH ramdisk on port $PORT. Its password is: alpine"
  ssh "${OPT[@]}" -M -S "$SOCK" -o ControlPersist=yes -o PreferredAuthentications=password,keyboard-interactive -fN root@127.0.0.1 ||
    { echo "no SSH ramdisk on port $PORT: start it in Legacy iOS Kit (Useful Utilities, SSH Ramdisk) and leave its menu open"; exit 1; }
fi
R() { ssh "${OPT[@]}" -S "$SOCK" root@127.0.0.1 "$@"; }
GPT() { python3 -I "$REPO/tools/skeuse_gpt.py" "$@"; }

R '[ -c /dev/rdisk0 ] && /usr/bin/sw_vers -productVersion' | grep -qE '^(12|13|14|15)\.' \
  || { echo "not a supported SSH ramdisk (no /dev/rdisk0 or wrong version)"; exit 1; }
M=$(R '/usr/bin/uname -m'); [ "$M" = iPhone6,1 ] || { echo "this is an $M: only the iPhone6,1 (A1433, A1453, A1533) works"; exit 1; }
R 'for c in /bin/dd /bin/sync /bin/ls /bin/mkdir /sbin/mount /sbin/umount /sbin/newfs_hfs /sbin/mount_hfs /sbin/fsck_hfs /sbin/reboot \
     /sbin/mount_apfs /bin/cat /bin/mv /bin/rm /usr/bin/gunzip /usr/bin/tar /usr/bin/find /usr/bin/grep /usr/bin/wc /usr/bin/stat /usr/bin/xxd; do [ -x $c ] || { echo "the ramdisk has no $c"; exit 1; }; done' || exit 1

read_gpt() {
  R "/bin/dd if=/dev/rdisk0 bs=4096 count=6 2>/dev/null" > "$W/head.bin"
  ALT=$(python3 -I -c 'import struct,sys;print(struct.unpack_from("<Q",open(sys.argv[1],"rb").read(),4096+32)[0])' "$W/head.bin")
  R "/bin/dd if=/dev/rdisk0 bs=4096 skip=$((ALT - 4)) count=5 2>/dev/null" > "$W/tail.bin"
}
confirm() {
  [ "$YES" != "--yes" ] || return 0
  echo; echo "This ERASES THE WHOLE PHONE (every OS and all data) and makes it iOS 6 only."
  read -r -p "Type ERASE to continue: " ans; [ "$ans" = ERASE ] || { echo "cancelled, nothing was changed"; exit 1; }
}
# The signed modem files of this phone's iOS 12, read twice and compared. Only reads: the volume is mounted read-only.
save_modem() {
  mkdir -p "$MODEM"; chmod 700 "$MODEM"
  echo "Saving this phone's modem files (50 MB)..."
  local d n
  d=$(R /bin/sh -s <<'EOF'
[ -d /mnt1 ] || /bin/mkdir /mnt1
/sbin/mount_apfs -o ro /dev/disk0s1s1 /mnt1 >/dev/null 2>&1 || exit 0
for d in /mnt1/usr/local/standalone/firmware/Baseband/Mav7Mav8 /mnt1/private/preboot/*/usr/local/standalone/firmware/Baseband/Mav7Mav8; do
  [ -s "$d/bbticket.der" ] && { echo "$d"; break; }
done
EOF
  ) || true
  n=0
  if [ -n "$d" ] && R "cd '$d' && /usr/bin/tar -cf - $BB" > "$MODEM/new.tar" 2>/dev/null && R "cd '$d' && /usr/bin/tar -cf - $BB" 2>/dev/null | cmp -s - "$MODEM/new.tar" &&
     modem_ok "$MODEM/new.tar"; then n=1; fi
  d=$(R "/sbin/umount /mnt1 2>/dev/null; /sbin/mount") || d=disk0s
  case "$d" in *disk0s*|*disk1s*) echo "the phone's system could not be unmounted; restart the ramdisk"; exit 1;; esac
  if [ $n = 0 ]; then
    rm -f "$MODEM/new.tar"
    echo "This phone's modem files could not be read, so nothing was changed. Without them there are no calls, texts or mobile data on iOS 6."
    echo "Is the phone on iOS 12? To install without them, add --no-cellular."; exit 1
  fi
  [ ! -f "$MODEM/Mav7Mav8.tar" ] || cmp -s "$MODEM/new.tar" "$MODEM/Mav7Mav8.tar" || mv "$MODEM/Mav7Mav8.tar" "$MODEM/Mav7Mav8.$(date +%Y%m%d-%H%M%S).tar"
  mv "$MODEM/new.tar" "$MODEM/Mav7Mav8.tar"
  echo "Saved and compared: work/modem/Mav7Mav8.tar. It works on this phone only; do not share it."
}
modem_ok() {
  python3 -I - "$1" $BB <<'EOF'
import sys, tarfile
try:
    with tarfile.open(sys.argv[1]) as t:
        have = {m.name: (m.size, t.extractfile(m).read(4)) for m in t if m.isfile()}
except (tarfile.TarError, OSError):
    sys.exit(1)
low = {"bbticket.der": 300, "dsp2.mbn": 10 << 20, "dsp3.mbn": 1 << 20, "dsp1.mbn": 1 << 20, "apps.mbn": 1 << 20}
sys.exit(sorted(have) != sorted(sys.argv[2:]) or any(have[n][0] < low.get(n, 50000) for n in have) or have["bbticket.der"][1][:1] != b"0")
EOF
}
read_gpt
STATE=$(GPT state "$W/head.bin" "$W/tail.bin")
GPT show "$W/head.bin"
echo "GPT state: $STATE"

case "$STATE" in
stock|dualboot|replaced)
  if R /sbin/mount | grep -qE 'disk0s|disk1s'; then echo "a phone volume is mounted in the ramdisk; unmount it first"; exit 1; fi
  TS=$(date +%Y%m%d-%H%M%S)
  cp "$W/head.bin" "$W/gpt_${STATE}_${TS}_head.bin"; cp "$W/tail.bin" "$W/gpt_${STATE}_${TS}_tail.bin"
  GPT build "$W/head.bin" clean "$W/new" --root-mib 3072
  [ -z "$CELL" ] || save_modem
  confirm
  R "/bin/dd of=/dev/rdisk0 ibs=4096 obs=4096 seek=1 conv=notrunc 2>/dev/null" < "$W/new/primary.bin"
  R "/bin/dd of=/dev/rdisk0 ibs=4096 obs=4096 seek=$((ALT - 4)) conv=notrunc 2>/dev/null" < "$W/new/backup.bin"
  R /bin/sync
  read_gpt
  cmp -s <(tail -c +4097 "$W/head.bin" | head -c 20480) "$W/new/primary.bin" && cmp -s "$W/tail.bin" "$W/new/backup.bin" \
    || { echo "READ-BACK MISMATCH; old GPT is in $W/gpt_${STATE}_${TS}_*.bin. Do not reboot."; exit 1; }
  echo "New partitions written and read back. The phone restarts now and shows nothing useful: put it in DFU mode, start the SSH ramdisk again and run this once more."
  R /sbin/reboot || true
  exit 0;;
clean)
  echo "Second run: writes the system."
  if [ -n "$CELL" ] && ! modem_ok "$MODEM/Mav7Mav8.tar"; then
    echo "There are no saved modem files of this phone (work/modem). For calls, texts and mobile data, restore iOS 12 and start again."
    echo "To install without them, add --no-cellular."; exit 1
  fi
  confirm;;
*) echo "These partitions are not iOS 12's, so nothing was changed. Restore the phone to iOS 12 first (Finder, iTunes or Legacy iOS Kit), then start again."; exit 1;;
esac

NROOT=$(awk '/^root.tar/{sub("entries=","",$2); print $2}' "$IMG/manifest.txt")
NDATA=$(awk '/^data.tar/{sub("entries=","",$2); print $2}' "$IMG/manifest.txt")
R /bin/sh -s <<'EOF'
set -e
[ -c /dev/rdisk0s1 ] && [ -c /dev/rdisk0s2 ] || { echo "disk0s1/disk0s2 missing: reboot the ramdisk after run 1"; exit 1; }
if /bin/ls /dev/disk1s1 >/dev/null 2>&1; then echo "an APFS container is attached; reboot the ramdisk"; exit 1; fi
for m in /mnt1 /mnt2; do /sbin/umount $m 2>/dev/null || true; [ -d $m ] || /bin/mkdir $m; done
/bin/dd if=/dev/zero of=/dev/rdisk0s2 bs=1048576 count=8 2>/dev/null
/bin/dd if=/dev/zero of=/dev/rdisk0s1 bs=1048576 count=8 2>/dev/null
/sbin/newfs_hfs -s -v SkeuSE_Root /dev/rdisk0s2
/sbin/newfs_hfs -s -J -v Data /dev/rdisk0s1
/sbin/mount_hfs /dev/disk0s2 /mnt1
/sbin/mount_hfs /dev/disk0s1 /mnt2
EOF
echo "writing root.tar ($(du -h "$IMG/root.tar" | cut -f1))..."
gzip -1 -c "$IMG/root.tar" | R "cd /mnt1 && /usr/bin/gunzip -c | /usr/bin/tar --numeric-owner -xpf -"
echo "writing data.tar..."
gzip -1 -c "$IMG/data.tar" | R "cd /mnt2 && /usr/bin/gunzip -c | /usr/bin/tar --numeric-owner -xpf -"

R /bin/sh -s "$NROOT" "$NDATA" <<'EOF'
set -e
X='^\./(\.journal|\.journal_info_block|\.fseventsd|\.Trashes)(/|$)'
a=$(cd /mnt1 && /usr/bin/find . | /usr/bin/grep -vE "$X"| /usr/bin/wc -l)
b=$(cd /mnt2 && /usr/bin/find . | /usr/bin/grep -vE "$X"| /usr/bin/wc -l)
echo "root entries $a (tar $1), data entries $b (tar $2)"
[ "$a" -eq "$1" ] && [ "$b" -eq "$2" ] || { echo "ENTRY COUNT MISMATCH"; exit 1; }
chk() { v=$(/usr/bin/stat -f '%u:%g' "$1"); echo "  $1 $v"; [ "$v" = "$2" ] || { echo "WRONG OWNER (want $2)"; exit 1; }; }
chk /mnt1/sbin/launchd 0:0
chk /mnt1/System/Library/LaunchDaemons/com.apple.SpringBoard.plist 0:0
chk /mnt1/Applications 0:80
chk /mnt2/mobile 501:501
chk /mnt2/Keychains 64:0
chk /mnt2/wireless 25:25
[ ! -e /mnt2/root/.ssh/authorized_keys ] || chk /mnt2/root/.ssh/authorized_keys 0:0
C=/mnt1/System/Library/Caches/com.apple.dyld/dyld_shared_cache_armv7s
want() { v=$(/usr/bin/xxd -s $1 -l $2 -p $C); echo "  cache @$1: $v"; [ "$v" = "$3" ] || { echo "UNEXPECTED CACHE BYTES (want $3)"; exit 1; }; }
want 47927670 1 40                              # QuartzCore Shmem: 4 KB pages, the A7's (the SE has 43)
want 154776048 4 00207047                       # round 5 _sandbox_check
want 154531576 4 0000a0e1                       # round 5 gettimeofday
want 153753784 12 48f6b820c0f2b71078447047      # round 6 NXGetLocalArchInfo
want 48822790 4 002000bf                        # round 6 SecTask
want 2639952 2 0ad1                             # round 6 IOHIDLib
/usr/bin/grep -q '^/dev/disk0s1 /private/var hfs' /mnt1/private/etc/fstab || { echo "fstab is not the clean layout"; exit 1; }
EOF
if [ -n "$CELL" ]; then
  echo "writing the modem files and turning the phone service on..."
  B=/mnt2/skeuse/Baseband/Mav7Mav8
  R "umask 022; for d in /mnt2/skeuse /mnt2/skeuse/Baseband $B; do [ -d \$d ] || /bin/mkdir \$d || exit 1; done; cd $B && /usr/bin/tar --no-same-owner -xf -" < "$MODEM/Mav7Mav8.tar"
  T2="$(mktemp -d)"; mkdir "$T2/a" "$T2/b"
  tar -xf "$MODEM/Mav7Mav8.tar" -C "$T2/a"; R "cd $B && /usr/bin/tar -cf - $BB" | tar -xf - -C "$T2/b"
  same=0; diff -r "$T2/a" "$T2/b" >/dev/null && same=1; rm -rf "$T2"
  [ $same = 1 ] || { echo "the modem files did not arrive complete"; exit 1; }
  R /bin/sh -s <<'EOF'
set -e; umask 022
chk() { v=$(/usr/bin/stat -f '%u:%g' "$1"); [ "$v" = 0:0 ] || { echo "$1: wrong owner $v"; exit 1; }; }
D=/mnt1/System/Library/LaunchDaemons; B=/mnt1/.skeuse_backup/commcenter6
[ -L /mnt1/usr/local/standalone/firmware/Baseband ] && [ -s /mnt1/usr/libexec/skeuse_ccstart.plist ] && [ -s /mnt1/usr/libexec/skeuse_commcenter10 ] ||
  { echo "this image has no phone service: run tools/install_5s.py build again"; exit 1; }
[ -d /mnt1/.skeuse_backup ] || /bin/mkdir /mnt1/.skeuse_backup
[ -d $B ] || /bin/mkdir $B
# the same as /usr/libexec/skeuse-phone on
/bin/cat /mnt1/usr/libexec/skeuse_ccstart.plist > $D/com.skeuse.commcenter10.plist
[ ! -f $D/com.apple.CommCenter.plist ] || /bin/mv -f $D/com.apple.CommCenter.plist $B/com.apple.CommCenter.plist
chk $D/com.skeuse.commcenter10.plist; chk /mnt2/skeuse/Baseband/Mav7Mav8/bbticket.der; chk /mnt2/skeuse/Baseband/Mav7Mav8/dsp2.mbn
echo "phone service: on"
EOF
fi
if [ -s "$IMG/version" ]; then   # tools/iphone5s/install/update5s.py asks for it
  R "umask 022; [ -d /mnt2/skeuse ] || /bin/mkdir /mnt2/skeuse || exit 1; /bin/cat > /mnt2/skeuse/5s-version" < "$IMG/version"
fi
R /bin/sh -s <<'EOF'
set -e
/bin/sync
/sbin/umount /mnt2 && /sbin/umount /mnt1 && echo unmounted || { echo "umount failed; do NOT reboot"; exit 1; }
/bin/sync
for dev in /dev/rdisk0s2 /dev/rdisk0s1; do
  /sbin/fsck_hfs -n "$dev" || { echo "FSCK VERIFY FAILED on $dev"; exit 1; }
done
EOF
rm -f "$REPO/work/boot5s/known_hosts"   # the new system makes a new key of its own
[ -z "$CELL" ] || echo "Keep work/modem: this phone needs it again for another install."
echo "Installed. The phone restarts now. Put it in DFU mode and run work/boot5s/boot-ui.sh boot"
R /sbin/reboot || true
