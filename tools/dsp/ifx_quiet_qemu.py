#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare IFX quiet with the original DSP in the QEMU worker, using generated signal inputs."""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import random
import struct
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / 'emu'), str(HERE.parent / 'patch')]
import blackfin_backend
import blackfin_worker
import ifx_quiet_dsp
import lifetime
import tube_qemu

UNITS = (4, 1, 2, 3, 6, 7, 8, 9, 10, 15, 16, 17, 18, 19, 20, 21, 22, 24)
# Parameters (index: raw value) that make the free-running oscillator of these units audible; the gate never skips them.
OSCILLATOR_UNITS = {
    17: {}, 18: {0: 50, 1: 0, 2: 127, 4: 0, 5: 110, 11: 60, 12: 20}, 19: {}, 20: {},
    21: {0: 100, 1: 32, 2: 4, 3: 0, 4: 1, 6: 0, 7: 110}, 22: {},
}
MODES = ('on', 'off', 'ramp', 'cold')
HALT, STACK = 0x01F16000, 0x01F1F000
POST = 0x2A   # from the part's pre-level mix to the mix after the IFX ON gains (words 93 and 94)
IFX_ON, IFX_GAIN = 92, 93
FIRST_RAMP_STEP = 0x728F1AE   # word 93 one frame after IFX ON from 0: the firmware ramps it after the effect call, the gate pins it back to 0
TARGETS = {
    'red': dict(stream=(0xC00F9E10, 0x422A0), init=(0x01F0BD20, 0x01F0BD48, 0x01F0C8D4, 0x01F0C140),
                loader=0x1859C, loader_state=0xFF803CF8, frame=0xFFA0141A, part=0xFF800B08,
                input=0xFFA01AE8, mixed=0xFFA01BB6, descriptors=0x4C30,
                parameter=0x17DC4, commit=0x01F0E468, drain=0x01F0E48C, event=0xFFA0B6F8),
    'blue': dict(stream=(0xC00DFB80, 0x41C74), init=(0x01F0BCB4, 0x01F0BCDC, 0x01F0C83C, 0x01F0C0D4),
                 loader=0x18414, loader_state=0xFF803C84, frame=0xFFA01406, part=0xFF800AA0,
                 input=0xFFA01A64, mixed=0xFFA01B32, descriptors=0x4C74,
                 parameter=0x17E04, commit=0x01F0E3CC, drain=0x01F0E3F0, event=0xFFA0B4E0),
}


def apply_verified(vsb, patch):
    output = bytearray(vsb)
    spans = []
    for change in patch['changes']:
        at, data = change['file'], bytes.fromhex(change['bytes'])
        end = at + len(data)
        if at < 0 or end > len(vsb) or not data:
            raise ValueError('patch writes outside the input')
        if any(at < hi and lo < end for lo, hi in spans):
            raise ValueError('patch writes overlap')
        if hashlib.sha256(vsb[at:end]).hexdigest() != change['expect']:
            raise ValueError(f'patch expected different original bytes at {at:#x}')
        output[at:end] = data
        spans.append((at, end))
    return bytes(output)


def sample_inputs(count, seed=42):
    if not isinstance(count, int) or not 16 <= count <= 4096:
        raise ValueError('sample count must be between 16 and 4096')
    edge = [0, 1, -1, 2, -2, (1 << 31) - 1, -(1 << 31), 1 << 30, -(1 << 30),
            1 << 24, -(1 << 24), 0x361962E9, -0x361962E9, 0x7FFF0000, -0x7FFF0000, 0]
    rng = random.Random(seed)
    return edge + [rng.randrange(-(1 << 28), 1 << 28) for _ in range(count - len(edge))]


def spread(values):
    return dict(min=min(values), max=max(values), mean=round(sum(values) / len(values), 3))


