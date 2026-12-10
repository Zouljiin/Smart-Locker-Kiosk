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

names = ["default", "left_ptr", "arrow", "top_left_arrow", "pointer", "hand", "hand1", "hand2",
         "pointing_hand", "text", "xterm", "ibeam", "wait", "watch", "progress", "left_ptr_watch",
         "crosshair", "cross", "grabbing", "grab", "move", "fleur", "not-allowed", "help",
         "question_arrow", "context-menu", "cell", "copy", "alias", "no-drop", "all-scroll",
         "col-resize", "row-resize", "e-resize", "n-resize", "ne-resize", "nw-resize", "s-resize",
         "se-resize", "sw-resize", "w-resize", "ew-resize", "ns-resize", "nesw-resize", "nwse-resize",
         "zoom-in", "zoom-out", "dnd-move", "dnd-copy", "dnd-none", "openhand", "closedhand"]
for n in names:
    with open(os.path.join(cursors, n), "wb") as f:
        f.write(data)
with open(os.path.join(root, "index.theme"), "w") as f:
    f.write("[Icon Theme]\nName=smartlocker-blank\nComment=Invisible cursor for the locker kiosk\n")
print("blank cursor theme written to", root)
