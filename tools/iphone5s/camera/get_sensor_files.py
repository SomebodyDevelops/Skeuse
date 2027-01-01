#!/usr/bin/env python3
"""Get the 5s camera files out of your own iOS 10.2.1 (iPhone6,1) system: get_sensor_files.py <system root> <output folder>.
They are Apple's files: do not share them."""
import gzip, os, sys
root, out = sys.argv[1:3]
os.makedirs(out, exist_ok=True)
data = open(os.path.join(root, "System/Library/MediaCapture/H6ISP.mediacapture"), "rb").read()
for name, offset, size, magic in (("IMX164_setfile_8121_01XX.bin", 0x6E000, 0x3438, b"\x81\x21"), ("IMX164_setfile_8122_01XX.bin", 0x72000, 0x3438, b"\x81\x22"),
                                  ("OV9762_setfile_7151_01XX.bin", 0xEF000, 0xA7F4, b"\x71\x51"), ("OV9762_setfile_7152_01XX.bin", 0xFA000, 0xA7F4, b"\x71\x52"),
                                  ("OV9762_setfile_7153_01XX.bin", 0x105000, 0xA7F4, b"\x71\x53")):
    part = data[offset:offset + size]
    if part[:2] != magic or len(part) != size:
        sys.exit(f"{name}: not at the expected place; is this iOS 10.2.1 for iPhone6,1?")
    open(os.path.join(out, name), "wb").write(part)
with gzip.open(os.path.join(root, "System/Library/PrivateFrameworks/H6ISPServices.framework/adc-athena.bin.gz")) as f:
    open(os.path.join(out, "adc-athena.bin"), "wb").write(f.read())
