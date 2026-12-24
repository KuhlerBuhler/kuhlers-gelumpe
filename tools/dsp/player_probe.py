#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the WAV player's DSP code (tools/patch/recording_dsp.s) against its arithmetic and count its cycles.

The code of data/patches/native-recording-dsp.json runs alone in the Blackfin worker the emulator uses, no firmware needed:
a harness of our own hands it the master word pair of each frame the way the audio loop does (R0 left, A0 + A1 right) and
keeps what the tap leaves for the click and the output gain. Compared with `expected`, frame by frame:

  off         level 0 or above: the pair passes unchanged, the read pointer rests at the ring's start, nothing is counted
  unity       level 0x8000 (1.0) on a silent master: the file's samples, bit for bit
  level       other levels, on a master with full-scale values: saturated sum
  empty       the pointer at the end of the valid frames: the pair unchanged, one more in the count, the pointer stays
  wrap        from the ring's last frame to its first

    PYTHONPATH=tools/emu tools/emu/.venv/bin/python -m tools.dsp.player_probe [--worker ~/gelumpe-dsp/gnu/blackfin-worker]
        [--as AS] [--ld LD] [--objcopy OBJCOPY]
"""
import argparse
import json
import os
from pathlib import Path
import random
import struct
import sys
import tempfile

import blackfin_backend  # tools/emu, on PYTHONPATH (see the usage line)
from tools.dsp.tap_cycles import HOME, assemble, CODE as HARNESS
from tools.patch import recording_dsp as spec

ROOT = Path(__file__).resolve().parents[2]
RESULT, MASTER, OUT = 0xFF800000, 0x02000000, 0x02100000
RETURN = list(spec.HOOK_HASHES)[0] + 10
FRAMES = 256


def saturate(value):
    return max(-(1 << 31), min((1 << 31) - 1, value))


def product(sample, level):
    """The multiplier's signed fraction product as it goes into a 40-bit accumulator: 0x8000 times 0x8000 fits there."""
    return sample * level * 2


