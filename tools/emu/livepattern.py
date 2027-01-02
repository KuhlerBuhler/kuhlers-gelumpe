# SPDX-License-Identifier: GPL-2.0-only
"""The live pattern names the samples a case needs, for copies with the sample swap.

The sample swap starts with the samples the live pattern uses only (tools/patch/sample_swap.py, ss_skip), for every
size of e2sSample.all. A case that needs samples in the DSP right after the start, and is not about the swap, names
them in the parts of the pattern in RAM as the loader starts. Copies without the swap load every sample as before; the
parts written here are then just the pattern's samples.
"""

import struct

import unicorn

PATTERN_IN_RAM = 0xC033E6A4     # pointer to the pattern in RAM, +4 its block, part records from +0x808, 0x330 each
LOADER_START = 0xC00364F0       # the library loader's entry, before the swap reads the parts (as swap_cases.Box)
PARTS = 16


def name(machine, slots):
    """Before the start: the live pattern's parts use `slots` (at most 16, zero-based slot numbers), the other parts none."""
    slots = list(slots)
    if len(slots) > PARTS:
        raise ValueError(f"a pattern has {PARTS} parts, {len(slots)} samples asked for")

    def live(uc, *_):
        block = struct.unpack("<I", bytes(uc.mem_read(PATTERN_IN_RAM, 4)))[0] + 4
        for part in range(PARTS):
            uc.mem_write(block + 0x808 + 0x330 * part, struct.pack("<H", slots[part] if part < len(slots) else 0xFFFF))

    machine.uc.hook_add(unicorn.UC_HOOK_CODE, live, begin=LOADER_START, end=LOADER_START)
