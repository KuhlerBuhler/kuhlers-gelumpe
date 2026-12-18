# SPDX-License-Identifier: GPL-2.0-only
"""Count the DSP cycles of a short Blackfin code body in the GNU Blackfin simulator worker the emulator uses
(tools/emu/blackfin_backend.py). binutils 2.42 for bfin-elf (as, ld, objcopy) come from ~/gelumpe-dsp/binutils/build.

Used to size a tap in the audio loop against the budget of 10752 cycles per sample (516 MHz, 48 kHz,
docs/messungen/2026-11-24-ifx-dsp-last.md). The body runs 256 times in a hardware loop between two reads of CYCLES; the
harness stores the difference in L1 data and spins, the tool reads it from the worker.

The simulator models the core, not the caches and not the SDRAM: a load or store to SDRAM counts like one to L1. The
result is the core's share; stalls on external memory come on top (see the topic page).

    PYTHONPATH=tools/emu tools/emu/.venv/bin/python -m tools.dsp.tap_cycles [--variant mono|linear|ring] [--body FILE]
        [--as AS] [--ld LD] [--objcopy OBJCOPY] [--worker ~/gelumpe-dsp/gnu/blackfin-worker]

Variants (all mono, for the blue's tap after the output gain, tools/patch/recording_dsp.s on the recording branch):
  mono    the tap as built: gain on both channels, (L >> 1) + (R >> 1) into the capture word.
  linear  mono plus a 16-bit store of the sample at a pointer up to an end (the DSP writes the take itself, way A of the
          blue resampling plan); the control line is invalidated first, so words the ARM writes over the host port are seen.
  ring    mono plus the per-frame copy of the capture word into a 32-bit ring with circular addressing (what 0x37 does).
"""
import argparse
import os
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

import blackfin_backend  # tools/emu, on PYTHONPATH (see the usage line)


HOME = Path.home() / 'gelumpe-dsp'
CODE, DATA, TARGET = 0x01F13000, 0xFF800000, 0x00E05DE0
RUNS = 256

GAIN = """
    P1.H = 0xFF80; P1.L = 0x0100;
    R5 = R0; R6 = R1;
    R0 = [P1]; R1 = [P1 + 4];
    A1 = R4.H * R0.L (M), A0 = R4.H * R0.H;
    A1 = A1 >>> 15;
    R0 = (A0 += A1);
    A1 = R4.H * R1.L (M), A0 = R4.H * R1.H;
    A1 = A1 >>> 15;
    R1 = (A0 += A1);
    R0 >>>= 1; R1 >>>= 1;
    R0 = R0 + R1;
    [P1 + 8] = R0;
"""
TAIL = """
    R0 = R5; R1 = R6;
"""
LINEAR = """
    FLUSHINV [P1];
    R2 = [P1 + 16]; R3 = [P1 + 20];
    CC = R2 < R3 (IU);
    IF !CC JUMP 1f;
    P2 = R2;
    R0 >>>= 16;
    W[P2++] = R0;
    R2 = P2;
    [P1 + 16] = R2;
1:
"""
RING = """
    R2 = [P1 + 16];
    I0 = R2;
    [I0++] = R0;
    R2 = I0;
    [P1 + 16] = R2;
"""
VARIANTS = {'mono': GAIN + TAIL, 'linear': GAIN + LINEAR + TAIL, 'ring': GAIN + RING + TAIL}


