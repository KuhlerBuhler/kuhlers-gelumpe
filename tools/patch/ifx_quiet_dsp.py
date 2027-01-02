# SPDX-License-Identifier: GPL-2.0-or-later
"""DSP part-silence monitor, loaded once by the BLECH runtime."""
import argparse
import hashlib
import json
import struct
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'dsp'))
import dsp_extract

CODE, STATE, END = 0x01F18000, 0x01F1A000, 0x01F1B000
MASK = STATE + 0x34                       # the sleep mask; STATE + 0x30 to + 0x4F is the ARM's block, the host port writes 16 halfwords at least
HERE = Path(__file__).resolve().parent
EFFECT_SETUP = bytes.fromhex('41305090')  # R0 = P1; P0 = [P2++], which the effect dispatcher repeats before it returns
MIXER_LEVEL = bytes.fromhex('28e1a800')   # P0 = 0xA8 (X), which the monitor dispatcher repeats before it returns
CALL_P1 = bytes.fromhex('6100')              # CALL (P1), which stays behind the replaced address
TARGETS = {
    'red': dict(stream=(0xC00F9E10, 0x422A0), monitor_site=0xFFA01BB6, monitor_cave=0xFFA0B89C,
                effect_cave=0xFFA0A470, effect_site=0xFFA01B16, join=0xFFA01B9A, poll_site=0x01F0E6D2, yield_call=0xFFA0B94C,
                monitor_arm=0xC01323FE, fill=(0x1A2B8, 0x1C5CAE8)),
    'blue': dict(stream=(0xC00DFB80, 0x41C74), monitor_site=0xFFA01B32, monitor_cave=0xFFA0B684,
                 effect_cave=0xFFA0A258, effect_site=0xFFA01A92, join=0xFFA01B16, poll_site=0x01F0E636, yield_call=0xFFA0B734,
                 monitor_arm=0xC0117ACE, fill=(0x19ED8, 0x135CAE8)),
}


def target(build):
    if build not in ('hacktribe', 'stock', 'synth'):
        raise ValueError(f'unknown build: {build}')
    return TARGETS['blue' if build == 'synth' else 'red']


def _branch(opcode, at, destination):
    distance = (destination - at + (1 << 31)) % (1 << 32) - (1 << 31)
    delta = distance // 2
    if distance & 1 or not -(1 << 23) <= delta < (1 << 23):
        raise ValueError('unaligned or out-of-range Blackfin branch')
    offset = delta & 0xFFFFFF
    return struct.pack('<HH', opcode | offset >> 16, offset & 0xFFFF)


def call(at, destination):
    return _branch(0xE300, at, destination)


def jump(at, destination):
    return _branch(0xE200, at, destination)


def own_code(build):
    compiled = json.loads((HERE / 'ifx_quiet_dsp-code.json').read_text())
    source = (HERE / 'ifx_quiet_dsp.s').read_bytes().replace(b'\r\n', b'\n')   # a Windows checkout has CRLF
    if compiled['sourceSha256'] != hashlib.sha256(source).hexdigest():
        raise ValueError('rebuild the IFX DSP code after changing its assembly source')
    return compiled['blue' if build == 'synth' else 'red']


def payload(build):
    target(build)
    return bytes.fromhex(own_code(build)['payload'])


def monitor_dispatcher(build):
    return bytes.fromhex(own_code(build)['monitor'])


def effect_dispatcher(build):
    return bytes.fromhex(own_code(build)['effect'])


def poll_entries(build):
    """The main loop's poll in the effect cave and the background reset routine in the payload."""
    return struct.unpack('<II', bytes.fromhex(own_code(build)['metadata']))


def set_p1(address):
    """P1.L = address; P1.H = address >> 16"""
    return struct.pack('<4H', 0xE109, address & 0xFFFF, 0xE149, address >> 16)


def arm_marker(build):
    t = target(build)
    return t['monitor_arm'], int.from_bytes(call(t['monitor_site'], t['monitor_cave']), 'little')


