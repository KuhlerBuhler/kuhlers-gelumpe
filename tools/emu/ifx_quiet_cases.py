"""ARM sleep controller with firmware notes and modeled DSP counter replies.

The counter values are supplied by these cases. Native DSP signal, voice, cycle
and silence-counter checks live in the IFX QEMU tests.
"""
import argparse
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'tools' / 'patch'), str(Path(__file__).parent)]

from tools.patch import ifx_quiet_dsp, script_hooks
from dsp_model import DspModel
from firmware import ProfileError, identify
from machine import load_flash
from splash_cases import Dev
import lifetime
import parallel

IMAGE = 0xC0000000


def has_hooks(payload):
    try:
        build = identify(payload).build
    except ProfileError:
        return False
    marker, expected = ifx_quiet_dsp.arm_marker(build)
    note = 0xC0085B80 if build == 'synth' else 0xC0098604
    branch = struct.unpack_from('<I', payload, note - IMAGE)[0]
    return (struct.unpack_from('<I', payload, marker - IMAGE)[0] == expected
            and branch >> 24 == 0xEA)


def entry(name, ok, detail):
    return dict(id=f'ifxquiet:{name}', ok=bool(ok), detail=str(detail))


class Box:
    def __init__(self, payload, flash=None, held=0):
        self.build = identify(payload).build
        self.a = script_hooks.ifx_quiet_actions(self.build)
        self.dev = Dev(payload, flash, held)
        self.m = self.dev.m
        self.dsp = DspModel.attach(self.m)
        self.dev.run(12 if self.build == 'synth' else 6)

    def state(self, offset):
        return struct.unpack('<I', self.m.uc.mem_read(self.a['IFX_QUIET'] + offset, 4))[0]

    def now(self):
        return self.dev.u32(0xC06A292C)

    def mute(self, part, value=True):
        pattern = self.dev.u32(0xC033E6A4)
        self.m.uc.mem_write(pattern + 0x805 + part * 0x330, bytes([int(value)]))

    def counter(self, part, samples):
        self.dsp.put(ifx_quiet_dsp.STATE + 0x100 + 4 * part, samples)

    def note(self, part=0):
        self.m.midi(bytes([0x90 | part, 60, 100]))
        self.dev.run(0.1)
        self.m.midi(bytes([0x80 | part, 60, 0]))
        self.dev.run(0.3)


def case_sleep(payload, flash):
    box = Box(payload, flash)
    out = []
    code = [x for x in box.dsp.uploads if x[1] == ifx_quiet_dsp.CODE]
    ready = box.state(0)
    out.append(entry('upload_verified', ready == 1 and len(code) == 1,
                     f'armed {ready}, payload uploads {len(code)}'))
    box.note()
    box.mute(0)
    box.counter(0, 0)
    mark = box.dsp.mark()
    box.dev.run(4.0)
    out.append(entry('recent_note_stays_on', box.dsp.part_on(0) and not box.dsp.switched_off(0, mark),
                     'a muted part with a recent note remains on'))
    box.counter(0, 239999)
    box.dev.run(1.6)
    out.append(entry('tail_stays_on', box.dsp.part_on(0) and not box.dsp.switched_off(0, mark),
                     'five seconds without a note, counter below the quiet threshold'))
    loads = len(box.dsp.loads)
    box.counter(0, 240000)
    box.dev.run(0.16)
    out.append(entry('quiet_sleeps', not box.dsp.part_on(0) and box.dsp.switched_off(0, mark)
                     and len(box.dsp.loads) == loads,
                     f'part on {box.dsp.part_on(0)}, effect loads {len(box.dsp.loads) - loads}'))
    box.mute(0, False)
    box.dev.run(0.16)
    out.append(entry('unmute_does_not_wake', not box.dsp.part_on(0), 'unmuting without a note leaves it asleep'))
    last = box.state(16)
    box.note()
    out.append(entry('normal_note_wakes', box.dsp.part_on(0) and box.state(16) != last and box.state(8) & 1 == 0,
                     f'part on {box.dsp.part_on(0)}, last note {last} -> {box.state(16)}'))
    box.mute(0)
    box.counter(0, 240000)
    box.dev.run(0.2)
    out.append(entry('new_note_restarts_wait', box.dsp.part_on(0), 'a stale modeled counter cannot bypass the note wait'))
    before = box.dev.u32(0xC06B2420)
    box.dev.turn(1, wait=0.8)
    after = box.dev.u32(0xC06B2420)
    elapsed = (box.now() - box.state(16)) & 0xFFFFFFFF
    out.append(entry('pattern_change_restarts_wait', before != after and elapsed < 1500,
                     f'pattern {before} -> {after}, last-note age {elapsed} ms'))
    out.append(entry('upload_once', len([x for x in box.dsp.uploads if x[1] == ifx_quiet_dsp.CODE]) == 1,
                     'notes and pattern changes do not upload another DSP payload'))
    out.append(entry('no_assert', not box.m.asserts, box.m.asserts[:2]))
    return out