def staging_defaults(read, descriptor):
    count = read(descriptor + 4, 1)[0]
    if count > 24:
        raise ValueError('Insert unit exceeds the staging parameter area')
    table, = struct.unpack('<I', read(descriptor + 0x14, 4))
    values = []
    for index in range(count):
        record, = struct.unpack('<I', read(table + 4 * index, 4))
        values.append(read(record + 5, 1)[0] << 8)
    return values + [0] * (24 - len(values)) + [127 << 8, 127 << 8]


def ramp_off(boxes, parts=(0,), limit=4096, cycles=None):
    """Switch IFX ON off and run frames until the firmware's own ramp has brought word 93 to zero; cycles collects the last box's frames."""
    if not isinstance(limit, int) or not 1 <= limit <= 65536:
        raise ValueError('IFX ramp wait requires a bounded frame count')
    for box in boxes:
        for part in parts:
            box.put(box.target['part'] + 0x1B4 * part + 4 * IFX_ON, 0)
    for frames in range(limit + 1):
        if all(box.word(box.target['part'] + 0x1B4 * part + 4 * IFX_GAIN) == 0 for box in boxes for part in parts):
            return frames
        if frames < limit:
            for box in boxes:
                spent = box.frame()
            if cycles is not None:
                cycles.append(spent)
    raise RuntimeError(f'IFX ON ramp did not reach zero in {limit} frames')


def mark_off(box, parts=(0,)):
    """The main loop looks at one part a pass: run it until it has marked the dry parts off."""
    want = sum(1 << part for part in parts)
    for _ in range(16):
        if box.word(ifx_quiet_dsp.STATE + 0x1C) & want == want:
            break
        box.background()
    return box.word(ifx_quiet_dsp.STATE + 0x1C) & want == want


def finish_reset(box, limit=8192):
    if not isinstance(limit, int) or not 1 <= limit <= 131072:
        raise ValueError('reset wait requires a bounded background-call count')
    for calls in range(limit + 1):
        if box.word(ifx_quiet_dsp.STATE + 0x18) == 0:
            return calls
        if calls < limit:
            box.background()
    raise RuntimeError(f'DSP reset did not finish in {limit} background calls')


