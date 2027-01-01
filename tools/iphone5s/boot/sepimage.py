#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Join a signed ticket and the security chip firmware into one file, tied to this phone and this boot.
usage: sepimage.py <ticket shsh2> <sep-firmware im4p> <security chip nonce hex> <ecid hex> <out img4>
Same job as mksep2.py in Skeuse pull request 26 (SomebodyDevelops), without extra Python modules."""
import hashlib, plistlib, sys


def der(tag, body):
    n = len(body)
    ln = bytes([n]) if n < 128 else bytes([0x80 | (n.bit_length() + 7) // 8]) + n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag]) + ln + body


def prop(ticket, name):
    """value of a ticket property: IA5String name, then an integer or an octet string"""
    i = ticket.find(b"\x16\x04" + name)
    if i < 0 or ticket[i + 6] not in (2, 4) or ticket[i + 7] > 127:
        sys.exit(f"STOP: no {name.decode()} in the ticket")
    v = ticket[i + 8:i + 8 + ticket[i + 7]]
    return int.from_bytes(v, "big") if ticket[i + 6] == 2 else v


def main(shsh, fw, nonce, ecid, out):
    ticket, raw = plistlib.load(open(shsh, "rb"))["ApImg4Ticket"], open(fw, "rb").read()
    i = raw.find(b"\x16\x04sepi", 0, 40)
    if i < 0:
        sys.exit("STOP: not security chip firmware")
    raw = raw[:i + 2] + b"rsep" + raw[i + 6:]
    if prop(ticket, b"ECID") != int(ecid, 16):
        sys.exit("STOP: the ticket is for another phone")
    if prop(ticket, b"snon") != bytes.fromhex(nonce):
        sys.exit("STOP: the ticket is for another boot")
    j = ticket.find(b"\x16\x04rsep")
    if j < 0 or hashlib.sha1(raw).digest() not in ticket[j:j + 200]:
        sys.exit("STOP: the ticket does not cover this firmware")
    open(out, "wb").write(der(0x30, der(0x16, b"IMG4") + raw + der(0xa0, ticket)))
    print("ticket matches this phone, this boot and the firmware")


if __name__ == "__main__":
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    main(*sys.argv[1:])
