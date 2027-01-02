# SPDX-License-Identifier: GPL-2.0-only
"""Build the DSP patch that lets a voice of the blue Electribe 2 (Korg's synth 2.02) play a sample of up to 1 MiB.

A PCM voice keeps its place in the sample as a 32-bit number of 1/8192 frames. Korg's generator (0xFFA02E4E) and the limit of its
step (0xFFA071E2) read that number as signed, so a sample ends after 0x80000 bytes (5.46 s at 48 kHz). The same instructions read
as unsigned reach 0x100000 bytes. Every place, step and loop below 0x80000 bytes gives the same values as before, the fraction
keeps its 13 bits, and a loop of 0 bytes still ends the voice at once (step -1).

All changes replace instructions in place, in the same number of bytes. The user's VSB is only read to locate and authenticate
them; the manifest holds own code and hashes. GNU Blackfin binutils assemble the instructions outside the repository.

    python3 -m tools.patch.blue_long_samples --vsb SYSTEM.VSB [--out data/patches/blue-long-samples-synth.json]
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from tools.dsp import dsp_extract
from tools.patch.blue_resampling_dsp import HOME, STREAM, STREAM_LEN, payload_offset

# address: (length, sha256 of Korg's bytes, the instructions in their place, what they do)
SITES = {
    0xFFA02E96: (6, 'f7d437fbce837649d02e2274d1a665a58648410a1114ad3339e7b3ddd3627502', 'R2 = R3 << 0x13; NOP;', 'the fraction of a place in the upper half'),
    0xFFA02EBE: (2, '34a6d9e79e0e668b4d0283fa159a19a8b1e9452c6a87dc63554de4f4ccb21848', 'CC = R5 <= R3 (IU);', 'the end of a one-shot: the place went back'),
    0xFFA02EE8: (4, '269fdaf56e4505ea2492a9d5c54211e3baa6cb276903eabeb9c11dea6e031e7d', 'R0 = R0 >> 0xd;', 'the frame of the place'),
    0xFFA02EF0: (4, '9dd0e61e23f879f6f47926aed42002f352dc39f295b21be9885740bc73c001bb', 'R2 = R2 >> 0xd;', 'the frame behind it'),
    0xFFA071E2: (18, 'facedcead40905ff38294df0d94f23f98d4eda6df358de709f9cc3dad85dada6',
                 'R1 = 0 (X); R0 = MAX (R7, R1); CC = R0 < R2 (IU); R2 += -1; IF !CC R0 = R2; [P4] = R0; R0 = R7; NOP;',
                 'the step stays under the length of the loop'),
}
SOURCES = ('tools/patch/blue_long_samples.py',)


def assemble(assembler, objcopy, text, length):
    with tempfile.TemporaryDirectory(prefix='blue-long-samples-bfin-') as directory:
        src, obj, binary = (Path(directory) / f'site{suffix}' for suffix in ('.s', '.o', '.bin'))
        src.write_text(f'.text\n{text}\n')
        try:
            subprocess.run([assembler, str(src), '-o', str(obj)], check=True, capture_output=True)
            subprocess.run([objcopy, '-O', 'binary', '-j', '.text', str(obj), str(binary)], check=True, capture_output=True)
        except subprocess.CalledProcessError as error:
            raise ValueError(error.stderr.decode(errors='replace')) from error
        code = binary.read_bytes()
    if len(code) < length or any(code[length:]) or len(code) - length > 2:   # GNU pads a Blackfin text section to four bytes
        raise ValueError(f'{text} must take exactly {length} bytes')
    return code[:length]


def assemble_sites(assembler, objcopy):
    return {address: assemble(assembler, objcopy, text, length) for address, (length, _, text, _) in SITES.items()}


def build_patch(vsb, code):
    if len(vsb) != 0x200100:
        raise ValueError('a VSB has 0x200100 bytes')
    blocks = list(dsp_extract.parse(vsb, start=STREAM, length=STREAM_LEN))
    changes = []
    for address, (length, expect, _, note) in SITES.items():
        offset = payload_offset(blocks, address)
        if offset is None or len(code[address]) != length or hashlib.sha256(vsb[offset:offset + length]).hexdigest() != expect:
            raise ValueError(f'the DSP instructions at {address:#x} do not match the synth firmware 2.02')
        changes.append({'file': offset, 'bytes': code[address].hex(), 'expect': expect, 'note': f'DSP {address:#x}: {note}'})
    return {'format': 'gelumpe-patch', 'version': 1, 'id': 'blue-long-samples',
            'name': 'Lange Samples blau: eine Stimme spielt ein Sample bis 1 MiB', 'builds': ['synth'],
            'changes': changes, 'startPhase': [],
            'sources': {path: hashlib.sha256((Path(__file__).parents[2] / path).read_bytes()).hexdigest() for path in SOURCES},
            'ram': []}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--vsb', type=Path, required=True)
    ap.add_argument('--as', dest='assembler', default=os.environ.get('BFIN_AS', str(HOME / 'gas/as-new')))
    ap.add_argument('--objcopy', default=os.environ.get('BFIN_OBJCOPY', str(HOME / 'binutils/objcopy')))
    ap.add_argument('--out', type=Path)
    args = ap.parse_args()
    text = json.dumps(build_patch(args.vsb.read_bytes(), assemble_sites(args.assembler, args.objcopy)), indent=1) + '\n'
    if args.out:
        args.out.write_text(text)
    else:
        print(text, end='')


if __name__ == '__main__':
    main()