def harness(body):
    return f""".section .text
    .global _start
_start:
    SP.H = 0xFF80; SP.L = 0x3F00;
    P1.H = 0xFF80; P1.L = 0x0100;
    R0.H = 0x1234; R0.L = 0x5678; [P1] = R0;
    R0.H = 0x0123; R0.L = 0x4567; [P1 + 4] = R0;
    R0.H = {TARGET >> 16:#x}; R0.L = {TARGET & 0xFFFF:#x}; [P1 + 16] = R0;
    R0.H = 0x0136; R0.L = 0x5AE0; [P1 + 20] = R0;
    R0.H = {TARGET >> 16:#x}; R0.L = {TARGET & 0xFFFF:#x};
    B0 = R0; I0 = R0; L0 = 0x4B00 (Z);
    R4.H = 0x7000; R4.L = 0;
    P5 = {RUNS};
    R7 = CYCLES;
    LSETUP (body_start, body_end) LC0 = P5;
body_start:
{body}
body_end:
    NOP;
    R6 = CYCLES;
    R0 = R6 - R7;
    P4.H = 0xFF80; P4.L = 0x0200;
    [P4] = R0;
    R0 = 1; [P4 + 4] = R0;
halt:
    JUMP halt;
"""


def assemble(text, assembler, linker, objcopy, work, name):
    """Assemble and link `text` at CODE: its bytes."""
    src, obj, elf, out = (work / f'{name}{suffix}' for suffix in ('.s', '.o', '.elf', '.bin'))
    script = work / 'h.ld'
    src.write_text(text)
    script.write_text(f'SECTIONS {{ . = {CODE:#x}; .text : {{ *(.text) }} }}\nENTRY(_start)\n')
    for command in ([assembler, str(src), '-o', str(obj)], [linker, '-T', str(script), str(obj), '-o', str(elf)],
                    [objcopy, '-O', 'binary', '-j', '.text', str(elf), str(out)]):
        subprocess.run(command, check=True, capture_output=True)
    return out.read_bytes()


def cycles(body, tools, worker):
    """Cycles per run of `body`, from the harness's CYCLES reads, in the Blackfin worker the emulator uses."""
    with tempfile.TemporaryDirectory(prefix='tap-cycles-') as d:
        work = Path(d)
        out = {}
        for name, text in (('empty', harness('    NOP;')), ('body', harness(body))):
            code = assemble(text, *tools, work, name)
            dsp = blackfin_backend.BlackfinBackend(worker, timeout=30, operating=True)
            try:
                dsp.write(DATA, bytes(0x400))
                dsp.write(CODE, code)
                dsp.set_register(blackfin_backend.REGISTER_NAMES.index('PC'), CODE)
                dsp.set_register(blackfin_backend.REGISTER_NAMES.index('SYSCFG'), 0x32)   # CCEN: CYCLES counts
                for _ in range(200):
                    dsp.advance(100000)
                    if dsp.read(DATA + 0x204, 4) == struct.pack('<I', 1):
                        break
                else:
                    raise RuntimeError('the harness did not finish')
                out[name] = struct.unpack('<I', dsp.read(DATA + 0x200, 4))[0] / RUNS
            finally:
                dsp.close()
        # the loop's NOP is in both runs: what the body costs on top of an empty body, per run
        return dict(empty=out['empty'], total=out['body'], body=out['body'] - out['empty'] + 1)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--variant', choices=sorted(VARIANTS), action='append')
    p.add_argument('--body', type=Path, help='a file with the Blackfin body to count instead of a variant')
    p.add_argument('--as', dest='assembler', default=os.environ.get('BFIN_AS', str(HOME / 'binutils/build/gas/as-new')))
    p.add_argument('--ld', dest='linker', default=os.environ.get('BFIN_LD', str(HOME / 'binutils/build/ld/ld-new')))
    p.add_argument('--objcopy', default=os.environ.get('BFIN_OBJCOPY', str(HOME / 'binutils/build/binutils/objcopy')))
    p.add_argument('--worker', default=os.environ.get('BLECH_BLACKFIN_WORKER', str(HOME / 'gnu/blackfin-worker')))
    args = p.parse_args()
    bodies = {args.body.name: args.body.read_text()} if args.body else {v: VARIANTS[v] for v in (args.variant or sorted(VARIANTS))}
    for name, body in bodies.items():
        print(name, cycles(body, (args.assembler, args.linker, args.objcopy), args.worker))
    return 0


if __name__ == '__main__':
    sys.exit(main())