class Dsp:
    def __init__(self, worker, vsb, target, payload=None):
        self.target = target
        main_loop = ifx_quiet_dsp.TARGETS['red' if target is TARGETS['red'] else 'blue']
        self.poll_site, self.yield_call = main_loop['poll_site'], main_loop['yield_call']
        self.port = tube_qemu.Dsp(blackfin_backend, worker, vsb, target['stream'])
        self.dsp, self.reg = self.port.dsp, self.port.reg
        self.dsp.write(HALT, b'\0\0')
        for at in target['init']:
            self.call(at)
        self.put(0xFF900014, target['loader_state'])
        if payload is not None:
            self.dsp.write(ifx_quiet_dsp.STATE, bytes(ifx_quiet_dsp.END - ifx_quiet_dsp.STATE))
            self.dsp.write(ifx_quiet_dsp.CODE, payload)
            self.dsp.write(ifx_quiet_dsp.STATE, payload[:8])
            self.dsp.write(ifx_quiet_dsp.STATE + 0x30, b'\x01\0')

    def close(self):
        self.port.close()

    def put(self, address, value):
        self.dsp.write(address, struct.pack('<I', value & 0xFFFFFFFF))

    def word(self, address):
        return struct.unpack('<I', self.dsp.read(address, 4))[0]

    def register(self, name):
        return self.dsp.register(self.reg[name])

    def set_register(self, name, value):
        self.dsp.set_register(self.reg[name], value & 0xFFFFFFFF)

    def run(self, stop=HALT):
        result = self.dsp.run(1000000, until=stop)
        if not result['reached']:
            raise blackfin_backend.BackendError(f'DSP did not reach {stop:#x}: {result}')

    def call(self, address, *args, stop=HALT):
        for i, value in enumerate(args):
            self.set_register(f'R{i}', value)
        for name, value in (('SP', STACK), ('FP', STACK), ('RETS', HALT), ('PC', address)):
            self.set_register(name, value)
        start = self.register('CYCLES')
        self.run(stop)
        return (self.register('CYCLES') - start) & 0xFFFFFFFF

    def frame(self):
        return self.call(self.target['frame'], 0xFF900EAC, 0xFF800748)

    def background(self):
        """One poll of the DSP's main loop, from its yield call to the yield routine."""
        return self.call(self.poll_site, stop=self.yield_call)

    def main_loop_pass(self):
        """The firmware's main loop once around with no event pending and no effect load requested."""
        self.call(self.poll_site, stop=self.yield_call)
        for stop in (self.target['event'], self.target['event'], self.poll_site):   # events 15 and 5 answer "not set"
            self.set_register('R0', 0)
            self.set_register('PC', self.register('RETS'))
            self.run(stop)

    def load(self, unit, field=0, parameter_step=None, parameters=None):
        if not isinstance(field, int) or not 0 <= field < 32:
            raise ValueError('Insert field must be between 0 and 31')
        if parameter_step is not None and (not isinstance(parameter_step, int) or not 0 <= parameter_step < 127):
            raise ValueError('parameter step must be between 0 and 126')
        descriptor = self.word(self.target['descriptors'] + 4 * unit)
        values = staging_defaults(self.dsp.read, descriptor)
        if parameter_step is not None:
            count = self.dsp.read(descriptor + 4, 1)[0]
            values[:count] = [((parameter_step + 13 * i) % 127) << 8 for i in range(count)]
        for index, value in (parameters or {}).items():
            values[index] = value << 8
        self.dsp.write(0xFF9007F0, struct.pack('<26H', *values))
        self.dsp.write(0xFF900008, bytes((unit, field)))
        self.dsp.write(self.target['loader_state'] + 2, b'\x01')
        self.dsp.write(self.target['loader_state'] + 12, b'\x01\0')
        for _ in range(3300):
            self.dsp.write(0xFF900010, b'\0\0')
            self.call(self.target['loader'])
            self.call(self.target['commit'])
            self.call(self.target['drain'])
        state = self.target['loader_state']
        for _ in range(128):
            if self.dsp.read(state, 1) == bytes(1) and self.dsp.read(state + 12, 2) == b'\x01\0':
                break
            self.dsp.write(0xFF900010, bytes(2))
            self.call(self.target['loader'])
            self.call(self.target['commit'])
            self.call(self.target['drain'])
        else:
            raise RuntimeError('original loader did not return to its idle phase')
        expected = self.word(descriptor + 0x18)
        part = self.target['part'] + 0x1B4 * (field // 2)
        got = self.word(part + (49 if field & 1 else 43) * 4)
        if got != expected:
            raise ValueError(f'unit {unit} not loaded: process {got:#x}, expected {expected:#x}')
        self.put(part, 1)
        for index in (37, 92):
            self.put(part + 4 * index, 0x7FFF0000)
        for index in (38, 39, 41, 45, 47, 51):
            self.put(part + 4 * index, 0x40000000)
        return expected

    def signal_frame(self, signal):
        start = self.register('CYCLES')
        self.call(self.target['frame'], 0xFF900EAC, 0xFF800748, stop=self.target['input'])
        self.set_register('R0', signal)
        self.dsp.run(1)
        self.run(self.target['mixed'])
        self.dsp.run(1)
        self.run(self.target['mixed'] + 4)
        mixed = self.register('R0')
        self.run(self.target['mixed'] + POST)
        post = self.register('R0')
        frame = self.register('P4')
        context = self.word(self.target['part'] + 42 * 4)
        io = self.word(context)
        wet = self.word(io + 8)
        wet_right = self.word(io + 12)
        self.run(HALT)
        return dict(mixed=mixed, post=post, output=self.dsp.read(frame + 0x10, 8).hex(), wet=wet, wet_right=wet_right,
                    cycles=(self.register('CYCLES') - start) & 0xFFFFFFFF)


def compare(vsb, patch, build, worker, samples=256, units=UNITS, progress=None, monitor_mask=0, mode='on'):
    if not isinstance(monitor_mask, int) or not 0 <= monitor_mask <= 0xFFFF:
        raise ValueError('monitor mask must fit the 16 parts')
    if mode not in MODES:
        raise ValueError('comparison mode must be on, off, ramp or cold')
    target = TARGETS['blue' if build == 'synth' else 'red']
    changed = apply_verified(vsb, patch)
    owned_payload = ifx_quiet_dsp.payload(build)
    inputs = sample_inputs(samples)
    rows = []
    for unit in units:
        with ExitStack() as stack:
            original = Dsp(worker, vsb, target)
            stack.callback(original.close)
            patched = Dsp(worker, changed, target, owned_payload)
            stack.callback(patched.close)
            if mode == 'cold':
                patched.dsp.write(ifx_quiet_dsp.STATE + 0x30, bytes(2))
            patched.put(ifx_quiet_dsp.MASK, monitor_mask)
            idle = [box.frame() for box in (original, patched)]
            processes = [box.load(unit) for box in (original, patched)]
            reset_calls, transition_cycles, ramp_frames = 0, None, None
            if mode == 'ramp':
                for box in (original, patched):
                    box.put(target['part'] + 4 * IFX_ON, 0)
            if mode == 'off':
                for box in (original, patched):
                    for _ in range(256):
                        box.frame()
                ramp_frames = ramp_off((original, patched))
                if mark_off(patched) == (unit in OSCILLATOR_UNITS):
                    raise RuntimeError(f'unit {unit}: the main loop marked the wrong parts off')
                original.frame()
                transition_cycles = patched.frame()
                reset_calls = finish_reset(patched)
            observations = [[], []]
            for box, rows_out in zip((original, patched), observations):
                for value in inputs:
                    rows_out.append(box.signal_frame(value))
                    if mode == 'ramp':
                        box.background()
            before, after = observations
            # Once IFX ON is off, the skipped effect output is multiplied by a zero gain: compare after that gain.
            keys = ('post', 'output') if mode in ('off', 'ramp') else ('mixed', 'post', 'output')
            bad = [i for i, (a, b) in enumerate(zip(before, after)) if any(a[k] != b[k] for k in keys)]
            nonzero = sum(row['post'] != 0 for row in before)
            wet_nonzero = sum(row['wet'] != 0 for row in before)
            savings = [a['cycles'] - b['cycles'] for a, b in zip(before, after)]
            for box in (original, patched):
                box.put(target['part'], 0)
            sleep = [box.frame() for box in (original, patched)]
            row = dict(unit=unit, process=hex(processes[0]), samples=len(inputs), differences=len(bad),
                       first_differences=bad[:3], mixed_nonzero=nonzero, wet_nonzero=wet_nonzero,
                       cycles_original=spread([v['cycles'] for v in before]),
                       cycles_patched=spread([v['cycles'] for v in after]), cycle_savings=spread(savings), idle_cycles=idle,
                       reset_background_calls=reset_calls, first_off_frame_cycles=transition_cycles, ramp_frames=ramp_frames,
                       sleeping_cycles=sleep,
                       ok=not bad and nonzero > 0 and wet_nonzero > 0 and processes[0] == processes[1] and idle == sleep
                          and (mode != 'off' or (ramp_frames > 0 and (unit in OSCILLATOR_UNITS or min(savings) > 0))))
            rows.append(row)
            if progress is not None:
                progress(row)
    return dict(build=build, worker=Path(worker).name, samples=samples, monitor_mask=monitor_mask, mode=mode, hardware_contact=False,
                input_sha256=hashlib.sha256(vsb).hexdigest(),
                patch_sha256=hashlib.sha256(json.dumps(patch, sort_keys=True).encode()).hexdigest(),
                payload_sha256=hashlib.sha256(owned_payload).hexdigest(), units=rows, ok=all(row['ok'] for row in rows))


def beat(vsb, patch, build, worker, units=tuple(OSCILLATOR_UNITS), gap=3000, progress=None):
    """An effect's oscillator keeps its beat while IFX ON is off: same steps on the original and the patched program, same output."""
    target = TARGETS['blue' if build == 'synth' else 'red']
    changed = apply_verified(vsb, patch)
    owned_payload = ifx_quiet_dsp.payload(build)
    ifx_on = target['part'] + 4 * IFX_ON

    def frames(box, count):
        for i in range(count):
            box.frame()
            if i % 4 == 0:
                box.background()

    def listen(image, payload, unit, way):
        box = Dsp(worker, image, target, payload)
        try:
            effect = dict(parameter_step=37, parameters=OSCILLATOR_UNITS[unit])
            box.load(unit, **effect) if way == 'switch' else box.load(2)
            frames(box, 300)
            box.put(ifx_on, 0)
            frames(box, 400)
            if way == 'change':        # another effect type while IFX ON is off
                # The loader only fills a field that holds the empty unit, which the firmware puts there first.
                box.put(target['part'] + 43 * 4, box.word(box.word(target['descriptors']) + 0x18))
                box.load(unit, **effect)
                box.put(ifx_on, 0)
            frames(box, gap)
            box.put(ifx_on, 0x7FFF0000)
            frames(box, 600)
            return [(row['wet'], row['wet_right']) for row in (box.signal_frame(value) for value in sample_inputs(256))]
        finally:
            box.close()

    rows = []
    for unit in units:
        for way in ('switch', 'change'):
            before, after = listen(vsb, None, unit, way), listen(changed, owned_payload, unit, way)
            differences = sum(a != b for a, b in zip(before, after))
            row = dict(unit=f'{unit}:{way}', samples=len(before), values=len(set(before)), differences=differences,
                       ok=not differences and len(set(before)) > 8)
            rows.append(row)
            if progress is not None:
                progress(row)
    return dict(build=build, worker=Path(worker).name, hardware_contact=False, gap=gap, units=rows, ok=all(row['ok'] for row in rows))


RESET_UNITS = (9, 15, 24)   # decimator, distortion and the short delay; the other units with a delay line are never skipped
BUDGET_UNITS = (22, 15)     # the heaviest unit that always runs and the heaviest one the gate skips

# least-code: 4096 zero samples (85 ms) instead of a full reverb tail. In the QEMU worker the frame call of the unpatched
# program with unit 17 no longer reaches its input stop after about 5170 zero frames (worker deadline), so longer
# observations need a frame stop that does not depend on the input read.
ZERO_SAMPLES = 4096


def reset(vsb, patch, build, worker, units=RESET_UNITS, zero_samples=ZERO_SAMPLES, progress=None):
    if not isinstance(zero_samples, int) or not 1024 <= zero_samples <= 65536:
        raise ValueError('zero-input observation must be between 1024 and 65536 samples')
    target = TARGETS['blue' if build == 'synth' else 'red']
    changed = apply_verified(vsb, patch)
    owned_payload = ifx_quiet_dsp.payload(build)
    rows = []
    for unit in units:
        with ExitStack() as stack:
            fresh = Dsp(worker, vsb, target)
            stack.callback(fresh.close)
            patched = Dsp(worker, changed, target, owned_payload)
            stack.callback(patched.close)
            for box in (fresh, patched):
                box.load(unit, parameter_step=37)
            history = [patched.signal_frame(value) for value in sample_inputs(512)]
            part = target['part']
            ramp_off((patched,))
            mark_off(patched)
            off = patched.signal_frame(0)
            dirty = patched.word(ifx_quiet_dsp.STATE + 0x18)
            patched.put(part + 4 * IFX_ON, 0x7FFF0000)
            quick_on = patched.signal_frame(0)
            held = patched.word(part + 4 * IFX_GAIN)
            patched.put(part + 4 * IFX_GAIN, 0x7FFF0000)      # a trigger sets the gain to its target in one step
            triggered = patched.signal_frame(0)
            held = max(held, patched.word(part + 4 * IFX_GAIN))
            patched.main_loop_pass()
            started = patched.word(ifx_quiet_dsp.STATE + 0x18) == 0 or patched.word(ifx_quiet_dsp.STATE + 0x200) != 0
            calls = 1 + finish_reset(patched)
            for box in (fresh, patched):
                for index, value in ((92, 0x7FFF0000), (93, 0x7FFF0000), (94, 0), (38, 0x7FFFFFFF), (39, 0)):
                    box.put(part + 4 * index, value)
            before, after = [], []
            wet_nonzero = sum(value['wet'] != 0 or value['wet_right'] != 0 for value in history)
            observe = zero_samples if unit == 24 else min(zero_samples, 1024)
            for box, output in ((fresh, before), (patched, after)):
                for _ in range(observe):
                    value = box.signal_frame(0)
                    output.append((value['mixed'], value['wet'], value['wet_right']))
            differences = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
            stale = sum(value != (0, 0, 0) for value in after)
            fresh_nonzero = sum(value != (0, 0, 0) for value in before)
            signal = sample_inputs(256, seed=153)
            fresh_signal = [fresh.signal_frame(value) for value in signal]
            reset_signal = [patched.signal_frame(value) for value in signal]
            signal_differences = [i for i, (a, b) in enumerate(zip(fresh_signal, reset_signal))
                                  if (a['mixed'], a['wet'], a['wet_right']) != (b['mixed'], b['wet'], b['wet_right'])]
            signal_nonzero = sum(value['wet'] != 0 or value['wet_right'] != 0 for value in fresh_signal)
            ramp_off((patched,))
            mark_off(patched)
            patched.frame()
            dirty_again = patched.word(ifx_quiet_dsp.STATE + 0x18)
            row = dict(unit=unit, history_samples=len(history), history_wet_nonzero=wet_nonzero,
                       zero_samples=observe, parameter_step=37, off_mixed=off['mixed'], quick_on_mixed=quick_on['mixed'],
                       quick_on_post=quick_on['post'], quick_on_gain=held, triggered_mixed=triggered['mixed'], triggered_post=triggered['post'],
                       main_loop_starts_reset=started, dirty_after_second_off=dirty_again,
                       dirty_after_off=dirty, reset_background_calls=calls, fresh_nonzero=fresh_nonzero,
                       reset_nonzero=stale, differences=len(differences), first_differences=differences[:3],
                       signal_samples=len(signal), signal_nonzero=signal_nonzero,
                       signal_differences=len(signal_differences), first_signal_differences=signal_differences[:3],
                       ok=wet_nonzero > 0 and (unit == 4 or bool(dirty & 1)) and off['mixed'] == 0 and quick_on['mixed'] == 0
                          and quick_on['post'] == 0 and (unit == 4 or (held <= FIRST_RAMP_STEP and triggered['mixed'] == triggered['post'] == 0))
                          and (unit == 4 or (started and bool(dirty_again & 1)))
                          and (unit == 4 or calls > 0) and not differences and not signal_differences and signal_nonzero > 0
                          and (unit != 24 or (not stale and not fresh_nonzero)))
            rows.append(row)
            if progress is not None:
                progress(row)
    return dict(build=build, worker=Path(worker).name, hardware_contact=False,
                note='Hall is a Master FX unit outside this Insert patch. Autonomous zero-input output must match the fresh reference. Resets are counted in explicit background calls.',
                input_sha256=hashlib.sha256(vsb).hexdigest(),
                patch_sha256=hashlib.sha256(json.dumps(patch, sort_keys=True).encode()).hexdigest(),
                payload_sha256=hashlib.sha256(owned_payload).hexdigest(), units=rows, ok=all(row['ok'] for row in rows))


def arm_masks(old, new, per_write=1):
    """Mask writes the ARM side makes on the way from old to new: at most per_write new bits each (IQ_NEW_BITS in script_ifx_quiet.s)."""
    kept = old & new
    added = new & ~old
    while True:
        for _ in range(per_write):
            kept |= added & -added
            added &= added - 1
        yield kept
        if not added:
            return


def put_masks(box, old, new):
    """Apply the ARM's staggered mask writes, one sample apart (the ARM tick is 40 ms, this is the tighter case)."""
    cycles = []
    for mask in arm_masks(old, new):
        box.put(ifx_quiet_dsp.MASK, mask)
        cycles.append(box.frame())
    return cycles


def budget(vsb, patch, build, worker, unit=BUDGET_UNITS[0]):
    target = TARGETS['blue' if build == 'synth' else 'red']
    changed = apply_verified(vsb, patch)
    owned_payload = ifx_quiet_dsp.payload(build)
    with ExitStack() as stack:
        original = Dsp(worker, vsb, target)
        stack.callback(original.close)
        patched = Dsp(worker, changed, target, owned_payload)
        stack.callback(patched.close)
        for box in (original, patched):
            for part in range(16):
                box.load(unit, field=2 * part)
        before = [original.frame() for _ in range(64)]
        after = put_masks(patched, 0, 0xFFFF)
        after += [patched.frame() for _ in range(64 - len(after))]
        for part in range(16):
            patched.put(ifx_quiet_dsp.STATE + 0x100 + 4 * part, 239998)
        threshold = [patched.frame() for _ in range(64)]
        saturated = [patched.word(ifx_quiet_dsp.STATE + 0x100 + 4 * part) for part in range(16)]
        transitions = []
        mask = 0xFFFF
        for new in (0, 0xFFFF, 0xAAAA, 0xFFFF, 0x5555, 0xFFFF):
            cycles = put_masks(patched, mask, new)
            mask = new
            transitions.append(dict(mask=mask, cycles=cycles + [patched.frame() for _ in range(4)]))
        off, quick_on, cleanup_audio, background_cycles, restored = [], [], [], [], []
        ramp_down = []
        ramp_off((original, patched), parts=range(16), cycles=ramp_down)
        for _ in range(16):
            patched.background()
        off_original = [original.frame() for _ in range(64)]
        off = [patched.frame() for _ in range(64)]
        marked_off = patched.word(ifx_quiet_dsp.STATE + 0x1C)
        for part in range(16):
            patched.put(target['part'] + 0x1B4 * part + 4 * 92, 0x7FFF0000)
        quick_on = [patched.frame() for _ in range(64)]
        for calls in range(65537):
            if patched.word(ifx_quiet_dsp.STATE + 0x18) == 0:
                break
            if calls == 65536:
                raise RuntimeError('16-part reset did not finish in 65536 background calls')
            background_cycles.append(patched.background())
            if calls % 64 == 0:
                cleanup_audio.extend(patched.frame() for _ in range(4))
        restored = [patched.frame() for _ in range(64)]
    limit = 516096000 // 48000
    all_patched = after + threshold + [value for row in transitions for value in row['cycles']] + ramp_down + off + quick_on + cleanup_audio + restored
    return dict(build=build, worker=Path(worker).name, hardware_contact=False, parts=16, unit=unit,
                frames=64, monitor_mask=0xFFFF, core_hz=516096000, clock_source='derived',
                sample_rate=48000, budget_per_sample=limit,
                input_sha256=hashlib.sha256(vsb).hexdigest(),
                patch_sha256=hashlib.sha256(json.dumps(patch, sort_keys=True).encode()).hexdigest(),
                payload_sha256=hashlib.sha256(owned_payload).hexdigest(),
                cycles_original=spread(before), cycles_patched=spread(after),
                cycles_patched_steady=spread(after[1:]),
                cycles_patched_threshold=spread(threshold),
                cycles_patched_saturated=spread(threshold[2:]), counters_saturated=all(value == 240000 for value in saturated),
                mask_transitions=transitions,
                cycles_off_original=spread(off_original), cycles_off=spread(off), cycles_ramp_down=spread(ramp_down), cycles_quick_on=spread(quick_on),
                marked_off=marked_off,
                reset_background_calls=len(background_cycles), background_step_cycles=spread(background_cycles) if background_cycles else None,
                cycles_during_background_reset=spread(cleanup_audio) if cleanup_audio else None,
                cycles_restored=spread(restored),
                original_under_budget=max(before) <= limit, patched_under_budget=max(all_patched) <= limit,
                ok=max(before) <= limit and max(all_patched) <= limit and all(value == 240000 for value in saturated)
                   and (marked_off == 0 if unit in OSCILLATOR_UNITS else
                        marked_off == 0xFFFF and bool(background_cycles) and max(off) < min(off_original)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vsb', type=Path, required=True)
    parser.add_argument('--patch', type=Path, required=True)
    parser.add_argument('--build', choices=('hacktribe', 'stock', 'synth'), required=True)
    parser.add_argument('--worker', type=Path)
    parser.add_argument('--samples', type=int, default=256)
    parser.add_argument('--units', help='comma-separated unit numbers, default all 18 Insert process types')
    parser.add_argument('--monitor-mask', type=lambda value: int(value, 0), default=0,
                        help='enabled part-silence monitor bits, default zero')
    parser.add_argument('--mode', choices=MODES, default='on', help='signal comparison: IFX on, dry off, wet ramp or unarmed patch')
    parser.add_argument('--json', type=Path)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument('--budget', action='store_true', help='measure 16 parts with a heavy effect against the derived sample budget')
    operation.add_argument('--beat', action='store_true', help='check that an oscillator keeps its beat while IFX ON is off')
    operation.add_argument('--reset', action='store_true', help='check quick re-enable and zero output after bounded background reset')
    parser.add_argument('--zero-samples', type=int, default=ZERO_SAMPLES, help='zero-input samples observed by --reset, 1024 to 65536')
    args = parser.parse_args()
    sample_inputs(args.samples)
    if not 0 <= args.monitor_mask <= 0xFFFF:
        parser.error('monitor mask must fit the 16 parts')
    units = tuple(int(value, 0) for value in args.units.split(',')) if args.units else UNITS
    if not units or any(unit not in UNITS for unit in units) or len(set(units)) != len(units):
        parser.error('units must be a nonempty selection of distinct Insert units')
    worker = blackfin_worker.find(args.worker)
    if worker is None:
        parser.error('build a QEMU Blackfin worker first')
    lifetime.load_gate()
    vsb, patch = args.vsb.read_bytes(), json.loads(args.patch.read_text())
    progress = lambda row: print(json.dumps(row), file=sys.stderr, flush=True)
    report = (budget(vsb, patch, args.build, worker, units[0] if args.units else BUDGET_UNITS[0]) if args.budget else
              beat(vsb, patch, args.build, worker, units if args.units else tuple(OSCILLATOR_UNITS), progress=progress) if args.beat else
              reset(vsb, patch, args.build, worker, units if args.units else RESET_UNITS, args.zero_samples, progress) if args.reset else
              compare(vsb, patch, args.build, worker, args.samples, units, progress, args.monitor_mask, args.mode))
    text = json.dumps(report, indent=2) + '\n'
    if args.json:
        args.json.write_text(text)
    print(text, end='')
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    sys.exit(main())
