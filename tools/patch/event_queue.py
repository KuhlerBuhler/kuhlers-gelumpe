# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the event-queue patch: putting an event into Korg's queue is one step that no other task can interrupt
(docs/hintergrund/skript-laufzeit.md, 1.1).

Korg's put reads the write index, copies the event to that place and then writes the index + 1, with interrupts on; the lock
functions in the queue's vtable are empty. A task that puts an event while another one is inside takes the same place, and one of
the two events is lost. During the start that can be the step the start waits for: the device then stays in the start picture.

The patch writes the same function with interrupts off from the read of the index to the last word of the event. The room comes
from Korg's test for a full queue, which never holds: both indexes stay in 0 to 255, so their distance is never above 255.

No code of our own elsewhere, no RAM. The start already runs through this function, so it is declared as startPhase. The function is the same 18 words in all three builds.

    python3 tools/patch/event_queue.py --vsb SYSTEM.VSB [--out data/patches/event-queue.json]
    python3 tools/patch/event_queue.py --vsb blue/SYSTEM.VSB --build synth [--out data/patches/event-queue-synth.json]
"""

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import synthaddr  # noqa: E402

HEADER = 0x100
RAM = 0xC0000000

PUT = 0xC0070978            # r0 = the queue (+4 write index, +8 read index, +0x10 256 places of 16 bytes), r1 = the event
FIRMWARE_PLACES = ["PUT"]

ORIGINAL = [0xE5903004, 0xE5902008, 0xE0532002, 0x42822C01, 0xE35200FF, 0x812FFF1E, 0xE5D12004, 0xE0803203, 0xE5C32010,
            0xE5912008, 0xE5832014, 0xE591200C, 0xE5832018, 0xE5903004, 0xE2833001, 0xE20330FF, 0xE5803004, 0xE12FFF1E]
PATCHED = [
    0xE10FC000,     # mrs  r12, cpsr
    0xE38C2080,     # orr  r2, r12, #0x80
    0xE121F002,     # msr  cpsr_c, r2          interrupts off
    0xE5903004,     # ldr  r3, [r0, #4]        the write index
    0xE2832001,     # add  r2, r3, #1
    0xE20220FF,     # and  r2, r2, #0xff
    0xE5802004,     # str  r2, [r0, #4]
    0xE0803203,     # add  r3, r0, r3, lsl #4
    0xE5D12004,     # ldrb r2, [r1, #4]
    0xE5C32010,     # strb r2, [r3, #0x10]
    0xE5912008,     # ldr  r2, [r1, #8]
    0xE5832014,     # str  r2, [r3, #0x14]
    0xE591200C,     # ldr  r2, [r1, #0xc]
    0xE5832018,     # str  r2, [r3, #0x18]
    0xE121F00C,     # msr  cpsr_c, r12         as the caller had them
    0xE12FFF1E,     # bx   lr
]


def use_build(build):
    """For the synth (the blue Electribe 2) the firmware's places have their own addresses (data/synth-map/)."""
    synthaddr.use(globals(), FIRMWARE_PLACES, build)


def file_offset(addr):
    return addr - RAM + HEADER


def build_patch(vsb, build="hacktribe"):
    if list(struct.unpack_from(f"<{len(ORIGINAL)}I", vsb, file_offset(PUT))) != ORIGINAL:
        raise SystemExit(f"the routine that puts an event at {PUT:#x} is not the one the patch expects")
    new = struct.pack(f"<{len(PATCHED)}I", *PATCHED)
    old = vsb[file_offset(PUT):file_offset(PUT) + len(new)]
    return {
        "format": "gelumpe-patch", "version": 1, "id": "event-queue",
        "name": "Event queue",
        "builds": ["synth"] if build == "synth" else ["hacktribe", "stock"],
        "changes": [{"file": file_offset(PUT), "bytes": new.hex(), "expect": hashlib.sha256(old).hexdigest(),
                     "note": "event queue: an event is put with interrupts off, two tasks never take the same place"}],
        "ram": [],
        "startPhase": [{"file": file_offset(PUT), "length": len(new),
                        "why": "the start puts its own steps into the event queue with this function"}],
    }


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--vsb", required=True, type=Path)
    p.add_argument("--build", choices=["hacktribe", "synth"], default="hacktribe", help="synth: the blue Electribe 2's file, with the places of data/synth-map/")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    use_build(a.build)
    raw_vsb = a.vsb.read_bytes()
    if len(raw_vsb) != 0x200100:
        raise SystemExit("a VSB has 0x200100 bytes")
    text = json.dumps(build_patch(raw_vsb, a.build), indent=1) + "\n"
    if a.out:
        a.out.write_text(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