def case_stereo(payload, flash):
    if identify(payload).build == 'synth':
        return [entry('mono_synth', True, 'the synth has no sampler stereo pairing')]
    box = Box(payload, flash)
    obj = box.dev.call(0xC009AF20, 0)
    box.m.uc.mem_write(obj + 0x39, b'\x03')
    box.dev.call(0xC0093988, 0, 1)
    box.mute(0)
    box.mute(1, False)
    box.counter(0, 240000)
    box.counter(1, 240000)
    mark = box.dsp.mark()
    box.dev.run(5.4)
    out = [entry('stereo_partner_heard', not box.dsp.switched_off(0, mark) and not box.dsp.switched_off(1, mark),
                 'one unmuted partner prevents sleeping the pair')]
    box.mute(1)
    box.dev.run(0.16)
    out.append(entry('stereo_pair_sleeps', not box.dsp.part_on(0) and not box.dsp.part_on(1),
                     f'pair on {box.dsp.part_on(0)}, {box.dsp.part_on(1)}'))
    out.append(entry('stereo_no_assert', not box.m.asserts, box.m.asserts[:2]))
    return out


def case_voice(payload, flash):
    box = Box(payload, flash)
    box.m.midi(bytes([0x93, 60, 100]))
    box.dev.run(0.1)
    box.mute(3)
    box.counter(3, 240000)
    box.dev.run(5.4)
    active = {v: state for v, state in box.dsp.voices().items() if state[0] == 3}
    out = [entry('held_voice_stays_on', bool(active) and box.dsp.part_on(3),
                 f'active voices {active}, part on {box.dsp.part_on(3)}')]
    box.m.midi(bytes([0x83, 60, 0]))
    box.dev.run(0.2)
    box.counter(3, 240000)
    box.dev.run(0.16)
    out.append(entry('released_voice_allows_sleep', not box.dsp.part_on(3),
                     f'part on {box.dsp.part_on(3)}'))
    out.append(entry('voice_no_assert', not box.m.asserts, box.m.asserts[:2]))
    return out


def case_oscillator(payload, flash):
    """A tempo effect loses the beat while its part sleeps, so the part stays on or wakes with it."""
    box = Box(payload, flash)

    def unit(field, value):
        box.dsp.effects[field] = dict(unit=value, params={})

    def quiet(part):
        box.mute(part)
        box.counter(part, 240000)

    for part, field in ((0, 0), (1, 3), (2, 4), (3, 6)):
        unit(2 * part, 2)
        unit(2 * part + 1, 0)
        box.note(part)
        unit(field, 2 if part >= 2 else 21)
        quiet(part)
    box.dev.run(6.0)
    out = [entry('oscillator_stays_on', box.dsp.part_on(0), 'level mod in the first field'),
           entry('second_field_stays_on', box.dsp.part_on(1), 'level mod in the second field'),
           entry('other_effect_sleeps', not box.dsp.part_on(2) and not box.dsp.part_on(3), 'compressor')]
    unit(4, 20)
    box.dev.run(0.16)
    out.append(entry('new_oscillator_wakes', box.dsp.part_on(2) and not box.dsp.part_on(3) and box.state(8) == 8,
                     f'parts 3 and 4 on {box.dsp.part_on(2)}, {box.dsp.part_on(3)}, asleep {box.state(8):#x}'))
    box.dev.turn(1, wait=0.8)
    out.append(entry('pattern_change_wakes', box.dsp.part_on(3) and box.state(8) == 0,
                     f'part 4 on {box.dsp.part_on(3)}, asleep {box.state(8):#x}'))
    out.append(entry('oscillator_no_assert', not box.m.asserts, box.m.asserts[:2]))
    return out


GROUPS = (case_sleep, case_stereo, case_voice, case_oscillator)


def group_entries(payload, flash, i):
    return GROUPS[i](payload, flash)


def cases_task(i):
    return group_entries(parallel.shared['payload'], parallel.shared['flash'], i)


def cases(payload, flash=None):
    return [entry('hooks', has_hooks(payload), 'DSP monitor and ARM note hook')
            ] + [e for i in range(len(GROUPS)) for e in group_entries(payload, flash, i)]


def main():
    lifetime.load_gate()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--vsb', type=Path, required=True)
    parser.add_argument('--flash', type=Path)
    args = parser.parse_args()
    result = cases(args.vsb.read_bytes()[0x100:], load_flash(args.flash) if args.flash else None)
    print(json.dumps(result, indent=1))
    return int(any(not item['ok'] for item in result))


if __name__ == '__main__':
    sys.exit(main())