def expected(master, ring, pointer, control):
    """The pairs the click stage gets, the read pointer and the count of empty frames behind them."""
    level = struct.unpack('<h', struct.pack('<H', control >> 16))[0]
    out, empty = [], 0
    for left, right in master:
        if level >= 0:
            pointer = spec.PLAY_RING
        elif (pointer >> 5) & 0xFFFF == control & 0xFFFF:
            empty += 1
        else:
            sample = ring[(pointer - spec.PLAY_RING) // 4]
            left, right = (saturate(value - product(half, level)) for value, half in zip((left, right), sample))
            pointer += 4
            if pointer == spec.PLAY_RING_END:
                pointer = spec.PLAY_RING
        out.append((left, right))
    return out, pointer, empty


def harness():
    return f"""
.text
.global _start
_start:
    SP.H = 0xFF80; SP.L = 0x3F00;
    P2.H = {MASTER >> 16:#x}; P2.L = 0;
    P3.H = {OUT >> 16:#x}; P3.L = 0;
    P4 = {FRAMES} (X);
    P0.H = {RESULT >> 16:#x}; P0.L = 0x0080;
    P1.H = back; P1.L = back;
    [P0] = P1;
frame:
    R0 = [P2++]; R1 = [P2++];
    A0 = R1; A1 = 0;
    P0.H = {RESULT >> 16:#x}; P0.L = 0x0100;
    R7 = CYCLES;
    [SP + 12] = R7;
    P1.H = {spec.AFTER_INPUT >> 16:#x}; P1.L = {spec.AFTER_INPUT & 0xFFFF:#x};
    JUMP (P1);
back:
    R7 = CYCLES;
    R5 = [SP + 12];
    R7 = R7 - R5;
    [P3++] = R0; [P3++] = R1; [P3++] = R7;
    P4 += -1;
    CC = P4 == 0;
    IF !CC JUMP frame;
    P0.H = {RESULT >> 16:#x}; P0.L = 0;
    R0 = 1 (X); [P0] = R0;
halt:
    JUMP halt;
"""


# Where the tap returns to in the firmware: to `back` of the harness.
STUB = f"""
.text
.global _start
_start:
    P1.H = {RESULT >> 16:#x}; P1.L = 0x0080;
    P1 = [P1];
    JUMP (P1);
"""


def run(tools, worker, code, master, ring, pointer, control):
    """-> the pairs, the pointer, the count, the capture pair of the last frame and the cycles of each frame."""
    with tempfile.TemporaryDirectory(prefix='player-probe-') as directory:
        work = Path(directory)
        program = assemble(harness(), *tools, work, 'harness')
        stub = assemble(STUB, *tools, work, 'stub')
    dsp = blackfin_backend.BlackfinBackend(worker, timeout=30, operating=True)
    try:
        dsp.write(RESULT, bytes(0x400))
        dsp.write(MASTER, b''.join(struct.pack('<ii', *pair) for pair in master))
        dsp.write(spec.PLAY_RING, b''.join(struct.pack('<hh', *sample) for sample in ring[:4096]))
        dsp.write(spec.PLAY_RING_END - 4096, b''.join(struct.pack('<hh', *sample) for sample in ring[-1024:]))
        dsp.write(spec.PLAY_CONTROL, struct.pack('<I', control))
        dsp.write(spec.CODE, code)
        dsp.write(spec.PLAY_POINTER, struct.pack('<II', pointer, 0))
        dsp.write(RETURN, stub)
        dsp.write(HARNESS, program)
        dsp.set_register(blackfin_backend.REGISTER_NAMES.index('PC'), HARNESS)
        dsp.set_register(blackfin_backend.REGISTER_NAMES.index('SYSCFG'), 0x32)   # CCEN: CYCLES counts
        for _ in range(400):
            dsp.advance(100000)
            if dsp.read(RESULT, 4) == struct.pack('<I', 1):
                break
        else:
            raise RuntimeError('the harness did not finish')
        words = struct.unpack(f'<{FRAMES * 3}i', dsp.read(OUT, FRAMES * 12))
        after, empty = struct.unpack('<II', dsp.read(spec.PLAY_POINTER, 8))
        capture = struct.unpack('<ii', dsp.read(spec.STATE, 8))
    finally:
        dsp.close()
    return [words[i:i + 2] for i in range(0, len(words), 3)], after, empty, capture, words[2::3]


def cases():
    rng = random.Random(41)
    ring = [(rng.randint(-32768, 32767), rng.randint(-32768, 32767)) for _ in range((spec.PLAY_RING_END - spec.PLAY_RING) // 4)]
    ring[:6] = [(-32768, 32767), (32767, -32768), (0, 0), (-1, 1), (1, -1), (-32768, -32768)]
    quiet = [(0, 0)] * FRAMES
    loud = [(rng.choice((-1 << 31, (1 << 31) - 1, rng.randint(-1 << 31, (1 << 31) - 1))), rng.randint(-1 << 31, (1 << 31) - 1)) for _ in range(FRAMES)]
    end = lambda address: (address >> 5) & 0xFFFF
    start = spec.PLAY_RING
    return ring, [
        ('off', loud, start + 64, end(start + 4096)),
        ('off_positive', loud, start, 0x7FFF0000 | end(start + 4096)),
        ('unity', quiet, start, 0x80000000 | end(start + 4096)),
        ('unity_on_a_loud_master', loud, start, 0x80000000 | end(start + 4096)),
        ('level_half', loud, start, 0xC0000000 | end(start + 4096)),
        ('level_smallest', quiet, start, 0xFFFF0000 | end(start + 4096)),
        ('empty_at_once', loud, start, 0x80000000 | end(start)),
        ('runs_empty', loud, start, 0x80000000 | end(start + 512)),
        ('wrap', quiet, spec.PLAY_RING_END - 256, 0x80000000 | end(start + 4096)),
        ('wrap_and_empty_at_the_start', loud, spec.PLAY_RING_END - 256, 0x80000000 | end(start)),
    ]


def program_code():
    manifest = json.loads((ROOT / 'data/patches/native-recording-dsp.json').read_text())
    return bytes.fromhex(next(c for c in manifest['changes'] if ' DSP code' in c['note'])['bytes'])[:spec.PROGRAM_SIZE]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--as', dest='assembler', default=os.environ.get('BFIN_AS', str(HOME / 'binutils/build/gas/as-new')))
    p.add_argument('--ld', dest='linker', default=os.environ.get('BFIN_LD', str(HOME / 'binutils/build/ld/ld-new')))
    p.add_argument('--objcopy', default=os.environ.get('BFIN_OBJCOPY', str(HOME / 'binutils/build/binutils/objcopy')))
    p.add_argument('--worker', default=os.environ.get('BLECH_BLACKFIN_WORKER', str(HOME / 'gnu/blackfin-worker')))
    args = p.parse_args()
    ring, table = cases()
    code, failed = program_code(), 0
    for name, master, pointer, control in table:
        want, end, empty = expected(master, ring, pointer, control)
        got, after, count, capture, cycles = run((args.assembler, args.linker, args.objcopy), args.worker, code, master, ring, pointer, control)
        ok = [tuple(pair) for pair in got] == want and (after, count) == (end, empty) and capture == want[-1]
        failed += not ok
        print(json.dumps(dict(case=name, ok=ok, frames=len(got), empty=count, cycles=[min(cycles), max(cycles)])))
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
