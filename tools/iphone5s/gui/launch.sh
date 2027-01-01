#!/bin/sh
# Skeuse - iOS 6.1.4 on iPhone 5s (A7).
# SPDX-License-Identifier: GPL-2.0-or-later
# Opens the Skeuse 5s window. usage: launch.sh [--demo | --ssh USER@COMPUTER:FOLDER]
#   --ssh: only "Boot my phone", for a phone plugged into another computer. FOLDER has its boot-ui.sh; ssh must work without a password.
# It needs Python 3.8 or newer with Tk 8.6. If this computer has none, it gets a private one (about 23 to 31 MB, checked,
# kept in work/python, no sudo) from github.com/astral-sh/python-build-standalone. After KiwiOnGit's Skeuse Manager launcher.
cd "$(dirname "$0")" || exit 1
HERE=$(pwd); WORK=$(cd ../../.. && pwd)/work
PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin"; export PATH   # apps start with a short PATH
MAC=; [ "$(uname -s)" != Darwin ] || MAC=1
say() { echo "$1"; [ -z "$MAC" ] || osascript -e "display notification \"$1\" with title \"Skeuse 5s\"" >/dev/null 2>&1; true; }
die() { echo "$1" >&2; [ -z "$MAC" ] || osascript -e "display alert \"Skeuse 5s\" message \"$1\"" >/dev/null 2>&1; exit 1; }
# Only Tcl is started for the check: Apple's Tk 8.5 can hang when it opens a window.
ok() { "$1" -c 'import sys,tkinter; sys.exit(sys.version_info<(3,8) or tuple(map(int,tkinter.Tcl().eval("info patchlevel").split(".")[:2]))<(8,6))' >/dev/null 2>&1; }
PY=
[ -n "$SKEUSE_PRIVATE_PYTHON" ] || for c in python3.13 python3.12 python3.11 python3.10 python3.9 python3; do
  p=$(command -v "$c" 2>/dev/null) && ok "$p" && PY=$p && break
done
if [ -z "$PY" ]; then
  PY="$WORK/python/bin/python3"
  if ! ok "$PY"; then
    V=3.12.16+20261215
    case "$(uname -s)-$(uname -m)" in
      Darwin-arm64) T=aarch64-apple-darwin; H=608715a9847420a9928bdf8d2fb8138b85fdd688880a5f957c25513160597255;;
      Darwin-x86_64) T=x86_64-apple-darwin; H=c6383b7e07bfda82bde259e716b1a66b57e794601bc883c4a60a14d5685fa995;;
      Linux-x86_64) T=x86_64-unknown-linux-gnu; H=482ab7e324d42b0701f9ae88a8a86e9591b84a9a89d69e91d760796474609aad;;
      Linux-aarch64|Linux-arm64) T=aarch64-unknown-linux-gnu; H=377068f63325422b75679c9c1b3f9a73d5630ea545b289cfe4bc6b969dfd1c20;;
      *) die "This computer is not supported: $(uname -sm)";;
    esac
    say "Getting Python (once, about 25 MB). The window opens when it is done."
    mkdir -p "$WORK" && D=$(mktemp -d "$WORK/python.XXXXXX") || die "Could not write to $WORK"
    trap 'rm -rf "$D"' EXIT
    curl -fL --retry 3 -o "$D/p.tgz" "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-$V-$T-install_only_stripped.tar.gz" ||
      die "Could not download Python. Check the internet connection."
    if command -v sha256sum >/dev/null 2>&1; then S=$(sha256sum < "$D/p.tgz"); else S=$(shasum -a 256 < "$D/p.tgz"); fi
    [ "${S%% *}" = "$H" ] || die "The Python download is damaged. Try again."
    tar -xzf "$D/p.tgz" -C "$D" && rm -rf "$WORK/python" && mv "$D/python" "$WORK/python" || die "Could not unpack Python."
    rm -rf "$D"; trap - EXIT
    ok "$PY" || die "The downloaded Python does not work on this computer."
  fi
fi
[ "$1" != --check ] || { echo "$PY"; exit 0; }
exec "$PY" "$HERE/skeuse5s.py" "$@"
