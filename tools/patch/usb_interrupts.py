# SPDX-License-Identifier: GPL-2.0-or-later
"""Builds the usb-interrupts patch: the USB interrupt handler no longer loses an interrupt that comes in while it starts
(docs/hintergrund/usb.md, "Verlorene Interrupts").

Korg's handler reads the pending interrupts (INTMASKEDR), then clears every source there is (INTCLRR = 0xFFFFFFFF) and handles
the ones it has read. One that comes in between those two accesses is cleared unseen. Is it "packet sent" (TX1), the MIDI class
waits for it forever and sends nothing any more; is it "packet received" (RX1), nothing is received any more. The USB link is
then dead until the cable is plugged in again.

The clear routine has one caller, the handler, whose frame is still in fp. The patch puts six words over it:

    INTCLRR = pending as read ([fp, #-0xc] of the handler) | ~INTMSKR

So an interrupt that is enabled and not read stays pending, and the EOIR write behind it raises the line again. A source that is
masked is cleared as before: the class masks RX1 while it works on a packet, looks at RXPKTRDY itself when it unmasks it and sets
the interrupt by hand (INTSETR).

No code of our own elsewhere, no start phase, no RAM. The handler and the routine are the same words in all three builds.

    python3 tools/patch/usb_interrupts.py --vsb SYSTEM.VSB [--out data/patches/usb-interrupts.json]
    python3 tools/patch/usb_interrupts.py --vsb blue/SYSTEM.VSB --build synth [--out data/patches/usb-interrupts-synth.json]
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

HANDLER = 0xC00200D0            # USB0's interrupt handler
CLEAR = 0xC001F468              # its routine for INTCLRR, r0 = 0x01E00000
FIRMWARE_PLACES = ["HANDLER", "CLEAR"]

# The handler up to the call of CLEAR (the branches at 7 and 12 left out): it keeps what it read at [fp, #-0xc].
CALLER = [0xE92D4800, 0xE28DB004, 0xE24DD018, 0xE50B0018, 0xE51B3018, 0xE5933000, 0xE1A00003, None, 0xE50B000C, 0xE51B3018,
          0xE5933000, 0xE1A00003, None]
ORIGINAL = [0xE52DB004, 0xE28DB000, 0xE24DD00C, 0xE50B0008, 0xE51B3008, 0xE3E02000, 0xE5832028, 0xE24BD000, 0xE49DB004, 0xE12FFF1E]
PATCHED = [
    0xE590202C,     # ldr r2, [r0, #0x2c]      INTMSKR: the enabled sources
    0xE51B100C,     # ldr r1, [fp, #-0xc]      what the handler read from INTMASKEDR
    0xE1E02002,     # mvn r2, r2
    0xE1822001,     # orr r2, r2, r1
    0xE5802028,     # str r2, [r0, #0x28]      INTCLRR
    0xE12FFF1E,     # bx  lr
]


def use_build(build):
    """For the synth (the blue Electribe 2) the firmware's places have their own addresses (data/synth-map/)."""
    synthaddr.use(globals(), FIRMWARE_PLACES, build)


def file_offset(addr):
    return addr - RAM + HEADER


def words(vsb, addr, count):
    return list(struct.unpack_from(f"<{count}I", vsb, file_offset(addr)))


def build_patch(vsb, build="hacktribe"):
    synth = build == "synth"
    caller = words(vsb, HANDLER, len(CALLER))
    if any(want is not None and want != got for want, got in zip(CALLER, caller)):
        raise SystemExit(f"the USB interrupt handler at {HANDLER:#x} is not the one the patch expects")
    at = HANDLER + 4 * (len(CALLER) - 1)
    if caller[-1] != 0xEB000000 | ((CLEAR - at - 8) >> 2) & 0xFFFFFF:
        raise SystemExit(f"the USB interrupt handler does not call {CLEAR:#x} at {at:#x}")
    if words(vsb, CLEAR, len(ORIGINAL)) != ORIGINAL:
        raise SystemExit(f"the routine that clears the USB interrupts at {CLEAR:#x} is not the one the patch expects")
    new = struct.pack(f"<{len(PATCHED)}I", *PATCHED)
    old = vsb[file_offset(CLEAR):file_offset(CLEAR) + len(new)]
    return {
        "format": "gelumpe-patch", "version": 1, "id": "usb-interrupts",
        "name": "USB interrupts",
        "builds": ["synth"] if synth else ["hacktribe", "stock"],
        "changes": [{"file": file_offset(CLEAR), "bytes": new.hex(), "expect": hashlib.sha256(old).hexdigest(),
                     "note": "USB interrupt handler: clears only the interrupts it has read and the masked ones (INTCLRR = read | ~INTMSKR), one that comes in between stays pending"}],
        "ram": [],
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
