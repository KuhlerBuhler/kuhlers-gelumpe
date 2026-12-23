# SPDX-License-Identifier: GPL-2.0-only
"""Build the DSP half of resampling and of the native recording on the blue Electribe 2 (Korg's synth 2.02) from own Blackfin source.

The blue's DSP has no command that writes the output into the sample memory (the red's 0x3A/0x3B), so two redirects in
its audio loop jump to own code that writes the take itself (blue_resampling_dsp.s): the ARM sets where it starts and
where it must end, the DSP writes one 16-bit mono value per frame and moves the position on, the ARM only reads the
position (docs/hintergrund/blau-resampling.md, way A). The native recording (recording_reader.py) captures the same mono
value, so one block serves both; each finds its own marker in the control line.

The own code is a DSP boot block appended behind the last one of the stream, before Korg's final header, and the
upload length grows by it. The user's VSB is only read to locate and authenticate the replaced ranges; the manifest holds
own code and hashes. GNU Blackfin binutils assemble the code in a temporary directory outside the repository.

    python3 -m tools.patch.blue_resampling_dsp --vsb SYSTEM.VSB [--out data/patches/blue-resampling-dsp-synth.json]
"""
import argparse
from functools import reduce
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from tools.dsp import dsp_extract
from tools.patch.ramdecl import area

CODE = 0x01F12000
STATE = CODE + 0x100            # one cache line of control words, read by the ARM over the host port
CAPTURE = STATE + 8             # the mono value of the last frame
MAGIC_ADDRESS = STATE + 16
MAGIC = 0x53455242              # "BRES"
POS = STATE + 20                # where the next value goes (the DSP moves it on)
END = STATE + 24                # the take stops when POS reaches it; 0 stops it at once
RECORD_ENABLE = STATE + 12      # written by the recording's reader, read by nobody
RECORD_MAGIC_ADDRESS = STATE + 28
RECORD_MAGIC = 0x4345524E       # "NREC", the marker recording_dsp.py has on the red
PROGRAM_SIZE = 0x120
AFTER_INPUT = CODE
AFTER_GAIN = CODE + 0x80
STREAM = 0xC00DFB80             # the synth's DSP boot stream (the Sampler's 0xC00F9E10)
STREAM_LEN = 0x41C74
FINAL_HEADER = 0xC01217E4       # Korg's final header; the free room behind it ends at the preset tables' reserve
RESERVE_END = 0xC0121A00
LENGTH_WORD = 0xC000DD00        # the length the uploader sends
HEAP_TABLE = 0x01F02438
HOOK_HASHES = {
    0xFFA0185A: 'b2f2913f334c2d9ad238f3f9f58ea2379d99365228120290727692921a2532da',   # R1 = (A0 += A1); R2..R7 = [P0++]
    0xFFA018BA: 'e6d7929a5d53d39578f86435ce9614d7afc01e4b90c4fef103b3251cccbb33a4',   # R4 = 1; R5 = R0 | R4
}
SOURCES = ('tools/patch/blue_resampling_dsp.py', 'tools/patch/blue_resampling_dsp.s')
HOME = Path.home() / 'gelumpe-dsp/binutils/build'


def payload_offset(blocks, address):
    for _, pos, flags, target, count, _, data in blocks:
        if data and not flags & dsp_extract.F_IGNORE and target <= address < target + count:
            return pos + 16 + address - target
    return None


def boot_header(flags, target, count=0, argument=0):
    header = bytearray(struct.pack('<IIII', 0xAD000000 | flags, target, count, argument))
    header[2] = reduce(int.__xor__, header, 0)
    return bytes(header)


def assemble_program(assembler, objcopy):
    """{'code': the block at CODE, 'hooks': [(address, the 10-byte redirect)]}."""
    with tempfile.TemporaryDirectory(prefix='blue-resampling-bfin-') as directory:
        work = Path(directory)

        def assemble(text, name):
            src, obj, binary = (work / (name + suffix) for suffix in ('.s', '.o', '.bin'))
            src.write_text(text)
            try:
                subprocess.run([assembler, str(src), '-o', str(obj)], check=True, capture_output=True)
                subprocess.run([objcopy, '-O', 'binary', '-j', '.text', str(obj), str(binary)], check=True, capture_output=True)
            except subprocess.CalledProcessError as error:
                raise ValueError(error.stderr.decode(errors='replace')) from error
            return binary.read_bytes()

        addresses = list(HOOK_HASHES)
        constants = f'.equ INPUT_RETURN, {addresses[0] + 10:#x}\n.equ GAIN_RETURN, {addresses[1] + 10:#x}\n'
        code = assemble(constants + Path(__file__).with_suffix('.s').read_text(), 'resampling')
        marks = [struct.unpack_from('<I', code, at - CODE)[0] for at in (MAGIC_ADDRESS, RECORD_MAGIC_ADDRESS)] if len(code) == PROGRAM_SIZE else []
        if marks != [MAGIC, RECORD_MAGIC]:
            raise ValueError('the program must end with its cache line of control words')
        hooks = []
        for address, destination in zip(addresses, (AFTER_INPUT, AFTER_GAIN)):
            hook = assemble(f'.text\nP1.H = {destination >> 16:#x}; P1.L = {destination & 65535:#x}; JUMP (P1);\n', f'hook_{address:x}')
            if len(hook) == 12 and hook[10:] == b'\0\0':      # GNU pads a Blackfin text section to four bytes
                hook = hook[:10]
            if len(hook) != 10:
                raise ValueError('a DSP redirect must replace exactly 10 bytes')
            hooks.append((address, hook))
        return {'code': code, 'hooks': hooks}


