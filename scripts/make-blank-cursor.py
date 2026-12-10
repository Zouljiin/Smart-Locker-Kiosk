#!/usr/bin/env python3
"""Writes an invisible mouse-cursor theme so the kiosk never shows a pointer.
Usage: make-blank-cursor.py /usr/share/icons/smartlocker-blank"""
import os
import struct
import sys

root = sys.argv[1]
cursors = os.path.join(root, "cursors")
os.makedirs(cursors, exist_ok=True)

# Xcursor file: one 1x1 fully transparent image.
IMAGE = 0xFFFD0002
header = struct.pack("<4sIII", b"Xcur", 16, 0x10000, 1)
toc = struct.pack("<III", IMAGE, 1, 16 + 12)
image = struct.pack("<IIIIIIIII", 36, IMAGE, 1, 1, 1, 1, 0, 0, 0) + struct.pack("<I", 0)
data = header + toc + image

names = ["default", "left_ptr", "arrow", "pointer", "hand2", "hand1", "text", "xterm", "wait",
         "watch", "progress", "crosshair", "grabbing", "grab", "move", "not-allowed", "help"]
for n in names:
    with open(os.path.join(cursors, n), "wb") as f:
        f.write(data)
with open(os.path.join(root, "index.theme"), "w") as f:
    f.write("[Icon Theme]\nName=smartlocker-blank\nComment=Invisible cursor for the locker kiosk\n")
print("blank cursor theme written to", root)