def build_patch(vsb, build):
    t = target(build)
    spans = []
    blocks = list(dsp_extract.parse(vsb, *t['stream']))
    def offset(address, size):
        for _, pos, flags, at, n, _, data in blocks:
            if not flags & (dsp_extract.F_IGNORE | dsp_extract.F_FILL) and data and at <= address and address + size <= at + n:
                return pos + 16 + address - at
        raise ValueError(f'DSP address {address:#x} is not file-backed')
    def change(at, data, note):
        spans.append(dict(file=at, bytes=data.hex(), expect=hashlib.sha256(vsb[at:at + len(data)]).hexdigest(), note=note))
    at = offset(t['monitor_site'], 4)
    if at - 0x100 + 0xC0000000 != t['monitor_arm']:
        raise ValueError('unexpected DSP stream layout')
    if vsb[at:at + 4] != MIXER_LEVEL or MIXER_LEVEL not in monitor_dispatcher(build):
        raise ValueError('expected part mixer instruction not found')
    change(at, call(t['monitor_site'], t['monitor_cave']), f"DSP {t['monitor_site']:#x}: observe the mixed part signal before its level")
    code = monitor_dispatcher(build)
    if len(code) > 72:
        raise ValueError('monitor dispatcher exceeds its code area')
    change(offset(t['monitor_cave'], len(code)), code, 'DSP silence monitor')
    at = offset(t['effect_site'], 4)
    effect = effect_dispatcher(build)
    if vsb[at:at + 4] != EFFECT_SETUP or EFFECT_SETUP not in effect:
        raise ValueError('expected Insert field call setup not found')
    if len(effect) > 72:
        raise ValueError('effect dispatcher exceeds its code area')
    change(at, call(t['effect_site'], t['effect_cave']), f"DSP {t['effect_site']:#x}: skip both Insert field calls while IFX ON is 0")
    change(offset(t['effect_cave'], len(effect)), effect, 'DSP IFX off gate and main loop poll')
    poll, _ = poll_entries(build)
    at = offset(t['poll_site'], 10)
    if vsb[at:at + 10] != set_p1(t['yield_call']) + CALL_P1:
        raise ValueError('expected yield call of the DSP main loop not found')
    change(at, set_p1(poll), f"DSP {t['poll_site']:#x}: clear an Insert field in the main loop before IFX ON runs it again")
    for i, pos, flags, at, n, arg, _ in blocks:
        if flags & dsp_extract.F_FILL and (at, n) == t['fill'] and arg == 0:
            if any(j < i and a < END and CODE < a + size for j, _, f, a, size, _, _ in blocks if not f & dsp_extract.F_IGNORE):
                raise ValueError('DSP reserve overlaps an earlier boot block')
            header = bytearray(vsb[pos:pos + 16])
            struct.pack_into('<I', header, 8, END - at)
            header[2] = 0
            for k, byte in enumerate(header):
                if k != 2:
                    header[2] ^= byte
            change(pos, bytes(header), f'DSP boot: zero the upper SDRAM through {END:#x} before loading its original code')
            break
    else:
        raise ValueError('expected initial SDRAM zero-fill not found')
    return dict(format='gelumpe-patch', version=1, id='ifx-quiet-synth' if build == 'synth' else 'ifx-quiet',
                name='DSP-Ruhe für stumme, stille Parts und IFX aus', builds=['synth'] if build == 'synth' else ['hacktribe', 'stock'],
                changes=spans, startPhase=[], ram=[], dspRam=[dict(at=f'{CODE:#010x}', length=END-CODE,
                    what='IFX quiet code and state', source='tools/patch/ifx_quiet_dsp.py:CODE')])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vsb', type=Path, required=True)
    parser.add_argument('--build', choices=('hacktribe', 'stock', 'synth'), required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.write_text(json.dumps(build_patch(args.vsb.read_bytes(), args.build), indent=1, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    main()