def file_offset(address):
    return address - 0xC0000000 + 0x100


def build_patch(vsb, program):
    if len(vsb) != 0x200100:
        raise ValueError('a VSB has 0x200100 bytes')
    blocks = list(dsp_extract.parse(vsb, start=STREAM, length=STREAM_LEN))
    if blocks[-1][1] != file_offset(FINAL_HEADER):
        raise ValueError('the DSP boot stream has a different final header')
    for _, _, flags, target, count, _, _ in blocks:
        if not flags & dsp_extract.F_IGNORE and target < CODE + PROGRAM_SIZE and CODE < target + count:
            raise ValueError('a DSP boot block already uses the resampling program area')
    for index in range(16):
        offset = payload_offset(blocks, HEAP_TABLE + index * 12)
        if offset is None:
            raise ValueError('the DSP heap table is missing')
        base, length, _ = struct.unpack_from('<III', vsb, offset)
        if (base, length) == (0, 0):
            break
        if base < CODE + PROGRAM_SIZE and CODE < base + length + 1:     # the terminal byte under either length convention
            raise ValueError('a DSP allocator heap overlaps the resampling program area')
    else:
        raise ValueError('the DSP heap table has no terminator')
    end_header = boot_header(0x8001, 0xFFA00000)
    start = file_offset(FINAL_HEADER)
    if vsb[start:start + 16] != end_header:
        raise ValueError('the final DSP header is not the entry point')
    payload = program['code']
    if len(payload) != PROGRAM_SIZE:
        raise ValueError('unexpected resampling program size')
    tail = boot_header(1, CODE, len(payload)) + payload + end_header
    growth = len(tail) - 16
    if FINAL_HEADER + 16 + growth > RESERVE_END:
        raise ValueError('the DSP boot append overlaps the preset table reserve')
    if vsb[start + 16:start + len(tail)] != b'\xFF' * growth:
        raise ValueError('the DSP boot append area is occupied')
    length_at = file_offset(LENGTH_WORD)
    old_length = struct.unpack_from('<I', vsb, length_at)[0]
    if old_length != STREAM_LEN:
        raise ValueError('unexpected DSP upload length')
    changes = []

    def change(offset, data, note):
        changes.append({'file': offset, 'bytes': data.hex(),
                        'expect': hashlib.sha256(vsb[offset:offset + len(data)]).hexdigest(), 'note': note})

    hooks = program['hooks']
    if len(hooks) != 2 or {address for address, _ in hooks} != set(HOOK_HASHES):
        raise ValueError('the program needs both DSP redirects')
    for address, data in hooks:
        offset = payload_offset(blocks, address)
        if offset is None or len(data) != 10 or hashlib.sha256(vsb[offset:offset + 10]).hexdigest() != HOOK_HASHES[address]:
            raise ValueError(f'the DSP instructions at {address:#x} do not match the synth firmware 2.02')
        change(offset, data, f'DSP {address:#x}: redirect to the resampling tap')
    change(start, tail[:16], 'load descriptor for the own DSP block of resampling and recording')
    change(start + 16, tail[16:], 'own DSP code of resampling and recording, its control words, markers and the final boot header')
    change(length_at, struct.pack('<I', old_length + growth), 'the DSP upload length includes the own block')
    return {'format': 'gelumpe-patch', 'version': 1, 'id': 'blue-resampling-dsp',
            'name': 'Resampling und Aufnahme blau: ein Abgriff im DSP, das Resampling schreibt er selbst in den Sample-Speicher', 'builds': ['synth'],
            'changes': changes,
            'startPhase': [dict(file=length_at, length=4, why='the DSP uploader reads the upload length, with the own block, at start'),
                           dict(file=start + 16 + RECORD_MAGIC_ADDRESS - CODE, length=4, why='the BLECH runtime reads the marker of the recording at start')],
            'sources': {path: hashlib.sha256((Path(__file__).parents[2] / path).read_bytes()).hexdigest() for path in SOURCES},
            'ram': [],
            'dspMemory': [area(CODE, PROGRAM_SIZE, 'the taps of resampling and recording and one cache line of control words in DSP SDRAM',
                               'tools/patch/blue_resampling_dsp.py:CODE')]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--vsb', type=Path, required=True)
    ap.add_argument('--as', dest='assembler', default=os.environ.get('BFIN_AS', str(HOME / 'gas/as-new')))
    ap.add_argument('--objcopy', default=os.environ.get('BFIN_OBJCOPY', str(HOME / 'binutils/objcopy')))
    ap.add_argument('--out', type=Path)
    args = ap.parse_args()
    text = json.dumps(build_patch(args.vsb.read_bytes(), assemble_program(args.assembler, args.objcopy)), indent=1) + '\n'
    if args.out:
        args.out.write_text(text)
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
